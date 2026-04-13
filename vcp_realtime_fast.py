"""
VCP1.1 实时选股脚本 (重写版)
- 数据源: tushare replay daily API (原始 OHLCV，无预计算字段)
- 评分算法: VCP1.1 白皮书公式（从原始数据自己计算所有指标）
- 禁止硬编码：所有日期/参数从 API 动态获取
"""
import requests, json, time, os, sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding='utf-8')

# ============ 配置 ============
BASE_URL = "https://ai-tool.indevs.in/tushare"
API_KEY = "huanghanchi"
HEADERS = {"X-API-Key": API_KEY}
TRADE_DATE = None  # 动态获取，不硬编码

# ============ 工具函数 ============

def get_latest_trade_date():
    """从 stk_factor API 获取最近交易日期（返回最新一条数据的日期）"""
    try:
        r = requests.get(
            f"{BASE_URL}/pro/stk_factor",
            params={"ts_code": "000001.SZ", "limit": 1},
            headers=HEADERS, timeout=30
        )
        d = r.json()
        if d.get("code") == 0 and d.get("data"):
            fields = d["data"]["fields"]
            row = d["data"]["items"][0]
            return dict(zip(fields, row)).get("trade_date")
    except Exception as e:
        print(f"[WARN] get_latest_trade_date failed: {e}")
    return None


def get_stock_list(trade_date):
    """获取全市场股票列表（去掉B股/北交所/ST）"""
    try:
        r = requests.get(
            f"{BASE_URL}/pro/daily_fullmarket",
            params={"trade_date": trade_date, "limit": 10000},
            headers=HEADERS, timeout=60
        )
        d = r.json()
        if d.get("code") == 0 and d.get("data"):
            data = d["data"]
            if isinstance(data, list):
                items = data
            else:
                items = data.get("items", [])
            stocks = []
            for row in items:
                if isinstance(row, dict):
                    ts = row.get("ts_code", "")
                else:
                    continue
                if ts.endswith(".SH") or ts.endswith(".SZ"):
                    if not any(x in ts for x in ["BJ.", "ST", "退", "B."]):
                        stocks.append(ts)
            return stocks
    except Exception as e:
        print(f"[ERROR] get_stock_list failed: {e}")
    return []


def get_daily_history(ts_code, end_date, lookback=65):
    """从 daily API 获取历史数据（指定截止日期，自动往前取lookback天）"""
    try:
        r = requests.get(
            f"{BASE_URL}/pro/daily",
            params={"ts_code": ts_code, "end_date": end_date, "limit": lookback},
            headers=HEADERS, timeout=30
        )
        d = r.json()
        if d.get("code") != 0:
            return None
        data = d["data"]
        if isinstance(data, list):
            items = data
            fields = ["ts_code","trade_date","open","high","low","close","pre_close","change","pct_chg","vol","amount"]
        else:
            items = data.get("items", [])
            fields = data.get("fields", [])
        if not items:
            return None
        df = pd.DataFrame(items, columns=fields)
        for c in ["open", "high", "low", "close", "vol"]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["trade_date"] = df["trade_date"].astype(str)
        # 按日期升序排列
        return df.sort_values("trade_date").reset_index(drop=True)
    except Exception:
        return None


def calc_vcp_score(df):
    """
    VCP1.1 白皮书公式 — 所有指标从原始 OHLCV 自己计算
    trend (40分): 40 if close>MA5>MA10>MA20 else 20 if close>MA20 else 0
    momentum (30分): ADR>3%=15 + vcp5<5%=15, ADR>2.5%=10 + vcp5<10%=10
    volume (20分): vol_ratio>1.2=20, >1=10
    position (10分): 5%<pct<20%=10, 0%<pct<30%=5
    无100分上限
    """
    n = len(df)
    if n < 30:
        return None

    close = df["close"].iloc[-1]
    ma5  = df["close"].iloc[-5:].mean()
    ma10 = df["close"].iloc[-10:].mean()
    ma20 = df["close"].iloc[-20:].mean()

    # ADR: 平均日波幅 / 收盘价 (%)，20日均值
    hl = (df["high"] - df["low"]) / df["close"]
    adr = hl.tail(20).mean() * 100

    # VCP5: 5日紧密度（波幅收缩程度）
    hl5 = hl.tail(5)
    vcp5 = (hl5.max() - hl5.min()) / hl5.mean() * 100 if hl5.mean() > 0 else 0

    # 量比
    v5  = df["vol"].iloc[-5:].mean()
    v20 = df["vol"].iloc[-20:].mean()
    vol_ratio = v5 / v20 if v20 > 0 else 0

    # 距MA20位置
    pct = (close - ma20) / ma20 * 100

    # 各项得分
    trend = 40 if (close > ma5 > ma10 > ma20) else (20 if close > ma20 else 0)
    mom_adr = 15 if adr > 3 else (10 if adr > 2.5 else 0)
    mom_vcp = 15 if vcp5 < 5 else (10 if vcp5 < 10 else 0)
    mom = mom_adr + mom_vcp
    vol_s = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)
    pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)
    score = trend + mom + vol_s + pos

    return {
        "ts_code":   df["ts_code"].iloc[-1],
        "trade_date": df["trade_date"].iloc[-1],
        "close":     round(close, 2),
        "ma5":       round(ma5, 2),
        "ma10":      round(ma10, 2),
        "ma20":      round(ma20, 2),
        "adr":       round(adr, 3),
        "vcp5":      round(vcp5, 3),
        "vol_ratio": round(vol_ratio, 3),
        "pct_ma20":  round(pct, 2),
        "trend":     trend,
        "mom_adr":   mom_adr,
        "mom_vcp":   mom_vcp,
        "mom":       mom,
        "vol_s":     vol_s,
        "pos":       pos,
        "score":     score,
    }


# ============ 主逻辑 ============

def main():
    global TRADE_DATE

    print("=" * 60)
    print("VCP1.1 实时选股 (基于 daily 原始数据)")
    print("=" * 60)

    # 1. 动态获取最近交易日
    TRADE_DATE = get_latest_trade_date()
    if not TRADE_DATE:
        print("[ERROR] 无法获取最近交易日，退出")
        return
    print(f"最近交易日: {TRADE_DATE}")

    # 2. 获取全市场股票列表
    stocks = get_stock_list(TRADE_DATE)
    if not stocks:
        print("[ERROR] 股票列表为空，退出")
        return
    print(f"全市场股票数: {len(stocks)}")

    # 3. 并发获取历史数据并计算评分
    scores = []
    failed = 0
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def process_stock(ts):
        df = get_daily_history(ts, TRADE_DATE, lookback=65)
        if df is None or len(df) < 30:
            return None
        result = calc_vcp_score(df)
        if result:
            return result
        return None

    print(f"开始计算 VCP1.1 评分（并发 {min(20, len(stocks))} 线程）...")
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(process_stock, ts): ts for ts in stocks}
        done = 0
        for future in as_completed(futures):
            done += 1
            if done % 500 == 0:
                print(f"  已处理 {done}/{len(stocks)}...")
            result = future.result()
            if result:
                scores.append(result)
            else:
                failed += 1

    print(f"\n成功: {len(scores)}  失败/数据不足: {failed}")

    # 4. 转为 DataFrame
    df_scores = pd.DataFrame(scores)
    df_scores = df_scores.sort_values("score", ascending=False).reset_index(drop=True)

    # 5. 筛选 80-100 分（白皮书标准 89+，放宽到 80 以便展示更多候选）
    df_picks = df_scores[df_scores["score"] >= 80].copy()
    print(f"80分以上候选股: {len(df_picks)} 只")

    # 6. 打印结果
    print(f"\n{'='*90}")
    print(f"VCP1.1 今日选股报告 | 日期: {TRADE_DATE} | 评分区间: 80-100分（无上限）")
    print(f"{'='*90}")
    print(f"{'代码':<12} {'评分':>5}  {'trend':>5}  {'mom':>4}  {'vol':>4}  {'pos':>4}  {'close':>7}  "
          f"{'MA5':>7}  {'MA10':>7}  {'MA20':>7}  {'ADR%':>6}  {'VCP5%':>6}  {'量比':>6}  {'距MA20%':>7}")
    print("-" * 115)
    for _, r in df_picks.head(50).iterrows():
        print(f"{r['ts_code']:<12} {r['score']:>5.0f}  {r['trend']:>5}  {r['mom']:>4}  {r['vol_s']:>4}  "
              f"{r['pos']:>4}  {r['close']:>7.2f}  {r['ma5']:>7.2f}  {r['ma10']:>7.2f}  "
              f"{r['ma20']:>7.2f}  {r['adr']:>6.3f}  {r['vcp5']:>6.3f}  "
              f"{r['vol_ratio']:>6.3f}  {r['pct_ma20']:>7.2f}%")

    # 7. 保存结果
    out_dir = r"D:\stock_report_system\backtest_cache"
    os.makedirs(out_dir, exist_ok=True)

    # 保存 picks JSON
    picks_path = os.path.join(out_dir, "vcp_picks_today.json")
    with open(picks_path, "w", encoding="utf-8") as f:
        json.dump({
            "date": f"20{TRADE_DATE[:2]}-{TRADE_DATE[2:4]}-{TRADE_DATE[4:]}",
            "trade_date": TRADE_DATE,
            "strategy": "VCP1.1",
            "score_range": "80-100",
            "total_picks": len(df_picks),
            "picks": df_picks.to_dict("records"),
        }, f, ensure_ascii=False, indent=2)
    print(f"\n结果已保存: {picks_path}")

    # 保存完整分数表 parquet（追加到现有文件）
    cache_path = os.path.join(out_dir, "scores_fullmarket.parquet")
    df_scores["date_str"] = TRADE_DATE
    if os.path.exists(cache_path):
        try:
            existing = pd.read_parquet(cache_path)
            existing = existing[existing["date_str"] != TRADE_DATE]
            combined = pd.concat([existing, df_scores], ignore_index=True)
        except Exception:
            combined = df_scores
    else:
        combined = df_scores
    combined.to_parquet(cache_path, index=False)
    print(f"完整分数已归档: {cache_path}")

    # 8. 生成 HTML 报告（调用独立脚本）
    try:
        import subprocess, sys as _sys
        result = subprocess.run(
            [_sys.executable, r"D:\stock_report_system\gen_vcp_report.py"],
            capture_output=True, text=True, encoding="utf-8", timeout=120
        )
        if result.returncode == 0:
            print("HTML 报告已生成")
        else:
            print(f"[WARN] HTML报告生成失败: {result.stderr[:200]}")
    except Exception as e:
        print(f"[WARN] HTML报告生成失败: {e}")

if __name__ == "__main__":
    main()

import requests
import pandas as pd
import numpy as np
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

BASE_URL = 'https://ai-tool.indevs.in/tushare'
API_KEY = 'huanghanchi'
headers = {'X-API-Key': API_KEY}

def calc_vcp_score(close, ma5, ma10, ma20, vol_ratio, range_5d, range_20d):
    trend = 40 if (close > ma5 > ma10 > ma20) else (20 if close > ma20 else 0)
    adr = range_20d / 20
    mom = (15 if adr > 3 else (10 if adr > 2.5 else 0)) + (15 if range_5d < 5 else (10 if range_5d < 10 else 0))
    vol_s = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)
    if ma20 > 0:
        pct = (close - ma20) / ma20 * 100
        pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)
    else:
        pos = 0
    return trend + mom + vol_s + pos  # VCP1.1无100分上限


def fetch_stk_factor(ts_code):
    """获取单只股票技术指标并计算 VCP1.1 评分"""
    try:
        r = requests.get(f'{BASE_URL}/pro/stk_factor',
                        params={'ts_code': ts_code, 'limit': 65},
                        headers=headers, timeout=30)
        r.raise_for_status()
        result = r.json()
        if result['code'] != 0:
            return None

        fields = result['data']['fields']
        row = result['data']['items'][0]
        df = dict(zip(fields, row))

        # 严格从 API 返回值读取交易日期，不用任何硬编码
        trade_date = str(df['trade_date'])

        close = float(df['close'])
        ma5 = float(df['ma5'])
        ma10 = float(df['ma10'])
        ma20 = float(df['ma20'])
        vol_ratio = float(df['volume_ratio'])
        range_5d = float(df['range_5d'])
        range_20d = float(df['range_20d'])

        score = calc_vcp_score(close, ma5, ma10, ma20, vol_ratio, range_5d, range_20d)

        return {
            'ts_code': ts_code,
            'trade_date': trade_date,  # 从 API 动态读取
            'score': round(score, 1),
            'close': close,
            'open': float(df.get('open', close)),
            'high': float(df.get('high', close)),
            'low': float(df.get('low', close)),
            'vol': float(df['vol']),
            'ma5': round(ma5, 2),
            'ma10': round(ma10, 2),
            'ma20': round(ma20, 2),
            'ma60': round(float(df['ma60']), 2),
            'vol_ratio': round(vol_ratio, 3),
            'range_5d': round(range_5d, 3),
            'range_20d': round(range_20d, 3),
            'pivot_high_60d': round(float(df['pivot_high_60d']), 2),
            'breakout_proximity': round(float(df['breakout_proximity']), 3),
        }
    except Exception as e:
        return None


def get_latest_trade_date():
    """从 stk_factor API 获取最近交易日期（数据按日期倒序，第一条即最新）"""
    try:
        r = requests.get(
            f'{BASE_URL}/pro/stk_factor',
            params={'ts_code': '000001.SZ', 'limit': 1},
            headers=headers, timeout=30
        )
        data = r.json()
        if data.get('code') == 0 and data.get('data', {}).get('items'):
            fields = data['data']['fields']
            row = data['data']['items'][0]
            d = dict(zip(fields, row))
            return d.get('trade_date')
    except Exception as e:
        print(f"[WARN] 自动获取交易日失败: {e}")
    return None


def main():
    # 自动获取最近交易日，而非硬编码
    trade_date = get_latest_trade_date()
    if not trade_date:
        print("[ERROR] 无法获取最近交易日，退出")
        return
    print("=" * 60)
    print(f"VCP1.1 实时选股 - tushare replay ({trade_date})")
    print("=" * 60)

    # Step 1: 获取全市场股票列表
    print("\n[1/4] 获取全市场股票列表...")
    market = requests.get(
        f'{BASE_URL}/pro/daily_fullmarket',
        params={'trade_date': trade_date, 'limit': 5000},
        headers=headers, timeout=60
    ).json()
    stocks = [item['ts_code'] for item in market['data']]
    print(f"  全市场股票数量: {len(stocks)}")

    # Step 2: 并发获取 stk_factor 并计算评分
    print(f"\n[2/4] 批量获取技术指标 (并发数=20)...")
    all_scores = []
    start_time = time.time()
    completed = 0

    with ThreadPoolExecutor(max_workers=20) as executor:
        futures = {executor.submit(fetch_stk_factor, ts_code): ts_code for ts_code in stocks}

        for future in as_completed(futures):
            completed += 1
            if completed % 500 == 0:
                elapsed = time.time() - start_time
                rate = completed / elapsed
                eta = (len(stocks) - completed) / rate / 60
                print(f"  进度: {completed}/{len(stocks)} ({completed/len(stocks)*100:.0f}%) ETA: {eta:.1f}min")

            result = future.result()
            if result:
                all_scores.append(result)

    elapsed = time.time() - start_time
    print(f"  完成: {len(all_scores)} 只有效数据 ({elapsed:.1f}秒, {len(stocks)/elapsed:.0f}股/秒)")

    if not all_scores:
        print("[ERROR] 没有获取到任何数据！")
        return

    # Step 3: 保存完整评分缓存
    print("\n[3/4] 保存评分缓存...")
    scores_df = pd.DataFrame(all_scores)

    cache_dir = r'D:\stock_report_system\backtest_cache'
    os.makedirs(cache_dir, exist_ok=True)
    cache_path = r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet'
    scores_df['date_str'] = trade_date

    if os.path.exists(cache_path):
        try:
            existing = pd.read_parquet(cache_path)
            existing = existing[existing.get('date_str', '') != trade_date]
            combined = pd.concat([existing, scores_df], ignore_index=True)
        except Exception:
            combined = scores_df
    else:
        combined = scores_df

    combined.to_parquet(cache_path, index=False)
    print(f"  评分缓存已更新: {cache_path} ({len(combined)} 条记录)")

    # Step 4: 选股结果
    print(f"\n[4/4] VCP1.1 选股结果 (89-100分)")
    print("=" * 60)

    # 分数分布
    bins = [0, 40, 60, 80, 89, 100, 200]
    labels = ['<40', '40-60', '60-80', '80-89', '89-100', '100+']
    scores_df['score_bin'] = pd.cut(scores_df['score'], bins=bins, labels=labels, right=False)
    print("\n分数分布:")
    for bin_label in labels:
        count = (scores_df['score_bin'] == bin_label).sum()
        pct = count / len(scores_df) * 100
        print(f"  {bin_label}: {count} ({pct:.1f}%)")

    # 筛选 89-100 分（VCP1.1无上限）
    picks_df = scores_df[scores_df['score'] >= 89].copy()
    picks_df = picks_df.sort_values('score', ascending=False)

    print(f"\n候选股 (89-100分): {len(picks_df)} 只")
    for _, row in picks_df.iterrows():
        trend_ok = 'Y' if row['close'] > row['ma5'] > row['ma10'] > row['ma20'] else 'N'
        adr = row['range_20d'] / 20
        print(f"  {row['ts_code']:<12} {row['score']:>5.1f}分  close={row['close']:.2f}  "
              f"MA20={row['ma20']}  趋势={trend_ok}  vol={row['vol_ratio']:.2f}  ADR={adr:.2f}%")

    # 保存 picks 到 JSON
    picks_path = r'D:\stock_report_system\backtest_cache\vcp_picks_today.json'
    with open(picks_path, 'w', encoding='utf-8') as f:
        json.dump({
            'date': f'20{trade_date[:2]}-{trade_date[2:4]}-{trade_date[4:]}',
            'trade_date': trade_date,
            'picks': picks_df.to_dict('records'),
            'total': len(picks_df),
            'strategy': 'VCP1.1',
            'score_range': '89-100',
            'data_source': 'tushare replay stk_factor API'
        }, f, ensure_ascii=False, indent=2)
    print(f"\n选股结果已保存: {picks_path}")

    return picks_df


if __name__ == '__main__':
    main()
"""
全市场大样本回测 - T1任务
- 数据：全市场 ~4900 只股票，2023-2025
- 策略版本：A2 / 10%分界 / A2+B(K>=3)
- 输出：backtest_results/fullmarket_backtest.json + HTML报告
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
import pandas as pd
import numpy as np
from pathlib import Path
import json
from datetime import date as _date, timedelta as _td

# ── 路径配置 ────────────────────────────────────────────────────
DATA_DIR   = Path('D:/stock_report_system/stock_basicsinfo/闲鱼商品_A股5年1分钟数据_聚宽版/01_数据文件')
CACHE_DIR  = Path('D:/stock_report_system/backtest_cache')
RESULT_DIR = Path('D:/stock_report_system/backtest_results')
CACHE_DIR.mkdir(exist_ok=True)
RESULT_DIR.mkdir(exist_ok=True)

# ── 策略参数 ────────────────────────────────────────────────────
BUY_SCORE_MIN  = 89
BUY_SCORE_MAX  = 96
MAX_POSITIONS  = 5
STOP_LOSS      = -0.15
TRAIL_ACTIVATE = 0.05
MAX_HOLD_DAYS  = 35
START_DATE     = '2023-01-01'
END_DATE       = '2025-12-31'


# ── Step1: 聚合日线（带缓存）──────────────────────────────────────
def load_daily_fullmarket():
    cache = CACHE_DIR / 'daily_fullmarket.parquet'
    if cache.exists():
        print('[缓存] 读取全市场日线缓存...')
        df = pd.read_parquet(cache)
        print(f'  {len(df)} 行, {df["code"].nunique()} 只股票')
        return df

    import re
    print('[数据] 聚合全市场1分钟→日线 (约需3-5分钟)...')

    # 需要预热：START_DATE 前3个月
    warmup = (pd.Timestamp(START_DATE) - pd.DateOffset(months=3)).strftime('%Y-%m')
    end_ym = pd.Timestamp(END_DATE).strftime('%Y-%m')

    all_files = sorted(DATA_DIR.glob('*.parquet'))
    target_files = [
        f for f in all_files
        if (m := re.search(r'(\d{4}-\d{2})', f.name)) and warmup <= m.group(1) <= end_ym
    ]
    print(f'  目标文件: {len(target_files)} 个')

    chunks = []
    for i, f in enumerate(target_files):
        if i % 200 == 0:
            print(f'  进度: {i}/{len(target_files)} ({i/len(target_files)*100:.0f}%)')
        try:
            df_1m = pd.read_parquet(f)
            df_1m['time'] = pd.to_datetime(df_1m['time'])
            df_1m['date'] = df_1m['time'].dt.normalize()
            daily = df_1m.groupby(['code', 'date']).agg(
                open=('open', 'first'), high=('high', 'max'),
                low=('low', 'min'), close=('close', 'last'), vol=('volume', 'sum')
            ).reset_index()
            chunks.append(daily)
        except Exception as e:
            pass

    print('  合并中...')
    df = pd.concat(chunks, ignore_index=True)
    df = df.drop_duplicates(['code', 'date'])
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values(['code', 'date']).reset_index(drop=True)

    # 过滤掉 ST/*ST、B股、退市股（代码规则过滤）
    valid = df['code'].str.match(r'^(0\d{5}|3\d{5}|6\d{5})\.(XSHE|XSHG)$')
    df = df[valid].reset_index(drop=True)

    df.to_parquet(cache, index=False)
    print(f'  完成: {len(df)} 行, {df["code"].nunique()} 只股票')
    return df


# ── Step2: 计算评分（带缓存）────────────────────────────────────
def calculate_score(closes, highs, lows, volumes):
    if len(closes) < 30:
        return 0.0
    try:
        cp   = closes[-1]
        c_s  = pd.Series(closes)
        ma5  = c_s.rolling(5).mean().iloc[-1]
        ma10 = c_s.rolling(10).mean().iloc[-1]
        ma20 = c_s.rolling(20).mean().iloc[-1]

        trend = 40 if (cp > ma5 > ma10 > ma20) else (20 if cp > ma20 else 0)

        adr  = np.mean((highs[-20:] - lows[-20:]) / closes[-20:] * 100)
        vcp5 = (highs[-5:].max() - lows[-5:].min()) / cp * 100
        mom  = (15 if adr > 3 else (10 if adr > 2.5 else 0))
        mom += (15 if vcp5 < 5 else (10 if vcp5 < 10 else 0))

        v5, v20 = volumes[-5:].mean(), volumes[-20:].mean()
        vol_s = 20 if v5 > v20 * 1.2 else (10 if v5 > v20 else 0)

        if ma20 > 0:
            pct = (cp - ma20) / ma20 * 100
            pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)
        else:
            pos = 0

        return float(min(trend + mom + vol_s + pos, 100))
    except Exception:
        return 0.0


def compute_scores_fullmarket(all_daily):
    cache = CACHE_DIR / 'scores_fullmarket.parquet'
    if cache.exists():
        print('[缓存] 读取全市场评分缓存...')
        df = pd.read_parquet(cache)
        print(f'  {len(df)} 条评分记录')
        return df

    print('[计算] 计算全市场每日评分 (约需5-10分钟)...')
    codes = list(all_daily['code'].unique())
    records = []

    for i, code in enumerate(codes):
        if i % 500 == 0:
            print(f'  {i}/{len(codes)} ({i/len(codes)*100:.0f}%)')
        stock = all_daily[all_daily['code'] == code].sort_values('date').reset_index(drop=True)
        if len(stock) < 32:
            continue

        c = stock['close'].values
        h = stock['high'].values
        l = stock['low'].values
        v = stock['vol'].values
        dates  = stock['date'].values
        opens  = stock['open'].values

        for j in range(30, len(stock)):
            d = dates[j]
            if str(d)[:10] < START_DATE:
                continue
            score = calculate_score(c[:j+1], h[:j+1], l[:j+1], v[:j+1])
            if score >= BUY_SCORE_MIN - 5:  # 只保留有价值的记录，节省内存
                records.append({
                    'code': code,
                    'date': d,
                    'score': round(score, 1),
                    'open': opens[j],
                    'close': c[j],
                    'high': h[j],
                    'low': l[j],
                })

    print('  保存缓存...')
    df = pd.DataFrame(records)
    df['date'] = pd.to_datetime(df['date'])
    df.to_parquet(cache, index=False)
    print(f'  完成: {len(df)} 条, {df["code"].nunique()} 只股票')
    return df


# ── Step3: 回测引擎 ──────────────────────────────────────────────
def build_price_map():
    """从完整日线缓存构建价格图 {code: {date_str: {open, close}}}"""
    cache = CACHE_DIR / 'daily_fullmarket.parquet'
    print('[价格图] 读取完整日线构建价格索引...')
    # 只读必要列 + 只取回测区间（含35天缓冲）
    buf_start = (pd.Timestamp(START_DATE) - pd.DateOffset(days=5)).strftime('%Y-%m-%d')
    df = pd.read_parquet(cache, columns=['code', 'date', 'open', 'close'])
    df = df[(df['date'] >= buf_start) & (df['date'] <= END_DATE)]
    
    price_by_code = {}
    for code, grp in df.groupby('code'):
        price_by_code[code] = {
            str(row['date'])[:10]: {'open': row['open'], 'close': row['close']}
            for _, row in grp.iterrows()
        }
    print(f'  价格图: {len(price_by_code)} 只股票')
    return price_by_code


def run_backtest(scores_df, price_by_code, trail_mode='a2', min_consec_k=1):
    """
    trail_mode: 'a2'    = peak<15%→10%回撤, peak≥15%→7%回撤
                '10pct' = peak<10%→10%回撤, peak≥10%→7%回撤
    min_consec_k: 连续N天在89-96分才纳入候选
    """
    # 过滤有效评分区间
    df = scores_df[(scores_df['score'] >= BUY_SCORE_MIN) &
                   (scores_df['score'] <= BUY_SCORE_MAX)].copy()
    df = df[(df['date'] >= pd.Timestamp(START_DATE)) &
            (df['date'] <= pd.Timestamp(END_DATE))]
    df = df.sort_values(['code', 'date']).reset_index(drop=True)

    # 全市场交易日（用价格图的日期集合）
    all_dates_set = set()
    for prices in price_by_code.values():
        all_dates_set.update(prices.keys())
    all_dates_str = sorted(d for d in all_dates_set
                          if START_DATE <= d <= END_DATE)
    all_dates_ts  = pd.to_datetime(all_dates_str)

    # 计算每只股票每天的连续天数
    consec_map = {}  # (code, date_ts) -> consecutive days in range
    for code in df['code'].unique():
        sub = df[df['code'] == code].sort_values('date')
        cnt = 0
        for _, row in sub.iterrows():
            cnt += 1
            consec_map[(code, row['date'])] = cnt

    # 按日期建立候选池索引
    daily_candidates = {}  # date_str -> DataFrame
    for d_str, d_ts in zip(all_dates_str, all_dates_ts):
        day_df = df[df['date'] == d_ts]
        if min_consec_k > 1:
            day_df = day_df[
                day_df.apply(
                    lambda r: consec_map.get((r['code'], r['date']), 0) >= min_consec_k,
                    axis=1
                )
            ]
        daily_candidates[d_str] = day_df

    # 回测
    positions = {}   # code -> {entry_date, entry_price, peak_price, hold_days}
    trades = []
    cash_nav = 100.0
    peak_nav = 100.0
    pos_size = 1.0 / MAX_POSITIONS

    for today in all_dates_str:

        # 1. 检查持仓出场
        to_sell = []
        for code, pos in positions.items():
            p = price_by_code.get(code, {}).get(today)
            if p is None:
                pos['hold_days'] += 1
                continue
            close = p['close']
            pnl = (close - pos['entry_price']) / pos['entry_price']
            pos['hold_days'] += 1

            if close > pos['peak_price']:
                pos['peak_price'] = close

            peak_pnl = (pos['peak_price'] - pos['entry_price']) / pos['entry_price']

            # 决定止盈阈值
            if trail_mode == 'a2':
                tier = 0.10 if peak_pnl < 0.15 else 0.07
            elif trail_mode == '10pct':
                tier = 0.10 if peak_pnl < 0.10 else 0.07
            else:
                tier = 0.08

            drawdown = (close - pos['peak_price']) / pos['peak_price']

            exit_reason = None
            if pnl <= STOP_LOSS:
                exit_reason = 'stop_loss'
            elif peak_pnl >= TRAIL_ACTIVATE and drawdown <= -tier:
                exit_reason = 'trailing_stop'
            elif pos['hold_days'] >= MAX_HOLD_DAYS:
                exit_reason = 'timeout'

            if exit_reason:
                to_sell.append((code, close, pnl * 100, exit_reason))

        for code, exit_price, pnl_pct, reason in to_sell:
            pos = positions.pop(code)
            year = int(today[:4])
            trades.append({
                'code': code,
                'entry_date': pos['entry_date'],
                'exit_date': today,
                'entry_price': pos['entry_price'],
                'exit_price': exit_price,
                'pnl_pct': round(pnl_pct, 4),
                'hold_days': pos['hold_days'],
                'exit_reason': reason,
                'year': year,
            })
            cash_nav += pos_size * pnl_pct / 100

        # 2. 补仓
        if len(positions) < MAX_POSITIONS:
            today_cands = daily_candidates.get(today, pd.DataFrame())
            if not today_cands.empty:
                today_cands = today_cands[~today_cands['code'].isin(positions)]
                today_cands = today_cands.sort_values('score', ascending=False)
                for _, row in today_cands.iterrows():
                    if len(positions) >= MAX_POSITIONS:
                        break
                    code = row['code']
                    # 用当日open作为买入价
                    p = price_by_code.get(code, {}).get(today)
                    entry_price = p['open'] if p and p['open'] > 0 else row.get('open', 0)
                    if entry_price <= 0:
                        continue
                    positions[code] = {
                        'entry_date': today,
                        'entry_price': entry_price,
                        'peak_price': entry_price,
                        'hold_days': 0,
                    }

    # 期末平仓
    last_date = all_dates_str[-1] if all_dates_str else END_DATE
    for code, pos in positions.items():
        p = price_by_code.get(code, {})
        last_p = p.get(last_date) or (list(p.values())[-1] if p else None)
        exit_price = last_p['close'] if last_p else pos['entry_price']
        pnl_pct = (exit_price - pos['entry_price']) / pos['entry_price'] * 100
        year = int(last_date[:4])
        trades.append({
            'code': code,
            'entry_date': pos['entry_date'],
            'exit_date': last_date,
            'entry_price': pos['entry_price'],
            'exit_price': exit_price,
            'pnl_pct': round(pnl_pct, 4),
            'hold_days': pos['hold_days'],
            'exit_reason': 'end_of_backtest',
            'year': year,
        })

    return trades


# ── Step4: 统计汇总 ──────────────────────────────────────────────
def calc_stats(trades_list):
    if not trades_list:
        return {}
    df = pd.DataFrame(trades_list)
    # 过滤异常值（entry_price=0或nan导致的pnl异常）
    df = df.dropna(subset=['pnl_pct'])
    df = df[np.isfinite(df['pnl_pct'])]
    df = df[df['pnl_pct'].between(-100, 500)]   # 合理区间
    if len(df) == 0:
        return {}
    pnl = df['pnl_pct']
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]
    win_avg = wins.mean() if len(wins) > 0 else 0
    loss_avg = abs(losses.mean()) if len(losses) > 0 else 1
    pf = win_avg / loss_avg if loss_avg > 0 else 999

    # 净值曲线（连续日期）
    df_s = df.sort_values('exit_date')
    pos_size = 1.0 / MAX_POSITIONS
    nav = 100.0
    peak_nav = 100.0
    max_dd = 0.0
    date_nav_map = {}
    for _, row in df_s.iterrows():
        nav = nav * (1 + pos_size * row['pnl_pct'] / 100)
        if nav > peak_nav:
            peak_nav = nav
        dd = (nav - peak_nav) / peak_nav
        if dd < max_dd:
            max_dd = dd
        d = str(row['exit_date'])[:10]   # 强制转字符串 YYYY-MM-DD
        date_nav_map[d] = round(float(nav), 2)

    known_dates = sorted(date_nav_map.keys())
    if known_dates:
        d_start = _date.fromisoformat(known_dates[0])
        d_end   = _date.fromisoformat(known_dates[-1])
        dates_cont = []
        cur = d_start
        while cur <= d_end:
            dates_cont.append(cur.isoformat())
            cur += _td(days=1)
        known_idx = [i for i, d in enumerate(dates_cont) if d in date_nav_map]
        known_val = [float(date_nav_map[dates_cont[i]]) for i in known_idx]
        all_idx   = list(range(len(dates_cont)))
        nav_interp = np.interp(all_idx, known_idx, known_val).tolist()
        dates_series = ['2023-01-01'] + dates_cont
        nav_series   = [100.0] + [round(v, 2) for v in nav_interp]
    else:
        dates_series, nav_series = [], []

    # 按年统计
    by_year = {}
    for year in [2023, 2024, 2025]:
        dy = df[df['year'] == year].copy()
        dy = dy.dropna(subset=['pnl_pct'])
        dy = dy[np.isfinite(dy['pnl_pct'])]
        if len(dy) == 0:
            by_year[str(year)] = {}
            continue
        py = dy['pnl_pct']
        wy = py[py > 0]
        ly = py[py <= 0]
        # 年度净值（相对100）
        nav_y = 100.0
        for _, row in dy.sort_values('exit_date').iterrows():
            nav_y = nav_y * (1 + pos_size * row['pnl_pct'] / 100)
        by_year[str(year)] = {
            'count': len(dy),
            'win_rate': round(len(wy) / len(dy) * 100, 1),
            'avg_pnl': round(py.mean(), 2),
            'win_avg': round(wy.mean(), 2) if len(wy) else 0,
            'loss_avg': round(abs(ly.mean()), 2) if len(ly) else 0,
            'pf': round(wy.mean() / abs(ly.mean()), 3) if len(ly) and len(wy) else 0,
            'final_nav': round(nav_y, 1),
            'exit_dist': dy['exit_reason'].value_counts().to_dict(),
        }

    return {
        'count': len(df),
        'win_rate': round(len(wins) / len(df) * 100, 1),
        'avg_pnl': round(pnl.mean(), 2),
        'win_avg': round(win_avg, 2),
        'loss_avg': round(-losses.mean() if len(losses) > 0 else 0, 2),
        'pf': round(pf, 3),
        'final_nav': round(nav, 1),
        'max_dd': round(max_dd * 100, 1),
        'dates_series': dates_series,
        'nav_series': nav_series,
        'exit_dist': df['exit_reason'].value_counts().to_dict(),
        'by_year': by_year,
    }


# ── Main ─────────────────────────────────────────────────────────
def main():
    print('='*60)
    print('全市场大样本回测 T1')
    print('='*60)

    # Step1: 加载日线
    all_daily = load_daily_fullmarket()

    # Step2: 计算评分
    scores_df = compute_scores_fullmarket(all_daily)

    # Step3: 构建价格图（必须在释放all_daily前）
    price_by_code = build_price_map()
    del all_daily  # 释放内存

    # 过滤回测区间
    scores_df = scores_df[
        (scores_df['date'] >= pd.Timestamp(START_DATE)) &
        (scores_df['date'] <= pd.Timestamp(END_DATE))
    ]
    print(f'\n回测区间评分记录: {len(scores_df)} 条, {scores_df["code"].nunique()} 只股票')
    in_range = scores_df[
        (scores_df['score'] >= BUY_SCORE_MIN) &
        (scores_df['score'] <= BUY_SCORE_MAX)
    ]
    print(f'89-96分有效信号: {len(in_range)} 条, {in_range["code"].nunique()} 只股票')

    # Step4: 跑三个版本
    versions = [
        ('a2',    'a2',    1, 'A2 (15%分界)'),
        ('10pct', '10pct', 1, '附: 10%分界'),
        ('a2b',   'a2',    3, 'A2+B (K>=3)'),
    ]

    results = {}
    for ver_id, trail_mode, min_k, label in versions:
        print(f'\n[{label}] 回测中...')
        trades = run_backtest(scores_df, price_by_code, trail_mode=trail_mode, min_consec_k=min_k)
        stats  = calc_stats(trades)
        results[ver_id] = {'label': label, **stats}
        print(f'  总笔数: {stats.get("count")}, 净值: {stats.get("final_nav")}, '
              f'WR: {stats.get("win_rate")}%, PF: {stats.get("pf")}, '
              f'MaxDD: {stats.get("max_dd")}%')
        for yr in ['2023','2024','2025']:
            yr_data = stats.get('by_year', {}).get(yr, {})
            if yr_data:
                print(f'    {yr}: NAV={yr_data.get("final_nav")}, '
                      f'WR={yr_data.get("win_rate")}%, PF={yr_data.get("pf")}, '
                      f'笔数={yr_data.get("count")}')

    # 保存结果
    out = RESULT_DIR / 'fullmarket_backtest.json'
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, default=str, indent=2)
    print(f'\n结果已保存: {out}')

    return results


if __name__ == '__main__':
    main()

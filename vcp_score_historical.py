# -*- coding: utf-8 -*-
"""
VCP1.1 历史评分 - 使用 daily_fullmarket.parquet 原始数据重算
指定 TRADE_DATE，用该日期收盘的 raw OHLCV 数据计算 VCP1.1 评分
"""
import pandas as pd
import numpy as np
import json
import os

TRADE_DATE = '2026-04-08'


def calc_vcp_score(closes, highs, lows, volumes):
    """VCP1.1 评分算法 - 使用原始OHLCV数据"""
    if len(closes) < 30:
        return 0.0, {}

    cp = closes[-1]
    ma5 = pd.Series(closes).rolling(5).mean().iloc[-1]
    ma10 = pd.Series(closes).rolling(10).mean().iloc[-1]
    ma20 = pd.Series(closes).rolling(20).mean().iloc[-1]

    trend = 40 if (cp > ma5 > ma10 > ma20) else (20 if cp > ma20 else 0)

    adr = np.mean((highs[-20:] - lows[-20:]) / closes[-20:] * 100)
    vcp5 = (highs[-5:].max() - lows[-5:].min()) / cp * 100

    mom_adr = 15 if adr > 3 else (10 if adr > 2.5 else 0)
    mom_vcp = 15 if vcp5 < 5 else (10 if vcp5 < 10 else 0)
    mom = mom_adr + mom_vcp

    v5 = volumes[-5:].mean()
    v20 = volumes[-20:].mean()
    vol_ratio = v5 / v20 if v20 > 0 else 0
    vol_s = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)

    pct = (cp - ma20) / ma20 * 100 if ma20 > 0 else 0
    pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)

    score = float(min(trend + mom + vol_s + pos, 100))

    detail = {
        'trend': trend,
        'mom': mom,
        'mom_adr': mom_adr,
        'mom_vcp': mom_vcp,
        'vol_s': vol_s,
        'vol_ratio': round(vol_ratio, 3),
        'pos': pos,
        'pct_ma20': round(pct, 2),
        'adr': round(adr, 2),
        'vcp5': round(vcp5, 2),
    }

    return score, detail


def main():
    print("=" * 60)
    print(f"VCP1.1 历史评分 - {TRADE_DATE} (from daily_fullmarket.parquet)")
    print("=" * 60)

    # Read ALL daily data (full history)
    print("\n[1/3] 加载数据...")
    daily_df = pd.read_parquet(r'D:\stock_report_system\backtest_cache\daily_fullmarket.parquet')
    daily_df['date'] = pd.to_datetime(daily_df['date'])
    trade_date_ts = pd.Timestamp(TRADE_DATE)
    print(f"  总历史数据: {len(daily_df)} 条, 日期范围: {daily_df['date'].min().date()} ~ {daily_df['date'].max().date()}")

    # Filter target date
    df_date = daily_df[daily_df['date'] == trade_date_ts].copy()
    print(f"  {TRADE_DATE} 数据: {len(df_date)} 只股票")

    if len(df_date) == 0:
        print(f"[ERROR] {TRADE_DATE} 无数据！")
        return

    # Score each stock using its own 65-day history
    print(f"\n[2/3] 评分计算...")
    all_scores = []

    for _, row in df_date.iterrows():
        code = row['code']
        # Get 65 trading days history ending on TRADE_DATE
        stock_hist = daily_df[daily_df['code'] == code].sort_values('date')
        # Find position of TRADE_DATE using index
        date_series = stock_hist['date'].values
        code_series = stock_hist['code'].values

        # Find index of TRADE_DATE
        mask = (date_series == trade_date_ts)
        pos_list = np.where(mask)[0]
        if len(pos_list) == 0:
            continue
        pos = pos_list[0]

        # Need 30+ days before (for MA20)
        if pos < 29:
            continue

        # Get last 65 days (or available)
        lookback = min(65, pos + 1)
        start_pos = pos - lookback + 1
        stock_window = stock_hist.iloc[start_pos:pos + 1]

        if len(stock_window) < 30:
            continue

        closes = stock_window['close'].values.astype(float)
        highs = stock_window['high'].values.astype(float)
        lows = stock_window['low'].values.astype(float)
        volumes = stock_window['vol'].values.astype(float)

        latest = stock_window.iloc[-1]

        score, detail = calc_vcp_score(closes, highs, lows, volumes)

        all_scores.append({
            'ts_code': code,
            'score': round(score, 1),
            'close': round(float(latest['close']), 2),
            'open': round(float(latest['open']), 2),
            'high': round(float(latest['high']), 2),
            'low': round(float(latest['low']), 2),
            'vol': round(float(latest['vol']), 2),
            **detail
        })

    scores_df = pd.DataFrame(all_scores)
    print(f"  评分完成: {len(scores_df)} 只有评分数据")

    # Score distribution
    bins = [0, 40, 60, 80, 85, 89, 100, 200]
    labels = ['<40', '40-60', '60-80', '80-85', '85-89', '89-100', '100+']
    scores_df['bin'] = pd.cut(scores_df['score'], bins=bins, labels=labels, right=False)
    print("\n分数分布:")
    for label in labels:
        cnt = (scores_df['bin'] == label).sum()
        pct = cnt / len(scores_df) * 100
        if cnt > 0:
            print(f"  {label}: {cnt} ({pct:.1f}%)")

    # Filter 80+
    df_80plus = scores_df[scores_df['score'] >= 80].sort_values('score', ascending=False)
    print(f"\n80+ 候选股: {len(df_80plus)} 只")
    print(f"89+ 候选股: {len(df_80plus[df_80plus['score'] >= 89])} 只")

    # Top 10
    print("\nTop 10:")
    for _, row in df_80plus.head(10).iterrows():
        print(f"  {row['ts_code']:<12} score={row['score']:>5.1f} | "
              f"trend={row['trend']:>2} mom={row['mom']:>2}({row['mom_adr']}+{row['mom_vcp']}) "
              f"vol={row['vol_s']:>2}({row['vol_ratio']}) pos={row['pos']:>2} | "
              f"close={row['close']:.2f} adr={row['adr']}% vcp5={row['vcp5']}%")

    # Save HTML
    print(f"\n[3/3] 生成报告...")
    output_path = rf'D:\stock_report_system\vcp11_report_{TRADE_DATE.replace("-","")}.html'
    _save_html(df_80plus, TRADE_DATE, output_path)
    print(f"报告已保存: {output_path}")

    return df_80plus


def _save_html(df, trade_date, output_path):
    """Save HTML report"""
    name_map = {}
    try:
        import requests
        BASE_URL = "https://ai-tool.indevs.in/tushare"
        API_KEY = "huanghanchi"
        headers = {"X-API-Key": API_KEY}
        resp = requests.get(
            f"{BASE_URL}/pro/stock_basic",
            params={"trade_date": trade_date.replace("-", ""), "limit": 5000},
            headers=headers, timeout=120,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get('data'):
                for item in data['data']:
                    name_map[item['ts_code']] = item['name']
    except Exception as e:
        print(f"  [WARN] 获取股票名称失败: {e}")

    if len(df) > 0 and 'ts_code' in df.columns:
        df = df.copy()
        df['name'] = df['ts_code'].map(lambda x: name_map.get(x, ''))

    rows_html = ""
    for _, row in df.iterrows():
        score_class = 'score-high' if row['score'] >= 89 else ('score-mid' if row['score'] >= 85 else 'score-low')
        rows_html += f"""
<tr>
  <td>{row['ts_code']}</td>
  <td><span class="name-tag">{row.get('name', '')}</span></td>
  <td class="{score_class}">{row['score']}</td>
  <td class="price">{row['close']}</td>
  <td style="color:#00bfff">{row['trend']}<span class="sub">/40</span></td>
  <td style="color:#ff6b6b">{row['mom']}<span class="sub">/30</span><br><span class="sub">ADR={row['adr']}%({row['mom_adr']}) VCP5={row['vcp5']}%({row['mom_vcp']})</span></td>
  <td style="color:#51cf66">{row['vol_s']}<span class="sub">/20</span><br><span class="sub">x{row['vol_ratio']}</span></td>
  <td style="color:#ffd43b">{row['pos']}<span class="sub">/10</span><br><span class="sub">%MA20={row['pct_ma20']}%</span></td>
</tr>
"""

    no_picks = """
<div style="text-align:center; padding: 48px; background: #1a2332; border-radius: 16px; margin: 24px 0; border: 1px solid #2d3748;">
  <div style="font-size: 48px; margin-bottom: 16px;">📊</div>
  <h2 style="color: #f0b90b; margin-bottom: 8px;">No 80+ Candidates</h2>
  <p style="color: #8899a6; font-size: 14px;">No stocks scored 80 or above on this date</p>
</div>
""" if len(df) == 0 else ""

    table_html = f"""
<div class="table-wrap">
<table>
<thead>
<tr><th>Code</th><th>Name</th><th>Score</th><th>Price</th><th>Trend/40</th><th>Mom/30</th><th>Vol/20</th><th>Pos/10</th></tr>
</thead>
<tbody>
{rows_html}
</tbody>
</table>
</div>
""" if len(df) > 0 else ""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>VCP1.1 Historical Report {trade_date}</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #0f1419; color: #e7e9ea; min-height: 100vh; padding: 24px; }}
.header {{ text-align: center; margin-bottom: 32px; padding: 24px; background: linear-gradient(135deg, #1a2332 0%, #2d3748 100%); border-radius: 16px; border: 1px solid #2d3748; }}
.header h1 {{ font-size: 28px; font-weight: 700; color: #f0b90b; margin-bottom: 8px; }}
.header p {{ color: #8899a6; font-size: 14px; }}
.meta {{ display: flex; justify-content: center; gap: 32px; margin-top: 16px; flex-wrap: wrap; }}
.meta-item {{ text-align: center; }}
.meta-value {{ font-size: 24px; font-weight: 700; color: #f0b90b; }}
.meta-label {{ font-size: 12px; color: #8899a6; margin-top: 4px; }}
.table-wrap {{ overflow-x: auto; border-radius: 12px; border: 1px solid #2d3748; margin-top: 24px; }}
table {{ width: 100%; border-collapse: collapse; min-width: 700px; }}
thead {{ background: #1a2332; }}
th {{ padding: 14px 12px; text-align: left; font-size: 12px; font-weight: 600; color: #8899a6; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid #2d3748; white-space: nowrap; }}
td {{ padding: 14px 12px; font-size: 13px; border-bottom: 1px solid #192734; white-space: nowrap; }}
tr:last-child td {{ border-bottom: none; }}
tr:hover {{ background: #1a2744; }}
.score-high {{ color: #f0b90b; font-weight: 700; font-size: 16px; }}
.score-mid {{ color: #e7e9ea; font-weight: 600; }}
.score-low {{ color: #8899a6; }}
.sub {{ font-size: 11px; opacity: 0.7; }}
.price {{ font-weight: 700; color: #e7e9ea; font-size: 15px; }}
.name-tag {{ display: inline-block; padding: 2px 8px; background: rgba(240,185,11,0.15); border-radius: 4px; color: #f0b90b; font-size: 12px; font-weight: 600; }}
.legend {{ display: flex; justify-content: center; gap: 24px; margin-bottom: 24px; flex-wrap: wrap; }}
.legend-item {{ display: flex; align-items: center; gap: 8px; font-size: 13px; color: #8899a6; }}
.legend-color {{ width: 12px; height: 12px; border-radius: 3px; }}
.legend-trend {{ background: #00bfff; }}
.legend-mom {{ background: #ff6b6b; }}
.legend-vol {{ background: #51cf66; }}
.legend-pos {{ background: #ffd43b; }}
.footer {{ text-align: center; margin-top: 24px; color: #4a5568; font-size: 12px; }}
</style>
</head>
<body>
<div class="header">
  <h1>VCP1.1 Historical Report</h1>
  <p>Date: {trade_date} | Strategy: VCP1.1 [Score 80-100] | Data: daily_fullmarket.parquet raw OHLCV</p>
  <div class="meta">
    <div class="meta-item"><div class="meta-value">{len(df)}</div><div class="meta-label">80+ Candidates</div></div>
    <div class="meta-item"><div class="meta-value">{len(df[df['score'] >= 89]) if len(df) > 0 else 0}</div><div class="meta-label">89+ (PASS)</div></div>
    <div class="meta-item"><div class="meta-value">{df['score'].max() if len(df) > 0 else 0}</div><div class="meta-label">Max Score</div></div>
  </div>
</div>
<div class="legend">
  <div class="legend-item"><div class="legend-color legend-trend"></div>Trend (40)</div>
  <div class="legend-item"><div class="legend-color legend-mom"></div>Momentum (30)</div>
  <div class="legend-item"><div class="legend-color legend-vol"></div>Volume (20)</div>
  <div class="legend-item"><div class="legend-color legend-pos"></div>Position (10)</div>
</div>
{no_picks}
{table_html}
<div class="footer">
<p>VCP1.1 Strategy | Mia & Rocky Team | Calculated from raw OHLCV on {trade_date}</p>
<p>NOT from stk_factor API | This is TRUE historical scoring using 65-day raw data</p>
</div>
</body>
</html>"""

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)


if __name__ == '__main__':
    main()

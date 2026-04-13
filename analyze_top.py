# -*- coding: utf-8 -*-
import pandas as pd

df = pd.read_parquet(r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet')
df = df[df['date_str'] == '20260410']
df = df.sort_values('score', ascending=False)

print("=== Top 10 最高分股票 ===")
for _, row in df.head(10).iterrows():
    close = row['close']
    ma5 = row['ma5']
    ma10 = row['ma10']
    ma20 = row['ma20']
    vol_ratio = row['vol_ratio']
    range_5d = row['range_5d']
    range_20d = row['range_20d']
    adr = range_20d / 20

    trend = 40 if (close > ma5 > ma10 > ma20) else (20 if close > ma20 else 0)
    mom = (15 if adr > 3 else (10 if adr > 2.5 else 0)) + (15 if range_5d < 5 else (10 if range_5d < 10 else 0))
    vol_s = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)
    pct = (close - ma20) / ma20 * 100 if ma20 > 0 else 0
    pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)

    calc = trend + mom + vol_s + pos

    print(f"{row['ts_code']:<12} score={row['score']:>6.1f}(calc={calc:>3}) | trend={trend:>2} mom={mom:>2} vol={vol_s:>2} pos={pos:>2} | close={close:.2f} ma5={ma5:.2f} ma10={ma10:.2f} ma20={ma20:.2f} | adr={adr:.2f}% range5d={range_5d:.2f}% vol_ratio={vol_ratio:.2f} pct={pct:.2f}%")

print("\n=== 分数分布统计 ===")
bins = [0, 40, 50, 60, 70, 80, 85, 90, 95, 100, 200]
labels = ['0-40','40-50','50-60','60-70','70-80','80-85','85-90','90-95','95-100','100+']
df['bin'] = pd.cut(df['score'], bins=bins, labels=labels)
for label in labels:
    cnt = (df['bin'] == label).sum()
    if cnt > 0:
        print(f"  {label}: {cnt}")

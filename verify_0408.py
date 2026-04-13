"""VCP1.1 验证 - 目标日期 2026-04-08"""
import requests, pandas as pd, numpy as np, time
import sys; sys.stdout.reconfigure(encoding='utf-8')

BASE_URL = 'https://ai-tool.indevs.in/tushare'
API_KEY = 'huanghanchi'
headers = {'X-API-Key': API_KEY}

def get_daily_range(ts_code, start_date, end_date, limit=70):
    r = requests.get(f'{BASE_URL}/pro/daily',
        params={'ts_code': ts_code, 'start_date': start_date,
                'end_date': end_date, 'limit': limit},
        headers=headers, timeout=30)
    d = r.json()
    if d.get('code') != 0:
        print(f"  API error: {d.get('msg')}")
        return None
    data = d['data']
    # Handle both list (no date filter) and dict {fields, items} (with date filter)
    if isinstance(data, list):
        items = data
        fields = ['ts_code','trade_date','open','high','low','close','pre_close','change','pct_chg','vol','amount']
    else:
        items = data.get('items', [])
        fields = data.get('fields', [])
    if not items:
        return None
    df = pd.DataFrame(items, columns=fields)
    for c in ['open','high','low','close','vol']:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df['trade_date'] = df['trade_date'].astype(str)
    return df.sort_values('trade_date').reset_index(drop=True)

def calc_vcp_score(df):
    """VCP1.1 白皮书公式 - 纯原始 OHLCV"""
    n = len(df)
    if n < 30:
        return None
    close = df['close'].iloc[-1]
    ma5  = df['close'].iloc[-5:].mean()
    ma10 = df['close'].iloc[-10:].mean()
    ma20 = df['close'].iloc[-20:].mean()
    hl = (df['high'] - df['low']) / df['close']
    adr = hl.tail(20).mean() * 100
    hl5 = hl.tail(5)
    vcp5 = (hl5.max() - hl5.min()) / hl5.mean() * 100 if hl5.mean() > 0 else 0
    v5  = df['vol'].iloc[-5:].mean()
    v20 = df['vol'].iloc[-20:].mean()
    vol_ratio = v5 / v20 if v20 > 0 else 0
    pct = (close - ma20) / ma20 * 100
    trend = 40 if (close > ma5 > ma10 > ma20) else (20 if close > ma20 else 0)
    mom_adr = 15 if adr > 3 else (10 if adr > 2.5 else 0)
    mom_vcp = 15 if vcp5 < 5 else (10 if vcp5 < 10 else 0)
    mom = mom_adr + mom_vcp
    vol_s = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)
    pos = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)
    return {
        'ts_code': df['ts_code'].iloc[-1],
        'trade_date': df['trade_date'].iloc[-1],
        'n_days': n,
        'close': round(close, 2),
        'ma5': round(ma5,2), 'ma10': round(ma10,2), 'ma20': round(ma20,2),
        'adr': round(adr,3), 'vcp5': round(vcp5,3),
        'vol_ratio': round(vol_ratio,3), 'pct': round(pct,2),
        'trend': trend, 'mom_adr': mom_adr, 'mom_vcp': mom_vcp, 'mom': mom,
        'vol_s': vol_s, 'pos': pos, 'score': trend+mom+vol_s+pos,
    }

STOCKS = [
    ('300035.SZ','中科电气',  95),
    ('605228.SH','神通科技',  95),
    ('688218.SH','江苏北人',  95),
    ('300050.SZ','世纪鼎利',  95),
    ('300813.SZ','泰林生物',  95),
    ('002039.SZ','黔源电力',  90),
]

print("=" * 90)
print("VCP1.1 验证 | 目标日期: 2026-04-08")
print("=" * 90)
for ts, name, claimed in STOCKS:
    df = get_daily_range(ts, '20260101', '20260408')
    if df is None or len(df) < 30:
        print(f"\n{ts}: 数据不足 (got {len(df) if df is not None else 0} rows)")
        continue
    v = calc_vcp_score(df)
    diff = v['score'] - claimed
    flag = '✅' if abs(diff) <= 5 else '❌'
    print(f"\n{flag} {ts} {name}  (历史数据天数: {v['n_days']})")
    print(f"   截止日期: {v['trade_date']}  收盘: {v['close']}")
    print(f"   MA5={v['ma5']}  MA10={v['ma10']}  MA20={v['ma20']}")
    print(f"   ADR={v['adr']}%  VCP5={v['vcp5']}%  量比={v['vol_ratio']}  距MA20={v['pct']}%")
    print(f"   trend={v['trend']}  mom={v['mom']}({v['mom_adr']}+{v['mom_vcp']})  vol={v['vol_s']}  pos={v['pos']}")
    print(f"   => VCP1.1评分: {v['score']}  |  昨日声称: {claimed}  |  差异: {diff:+.0f}分")
    time.sleep(0.15)

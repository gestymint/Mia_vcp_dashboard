"""
VCP1.1 白皮书公式 vs stk_factor API vcp_score 对比
数据日期: 20260408
用 raw daily 数据，按白皮书公式逐字段计算
"""
import requests, pandas as pd, numpy as np, time

BASE_URL = 'https://ai-tool.indevs.in/tushare'
API_KEY = 'huanghanchi'
headers = {'X-API-Key': API_KEY}

def get_daily(ts_code, start, end):
    r = requests.get(f'{BASE_URL}/pro/daily',
        params={'ts_code': ts_code, 'start_date': start, 'end_date': end, 'limit': 100},
        headers=headers, timeout=30)
    d = r.json()
    if d.get('code') != 0:
        return None
    df = pd.DataFrame(d['data']['items'],
        columns=['ts_code','trade_date','open','high','low','close','pre_close','change','pct_chg','vol','amount'])
    for c in ['open','high','low','close','vol']:
        df[c] = df[c].astype(float)
    df['trade_date'] = df['trade_date'].astype(str)
    return df.sort_values('trade_date').reset_index(drop=True)

def calc_from_ohlcv(df):
    """VCP1.1 白皮书公式 - 逐字段手写"""
    df = df.tail(65).copy()
    n = len(df)
    close = df['close'].iloc[-1]

    # MA
    ma5  = df['close'].iloc[-5:].mean()
    ma10 = df['close'].iloc[-10:].mean()
    ma20 = df['close'].iloc[-20:].mean() if n >= 20 else np.nan

    # ADR: mean((H-L)/C) over 20 days, expressed as %
    dr = (df['high'] - df['low']) / df['close']   # Series
    adr = dr.tail(20).mean() * 100                 # in % (白皮书定义)

    # vcp5: (5日最大(H-L)/C - 5日最小(H-L)/C) / 5日均值 * 100
    dr5 = dr.tail(5)
    vcp5 = (dr5.max() - dr5.min()) / dr5.mean() * 100 if dr5.mean() > 0 else 0

    # vol_ratio: 5日均量 / 20日均量
    v5 = df['vol'].iloc[-5:].mean()
    v20 = df['vol'].iloc[-20:].mean()
    vol_ratio = v5 / v20 if v20 > 0 else 0

    # 距MA20 pct
    pct = (close - ma20) / ma20 * 100 if ma20 > 0 else 0

    # 评分 (白皮书公式)
    trend   = 40 if (close > ma5 > ma10 > ma20) else (20 if close > ma20 else 0)
    mom_adr = 15 if adr > 3 else (10 if adr > 2.5 else 0)
    mom_vcp = 15 if vcp5 < 5 else (10 if vcp5 < 10 else 0)
    mom     = mom_adr + mom_vcp
    vol_s   = 20 if vol_ratio > 1.2 else (10 if vol_ratio > 1 else 0)
    pos     = 10 if 5 < pct < 20 else (5 if 0 < pct < 30 else 0)
    score   = trend + mom + vol_s + pos

    return {
        'close': round(close, 2),
        'ma5': round(ma5, 2), 'ma10': round(ma10, 2), 'ma20': round(ma20, 2),
        'adr': round(adr, 3),     # *这是白皮书定义的 ADR*
        'vcp5': round(vcp5, 3),
        'vol_ratio': round(vol_ratio, 3),
        'pct': round(pct, 2),
        'trend': trend, 'mom_adr': mom_adr, 'mom_vcp': mom_vcp, 'mom': mom,
        'vol_s': vol_s, 'pos': pos,
        'score': score,
    }

def get_api_fields(ts_code):
    """获取 stk_factor API 字段值"""
    r = requests.get(f'{BASE_URL}/pro/stk_factor',
        params={'ts_code': ts_code, 'limit': 5}, headers=headers, timeout=30)
    d = r.json()
    if d.get('code') != 0:
        return None
    for row in d['data']['items']:
        dd = dict(zip(d['data']['fields'], row))
        if str(dd.get('trade_date')) == '20260408':
            return dd
    return None

STOCKS = [
    ('300035.SZ', '中科电气',  95),
    ('605228.SH', '神通科技',  95),
    ('688218.SH', '江苏北人',  95),
    ('300050.SZ', '世纪鼎利',  95),
    ('300813.SZ', '泰林生物',  95),
    ('002039.SZ', '黔源电力',  90),
]

print("=" * 95)
print("VCP1.1 真实评分验证 | 数据日期: 20260408")
print("对比: (A) daily原始数据+白皮书公式  vs  (B) stk_factor API vcp_score  vs  (C) 昨日声称")
print("=" * 95)

for ts, name, claimed in STOCKS:
    df = get_daily(ts, '20260101', '20260408')
    api = get_api_fields(ts)

    if df is None or len(df) < 30:
        print(f"\n{ts} {name}: 数据不足")
        continue

    v = calc_from_ohlcv(df)

    print(f"\n--- {ts} {name} ---")
    print(f"  [白皮书公式计算]")
    print(f"    MA5={v['ma5']}  MA10={v['ma10']}  MA20={v['ma20']}  close={v['close']}")
    print(f"    ADR={v['adr']}%  (mean((H-L)/C)*100, 20日均值)")
    print(f"    vcp5={v['vcp5']}%  (5日紧密度)")
    print(f"    vol_ratio={v['vol_ratio']}  距MA20={v['pct']}%")
    print(f"    trend={v['trend']}  mom={v['mom']}({v['mom_adr']}+{v['mom_vcp']})  vol={v['vol_s']}  pos={v['pos']}")
    print(f"    => 白皮书评分: {v['score']}")

    if api:
        api_score = api.get('vcp_score', 'N/A')
        api_ma5 = api.get('ma5', 'N/A')
        api_range20 = api.get('range_20d', 'N/A')
        api_range5 = api.get('range_5d', 'N/A')
        api_vol = api.get('volume_ratio', 'N/A')
        print(f"  [stk_factor API]")
        print(f"    range_20d={api_range20}  range_5d={api_range5}  vol_ratio={api_vol}")
        print(f"    ma5={api_ma5}  API vcp_score={api_score}")
        print(f"    => API与白皮书 ADR 差异: 白皮书={v['adr']}%  API={api_range20}")
        print(f"    => 评分: 白皮书={v['score']}  API={api_score}  昨日声称={claimed}")
        print(f"    => 昨日声称与白皮书差异: {v['score']-claimed:+.0f}分")
    time.sleep(0.2)

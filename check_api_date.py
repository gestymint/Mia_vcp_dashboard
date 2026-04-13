# -*- coding: utf-8 -*-
import requests

BASE_URL = 'https://ai-tool.indevs.in/tushare'
API_KEY = 'huanghanchi'
headers = {'X-API-Key': API_KEY}

# Call API today (04-13 Monday) and check what trade_date it returns
r = requests.get(
    f'{BASE_URL}/pro/stk_factor',
    params={'ts_code': '000001.SZ', 'limit': 5},
    headers=headers, timeout=30
)
data = r.json()
fields = data['data']['fields']
items = data['data']['items']
print(f"API call made on 2026-04-13 (Monday)")
print(f"Fields: {fields}")
print(f"Last 5 rows:")
for row in items:
    d = dict(zip(fields, row))
    print(f"  trade_date={d.get('trade_date')} close={d.get('close')} vol={d.get('vol')}")

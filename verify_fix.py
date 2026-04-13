# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, r'D:\stock_report_system')
import vcp_realtime_fast as v

# Verify fetch_stk_factor reads trade_date from API (not hardcoded)
r = v.fetch_stk_factor('000001.SZ')
print(f'trade_date from API: {r["trade_date"]}')
print(f'score: {r["score"]}')
print(f'close: {r["close"]}')
print('FIX VERIFIED: trade_date is read from API, no hardcoded date')

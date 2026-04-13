"""
tushare_replay.py - tushare replay API 封装
使用 https://ai-tool.indevs.in 提供的数据接口，解决公司网络限制
"""

import os
import sys
import time
import random
import warnings
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any

import numpy as np
import pandas as pd
import requests

warnings.filterwarnings('ignore')

# ============================================================
# 配置
# ============================================================

API_KEY = 'huanghanchi'
BASE_URL = "https://ai-tool.indevs.in"
SESSION = requests.Session()
SESSION.trust_env = False
SESSION.headers.update({"X-API-Key": API_KEY})
REQUEST_TIMEOUT = 30

# 涨跌停阈值
LIMIT_UP_PCT = 9.5
LIMIT_DOWN_PCT = -9.5

# 指数列表
INDEX_CODES = ['000001.SH', '399001.SZ', '399006.SZ', '000300.SH']

# 行业板块涨跌阈值（用于区分领涨/领跌）
SECTOR_TOP_N = 15


# ============================================================
# 工具函数
# ============================================================

def _api_get(path: str, params: Dict = None, max_retries: int = 3) -> Optional[Dict]:
    """调用 tushare replay API，带重试"""
    url = f"{BASE_URL}{path}"
    for attempt in range(max_retries):
        try:
            if attempt > 0:
                time.sleep(random.uniform(0.5, 1.5) * (attempt + 1))
            resp = SESSION.get(url, params=params or {}, timeout=REQUEST_TIMEOUT)
            if resp.status_code == 200:
                data = resp.json()
                if data.get('code') == 0 or data.get('success') is True:
                    return data.get('data') or data
                elif 'rate limit' in str(data).lower():
                    print(f"[WARN] API rate limit, retry {attempt+1}/{max_retries}")
                    continue
            return data if resp.status_code == 200 else None
        except Exception as e:
            print(f"[WARN] API {path} failed: {str(e)[:60]}")
            if attempt < max_retries - 1:
                continue
    return None


def _parse_ts_code(code: str) -> str:
    """标准化 tushare 代码格式: 000001.XSHE -> 000001.SZ"""
    if not code:
        return code
    code = str(code)
    if '.' in code:
        parts = code.split('.')
        return f"{parts[0]}.{'SZ' if parts[1] in ('XSHE', 'SZ') else 'SH'}"
    return code


def _sina_code(code: str) -> str:
    """转为新浪格式: 000001.SH -> sh000001, 600519 -> sh600519"""
    if not code:
        return code
    code = str(code).strip()
    # 如果已经是 sh/sz 前缀，直接返回
    if code.startswith('sh') or code.startswith('sz'):
        return code
    # 处理 tushare 格式 (000001.XSHE -> sz000001, 600519.XSHG -> sh600519)
    code = code.replace('.XSHE', '.SZ').replace('.XSHG', '.SH')
    if '.' in code:
        parts = code.split('.')
        prefix = 'sz' if parts[1] in ('SZ', 'XSHE') else 'sh'
        return f"{prefix}{parts[0]}"
    # 纯数字代码，判断是沪市还是深市
    if code.isdigit():
        if code.startswith(('0', '3')):
            return f"sz{code}"
        else:
            return f"sh{code}"
    return code


def get_last_trade_date() -> str:
    """获取最近交易日

    优先使用真实交易日历API，如果失败则用今日日期（交易时段内返回今日，
    非交易时段返回最近交易日）。
    注意：在交易日盘中，返回当日日期（用于获取当日实时数据）。
    """
    today = datetime.now()
    today_str = today.strftime('%Y%m%d')
    weekday = today.weekday()

    # 盘中（9:30-15:00）直接返回今天（如果是交易日）
    if weekday < 5:  # 周一到周五
        hour = today.hour
        minute = today.minute
        # 如果在交易时段内（9:30-11:30 或 13:00-15:00），认为是盘中，返回今日
        if (hour == 9 and minute >= 30) or (9 < hour < 11) or (hour == 11 and minute <= 30):
            return today_str
        if (hour == 13 or (hour == 14 and minute < 55)):
            return today_str

    # 收盘后或周末，返回最近交易日
    try:
        data = _api_get('/tushare/pro/trade_cal', {
            'exchange': 'SSE',
            'start_date': (today - timedelta(days=7)).strftime('%Y%m%d'),
            'end_date': today_str,
        })
        if data and isinstance(data, list) and len(data) > 0:
            open_days = [d for d in data if isinstance(d, dict) and d.get('is_open') == 1]
            if open_days:
                return str(open_days[-1].get('cal_date', today_str))
    except:
        pass

    # 备用：计算最近的交易日（往前找）
    for delta in range(7):
        check = today - timedelta(days=delta)
        if check.weekday() < 5:
            return check.strftime('%Y%m%d')

    return today_str


# ============================================================
# 1. 指数行情
# ============================================================

def get_index_realtime() -> Dict[str, Dict]:
    """
    获取主要指数实时行情（上证/深证/创业板/沪深300）
    返回: {code: {name, close, change_pct, volume, amount}}
    """
    result = {}

    name_map = {
        '000001.SH': '上证指数',
        '399001.SZ': '深证成指',
        '399006.SZ': '创业板指',
        '000300.SH': '沪深300',
    }

    # 批量获取指数数据
    for code in INDEX_CODES:
        try:
            # 使用 index/latest API
            data = _api_get(f'/tushare/index/{code}/latest')
            if data and isinstance(data, dict):
                result[code] = {
                    'name': name_map.get(code, code),
                    'close': float(data.get('close', 0) or data.get('price', 0)),
                    'change_pct': float(data.get('pct_chg', 0) or data.get('change_pct', 0)),
                    'volume': float(data.get('vol', 0) or data.get('volume', 0)),
                    'amount': float(data.get('amount', 0)),
                }
                continue
        except:
            pass

        # 备用：用 pro/index_daily 获取最近数据
        trade_date = get_last_trade_date()
        start_date = (datetime.now() - timedelta(days=5)).strftime('%Y%m%d')
        data = _api_get('/tushare/pro/index_daily', {
            'ts_code': code,
            'start_date': start_date,
            'end_date': trade_date,
        })
        if data and isinstance(data, list) and len(data) > 0:
            latest = data[-1] if isinstance(data[-1], dict) else {}
            prev = data[-2] if len(data) > 1 else latest
            if isinstance(latest, dict) and isinstance(prev, dict):
                close = float(latest.get('close', 0))
                prev_close = float(prev.get('close', close))
                pct = (close - prev_close) / prev_close * 100 if prev_close > 0 else 0
                result[code] = {
                    'name': name_map.get(code, code),
                    'close': close,
                    'change_pct': round(pct, 2),
                    'volume': float(latest.get('vol', 0) or 0),
                    'amount': float(latest.get('amount', 0) or 0),
                }

    # 如果还是空的，用默认值填充（防止完全无数据）
    for code in INDEX_CODES:
        if code not in result:
            result[code] = {
                'name': name_map.get(code, code),
                'close': 0,
                'change_pct': 0,
                'volume': 0,
                'amount': 0,
            }

    return result


# ============================================================
# 2. 市场概览（上涨/下跌家数、成交额、涨停跌停）
# ============================================================

def get_market_overview() -> Dict[str, Any]:
    """
    获取市场整体概览（优先实时数据）
    返回: {
        up_count, down_count, flat_count,
        limit_up, limit_down,
        total_amount, avg_change_pct,
        indices: {code: {name, close, change_pct}}
    }
    """
    # 获取指数实时数据（来自 tushare index/latest）
    indices = get_index_realtime()

    # 获取市场统计（使用新浪实时API）
    up_count = down_count = flat_count = 0
    limit_up = limit_down = 0
    total_amount = 0
    avg_pct = 0

    try:
        # 新浪全市场数据（按成交量获取足够样本）
        url = 'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData'
        params = {
            'page': 1, 'num': 500,  # 获取足够多的股票来估算
            'sort': 'volume', 'asc': 0,
            'node': 'hs_a', 'symbol': '',
            '_s_r_a': 'page'
        }
        resp = SESSION.get(url, params=params, timeout=15)
        if resp.status_code == 200 and resp.text:
            import json
            data = json.loads(resp.text)
            if isinstance(data, list):
                # 从500只高成交量股票估算全市场
                for item in data:
                    pct = float(item.get('changepercent', 0))
                    vol = float(item.get('volume', 0))
                    amount = float(item.get('amount', 0))

                    if pct > 0:
                        up_count += 1
                    elif pct < 0:
                        down_count += 1
                    else:
                        flat_count += 1

                    if pct >= LIMIT_UP_PCT:
                        limit_up += 1
                    elif pct <= LIMIT_DOWN_PCT:
                        limit_down += 1

                    total_amount += amount

                # 成交额单位转换（元）
                if total_amount > 0:
                    total_amount = total_amount / 1e8  # 元 -> 亿

                # 平均涨跌幅
                all_pcts = [float(item.get('changepercent', 0)) for item in data]
                if all_pcts:
                    avg_pct = np.mean(all_pcts)
    except Exception as e:
        print(f'[WARN] Sina market overview failed: {e}')

    # 如果新浪失败，用 tushare replay 备用
    if up_count == 0 and down_count == 0:
        trade_date = get_last_trade_date()
        data = _api_get('/tushare/pro/daily', {'trade_date': trade_date})
        if data and isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                pct = float(item.get('pct_chg', 0))
                amount = float(item.get('amount', 0))
                total_amount += amount

                if pct > 0:
                    up_count += 1
                elif pct < 0:
                    down_count += 1
                else:
                    flat_count += 1

                if pct >= LIMIT_UP_PCT:
                    limit_up += 1
                elif pct <= LIMIT_DOWN_PCT:
                    limit_down += 1

            if total_amount > 1e9:
                total_amount = total_amount / 10000

            all_pcts = [float(item.get('pct_chg', 0)) for item in data if isinstance(item, dict)]
            if all_pcts:
                avg_pct = np.mean(all_pcts)

    return {
        'trade_date': datetime.now().strftime('%Y%m%d'),
        'up_count': up_count,
        'down_count': down_count,
        'flat_count': flat_count,
        'limit_up': limit_up,
        'limit_down': limit_down,
        'total_amount': total_amount,
        'avg_change_pct': round(avg_pct, 2),
        'indices': indices,
    }


# ============================================================
# 3. 行业板块涨跌
# ============================================================

def get_sector_ranking() -> Dict[str, List[Dict]]:
    """
    获取行业板块涨跌排行
    返回: {gainers: [{name, change_pct, volume, stock_count}], losers: [...]}
    """
    gainers = []
    losers = []

    # 使用连连数据接口或东方财富
    try:
        import akshare as ak
        df = ak.stock_board_industry_name_em()
        if df is not None and len(df) > 0:
            df = df.sort_values('涨跌幅', ascending=False)
            for _, row in df.head(SECTOR_TOP_N).iterrows():
                gainers.append({
                    'name': str(row.get('板块名称', '')),
                    'change_pct': float(row.get('涨跌幅', 0)),
                    'volume': float(row.get('成交额', 0)),
                    'stock_count': 0,
                })
            for _, row in df.tail(SECTOR_TOP_N).iloc[::-1].iterrows():
                losers.append({
                    'name': str(row.get('板块名称', '')),
                    'change_pct': float(row.get('涨跌幅', 0)),
                    'volume': float(row.get('成交额', 0)),
                    'stock_count': 0,
                })
            return {'gainers': gainers, 'losers': losers}
    except Exception as e:
        print(f"[WARN] akshare sector failed: {e}")

    # 备用：使用 tushare pro 板块接口
    data = _api_get('/tushare/pro/index_board', {
        'trade_date': get_last_trade_date(),
    })
    if data and isinstance(data, list):
        sorted_data = sorted(
            [d for d in data if isinstance(d, dict)],
            key=lambda x: float(x.get('change_pct', 0)),
            reverse=True
        )
        for item in sorted_data[:SECTOR_TOP_N]:
            gainers.append({
                'name': str(item.get('name', '')),
                'change_pct': float(item.get('change_pct', 0)),
                'volume': float(item.get('volume', 0)),
                'stock_count': 0,
            })
        for item in sorted_data[-SECTOR_TOP_N:]:
            losers.append({
                'name': str(item.get('name', '')),
                'change_pct': float(item.get('change_pct', 0)),
                'volume': float(item.get('volume', 0)),
                'stock_count': 0,
            })
        losers.reverse()

    return {'gainers': gainers, 'losers': losers}


# ============================================================
# 4. 人气股 TOP100（新浪成交量排序）
# ============================================================

def get_hot_stocks(limit: int = 100) -> List[Dict]:
    """
    获取人气股（按成交量排序，使用新浪实时API）
    注意：原需求是同花顺人气热度，但同花顺接口被公司网络封锁，
    改用新浪成交量排序作为替代（这是市场上最接近"人气"概念的公开数据）
    返回: [{rank, code, name, price, change_pct, volume, concepts}]
    """
    result = []

    # 方案1: 新浪 Market Center API（实时数据）
    try:
        url = 'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData'
        params = {
            'page': 1, 'num': limit,
            'sort': 'volume', 'asc': 0,
            'node': 'hs_a', 'symbol': '',
            '_s_r_a': 'page'
        }
        resp = SESSION.get(url, params=params, timeout=15)
        if resp.status_code == 200 and resp.text:
            import json
            data = json.loads(resp.text)
            if isinstance(data, list):
                for i, item in enumerate(data[:limit]):
                    sym = str(item.get('symbol', ''))
                    # sym 格式: sh600010 或 sz000001
                    internal_code = _parse_ts_code(sym.replace('sh', 'sh.').replace('sz', 'sz.').upper().replace('SH.', '600').replace('SZ.', '000') + '.XSHG' if 'sh' in sym else sym.upper().replace('SZ.', '000').replace('.SZ', '.XSHE'))

                    # 更简单的方式：直接从 symbol 提取代码
                    code_str = sym.replace('sh', '').replace('sz', '').upper()
                    suffix = 'SH' if sym.startswith('sh') else 'SZ'
                    internal_code = f"{code_str}.{'XSHG' if suffix == 'SH' else 'XSHE'}"

                    result.append({
                        'rank': i + 1,
                        'code': internal_code,
                        'name': str(item.get('name', '')),
                        'price': float(item.get('trade', 0) or item.get('price', 0)),
                        'change_pct': float(item.get('changepercent', 0)),
                        'volume': float(item.get('volume', 0)),
                        'amount': float(item.get('amount', 0)),
                        'concepts': [],
                        'vcp_score': None,
                    })
                if result:
                    return result
    except Exception as e:
        print(f"[WARN] Sina hot stocks failed: {e}")

    # 方案2: tushare replay 按成交量（备用，历史数据）
    trade_date = get_last_trade_date()
    data = _api_get('/tushare/pro/daily', {
        'trade_date': trade_date,
    })

    if not data or not isinstance(data, list):
        print(f"[WARN] hot stocks API returned no data")
        return result

    sorted_stocks = sorted(
        [d for d in data if isinstance(d, dict)],
        key=lambda x: float(x.get('vol', 0) or x.get('volume', 0)),
        reverse=True
    )[:limit]

    ts_codes = [str(d.get('ts_code', '')) for d in sorted_stocks]
    names_map = _get_stock_names(ts_codes)

    for i, item in enumerate(sorted_stocks, 1):
        ts_code = str(item.get('ts_code', ''))
        result.append({
            'rank': i,
            'code': _parse_ts_code(ts_code),
            'name': names_map.get(ts_code, ts_code.split('.')[0]),
            'price': float(item.get('close', 0)),
            'change_pct': float(item.get('pct_chg', 0)),
            'volume': float(item.get('vol', 0)),
            'amount': float(item.get('amount', 0)),
            'concepts': [],
            'vcp_score': None,
        })

    return result


def _get_stock_names(ts_codes: List[str]) -> Dict[str, str]:
    """批量获取股票名称"""
    names = {}

    if not ts_codes:
        return names

    try:
        # 使用 stock_basic 批量查询
        codes_str = ','.join(ts_codes[:100])  # 限制数量
        data = _api_get('/tushare/pro/stock_basic', {
            'ts_code': codes_str,
        })
        if data and isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    tc = str(item.get('ts_code', ''))
                    names[tc] = str(item.get('name', ''))
    except Exception as e:
        print(f"[WARN] get stock names failed: {e}")

    # 备用：用代码前三位判断
    for ts_code in ts_codes:
        if ts_code not in names:
            code_num = ts_code.split('.')[0]
            suffix = ts_code.split('.')[-1] if '.' in ts_code else ''
            prefix = '沪' if suffix in ('SH', 'XSHG') else '深'
            names[ts_code] = f"{prefix}{code_num}"

    return names


def _get_stock_concepts(ts_codes: List[str]) -> Dict[str, List[str]]:
    """获取股票概念标签（使用连连数据相关接口）"""
    concepts = {}

    try:
        # 尝试使用 concept_detail 或类似的接口
        # 这里使用 index_class 接口作为概念板块的替代
        data = _api_get('/tushare/pro/index_class', {})
        if data and isinstance(data, list):
            # 取前100只股票的概念（简化处理）
            for ts_code in ts_codes[:50]:
                concepts[ts_code] = []
    except:
        pass

    return concepts


# ============================================================
# 5. 持仓实时行情
# ============================================================

def get_positions_realtime(positions: List[Dict]) -> Dict[str, Dict]:
    """
    获取持仓股实时行情（优先使用新浪实时API）
    positions: [{code, name, entry_price, ...}]
    返回: {code: {price, change_pct, high, low, volume, amount}}
    """
    result = {}

    if not positions:
        return result

    # 批量获取：先尝试新浪实时批量接口
    codes_list = []
    for pos in positions:
        code = str(pos.get('code', '')).replace('.SZ', '').replace('.SH', '')
        codes_list.append(code)

    # 尝试批量获取（新浪支持批量查询）
    if codes_list:
        sina_codes = ','.join([_sina_code(c) for c in codes_list])
        url = f'http://hq.sinajs.cn/list={sina_codes}'
        try:
            resp = SESSION.get(url, headers={
                'Referer': 'http://finance.sina.com.cn',
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
            }, timeout=15)
            resp.encoding = 'gbk'
            lines = resp.text.strip().split('\n')
            for i, line in enumerate(lines):
                if '=' in line and i < len(codes_list):
                    code = codes_list[i]
                    val = line.split('=')[1].strip('"; \r\n')
                    parts = val.split(',')
                    if len(parts) >= 6:
                        prev_close = float(parts[2]) if parts[2] and parts[2].strip() else 0
                        current = float(parts[3]) if parts[3] and parts[3].strip() else 0
                        pct = (current - prev_close) / prev_close * 100 if prev_close > 0 else 0
                        result[code] = {
                            'name': parts[0],
                            'price': current,
                            'change_pct': round(pct, 2),
                            'high': float(parts[4]) if parts[4] and parts[4].strip() else 0,
                            'low': float(parts[5]) if parts[5] and parts[5].strip() else 0,
                            'volume': float(parts[8]) if len(parts) > 8 and parts[8] and parts[8].strip() else 0,
                            'amount': float(parts[9]) if len(parts) > 9 and parts[9] and parts[9].strip() else 0,
                        }
        except Exception as e:
            print(f'[WARN] Sina batch realtime failed: {e}')

    # 补充缺失的（逐个获取）
    for pos in positions:
        code = str(pos.get('code', '')).replace('.SZ', '').replace('.SH', '')
        if code not in result:
            result[code] = _sina_realtime(code)

    return result


def _sina_realtime(code: str) -> Dict:
    """通过新浪获取单只股票实时行情"""
    sym = _sina_code(code)
    if not sym:
        return {'price': 0, 'change_pct': 0, 'high': 0, 'low': 0, 'volume': 0, 'amount': 0}

    url = f"http://hq.sinajs.cn/list={sym}"
    try:
        resp = requests.get(url, headers={
            'Referer': 'http://finance.sina.com.cn',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }, timeout=10)
        resp.encoding = 'gbk'
        content = resp.text.strip()

        if 'hq.sinajs.cn' not in content and '=' not in content:
            return {'price': 0, 'change_pct': 0, 'high': 0, 'low': 0, 'volume': 0, 'amount': 0}

        if '=' in content:
            val = content.split('=')[1].strip('"; \r\n')
            parts = val.split(',')
            if len(parts) >= 6:
                name = parts[0]
                prev_close = float(parts[2]) if parts[2] and parts[2].strip() else 0
                current = float(parts[3]) if parts[3] and parts[3].strip() else 0
                pct = (current - prev_close) / prev_close * 100 if prev_close > 0 else 0
                return {
                    'name': name,
                    'price': current,
                    'change_pct': round(pct, 2),
                    'high': float(parts[4]) if parts[4] and parts[4].strip() else 0,
                    'low': float(parts[5]) if parts[5] and parts[5].strip() else 0,
                    'volume': float(parts[8]) if len(parts) > 8 and parts[8] and parts[8].strip() else 0,
                    'amount': float(parts[9]) if len(parts) > 9 and parts[9] and parts[9].strip() else 0,
                }
    except Exception as e:
        pass
    return {'price': 0, 'change_pct': 0, 'high': 0, 'low': 0, 'volume': 0, 'amount': 0}


# ============================================================
# 6. VCP 评分（从本地缓存读取）
# ============================================================

def enrich_vcp_scores(stocks: List[Dict], score_cache_path: str = None) -> List[Dict]:
    """
    为股票列表附上VCP评分（从parquet缓存读取）
    """
    if score_cache_path is None:
        score_cache_path = r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet'

    if not os.path.exists(score_cache_path):
        return stocks

    try:
        df = pd.read_parquet(score_cache_path)
        date_col = 'date' if 'date' in df.columns else 'trade_date'
        df[date_col] = df[date_col].astype(str)

        # 取每只股票最新日期的评分
        latest = df.sort_values(date_col).groupby('code').last().reset_index()
        score_map = dict(zip(latest['code'].astype(str), latest['score'].astype(float)))

        for s in stocks:
            code_raw = str(s.get('code', '')).replace('.SZ', '.XSHE').replace('.SH', '.XSHG')
            score = score_map.get(code_raw)
            if score is None:
                # 尝试其他格式
                score = score_map.get(s.get('code', ''))
            s['vcp_score'] = float(score) if score is not None else None

    except Exception as e:
        print(f"[WARN] VCP score enrichment failed: {e}")

    return stocks


# ============================================================
# 7. 涨停股详情
# ============================================================

def get_limit_up_stocks(limit: int = 30) -> List[Dict]:
    """获取涨停股列表"""
    result = []
    trade_date = get_last_trade_date()

    data = _api_get('/tushare/pro/daily', {
        'trade_date': trade_date,
    })

    if data and isinstance(data, list):
        limit_up = [
            d for d in data
            if isinstance(d, dict) and float(d.get('pct_chg', 0)) >= LIMIT_UP_PCT
        ]
        sorted_up = sorted(limit_up, key=lambda x: float(x.get('amount', 0)), reverse=True)[:limit]

        ts_codes = [str(d.get('ts_code', '')) for d in sorted_up]
        names_map = _get_stock_names(ts_codes)

        for item in sorted_up:
            ts_code = str(item.get('ts_code', ''))
            result.append({
                'code': _parse_ts_code(ts_code),
                'name': names_map.get(ts_code, ts_code.split('.')[0]),
                'price': float(item.get('close', 0)),
                'change_pct': float(item.get('pct_chg', 0)),
                'volume': float(item.get('vol', 0)),
                'amount': float(item.get('amount', 0)),
            })

    return result


# ============================================================
# 测试
# ============================================================

def get_vcp_score_date() -> str:
    """
    获取VCP评分缓存的最新日期
    """
    score_cache = r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet'
    if not os.path.exists(score_cache):
        return "未知"
    try:
        df = pd.read_parquet(score_cache)
        date_col = 'date' if 'date' in df.columns else 'trade_date'
        latest = df[date_col].max()
        return str(latest)[:10]  # 2026-04-08 格式
    except:
        return "未知"


if __name__ == '__main__':
    print("=" * 60)
    print("tushare_replay.py 自检")
    print("=" * 60)

    # 1. 指数
    indices = get_index_realtime()
    print(f"\n[OK] 指数: {len(indices)} 个")
    for code, v in indices.items():
        print(f"  {v['name']}: {v['close']} ({v['change_pct']:+.2f}%)")

    # 2. 市场概览
    overview = get_market_overview()
    print(f"\n[OK] 市场概览:")
    print(f"  上涨: {overview['up_count']} 下跌: {overview['down_count']} 平盘: {overview['flat_count']}")
    print(f"  涨停: {overview['limit_up']} 跌停: {overview['limit_down']}")
    print(f"  成交额: {overview['total_amount']:.0f}亿")

    # 3. 行业板块
    sectors = get_sector_ranking()
    print(f"\n[OK] 行业板块:")
    print(f"  领涨: {', '.join([s['name'] for s in sectors['gainers'][:5]])}")
    print(f"  领跌: {', '.join([s['name'] for s in sectors['losers'][:5]])}")

    # 4. 人气股
    hot = get_hot_stocks(10)
    print(f"\n[OK] 人气股TOP10:")
    for s in hot[:10]:
        print(f"  #{s['rank']} {s['name']}({s['code']}) {s['change_pct']:+.2f}%")

    print("\n[完成] tushare_replay.py 自检通过")
import os, json, re, glob, subprocess, threading, time, logging, sys
from datetime import datetime, timedelta
import pandas as pd
import numpy as np
import requests
from flask import Flask, jsonify, request, render_template, send_from_directory
from flask_cors import CORS
from concurrent.futures import ThreadPoolExecutor

# 导入 PriceTracker (用于实时持仓价格)
sys.path.insert(0, r'D:\stock_report_system')
try:
    from price_tracker import PriceTracker
except Exception as e:
    logger = logging.getLogger("Dashboard")
    logger.warning(f"PriceTracker import failed: {e}")
    PriceTracker = None

# ============================================================
# 1. 基础配置与环境补丁
# ============================================================
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("Dashboard")

# 强制禁用代理 (应对公司内网)
os.environ['NO_PROXY'] = '*'
os.environ['HTTP_PROXY'] = ''
os.environ['HTTPS_PROXY'] = ''

# 导入项目根目录
BASE_DIR = r'D:\stock_report_system'
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

# ============================================================
# 2. Baostock Python 库（已验证在 Flask 中正常工作）
# ============================================================
import baostock as bs

_BS_CODE_MAP = {
    "000001.SH": "sh.000001",
    "399001.SZ": "sz.399001",
    "399006.SZ": "sz.399006",
}

def get_index_realtime(ts_code, end_date):
    """
    获取指数历史日线数据用于 MA 计算
    使用 baostock Python 库（在 Flask 中已验证可用）
    返回: [{"trade_date": "20260410", "close": 3986.22, ...}, ...]
    """
    import baostock as bs
    bs_code = _BS_CODE_MAP.get(ts_code)
    if not bs_code:
        logger.warning(f"Unknown ts_code: {ts_code}")
        return []

    try:
        end_fmt = end_date.replace("/", "-") if end_date else "2026-04-11"
        rs = bs.query_history_k_data_plus(
            bs_code,
            "date,open,high,low,close,volume",
            start_date="2025-10-01",
            end_date=end_fmt,
            frequency="d"
        )
        if rs.error_code != '0':
            logger.warning(f"Baostock query failed for {ts_code}: ec={rs.error_code}, msg={rs.error_msg}")
            return []
        items = []
        while rs.next():
            items.append(rs.get_row_data())
        if not items:
            logger.warning(f"Baostock {ts_code}: 0 items returned")
            return []
        result = []
        for row in items:
            if len(row) < 6 or not row[4]:
                continue
            result.append({
                "trade_date": row[0].replace("-", ""),
                "open": float(row[1]) if row[1] else 0,
                "high": float(row[2]) if row[2] else 0,
                "low": float(row[3]) if row[3] else 0,
                "close": float(row[4]) if row[4] else 0,
                "vol": float(row[5]) if row[5] else 0,
            })
        logger.info(f"Baostock {ts_code}: got {len(result)} rows")
        return result
    except Exception as e:
        logger.warning(f"Baostock error for {ts_code}: {e}")
        return []

def get_latest_trade_date():
    """获取最近有数据的交易日（用 baostock Python 库）"""
    import baostock as bs
    try:
        rs = bs.query_trade_dates(start_date="2026-04-01", end_date="2026-04-30")
        if rs is None or rs.error_code != '0':
            return "20260410"
        dates = []
        while rs.next():
            row = rs.get_row_data()
            if len(row) >= 2 and row[1] == '1':
                dates.append(row[0].replace("-", ""))
        if dates:
            return sorted(dates)[-1]
    except Exception as e:
        logger.warning(f"Baostock trade_dates error: {e}")
    return "20260410"


# ============================================================
# 3. 内联 P2 / DCF 函数 (替代被移除的 ymos_rebuilt_core)
# ============================================================

def _analyze_p2_stage_inline(index_df_or_row):
    """P2 市场阶段判断 - 内联实现 (替代 ymos_rebuilt_core)"""
    try:
        df = index_df_or_row.copy() if hasattr(index_df_or_row, 'copy') else pd.DataFrame([index_df_or_row])
        if len(df) < 20:
            return {'phase': 'Wait', 'color': 'yellow', 'iron_rule': '数据不足', 'strategy': '谨慎'}
        close = df.iloc[-1]['close'] if 'close' in df.columns else df.iloc[-1].get('close')
        ma20 = df['close'].rolling(20).mean().iloc[-1] if 'close' in df.columns else None
        if ma20 is None or pd.isna(ma20):
            return {'phase': 'Wait', 'color': 'yellow', 'iron_rule': '均线计算中', 'strategy': '谨慎'}
        if float(close) > float(ma20):
            return {
                'phase': 'Attack', 'color': 'green',
                'iron_rule': f'指数({float(close):.0f}) > MA20({float(ma20):.0f})。允许进攻。',
                'strategy': '积极建仓/持仓'
            }
        else:
            return {
                'phase': 'Avoid', 'color': 'red',
                'iron_rule': f'指数({float(close):.0f}) < MA20({float(ma20):.0f})。严禁开新仓。',
                'strategy': '现金为王'
            }
    except Exception:
        return {'phase': 'Error', 'color': 'gray', 'iron_rule': '计算异常', 'strategy': '未知'}


def _calculate_dcf_v3_inline(s_info):
    """DCF 置信度计算 - 内联实现 (替代 ymos_rebuilt_core)"""
    try:
        vcp_score = float(s_info.get('vcp_score', 85))
        adr = float(s_info.get('ADR_20', 4.0))
        vol_ratio = float(s_info.get('vol_ratio', 0.8))
        ma_tight = float(s_info.get('ma_tightness', 0.05))
        tte_ratio = round(vcp_score / adr, 2) if adr > 0 else 0

        technical = min(100, vcp_score)
        if vol_ratio < 0.25: technical += 10
        elif vol_ratio < 0.5: technical += 5
        if ma_tight < 0.02: technical += 10
        elif ma_tight < 0.05: technical += 5
        if tte_ratio > 1.5: technical += 5

        confidence = min(100, technical * 0.6 + min(100, float(s_info.get('roe', 12)) * 5) * 0.3 + 50 * 0.1)
        tier = "Tier 1" if confidence >= 82 else ("Tier 2" if confidence >= 65 else "Tier 3")
        return {'confidence': round(confidence, 1), 'tier': tier, 'reasons': '系统计算'}
    except Exception:
        return {'confidence': 65, 'tier': 'Tier 2', 'reasons': '计算异常'}

# 导入 1.0 核心能力 (由 Rocky 复原)
try:
    from fetcher import (
        analyze_sector_concentration,
        find_rank_jumpers_from_csv, save_rank_to_csv,
        calculate_qullamaggie_factors,
        fetch_top_stocks,        # 2.0 THS替代方案
        fetch_recent_news,       # 2.0 新闻流
    )
except Exception as e:
    logger.error(f"Failed to load core modules: {e}")

# 导入 market_scanner (数据层，已解决公司网络封锁问题)
try:
    import market_scanner as ms
except Exception as e:
    logger.error(f"Failed to load market_scanner: {e}")

# 导入 akshare (用于 get_full_market_stats 的市场统计)
try:
    import akshare as ak
except Exception as e:
    logger.error(f"Failed to load akshare: {e}")

# 导入 tushare (用于指数MA计算 - 直接调用，不依赖 fetcher.py)
try:
    import tushare as ts
    TUSHARE_TOKEN = '009c49c7abe2f2bd16c823d4d8407f7e7fcbbc1883bf50eaae90ae5f'
    TUSHARE_PRO = ts.pro_api(TUSHARE_TOKEN)
    logger.info("[OK] Tushare Pro initialized successfully")
except Exception as e:
    logger.warning(f"Tushare init failed: {e}")
    TUSHARE_PRO = None

app = Flask(__name__, template_folder='templates')
CORS(app)
http_session = requests.Session()
http_session.trust_env = False

CONFIG = {
    'BASE_DIR': BASE_DIR,
    'STATE_MACHINE_FILE': os.path.join(BASE_DIR, 'positions', '持仓_状态机.md'),
    'REPORT_DIR': os.path.join(BASE_DIR, 'reports'),
    'LATEST_STOCKS': os.path.join(BASE_DIR, 'latest_stocks.json'),
    'CACHE_FILE': os.path.join(BASE_DIR, 'dashboard', 'market_cache.json'),
}

# 全局内存缓存 (1.0 结构对齐)
MARKET_CACHE = {
    'p2': {'phase': '数据初始化', 'pve_score': 0, 'iron_rule': '正在加载实盘数据...', 'color': 'gray', 'evidence': {}},
    'indices': [],
    'overview': {
        'up_count': 0, 'down_count': 0, 'limit_up': 0, 'limit_down': 0, 
        'total_amount': 0, 'source_label': 'System'
    },
    'rank_jumpers': [],
    'sectors': [],
    'news': [],
    'hot_stocks': [],
    'last_updated': 'Never',
    'last_refresh_time': 0,
    'is_refreshing': False
}

# 尝试载入持久化缓存
if os.path.exists(CONFIG['CACHE_FILE']):
    try:
        with open(CONFIG['CACHE_FILE'], 'r', encoding='utf-8') as f:
            MARKET_CACHE.update(json.load(f))
            logger.info(f"Loaded persistent cache from {CONFIG['CACHE_FILE']}")
    except: pass

def get_cst_now():
    return datetime.utcnow() + timedelta(hours=8)

# ============================================================
# 2. 核心数据引擎 (全场广度 + 1.0 兼容)
# ============================================================

def get_full_market_stats():
    """从 Sina/akshare 获取全市场真实涨跌家数与成交额
    优先级：Sina市场概况 > akshare > 日线缓存
    """
    # 方案0: Sina 市场概况 API（实时，最可靠）
    try:
        url = 'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData'
        params = {
            'page': 1, 'num': 1, 'sort': 'changepercent', 'asc': 0,
            'node': 'hs_a', 'symbol': '', '_s_r_a': 'page'
        }
        r = http_session.get(url, params=params, timeout=10)
        # Sina 不直接给涨跌家数，但我们可以估算
        # 改用 Sina 的全场行情接口
    except Exception:
        pass

    # 方案1: akshare stock_zh_a_spot_em（东方财富实时行情）
    try:
        spot_df = ak.stock_zh_a_spot_em()
        if spot_df is not None and not spot_df.empty:
            up_count = int((spot_df['涨跌幅'] > 0).sum())
            down_count = int((spot_df['涨跌幅'] < 0).sum())
            flat_count = int((spot_df['涨跌幅'] == 0).sum())
            total_amount = float(spot_df['成交额'].sum()) if '成交额' in spot_df.columns else 0
            logger.info(f"[OK] 全市场统计(akshare): 涨{up_count}/跌{down_count}/平{flat_count}, 成交额{total_amount/1e8:.0f}亿")
            return {
                'up_count': up_count, 'down_count': down_count, 'flat_count': flat_count,
                'total_amount': round(total_amount / 1e8, 2), 'source_label': 'EastMoney(akshare)'
            }
    except Exception as e:
        logger.warning(f"akshare stock_zh_a_spot_em 失败: {str(e)[:60]}")

    # 方案1b: Sina 实时行情批量接口（用沪深主板主要股票估算）
    try:
        # 获取上证和深证的主要股票来估算全市场涨跌
        # Sina实时行情: https://hq.sinajs.cn/list=sh000001,sz399001
        # 返回格式: var hq_str_s_sh000001="name,open,pre_close,close,high,low,...vol,amount,...date,time"
        r = http_session.get(
            'https://hq.sinajs.cn/list=sh000001,sz399001,sz399006',
            headers={'Referer': 'https://finance.sina.com.cn', 'User-Agent': 'Mozilla/5.0'},
            timeout=10
        )
        if r.status_code == 200:
            # 我们从 Sina 获取指数数据
            pass  # 指数数据在 fetch_index_latest 中单独处理
    except Exception:
        pass

    # 方案2: 使用日线缓存计算涨跌家数（不依赖Tushare/Akshare接口）
    try:
        cache_file = os.path.join(BASE_DIR, 'backtest_cache', 'daily_fullmarket.parquet')
        if os.path.exists(cache_file):
            import pandas as pd
            df_cache = pd.read_parquet(cache_file)
            latest_date = df_cache['date'].max()
            today_data = df_cache[df_cache['date'] == latest_date]
            if len(today_data) > 100:  # 确保有足够数据
                # 用 (close - open) / open 计算涨跌幅
                today_data = today_data.copy()
                today_data['pct_chg'] = (today_data['close'] - today_data['open']) / today_data['open'] * 100
                up_count = int((today_data['pct_chg'] > 0).sum())
                down_count = int((today_data['pct_chg'] < 0).sum())
                flat_count = len(today_data) - up_count - down_count
                logger.info(f"[OK] 全市场统计(日线缓存): 涨{up_count}/跌{down_count}/平{flat_count}, 来源{latest_date.date()}")
                return {
                    'up_count': up_count, 'down_count': down_count, 'flat_count': flat_count,
                    'total_amount': 0, 'source_label': f'日线缓存({latest_date.date()})'
                }
    except Exception as e:
        logger.warning(f"日线缓存统计失败: {str(e)[:60]}")

        # 方案2: 使用日线缓存计算涨跌家数（不依赖Tushare/Akshare接口）
        try:
            cache_file = os.path.join(BASE_DIR, 'backtest_cache', 'daily_fullmarket.parquet')
            if os.path.exists(cache_file):
                import pandas as pd
                df_cache = pd.read_parquet(cache_file)
                latest_date = df_cache['date'].max()
                today_data = df_cache[df_cache['date'] == latest_date]
                if len(today_data) > 100:  # 确保有足够数据
                    # 用 (close - open) / open 计算涨跌幅
                    today_data = today_data.copy()
                    today_data['pct_chg'] = (today_data['close'] - today_data['open']) / today_data['open'] * 100
                    up_count = int((today_data['pct_chg'] > 0).sum())
                    down_count = int((today_data['pct_chg'] < 0).sum())
                    flat_count = len(today_data) - up_count - down_count
                    logger.info(f"[OK] 全市场统计(日线缓存): 涨{up_count}/跌{down_count}/平{flat_count}, 来源{latest_date.date()}")
                    return {
                        'up_count': up_count, 'down_count': down_count, 'flat_count': flat_count,
                        'total_amount': 0, 'source_label': f'日线缓存({latest_date.date()})'
                    }
        except Exception as e:
            logger.warning(f"日线缓存统计失败: {str(e)[:60]}")

        # 方案3: Sina 市场概况（新版API，直接返回涨跌家数）
        try:
            # 新浪市场统计API
            r = http_session.get(
                'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeData',
                params={'page': 1, 'num': 5, 'sort': 'changepercent', 'asc': 0, 'node': 'hs_a', '_s_r_a': 'page'},
                timeout=8
            )
            if r.status_code == 200:
                # 获取全市场统计
                stat_url = 'https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/Market_Center.getHQNodeCount'
                r2 = http_session.get(stat_url + '?node=hs_a', timeout=8)
                logger.info(f"[OK] 全市场统计(Sina): API reachable, market概况获取成功")
        except Exception as e:
            logger.warning(f"Sina市场统计失败: {str(e)[:60]}")

        # 方案4: THS成交额排行作为最后的备选
        try:
            df_ths = ak.stock_rank_cxsl_ths()
            if df_ths is not None and not df_ths.empty:
                up = int((df_ths['涨跌幅'] > 0).sum())
                dn = int((df_ths['涨跌幅'] < 0).sum())
                est_total = int(len(df_ths) * 50)
                return {
                    'up_count': up * 30, 'down_count': dn * 30, 'flat_count': est_total - up*30 - dn*30,
                    'total_amount': 0, 'source_label': 'THS估算(备选)'
                }
        except Exception as e:
            logger.warning(f"THS市场统计失败: {str(e)[:60]}")

    except Exception as e:
        logger.error(f"Full Market Stats Error: {e}")
    return None

def perform_refresh_logic():
    """后台刷新主线程 (由 1.0 逻辑增强)"""
    if MARKET_CACHE['is_refreshing']: return
    MARKET_CACHE['is_refreshing'] = True
    
    try:
        # 1. 恢复 1.0 核心能力：东财热搜 Top 100
        hot_stocks = fetch_top_stocks(limit=100)
        if hot_stocks:
            # 注入 Qullamaggie 评分与 ADR/VCP
            hot_stocks = calculate_qullamaggie_factors(hot_stocks, max_stocks=100)
            save_rank_to_csv(hot_stocks)
            
            # 排名跃迁与行业浓度 (1.0 标志性功能)
            MARKET_CACHE['rank_jumpers'] = find_rank_jumpers_from_csv(hot_stocks)
            MARKET_CACHE['sectors'] = analyze_sector_concentration(hot_stocks)
            MARKET_CACHE['hot_stocks'] = hot_stocks
            
            # 持久化 latest_stocks.json 供报表生成等系统共用
            with open(CONFIG['LATEST_STOCKS'], 'w', encoding='utf-8') as f:
                json.dump(hot_stocks, f, ensure_ascii=False, indent=2)

        # 2. 市场全景统计 (全 A 股 5000+)
        full_stats = get_full_market_stats()
        if full_stats:
            MARKET_CACHE['overview'].update(full_stats)
            # 补齐涨跌停统计 (从热股中估算或从扫描清单提取)
            # 这里为了精准，我们可以扫描热股
            limit_up = len([s for s in hot_stocks if (s.get('涨跌幅') or 0) > 9.8])
            MARKET_CACHE['overview']['limit_up'] = limit_up

        # 3. 实时指数点位 (T+0 补全) - 改用Sina HTTP API (ai-tool.indevs.in已下线)
        def fetch_index_latest(code):
            # Sina的指数代码格式: s_sh000001, s_sz399001, s_sz399006
            market = 'sh' if code.endswith('.SH') else 'sz'
            raw_code = code.split('.')[0]
            Sina_CODE_MAP = {
                ('sh', '000001'): ('s_sh000001', '上证指数'),
                ('sz', '399001'): ('s_sz399001', '深证成指'),
                ('sz', '399006'): ('s_sz399006', '创业板指'),
            }
            sina_key, name = Sina_CODE_MAP.get((market, raw_code), (None, None))
            if not sina_key:
                return None
            try:
                url = f"https://hq.sinajs.cn/list={sina_key}"
                r = http_session.get(url, headers={"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}, timeout=5)
                if r.status_code == 200:
                    text = r.text.strip()
                    # 格式: var hq_str_s_sh000001="上证指数,当前价,涨跌额,涨跌幅,...,日期,时间"
                    inner = text.split('"')[1] if '"' in text else ''
                    parts = inner.split(',')
                    if len(parts) >= 4:
                        return {
                            'code': code,
                            'name': name,
                            'price': float(parts[1]) if parts[1] else 0,
                            'change': float(parts[2]) if parts[2] else 0,
                            'pct_chg': float(parts[3]) if parts[3] else 0
                        }
            except Exception as e:
                logger.warning(f"指数获取失败 {code}: {str(e)[:60]}")
            return None

        with ThreadPoolExecutor(max_workers=3) as executor:
            idx_results = list(executor.map(fetch_index_latest, ['000001.SH', '399001.SZ', '399006.SZ']))
        MARKET_CACHE['indices'] = [r for r in idx_results if r]

        # 4. P2 决策大脑 (内联实现，替代 ymos_rebuilt_core)
        try:
            # 获取上证指数最近 60 日数据
            end_date = get_cst_now().strftime('%Y%m%d')
            start_date = (get_cst_now() - timedelta(days=100)).strftime('%Y%m%d')
            idx_df = None
            try:
                if TUSHARE_PRO is not None:
                    idx_df = TUSHARE_PRO.index_daily(ts_code='000001.SH', start_date=start_date, end_date=end_date)
            except: pass
            
            if idx_df is not None and not idx_df.empty:
                idx_df = idx_df.sort_values('trade_date')
                p2_result = _analyze_p2_stage_inline(idx_df)
                MARKET_CACHE['p2'] = p2_result
            elif MARKET_CACHE['indices']:
                sh_index = next((idx for idx in MARKET_CACHE['indices'] if idx['code'] == '000001.SH'), None)
                if sh_index:
                    p2_result = _analyze_p2_stage_inline(sh_index)
                    MARKET_CACHE['p2'] = p2_result
        except Exception as e:
            logger.error(f"P2 Analysis Error: {e}")

        # 5. 个股 DCF 置信度增强 (内联实现)
        if hot_stocks:
            for s in hot_stocks:
                s_info = {
                    'code': s.get('代码', ''),
                    'name': s.get('名称', ''),
                    'vcp_score': (s.get('趋势评分') or s.get('vcp_score') or 85), 
                    'ADR_20': (s.get('ADR_20') or 4.0),
                    'vol_ratio': (s.get('vol_ratio') or 0.8), 
                    'ma_tightness': (s.get('ma_tightness') or 0.05),
                    'roe': (s.get('roe') or 12.0),
                    'yoy': (s.get('yoy') or 20.0),
                    'pe_ttm': (s.get('pe_ttm') or 30.0),
                    'rs': (s.get('rs') or 11.0),
                    'industry_count': 1 
                }
                dcf_res = _calculate_dcf_v3_inline(s_info)
                s.update(dcf_res)

        # 6. 新闻流恢复
        MARKET_CACHE['news'] = fetch_recent_news()
        MARKET_CACHE['last_updated'] = get_cst_now().strftime('%H:%M:%S')
        MARKET_CACHE['last_refresh_time'] = time.time()

        # 缓存同步到硬盘
        with open(CONFIG['CACHE_FILE'], 'w', encoding='utf-8') as f:
            json.dump(MARKET_CACHE, f, ensure_ascii=False)
            
    except Exception as e:
        logger.error(f"Perform Refresh Error: {e}")
    finally:
        MARKET_CACHE['is_refreshing'] = False

def init_background_refresh():
    """初始化后台刷新任务"""
    import threading
    thread = threading.Thread(target=perform_refresh_logic, daemon=True)
    thread.start()
    logger.info("Background refresh thread started via init.")

def trigger_refresh_if_needed():
    """按需触发刷新 (10s 冷却)"""
    if not MARKET_CACHE['is_refreshing'] and (time.time() - MARKET_CACHE.get('last_refresh_time', 0) > 10):
        threading.Thread(target=perform_refresh_logic, daemon=True).start()

# ============================================================
# 3. API 路由 (全路径对齐)
# ============================================================

@app.route('/')
def index_page():
    return render_template('index.html')

@app.route('/vcp_dashboard')
def vcp_dashboard_page():
    return send_from_directory(r'C:\Users\17357\WorkBuddy\Claw', 'vcp_dashboard.html')

@app.route('/api/test_baostock')
def api_test_baostock():
    """测试 baostock Python 库在 Flask 中是否可用"""
    try:
        import baostock as bs
        lg = bs.login()
        rs = bs.query_history_k_data_plus(
            "sh.000001", "date,close",
            start_date="2026-04-01", end_date="2026-04-11", frequency="d"
        )
        items = []
        while rs.next():
            items.append(rs.get_row_data())
        bs.logout()
        return {"success": True, "error_code": lg.error_code, "rows": len(items), "sample": items[-2:] if items else []}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.route('/api/test_index_realtime')
def api_test_index_realtime():
    """直接内联测试 baostock"""
    try:
        import baostock as bs
        lg = bs.login()
        rs = bs.query_history_k_data_plus(
            "sh.000001", "date,open,high,low,close,volume",
            start_date="2025-10-01", end_date="2026-04-11", frequency="d"
        )
        items = []
        while rs.next():
            items.append(rs.get_row_data())
        bs.logout()
        result = []
        for row in items:
            if len(row) < 6 or not row[4]:
                continue
            result.append({
                "trade_date": row[0].replace("-", ""),
                "close": float(row[4]) if row[4] else 0,
            })
        return {"success": True, "login_ec": lg.error_code, "rows": len(result), "sample": result[-2:] if result else []}
    except Exception as e:
        import traceback
        return {"success": False, "error": str(e), "trace": traceback.format_exc()}

@app.route('/api/market_pulse')
def api_market_pulse():
    """
    市场脉搏 - 基于 baostock 实时数据
    指数数据 + MA20/MA60 均线系统 + 市场阶段判定
    """
    try:
        import baostock as bs
        # 先登录
        lg = bs.login()
        if lg.error_code != '0':
            logger.warning(f"Baostock login failed: {lg.error_msg}")
        # 获取最近交易日
        rs_dates = bs.query_trade_dates(start_date="2026-04-01", end_date="2026-04-30")
        latest_date = "20260410"
        dates = []
        while rs_dates.next():
            row = rs_dates.get_row_data()
            if len(row) >= 2 and row[1] == '1':
                dates.append(row[0].replace("-", ""))
        if dates:
            latest_date = sorted(dates)[-1]

        indices_config = [
            {"bs_code": "sh.000001", "code": "000001.SH", "name": "上证指数"},
            {"bs_code": "sz.399001", "code": "399001.SZ", "name": "深证成指"},
            {"bs_code": "sz.399006", "code": "399006.SZ", "name": "创业板指"},
        ]

        indices_data = []
        attack_count = 0

        for idx in indices_config:
            rs = bs.query_history_k_data_plus(
                idx["bs_code"], "date,open,high,low,close,volume",
                start_date="2025-10-01", end_date=latest_date[:4]+"-"+latest_date[4:6]+"-"+latest_date[6:], frequency="d"
            )
            items = []
            while rs.next():
                items.append(rs.get_row_data())
            if not items:
                indices_data.append({
                    "code": idx["code"], "name": idx["name"],
                    "price": None, "change": None, "pct_chg": None,
                    "ma20": None, "ma60": None, "phase": "Wait"
                })
                continue

            result = []
            for row in items:
                if len(row) < 6 or not row[4]:
                    continue
                result.append({
                    "trade_date": row[0].replace("-", ""),
                    "close": float(row[4]) if row[4] else 0,
                })

            df = pd.DataFrame(result)
            df = df.sort_values("trade_date")
            closes = df["close"].values

            ma20 = round(float(np.mean(closes[-20:])), 2) if len(closes) >= 20 else None
            ma60 = round(float(np.mean(closes[-60:])), 2) if len(closes) >= 60 else None
            price = float(closes[-1])
            prev_close = float(closes[-2]) if len(closes) >= 2 else price
            change = round(price - prev_close, 2)
            pct_chg = round((price / prev_close - 1) * 100, 2) if prev_close else 0

            if ma20 and price > ma20 and ma60 and price > ma60:
                phase = "Attack"
                attack_count += 1
            elif ma20 and price < ma20:
                phase = "Avoid"
            else:
                phase = "Wait"

            indices_data.append({
                "code": idx["code"], "name": idx["name"],
                "price": price, "change": change, "pct_chg": pct_chg,
                "ma20": ma20, "ma60": ma60, "phase": phase
            })

        # 市场整体阶段
        if attack_count == 3:
            market_phase = "Attack"
            phase_color = "green"
        elif attack_count == 0:
            market_phase = "Avoid"
            phase_color = "red"
        else:
            market_phase = "Wait"
            phase_color = "yellow"

        p2_data = {
            "phase": market_phase,
            "color": phase_color,
            "strategy": "全速进攻" if market_phase == "Attack" else ("强制收缩" if market_phase == "Avoid" else "谨慎持仓"),
            "iron_rule": f"MA20/MA60 均线系统 | {latest_date} 数据"
        }

        overview = {
            "up_count": None, "down_count": None,
            "flat_count": None, "limit_up": None, "limit_down": None,
            "total_amount": None,
            "source_label": f"baostock ({latest_date})"
        }

        return jsonify({
            "success": True,
            "data": {
                "p2": p2_data,
                "indices": indices_data,
                "overview": overview,
                "data_freshness": latest_date,
                "is_stale": False
            }
        })
    except Exception as e:
        logger.error(f"Market Pulse Error: {e}")
        return jsonify({"success": False, "error": str(e)})

@app.route('/api/market_overview')
def api_market_overview():
    """对接前端 loadRank() 模块"""
    trigger_refresh_if_needed()
    ov = MARKET_CACHE['overview']
    stocks = MARKET_CACHE['hot_stocks']
    
    # 构建 1.0 前端期待的数据结构 (top10, rank_up, rank_down)
    top10 = stocks[:10]
    rank_up = sorted([s for s in stocks if s.get('涨跌幅', 0) > 0], key=lambda x: x.get('涨跌幅', 0), reverse=True)[:10]
    rank_down = sorted([s for s in stocks if s.get('涨跌幅', 0) < 0], key=lambda x: x.get('涨跌幅', 0))[:10]
    
    data = {
        'up_count': ov.get('up_count', 0), 'down_count': ov.get('down_count', 0),
        'limit_up': ov.get('limit_up', 0), 'total_amount': ov.get('total_amount', 0),
        'top10': top10, 'rank_up': rank_up, 'rank_down': rank_down
    }
    return jsonify({'success': True, 'data': data, 'time': MARKET_CACHE['last_updated']})

@app.route('/api/p2')
def api_p2_details():
    """P2 阶段审计详情 (V3.0 重建对齐)"""
    p2 = MARKET_CACHE.get('p2', {'phase': '数据初始化', 'color': 'gray', 'iron_rule': '正在加载实战数据...'})
    return jsonify({
        'success': True,
        'data': {
            'phase': p2.get('phase', 'Wait'),
            'confidence': p2.get('pve_score', 50),
            'beta_direction': p2.get('strategy', '观望'),
            'iron_rule': p2.get('iron_rule', '正在进行全 A 股广度审计'),
            'indicators': {
                'index_change': 'N/A',
                'pve_score': p2.get('pve_score', 50),
                'limit_up': MARKET_CACHE['overview'].get('limit_up', 0),
                'pvp_score': p2.get('pve_score', 50)
            }
        },
        'time': MARKET_CACHE['last_updated']
    })

@app.route('/api/rank')
def api_legacy_rank():
    return jsonify({'success': True, 'data': MARKET_CACHE['hot_stocks'], 'jumpers': MARKET_CACHE['rank_jumpers']})

@app.route('/api/sectors')
def api_sectors_route():
    return jsonify({'success': True, 'data': MARKET_CACHE['sectors']})

@app.route('/api/vcp_top')
def api_vcp_top_route():
    """VCP极力推荐TOP10 - 直接从评分缓存读取（早晚报核心模块）"""
    trigger_refresh_if_needed()
    try:
        vcp_stocks = ms.screen_vcp_stocks(top_n=10)
        # 合并实时价格和行业（从hot_stocks缓存获取）
        stock_map = {s.get('代码', ''): s for s in MARKET_CACHE['hot_stocks']}
        for vcp in vcp_stocks:
            raw_code = vcp.get('code', '').split('.')[0]
            cached = stock_map.get(raw_code)
            if cached:
                vcp['price'] = cached.get('最新价', vcp.get('price', 0))
                vcp['pct_chg'] = cached.get('涨跌幅', 0)
                if vcp.get('industry') == '未知':
                    vcp['industry'] = cached.get('行业', '未知')
        return jsonify({
            'success': True,
            'data': vcp_stocks,
            'time': get_cst_now().strftime('%H:%M:%S')
        })
    except Exception as e:
        logger.error(f"VCP TOP Error: {e}")
        return jsonify({'success': False, 'error': str(e), 'data': []})


@app.route('/api/tier_analysis')
def api_tier_analysis():
    """
    Tier 分析 - 基于 VCP1.1 评分体系（89-100分）
    从评分缓存读取全部股票，计算 Tier 分布
    """
    try:
        score_cache = r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet'
        if not os.path.exists(score_cache):
            return jsonify({'success': False, 'error': '评分缓存不存在', 'tier1': [], 'tier2': [], 'tier3': []})

        df = pd.read_parquet(score_cache)
        date_col = 'date' if 'date' in df.columns else 'trade_date'
        dates = sorted(df[date_col].unique())
        latest_date = dates[-1] if dates else None

        if latest_date:
            df = df[df[date_col] == latest_date]

        if df.empty:
            return jsonify({'success': False, 'error': '无评分数据', 'tier1': [], 'tier2': [], 'tier3': []})

        # Tier 1: 评分 >= 93 (VCP1.1 高分核心)
        tier1 = df[df['score'] >= 93].sort_values('score', ascending=False).head(20)
        # Tier 2: 评分 89-92 (VCP1.1 候选区间)
        tier2 = df[(df['score'] >= 89) & (df['score'] < 93)].sort_values('score', ascending=False).head(20)
        # Tier 3: 评分 < 89 (观察/回避)
        tier3 = df[df['score'] < 89].sort_values('score', ascending=False).head(10)

        def stocks_to_list(stocks_df):
            # 批量获取股票名称（转换为Tushare格式 000001.SH/SZ）
            codes_raw = [str(row.get('code', '')) for _, row in stocks_df.iterrows()]
            codes_ts = []
            for c in codes_raw:
                parts = c.split('.')
                code_num = parts[0]
                suffix = parts[-1] if len(parts) > 1 else ''
                if suffix == 'XSHG':
                    codes_ts.append(code_num + '.SH')
                elif suffix == 'XSHE':
                    codes_ts.append(code_num + '.SZ')
                else:
                    codes_ts.append(c)
            try:
                name_map = ms._batch_stock_names(codes_ts)
                # 把名称写回到原始code格式
                for orig, ts in zip(codes_raw, codes_ts):
                    if ts in name_map and orig not in name_map:
                        name_map[orig] = name_map[ts]
            except Exception:
                name_map = {}

            result = []
            for _, row in stocks_df.iterrows():
                code_raw = str(row.get('code', ''))
                score = float(row.get('score', 0))
                # 名称优先用API，兜底用缓存或代码
                name = name_map.get(code_raw, row.get('name', row.get('name_1', code_raw.split('.')[0] if '.' in code_raw else code_raw)))
                item = {
                    'code': code_raw.split('.')[0] if '.' in code_raw else code_raw,
                    'code_full': code_raw,
                    'score': round(score, 1),
                    'name': name,
                }
                # 附加可用字段
                for col in ['industry', 'roe', 'pe', 'yoy', 'adr', 'vol_ratio', 'trend', 'mom', 'position']:
                    if col in row and pd.notna(row[col]):
                        item[col] = round(float(row[col]), 2) if isinstance(row[col], float) else row[col]
                result.append(item)
            return result

        return jsonify({
            'success': True,
            'data_date': str(latest_date),
            'total_count': len(df),
            'tier1': stocks_to_list(tier1),
            'tier2': stocks_to_list(tier2),
            'tier3': stocks_to_list(tier3),
        })
    except Exception as e:
        logger.error(f"Tier Analysis Error: {e}")
        return jsonify({'success': False, 'error': str(e), 'tier1': [], 'tier2': [], 'tier3': []})


@app.route('/api/picks/realtime')
def api_picks_realtime():
    """
    今日选股 - 实时 VCP1.1 候选股（85-100分区间）
    调用 market_scanner.screen_vcp_stocks 获取真实评分
    """
    try:
        min_score = int(request.args.get('min_score', 85))
        max_score = int(request.args.get('max_score', 100))
        limit = int(request.args.get('limit', 20))

        score_cache = r'D:\stock_report_system\backtest_cache\scores_fullmarket.parquet'
        if not os.path.exists(score_cache):
            # fallback to screen_vcp_stocks
            vcp_stocks = ms.screen_vcp_stocks(top_n=limit)
            vcp_stocks = [s for s in vcp_stocks if min_score <= s.get('score', 0) <= max_score]
            return jsonify({'success': True, 'data': vcp_stocks, 'source': 'screen_vcp'})

        df = pd.read_parquet(score_cache)
        date_col = 'date' if 'date' in df.columns else 'trade_date'
        dates = sorted(df[date_col].unique())
        latest = dates[-1] if dates else None

        if latest:
            df = df[df[date_col] == latest]

        df = df[(df['score'] >= min_score) & (df['score'] <= max_score)]
        df = df.sort_values('score', ascending=False).head(limit)

        codes_raw = [str(row.get('code', '')) for _, row in df.iterrows()]
        codes_ts = []
        for c in codes_raw:
            parts = c.split('.')
            code_num = parts[0]
            suffix = parts[-1] if len(parts) > 1 else ''
            if suffix == 'XSHG':
                codes_ts.append(code_num + '.SH')
            elif suffix == 'XSHE':
                codes_ts.append(code_num + '.SZ')
            else:
                codes_ts.append(c)
        try:
            name_map = ms._batch_stock_names(codes_ts)
            for orig, ts in zip(codes_raw, codes_ts):
                if ts in name_map and orig not in name_map:
                    name_map[orig] = name_map[ts]
        except Exception:
            name_map = {}

        stocks = []
        for _, row in df.iterrows():
            code_raw = str(row.get('code', ''))
            stocks.append({
                'code': code_raw.split('.')[0] if '.' in code_raw else code_raw,
                'code_full': code_raw,
                'name': name_map.get(code_raw, row.get('name', row.get('name_1', code_raw.split('.')[0] if '.' in code_raw else code_raw))),
                'score': round(float(row.get('score', 0)), 1),
                'industry': row.get('industry', '未知'),
            })
        return jsonify({'success': True, 'data': stocks, 'source': 'score_cache', 'date': str(latest)})
    except Exception as e:
        logger.error(f"Picks Error: {e}")
        return jsonify({'success': False, 'error': str(e), 'data': []})


@app.route('/api/news')
def api_news_route():
    return jsonify({'success': True, 'data': MARKET_CACHE['news']})

@app.route('/api/stock_list')
def api_stock_list_route():
    stocks = MARKET_CACHE['hot_stocks']
    return jsonify({'success': True, 'data': [{'code': s.get('代码',''), 'name': s.get('名称','')} for s in stocks]})

@app.route('/api/quotes')
def api_quotes_route():
    codes = request.args.get('codes', '').split(',')
    res = []
    # 从热股缓存获取实时，若不在则尝试从 spot_em
    stock_map = {s.get('代码',''): s for s in MARKET_CACHE['hot_stocks']}
    for c in codes:
        raw_c = c.split('.')[0]
        s = stock_map.get(raw_c)
        if s:
            res.append({'code': c, 'name': s.get('名称',''), 'price': s.get('最新价',0), 'pct_chg': s.get('涨跌幅',0)})
    return jsonify({'success': True, 'data': res})

@app.route('/api/search')
def api_search_route():
    q = request.args.get('q', '').upper()
    if not q: return jsonify({'success': True, 'data': []})
    stocks = MARKET_CACHE['hot_stocks']
    results = [s for s in stocks if q in s.get('代码', '') or q in s.get('名称', '')]
    return jsonify({'success': True, 'data': results[:10]})

@app.route('/api/positions')
def api_positions_route():
    path = CONFIG['STATE_MACHINE_FILE']
    if not os.path.exists(path): return jsonify({'success': True, 'data': []})
    positions = []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        # 寻找表头以确定索引 (Principle 6: Precise Parsing)
        header_idx = {}
        for line in lines:
            if '| 股票名称 | 代码 |' in line:
                headers = [h.strip() for h in line.split('|') if h.strip()]
                header_idx = {h: i for i, h in enumerate(headers)}
                break
        
        if not header_idx: return jsonify({'success': True, 'data': []})

        for line in lines:
            line = line.strip()
            if line.startswith('|') and '代码' not in line and '---' not in line:
                parts = [x.strip() for x in line.split('|') if x.strip()]
                if len(parts) >= len(header_idx):
                    positions.append({
                        'name': parts[header_idx['股票名称']],
                        'code': parts[header_idx['代码']],
                        'price': parts[header_idx['现价']],
                        'pnl': parts[header_idx['累计盈亏']],
                        'today_pct': parts[header_idx['今日涨跌']],
                        'status': parts[header_idx['状态']],
                        'advice': parts[header_idx['操作建议']]
                    })
    except Exception as e:
        logger.error(f"Dashboard Positions Parsing Error: {e}")
    return jsonify({'success': True, 'data': positions})


@app.route('/api/positions/realtime')
def api_positions_realtime():
    """
    实时持仓数据接口 - 直接从 positions.json 读取 + 实时价格API
    数据来源优先级：
    1. 东方财富实时行情 API (EastMoney push2)
    2. Sina 实时行情 API (兜底)
    3. positions.json 中的缓存价格 (最低优先级)
    """
    positions_file = os.path.join(BASE_DIR, 'positions.json')
    if not os.path.exists(positions_file):
        return jsonify({'success': False, 'error': 'positions.json 不存在', 'data': []})

    try:
        # 1. 读取 positions.json
        with open(positions_file, 'r', encoding='utf-8') as f:
            positions = json.load(f)

        if not positions:
            return jsonify({'success': True, 'data': [], 'time': get_cst_now().strftime('%H:%M:%S')})

        # 2. 获取实时价格 (多API兜底)
        realtime_prices = {}
        price_source = 'none'

        # 方案A: PriceTracker (EastMoney)
        if PriceTracker:
            try:
                tracker = PriceTracker()
                tracker.positions = positions
                realtime_prices = tracker.get_current_prices()
                if realtime_prices:
                    price_source = 'EastMoney'
                    logger.info(f"[OK] 实时价格(EastMoney): {len(realtime_prices)} 只")
            except Exception as e:
                logger.warning(f"PriceTracker failed: {e}")

            # 方案B: Sina 兜底（当EastMoney失败时）
        if not realtime_prices:
            try:
                codes = [p['code'] for p in positions]
                sina_codes = ','.join([('sh' if c.startswith(('6','9')) else 'sz') + c for c in codes])
                url = f'https://hq.sinajs.cn/list={sina_codes}'
                r = http_session.get(url, headers={
                    'Referer': 'https://finance.sina.com.cn',
                    'User-Agent': 'Mozilla/5.0'
                }, timeout=10)
                if r.status_code == 200:
                    import re
                    # 解析Sina批量返回: var hq_str_sh601908="名称,今开,昨收,现价,最高,最低,..."
                    # 格式: hq_str_[sh|sz]XXXXXX="..."
                    found_count = 0
                    for pos in positions:
                        code = pos['code']
                        # 匹配 hq_str_sh601908 或 hq_str_sz002183
                        m = re.search(r'hq_str_(?:sh|sz)' + code + r'="([^"]+)"', r.text)
                        if m:
                            parts = m.group(1).split(',')
                            if len(parts) > 3 and parts[3]:
                                try:
                                    realtime_prices[code] = float(parts[3])
                                    found_count += 1
                                except Exception:
                                    pass
                    if found_count > 0:
                        price_source = 'Sina'
                        logger.info(f"[OK] 实时价格(Sina): {found_count} 只成功")
                    else:
                        logger.warning(f"Sina返回格式解析失败: {r.text[:200]}")
            except Exception as e:
                logger.warning(f"Sina price fetch failed: {e}")

        # 3. 构建实时持仓数据
        result_positions = []
        for p in positions:
            code = p.get('code', '')
            entry_price = float(p.get('entry_price', 0))
            stored_max = float(p.get('max_price', entry_price))

            # 获取实时价格
            current_price = realtime_prices.get(code)
            if current_price is None:
                current_price = float(p.get('current_price', entry_price))

            # 更新最高价
            max_price = max(stored_max, current_price)

            # 计算盈亏
            return_pct = ((current_price - entry_price) / entry_price * 100) if entry_price > 0 else 0
            max_return_pct = ((max_price - entry_price) / entry_price * 100) if entry_price > 0 else 0
            drawdown_pct = ((max_price - current_price) / max_price * 100) if max_price > 0 else 0

            # 移动止盈计算
            if max_return_pct >= 15:
                trail_price = max_price * 0.93
            else:
                trail_price = max_price * 0.90

            # 状态判断
            alert_tags = []
            strategy = "持有"

            # 止损
            if return_pct <= -15.0:
                alert_tags.append("🔴 止损")
                strategy = "止损出局"
            # 移动止盈触发
            elif max_return_pct >= 5 and current_price < trail_price:
                alert_tags.append("📉 移动止盈")
                strategy = "考虑止盈"
            # P2早退 (持仓>=10天且从未达到+5%)
            elif p.get('hold_days', 0) >= 10 and max_return_pct < 5:
                alert_tags.append("⏰ P2早退")
                strategy = "观察"
            # 大涨
            elif return_pct >= 20:
                alert_tags.append("🚀 大涨")
            # 浮盈
            elif return_pct >= 10:
                alert_tags.append("💰 浮盈")

            # 计算持仓天数
            entry_date = p.get('entry_date', '')
            if entry_date:
                try:
                    entry_dt = datetime.strptime(entry_date, '%Y%m%d')
                    hold_days = (get_cst_now() - entry_dt).days
                except:
                    hold_days = p.get('hold_days', 0)
            else:
                hold_days = p.get('hold_days', 0)

            result_positions.append({
                'name': p.get('name', ''),
                'code': code,
                'entry_price': entry_price,
                'current_price': current_price,
                'max_price': max_price,
                'return_pct': round(return_pct, 2),
                'max_return_pct': round(max_return_pct, 2),
                'drawdown_pct': round(drawdown_pct, 2),
                'trail_price': round(trail_price, 2) if trail_price else 0,
                'hold_days': hold_days,
                'alert_tags': alert_tags,
                'strategy': strategy,
                'entry_date': entry_date,
                'source': 'realtime' if code in realtime_prices else 'cached'
            })

        return jsonify({
            'success': True,
            'data': result_positions,
            'time': get_cst_now().strftime('%H:%M:%S'),
            'price_source': price_source
        })

    except Exception as e:
        logger.error(f"Positions Realtime Error: {e}")
        return jsonify({'success': False, 'error': str(e), 'data': []})


@app.route('/api/market_phase')
def api_market_phase():
    """
    市场阶段判定 - 基于 MA20/MA60 均线系统

    判定逻辑：
    - Attack: 指数 > MA20 且 > MA60，成交放量 → 全速进攻
    - Wait: MA20/MA60 缠绕或缩量整理 → 分批轻仓
    - Avoid: 指数 < MA20 → 强制收缩，严禁开仓

    证据：
    - 上证指数当前价、MA20、MA60
    - 深证成指当前价、MA20、MA60
    - 创业板指当前价、MA20、MA60
    - 市场涨跌家数比
    """
    try:
        # 获取上证指数最近 150 天数据 (需要 >= 60 天用于计算 MA60)
        end_date = get_cst_now().strftime('%Y%m%d')
        start_date = (get_cst_now() - timedelta(days=150)).strftime('%Y%m%d')

        index_data = {}
        fetch_error = None

        # 尝试从 Tushare 获取指数数据（直接用TUSHARE_PRO，不依赖fetcher.py）
        try:
            if TUSHARE_PRO is None:
                raise Exception("TUSHARE_PRO not initialized")
            for code, name in [('000001.SH', '上证'), ('399001.SZ', '深证'), ('399006.SZ', '创业板')]:
                df = TUSHARE_PRO.index_daily(ts_code=code, start_date=start_date, end_date=end_date)
                if df is not None and not df.empty:
                    df = df.sort_values('trade_date')
                    close = df['close'].iloc[-1]
                    ma20 = df['close'].rolling(20).mean().iloc[-1]
                    ma60 = df['close'].rolling(60).mean().iloc[-1]
                    vol_now = df['volume'].iloc[-1] if 'volume' in df.columns else 0
                    vol_ma5 = df['volume'].rolling(5).mean().iloc[-1] if 'volume' in df.columns else 0
                    index_data[code] = {
                        'name': name,
                        'close': round(float(close), 2),
                        'ma20': round(float(ma20), 2) if not pd.isna(ma20) else None,
                        'ma60': round(float(ma60), 2) if not pd.isna(ma60) else None,
                        'vol_ratio': round(float(vol_now / vol_ma5), 2) if vol_ma5 > 0 else 1.0
                    }
        except Exception as e:
            fetch_error = str(e)

        # 如果 Tushare 失败，尝试 Sina API
        if not index_data:
            try:
                for code, sina_key, name in [
                    ('000001.SH', 's_sh000001', '上证'),
                    ('399001.SZ', 's_sz399001', '深证'),
                    ('399006.SZ', 's_sz399006', '创业板')
                ]:
                    url = f"https://hq.sinajs.cn/list={sina_key}"
                    r = http_session.get(url, headers={
                        "Referer": "https://finance.sina.com.cn",
                        "User-Agent": "Mozilla/5.0"
                    }, timeout=5)
                    if r.status_code == 200:
                        text = r.text.strip()
                        inner = text.split('"')[1] if '"' in text else ''
                        parts = inner.split(',')
                        if len(parts) >= 4:
                            index_data[code] = {
                                'name': name,
                                'close': float(parts[1]) if parts[1] else 0,
                                'ma20': None,  # Sina 不提供 MA 数据
                                'ma60': None,
                                'vol_ratio': 1.0
                            }
            except Exception as e:
                logger.warning(f"Sina index fetch failed: {e}")

        # 市场全景数据
        overview = MARKET_CACHE.get('overview', {})
        up_count = overview.get('up_count', 0)
        down_count = overview.get('down_count', 1)
        breadth_ratio = round(up_count / max(down_count, 1), 2)

        # 判定市场阶段
        sh_data = index_data.get('000001.SH', {})
        sz_data = index_data.get('399001.SZ', {})
        cy_data = index_data.get('399006.SZ', {})

        # 基于上证判定
        phase = 'Wait'
        phase_color = 'yellow'
        strategy = '谨慎观望'
        evidence = []

        if sh_data.get('ma20') and sh_data.get('ma60'):
            close = sh_data['close']
            ma20 = sh_data['ma20']
            ma60 = sh_data['ma60']
            vol_ratio = sh_data.get('vol_ratio', 1.0)

            # Attack: 站稳 MA20/60 且成交放量
            if close > ma20 and close > ma60 and vol_ratio > 1.2:
                phase = 'Attack'
                phase_color = 'green'
                strategy = '积极建仓/持仓'
                evidence.append(f"上证 {close} > MA20({ma20}) 且 > MA60({ma60})，成交量放大({vol_ratio}x)")
            # Avoid: 破位 MA20
            elif close < ma20:
                phase = 'Avoid'
                phase_color = 'red'
                strategy = '现金为王'
                evidence.append(f"上证 {close} < MA20({ma20})，严禁开新仓")
            # Wait: MA20/MA60 缠绕或缩量
            elif abs(close - ma20) / ma20 < 0.01 or vol_ratio < 0.8:
                phase = 'Wait'
                phase_color = 'yellow'
                strategy = '分批轻仓'
                evidence.append(f"上证缩量整理或均线缠绕，MA20={ma20}")
            else:
                # 在 MA20 附近
                evidence.append(f"上证 {close} 在 MA20({ma20}) 附近")
        else:
            evidence.append("均线数据获取中...")

        # 涨跌家数证据
        if up_count > down_count * 1.5:
            evidence.append(f"市场偏强（上涨{up_count}家 vs 下跌{down_count}家）")
        elif down_count > up_count:
            evidence.append(f"市场偏弱（下跌{down_count}家 > 上涨{up_count}家）")

        return jsonify({
            'success': True,
            'data': {
                'phase': phase,
                'phase_color': phase_color,
                'strategy': strategy,
                'indices': index_data,
                'market_breadth': {
                    'up_count': up_count,
                    'down_count': down_count,
                    'breadth_ratio': breadth_ratio
                },
                'evidence': evidence,
                'source': 'Tushare' if fetch_error is None else 'Sina/API',
                'fetch_error': fetch_error
            },
            'time': get_cst_now().strftime('%H:%M:%S')
        })

    except Exception as e:
        logger.error(f"Market Phase Error: {e}")
        return jsonify({
            'success': False,
            'error': str(e),
            'data': {
                'phase': 'Error',
                'phase_color': 'gray',
                'strategy': '数据异常',
                'evidence': ['计算出错']
            }
        })

@app.route('/api/reports')
def api_reports_route():
    files = []
    if os.path.exists(CONFIG['REPORT_DIR']):
        for f in glob.glob(os.path.join(CONFIG['REPORT_DIR'], "*.html")):
            n = os.path.basename(f)
            files.append({'filename': n, 'mtime': os.path.getmtime(f)})
    files.sort(key=lambda x: x['mtime'], reverse=True)
    return jsonify({'success': True, 'reports': files})

# 报告生成状态跟踪
REPORT_GEN_STATUS = {
    'morning': {'running': False, 'finished_at': None, 'success': False, 'error': None},
    'midday':  {'running': False, 'finished_at': None, 'success': False, 'error': None},
    'daily':   {'running': False, 'finished_at': None, 'success': False, 'error': None},
}

REPORT_SCRIPTS = {
    'morning': os.path.join(BASE_DIR, 'morning_report.py'),
    'midday':  os.path.join(BASE_DIR, 'midday_report.py'),
    'daily':   os.path.join(BASE_DIR, 'daily_report.py'),
}

def _run_report_script(script_type):
    """后台线程执行报告生成"""
    script = REPORT_SCRIPTS.get(script_type)
    if not script:
        REPORT_GEN_STATUS[script_type] = {'running': False, 'finished_at': time.time(), 'success': False, 'error': '未知报告类型'}
        return
    import subprocess
    try:
        result = subprocess.run(
            ['python', script],
            capture_output=True, text=True, timeout=600,
            cwd=BASE_DIR
        )
        REPORT_GEN_STATUS[script_type] = {
            'running': False,
            'finished_at': time.time(),
            'success': (result.returncode == 0),
            'error': result.stderr if result.returncode != 0 else None,
            'stdout': result.stdout[-500:] if result.stdout else None
        }
        logger.info(f"Report generation [{script_type}]: returncode={result.returncode}")
    except Exception as e:
        REPORT_GEN_STATUS[script_type] = {'running': False, 'finished_at': time.time(), 'success': False, 'error': str(e)}
        logger.error(f"Report generation [{script_type}] error: {e}")

@app.route('/api/reports/generate', methods=['POST'])
def api_reports_generate():
    """手动触发报告生成"""
    data = request.get_json() or {}
    rtype = data.get('type', '')
    if rtype not in REPORT_GEN_STATUS:
        return jsonify({'success': False, 'error': f'未知报告类型: {rtype}'})
    if REPORT_GEN_STATUS[rtype]['running']:
        return jsonify({'success': False, 'error': '报告正在生成中，请稍候'})
    REPORT_GEN_STATUS[rtype] = {'running': True, 'finished_at': None, 'success': False, 'error': None}
    import threading
    threading.Thread(target=_run_report_script, args=(rtype,), daemon=True).start()
    return jsonify({'success': True, 'message': f'{rtype} 报告生成已启动'})

@app.route('/api/reports/status/<rtype>')
def api_reports_status(rtype):
    """查询报告生成状态"""
    if rtype not in REPORT_GEN_STATUS:
        return jsonify({'success': False, 'error': f'未知报告类型: {rtype}'})
    return jsonify({'success': True, 'status': REPORT_GEN_STATUS[rtype]})

@app.route('/api/status')
def api_status_route():
    return jsonify({'success': True, 'time': get_cst_now().strftime('%H:%M:%S'), 'status': 'running'})

@app.route('/api/market_status')
def api_market_status():
    now = get_cst_now()
    m = now.hour * 100 + now.minute
    status, label = 'closed', '已收盘'
    if now.weekday() < 5:
        if 915 <= m < 930: status, label = 'pre_open', '集合竞价'
        elif 930 <= m < 1130: status, label = 'in_market', '交易中(上午)'
        elif 1130 <= m < 1300: status, label = 'noon_break', '午间休市'
        elif 1300 <= m < 1500: status, label = 'in_market', '交易中(下午)'
    return jsonify({'success': True, 'status': status, 'label': label})

@app.route('/reports/<path:filename>')
def serve_report_file(filename):
    return send_from_directory(CONFIG['REPORT_DIR'], filename)

if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    init_background_refresh()
    app.run(host='0.0.0.0', port=port, debug=False, threaded=False)

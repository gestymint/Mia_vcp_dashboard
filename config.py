"""
量化策略全局配置参数
本文件已废弃，所有策略参数统一在 config/strategy_params.py 中定义
请使用: from config.strategy_params import *
"""

import sys
import os

# 添加config目录到路径（用于导入strategy_params）
_config_dir = os.path.join(os.path.dirname(__file__), 'config')
if _config_dir not in sys.path:
    sys.path.insert(0, _config_dir)

# ==================== 从唯一真理源导入所有参数 ====================
# 注意：由于 config.py 文件与 config 目录同名，需直接从 config 目录导入
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "strategy_params",
    os.path.join(_config_dir, 'strategy_params.py')
)
_sp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_sp)

# 将 strategy_params 的所有公开参数复制到当前命名空间
__all__ = [
    'STOP_LOSS', 'MIN_PROFIT_BEFORE_TRAIL', 'TRAIL_THRESHOLD_LOW',
    'TRAIL_THRESHOLD_HIGH', 'MAX_HOLD_DAYS', 'P2_ENABLED',
    'P2_EARLY_EXIT_DAYS', 'P2_PEAK_THRESHOLD', 'BUY_SCORE_MIN',
    'BUY_SCORE_MAX', 'MAX_POSITIONS', 'MIN_HOLD_DAYS',
    'SLIP_RATE', 'COMMISSION', 'BACKTEST_START', 'BACKTEST_END',
    'START_DATE', 'END_DATE', 'MAX_HOLD', 'TRAIL_STOP'
]

STOP_LOSS = _sp.STOP_LOSS
MIN_PROFIT_BEFORE_TRAIL = _sp.MIN_PROFIT_BEFORE_TRAIL
TRAIL_THRESHOLD_LOW = _sp.TRAIL_THRESHOLD_LOW
TRAIL_THRESHOLD_HIGH = _sp.TRAIL_THRESHOLD_HIGH
MAX_HOLD_DAYS = _sp.MAX_HOLD_DAYS
P2_ENABLED = _sp.P2_ENABLED
P2_EARLY_EXIT_DAYS = _sp.P2_EARLY_EXIT_DAYS
P2_PEAK_THRESHOLD = _sp.P2_PEAK_THRESHOLD
BUY_SCORE_MIN = _sp.BUY_SCORE_MIN
BUY_SCORE_MAX = _sp.BUY_SCORE_MAX
MAX_POSITIONS = _sp.MAX_POSITIONS
MIN_HOLD_DAYS = _sp.MIN_HOLD_DAYS

# ==================== 兼容性别名（供旧代码使用）===================
MAX_HOLD = MAX_HOLD_DAYS  # 旧代码别名
TRAIL_STOP = TRAIL_THRESHOLD_LOW  # 兼容旧代码，默认用低档

# ==================== 其他配置（保持不变）===================
SLIP_RATE = 0.001          # 滑点 0.1%（单边）
COMMISSION = 0.0003        # 佣金 0.03%（单边）

# 回测默认日期
BACKTEST_START = '20230101'
BACKTEST_END = '20251231'
# 兼容性别名（供 backtest_vcp_v2.py 使用）
START_DATE = BACKTEST_START
END_DATE = BACKTEST_END

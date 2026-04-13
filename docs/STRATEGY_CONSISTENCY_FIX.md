# 策略参数一致性修复计划

**生成日期**: 2026-03-30  
**负责人**: Rocky

---

## 一、问题汇总

### 1. 持仓天数计算不一致
| 文件 | 计算方式 | 问题 |
|------|----------|------|
| mia_rocky_v3_1.py | 自然日 (timedelta) | ❌ |
| daily_report.py | 混用（既有自然日也有交易日） | ❌ |
| midday_report.py | 自然日 | ❌ |
| morning_report.py | 自然日 | ❌ |
| dashboard/dashboard.py | 交易日 (bdate_range) | ✅ |
| 回测脚本 | 交易日 | ✅ |

**标准**: 生产/回测/Dashboard全部使用**交易日**计算持仓天数

### 2. 数据结构问题
| 问题 | 位置 | 修复方案 |
|------|------|----------|
| positions.json缺少shares字段 | 全局 | 补充shares字段 |
| trades.json price vs entry_price语义重复 | 全局 | 统一使用entry_price |
| trades.html表头重复 | Dashboard | 合并为"价格"列 |

### 3. 硬编码参数不一致
- check_positions.py, check_realtime.py 使用-10%止损（应为-15%）
- 多个文件混用30天/50天超时（标准为50天）

---

## 二、修复任务清单

### Task 1: 统一持仓天数计算（交易日）
- [ ] mia_rocky_v3_1.py: 修改持仓天数为交易日计算
- [ ] daily_report.py: 清理混用的自然日代码
- [ ] midday_report.py: 修改为交易日
- [ ] morning_report.py: 修改为交易日

### Task 2: 修复数据结构
- [ ] positions.json: 添加shares字段
- [ ] mia_rocky_v3_1.py: 记录shares到positions.json
- [ ] trades.json: 清理price/entry_price重复

### Task 3: 修复Dashboard展示
- [x] trades.html: 合并"成交价"+"买入价"为"价格"（2026-03-30完成）
- [x] trades.html: 确认现价和盈亏率显示正确（2026-03-31确认）
- [x] trades.html: 买入记录持仓(交易日)改为前端动态计算（2026-03-31修复）
- [x] dashboard.py: 统一使用交易日计算（2026-03-30完成）

### Task 4: 修复硬编码参数
- [ ] check_positions.py: 修正止损阈值为-15%
- [ ] check_realtime.py: 修正止损阈值为-15%
- [ ] 全面清理30天超时硬编码

---

## 三、验证方案

修复完成后执行以下验证：

1. **持仓天数验证**: 对比 dashboard.py 和 mia_rocky_v3_1.py 的持仓天数，应一致
2. **数据完整性**: positions.json 和 trades.json 字段完整
3. **Guard回归测试**: 运行 guard_test_suite.py 确保功能正常

---

## 四、生产标准参数（唯一真理源）

```python
STOP_LOSS = -0.15              # 止损15%
MIN_PROFIT_BEFORE_TRAIL = 0.05  # 移动止盈激活5%
TRAIL_THRESHOLD_LOW = 0.10      # peak<15%时，回撤10%触发
TRAIL_THRESHOLD_HIGH = 0.07     # peak>=15%时，回撤7%触发
MAX_HOLD_DAYS = 50               # 超时50个交易日
P2_EARLY_EXIT_DAYS = 10          # P2早退出10个交易日
P2_PEAK_THRESHOLD = 0.05         # P2峰值阈值5%
BUY_SCORE_MIN = 89               # 买入评分下限
BUY_SCORE_MAX = 96               # 买入评分上限
MAX_POSITIONS = 5                # 最大持仓数
```

**注意**: 持仓天数统一使用**交易日**计算（pd.bdate_range 或类似方法）

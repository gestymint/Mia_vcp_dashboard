# 策略文档同步规范

**版本**: 1.0  
**生效日期**: 2026-03-30  
**负责人**: Rocky

---

## 1. 目的

确保团队每次修改代码时，策略参数与最新的策略文档保持一致，避免出现代码与文档脱节的问题。

---

## 2. 核心原则

**代码是事实（Source of Truth），文档是合同（Contract）**

- 所有策略参数必须先在 `config/strategy_params.py` 中定义
- 其他文件引用参数时必须从 `strategy_params.py` 导入
- 每次修改 `strategy_params.py` 后，必须同步更新 `docs/REQUIREMENTS_SPEC.md`

---

## 3. 策略参数清单

以下参数必须保持同步，任何改动都需要同时更新代码和文档：

| 参数名 | 说明 | 当前值 |
|--------|------|--------|
| BUY_SCORE_MIN | 买入评分下限 | 89 |
| BUY_SCORE_MAX | 买入评分上限 | 96 |
| MAX_POSITIONS | 最大持仓数 | 5 |
| POSITION_SIZE | 单只仓位 | 20% |
| STOP_LOSS | 止损阈值 | -15% |
| TRAIL_THRESHOLD_LOW | 移动止盈（peak<15%）| 10% |
| TRAIL_THRESHOLD_HIGH | 移动止盈（peak≥15%）| 7% |
| MIN_PROFIT_BEFORE_TRAIL | 移动止盈激活条件 | 5% |
| MAX_HOLD_DAYS | 最大持仓天数（交易日）| 50 |
| MIN_HOLD_DAYS | 最小持仓天数 | 1 |
| P2_ENABLED | P2早退出开关 | False |
| P2_EARLY_EXIT_DAYS | P2早退出天数 | 10 |
| P2_PEAK_THRESHOLD | P2早退出峰值门槛 | 5% |

---

## 4. 修改流程

### 步骤1：修改代码
修改 `config/strategy_params.py` 中的参数值

### 步骤2：更新文档
同步更新 `docs/REQUIREMENTS_SPEC.md` 中对应的参数值

### 步骤3：提交说明
代码提交信息（commit message）必须包含：
- 修改了哪些参数
- 旧值 → 新值
- 修改原因

---

## 5. 检查机制

Guard 每周一07:30执行策略一致性校验（automation id: guard-2），检查：

1. `config/strategy_params.py` 与 `docs/REQUIREMENTS_SPEC.md` 参数是否一致
2. 关键文件是否正确引用 `strategy_params.py`
3. 如有不一致，发送飞书告警

---

## 6. 违规处理

如果发现代码与文档不一致：
1. Guard 推送告警到飞书
2. 由 Rocky 确认后修复
3. 修复后重新验证

---

## 7. 相关文件

- 策略参数定义: `config/strategy_params.py`
- 策略需求文档: `docs/REQUIREMENTS_SPEC.md`
- 策略一致性检查: `check_strategy_consistency.py`

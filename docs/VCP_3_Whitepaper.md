# VCP-3 评分系统白皮书

> **版本**: v1.0
> **创建日期**: 2026-04-11
> **创建人**: Rocky + Simons
> **基于**: MRS 2.0 VCP 框架 + MRS 3.0 Trinity Convergence 精选改进

---

## 1. 背景与设计理念

### 1.1 为什么要创建VCP-3

| 系统 | 优点 | 缺点 |
|------|------|------|
| **旧版VCP** | 放量突破=加分，符合趋势跟踪逻辑；经过历史回测验证（净值389.6%） | 趋势评分阶梯化（0/20/40）；VCP_5单日波动噪音大；Position阈值粗糙 |
| **VCP-H** | Trend连续评分×10更精细；VCP_5五日聚合更稳定；Position最优区间设计合理 | **VDU质量门控方向性错误**：惩罚VDU>1.0（正常放量），与A股趋势跟踪逻辑冲突 |

**VCP-3目标**：保留旧版VCP的正确逻辑（放量突破=加分），吸收VCP-H三个精细化改进，融合为更优评分系统。

### 1.2 VCP-3设计原则

1. **趋势优先**：放量突破是A股最重要的选股逻辑，不可削弱
2. **精细连续**：用连续评分替代阶梯评分，提高区分度
3. **稳定低噪**：用五日聚合替代单日波动，减少噪音
4. **拒绝VDU误导**：不把正常放量当作缺陷惩罚

---

## 2. 评分架构

### 2.1 四维度总分100分

| 维度 | 权重 | 说明 |
|------|------|------|
| **趋势 (Trend)** | 40分 | 均线多头排列强度 + 乖离惩罚 |
| **动能 (Momentum)** | 30分 | ADR驱动（20日平均波动率） + 收缩（5日聚合波幅） |
| **量价 (Volume)** | 20分 | 放量突破为加分项（维持旧版逻辑） |
| **位置 (Position)** | 10分 | 距离MA20的最优区间 |

### 2.2 与旧版VCP对比

| 改进点 | 旧版VCP | VCP-3 |
|--------|---------|-------|
| Trend评分 | 阶梯0/20/40 | **连续×10，上限40，乖离惩罚** |
| VCP_5计算 | 单日波幅 | **5日聚合波幅** |
| Position阈值 | 阶梯0/5/10 | **连续，最优5-15%得满分** |
| VDU门控 | 无 | **无（保持旧版逻辑）** |

---

## 3. 评分算法详解

### 3.1 趋势强度模块 (Trend Strength, 40分)

**目标**：验证价格是否处于多头排列，以及乖离是否合理。

#### 3.1.1 均线排列计算

```python
ma5  = MA(close, 5)
ma10 = MA(close, 10)
ma20 = MA(close, 20)
ma60 = MA(close, 60)

# 排列得分：检查多头排列程度
alignment = 0
if close > ma5:  alignment += 0.25
if ma5 > ma10:   alignment += 0.25
if ma10 > ma20:  alignment += 0.25
if ma20 > ma60:  alignment += 0.25
# alignment范围: 0 ~ 1.0
```

#### 3.1.2 乖离惩罚

```python
# MA5与MA20的乖离度
deviation = abs(ma5 - ma20) / ma20 * 100  # 百分比

# 乖离惩罚：乖离越大，扣分越多
if deviation > 10:
    penalty = (deviation - 10) * 1.5  # 超过10%部分，每1%扣1.5分
elif deviation > 5:
    penalty = (deviation - 5) * 0.5   # 5-10%部分，每1%扣0.5分
else:
    penalty = 0
```

#### 3.1.3 最终Trend评分

```python
trend_score = min(alignment * 40 - penalty, 40)
# 上限40分，下限0分
# alignment=1.0（完美多头排列）且乖离<5% → 40分
# alignment=0.5（部分多头）且乖离>15% → 低分
```

**评分特征**：
- 完美多头排列（close>MA5>MA10>MA20>MA60）且乖离<5% → 40分
- 连续评分，非阶梯打分
- 乖离过大（>10%）开始惩罚，避免追高风险

---

### 3.2 动能与收缩模块 (Momentum & Contraction, 30分)

**目标**：捕捉"股性活跃 + 弹簧压缩"的股票。

#### 3.2.1 ADR动能评分 (15分)

```python
# ADR_20 = 20日平均日波幅
adr_20 = mean((high - low) / close * 100 for last 20 days)

# ADR评分：对数映射，越高越好
if adr_20 >= 4:      adr_score = 15
elif adr_20 >= 3:    adr_score = 12
elif adr_20 >= 2.5:  adr_score = 10
elif adr_20 >= 2:    adr_score = 7
elif adr_20 >= 1.5:  adr_score = 4
else:                adr_score = 2
```

#### 3.2.2 收缩评分 (15分)

**关键改进**：使用5日聚合波幅替代单日波幅。

```python
# 旧版（单日波幅）- 噪音大
vcp_5_single = (high - low) / close * 100

# VCP-3（五日聚合波幅）- 更稳定
high_5d_max  = max(high of last 5 days)
low_5d_min   = min(low of last 5 days)
vcp_5_agg    = (high_5d_max - low_5d_min) / close * 100
```

```python
# 收缩评分：波幅越低，"弹簧"压得越紧
if vcp_5_agg <= 3:      contraction_score = 15
elif vcp_5_agg <= 5:    contraction_score = 12
elif vcp_5_agg <= 8:    contraction_score = 10
elif vcp_5_agg <= 12:   contraction_score = 7
elif vcp_5_agg <= 20:   contraction_score = 4
else:                    contraction_score = 2
```

#### 3.2.3 最终Momentum评分

```python
momentum_score = adr_score + contraction_score  # 上限30分
```

---

### 3.3 量价模块 (Volume, 20分)

**目标**：识别放量突破的强势股票。

**重要**：本模块**维持旧版逻辑**，不引入VDU质量门控。

```python
vol_5  = mean(volume of last 5 days)
vol_20 = mean(volume of last 20 days)

# 放量突破为加分项
if vol_5 > vol_20 * 1.5:    volume_score = 20  # 显著放量
elif vol_5 > vol_20 * 1.2:  volume_score = 15  # 温和放量
elif vol_5 > vol_20:        volume_score = 10  # 轻微放量
elif vol_5 > vol_20 * 0.8:   volume_score = 5   # 持平
else:                        volume_score = 0   # 缩量（不减分）
```

**设计理念**：
- 放量上涨是A股最常见的强势信号
- **不减分**：缩量股票不减分（仅不给分），避免误杀横盘整理股票
- **加分制**：只有放量股票才能获得量价分数

---

### 3.4 位置模块 (Position, 10分)

**目标**：寻找回调到合理支撑位的股票。

#### 3.4.1 距离MA20百分比

```python
price_vs_ma20 = (close - ma20) / ma20 * 100  # 百分比
```

#### 3.4.2 Position评分

```python
# 连续评分：距离MA20越近越容易获得高分
if 5 <= price_vs_ma20 <= 15:   position_score = 10  # 最优区间
elif 3 <= price_vs_ma20 < 5:   position_score = 8   # 略低
elif 15 < price_vs_ma20 <= 25: position_score = 8   # 略高
elif 0 <= price_vs_ma20 < 3:   position_score = 5   # 太近
elif 25 < price_vs_ma20 <= 35: position_score = 5   # 太远
elif -5 <= price_vs_ma20 < 0:  position_score = 3   # 略微破位
else:                           position_score = 0   # 明显破位
```

**设计理念**：
- 最优入场区间：距MA20的5-15%（有支撑但不追高）
- 连续评分替代阶梯评分
- 轻微破位（-5%~0）仍可得分，避免错过反弹机会

---

## 4. 选股标准

### 4.1 分数等级

| 等级 | 分数范围 | 说明 |
|------|---------|------|
| 💎 极力推荐 | **89-96分** | 四维度均衡，适合中线持有 |
| 🎯 关注 | 80-88分 | 部分维度优秀，可观察 |
| ⚠️ 观察 | 70-79分 | 有亮点但需进一步验证 |
| 🔇 放弃 | <70分 | 不满足选股标准 |

### 4.2 必须满足的条件

1. **分数 >= 89分**
2. **Trend >= 20分**（必须有多头趋势）
3. **Volume >= 10分**（必须有放量配合）
4. **持仓周期**：50个交易日（±10天弹性）

---

## 5. 与旧版VCP、VCP-H对比

### 5.1 算法逻辑对比

| 模块 | 旧版VCP | VCP-H | **VCP-3** |
|------|---------|-------|-----------|
| Trend | 阶梯0/20/40 | 连续×10+乖离惩罚 | **连续×10+乖离惩罚** |
| Momentum | 单日VCP_5 | 5日聚合VCP_5 | **5日聚合VCP_5** |
| Volume | 放量加分 | VDU质量门控（惩罚放量） | **维持放量加分** |
| Position | 阶梯0/5/10 | 连续5-15%满分 | **连续5-15%满分** |
| VDU门控 | 无 | 有（争议） | **无** |

### 5.2 分数分布对比（2026-04-11数据）

| 指标 | 旧版VCP | VCP-H | VCP-3 |
|------|---------|-------|-------|
| >=85分 | 45只 | 147只 | 待测算 |
| >=89分 | ~30只 | ~80只 | 待测算 |
| >=95分 | 5只 | 0只 | 待测算 |
| 最高分 | 95.0 | 94.45 | 待测算 |

### 5.3 名单重叠分析

| 对比 | 旧版 vs VCP-H | 旧版 vs VCP-3（预期） |
|------|---------------|---------------------|
| 85+重叠率 | 6.7%（仅3只） | 预计>60% |
| 差异原因 | VDU惩罚正常放量 | 保留放量加分逻辑 |

---

## 6. 实盘操作指南

### 6.1 买入流程

1. **每日扫描**：收盘后计算全市场VCP-3评分
2. **筛选候选**：分数 >= 89分，Trend >= 20，Volume >= 10
3. **人工判断**：结合市场环境、板块轮动、个人经验
4. **分批建仓**：首次买入不超过总仓位30%

### 6.2 持仓管理

| 规则 | 参数 |
|------|------|
| 止损 | -15% |
| 移动止盈（A2） | peak<15%→回撤10%；peak≥15%→回撤7% |
| 早退出（P2） | 持仓>=10天且peak<5% |
| 最大持仓 | 50个交易日 |

### 6.3 仓位分配

| VCP-3分数 | 建议仓位 |
|-----------|---------|
| 93-96分 | 20-25% |
| 90-92分 | 15-20% |
| 89-89分 | 10-15% |

---

## 7. 技术实现

### 7.1 文件结构

```
D:\stock_report_system\
├── vcp3/
│   ├── run_vcp3.py          # VCP-3评分主脚本
│   ├── vcp3_scores.parquet # 评分缓存
│   └── vcp3_report.html     # 评分报告
├── backtest_cache/
│   └── daily_fullmarket.parquet  # 日线数据
└── config/
    └── strategy_params.py    # 策略参数
```

### 7.2 数据依赖

| 数据字段 | 来源 | 说明 |
|---------|------|------|
| close, high, low | daily_fullmarket.parquet | 价格数据 |
| vol | daily_fullmarket.parquet | 成交量（手） |
| date | daily_fullmarket.parquet | 交易日期 |

---

## 8. 常见问题

### Q1: 为什么去掉VDU门控？

**A**: VDU = Vol5/Vol20，是"相对缩量指标"。A股放量突破才是强势信号，VDU>1.0的股票不应被惩罚。旧版VCP没有VDU门控，实盘效果良好（净值389.6%）。

### Q2: VCP-3和旧版VCP选出的股票差异大吗？

**A**: 预期重叠率>60%。主要差异来自Trend连续评分和VCP_5五日聚合，这两个改进会增加区分度但不会颠覆选股方向。

### Q3: VCP-3需要回测验证吗？

**A**: 是的。建议用历史数据回测，对比VCP-3与旧版VCP的实盘效果差异。

---

## 9. 版本历史

| 版本 | 日期 | 修改内容 |
|------|------|---------|
| v1.0 | 2026-04-11 | 初始版本：保留旧版框架 + 吸收VCP-H三个改进 |

---

## 10. 签发

**Simons & Rocky 联合创建**

*本白皮书是MRS评分系统的第三版迭代，融合了MRS 2.0的实战经验与MRS 3.0的精细化改进。*

# PRD: Dashboard Market Module Integration & P2 Phase 2.0 Implementation

**Status**: For Review (v2.3)  
**Owner**: He Laoshi (PM)  
**Stakeholders**: Mia (Boss), Rocky (TL), Will (Dev), Simons (Quant)  
**Last Updated**: 2026-04-07

---

## 1. 需求背景与目标 (Context & Objectives)

针对 2.0 升级过程中出现的 Dashboard 市场模块数据不准（仅局部统计）、指数信息不全（缺少涨跌幅）及决策表述不直观等体验痛点，本 PRD 进行专项优化。

**核心目标**：
1.  **全局视野**：市场宽度数据必须覆盖“全 A 股”市场（约 5000+ 只），而非仅局部扫描池。
2.  **决策透明**：优化 P2 阶段的“决策证据”表述，使其具备专业操盘手体感。
3.  **信息补完**：大盘指数增加实时涨跌、涨跌幅展示。
4.  **成本控制**：取消 5min 自动后台刷新，改为“加载即刷新 + 手动刷新”模式。

---

## 2. 模块定义与优化 (Module Definition)

### 2.1 整合视图：Market Pulse (市场脉搏)
Dashboard 首页顶部区域将整合为三个子板块：

| 板块 | 核心展示内容 | 1.0 遗产保留 |
| :--- | :--- | :--- |
| **P2 决策核心** | **决策建议 (Suggestion)**: 格式 `[状态] [证据数据] [行动指令]` | 红色高亮预警 |
| **指数实况 (T+0)** | 上证、深证、创业板、沪深300 的 **现价、涨跌、涨跌幅 (%)** | 实时跳动特效 |
| **全市场统计** | **全场上涨、全场下跌、涨跌停统计** (必须覆盖全 A 股 5000+ 只) | 市场温度直方图 |

### 2.2 P2 市场阶段 2.0 量化判定逻辑 (Brain Logic)
根据 2.0 讨论结论及 Simons 的量化建议，P2 阶段不再仅依赖单一指数，而是多维审计：

#### A. 核心趋势 (Core Trend - 权重 50%)
基于 **上证指数 (000001.SH)** 的均线系统：
*   **P2 进攻期 (Attack)**: $Close > MA20$ 且 $Close > MA60$。
*   **震荡观望区 (Wait)**: $MA20 < Close < MA60$ 或 $Close$ 在均线附近缠绕。
*   **风险回避区 (Avoid)**: $Close < MA20$。

#### B. 市场广度 (Breadth - 权重 30%)
*   **指标**: 全市场股票中 $Price > MA20$ 的家数占比。
*   **阈值**:
    *   **极度活跃**: $> 70\%$ (需警惕均值回归风险)。
    *   **健康温和**: $40\% - 70\%$ (P2 最佳参与期)。
    *   **冰点/空头**: $< 30\%$ (置信度降低)。

#### C. 波动率环境 (Volatility - 权重 20%)
*   **指标**: 指数 20 日 ADR (Average Daily Range) 的斜率。
*   **逻辑**: 波动率从收缩转为平稳扩张是 P2 启动的优质信号。

---

## 3. 交互与展示需求 (UI/UX)

1.  **证据与表述 (Professionalism)**: 
    *   看板必须显示判定 P2 阶段的原始数据，并给出明确建议。
    *   **P2 进攻期 (Attack)**: `[进攻] 指数({price})站稳 MA20/MA60。证据: MA20({ma20}) 趋势向上。策略: 寻找 VCP 突破标的，积极建仓。`
    *   **震荡观望区 (Wait)**: `[观望] 指数({price})在均线区间震荡。证据: 价格处于 MA20/MA60 之间。策略: 控制仓位，仅博弈 Tier 1 极品标的。`
    *   **风险回避区 (Avoid)**: `[回避] 指数({price})失守 MA20。证据: 价格低于 MA20({ma20})。策略: 严禁开新仓，执行高位个股止盈/止损。`
2.  **颜色语义化**:
    *   **Attack**: 翡翠绿 (Emerald Green)。
    *   **Wait**: 金色 (Golden Yellow)。
    *   **Avoid**: 警示红 (Warning Red)。
3.  **运行机制优化**:
    *   取消后台 5min 自动轮询。
    *   **刷新逻辑**: 仅在“页面初次加载”或“手动点击刷新按钮”时触发 API 调用。

---

## 4. 后端接口需求 (API Specification)

**Endpoint**: `/api/market_pulse` (GET)  
**Response Structure**:
```json
{
  "success": true,
  "data": {
    "p2": {
      "phase": "Attack",
      "pve_score": 85,
      "suggestion": "[进攻] 上证指数(3050)站稳 MA20(3020)。策略：寻找 VCP 突破标的，积极建仓。",
      "evidence": { "close": 3050, "ma20": 3020, "ma60": 3010, "breadth": 0.58 }
    },
    "indices": [
      { "name": "上证指数", "price": 3050.12, "change": 13.52, "pct": 0.45, "code": "000001.SH" }
    ],
    "overview": {
      "up_count": 3200, "down_count": 1200, "limit_up": 56, "total_amount": 8500
    },
    "data_freshness": "2026-04-07 14:30:05"
  }
}
```

---

## 5. 验收标准 (AC)

1.  **AC1**: Dashboard 上的“上涨家数”显示为千位数量级（对应全 A 股），而非数十家。
2.  **AC2**: 大盘指数区显示“现价”、“涨跌”及“% 涨跌幅”。
3.  **AC3**: P2 阶段显示文字包含具体的指数点位对比和明确的行动建议。
4.  **AC4**: 页面加载后 `last_updated` 时间戳更新，且后续无自动 API 调用日志。

from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn

doc = Document()

# 设置中文字体
doc.styles['Normal'].font.name = 'Microsoft YaHei'
doc.styles['Normal']._element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')

# 标题
title = doc.add_heading('Mia & Rocky 股票策略系统', 0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle = doc.add_paragraph('需求规格说明书 v1.0')
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle.runs[0].font.size = Pt(14)
subtitle.runs[0].font.color.rgb = RGBColor(128, 128, 128)

doc.add_paragraph()
doc.add_paragraph('日期: 2026年3月27日').alignment = WD_ALIGN_PARAGRAPH.CENTER
doc.add_paragraph('编写: Rocky (AI交易助手)').alignment = WD_ALIGN_PARAGRAPH.CENTER
doc.add_paragraph('审核: Mia').alignment = WD_ALIGN_PARAGRAPH.CENTER

doc.add_page_break()

# 目录
doc.add_heading('目录', 1)
toc_items = [
    '1. 文档说明',
    '2. 系统概述', 
    '3. 核心策略规则',
    '4. 模块功能说明',
    '5. 数据流程',
    '6. 配置文件',
    '7. 重要约定',
    '8. 附录'
]
for item in toc_items:
    doc.add_paragraph(item, style='List Number')

doc.add_page_break()

# 1. 文档说明
doc.add_heading('1. 文档说明', 1)
doc.add_heading('1.1 文档目的', 2)
doc.add_paragraph('本文档详细记录 Mia & Rocky 股票策略系统的所有功能模块、业务规则、技术实现和配置参数，作为系统开发、维护和迭代的唯一权威依据。')

doc.add_heading('1.2 适用范围', 2)
doc.add_paragraph('系统开发人员')
doc.add_paragraph('策略研究人员')
doc.add_paragraph('运维人员')
doc.add_paragraph('未来系统升级参考')

doc.add_heading('1.3 变更记录', 2)
table = doc.add_table(rows=2, cols=4)
table.style = 'Light Grid Accent 1'
hdr_cells = table.rows[0].cells
hdr_cells[0].text = '版本'
hdr_cells[1].text = '日期'
hdr_cells[2].text = '变更内容'
hdr_cells[3].text = '变更人'
row_cells = table.rows[1].cells
row_cells[0].text = 'v1.0'
row_cells[1].text = '2026-03-27'
row_cells[2].text = '初始版本，整合所有模块功能说明'
row_cells[3].text = 'Rocky'

doc.add_page_break()

# 2. 系统概述
doc.add_heading('2. 系统概述', 1)
doc.add_heading('2.1 系统名称', 2)
doc.add_paragraph('Mia & Rocky 股票策略系统 (简称: MRS)')

doc.add_heading('2.2 系统定位', 2)
doc.add_paragraph('基于 Qullamaggie VCP (Volatility Contraction Pattern) 理论的A股趋势跟踪交易系统，通过量化评分筛选强势股票，配合严格的风控规则进行自动化交易管理。')

doc.add_heading('2.3 核心功能', 2)
doc.add_paragraph('1. 市场扫描: 每日扫描A股市场，识别符合VCP形态的股票')
doc.add_paragraph('2. 评分系统: 多维度量化评分，筛选85-95分的极力推荐股')
doc.add_paragraph('3. 三报体系: 早报(8:00) + 午报(13:05) + 晚报(21:00)')
doc.add_paragraph('4. 持仓管理: 自动跟踪持仓，触发风控条件时预警/建议卖出')
doc.add_paragraph('5. 回测验证: 历史数据回测，验证策略有效性')

doc.add_heading('2.4 技术架构', 2)
doc.add_paragraph('数据层: Tushare Pro API + 东方财富API + 本地缓存')
doc.add_paragraph('策略层: VCP评分引擎 + 选股策略 + 风控规则')
doc.add_paragraph('应用层: 三报生成 + 持仓管理 + Dashboard + 回测系统')
doc.add_paragraph('推送层: Notion Database + 飞书Webhook')

doc.add_page_break()

# 3. 核心策略规则
doc.add_heading('3. 核心策略规则', 1)
doc.add_heading('3.1 VCP评分系统', 2)
doc.add_paragraph('评分维度及权重:')
table = doc.add_table(rows=6, cols=3)
table.style = 'Light Grid Accent 1'
hdr_cells = table.rows[0].cells
hdr_cells[0].text = '维度'
hdr_cells[1].text = '权重'
hdr_cells[2].text = '说明'

data = [
    ['趋势得分', '40分', '均线多头排列判断'],
    ['动量得分', '30分', '波动率收缩 + ADR评估'],
    ['量价得分', '20分', '成交量趋势判断'],
    ['位置得分', '10分', '相对20日均线位置'],
    ['总分', '100分', '-']
]
for i, row_data in enumerate(data, 1):
    row_cells = table.rows[i].cells
    row_cells[0].text = row_data[0]
    row_cells[1].text = row_data[1]
    row_cells[2].text = row_data[2]

doc.add_heading('3.2 买入规则', 2)
doc.add_paragraph('候选股阈值: 70分（进入观察列表）')
doc.add_paragraph('买入推荐区间: 85分 ~ 95分（极力推荐）')
doc.add_paragraph('排除区间: >95分（过度延伸，风险收益比不佳）')
doc.add_paragraph('单次最多买入: 3只')
doc.add_paragraph('最大持仓数: 5只')
doc.add_paragraph('每只仓位: 大致均等（约20%）')

doc.add_heading('3.3 风控规则', 2)
doc.add_paragraph('固定止损:')
doc.add_paragraph('止损线: -15%')
doc.add_paragraph('触发条件: 亏损达到15%必须止损卖出')
doc.add_paragraph('检查时间: 每日收盘后检查，次日执行')
doc.add_paragraph()
doc.add_paragraph('移动止盈:')
doc.add_paragraph('启动条件: 盈利超过5%后启动')
doc.add_paragraph('触发条件: 从最高点回撤8%卖出')
doc.add_paragraph('计算方式: (最高价 - 当前价) / 最高价 >= 8%')
doc.add_paragraph()
doc.add_paragraph('超时退出:')
doc.add_paragraph('最长持有: 35个交易日')
doc.add_paragraph('触发条件: 持有满35天强制卖出')

doc.add_page_break()

# 4. 模块功能说明
doc.add_heading('4. 模块功能说明', 1)

modules = [
    ('4.1 主程序模块 (mia_rocky_v3_1.py)', '系统核心交易引擎，负责每日扫描、评分、生成交易建议。'),
    ('4.2 早报模块 (morning_report.py)', '每日8:00生成，包含市场扫描结果和买入推荐。'),
    ('4.3 午报模块 (midday_report.py)', '每日13:05生成，追踪上午市场热点。'),
    ('4.4 晚报模块 (daily_report.py)', '每日21:00生成，全天交易总结和次日策略。'),
    ('4.5 持仓管理模块 (position_advisor.py)', '实时监控持仓风险，触发预警条件时推送通知。'),
    ('4.6 Dashboard模块 (dashboard/)', 'Web可视化界面，实时展示市场数据、持仓状态、关注列表。'),
    ('4.7 回测模块 (backtest_vcp_v2.py)', '历史数据回测，验证策略有效性。'),
]

for title, desc in modules:
    doc.add_heading(title, 2)
    doc.add_paragraph(desc)

doc.add_page_break()

# 5. 数据流程
doc.add_heading('5. 数据流程', 1)
doc.add_paragraph('每日运行流程:')
doc.add_paragraph('08:00  早报生成 -> 扫描市场 -> VCP评分 -> 生成报告 -> 推送Notion/飞书')
doc.add_paragraph('11:20  持仓预警检查 -> 检查持仓风险 -> 触发预警 -> 飞书推送')
doc.add_paragraph('13:05  午报生成 -> 获取TOP100热搜 -> VCP评分 -> 生成报告 -> 推送')
doc.add_paragraph('14:30  持仓预警检查 -> 检查持仓风险 -> 触发预警 -> 飞书推送')
doc.add_paragraph('21:00  晚报生成 -> 全天数据汇总 -> 生成报告 -> 推送')

doc.add_page_break()

# 6. 配置文件
doc.add_heading('6. 配置文件', 1)
doc.add_paragraph('Tushare配置:')
doc.add_paragraph('Token: 009c49c7abe2f2bd16c823d4d8407f7e7fcbbc1883bf50eaae90ae5f')
doc.add_paragraph('用途: 股票基础数据、日线数据、复权因子')
doc.add_paragraph()
doc.add_paragraph('Notion配置:')
doc.add_paragraph('Database ID: 32c5d27a-008b-8119-9d0d-f43bb2192582')
doc.add_paragraph()
doc.add_paragraph('飞书配置:')
doc.add_paragraph('Webhook: 1ec3c90b-c744-4ca8-9041-2da16ad8ccf3')
doc.add_paragraph()
doc.add_paragraph('COS配置:')
doc.add_paragraph('Bucket: gestymint1017-1388395463')
doc.add_paragraph('Region: ap-guangzhou')

doc.add_page_break()

# 7. 重要约定
doc.add_heading('7. 重要约定', 1)
doc.add_heading('7.1 代码修改原则', 2)
doc.add_paragraph('1. 需求驱动: 只修改明确提出的需求，不擅自优化')
doc.add_paragraph('2. 单一职责: 每个函数只做一件事')
doc.add_paragraph('3. 文档同步: 代码变更必须同步更新本文档')
doc.add_paragraph('4. 版本控制: 重大变更需记录变更日志')

doc.add_heading('7.2 策略参数冻结', 2)
doc.add_paragraph('以下参数未经充分回测验证不得修改:')
doc.add_paragraph('止损线: -15%')
doc.add_paragraph('移动止盈回撤: -8%')
doc.add_paragraph('买入评分区间: 85-95分')
doc.add_paragraph('最大持仓: 5只')
doc.add_paragraph('最长持有: 35天')

doc.add_page_break()

# 8. 附录
doc.add_heading('8. 附录', 1)
doc.add_heading('8.1 术语表', 2)
doc.add_paragraph('VCP: Volatility Contraction Pattern，波动率收缩形态')
doc.add_paragraph('ADR: Average Daily Range，日均波幅')
doc.add_paragraph('MA: Moving Average，移动平均线')
doc.add_paragraph('ATR: Average True Range，平均真实波幅')

doc.add_heading('8.2 核心文件清单', 2)
files = [
    'mia_rocky_v3_1.py - 主交易引擎',
    'morning_report.py - 早报生成',
    'midday_report.py - 午报生成',
    'daily_report.py - 晚报生成',
    'position_advisor.py - 持仓风控',
    'backtest_vcp_v2.py - 回测系统',
    'dashboard/dashboard.py - Dashboard后端',
    'dashboard/templates/index.html - Dashboard前端',
    'positions.json - 当前持仓',
]
for f in files:
    doc.add_paragraph(f)

doc.add_heading('8.3 联系方式', 2)
doc.add_paragraph('Mia: 系统所有者，策略决策')
doc.add_paragraph('Rocky: AI交易助手，系统维护')

doc.add_paragraph()
doc.add_paragraph()
p = doc.add_paragraph('文档结束')
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.runs[0].font.bold = True
p.runs[0].font.size = Pt(12)

# 保存
doc.save('Mia_Rocky_系统需求规格说明书_v1.0.docx')
print('Word文档已生成: Mia_Rocky_系统需求规格说明书_v1.0.docx')

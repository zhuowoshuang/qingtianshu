"""Generate filled competition application form for 智极松 AI Skillathon."""

import datetime
import docx
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

doc = docx.Document()

style = doc.styles['Normal']
font = style.font
font.name = '微软雅黑'
font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')


def add_heading_styled(doc, text, level=1):
    h = doc.add_heading(text, level=level)
    for run in h.runs:
        run.font.name = '微软雅黑'
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    return h


def add_para(doc, text, bold=False, size=10.5):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = '微软雅黑'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    run.font.size = Pt(size)
    run.bold = bold
    return p


def set_cell_text(cell, text, bold=False, size=10):
    cell.text = ''
    p = cell.paragraphs[0]
    run = p.add_run(str(text))
    run.font.name = '微软雅黑'
    run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
    run.font.size = Pt(size)
    run.bold = bold


def add_field_table(doc, fields):
    table = doc.add_table(rows=len(fields), cols=2, style='Table Grid')
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (label, value) in enumerate(fields):
        set_cell_text(table.cell(i, 0), label, bold=True)
        set_cell_text(table.cell(i, 1), value)
    return table


# ============ TITLE ============
title = doc.add_paragraph()
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = title.add_run('智极松 AI Skillathon 大赛 · 项目申报表')
run.font.name = '微软雅黑'
run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
run.font.size = Pt(16)
run.bold = True

sub = doc.add_paragraph()
sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = sub.add_run('AI+安全可信赛道')
run.font.name = '微软雅黑'
run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
run.font.size = Pt(12)
run.bold = True

note = doc.add_paragraph()
note.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = note.add_run('文件命名：安全_清数智算_[团队名称]_申报表_V2.0')
run.font.name = '微软雅黑'
run._element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')
run.font.size = Pt(9)
run.italic = True

doc.add_paragraph()

# ============ 一、基本信息 ============
add_heading_styled(doc, '一、基本信息', level=2)

fields1 = [
    ('项目名称', '清数智算 — AI驱动的金融投研安全可信工作台'),
    ('申报赛道', '☑ AI+安全可信'),
    ('团队/个人名称', '[请填写团队或本人名称]'),
    ('团队类型',
     '☐ 高校科研  ☐ 学生团队  ☑ 创业团队  ☐ 企业创新团队  ☐ 开发者团队  ☐ 其他'),
    ('项目阶段',
     '☐ 概念验证  ☑ Demo/MVP  ☐ 试点应用  ☐ 已有收入  ☐ 规模化推广'),
    ('参赛模式', '☐ 团队参赛  ☑ 个人参赛（OPC模式）'),
    ('联系人', '[请填写姓名]'),
    ('联系方式', '手机：[请填写]         邮箱：[请填写]'),
]
add_field_table(doc, fields1)

doc.add_paragraph()

# ============ 二、团队成员与分工 ============
add_heading_styled(doc, '二、团队成员与分工', level=2)

add_para(doc, '如为个人参赛（OPC模式），填写本人信息即可。', size=9)

team_headers = ['姓名', '角色/职务', '所在单位/学校', '专业背景', '核心贡献']
team_data = [
    ['[请填写]', '项目负责人\n（全栈+算法）', '[请填写单位/学校]', '计算机/金融科技',
     '架构设计、五维评分算法、K线分析引擎、后端API与前端全栈开发'],
    ['[如有多人请添加]', '', '', '', ''],
]

team_table = doc.add_table(rows=len(team_data) + 1, cols=5, style='Table Grid')
team_table.alignment = WD_TABLE_ALIGNMENT.CENTER
for j, h in enumerate(team_headers):
    set_cell_text(team_table.cell(0, j), h, bold=True)
for i, row_data in enumerate(team_data):
    for j, cell_text in enumerate(row_data):
        set_cell_text(team_table.cell(i + 1, j), cell_text)

doc.add_paragraph()

# ============ 三、项目摘要 ============
add_heading_styled(doc, '三、项目摘要', level=2)

add_para(doc, '1. 一句话介绍（不超过50字）', bold=True)
add_para(doc,
         '清数智算是一个面向A股与港股、以可解释AI评分驱动金融研究安全可信的智能投研工作台。')

add_para(doc, '2. 目标客户/使用者', bold=True)
add_para(doc,
         '券商研究与财富管理团队、私募与资管机构投研团队、金融数据与研究服务机构。'
         '覆盖从研究员到投资经理的全链路投研决策场景。')

add_para(doc, '3. 核心痛点', bold=True)
add_para(doc,
         '① 标的筛选缺乏可信依据：数千只股票中，研究员依赖人工经验筛选标的，'
         '过程不可追溯，结论难以复现，无法满足金融机构日益严格的合规审计要求。\n'
         '② AI评分“黑箱”风险：当前金融AI工具大多仅输出一个分数，'
         '无法解释评分依据、数据来源和不确定性，存在严重的合规与信任隐患。\n'
         '③ 研究工具割裂且缺乏安全边界：行情、财务、K线、策略、报告分散在多个系统，'
         '数据流缺乏审计追踪，无法满足“可解释、可审计、可问责”的监管要求。\n'
         '④ 真实信号与噪声混淆：AI模型容易将数据质量不足的样本误判为投资机会，'
         '造成研究资源浪费甚至错误投资决策。')

add_para(doc, '4. 解决方案概述', bold=True)
add_para(doc,
         '本系统构建了“数据可审计 → 评分可解释 → 信号可追溯 → '
         '风险可预警”的四层安全可信体系：\n\n'
         '【数据层】多数据源（Tushare/iFinD/BaoStock/AKShare）统一接入，'
         '数据库优先策略减少外部依赖，每条行情记录标注数据来源（Data Lineage），'
         '实现全链路数据溯源。\n\n'
         '【评分层】独创五维可解释评分模型（质量+估值+成长+趋势−风险调整），'
         '每个维度拆解为可列示的子因子，任何分数均可下钻至原始数据指标，彻底消除“黑箱”。\n\n'
         '【信号层】信号三区隔离机制——正式研究信号（BUY/ADD/WATCH）、'
         '风险观察样本（SELL/REDUCE/DATA_INSUFFICIENT）、演示信号（Demo）严格分区展示，'
         '从产品设计层面杜绝将风险样本误读为正向结论。数据库级索引确保查询性能（3385ms→39ms）。\n\n'
         '【合规层】合规文本审查（sanitize_research_text）、信号标签映射（signal_display_label）、'
         '数据可信度分级（data_credibility），确保输出内容不包含“推荐/买入/卖出”'
         '等受监管表述，符合金融监管对投研内容的合规要求。')

add_para(doc, '5. 当前进展', bold=True)
add_para(doc,
         '已完成 Demo/MVP 阶段全部开发：\n'
         '• 后端：FastAPI + SQLAlchemy，35个API端点，JWT认证，多数据源智能路由\n'
         '• 前端：Next.js 14 App Router，通达信终端风格K线（MA/BOLL/MACD/KDJ），7个核心页面\n'
         '• 数据：685K+条日线数据，覆盖A股5000+标的\n'
         '• 评分引擎：五维评分流水线运行稳定，real_calculated 评分按月产出\n'
         '• 回测系统：因子回测引擎已验证（002415回测：+8.72%收益，+12.78%超额）\n'
         '• 可演示Demo已上线运行（前后端分离，本地部署即可访问）\n'
         '• GitHub: https://github.com/zhuowoshuang/rongxian')

doc.add_paragraph()

# ============ 四、技术与产品概述 ============
add_heading_styled(doc, '四、技术与产品概述', level=2)

add_para(doc, '1. 核心技术/算法简介', bold=True)
add_para(doc,
         '【技术一：五维可解释评分算法】\n'
         '• 质量维度（Quality）：ROE、毛利率、净利率、营收质量等因子，加权合成质量分（0-100）\n'
         '• 估值维度（Valuation）：PE/PB分位数、PEG、股息率等，采用行业相对估值法\n'
         '• 成长维度（Growth）：营收/净利润同比增速、增速趋势、研发投入占比\n'
         '• 趋势维度（Trend）：MA多空排列、MACD、KDJ、BOLL等技术指标量化评分\n'
         '• 风险调整（Risk）：财务杠杆、波动率、流动性、最大回撤等，作为负向调整项\n'
         '• 可解释性：每个维度评分均可下钻至子因子→原始指标→数据来源\n\n'
         '【技术二：数据可信度分级引擎】\n'
         '• 严格区分 real_calculated（真实计算）与 demo（演示）两类评分源\n'
         '• 识别 DATA_INSUFFICIENT 标签：当财务或行情数据不足以支撑可靠评分时，'
         '主动标记为“数据质量受限”而非强行输出分数\n'
         '• 数据溯源（Data Lineage）：每条K线标注数据链路（如 local_database > tushare > baostock）\n\n'
         '【技术三：通达信终端级K线分析引擎】\n'
         '• 基于 lightweight-charts v5.2，多面板架构（价格/成交量/MACD）\n'
         '• 通达信黑底终端风格：空心红阳线、实心青阴线\n'
         '• 叠加指标：MA5/10/60/120、BOLL（20,2）\n'
         '• 副图指标：成交量、MACD、KDJ\n'
         '• 自由缩放、周期切换（日/周/月/年）、全屏模式\n\n'
         '【技术四：合规文本输出层】\n'
         '• signal_display_label：信号类型自动映射为合规表述\n'
         '• sanitize_research_text：清洗可能包含不当措辞的研究文本\n'
         '• 信号三区隔离：从UI层面防止风险样本与正式信号混淆展示\n'
         '• compliance 模块：统一的合规检查入口，可扩展新的合规规则')

add_para(doc, '2. 产品形态与功能模块', bold=True)
add_para(doc,
         '产品形态：Web端投研工作台（前后端分离，支持本地/私有化部署）\n\n'
         '核心功能模块：\n'
         '│ 投研驾驶舱 │ 市场全景、评分分布、数据状态一览 │ 数据模式标识（real/demo），评分源透明 │\n'
         '│ 个股评分库 │ 五维评分搜索/排序/分页，评分详情 │ 子因子可展开，数据截止日期、评分时间戳 │\n'
         '│ K线分析   │ 日/周/月/年周期，MA/BOLL/MACD/KDJ │ 数据来源标注，数据不足显式提示 │\n'
         '│ 研究信号   │ 正式信号/风险观察/演示三区 │ 信号来源标注，合规标签 │\n'
         '│ 策略股票池 │ 成长/价值/质量分类，风险偏好过滤 │ 持仓百分比合规提示 │\n'
         '│ 回测系统   │ 因子回测，收益/超额计算 │ 回测参数透明、结果可复现 │\n'
         '│ 研究报告   │ 数据质量报告+个股评分报告 │ 内容可追溯至原始数据 │')

add_para(doc, '3. 当前开发阶段与完成情况', bold=True)
add_para(doc, '☑ 已有 Demo 或可验证原型\n\n'
         '可验证方式：\n'
         '• 前后端完整可运行（FastAPI + Next.js），本地部署后访问 http://localhost:4101\n'
         '• 数据库含真实A股数据（685K+日线记录），可查看真实股票评分和K线\n'
         '• 评分流水线可手动触发，生成 real_calculated 评分\n'
         '• 全部源码在 GitHub 开源：https://github.com/zhuowoshuang/rongxian\n'
         '• 产品展示页面（product-showcase/）和完整截图（docs/screenshots/）')

doc.add_paragraph()

# ============ 五、场景应用与产业价值 ============
add_heading_styled(doc, '五、场景应用与产业价值', level=2)

add_para(doc, '1. 目标应用场景', bold=True)
add_para(doc,
         '① 券商研究所日常选股：研究员每日从全市场筛选值得优先研究的标的，'
         '系统替代人工Excel筛选，过程可回溯、可审计。\n'
         '② 私募/资管投前尽调：投资经理在买入前核查标的五维评分和风险信号，'
         '确保决策依据充分、可解释。\n'
         '③ 金融数据机构内容合规审核：金融数据服务商在向客户推送标的分析前，'
         '利用合规文本层确保内容不触达监管红线。\n'
         '④ 量化策略安全验证：回测引擎提供透明的因子回测，策略逻辑可审计，'
         '避免过拟合和幸存者偏差。')

add_para(doc, '2. 拟解决的行业问题', bold=True)
add_para(doc,
         '① AI投研“黑箱”信任危机：通过五维可解释评分+数据溯源，'
         '使每个评分结论都可被研究员理解和质疑，重建人机信任。\n'
         '② 金融合规风险：信号三区隔离+合规文本层，避免将未经验证的AI结论'
         '直接作为投资建议输出，满足《证券投资顾问业务暂行规定》对投资建议依据的要求。\n'
         '③ 数据质量驱动的误判：通过数据可信度分级和DATA_INSUFFICIENT标记，'
         '主动识别“不能评”的标的，宁缺毋滥。\n'
         '④ 研究过程不可审计：所有信号、评分均有时间戳和数据来源，支持完整的合规审计回溯。')

add_para(doc, '3. 预期效果与价值', bold=True)
add_para(doc,
         '• 效率提升：研究员筛选标的效率提升10x+（从手工翻看→系统化评分排序）\n'
         '• 成本降低：减少因AI误判导致的研究资源浪费和错误投资决策\n'
         '• 质量保障：每个评分维度可下钻至原始指标，满足机构尽调要求\n'
         '• 安全合规：四层可信体系响应金融监管对AI投研的可解释性、可审计性要求\n'
         '• 数据透明：数据溯源链路完整，杜绝“来历不明的数据驱动决策”')

add_para(doc, '4. 现有客户/试点/合作进展（如有）', bold=True)
add_para(doc,
         '目前处于 Demo/MVP 阶段，已与潜在用户（券商研究员、私募分析师）进行过多轮需求验证和界面迭代。'
         '产品展示内容（product-showcase/）已准备就绪，可随时向评审展示。')

doc.add_paragraph()

# ============ 六、竞争优势 ============
add_heading_styled(doc, '六、竞争优势', level=2)

add_para(doc,
         '【技术优势 — 可解释AI架构（赛道核心）】\n'
         '区别于市面上大多数“黑箱评分”类金融AI产品（如同花顺i问财、东方财富AI选股等'
         '仅输出结论不解释依据），本系统独创五维可解释评分体系：每个分数可下钻至子因子→'
         '原始指标→数据来源，形成完整的“评分溯源链”。这对金融合规至关重要——'
         '证监会《证券投资顾问业务暂行规定》明确要求投资建议必须有合理依据。\n\n'
         '【数据优势 — 多源融合+本地优先】\n'
         '• 四数据源接入（Tushare/iFinD/BaoStock/AKShare），可交叉验证\n'
         '• 数据库优先（Database-First）策略：685K+本地日线数据，减少对外部API的实时依赖\n'
         '• 数据溯源（Data Lineage）：精确到每条K线的来源标注，谁产生、何时产生、从哪来\n'
         '• 数据质量主动识别：DATA_INSUFFICIENT标记，宁缺毋滥\n\n'
         '【安全可信优势 — 赛道核心差异化】\n'
         '① 信号三区隔离：正式信号/风险观察/演示，从产品设计层面防止误读\n'
         '② 合规文本输出：内置合规标签映射和文本清洗，确保AI输出不触及监管红线\n'
         '③ 数据可信度分级：real_calculated vs demo 显式标注，用户知道每个结论的可信等级\n'
         '④ 完整审计追踪：评分时间戳、数据来源、信号变更历史均可追溯\n\n'
         '【成本优势 — 轻量化私有部署】\n'
         '• 基于SQLite可单机运行，无需昂贵的数据库服务器\n'
         '• 开源架构，无商业License费用\n'
         '• 前端轻量Next.js，部署简单，维护成本低\n\n'
         '【渠道优势 — 开源社区+行业垂直】\n'
         '• GitHub开源，可快速获取开发者社区反馈和贡献\n'
         '• 面向垂直金融投研场景，不做泛化AI助手，定位清晰')

doc.add_paragraph()

# ============ 七、合规声明 ============
add_heading_styled(doc, '七、合规声明', level=2)

compliance_fields = [
    ('数据合规',
     '☑ 仅使用公开数据\n'
     '说明：Tushare/BaoStock/AKShare均为公开金融数据接口，iFinD为合法授权的金融终端数据源。'
     '系统不涉及个人信息采集与处理。'),
    ('模型与算法',
     '☑ 自研模型\n'
     '说明：五维评分算法、数据可信度分级引擎、合规文本输出层均为自研。'
     'K线图表使用开源 lightweight-charts（Apache 2.0协议），前端框架使用 Next.js（MIT协议）。'),
    ('知识产权',
     '☑ 无争议\n'
     '说明：全部代码自研，未使用第三方专利技术。开源代码遵守对应开源协议。'),
    ('行业合规',
     '☑ 安全可信/网络安全（本赛道核心方向）\n'
     '补充说明：系统内置合规文本输出层（sanitize_research_text / signal_display_label），'
     '确保不输出“推荐/买入/卖出”等受监管表述。'
     '信号三区隔离机制从产品设计层面防止AI误判传导至投资决策。'),
]
add_field_table(doc, compliance_fields)

add_para(doc, '')
add_para(doc,
         '补充说明：本项目核心创新点在于将“安全可信”作为产品架构的基础设计原则，'
         '而非事后附加的合规补丁。从数据接入、评分计算、信号生成到前端展示，每个环节都内嵌了'
         '可解释性、可审计性和合规审查机制。这与AI+安全可信赛道的方向高度契合。',
         size=9)

doc.add_paragraph()

# ============ 八、申报承诺 ============
add_heading_styled(doc, '八、申报承诺', level=2)
add_para(doc,
         '本团队/本人承诺所提交材料真实、准确、完整，不存在虚假申报、恶意抄袭、隐瞒重大争议等情形。'
         '理解后续阶段（夏令营、Demo评审、决赛路演）将根据本表内容进行辅导与评审。')
add_para(doc, '')
add_para(doc, '项目负责人签字：[请手写签名]')
add_para(doc, '团队/单位盖章（如适用）：[请盖章]')
add_para(doc, '')
add_para(doc, f'日期：{datetime.date.today().year}年{datetime.date.today().month}月{datetime.date.today().day}日')

# Save
output_path = '项目申报表_清数智算_安全赛道_已填写.docx'
doc.save(output_path)
print(f'Done: {output_path}')

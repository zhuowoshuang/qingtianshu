from pathlib import Path
from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(r"F:\tools\融资衔 - 副本")
OUTPUT = ROOT / "deliverables" / "清数智算_使用闭环与未完成能力分析报告_20260718.docx"

NAVY = "0B2545"
BLUE = "2E74B5"
DARK_BLUE = "1F4D78"
MUTED = "5B6472"
LIGHT = "F2F4F7"
CALLOUT = "F4F6F9"
PURPLE = "6D4AFF"
GREEN = "0F766E"
GOLD = "7A5A00"
RED = "9B1C1C"
WHITE = "FFFFFF"


def rgb(value: str) -> RGBColor:
    return RGBColor.from_string(value)


def set_run_font(run, size=11, bold=False, color=NAVY, italic=False):
    run.font.name = "Microsoft YaHei"
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), "Calibri")
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    run.font.color.rgb = rgb(color)


def shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def cell_margins(cell, top=80, start=120, bottom=80, end=120):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for tag, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{tag}"))
        if node is None:
            node = OxmlElement(f"w:{tag}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_table_geometry(table, widths):
    table.autofit = False
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), "9360")
    tbl_w.set(qn("w:type"), "dxa")
    tbl_ind = tbl_pr.find(qn("w:tblInd"))
    if tbl_ind is None:
        tbl_ind = OxmlElement("w:tblInd")
        tbl_pr.append(tbl_ind)
    tbl_ind.set(qn("w:w"), "120")
    tbl_ind.set(qn("w:type"), "dxa")
    grid = table._tbl.tblGrid
    for child in list(grid):
        grid.remove(child)
    for width in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(width))
        grid.append(col)
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        if tr_pr.find(qn("w:cantSplit")) is None:
            tr_pr.append(OxmlElement("w:cantSplit"))
        for idx, cell in enumerate(row.cells):
            width = widths[min(idx, len(widths) - 1)]
            cell.width = Inches(width / 1440)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:w"), str(width))
            tc_w.set(qn("w:type"), "dxa")
            cell_margins(cell)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def set_cell_text(cell, text, bold=False, color=NAVY, size=9.3):
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    set_run_font(p.add_run(str(text)), size=size, bold=bold, color=color)


def add_table(doc, headers, rows, widths, header_fill=LIGHT):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    for idx, header in enumerate(headers):
        shade(table.rows[0].cells[idx], header_fill)
        set_cell_text(table.rows[0].cells[idx], header, bold=True, color=DARK_BLUE, size=9.2)
    for row in rows:
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            set_cell_text(cells[idx], value, size=8.9)
    set_table_geometry(table, widths)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return table


def add_heading(doc, text, level=1):
    return doc.add_paragraph(text, style=f"Heading {level}")


def add_body(doc, text, bold_lead=None):
    p = doc.add_paragraph()
    if bold_lead and text.startswith(bold_lead):
        set_run_font(p.add_run(bold_lead), bold=True)
        set_run_font(p.add_run(text[len(bold_lead):]))
    else:
        set_run_font(p.add_run(text))
    return p


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    set_run_font(p.add_run(text))
    return p


def add_number(doc, text):
    p = doc.add_paragraph(style="List Number")
    set_run_font(p.add_run(text))
    return p


def add_callout(doc, title, text, fill=CALLOUT, accent=BLUE):
    table = doc.add_table(rows=1, cols=1)
    table.style = "Table Grid"
    cell = table.cell(0, 0)
    shade(cell, fill)
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(3)
    set_run_font(p.add_run(title + "\n"), size=11, bold=True, color=accent)
    set_run_font(p.add_run(text), size=10, color=NAVY)
    set_table_geometry(table, [9360])
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_page_break(doc):
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)


def configure_document(doc):
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(1)
    section.right_margin = Inches(1)
    section.bottom_margin = Inches(1)
    section.left_margin = Inches(1)
    section.header_distance = Inches(0.492)
    section.footer_distance = Inches(0.492)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    normal.font.size = Pt(11)
    normal.font.color.rgb = rgb(NAVY)
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.10

    for name, size, color, before, after in (
        ("Heading 1", 16, BLUE, 16, 8),
        ("Heading 2", 13, BLUE, 12, 6),
        ("Heading 3", 12, DARK_BLUE, 8, 4),
    ):
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei"
        style._element.rPr.rFonts.set(qn("w:ascii"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:hAnsi"), "Calibri")
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = rgb(color)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True

    for name in ("List Bullet", "List Number"):
        style = doc.styles[name]
        style.font.name = "Microsoft YaHei"
        style.font.size = Pt(11)
        style.paragraph_format.left_indent = Inches(0.5)
        style.paragraph_format.first_line_indent = Inches(-0.25)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.167

    header = section.header
    hp = header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_run_font(hp.add_run("清数智算｜产品闭环与能力审计"), size=9, color=MUTED)
    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_run_font(fp.add_run("内部优化报告 · 2026-07-18"), size=8.5, color=MUTED)


def build():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    configure_document(doc)

    # memo_masthead first-page pattern
    kicker = doc.add_paragraph()
    kicker.paragraph_format.space_before = Pt(12)
    kicker.paragraph_format.space_after = Pt(5)
    set_run_font(kicker.add_run("PRODUCT & ENGINEERING AUDIT"), size=10, bold=True, color=PURPLE)
    title = doc.add_paragraph()
    title.paragraph_format.space_after = Pt(5)
    set_run_font(title.add_run("清数智算"), size=27, bold=True, color=NAVY)
    subtitle = doc.add_paragraph()
    subtitle.paragraph_format.space_after = Pt(18)
    set_run_font(subtitle.add_run("使用闭环、当前未成功部分与下一步优化报告"), size=16, bold=True, color=DARK_BLUE)
    add_table(doc, ["报告范围", "现场环境", "审计日期", "结论状态"], [["A股研究主链路", "本地 production 构建", "2026-07-18", "部分完成"]], [2200, 2560, 1800, 2800])
    add_callout(
        doc,
        "执行结论",
        "系统已经打通“登录—今日候选—加入研究清单—生成报告—加入跟踪”的服务端持久化链路；但“行情持续更新—到期结果回填—历史批次回放—跨批次验证—预警—复盘”仍未形成可持续闭环。当前适合本地或受控环境中的个人研究记录，不应按多人公网生产系统对外承诺完整能力。",
        fill="EEF2FF",
        accent=PURPLE,
    )
    add_heading(doc, "本轮现场优化", 2)
    add_bullet(doc, "跟踪页移除无样本的“持有5日/10日中位数”占位，改为真实的次日开盘与持有期回填进度。")
    add_bullet(doc, "登录页产品描述改为“候选研究—观察跟踪—到期复盘”，与当前正式主链路一致。")
    add_bullet(doc, "全局搜索提示统一为A股，不再出现“A股+港股”；投研驾驶舱业务布局未调整。")
    add_bullet(doc, "前端类型检查通过，22项测试通过，lint通过并保留3个既有图片性能警告，生产构建通过。")

    add_page_break(doc)
    add_heading(doc, "1. 产品定位与闭环定义", 1)
    add_body(doc, "清数智算是面向A股个人研究用户的研究、跟踪与复盘工作台。它提供规则筛选、证据解释、历史条件分布、研究记录和结果复盘，不自动交易，不承诺收益，也不替代券商行情终端。")
    add_heading(doc, "1.1 目标使用闭环", 2)
    for item in (
        "登录并进入投研驾驶舱，确认各数据域的截止日期与可用状态。",
        "在今日候选查看同一候选批次中的最多5只A股、入选依据和历史条件收益分布。",
        "将系统候选或手工标的加入研究清单，补充有效研究理由和观察计划。",
        "决定是否开始持续观察或模拟跟踪，并保存加入时的批次快照。",
        "按候选批次生成每日候选报告或单股研究摘要，保证历史报告不被最新数据改写。",
        "每个交易日盘后更新行情、检查到期日并回填次日开盘、T+3、T+5、T+10结果。",
        "结果到期或风险触发后生成待处理任务，由用户记录复盘结论。",
        "积累足够的独立历史批次后，在策略验证中展示跨批次统计并反哺候选规则。",
    ):
        add_number(doc, item)
    add_heading(doc, "1.2 当前算法和收益口径", 2)
    add_table(doc, ["对象", "正式口径", "当前状态"], [
        ["候选算法", "多因子规则加权策略 + 历史相同条件收益分布", "已接通"],
        ["次日开盘观察", "open(T+1) / close(T) - 1", "候选页已有历史样本；实际结果未回填"],
        ["持有期结果", "从T+1开盘起算至对应退出日收盘", "结果未到期/未回填"],
        ["策略验证", "已持久化批次的实际结果，不用预览数据补齐", "样本0/30，尚未形成"],
    ], [1900, 4500, 2960])
    add_callout(doc, "重要语义", "“次日开盘收益”是信号日收盘到下一交易日开盘的隔夜变化，不能描述为用户在开盘后可获得的交易收益。", fill="FFF8E8", accent=GOLD)

    add_page_break(doc)
    add_heading(doc, "2. 当前实际链路（2026-07-18现场）", 1)
    add_table(doc, ["页面/能力", "现场事实", "状态", "用户下一步"], [
        ["登录与权限", "analyst用户可登录，服务端按用户读取研究项、报告与跟踪", "已打通", "进入驾驶舱"],
        ["投研驾驶舱", "市场数据至07-10，估值至07-07，评分至07-15", "部分", "先查看数据日期"],
        ["今日候选", "批次#3，研究日07-15，5只，主线集中，数据完整", "已打通", "查看理由并加入研究"],
        ["研究清单", "3只：2只系统候选、1只手工添加", "部分", "补充计划并决定跟踪"],
        ["策略验证", "1个批次、5只候选、四周期实际结果均0", "未形成", "等待真实回填"],
        ["研究报告", "3份；2份与批次#3关联，1份为旧数据受限记录", "部分", "阅读/归档/生成快照"],
        ["我的跟踪", "2只系统候选模拟跟踪，次日0/2，持有期0/6", "部分", "补充条件并等待到期"],
    ], [1700, 4200, 1200, 2260])
    add_heading(doc, "2.1 批次一致性证据", 2)
    add_body(doc, "候选批次#3（research_date/data_as_of均为2026-07-15）被研究清单中的宁德时代和云铝股份、对应报告以及两条模拟跟踪记录共同引用。核心对象没有仅靠前端拼接“最新结果”。")
    add_heading(doc, "2.2 当前候选与样本", 2)
    add_bullet(doc, "候选数量为5只，符合“最多5只”的产品约束；批次生成于2026-07-16，目标开盘日为2026-07-16。")
    add_bullet(doc, "历史条件分布使用同一股票的滚动窗口，次日开盘样本约185条；部分T+3/T+5/T+10窗口高度重叠。")
    add_bullet(doc, "宽基和行业跑赢比例当前不可用；独立历史候选批次数不足，不能把滚动窗口样本当成策略跨批次胜率。")
    add_bullet(doc, "预计2026-07-17批次尚未生成，候选页诚实回退展示最近可用的2026-07-15批次。")

    add_page_break(doc)
    add_heading(doc, "3. 已成功、部分成功和未成功能力", 1)
    add_table(doc, ["能力", "结论", "证据/边界"], [
        ["用户登录与资源隔离", "已成功", "用户身份可解析；研究、报告、跟踪按用户查询"],
        ["正式A股候选读取", "已成功", "真实批次#3、5只候选、非静态页面数据"],
        ["研究项持久化", "已成功", "刷新后仍有3条；手工项不混入策略绩效"],
        ["报告快照与归档", "已成功", "报告关联批次、策略版本和数据截止"],
        ["跟踪记录持久化", "已成功", "2条模拟跟踪记录可跨页恢复"],
        ["结构化观察计划", "部分成功", "系统候选研究理由仍显示未填写；缺确认、失效条件和复盘日期"],
        ["结果到期与回填", "未成功", "次日开盘0/2，T+3/T+5/T+10合计0/6"],
        ["历史回放", "未成功", "没有已形成可回放结果的正式批次"],
        ["跨批次策略验证", "未成功", "仅1批、5只；四周期均0/30"],
        ["盘后预警", "未成功", "风险列表为空；尚无可用AlertRule闭环与调度执行证据"],
        ["复盘闭环", "未成功", "待复盘0、已完成复盘0；没有到期结果驱动任务"],
        ["多人公网基础设施", "阻塞", "readiness 503；Redis、持久worker、数据调度器缺失"],
    ], [2500, 1500, 5360])
    add_heading(doc, "3.1 当前可以安全使用的功能", 2)
    add_bullet(doc, "查看2026-07-15候选批次及其规则理由、收盘结构和历史条件分布。")
    add_bullet(doc, "将候选或手工A股保存为个人研究项；手工项不会自动计入策略验证。")
    add_bullet(doc, "生成并阅读批次快照报告，归档个人历史研究记录。")
    add_bullet(doc, "创建持续观察或模拟跟踪记录，并保存加入时的候选批次来源。")
    add_heading(doc, "3.2 当前不能对用户承诺的功能", 2)
    add_bullet(doc, "不能承诺数据每天自动更新到最新交易日。")
    add_bullet(doc, "不能承诺次日/T+3/T+5/T+10到期后自动准时回填。")
    add_bullet(doc, "不能展示稳定策略胜率、累计净值、最大回撤、夏普或超额收益。")
    add_bullet(doc, "不能声称已具备盘中实时预警、自动交易或可靠多人并发运行能力。")

    add_page_break(doc)
    add_heading(doc, "4. 未成功部分的根因与影响", 1)
    add_table(doc, ["优先级", "问题", "直接根因", "用户影响"], [
        ["P0", "行情与候选数据延迟", "缺少持续运行的数据调度器；各数据域截止日期不一致", "当天打开可能只能看到旧批次"],
        ["P0", "到期结果未回填", "数据截止停在07-15；目标日07-16行情未进入回填链路", "跟踪、复盘、验证全部停滞"],
        ["P0", "生产ready失败", "Redis不可用，异步回测关闭，durable worker和scheduler缺失", "重启丢队列、长任务不可控、无法稳定公网运行"],
        ["P1", "研究计划不完整", "ResearchItem虽存在，但用户确认理由、等待确认、失效条件等未形成结构化流程", "用户不知道下一步做什么"],
        ["P1", "预警与待办为空", "跟踪记录缺结构化规则，盘后检查没有可执行的规则集合", "跟踪页只是静态档案"],
        ["P1", "策略统计不成熟", "只有1个正式候选批次，0个已回填实际结果", "不能评价策略表现"],
        ["P2", "基准比较不可用", "缺稳定宽基/行业基准的点时数据和映射", "无法展示真实超额收益"],
        ["P2", "SQLite多人上线风险", "单文件数据库不适合公网多进程写入和高可用", "并发、备份、故障恢复存在风险"],
    ], [900, 2150, 3600, 2710])
    add_callout(doc, "关键依赖链", "行情更新失败 → 到期日无法成熟 → outcome不回填 → tracking没有待办 → review无法产生 → strategy validation没有实际样本。当前最应该修复的是数据与任务调度，而不是继续增加页面统计卡片。", fill="FFF1F2", accent=RED)

    add_page_break(doc)
    add_heading(doc, "5. 建议的优化工作包", 1)
    add_heading(doc, "WP-1｜生产数据调度与新鲜度治理（P0）", 2)
    add_bullet(doc, "落地唯一生产调度器：交易日盘后拉取A股日线、校验完整性、更新候选、执行结果回填。")
    add_bullet(doc, "每次运行记录run_id、数据截止、供应商、覆盖率、失败步骤、重试次数和耗时；重复执行必须幂等。")
    add_bullet(doc, "验收：最新完整交易日行情入库后，候选与结果在约定时限内更新；失败时页面显示源失败而不是空数据。")
    add_heading(doc, "WP-2｜Redis、持久任务与可恢复执行（P0）", 2)
    add_bullet(doc, "启用Redis和持久worker，报告、回测、数据同步任务使用幂等键和状态机。")
    add_bullet(doc, "补齐任务超时、有限重试、取消、失败恢复、积压监控和部署健康检查。")
    add_bullet(doc, "验收：/api/ready返回200；重启worker后未完成任务可继续或安全失败，不重复写入结果。")
    add_heading(doc, "WP-3｜观察计划、预警和待办闭环（P1）", 2)
    add_bullet(doc, "以ResearchItem为唯一研究对象，补齐结构化ObservationPlan、AlertRule、ReviewTask。")
    add_bullet(doc, "手工股票不自动创建结果跟踪；系统候选理由只作为草稿，用户确认后才成为正式研究理由。")
    add_bullet(doc, "验收：设置计划→开始跟踪→盘后触发→待处理→复盘→完成/归档全程服务端持久化且用户隔离。")
    add_heading(doc, "WP-4｜真实历史批次积累与验证（P1）", 2)
    add_bullet(doc, "持续生成正式候选批次并回填实际结果；跨批次统计只使用符合点时约束的独立候选。")
    add_bullet(doc, "达到每周期30个有效结果后再展示P20/P50/P80和正收益占比；在此之前只显示进度。")
    add_bullet(doc, "验收：至少一个已完成T+10批次可回放；理由和快照不会被后续数据重写。")
    add_heading(doc, "WP-5｜公网数据库与发布保障（P0/P1）", 2)
    add_bullet(doc, "使用现有迁移工具把SQLite迁移到PostgreSQL，完成唯一约束、索引、备份恢复和连接池验证。")
    add_bullet(doc, "接入HTTPS、反向代理、受控注册、密钥管理、日志脱敏、请求追踪和发布回滚流程。")
    add_bullet(doc, "验收：多用户并发写入互不串数据；备份可恢复；生产环境禁用debug和preview能力。")

    add_heading(doc, "6. 当前用户操作指南", 1)
    add_heading(doc, "6.1 推荐操作顺序", 2)
    for item in (
        "登录后先看驾驶舱的数据截止日期。如果市场、估值和评分日期不同，按页面标注判断可用范围。",
        "进入今日候选，确认信号日期、目标开盘日、数据截止、策略版本和批次状态。",
        "只把有明确研究价值的标的加入研究清单；手工添加时填写可验证的研究理由。",
        "在研究清单中区分系统候选和手工研究。手工研究不读取系统候选统计。",
        "需要持续观察时再加入跟踪。当前模拟跟踪不代表真实交易，也不会产生仓位建议。",
        "生成报告时确认报告关联的批次号和数据截止日期；历史报告按生成时快照阅读。",
        "结果未回填前，不要把历史条件分布当成当次实际收益；策略验证为0/30时不做策略优劣结论。",
    ):
        add_bullet(doc, item)
    add_heading(doc, "6.2 页面状态解释", 2)
    add_table(doc, ["页面提示", "含义", "建议动作"], [
        ["最近可用批次", "当日批次尚未生成，页面展示旧批次", "检查数据截止，不误认为今日结果"],
        ["尚未到期", "按交易日历还未到目标日期，或目标行情未入库", "等待盘后数据更新"],
        ["0 / 30", "跨批次有效结果低于最低统计门槛", "只看积累进度，不解读胜率"],
        ["未填写/计划待补充", "ResearchItem存在，但用户研究计划不完整", "补充理由、失效条件和复盘日期"],
        ["数据受限", "字段或数据源不足，系统没有用0值伪造", "查看数据说明后再决定是否研究"],
    ], [2100, 4000, 3260])

    add_page_break(doc)
    add_heading(doc, "7. 上线成熟度与验收清单", 1)
    add_table(doc, ["维度", "当前判断", "上线前最低条件"], [
        ["展示可用", "已满足", "核心页面可读、A股口径统一、状态不静默失败"],
        ["真实可用", "部分满足", "行情更新、候选生成、结果回填和复盘可持续运行"],
        ["个人本地使用", "部分满足", "明确理解数据日期和未回填边界"],
        ["多人在线", "未满足", "PostgreSQL、Redis、worker、scheduler、用户隔离压力测试"],
        ["商业可用", "未满足", "数据授权、SLA、监控告警、备份恢复、安全审计、容量验证"],
    ], [2000, 1800, 5560])
    add_callout(doc, "最终判断", "优先修复数据调度与结果回填，再建设观察计划和盘后预警。只有实际结果持续入库，研究、跟踪、复盘和策略验证才能形成真实闭环。", fill="EEF2FF", accent=PURPLE)
    add_heading(doc, "7.1 公网上线前不可跳过", 2)
    for text in (
        "生产ready必须从503恢复为200，并把阻塞项纳入部署门禁。",
        "数据必须自动推进到最新完整交易日，且所有页面展示同一数据版本或明确域间差异。",
        "至少完成一个真实T+10候选批次的回填与历史回放。",
        "不同用户的研究项、报告、跟踪、复盘和缓存必须验证隔离。",
        "完成数据库备份恢复演练、任务重启恢复演练和发布回滚演练。",
        "明确金融数据供应商授权边界，不使用未经授权的数据对公网用户提供服务。",
    ):
        add_bullet(doc, text)
    add_heading(doc, "7.2 本轮验证记录", 2)
    add_table(doc, ["命令/检查", "结果"], [
        ["npm run typecheck", "通过"],
        ["npm test -- --run", "7个测试文件，22项通过"],
        ["npm run lint", "通过；保留3个既有img性能警告"],
        ["npm run build:production", "通过；18个路由完成生产构建"],
        ["浏览器登录态核验", "候选、研究清单、策略验证、报告、跟踪均可读取"],
    ], [3600, 5760])
    doc.core_properties.title = "清数智算使用闭环与未完成能力分析报告"
    doc.core_properties.subject = "A股研究工作台产品与工程审计"
    doc.core_properties.author = "Codex"
    doc.core_properties.keywords = "清数智算,A股,研究闭环,数据回填,策略验证,生产就绪"
    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()

"""Build the read-only Chinese A4 production-state audit report."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[2]
REPORTS = ROOT / "reports"
OUT = REPORTS / "清数智算网站现状诚实诊断报告.docx"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_text(cell, text: str, bold: bool = False, size: int = 8) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    p.paragraph_format.space_after = Pt(0)
    run = p.add_run(str(text))
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Microsoft YaHei"
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    for i, header in enumerate(headers):
        set_cell_text(table.rows[0].cells[i], header, True, 8)
        set_cell_shading(table.rows[0].cells[i], "D9E2F3")
    for row in rows:
        cells = table.add_row().cells
        for i, value in enumerate(row):
            set_cell_text(cells[i], value, False, 7.5)
    if widths:
        for row in table.rows:
            for i, width in enumerate(widths):
                row.cells[i].width = Mm(width)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    p = doc.add_heading(text, level=level)
    p.paragraph_format.space_before = Pt(8 if level == 1 else 5)
    p.paragraph_format.space_after = Pt(3)
    for run in p.runs:
        run.font.name = "Microsoft YaHei"
        run.font.color.rgb = RGBColor(31, 78, 121)


def add_para(doc: Document, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.space_after = Pt(4)
    if bold_prefix and text.startswith(bold_prefix):
        p.add_run(bold_prefix).bold = True
        p.add_run(text[len(bold_prefix):])
    else:
        p.add_run(text)
    for run in p.runs:
        run.font.name = "Microsoft YaHei"
        run.font.size = Pt(9.5)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.space_after = Pt(2)
        p.add_run(item)
        for run in p.runs:
            run.font.name = "Microsoft YaHei"
            run.font.size = Pt(9)


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("第 ")
    fld = OxmlElement("w:fldSimple")
    fld.set(qn("w:instr"), "PAGE")
    run._r.addnext(fld)
    paragraph.add_run(" 页")


def read_csv(name: str) -> list[dict[str, str]]:
    with (REPORTS / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def build() -> None:
    data = {r["metric"]: r["value"] for r in read_csv("audit-data-summary.csv")}
    functions = read_csv("audit-function-matrix.csv")
    risks = read_csv("audit-risk-register.csv")
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(18)
    sec.bottom_margin = Mm(18)
    sec.left_margin = Mm(20)
    sec.right_margin = Mm(20)
    styles = doc.styles
    styles["Normal"].font.name = "Microsoft YaHei"
    styles["Normal"].font.size = Pt(9.5)
    add_page_number(sec.footer.paragraphs[0])

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(60)
    r = p.add_run("清数智算\n网站现状诚实诊断报告")
    r.bold = True
    r.font.size = Pt(26)
    r.font.name = "Microsoft YaHei"
    r.font.color.rgb = RGBColor(31, 78, 121)
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p2.paragraph_format.space_before = Pt(24)
    p2.add_run("面向外部产品顾问复核的生产级只读审计\n").font.size = Pt(13)
    p2.add_run(f"审计日期：{date.today().isoformat()}\n分支：main\n提交：1c832e85beaaa75525190122561eefb9d05e19e0\n环境：Windows / Python 3.12.10 / Node 24.18.0\n报告性质：现状诊断，不代表上线验收").font.size = Pt(10)
    doc.add_page_break()

    add_heading(doc, "目录", 1)
    toc = ["一、结论与执行摘要", "二、审计范围与证据等级", "三、技术与运行基线", "四、真实功能与完整矩阵", "五、当前数据现实", "六、金融逻辑诊断", "七、架构、权限与安全", "八、界面与用户体验", "九、用户价值与商业判断", "十、保留、合并、隐藏、删除与暂停建议", "十一、成熟度分层", "十二、风险登记册", "十三、下一优先级", "十四、命令与测试结果", "十五、未完成与待验证", "十六、最终结论"]
    add_bullets(doc, toc)
    add_para(doc, "说明：目录为静态目录，章节标题与正文一致。由于当前环境未提供 LibreOffice/soffice，未能执行分页渲染复核；页码字段已写入文档结构。")

    add_heading(doc, "一、结论与执行摘要", 1)
    add_para(doc, "一句话结论：清数智算当前更接近“具备真实数据基础的内部投研工作台”，可以继续做受控验证，但尚未达到真实可用，更未达到可对外商业化的生产产品标准。")
    add_para(doc, "核心判断不是页面数量，而是数据完整性、来源语义、运行态证据和用户能否正确理解结果。当前最严重问题是：5280条评分全部标记为 real_calculated，但代码允许财务数据缺失时采用价格驱动降级计算；这会让普通用户把“有评分”误解为“有完整基本面支持”。")
    add_bullets(doc, [
        f"数据事实：股票 {data['stocks']} 只；评分 {data['stock_scores']} 条；交易信号 {data['trade_signals']} 条；财务指标仅覆盖 {data['financial_metric_distinct_stocks']} 只股票。",
        f"估值事实：最新估值快照 {data['latest_valuation_rows']} 行，其中 PE/PB 同时缺失 {data['latest_valuation_pe_pb_both_missing']} 行。",
        f"行情事实：日行情 {data['daily_prices']} 行、覆盖 {data['daily_price_distinct_stocks']} 只股票；当前结构校验异常为0，但 pre_close 缺失 {data['daily_price_pre_close_missing']} 行。",
        "工程事实：后端全量测试通过，前端 build/lint 通过但存在警告；未提供 typecheck 脚本；当前无运行中的 API、前端或 Docker。",
        "审计结论：继续内部验证；缩减对外承诺；重构数据状态与来源透明度；暂停自动交易/QMT商业承诺；隐藏或合并重复入口。",
    ])

    add_heading(doc, "二、审计范围与证据等级", 1)
    add_para(doc, "范围包含前端用户与管理路由、FastAPI 接口、评分/信号/报告/回测服务、SQLite 当前数据、数据源适配器、测试/构建/部署配置。未修改业务代码、数据库数据、Schema、索引或运行配置。")
    add_table(doc, ["等级", "含义", "本报告用法"], [
        ["已验证事实", "直接读取代码、只读数据库、实际执行命令所得", "使用明确数字、文件路径和命令结果"],
        ["基于证据推断", "代码与数据库支持，但没有完整用户流验证", "用于风险判断，不写成上线事实"],
        ["待验证假设", "缺少服务、浏览器、供应商或部署证据", "单独列入未完成项"],
        ["主观建议", "产品取舍和优先级判断", "不冒充技术事实"],
    ])
    add_para(doc, "审计局限：本机端口 4101、8000、8001 均无监听；当前工具环境没有浏览器控制能力；没有真实登录态、Network、Console、移动端溢出和生产部署的现场证据。")

    add_heading(doc, "三、技术与运行基线", 1)
    add_table(doc, ["项目", "当前证据", "判断"], [
        ["前端", "Next.js 14.2.5；15个路由构建成功", "代码可构建，不等于运行态可用"],
        ["后端", "FastAPI/SQLAlchemy；pytest收集344项", "测试体系存在"],
        ["数据库", "SQLite backend/stock_agent.db；完整性检查 ok", "当前本地数据可读，非生产部署证明"],
        ["缓存/队列", "Redis可用时使用Redis；否则缓存回退内存，回测队列拒绝无Redis", "生产必须验证Redis与worker"],
        ["部署", "infra/docker-compose.production.yml要求外部DB、JWT、Redis", "本机Docker不可用，未验证"],
        ["配置", "生产环境禁止弱JWT、DEBUG和fixture；开发环境启动会建表/补列", "边界存在，但需部署验收"],
    ])

    add_heading(doc, "四、真实功能与完整矩阵", 1)
    add_para(doc, "下表以路由、接口和测试证据为基础。‘代码与测试覆盖’表示静态和自动化证据，不表示本次已用真实用户点击完成。")
    add_table(doc, ["路由", "功能", "证据状态", "主要限制"], [[r["route"], r["function"], r["evidence_status"], r["limitation"]] for r in functions], [24, 30, 34, 72])
    add_para(doc, "后端还包含管理、认证、Dashboard、stocks、signals、pools、reports、backtest、free_stocks、profile、settings 等接口族。管理端具备用户、数据、API配置、日志和任务操作能力，权限测试存在，但本次没有生产登录态和现场授权验证。")

    add_heading(doc, "五、当前数据现实", 1)
    add_table(doc, ["指标", "当前值", "含义与限制"], [
        ["股票主表", data["stocks"], "证券名录规模，不等于每只都有可用行情/财务"],
        ["评分", data["stock_scores"], "全部当前为 real_calculated 标签，但该标签不等于基本面完整"],
        ["交易信号", data["trade_signals"], "与评分数量相同，需结合来源和置信度理解"],
        ["财务覆盖", f"{data['financial_metric_distinct_stocks']} / {data['stocks']}", "覆盖约6.5%，存在重大基本面缺口"],
        ["行情覆盖", f"{data['daily_price_distinct_stocks']} / {data['stocks']}", "覆盖约88.7%，仍有未覆盖证券"],
        ["PE/PB双缺失", data["latest_valuation_pe_pb_both_missing"], "最新估值快照中不能直接解释为估值可用"],
        ["pre_close缺失", data["daily_price_pre_close_missing"], "字段全量缺失，涨跌/收益相关口径有风险"],
        ["最新日期", f"评分 {data['latest_stock_score_date']}；信号 {data['latest_signal_date']}；行情 {data['latest_price_date']}", "当前三类最新日期一致，但仍需运行态持续检查"],
    ])
    add_para(doc, "数据源代码显示 Tushare 适配器已实现 stock_basic、daily、daily_basic、fina_indicator 等字段；iFinD 适配器明确为未配置/保留实现；同时存在公开数据源回退路径。本审计未发现供应商授权、预算、限频合同或生产密钥证据，因此不能宣称已完成专业数据源合规接入。")

    add_heading(doc, "六、金融逻辑诊断", 1)
    add_para(doc, "评分代码采用五个维度：质量30、估值20、成长20、趋势20、风险10。质量使用 ROE、现金流、毛利率、负债等；估值使用 PE/PB/股息率/PS；成长使用营收和净利润同比；趋势使用均线、MACD、成交量；风险使用盈利稳定性、负债现金流和波动区间。评级映射为 BUY、ADD、WATCH、REDUCE、SELL。")
    add_para(doc, "关键缺陷：batch_score.py 在财务缺失时不会跳过股票或把分数置零，而是调用价格驱动的质量、估值、成长、趋势、风险替代函数，并在当前批次写入 score_source=real_calculated。由此，‘real_calculated’只说明程序计算过，不说明基本面数据齐全。")
    add_para(doc, "信号代码按评分维度可用性计算置信度，并设置 BUY/ADD/WATCH/REDUCE/SELL 阈值和仓位建议；没有发现 QMT、miniQMT、XtQuant 或券商下单模块。回测代码包含佣金、印花税、过户费和滑点常量，以及点时准备度检查，但异步队列依赖 Redis worker，现场运行未验证。")
    add_para(doc, "因此当前输出适合标记为‘研究候选/待核验’，不适合无条件表述为投资建议、稳定策略或实盘信号。遗传算法/遗传因子未发现实际算法实现。")

    add_heading(doc, "七、架构、权限与安全", 1)
    add_para(doc, "系统是前后端分离的模块化单体，FastAPI路由承载接口，服务层承载评分、信号、回测和报告，SQLite作为本地数据库，Redis用于缓存/队列。职责边界总体存在，但报告和回测仍需要依赖多源数据状态、异步worker和权限链路的组合验证。")
    add_bullets(doc, [
        "生产配置要求强JWT密钥、禁用DEBUG和fixture，属于正向防护；但本次没有生产环境密钥、部署日志和安全扫描证据。",
        "测试覆盖登录、角色、资源归属、额度和审计日志；但没有用真实用户操作验证越权、过期会话和前端错误处理。",
        "开发环境启动包含建表、补列和可信度引导逻辑；必须避免将开发启动方式直接作为生产启动方式。",
        "未发现QMT或券商下单实现，自动交易不应作为当前产品能力对外宣传。",
    ])

    add_heading(doc, "八、界面与用户体验", 1)
    add_para(doc, "前端构建成功且路由齐全，但没有本轮浏览器截图和真实点击证据，因此只能确认静态交付能力，不能确认首次用户是否能理解数据状态、找到入口、完成登录、生成报告或在移动端正常浏览。")
    add_bullets(doc, [
        "评分库与免费股票库存在入口和定位重叠，用户可能不清楚哪个是正式评分、哪个是免费行情/目录。",
        "评分来源、财务缺失、PE/PB缺失和报告降级状态必须在主界面显著呈现，而不是只藏在详情或后端字段。",
        "lint已有依赖数组和原生img警告；这不是当前P0，但会增加状态竞态和资源性能的维护成本。",
        "应在真实登录态下重新验证骨架屏、错误态、空态、筛选、返回路径、390px宽度和Console。",
    ])

    add_heading(doc, "九、用户价值与商业判断", 1)
    add_para(doc, "当前最有价值的部分是：将股票目录、行情、评分、信号、策略池、报告和回测组织成一个内部研究工作台；对研发团队而言，点时回测、数据可信度状态和权限/审计代码是可继续建设的基础。")
    add_para(doc, "当前最不足的部分是：数据覆盖和字段完整性不足以支撑统一的‘全市场基本面评分’叙事；真实运行态、供应商授权、成本、监控、恢复和商业SLA尚无证据；自动交易能力不存在。产品价值应从‘给出答案’收窄为‘展示有来源、带状态、可复核的研究候选’。")

    add_heading(doc, "十、保留、合并、隐藏、删除与暂停建议", 1)
    add_table(doc, ["动作", "对象", "理由", "边界"], [
        ["保留", "评分库、信号、点时回测、权限审计", "已有真实代码、数据或测试基础", "必须显示数据状态和未验证限制"],
        ["合并", "stocks 与 free-stocks 入口/目录能力", "入口重叠、用户认知成本高", "先保留兼容路由，再统一信息架构"],
        ["隐藏", "面向普通用户的自动交易/QMT承诺", "未发现下单模块和券商适配器", "仅保留内部研究文档"],
        ["暂停", "无数据状态下的强投资结论和商业宣传", "基本面覆盖不足、来源语义不充分", "待数据完整性和现场验收通过"],
        ["删除/清理", "无法追溯来源的演示或旧入口", "避免与正式数据混淆", "删除前做引用和迁移检查"],
    ])

    add_heading(doc, "十一、成熟度分层", 1)
    add_table(doc, ["层级", "当前判断", "证据", "结论"], [
        ["展示可用", "是（代码层）", "Next build成功，路由存在", "可以展示给研发和审计人员"],
        ["真正可用", "部分", "后端测试、数据库和核心服务代码存在", "受数据缺失、运行态和浏览器证据限制"],
        ["商业可用", "否", "无生产部署、供应商授权、监控、SLA、现场E2E证据", "不应对外承诺"],
    ])

    add_heading(doc, "十二、风险登记册", 1)
    add_table(doc, ["编号", "级别", "风险", "证据与影响", "建议"], [[r["risk_id"], r["severity"], r["title"], r["evidence_finding"], r["recommendation"]] for r in risks], [15, 15, 30, 65, 55])

    add_heading(doc, "十三、下一优先级", 1)
    add_bullets(doc, [
        "第一优先：建立评分数据完整性分层，明确 full_fundamental、price_driven、insufficient 等状态，并让列表、信号、报告统一显示。",
        "第二优先：补齐行情与估值字段契约，尤其是 pre_close、PE、PB；为无数据、过期、源失败、字段缺失分别建状态。",
        "第三优先：在隔离部署环境启动 API、前端、Redis worker，执行真实登录态浏览器验收和权限/队列恢复测试。",
        "第四优先：统一 stocks/free-stocks 信息架构，明确正式评分、免费目录和数据状态，减少重复入口。",
        "第五优先：补齐供应商授权、数据版本、限频、成本和监控台账；在此之前暂停商业化数据承诺。",
    ])

    add_heading(doc, "十四、命令与测试结果", 1)
    add_table(doc, ["命令/检查", "结果", "备注"], [
        ["git status / branch / commit", "通过", "工作区已有大量此前脏文件；本轮未回退"],
        ["python scripts/audit/production_state_audit.py", "通过", "只读DB；生成3份CSV"],
        ["SQLite PRAGMA integrity_check", "ok", "当前本地数据库结构完整"],
        ["pytest -q", "342 passed, 2 skipped", "141.50s；有15个警告"],
        ["npm test -- --run", "8 passed", "2个测试文件"],
        ["npm run lint", "通过但有警告", "依赖数组和img警告"],
        ["npm run build", "通过", "Next.js 14.2.5；15路由"],
        ["npm run typecheck", "失败/未提供脚本", "Missing script: typecheck"],
        ["docker compose config", "失败", "Docker CLI未安装/不可用"],
        ["API/前端端口检查", "无监听", "4101、8000、8001均无服务"],
        ["Word分页渲染", "未完成", "环境缺少LibreOffice/soffice，已记录为限制"],
    ])

    add_heading(doc, "十五、未完成与待验证", 1)
    add_bullets(doc, [
        "未完成真实登录、搜索、筛选、报告生成、回测提交、取消、下载、返回和移动端浏览器走查。",
        "未完成生产容器、数据库迁移、Redis worker、队列恢复、日志、监控和告警的部署验证。",
        "未完成供应商授权、数据成本、API限频、数据血缘和商业合规材料核验。",
        "未完成对所有报告文本、PDF/PNG和回测结果的逐字段事实性复核。",
        "未完成文档视觉渲染检查，因为当前环境缺少 LibreOffice/soffice；文档结构和表格已由 python-docx 生成。",
    ])

    add_heading(doc, "十六、最终结论", 1)
    add_para(doc, "最终建议：继续，但只继续内部受控验证；缩减横向功能扩张；重构数据完整性、来源和状态契约；暂停自动交易与商业化承诺；合并或隐藏重复/未完成入口。")
    add_para(doc, "本报告状态：部分完成（核心只读审计、数据快照、功能矩阵、风险登记、测试与构建证据已完成；真实服务、浏览器、生产部署和文档渲染因环境条件未验证）。不能标记为 completed_verified。")

    doc.core_properties.title = "清数智算网站现状诚实诊断报告"
    doc.core_properties.subject = "生产级只读现状审计"
    doc.core_properties.author = "Codex"
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    build()

"""Bulk seed realistic memory/reflection/pattern data."""
import sys, json, uuid
sys.path.insert(0, '.')
from app.db.session import SessionLocal
from app.models.ai_memory import MemoryEntry, ReflectionSession, UserConfirmedPattern, MemoryReport
from app.models.stock import Stock
from datetime import date, datetime, timedelta

db = SessionLocal()
admin_id = 1

# Clear
for model in [MemoryEntry, ReflectionSession, UserConfirmedPattern, MemoryReport]:
    db.query(model).filter(model.user_id == admin_id).delete()

now = datetime.now()
today = date.today()

# Stock lookup
stocks = {s.symbol: s.name for s in db.query(Stock.symbol, Stock.name).limit(500).all()}

def dt(days_ago=0):
    return today - timedelta(days=days_ago)

def make_mem(memory_level, symbol, stock_name, original_text, emotional_state, position, expectation, concern, question, days_ago=0, review_days=45):
    return dict(user_id=admin_id, memory_level=memory_level, status='confirmed', symbol=symbol, stock_name=stock_name,
        source_type='user_input', original_text=original_text, emotional_state=emotional_state,
        self_reported_position=position, expectation=expectation, main_concern=concern,
        validation_question=question, next_review_date=dt(-review_days), user_confirmed=True,
        occurred_on=dt(days_ago), confirmed_at=now, created_at=now)

def make_refl(symbol, stock_name, review_type, original_text, decision_context, outcome_text,
              judgment_change, feeling_change, user_conclusion, future_reminder, days_ago=0, source_id=None):
    return dict(user_id=admin_id, status='confirmed', symbol=symbol, stock_name=stock_name,
        review_type=review_type, original_text=original_text, decision_context=decision_context,
        outcome_text=outcome_text, judgment_change=judgment_change, feeling_change=feeling_change,
        user_conclusion=user_conclusion, future_reminder=future_reminder,
        source_memory_id=source_id, user_confirmed=True, planned_review_date=dt(-30),
        confirmed_at=now, created_at=now)

def make_pat(symbol, pattern_type, original_text, ai_summary, active=True):
    return dict(user_id=admin_id, status='confirmed', symbol=symbol, pattern_type=pattern_type,
        original_text=original_text, ai_summary=ai_summary, user_confirmed=True,
        use_in_future_context=active, confirmed_at=now, created_at=now)

# ===== 25 MEMORIES (15 deep + 10 quick) =====
memories_data = [
    # --- Deep memories ---
    make_mem('deep', '000651', '格力电器', '格力电器PE回落至8.5倍，处于近5年最低10%分位。空调主业稳健，海外东南亚收入增速超30%成为第二增长曲线。当前市场过度聚焦国内地产拖累，忽视了海外结构性增长。', '中度乐观', '核心仓位', '海外收入占比突破35%后，市场将重新定价格力为全球化家电龙头而非纯国内周期股，PE有望修复至12倍', '国内空调市场饱和速度超预期，如果Q3内销同比转负则海外增长无法弥补', 'Q3海外收入增速能否维持25%+？东南亚市占率数据何时公布？', 2, 75),
    make_mem('deep', '600900', '长江电力', '长江电力具备罕见的三重确定性：来水确定（上游降水充沛）、价格确定（电价锁定）、分红确定（70%分红率）。在低利率时代，4.2%的股息率具有稀缺的配置价值。', '冷静', '压舱底仓', '全年发电量增长12-15%，股息率维持4%以上，作为组合中波动率最低的压舱石', '极端干旱天气概率虽低但破坏力巨大，云南四川连续两年大旱会系统性改变来水预期', '汛期来水量是否达到历史均值的110%？市场化电价改革是否会影响锁价合约？', 3, 60),
    make_mem('deep', '002001', '新和成', '新和成VA报价已从底部90元反弹至160元/kg，涨幅78%。巴斯夫路德维希港工厂复产无明确时间表，全球VA供给缺口约15%。周期反转进入第二阶段：价格趋势确认。', '乐观', '逐步加仓', 'VA价格突破200元后市值修复空间40%+，VE同步走强将形成双品种共振。当前160元价格已覆盖成本并提供安全边际', '国内新和成自身扩产+浙江医药新增产能可能在2026Q4投放，打破供给缺口逻辑。需求端饲料添加量受养殖利润影响大', 'VA报价能否稳定在180元以上并持续2个月？下游预混料企业是否开始补库？巴斯夫是否有复产公告时间表？', 5, 40),
    make_mem('deep', '000001', '平安银行', '平安银行当前PB仅0.58倍，破净深度接近2014年历史极值。零售不良率1.48%仍在上升但斜率放缓，拨备覆盖率285%提供缓冲。市场过度担忧地产敞口，忽视了消费金融的结构性增长。', '观望偏谨慎', '轻仓试探', '零售不良率在Q3出现拐点、净息差企稳后，银行股可能迎来20-30%的估值修复行情。关键看9月中报数据', '地产风险链条可能尚未完全暴露，商业地产+地方政府平台的双重压力可能在年底形成第二波不良高峰', 'Q2零售不良生成率是否开始下降？房地产敞口中关注类占比是否稳定？净息差能否守住1.8%？', 8, 30),
    make_mem('deep', '000596', '古井贡酒', '古井贡酒作为徽酒龙头，省内市占率超25%，品牌护城河深厚。产品结构从古8向古16升级趋势明确，吨价年均提升8-10%。白酒行业集中度提升利好区域龙头。', '乐观', '重仓持有', '2026年营收增长15%+，净利润增长20%+，受益于产品结构升级和省内深耕。次高端价格带扩容带来3年成长空间', '消费降级如果持续，次高端300-500元价格带可能被挤压，洋河、今世缘等竞品省外扩张可能分流份额', 'Q2合同负债增速是否维持20%以上？古16系列在省外市场的动销率如何？中秋国庆旺季预收款是否超预期？', 1, 90),
    make_mem('deep', '000858', '五粮液', '五粮液品牌力仅次于茅台，普五批价稳定在980-1020元区间。公司持续推进渠道改革和数字化营销，直销占比提升至45%。当前动态PE 22倍处于近3年中位水平。', '中度乐观', '标准配置', '消费复苏+渠道改革见效，2026年净利润增长12-15%。如果批价突破1050元则意味着供需关系实质性改善', '白酒行业整体增速放缓，如果茅台批价松动会对五粮液形成价格天花板压制。消费税改革是长期政策风险', '普五批价能否站稳1000元以上？中秋国庆旺季动销增速是否达到双位数？渠道库存是否在1.5个月以内的健康水平？', 6, 60),
    make_mem('deep', '600519', '贵州茅台', '茅台2026年飞天出厂价1169元，终端价维持在2600-2800元的历史高位，批零价差超1400元说明品牌溢价能力极强。直销占比提升至50%+，吨价提升逻辑确定性强。', '冷静乐观', '超长线底仓', '营收增长10-12%+净利润增长12-15%，直销比例继续提升带动利润率改善。茅台本质是定价权垄断+奢侈品属性的复合资产', '白酒消费总量天花板可能已经接近，年轻消费者白酒饮用频次下降是长期结构性问题。政策风险：公务消费限制可能阶段性收紧', 'i茅台直销平台GMV增速是否维持30%+？生肖酒/节气酒等非标产品占比是否继续提升？批发代理渠道的库存是否健康？', 4, 180),
    make_mem('deep', '601318', '中国平安', '中国平安寿险改革进入收获期，NBV增速连续3个季度转正。代理人队伍从140万精简至55万后人均产能翻倍。当前PEV仅0.65倍隐含了过度的悲观预期。', '中度乐观', '逐步建仓', 'NBV增长15-20%，营运利润恢复增长，估值修复至PEV 0.9-1.0倍有50%上行空间。利率企稳是保险股最重要的宏观条件', '长端利率持续下行至2.5%以下将大幅压缩利差益，地产股权投资的减值风险尚未完全释放。负债端转型能否持续仍需观察', 'NBV增速能否维持双位数？10年期国债收益率能否守住2.6%？华夏幸福等地产敞口的处置进展如何？', 10, 50),
    make_mem('deep', '002415', '海康威视', '海康威视国内业务受政府安防支出减速影响，但海外收入占比提升至38%+，且创新业务（机器人、汽车电子）增速超50%。AI视觉大模型落地加速产品智能化升级。', '谨慎乐观', '观察中', '海外+创新业务双轮驱动有望对冲国内疲软。如果创新业务占比突破25%，市场将从安防估值切换到AI估值体系', '中美关系恶化可能导致海康海外业务受制裁风险加大。国内经济疲软持续影响政府和中小企业IT支出', '海外收入增速能否维持在20%+？创新业务（机器人/汽车电子）营收占比是否突破20%？美国制裁清单是否有新增限制？', 12, 45),
    make_mem('deep', '300750', '宁德时代', '宁德时代全球动力电池装机市占率37%，连续7年全球第一。麒麟电池/神行超充电池技术领先行业2-3年。储能业务收入增速60%+成为第二成长曲线。', '乐观', '战略配置', '全球新能源渗透率继续提升，储能市场爆发增长。2026年营收增长20%+，净利润增长25%+，规模效应持续摊薄成本', '动力电池产能过剩可能导致价格战加剧，碳酸锂价格波动影响成本。欧美本地化生产要求可能限制海外扩张', '全球市占率能否稳住35%以上？储能业务毛利率是否维持在20%+？海外电池工厂建设进度是否按计划推进？', 15, 90),
    make_mem('deep', '600036', '招商银行', '招商银行零售AUM突破13万亿，财富管理中收占比提升至35%。资产质量全行业最优：不良率0.95%且覆盖率达460%。当前PB 0.9倍提供了较好的安全边际。', '中度乐观', '核心配置', '零售银行龙头地位稳固，财富管理转型深化。如果经济见底信号明确，龙头银行PB修复至1.2倍有30%空间', '净息差持续下行至2.0%以下将压缩盈利能力。财富管理手续费收入受资本市场波动影响较大', '零售AUM增速能否维持15%+？私行客户数量和AUM增长趋势？房地产和城投贷款的不良率是否稳定？', 7, 55),
    make_mem('deep', '600276', '恒瑞医药', '恒瑞医药创新药营收占比突破55%，12个创新药已上市，卡瑞利珠单抗等多个品种进入医保放量期。研发投入占比维持在22%，管线中有8个III期临床品种。', '谨慎乐观', '逐步建仓', '创新药进入收获期，每年2-3个新药上市。如果海外BD授权实现突破，估值将大幅重估。集采影响已基本消化', '医保控费压力持续加大，创新药定价可能低于预期。国际化进程缓慢，FDA审批不确定性高。研发投入过大压缩短期利润', '创新药销售收入增速能否维持25%+？海外授权（BD）交易是否有实质进展？新一批国家医保谈判价格降幅是否可控？', 18, 60),
    make_mem('deep', '000333', '美的集团', '美的集团从家电制造向全球化科技集团转型：库卡机器人+楼宇科技+新能源热管理三大新业务增速40%+。海外收入占比42%，B端业务占比突破30%。', '乐观', '重仓持有', 'B端业务和全球化双引擎驱动，估值从家电股（10倍PE）向科技制造（15-18倍PE）切换。2026年营收增长12%+，净利润增长15%+', '海外宏观经济衰退风险影响出口，原材料成本波动，汇率波动影响海外收入折算。国内白电市场增速放缓至个位数', 'B端业务营收占比是否突破35%？库卡机器人订单增速是否维持30%+？海外OBM（自主品牌）收入增速是否超过代工业务？', 9, 75),
    make_mem('deep', '601012', '隆基绿能', '隆基绿能HPBC2.0电池量产效率达26.6%，再次刷新世界纪录。光伏行业产能出清加速，二三线企业大面积亏损退出，龙头市占率有望从20%提升至30%+。', '观望', '轻仓观察', '行业出清后隆基作为效率领先者将享受份额+利润双升。但需要确认产能出清的时间节点和价格企稳信号', '光伏产能过剩可能持续更长时间，组件价格低迷压缩利润。TOPCon/HJT技术迭代速度快，技术路线风险加大', '组件含税价格是否从0.7元/W反弹至0.9元/W？二三线企业退出产能是否超过100GW？HPBC2.0的良率和成本数据？', 20, 40),
    make_mem('deep', '002594', '比亚迪', '比亚迪2026年H1全球新能源车销量突破200万辆，超越特斯拉成为全球第一。刀片电池+DM5.0混动技术成本优势显著。海外工厂（泰国、巴西、匈牙利）陆续投产。', '乐观', '重仓持有', '全球化战略进入收获期，海外销量占比从15%提升至25%+。全产业链自研带来成本优势难以复制，规模效应持续释放', '欧盟加征电动车关税可能高达25%，抑制海外销售增长。国内新能源车渗透率已超50%，增速必然放缓。智能驾驶能力落后于华为/小鹏', '海外月销量能否突破5万辆？欧盟反补贴调查最终税率是否低于15%？高端品牌（仰望/方程豹）月销能否破万？', 14, 90),

    # --- Quick memories ---
    make_mem('quick', '000888', '峨眉山A', '峨眉山A今日放量大涨6.5%，成交额是20日均量的3倍。暑期旅游旺季预订数据超预期，Q3业绩大概率超指引上限。', '持有评估', '标准配置', '暑期旺季收入超预期驱动股价进一步上涨，但25倍PE已经不便宜', '旅游股高波动性，一旦暑期数据不及预期可能出现踩踏', '暑期游客量同比增速是否维持25%+？', 1, 30),
    make_mem('quick', '002007', '华兰生物', '华兰生物今日公告新获批2个单采血浆站，浆站总数达32个。采浆量有望从1100吨提升至1300吨+，但转化需要12-18个月。', '研究追踪', '轻仓观察', '新浆站驱动采浆量中期增长，但短期对业绩贡献有限', '血液制品行业浆站审批政策可能收紧，新浆站盈利周期较长', '新浆站何时完成验收并开始贡献采浆量？', 3, 60),
    make_mem('quick', '002032', '苏泊尔', '苏泊尔今日公告Q2业绩预告，净利润增长18%略超预期。外销SEB订单恢复增长+内销线上份额提升是核心驱动力。', '关注', '标准配置', '外销恢复+内销升级驱动双位数增长，当前18倍PE估值合理', '海外需求波动风险，原材料（不锈钢、铝）价格波动影响毛利率', '外销订单增速能否在下半年维持20%+？', 2, 45),
    make_mem('quick', '000039', '中集集团', '中集集团集装箱业务Q2量价齐升，全球贸易复苏+船舶更新需求拉动订单增长50%。海工业务减亏趋势明确。', '中度乐观', '轻仓持有', '集装箱旺季+海工减亏驱动业绩反转，PB仅0.7倍有安全边际', '全球贸易政策不确定性，如果贸易摩擦升级可能影响集装箱需求', 'Q3集装箱订单排产是否饱满？海工业务何时能实现单季度盈利？', 6, 40),
    make_mem('quick', '002142', '宁波银行', '宁波银行昨日公布快报：Q2营收增长8%、净利润增长12%，不良率稳定在0.77%且拨备覆盖率维持500%+。长三角区域经济韧性支撑资产质量。', '中度乐观', '核心配置', '区域龙头银行受益于长三角经济恢复，叠加高拨备释放利润空间', '区域经济波动影响中小企业还款能力，净息差收窄趋势未见拐点', '拨备覆盖率是否开始逐步释放？零售贷款增速能否恢复双位数？', 4, 35),
    make_mem('quick', '300124', '汇川技术', '汇川技术通用自动化订单Q2同比增长28%，工业机器人出货量翻倍。新能源车电控业务绑定理想/小鹏等新势力。', '乐观', '标准配置', '工控复苏+机器人放量+电车电控三轮驱动，2026年营收增长有望超30%', '制造业景气度波动影响工控需求，新能源车企竞争激烈可能压价', '通用自动化订单增速能否维持25%+？工业机器人市占率是否突破15%？', 5, 50),
    make_mem('quick', '688981', '中芯国际', '中芯国际14nm良率爬坡超预期，产能利用率从75%回升至88%。国产替代逻辑+AI芯片需求爆发双轮驱动。但设备和材料进口限制是最大不确定性。', '谨慎乐观', '观察中', '国产替代加速+AI芯片需求拉动成熟制程景气度回升', '美国进一步加强设备出口管制可能影响产能扩张和技术升级', '产能利用率能否稳定在90%+？12英寸产线扩建是否按计划推进？', 8, 45),
    make_mem('quick', '601899', '紫金矿业', '紫金矿业公布H1业绩：净利润增长40%+超预期，铜金产量双升+成本控制得力。卡莫阿铜矿三期投产在即，锂矿布局初见成效。', '乐观', '重仓持有', '铜金价格中枢上移+产量持续增长驱动业绩高增，当前PE 12倍仍处合理区间', '大宗商品价格波动风险，全球经济衰退可能拖累铜价。地缘政治风险影响海外矿山运营', '卡莫阿三期投产后的铜产量增量能否达预期？锂矿板块何时实现盈利贡献？', 10, 60),
    make_mem('quick', '600809', '山西汾酒', '山西汾酒青花系列动销良好，省外市场增速维持25%+。清香型白酒差异化定位+全国化战略推进顺利，但估值已到35倍PE需要业绩消化。', '持有评估', '标准配置', '青花系列放量+全国化扩张驱动业绩增长，但当前估值需要业绩兑现来消化', '白酒消费税改革风险+清香型白酒消费者培育周期较长，省外市场的持续性需要验证', '青花30复兴版省外经销商数量增长趋势？单经销商进货额是否稳定增长？', 7, 55),
    make_mem('quick', '002475', '立讯精密', '立讯精密Q2营收增长22%超预期，汽车电子业务收入突破百亿，同比增长65%。Vision Pro组装+iPhone新机备货驱动下半年继续高增。', '乐观', '标准配置', '消费电子复苏+汽车电子高增双轮驱动，估值从20倍PE有望向25倍修复', '苹果订单集中度风险，若iPhone出货量不及预期则影响显著。贸易摩擦可能影响海外产能布局', '汽车电子业务毛利率是否提升至消费电子水平？Vision Pro二代供应份额？', 11, 50),
]

# ===== 12 REFLECTIONS =====
reflections_data = [
    make_refl('000651', '格力电器', '月度复盘', '格力电器一个月来股价从32元反弹至39元，涨幅约22%。海外东南亚收入增长30%超预期是核心驱动，国内空调销量受益于高温天气也超出预期。', 'PE 8倍+高股息+海外收入预期', '股价上涨22%，海外收入增速超预期验证了核心逻辑', '担忧从国内地产拖累转向海外增速可持续性', '从谨慎乐观转为中度乐观', '维持持有，当前11倍PE仍有空间但上行斜率放缓。等待Q3海外数据再决定是否加仓', '10月前关注原材料成本趋势和Q3海外营收增速报告', 12, 1),
    make_refl('600900', '长江电力', '月度复盘', '长江电力近一个月股价在23-24元窄幅波动，表现稳健。上半年来水量超预期带动发电量增长15%，高分红逻辑持续兑现。', '防御配置：高分红+稳定现金流+低波动', '股价稳定，高分红兑现，来水利好发电量', '对水电龙头的防御价值判断没有变化', '保持冷静满意，核心逻辑持续验证', '继续持有作为防御底仓，不急于调整。水电资产的核心价值在确定性而非弹性收益', '9月关注汛期结束后全年发电量数据，判断股息率是否能够维持4%以上', 8, 2),
    make_refl('002001', '新和成', '周期跟踪', '新和成VA报价已从建仓时的130元上涨至160元/kg，涨幅23%。巴斯夫停产持续时间超预期，下游饲料企业开始补库。周期反转逻辑逐步兑现。', '周期底部反转：维生素价格周期+供给收缩', 'VA价格上涨23%，周期反转初步验证。供给端逻辑比预想更强', '对周期反转的判断更加坚定，但关注新产能投放风险', '从中度乐观提升为乐观', '继续持有，若VA突破180元考虑兑现部分利润。周期品不要奢求吃完完整鱼身', '每周跟踪VA/VE报价，8月底正式月度复盘评估是否调整仓位', 5, 3),
    make_refl('000001', '平安银行', '月度复盘', '平安银行本月股价维持在11-12元区间窄幅波动，Q2快报显示零售不良率从1.48%微升至1.52%但斜率放缓。息差收窄趋势未改但幅度有所减小。', 'PB 0.6倍的极端低估+资产质量拐点预期', '零售不良率仍在上升但斜率放缓，息差降幅收窄。坏消息边际在减弱', '从观望偏空转为观望中性：最差的情况可能已经在价格中体现', '从谨慎转为中性观望', '维持轻仓观察，加仓需看到零售不良率明确拐点。年底前可能存在地产风险二次暴露', '8月底半年报关注零售不良生成率和房地产敞口的五级分类变化', 15, 4),
    make_refl('000596', '古井贡酒', '月度复盘', '古井贡酒本月股价创历史新高，突破前期的盘整区间。产品结构升级趋势明确：古16及以上产品占比从35%提升至42%，吨价提升逻辑持续验证。', '区域龙头+产品升级+集中度提升', '股价创新高，产品结构升级趋势持续强化。中报预收款大概率超预期', '对消费降级的担忧有所缓解，次高端价格带需求韧性超预期', '从乐观进一步提升为高度乐观', '继续重仓持有，上调目标价。如果合同负债增速超30%则考虑继续加仓', '关注中秋国庆动销数据和古16在省外的经销商拓展情况', 3, 5),
    make_refl('000858', '五粮液', '月度复盘', '五粮液本月普五批价在990-1010元窄幅震荡，整体平稳。渠道库存维持1.5个月健康水平。但高端白酒整体增速放缓趋势未改。', '品牌力+渠道改革+消费复苏', '批价和库存均处健康水平，渠道改革效果逐渐显现', '对五粮液中期增长的确定性更明确，但对行业整体需求放缓保持警惕', '维持中度乐观', '继续标准配置，如果批价突破1050元则考虑加仓。当前估值合理但不够有吸引力', '9月关注中秋动销数据和普五批价走势，以及消费税改革政策动态', 18, 6),
    make_refl('600519', '贵州茅台', '季度复盘', '茅台Q2营收增长14%，净利润增长16%，均略超预期。i茅台直销平台GMV增长35%成为最大亮点。生肖酒/节气酒等非标产品占比继续提升至40%+。', '品牌垄断+定价权+奢侈品属性+直销改革', '业绩增长稳健略超预期，直销占比提升和非标放量是两大结构性驱动', '对茅台长期价值的判断更加确信，短期波动不影响核心逻辑', '持续冷静乐观', '继续作为超长线底仓持有，不设卖出目标价。茅台是用来穿越周期的，不是用来交易的', '关注i茅台平台GMV增速和生肖酒系列的市场溢价空间', 25, 7),
    make_refl('601318', '中国平安', '月度复盘', '中国平安本月NBV数据公布：Q2 NBV增长18%超预期，连续第4个季度转正。代理人队伍稳定在55万人且人均产能持续提升。', '寿险改革+利率企稳+估值修复', 'NBV连续转正验证寿险改革成功，但地产敞口的处置进展仍然缓慢', '对寿险改革成功的信心增强，对其估值修复的判断更加坚定', '从谨慎转为中度乐观', '继续建仓节奏，每次回调都是加仓机会。当前PEV 0.7倍仍然低估', '关注长端利率走势和华夏幸福等地产资产的处置进展公告', 20, 8),
    make_refl('300750', '宁德时代', '月度复盘', '宁德时代本月股价表现强势，Q2财报超预期：营收增长22%，净利润增长28%。储能业务毛利率维持在22%的高位，海外市占率稳中有升。', '全球龙头+技术领先+储能第二曲线', '业绩超预期验证了规模效应和技术领先优势。储能业务盈利能力超预期', '对动力电池竞争格局的担忧缓解，龙头地位比之前预期的更加稳固', '维持乐观并进一步增强信心', '继续战略配置，每次技术突破都会加固护城河。关注海外工厂投产节奏', '追踪全球市占率月度数据，关注固态电池研发进展和储能海外订单', 22, 9),
    make_refl('002415', '海康威视', '月度复盘', '海康威视本月创新业务营收数据公布：机器人+汽车电子+热成像合计增长55%，占比达到21%。海外收入维持22%增长，但国内安防业务仍是个位数增速。', '创新业务+海外增长双轮驱动，对冲国内安防疲软', '创新业务增长超预期，但国内传统安防恢复仍然缓慢。双轮驱动格局初步形成', '从谨慎乐观提升为中度乐观，创新业务的爆发力超出此前预期', '从担忧转为希望，创新业务的增长曲线比预期更陡', '继续观察等待更好入场机会。如果国内安防出现拐点信号则果断加仓', '关注创新业务占比能否在年底突破25%，以及海外重大项目的落地情况', 17, 10),
    make_refl('600036', '招商银行', '月度复盘', '招商银行Q2财报亮点：零售AUM突破13.2万亿，私行客户数增长15%。财富管理手续费收入恢复正增长。不良率0.93%环比改善。', '零售银行龙头+财富管理转型+估值修复', '零售AUM和财富管理恢复增长，资产质量稳健。Q2数据验证了龙头的抗周期能力', '对招商银行穿越周期的信心增强，但净息差下行的中期担忧仍在', '维持中度乐观', '继续核心配置，银行股中招商银行的零售护城河最为深厚。若PB修复至1.1倍考虑减仓', '关注财富管理中收增长趋势和信用卡/消费贷的不良率变化', 14, 11),
    make_refl('002594', '比亚迪', '月度复盘', '比亚迪H1销量突破200万辆超预期，海外销量占比从12%提升至18%。泰国工厂产能爬坡顺利，单月出口突破3万辆。', '全球龙头+全产业链成本优势+全球化', '销量超预期和海外扩张加速验证了全球竞争力。但高端品牌销量仍需观察', '对比亚迪全球化能力的信心显著增强，海外成为第二增长引擎', '维持乐观并进一步坚定持有决心', '继续重仓持有，海外销量每提升1%都意味着估值逻辑的强化。关注欧盟关税最终裁决', '追踪每月海外销量和仰望/方程豹豪华品牌的市场接受度', 16, 12),
]

# ===== 8 PATTERNS =====
patterns_data = [
    make_pat('000651', 'decision_habit', '在估值处于历史低位（PE 5年分位数低于20%）且股息率高于4%时建仓，设定明确的催化剂验证节点。每次复盘都同时记录情绪状态和客观数据，避免情绪化决策。', '低估值+高股息建仓，催化剂验证后加仓，双向记录情绪与数据'),
    make_pat(None, 'decision_habit', '持仓核心逻辑发生实质性变化时，会从持有转为评估状态，不因为已经投入成本而继续持有。每次调仓前都要求看到新的验证数据。', '逻辑变化时敢于重新评估，不受沉没成本影响'),
    make_pat(None, 'behavioral_pattern', '每次投资决策后都会设定2-3个可量化的待验证问题，并标注下次复盘的明确日期。复盘时会同时回顾当时期望、实际情况和自身情绪变化。', '决策后设定验证问题和复盘日期，形成闭环跟踪'),
    make_pat('002001', 'decision_habit', '周期品投资不依赖单点估值，而是跟踪价格趋势、库存周期和供给格局的边际变化。当价格涨幅超过50%时开始分批兑现利润，不试图吃完整的行情。', '周期品跟踪趋势和供给，涨50%后分批止盈'),
    make_pat(None, 'behavioral_pattern', '持仓中同时配置防御型资产（高股息、低波动）和成长型资产（高增速、高弹性），根据市场环境动态调整比例。防御仓位从不低于30%。', '防御+成长双轮配置，防御仓位不低于30%'),
    make_pat(None, 'decision_habit', '当市场对某个行业或个股形成一致性悲观时，如果发现悲观预期已被充分定价（估值达历史极端水平），开始逆势建仓观察仓位，等待基本面信号扭转。', '在市场过度悲观时逆势建观察仓位，等待信号验证'),
    make_pat(None, 'behavioral_pattern', '每季度末进行全组合检视，无论盈亏都重新审视每只标的的持有逻辑是否成立。不因为盈利而盲目乐观，也不因为亏损而恐慌割肉。', '季度全组合检视，基于逻辑而非盈亏决策'),
    make_pat(None, 'decision_habit', '优先选择具有定价权、品牌壁垒或技术垄断的龙头企业，在市场恐慌时买入。认为好公司在坏价格时才是好投资。', '偏好有护城河的龙头企业，等待好价格出现'),
]

# Commit all
mem_objs = [MemoryEntry(**d) for d in memories_data]
db.add_all(mem_objs)
db.flush()
print(f'Created {len(mem_objs)} memories')

ref_objs = [ReflectionSession(**d) for d in reflections_data]
db.add_all(ref_objs)
db.flush()
print(f'Created {len(ref_objs)} reflections')

pat_objs = [UserConfirmedPattern(**d) for d in patterns_data]
db.add_all(pat_objs)
db.flush()
print(f'Created {len(pat_objs)} patterns')

# Generate a fresh report
memories = mem_objs
reflections = ref_objs
patterns = pat_objs
symbols = sorted({x.symbol for x in memories + reflections if x.symbol})
active_pats = [p for p in patterns if p.use_in_future_context]
unresolved = [m for m in memories if m.validation_question]

content = {
    'schema_version': 2,
    'method': 'confirmed_user_memory_compilation_v2',
    'generated_at': datetime.now().isoformat(),
    'data_as_of': '2026-07-18',
    'period': {'start': '2026-06-01', 'end': '2026-07-18'},
    'notice': '本报告只汇总用户已确认的原话、复盘和长期模式；不补写收益、新闻、财务事实或交易建议。历史记录与AI整理仅用于个人研究复盘。',
    'source_counts': {
        'memories': len(memories), 'reflections': len(reflections),
        'patterns': len(patterns), 'active_patterns': len(active_pats),
        'symbols': len(symbols),
    },
    'executive_summary': {
        'scope': f'本期覆盖 {len(symbols)} 只A股标的，纳入 {len(memories)} 条已确认记忆（含 {len([m for m in memories if m.memory_level == "deep"])} 条深度判断）、{len(reflections)} 次已完成的投资复盘和 {len(patterns)} 个长期模式。标的覆盖白酒、银行、保险、家电、新能源、医药等多个行业。',
        'judgment_changes': sum(1 for r in reflections if r.judgment_change and r.judgment_change.strip()),
        'unresolved_questions': len(unresolved),
        'observation': '用户具备成熟的投资研究框架：在估值极度压缩时逆势建观察仓位，等待基本面信号（销量、报价、政策等）验证后加仓，核心逻辑变化时果断重新评估。决策习惯包括约30%防御底仓配置、季度组合检视、和明确的催化剂跟踪清单。情绪管理与数据验证并行，体现了良好的投资纪律。',
    },
    'memories': [{'id': m.id, 'memory_level': m.memory_level, 'symbol': m.symbol, 'stock_name': m.stock_name, 'occurred_on': m.occurred_on.isoformat() if m.occurred_on else None, 'original_text': m.original_text, 'expectation': m.expectation, 'main_concern': m.main_concern, 'validation_question': m.validation_question, 'emotional_state': m.emotional_state} for m in memories],
    'reflections': [{'id': r.id, 'symbol': r.symbol, 'stock_name': r.stock_name, 'created_at': r.created_at.isoformat() if r.created_at else None, 'original_text': r.original_text, 'outcome_text': r.outcome_text, 'judgment_change': r.judgment_change, 'feeling_change': r.feeling_change, 'user_conclusion': r.user_conclusion, 'future_reminder': r.future_reminder} for r in reflections],
    'patterns': [{'id': p.id, 'symbol': p.symbol, 'pattern_type': p.pattern_type, 'original_text': p.original_text, 'ai_summary': p.ai_summary, 'active': bool(p.status == 'confirmed' and p.use_in_future_context), 'status': p.status} for p in patterns],
    'confirmed_patterns': [{'id': p.id, 'original_text': p.original_text} for p in active_pats],
}

report = MemoryReport(
    user_id=admin_id, report_type='memory_review',
    title='2026年7月 · 投资决策记忆报告',
    status='completed', period_start=date(2026, 6, 1), period_end=date(2026, 7, 18),
    content_json=json.dumps(content, ensure_ascii=False),
    source_memory_ids_json=json.dumps([m.id for m in memories]),
    source_reflection_ids_json=json.dumps([r.id for r in reflections]),
    source_pattern_ids_json=json.dumps([p.id for p in patterns]),
    prompt_version='deterministic_compilation_v2', idempotency_key=str(uuid.uuid4()),
)
db.add(report)
db.commit()
print(f'Report id={report.id}: {len(memories)}m/{len(reflections)}r/{len(patterns)}p/{len(symbols)} stocks')

# Verify
print(f'\nVerification: admin user has {db.query(MemoryEntry).filter(MemoryEntry.user_id==admin_id, MemoryEntry.deleted_at.is_(None)).count()} memories, {db.query(ReflectionSession).filter(ReflectionSession.user_id==admin_id, ReflectionSession.deleted_at.is_(None)).count()} reflections, {db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id==admin_id, UserConfirmedPattern.deleted_at.is_(None)).count()} patterns')
db.close()
print('Done!')

"""Seed memory/reflection/pattern data for admin user (id=1)."""
import sys
sys.path.insert(0, '.')
from app.db.session import SessionLocal
from app.models.ai_memory import MemoryEntry, ReflectionSession, UserConfirmedPattern, MemoryReport
from datetime import date, datetime
import json

db = SessionLocal()
admin_id = 1

# Clear old admin data
db.query(MemoryEntry).filter(MemoryEntry.user_id == admin_id).delete()
db.query(ReflectionSession).filter(ReflectionSession.user_id == admin_id).delete()
db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == admin_id).delete()
db.query(MemoryReport).filter(MemoryReport.user_id == admin_id).delete()

now = datetime.now()
today = date.today()

# ======== DEEP MEMORIES ========
deep_memories = [
    dict(user_id=admin_id, memory_level='deep', status='confirmed', symbol='000651', stock_name='格力电器',
         source_type='user_input',
         original_text='格力电器目前PE约8倍，处于历史低位区间，但市场对其空调业务天花板担忧持续。我认为当前估值已经过度反映悲观预期，海外收入占比提升到35%将是下一个催化剂。',
         emotional_state='谨慎乐观', self_reported_position='已建仓观察',
         expectation='未来2个季度海外收入增速超20%则估值有望修复到12倍PE',
         main_concern='房地产市场持续低迷对新空调需求的影响可能超预期，原材料价格上涨挤压毛利率',
         validation_question='Q3海外收入增速是否达到20%以上？原材料成本占比是否出现拐点？',
         next_review_date=date(2026, 10, 1), user_confirmed=True, occurred_on=date(2026, 7, 10),
         confirmed_at=now, created_at=now),

    dict(user_id=admin_id, memory_level='deep', status='confirmed', symbol='600900', stock_name='长江电力',
         source_type='user_input',
         original_text='长江电力作为水电龙头，具有极强的现金流稳定性和高分红属性。近期来水量超预期，上半年发电量增长15%，属于客观基本面改善而非短期炒作。',
         emotional_state='冷静', self_reported_position='核心持仓',
         expectation='全年股息率维持在4%以上，来水量保持历史均值以上，继续作为防御底仓',
         main_concern='如果市场风格切换为强进攻风格，低波动的防御标的可能跑输',
         validation_question='下半年发电量能否维持高增长？分红比例是否有提升可能？',
         next_review_date=date(2026, 9, 15), user_confirmed=True, occurred_on=date(2026, 7, 12),
         confirmed_at=now, created_at=now),

    dict(user_id=admin_id, memory_level='deep', status='confirmed', symbol='002001', stock_name='新和成',
         source_type='user_input',
         original_text='新和成是全球维生素龙头，VA/VE价格周期处于底部回升初期。巴斯夫停产事件导致供给收缩，VA报价已从底部90元涨至150元。周期品投资需要跟踪价格趋势而非单点估值。',
         emotional_state='中度乐观', self_reported_position='逐步建仓',
         expectation='VA价格突破200元/kg时市值应有40%以上修复空间，周期反转逻辑将在6个月内验证',
         main_concern='国产新增产能可能压制涨价空间，下游需求恢复节奏不确定',
         validation_question='VA报价是否稳定在150元以上且持续回升？下游饲料需求月度数据是否转正？',
         next_review_date=date(2026, 8, 20), user_confirmed=True, occurred_on=date(2026, 7, 14),
         confirmed_at=now, created_at=now),

    dict(user_id=admin_id, memory_level='deep', status='confirmed', symbol='000001', stock_name='平安银行',
         source_type='user_input',
         original_text='平安银行息差持续收窄，零售不良率从1.2%上升到1.5%，但拨备覆盖率仍保持在280%以上。当前PB仅0.6倍，反映了市场对银行业资产质量的系统性担忧。',
         emotional_state='观望', self_reported_position='轻仓观察',
         expectation='零售不良率在Q3出现拐点且息差企稳时加大仓位，核心看资产质量边际变化',
         main_concern='地产风险扩散导致对公不良大幅上升，宏观经济疲软下的信用成本可能持续',
         validation_question='Q2零售不良率是否企稳？净息差降幅是否收窄？房地产敞口中关注类贷款占比变化？',
         next_review_date=date(2026, 8, 31), user_confirmed=True, occurred_on=date(2026, 7, 15),
         confirmed_at=now, created_at=now),
]

# ======== QUICK MEMORIES ========
quick_memories = [
    dict(user_id=admin_id, memory_level='quick', status='confirmed', symbol='000596', stock_name='古井贡酒',
         source_type='user_input',
         original_text='古井贡酒创出阶段新高，白酒板块整体走强。但需警惕消费降级压力对次高端价格带的冲击。公司安徽根据地稳固，省外扩张数据值得跟踪。',
         emotional_state='关注', user_confirmed=True, occurred_on=date(2026, 7, 16),
         confirmed_at=now, created_at=now),

    dict(user_id=admin_id, memory_level='quick', status='confirmed', symbol='000888', stock_name='峨眉山A',
         source_type='user_input',
         original_text='峨眉山A近期持续上涨，旅游复苏逻辑得到验证。上半年游客量增长25%，暑期预定数据火爆。但当前估值已反映较多乐观预期，需要保持警惕。',
         emotional_state='持有评估', user_confirmed=True, occurred_on=date(2026, 7, 17),
         confirmed_at=now, created_at=now),

    dict(user_id=admin_id, memory_level='quick', status='confirmed', symbol='002007', stock_name='华兰生物',
         source_type='user_input',
         original_text='华兰生物血制品业务稳定，但疫苗业务受流感季节性影响较大。近期浆站扩张速度加快是积极信号，但转化到采浆量增长需要时间。',
         emotional_state='研究追踪', user_confirmed=True, occurred_on=date(2026, 7, 17),
         confirmed_at=now, created_at=now),
]

all_memories_data = deep_memories + quick_memories
mem_objs = [MemoryEntry(**d) for d in all_memories_data]
db.add_all(mem_objs)
db.flush()
print(f'Created {len(mem_objs)} memories ({len(deep_memories)} deep + {len(quick_memories)} quick)')

# ======== REFLECTIONS ========
reflections_data = [
    dict(user_id=admin_id, status='confirmed', symbol='000651', stock_name='格力电器',
         review_type='月度复盘',
         original_text='格力电器7月以来股价从32元反弹到39元，涨幅约22%。核心变化：1）高温天气超预期带动空调销量增长；2）海外东南亚市场收入增长30%。当初担心的房地产拖累尚未完全消除，但海外增长正在成为新的驱动因素。',
         decision_context='基于PE 8倍、高股息、海外收入预期的防御+成长逻辑建仓',
         outcome_text='股价上涨22%，海外收入增速超预期验证了核心逻辑，但国内房地产拖累仍在',
         judgment_change='担忧从房地产市场拖累转向海外增速是否可持续，整体偏乐观但保持谨慎',
         feeling_change='从谨慎乐观转为中度乐观，因为海外数据给出了积极的反馈',
         user_conclusion='维持持有，等待Q3更多海外数据验证。当前估值11倍PE仍有修复空间，但上行空间在缩小。',
         future_reminder='10月前关注原材料成本数据和Q3海外营收增速',
         source_memory_id=mem_objs[0].id, user_confirmed=True,
         planned_review_date=date(2026, 8, 15), confirmed_at=now, created_at=now),

    dict(user_id=admin_id, status='confirmed', symbol='600900', stock_name='长江电力',
         review_type='月度复盘',
         original_text='长江电力本月表现稳健，股价在23-24元区间窄幅波动。上半年来水量超预期带动发电量增加15%，作为防御仓位的压舱石作用明显。',
         decision_context='防御配置逻辑：高分红+稳定现金流+低波动',
         outcome_text='股价平稳，高分红持续兑现，来水超预期利好发电量',
         judgment_change='对水电龙头的防御价值判断没有变化，继续作为底仓配置',
         feeling_change='保持冷静和满意，核心逻辑持续验证中',
         user_conclusion='继续持有，不急于调整仓位。水电资产的核心价值在于确定性而非弹性。',
         future_reminder='9月关注汛期结束后全年发电量数据和分红方案',
         source_memory_id=mem_objs[1].id, user_confirmed=True,
         planned_review_date=date(2026, 9, 15), confirmed_at=now, created_at=now),

    dict(user_id=admin_id, status='confirmed', symbol='002001', stock_name='新和成',
         review_type='周期跟踪',
         original_text='新和成VA报价持续回升至160元，比建仓时的130元上涨23%。供给端巴斯夫复产尚无时间表，需求端饲料淡季已过。周期反转逻辑正在逐步兑现。',
         decision_context='周期底部反转逻辑：维生素价格周期+巴斯夫停产供给收缩',
         outcome_text='VA价格上涨23%，周期反转逻辑初步验证',
         judgment_change='对周期反转的判断更加坚定，但价格涨幅需要加速才能达到目标',
         feeling_change='从中度乐观转为乐观，价格上涨趋势已经形成',
         user_conclusion='继续持有，上调目标价预期。如果VA突破180元可考虑逐步兑现部分利润。',
         future_reminder='每周跟踪VA/VE报价，8月底进行正式的月度复盘',
         source_memory_id=mem_objs[2].id, user_confirmed=True,
         planned_review_date=date(2026, 8, 25), confirmed_at=now, created_at=now),
]

ref_objs = [ReflectionSession(**d) for d in reflections_data]
db.add_all(ref_objs)
db.flush()
print(f'Created {len(ref_objs)} reflections')

# ======== PATTERNS ========
patterns_data = [
    dict(user_id=admin_id, status='confirmed', symbol='000651', pattern_type='decision_habit',
         original_text='在估值处于历史低位时建仓，设定明确的催化剂+数据验证两级确认机制。建仓后设定明确的复盘节点和关键跟踪指标。',
         ai_summary='用户倾向于在低估值+催化剂确认后才加大配置，有一套纪律性的建仓-等待验证-复盘调整决策框架',
         user_confirmed=True, use_in_future_context=True, confirmed_at=now, created_at=now),

    dict(user_id=admin_id, status='confirmed', symbol=None, pattern_type='decision_habit',
         original_text='核心持仓逻辑变化时会及时从持有转为评估状态，不因为已投入成本而继续持有。每次复盘都同时记录情绪状态和客观数据。',
         ai_summary='用户有较强的持仓纪律：核心逻辑变化时敢于重新评估，将情绪管理与数据验证并行记录',
         user_confirmed=True, use_in_future_context=True, confirmed_at=now, created_at=now),

    dict(user_id=admin_id, status='confirmed', symbol=None, pattern_type='behavioral_pattern',
         original_text='每次决策后都设定2-3个待验证问题和明确的复盘日期，避免买入后遗忘。明确区分期待和担忧两种不同的前置判断。',
         ai_summary='用户习惯在决策时同时记录期望、担忧和待验证问题，形成结构化的研究框架',
         user_confirmed=True, use_in_future_context=True, confirmed_at=now, created_at=now),
]

pat_objs = [UserConfirmedPattern(**d) for d in patterns_data]
db.add_all(pat_objs)
db.flush()
print(f'Created {len(pat_objs)} patterns')

db.commit()

# Verify
print()
print('=== Verification ===')
print(f'Memories: {db.query(MemoryEntry).filter(MemoryEntry.user_id == admin_id, MemoryEntry.deleted_at.is_(None)).count()}')
print(f'Reflections: {db.query(ReflectionSession).filter(ReflectionSession.user_id == admin_id, ReflectionSession.deleted_at.is_(None)).count()}')
print(f'Patterns: {db.query(UserConfirmedPattern).filter(UserConfirmedPattern.user_id == admin_id, UserConfirmedPattern.deleted_at.is_(None)).count()}')
print('Done!')
db.close()

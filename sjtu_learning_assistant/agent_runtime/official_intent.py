"""将明确的校园基础查询分配给官方API，保留用户指定的网页与复合任务。"""
from __future__ import annotations

from datetime import timedelta
import re

from .turn_scope import WEB


def official_query_plan(text, now):
    if (WEB.search(text) or re.search(r'打开|跳转|浏览器|网页|登录页面|生成|创建|修改|删除|同步|保存', text)):
        return None
    if re.search(r'(?:交大|校园|jaccount).{0,8}(?:接口|api|授权).{0,6}(?:状态|可用|权限)', text, re.I):
        return {'capability': 'status'}
    if re.search(r'我的.{0,6}(?:岗位|身份|学院|院系|所属单位|组织归属)|我(?:属于|所属|在哪个).{0,5}(?:学院|院系|单位)', text):
        return {'capability': 'positions', 'limit': 1}
    if re.search(r'我的.{0,6}(?:jaccount|交大账号|校园账号|个人资料|基本资料|姓名|头像)|我是谁|my\s+(?:jaccount|campus\s+(?:profile|identity))', text, re.I):
        return {'capability': 'profile', 'limit': 1}
    if re.search(r'(?:交大|学校|校园).{0,15}(?:哪些|所有|查询|查找|列出).{0,8}(?:学院|院系|机构|单位)|组织机构(?:列表|查询|目录)|查询.{0,20}(?:学院|院系)(?:代码|信息)', text):
        plan = {'capability': 'organizations', 'limit': 20}
        quoted = re.search(r'[「“"]([^」”"\n]{1,120})[」”"]', text)
        if quoted:
            plan['query'] = quoted[1]
        return plan
    if re.search(r'校历|(?:交大|学校|校园).{0,20}(?:工作日|节假日|教学日|寒暑假|寒假|暑假|放假)|(?:今年|明年|\d{4}年).{0,12}(?:几号|什么时候|何时|哪天)?.{0,4}放假|寒假|暑假', text) and not re.search(r'公司|单位|企业|小学|中学|幼儿园|其他学校', text):
        plan = {'capability': 'calendar', 'limit': 50}
        dates = re.findall(r'\b\d{4}-\d{2}-\d{2}\b', text)
        if dates:
            plan.update(from_date=dates[0], to_date=dates[-1])
        elif re.search(r'今天|明天|后天', text):
            shift = 2 if '后天' in text else 1 if '明天' in text else 0
            day = (now + timedelta(days=shift)).date().isoformat()
            plan.update(from_date=day, to_date=day)
        elif re.search(r'今年|明年|\d{4}年|寒假|暑假|放假', text):
            year_match = re.search(r'(\d{4})年', text)
            year = int(year_match[1]) if year_match else now.year + (1 if '明年' in text else 0)
            plan.update(from_date=f'{year:04d}-01-01', to_date=f'{year:04d}-12-31')
        return plan
    return None


OFFICIAL_QUERY_GUIDANCE = (
    '校园基础事实优先campus_api_query：本人姓名和账号用profile、岗位和所属院系用positions、'
    '学校机构用organizations、学校日期类型用calendar。先用已有结果，不打开网页查同一内容。'
    'empty只表示此次结果为空；授权或API失败时报告具体状态，不自行绕到网页登录或搜索。'
    '查询结果标明官方来源、queried_at和cached/stale；旧缓存不可称实时。'
    'calendar不是个人日程，个人安排用native_calendar；rights不是OAuth scope。'
    '放假问题按date_range和holiday_periods回答：type4寒假、type5暑假；type2节假日、type3周末不能充当寒暑假。'
    'summary_scope为entire_requested_range时汇总覆盖整个查询区间，items截断不代表汇总截断。'
    'coverage.complete=false或start_confirmed/end_confirmed=false时说明缺失或区间边界，不能编造真正起止。'
    '今年按本轮本地日期年份，不自动跳到下一学年；用户未明确寒假/暑假时列已核验的对应安排。'
    '用户明确要求公开网页检索或操作网页时遵循其指定来源。'
)

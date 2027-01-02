"""通用课程基础信息档案：在扫描课件与建设 Wiki 时提取结构化、可核验的课程底账。

覆盖所有课程通用的基础信息：任课教师与助教联系方式（邮箱、电话、办公室、答疑时间）、
上课时间与教室地点、考核方式与成绩构成、课程规则（考勤、提交/迟交、学术诚信、项目、
沟通平台、教材与工具）。所有字段均附原始来源与页码引用，不猜测或捏造事实。
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from sjtu_learning_assistant.compiled_knowledge import (
    CompiledKnowledge,
    CompiledKnowledgeError,
    _json,
    _read_bytes,
    _safe,
)
from sjtu_learning_assistant.knowledge_compiler import _atomic_write, _safe_name
from sjtu_learning_assistant.knowledge_read_cache import scoped_reads
from sjtu_learning_assistant.text_content import content_to_plain_text

PROFILE_CONTRACT = "course-profile-v1"
PROFILE_REVISION = "universal-course-profile-v2"
PROFILE_MANIFEST_PATH = "99_System/Course-Profiles.json"
MAX_PROFILE_MANIFEST_BYTES = 16 * 1024**2
MAX_PROFILE_MARKDOWN_BYTES = 60_000
MAX_PAGE_MD_BYTES = 512 * 1024
MAX_FALLBACK_SOURCE_BYTES = 25 * 1024**2
MAX_LOGISTICS_PAGES = 30
MAX_NON_LOGISTICS_COVER_PAGES = 3
MAX_FALLBACK_FILES_PER_COURSE = 3
MAX_RULES_PER_CATEGORY = 6
MAX_TOTAL_RULES = 20
MAX_GRADING_ITEMS = 12
MAX_SCHEDULE_ITEMS = 10

_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])([A-Za-z0-9][A-Za-z0-9._%+-]{0,63}@[A-Za-z0-9.-]+\.[A-Za-z]{2,24})(?![A-Za-z0-9._%+-])"
)
_PHONE_RE = re.compile(
    r"(?:电话|座机|手机|办公电话|tel|telephone|phone)\s*[:：]?\s*([+]?[0-9][0-9\-\s()]{5,20}[0-9])",
    re.I,
)
_OFFICE_RE = re.compile(
    r"(?:办公室|办公地点|办公地址|教师办公室|\boffice(?:\s+location|\s+address)?\b|\baddress\b)\s*[:：]\s*([^\n|；;]{2,120})"
    r"|\b(?:office|room)\s+([A-Z]?\d{2,4}[A-Za-z]?(?:\s+[A-Za-z\u4e00-\u9fff]{2,30}){0,4})",
    re.I,
)
_OFFICE_HOURS_RE = re.compile(
    r"(?:答疑时间|答疑安排|办公时间|\boffice\s+hours?\b)\s*[:：]?\s*([^\n|]{2,160})",
    re.I,
)
_CLASSROOM_BUILDING_RE = re.compile(
    r"(?:东上院|东中院|东下院|新上院|上院|中院|下院|西上院|西中院|西下院|"
    r"陈瑞球楼|电信群楼|工程馆|安泰楼|法华楼|包玉刚图书馆|光彪楼|木兰船建大楼|"
    r"机动学院|软件大楼|文选医学楼|媒设楼|农业大楼|李政道图书馆|逸夫楼|教学楼)"
    r"\s*[A-Za-z]?\d[\dA-Za-z\-—~]{0,12}",
)
_SCHEDULE_LINE_RE = re.compile(
    r"(?:上课时间|上课地点|时间\s*[&与和/]\s*地点|教室|机房课?上课地点|实验地点|授课地点|授课时间|"
    r"\bclassroom\b|\blecture\s+hall\b|\bclass\s+time\b|\btime\s*&\s*location\b|\bvenue\b)\s*[:：]\s*([^\n]{2,160})",
    re.I,
)
_GRADING_SIGNAL_RE = re.compile(
    r"考核方式|考核标准|课程考核|成绩构成|成绩评定|评分标准|评分方式|总评成绩|平时成绩|期末成绩|期中成绩|"
    r"平时作业|期末考试|期中考试|课堂参与|小组项目|同伴评估|闭卷|开卷|"
    r"\bgrading\b|\bevaluation\b|\bassessment\b|term\s+project\s+rating|peer\s+evaluation|"
    r"individual\s+evaluation|group\s+assignment|final\s+exam|midterm",
    re.I,
)
_GRADING_QUANT_RE = re.compile(
    r"(?:\d{1,3}(?:\.\d+)?\s*%|占比|权重|占\s*\d+|闭卷|开卷|考查|考试|\d+\s*(?:分|points?)|"
    r"N\s*[×x*]\s*100|peer\s+evaluation|indicator)",
    re.I,
)
_LOGISTICS_FILENAME_RE = re.compile(
    r"intro|introduction|syllabus|outline|overview|course[\s_-]*info|course[\s_-]*desc|"
    r"guide|logistics|admin|group[\s_-]*project|term[\s_-]*project|grading|"
    r"导论|绪论|概述|简介|介绍|说明|大纲|教学计划|课程安排|考核|评分|项目要求|小组项目|"
    r"(?:chapter|chap|ch|lec|lecture|section|week)[\s._-]*0?[01](?![0-9])|"
    r"(?:^|[/\\_\s-])0\.|第[01一零][章讲课节]",
    re.I,
)
_REFERENCE_BOOK_RE = re.compile(
    r"参考书|教材|textbook|reference\s*book|原版书|大模型基础|大语言模型",
    re.I,
)
_NON_COURSE_CONTACT_FILE_RE = re.compile(
    r"(?:^|[/\\_\s-])(?:cases?|papers?|readings?|literature|references?|案例|论文|文献|参考资料)(?:$|[/\\_\s.-])"
    r"|^W\d{4,6}_",
    re.I,
)
_PAPER_OR_CASE_PAGE_RE = re.compile(
    r"ivey\s+publishing|ceibs|harvard\s+business|cases@ivey|chinacases@|all\s+rights\s+reserved|"
    r"\babstract\b.{0,120}\bkeywords?\b|\bdoi\s*:|\bissn\b|\bisbn\b|proceedings\s+of\s+the|"
    r"journal\s+of\s+[a-z]|correspondence\s+to\s*:",
    re.I | re.S,
)
_TA_ROLE_RE = re.compile(
    r"(?:^|[\s•·\-*#:：【\[（(])(?:teaching\s+assistants?|助教|课程助教|\bTAs?\b)\s*[:：]?",
    re.I,
)
_INSTRUCTOR_ROLE_RE = re.compile(
    r"(?:^|[\s•·\-*#:：【\[（(])(?:instructors?|lecturers?|professors?|faculty|"
    r"任课教师|主讲教师|授课教师|教师简介|课程负责人|讲授人|主讲人|老师简介|关于我|about\s+me|profile)\s*[:：]?",
    re.I,
)
_PUBLISHER_NOTE_RE = re.compile(
    r"to\s+the\s+instructor|copyright\s*©|all\s+rights\s+reserved|cengage|mcgraw[- ]hill|"
    r"pearson\s+education|worth\s+publishers|macmillan|wiley|springer|elsevier|carthage\.edu",
    re.I,
)
_IGNORED_EMAIL_DOMAINS = frozenset({
    "example.com", "example.org", "example.net", "test.com", "domain.com",
    "email.com", "foo.com", "bar.com", "localhost", "github.com", "gitlab.com",
})
_IGNORED_EMAIL_LOCALS = frozenset({
    "example", "test", "xxx", "user", "username", "name", "yourname", "your_email",
    "email", "someone", "foo", "bar", "zhangsan", "lisi", "wangwu", "root", "ubuntu",
    "admin", "noreply", "no-reply", "x", "a", "b",
})
_CLI_EMAIL_CONTEXT_RE = re.compile(
    r"(?:\bssh\b|\bscp\b|\bsftp\b|\brsync\b|\bgit\s+clone\b|sylogin\.|sydata\.|\.hpc\.)",
    re.I,
)
_CODE_DATA_PAGE_RE = re.compile(
    r"(?:CREATE\s+TABLE|INSERT\s+INTO|SELECT\s+\*|FROM\s+\w+\s+WHERE|\bdef\s+\w+\(|"
    r"\bimport\s+\w+|Sno\s*[（(]学号|Sname\s*[（(]姓名)",
    re.I,
)
_RULE_CATEGORIES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "attendance",
        "考勤与课堂参与",
        re.compile(r"出勤|考勤|点名|请假|缺席|迟到|豁免|旷课|attendance|absent|absence|tardy|late\s+arrival", re.I),
    ),
    (
        "submission",
        "作业与提交规范",
        re.compile(
            r"迟交|补交|提交方式|提交要求|电子版|纸质版|双倍行距|字体|页数限制|正文不超过|签名|"
            r"发送给助教|发送至|late\s+penalty|late\s+submission|submission\s+method|double[- ]spaced",
            re.I,
        ),
    ),
    (
        "integrity",
        "学术诚信与 AI 使用",
        re.compile(
            r"抄袭|学术诚信|学术不端|独[立自]完成|参考他人|标注来源|AI\s*助手|AI\s*工具|请勿滥用|"
            r"plagiarism|academic\s+integrity|honor\s+code|cheating",
            re.I,
        ),
    ),
    (
        "project",
        "小组项目与展示",
        re.compile(
            r"组队|每组|人/组|同伴评估|互评|小组展示|小组讨论|小组报告|term\s+project|peer\s+evaluation|group\s+project",
            re.I,
        ),
    ),
    (
        "communication",
        "课程平台与沟通渠道",
        re.compile(
            r"微信群|入群密码|群昵称|扫码入群|课程群|UMU|雨课堂|Canvas\s*平台|答疑预约|提前.{0,6}发邮件|"
            r"wechat\s+group|email\s+at\s+least",
            re.I,
        ),
    ),
    (
        "materials",
        "教材与课程工具",
        re.compile(
            r"推荐教材|课程教材|参考书|教材为|软件工具|先修课程|先修要求|基础要求|"
            r"\btextbook\b|reference\s+book|prerequisite",
            re.I,
        ),
    ),
)

_HIDDEN_SLIDE_RE = re.compile(r"【第\s*\d+\s*页[^】]*隐藏页】")

_CJK_RADICAL_TRANSLATION = str.maketrans({
    "\u2ec5": "见",  # ⻅ -> 见
    "\u2ec6": "角",  # ⻆ -> 角
    "\u2ecb": "车",  # ⻋ -> 车
    "\u2ed4": "门",  # ⻔ -> 门
    "\u2ee4": "鬼",  # ⻤ -> 鬼
    "\u2ee5": "鱼",  # ⻥ -> 鱼
    "\u2ee2": "马",  # ⻢ -> 马
    "\u2ee6": "鸟",  # ⻦ -> 鸟
    "\u2ee8": "麦",  # ⻨ -> 麦
    "\u2ed3": "长",  # ⻓ -> 长
    "\u2edb": "风",  # ⻛ -> 风
    "\u2edc": "飞",  # ⻜ -> 飞
    "\u2edd": "食",  # ⻝ -> 食
    "\u2ee1": "骨",  # ⻡ -> 骨
    "\u2ee3": "骨",  # ⻣ -> 骨
    "\u2ee9": "黄",  # ⻩ -> 黄
    "\u2eeb": "齐",  # ⻫ -> 齐
    "\u2eec": "齐",  # ⻬ -> 齐
    "\u2eed": "齿",  # ⻭ -> 齿
    "\u2eef": "龙",  # ⻯ -> 龙
    "\u2ef0": "龙",  # ⻰ -> 龙
    "\u2ef3": "龟",  # ⻳ -> 龟
})

_COURSE_PROFILE_POSITIVE_RE = re.compile(
    r"(?:老师|教师|教授|任课|主讲|助教|\bTAs?\b).{0,12}(?:邮箱|邮件地址|email|e-?mail|联系|电话|手机|座机|办公室|office|答疑|是谁|叫什么)"
    r"|(?:邮箱地址|邮件地址|联系邮箱|电子邮箱|\bemail\s*address\b)"
    r"|[^\s，,。；;]{2,20}(?:的)?(?:邮箱|e-?mail)\s*(?:是什么|是啥|多少|地址|在哪|怎么联系|呢|\?+|？+|$)"
    r"|(?:上课|课程|机房|实验|这门课).{0,10}(?:教室|地点|位置|时间|在哪上|几点|几节)"
    r"|教室(?:在哪|是什么|是啥|多少|号)"
    r"|(?:答疑时间|答疑安排|办公时间|\boffice\s*hours?\b)"
    r"|(?:考核|成绩|评分|平时分|总评|期末|期中).{0,10}(?:方式|构成|占比|比例|标准|怎么算|权重|规则)"
    r"|(?:课程|课堂|考勤|出勤|请假|迟到|迟交|补交|抄袭|同伴评估|互评|微信群|课程群|教材|参考书).{0,10}(?:规则|要求|规定|政策|制度|密码|群昵称|是什么|是啥|有哪些)"
    r"|组队.{0,8}(?:规则|要求|规定|怎么|几人|人数)"
    r"|(?:课程|这门课).{0,6}(?:基础信息|基本信息|课程档案|课程信息|大纲信息|概况|简介)"
    r"|(?:谁教|谁讲|任课老师|主讲老师|助教是谁|助教邮箱|老师邮箱|教师邮箱)",
    re.I,
)
_COURSE_PROFILE_NEGATIVE_RE = re.compile(
    r"(?:邮箱|邮件).{0,16}(?:设置|配置|填的|填了|登录|账号|密码|授权|收件箱|发件箱|发一封|写一封|同步|未读|最新|最近|有没有|说了什么|内容|通知)"
    r"|(?:我的|本人|自己|交大)\s*邮箱"
    r"|(?:收件箱|发件箱|草稿箱|发邮件|写邮件|回邮件|读邮件|查邮件|找邮件|看邮件|翻邮件)"
    r"|(?:发一封|写一封|回一封|发给|发送给).{0,16}(?:邮件|email|e-?mail)"
    r"|(?:收到的|收到一封|收到|发来的|发来|发的|发过|未读|那封|这封|一封|邮件正文|附件|提醒邮件).{0,16}(?:邮件|email|e-?mail)?"
    r"|邮箱(?:里|中|内|有|有没有)"
    r"|(?:最近|最新|今天|昨天|本周|上周).{0,8}(?:邮箱|邮件|email|e-?mail)"
    r"|(?:总结|概括|整理).{0,12}(?:邮件|邮箱|email|e-?mail)"
    r"|(?:看看|查一下|检查|搜一下).{0,14}(?:老师的|助教的|教授的)?邮件(?!地址)"
    r"|(?:图书馆|研讨室|研讨空间|会议室|学生中心|自习室|座位).{0,16}(?:预约|空位|在哪|教室|房间)"
    r"|(?:考不考|会不会考|必考|不考|考点|考试重点|考核范围|考试范围|复习计划|备考计划|学习计划)"
    r"|(?:在线搜索|联网搜索|网上搜|web\s+search|online\s+search)",
    re.I,
)


def course_profile_question(text: object) -> bool:
    """判断用户是否在查询课程基础信息（邮箱/教室/考核/规则等），不误拦截邮箱配置或邮件搜索。"""
    if not isinstance(text, str):
        return False
    clean = text.strip()
    if not clean or len(clean) > 400:
        return False
    if _COURSE_PROFILE_NEGATIVE_RE.search(clean):
        return False
    if re.search(r"邮箱|邮件|email|e-mail", clean, re.I):
        # 仅当看起来在问某门课/老师/助教的邮箱，而不是操作或查询收件箱时触发。
        if re.search(r"收到的|发来的|那封|这封|一封|邮件正文|附件|提醒邮件|新消息|通知", clean):
            return False
    return bool(_COURSE_PROFILE_POSITIVE_RE.search(clean))


def course_profile_section(text: object) -> str:
    """当问题只针对单一基础信息维度时收敛返回段，保持预检索上下文紧凑完整。"""
    if not isinstance(text, str):
        return "all"
    hits = []
    if re.search(r"邮箱|邮件地址|email|e-mail|老师|教师|教授|助教|\bTAs?\b|联系|电话|办公室|答疑|office\s*hours?", text, re.I):
        hits.append("contacts")
    if re.search(r"教室|地点|位置|上课时间|授课时间|机房|几点|几节|classroom|location|venue", text, re.I):
        hits.append("schedule")
    if re.search(r"考核|成绩|评分|平时分|总评|占比|比例|权重|闭卷|开卷|grading|evaluation", text, re.I):
        hits.append("grading")
    if re.search(r"规则|要求|规定|政策|制度|考勤|出勤|请假|迟到|迟交|补交|抄袭|微信群|课程群|密码|教材|参考书|同伴评估|互评|组队", text, re.I):
        hits.append("rules")
    return hits[0] if len(hits) == 1 else "all"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _normalize_text(value: str) -> str:
    """规范化 PDF 康熙部首、部首扩展与私有区项目符号，保证中英文检索稳定。"""
    text = unicodedata.normalize("NFKC", str(value or "")).translate(_CJK_RADICAL_TRANSLATION)
    return re.sub(r"[\uf000-\uf8ff]", " ", text)


def _clean_line(value: str, limit: int = 240) -> str:
    text = _normalize_text(value)
    text = re.sub(r"\s+", " ", text).strip(" •·▪■▶◆◇○●\t\r\n-*|")
    text = text.replace("**", "")
    text = re.sub(r"^\*+|\*+$", "", text).strip()
    text = re.sub(r"(?:/Users|/home)/[^\s]+", "[已隐藏]", text)
    text = re.sub(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s]+", "[已隐藏]", text)
    return text[:limit] + ("…" if len(text) > limit else "")


def _is_ignored_email(email: str, line: str, page_text: str, *, in_speaker_notes: bool = False) -> bool:
    lowered = email.casefold()
    if "@" not in lowered:
        return True
    local, domain = lowered.split("@", 1)
    if domain in _IGNORED_EMAIL_DOMAINS or local in _IGNORED_EMAIL_LOCALS:
        return True
    if domain.endswith((".example", ".invalid", ".local", ".test")):
        return True
    if _CLI_EMAIL_CONTEXT_RE.search(line) or domain.endswith(".hpc.sjtu.edu.cn"):
        return True
    if in_speaker_notes and _PUBLISHER_NOTE_RE.search(page_text):
        return True
    if _PUBLISHER_NOTE_RE.search(line):
        return True
    if _CODE_DATA_PAGE_RE.search(page_text) and not (
        _INSTRUCTOR_ROLE_RE.search(page_text) or _TA_ROLE_RE.search(page_text) or "sjtu.edu.cn" in domain
    ):
        return True
    return False


def _is_logistics_candidate(title: str, relative_path: str) -> bool:
    combined = f"{relative_path} {title}"
    if _REFERENCE_BOOK_RE.search(combined) and not re.search(r"intro|导论|绪论|课程介绍|大纲|syllabus", title, re.I):
        return False
    return bool(_LOGISTICS_FILENAME_RE.search(combined))


def _is_reference_book(title: str, relative_path: str) -> bool:
    combined = f"{relative_path} {title}"
    return bool(_REFERENCE_BOOK_RE.search(combined)) and not bool(
        re.search(r"课程介绍|课程说明|教学大纲|syllabus|intro", title, re.I)
    )


def _strip_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = re.match(r"^---\r?\n([\s\S]*?)\r?\n---\r?\n", text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, raw_val = line.split(":", 1)
            meta[key.strip()] = raw_val.strip().strip('"')
    return meta, text[match.end():]


def _extract_raw_section_from_page_md(text: str) -> str:
    _, body = _strip_frontmatter(text)
    marker = "## 原始提取"
    if marker in body:
        after = body.split(marker, 1)[1]
        for stop in ("\n## 逐页知识解读", "\n## 页面主题", "\n## 知识点", "\n## AI 解读"):
            if stop in after:
                after = after.split(stop, 1)[0]
                break
        return after.strip()
    return body.strip()


def _split_md_pages(text: str) -> list[tuple[int | None, str]]:
    _, body = _strip_frontmatter(text)
    parts = re.split(r"(?m)^(?:#{1,3}\s*第\s*(\d{1,5})\s*页\s*|【第\s*(\d{1,5})\s*页\s*(?:/\s*共\s*\d+\s*页)?】)", body)
    if len(parts) <= 1:
        return [(None, body)]
    pages: list[tuple[int | None, str]] = []
    if parts[0].strip():
        pages.append((None, parts[0].strip()))
    idx = 1
    while idx + 2 < len(parts):
        page_num = int(parts[idx] or parts[idx + 1])
        chunk = parts[idx + 2].strip()
        if chunk:
            pages.append((page_num, chunk))
        idx += 3
    return pages


def _extract_name_from_lines(lines: list[str], email: str = "") -> str:
    """从联系人块上下文提取规范人名，过滤标签词、章节名与无意义片段。"""
    noise = re.compile(
        r"^(?:instructor|lecturer|professor|teaching\s+assistant|ta|email|e-?mail|phone|tel|"
        r"address|office|office\s+hours?|profile|about\s+me|关于我|任课教师|主讲教师|授课教师|"
        r"教师简介|课程负责人|助教|邮箱|电话|办公室|办公地点|答疑时间|答疑|教育背景|工作经历|"
        r"研究兴趣|领域|方法|院校|微信群|课程群|优化库|上海交通大学|安泰经济与管理学院|安泰经管学院|"
        r"管理科学系|信息技术与创新系|university|school|college|department|faculty|contact|contacts|"
        r"marketing\s+research|optimization|management\s+accounting|数据结构|数据库|课程信息|"
        r"线性表|树的概念|二叉树|图论|排序|查找|栈与队列|递归|数组|链表|哈希表|索引|事务|并发控制|关系代数|范式|"
        r"学生|同学|老师|教师|教授|人员|员工|用户|客户|部门|商品|订单|课程|成绩|选课|学校|学院|"
        r"目录|引言|小结|总结|复习|习题|练习|思考题|案例分析|课程介绍|课程情况介绍|课程安排|教学计划|考核方式|成绩构成|学术诚信|"
        r"纵横交错|知行合一|page\s*\.?\s*\d+|单击此处编辑.*|第[0-9一二三四五六七八九十百]+[章节讲课].*|希望|欢迎|期待|感谢|谢谢|导论|绪论|概述|简介|说明)$",
        re.I,
    )
    # 第一轮：优先识别全块中带明确标签的姓名（例如 PPT 标题“教师简介：魏煊”在文本末尾）
    for raw in lines:
        line = _clean_line(raw, 120)
        if not line:
            continue
        explicit = re.search(
            r"(?:教师简介|任课教师|主讲教师|授课教师|课程负责人|主讲人|任课老师|助教)\s*[:：]\s*([^\n|｜；;]{2,50})",
            line,
            re.I,
        )
        if explicit:
            val = _clean_line(re.sub(_EMAIL_RE, "", explicit.group(1)), 60)
            val = re.split(r"[，,]|邮箱|email|office|办公室|博士|硕士|教授|副教授|助理教授|学院", val, maxsplit=1, flags=re.I)[0].strip(" :：()（）")
            if 2 <= len(val) <= 48 and not noise.match(val):
                return val

    # 第二轮：优先识别 “姓名 | 院系/头衔” 经典封面格式（兼容 PDF 中汉字间带空格的“安 泰 经 济 与 管 理 学 院”）
    for raw in lines:
        line = _clean_line(raw, 120)
        if "|" in line or "｜" in line:
            left, right = re.split(r"[|｜]", line, maxsplit=1)
            left_clean = _EMAIL_RE.sub("", left).strip(" :：,，•·|-")
            right_compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", right)
            if (
                left_clean
                and not noise.match(left_clean)
                and re.search(r"学院|大学|系|中心|研究院|研究所|教授|副教授|助理教授|博士|老师|ACEM|SJTU|School|University|Department", right_compact, re.I)
                and re.search(
                    r"^(?:[\u4e00-\u9fff]{2,4}(?:\s*[（(][A-Za-z .]{2,24}[）)])?|[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}(?:\s*[（(][A-Za-z]{2,16}[）)])?(?:\s*[\u4e00-\u9fff]{2,4})?)$",
                    left_clean,
                )
            ):
                return left_clean[:60]

    email_idx = next((i for i, raw in enumerate(lines) if email and email in raw), -1)
    candidates: list[tuple[int, bool, int, str]] = []
    for idx, raw in enumerate(lines):
        line = _clean_line(raw, 120)
        if not line or re.search(r"微信群|答疑|预约|如有任何问题|随时联系|上课|教室", line):
            continue
        cleaned = _EMAIL_RE.sub("", line)
        cleaned = re.sub(r"(?:email|e-?mail|邮箱|电话|phone|tel|office|办公室|address|地址)\s*[:：]?.*", "", cleaned, flags=re.I).strip(" :：,，•·|-｜")
        if not cleaned or noise.match(cleaned):
            continue
        cleaned_compact = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", cleaned)
        first_part = re.split(r"[，,；;|｜]|(?:管理科学|上海交通|安泰|博士|硕士|研究生|助理教授|副教授|教授|学院|系)", cleaned_compact, maxsplit=1)[0].strip(" :：•·|-｜")
        if not first_part or noise.match(first_part):
            continue
        # 若原行是英文名（含空格），保留原空格版本
        raw_first = re.split(r"[，,；;|｜]|(?:管理科学|上海交通|安泰|博士|硕士|研究生|助理教授|副教授|教授|学院|系)", cleaned, maxsplit=1)[0].strip(" :：•·|-｜")
        candidate_val = raw_first if re.search(r"[A-Za-z]", raw_first) and not re.search(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", raw_first) else first_part
        if not candidate_val or noise.match(candidate_val):
            continue
        dist = abs(idx - email_idx) if email_idx >= 0 else idx
        if re.search(r"^(?:[\u4e00-\u9fff]{2,4}(?:\s*[（(][A-Za-z .]{2,24}[）)])?|[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}(?:\s*[（(][A-Za-z]{2,16}[）)])?(?:\s*[\u4e00-\u9fff]{2,4})?)$", candidate_val):
            candidates.append((dist, not bool(re.search(r"[\u4e00-\u9fff]", candidate_val)), len(candidate_val), candidate_val))
        elif email and email in raw and 2 <= len(candidate_val) <= 36 and not re.search(r"\d{3,}", candidate_val):
            candidates.append((0, not bool(re.search(r"[\u4e00-\u9fff]", candidate_val)), len(candidate_val), candidate_val))
    if candidates:
        candidates.sort(key=lambda item: (item[0] > 3, item[1], item[0], item[2]))
        return candidates[0][3][:60]
    return ""


def _split_contact_blocks(lines: list[str], default_role: str) -> list[tuple[str, list[str]]]:
    """将同一页中的教师块与助教块分开，避免串角色；保留末尾标题归属当前块。"""
    blocks: list[tuple[str, list[str]]] = []
    current_role = default_role
    current_lines: list[str] = []
    for idx, line in enumerate(lines):
        stripped = _clean_line(line, 240)
        if not stripped:
            continue
        remaining_has_email = any(_EMAIL_RE.search(ln) for ln in lines[idx + 1:])
        if _TA_ROLE_RE.search(stripped):
            if current_lines and (remaining_has_email or _EMAIL_RE.search(stripped) or current_role != "ta"):
                blocks.append((current_role, current_lines))
                current_role = "ta"
                current_lines = [stripped]
            else:
                current_role = "ta"
                current_lines.append(stripped)
            continue
        if _INSTRUCTOR_ROLE_RE.search(stripped):
            # 若“教师简介：魏煊”位于本页末尾（后面已无邮箱），应归属同一教师块而非另起空块
            if current_lines and (remaining_has_email or _EMAIL_RE.search(stripped) or current_role == "ta"):
                blocks.append((current_role, current_lines))
                current_role = "instructor"
                current_lines = [stripped]
            else:
                current_role = "instructor"
                current_lines.append(stripped)
            continue
        current_lines.append(stripped)
    if current_lines:
        blocks.append((current_role, current_lines))
    return blocks


def _extract_contacts_from_page(
    text: str,
    *,
    source: str,
    source_kind: str,
    page: int | None,
    document_id: str,
    is_cover: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """从单页/单段正文提取联系人与答疑时间。"""
    text = _normalize_text(text)
    if _HIDDEN_SLIDE_RE.search(text[:160]):
        return [], []
    if _PAPER_OR_CASE_PAGE_RE.search(text) or _NON_COURSE_CONTACT_FILE_RE.search(source):
        return [], []
    contacts: list[dict[str, Any]] = []
    office_hours_items: list[dict[str, Any]] = []
    speaker_split = re.split(r"\[演讲者备注\]", text, maxsplit=1)
    main_text = speaker_split[0]
    notes_text = speaker_split[1] if len(speaker_split) > 1 else ""

    for chunk, in_notes in ((main_text, False), (notes_text, True)):
        if not chunk.strip():
            continue
        if in_notes and _PUBLISHER_NOTE_RE.search(chunk):
            continue
        if _PUBLISHER_NOTE_RE.search(chunk[:400]):
            continue
        lines = [ln for ln in chunk.splitlines() if ln.strip()]
        default_role = "instructor" if is_cover or _INSTRUCTOR_ROLE_RE.search(chunk) else "unknown"
        if _TA_ROLE_RE.search(chunk) and not _INSTRUCTOR_ROLE_RE.search(chunk):
            default_role = "ta"
        blocks = _split_contact_blocks(lines, default_role)
        for role, block_lines in blocks:
            block_text = "\n".join(block_lines)
            emails_in_block: list[tuple[int, str]] = []
            for idx, ln in enumerate(block_lines):
                for m in _EMAIL_RE.finditer(ln):
                    addr = m.group(1)
                    if not _is_ignored_email(addr, ln, chunk, in_speaker_notes=in_notes):
                        emails_in_block.append((idx, addr))
            phones = [_clean_line(m.group(1), 32) for m in _PHONE_RE.finditer(block_text)]
            offices = []
            for m in _OFFICE_RE.finditer(block_text):
                raw_office = m.group(1) or m.group(2) or ""
                val = _clean_line(raw_office, 100)
                if val and not re.match(r"^(?:hours?|时间)\b", val, re.I) and len(val) >= 2:
                    offices.append(val)
            # 也支持独立行标签：“办公室”下一行紧跟“安泰楼 1812”
            for idx, ln in enumerate(block_lines[:-1]):
                if re.fullmatch(r"(?:办公室|办公地点|办公地址|office)", ln, re.I):
                    nxt = _clean_line(block_lines[idx + 1], 100)
                    if nxt and not _EMAIL_RE.search(nxt) and len(nxt) >= 2:
                        offices.append(nxt)
            oh_values: list[str] = []
            for idx, ln in enumerate(block_lines):
                m = _OFFICE_HOURS_RE.search(ln)
                if m:
                    val = _clean_line(m.group(1), 140)
                    if val and len(val) >= 2 and not re.fullmatch(r"安排|说明", val):
                        oh_values.append(val)
                    elif idx + 1 < len(block_lines):
                        nxt = _clean_line(block_lines[idx + 1], 140)
                        if nxt:
                            oh_values.append(nxt)
                elif re.search(r"提前.{0,8}发邮件|email\s+at\s+least\s+\d+\s+days?\s+before", ln, re.I):
                    oh_values.append(_clean_line(ln, 140))

            if emails_in_block:
                # 若同一助教块内有多行分别含不同邮箱（如两位助教各占一行），逐行拆出独立联系人
                unique_line_indices = {idx for idx, _ in emails_in_block}
                if role == "ta" and len(unique_line_indices) > 1:
                    for idx, addr in emails_in_block:
                        ln = block_lines[idx]
                        name = _extract_name_from_lines([ln], email=addr)
                        contacts.append({
                            "role": "ta",
                            "name": name,
                            "emails": [addr],
                            "phones": [],
                            "office": "",
                            "office_hours": "",
                            "evidence": [{
                                "source": source,
                                "source_kind": source_kind,
                                "page": page,
                                "document_id": document_id,
                                "excerpt": _clean_line(ln, 200),
                            }],
                        })
                else:
                    uniq_emails = list(dict.fromkeys(addr for _, addr in emails_in_block))
                    name = _extract_name_from_lines(block_lines, email=uniq_emails[0])
                    effective_role = role
                    if effective_role == "unknown":
                        if re.search(r"助教|\bTA\b|teaching\s+assistant", block_text, re.I):
                            effective_role = "ta"
                        elif is_cover or offices or oh_values or phones:
                            effective_role = "instructor"
                    office_val = offices[0] if offices else ""
                    if office_val and name and office_val.endswith(name) and len(office_val) > len(name) + 2:
                        office_val = office_val[:-len(name)].strip(" ,，|｜:-")
                    contacts.append({
                        "role": effective_role,
                        "name": name,
                        "emails": uniq_emails,
                        "phones": list(dict.fromkeys(phones))[:2],
                        "office": office_val,
                        "office_hours": "；".join(dict.fromkeys(oh_values))[:200],
                        "evidence": [{
                            "source": source,
                            "source_kind": source_kind,
                            "page": page,
                            "document_id": document_id,
                            "excerpt": _clean_line(" | ".join(block_lines[:6]), 220),
                        }],
                    })
            elif oh_values:
                office_hours_items.append({
                    "kind": "office_hours",
                    "summary": "答疑时间：" + "；".join(dict.fromkeys(oh_values))[:180],
                    "classroom": "",
                    "evidence": [{
                        "source": source,
                        "source_kind": source_kind,
                        "page": page,
                        "document_id": document_id,
                        "excerpt": _clean_line(" | ".join(oh_values[:3]), 200),
                    }],
                })
            elif role in ("instructor", "ta"):
                # 无邮箱但明确出现老师/助教姓名的摘要/公告也保留名字线索
                name = _extract_name_from_lines(block_lines)
                if name and (offices or phones or re.search(r"主讲|任课|教师简介|课程负责人|助教为|老师主讲", block_text)):
                    contacts.append({
                        "role": role,
                        "name": name,
                        "emails": [],
                        "phones": list(dict.fromkeys(phones))[:2],
                        "office": offices[0] if offices else "",
                        "office_hours": "；".join(dict.fromkeys(oh_values))[:200],
                        "evidence": [{
                            "source": source,
                            "source_kind": source_kind,
                            "page": page,
                            "document_id": document_id,
                            "excerpt": _clean_line(" | ".join(block_lines[:4]), 200),
                        }],
                    })
    # 从中文摘要常见句式提取无邮箱的教师/助教姓名（如“课程由史正煜老师主讲，助教为任雯琦”）
    for m in re.finditer(r"(?:课程由|本课程由|主讲教师为|欢迎来到)\s*(?:上海交通大学)?\s*([\u4e00-\u9fff]{2,4})(?:\s*[（(][A-Za-z ,.]{2,30}[）)])?\s*老师(?:主讲|讲授|的)", main_text):
        contacts.append({
            "role": "instructor",
            "name": m.group(1),
            "emails": [],
            "phones": [],
            "office": "",
            "office_hours": "",
            "evidence": [{
                "source": source,
                "source_kind": source_kind,
                "page": page,
                "document_id": document_id,
                "excerpt": _clean_line(m.group(0), 180),
            }],
        })
    for m in re.finditer(r"助教(?:为|是|：|:)\s*([\u4e00-\u9fff]{2,4})", main_text):
        contacts.append({
            "role": "ta",
            "name": m.group(1),
            "emails": [],
            "phones": [],
            "office": "",
            "office_hours": "",
            "evidence": [{
                "source": source,
                "source_kind": source_kind,
                "page": page,
                "document_id": document_id,
                "excerpt": _clean_line(m.group(0), 180),
            }],
        })
    return contacts, office_hours_items


def _extract_schedule_from_page(
    text: str,
    *,
    source: str,
    source_kind: str,
    page: int | None,
    document_id: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    main_text = _normalize_text(re.split(r"\[演讲者备注\]", text, maxsplit=1)[0])
    if _HIDDEN_SLIDE_RE.search(main_text[:160]) or _PUBLISHER_NOTE_RE.search(main_text[:400]):
        return []
    # 纯教师简介/办公室页不包含上课教室（避免把教师办公室“安泰楼 1812”误作上课教室）
    if re.search(r"办公室|办公地点|about\s+me|教师简介|profile", main_text, re.I) and not re.search(
        r"上课|教室|时间\s*[&与和/]\s*地点|机房|周[一二三四五六日天]\s*\d+-\d+节", main_text
    ):
        return []
    lines = [_clean_line(ln, 200) for ln in main_text.splitlines() if ln.strip()]
    for idx, ln in enumerate(lines):
        if idx > 0 and re.fullmatch(r"(?:办公室|办公地点|办公地址|office)", lines[idx - 1], re.I):
            continue
        if re.search(r"办公室|办公地点|办公地址|Room\s+[A-Z]?\d+|Antai\s+Building|ACEM", ln, re.I) and not re.search(r"教室|上课|机房|周[一二三四五六日天]|节", ln):
            continue
        if re.search(r"教室\s*vs\s*办公室|127\.0\.0\.1|localhost|IP:端口", ln, re.I):
            continue
        room_match = _CLASSROOM_BUILDING_RE.search(ln)
        sched_match = _SCHEDULE_LINE_RE.search(ln)
        time_slot = re.search(r"(?:1-\d+周|第?\d+-\d+周|每周[一二三四五六日天]|周[一二三四五六日天]\s*\d+-\d+节)", ln)
        if not (room_match or sched_match or (time_slot and re.search(r"教室|地点|上院|中院|下院|楼|馆|机房|线上|腾讯会议", ln))):
            continue
        summary = ln
        if sched_match and not room_match:
            extra = []
            for follow in lines[idx + 1: idx + 3]:
                if _CLASSROOM_BUILDING_RE.search(follow) or re.search(r"周[一二三四五六日天]|上午|下午|晚上|\d+-\d+节", follow):
                    extra.append(follow)
                    if not room_match:
                        room_match = _CLASSROOM_BUILDING_RE.search(follow)
                else:
                    break
            if extra:
                summary = _clean_line(ln + "；" + "；".join(extra), 220)
        if not room_match and not re.search(r"周[一二三四五六日天]|上午|下午|晚上|\d+-\d+节|机房|教室|地点|线上", summary):
            continue
        if not room_match and not re.search(r"教室|地点|机房|节|上午|下午|晚上|线上|腾讯会议", summary):
            continue
        kind = "lab" if re.search(r"机房|实验|lab", summary, re.I) else "lecture"
        items.append({
            "kind": kind,
            "summary": summary,
            "classroom": room_match.group(0).strip() if room_match else "",
            "evidence": [{
                "source": source,
                "source_kind": source_kind,
                "page": page,
                "document_id": document_id,
                "excerpt": summary[:200],
            }],
        })
    return items


def _extract_grading_from_page(
    text: str,
    *,
    source: str,
    source_kind: str,
    page: int | None,
    document_id: str,
) -> list[dict[str, Any]]:
    main_text = _normalize_text(re.split(r"\[演讲者备注\]", text, maxsplit=1)[0])
    if _HIDDEN_SLIDE_RE.search(main_text[:160]) or _PUBLISHER_NOTE_RE.search(main_text[:400]):
        return []
    if not _GRADING_SIGNAL_RE.search(main_text):
        return []
    lines = [_clean_line(ln, 240) for ln in main_text.splitlines() if ln.strip()]
    matched_lines: list[str] = []
    # 检测是否为专门的考核/评分页（含页首或页尾标题如“成绩”“课程考核”）
    header_text = " ".join(lines[:4] + lines[-2:])
    is_grading_slide = bool(
        re.search(r"课程考核|考核方式|成绩构成|评分标准|^成绩$|成绩$|grading|term\s+project\s+rating|peer\s+evaluation", header_text, re.I)
    )
    i = 0
    while i < len(lines):
        ln = lines[i]
        if is_grading_slide and re.fullmatch(r"\d{1,3}(?:\.\d+)?%", ln) and i + 1 < len(lines):
            combined = f"{lines[i + 1]} {ln}"
            matched_lines.append(combined)
            i += 2
            continue
        if _GRADING_QUANT_RE.search(ln) and (
            is_grading_slide
            or re.search(
                r"考核|成绩|评分|平时|出勤|考勤|点名|参与|作业|测验|实验|期中|期末|考试|项目|展示|报告|互评|同伴|"
                r"attendance|participation|assignment|quiz|midterm|final|exam|project|presentation|report|evaluation|score",
                ln,
                re.I,
            )
        ):
            if not re.search(
                r"利润率|毛利率|增长率|通货膨胀|失业率|利率|准确率|召回率|置信区间|显著性|GDP|CPI|ROI|游客评分|et\s+al\.|"
                r"Indicator\s+A\s+B|0\.975\s+1\.15|Suppose\s+your\s+efforts",
                ln,
                re.I,
            ):
                matched_lines.append(ln)
        i += 1
    if not matched_lines:
        return []
    components = list(dict.fromkeys(matched_lines))[:10]
    summary = "；".join(components)[:360]
    return [{
        "summary": summary,
        "components": components,
        "evidence": [{
            "source": source,
            "source_kind": source_kind,
            "page": page,
            "document_id": document_id,
            "excerpt": summary[:220],
        }],
    }]


def _extract_rules_from_page(
    text: str,
    *,
    source: str,
    source_kind: str,
    page: int | None,
    document_id: str,
) -> list[dict[str, Any]]:
    main_text = _normalize_text(re.split(r"\[演讲者备注\]", text, maxsplit=1)[0])
    if (
        _HIDDEN_SLIDE_RE.search(main_text[:160])
        or _PUBLISHER_NOTE_RE.search(main_text[:400])
        or re.search(r"TO\s+THE\s+INSTRUCTOR|instructor\s+resources|This\s+presentation\s+has\s+lots\s+of\s+data", main_text, re.I)
    ):
        return []
    lines = [_clean_line(ln, 240) for ln in main_text.splitlines() if ln.strip()]
    results: list[dict[str, Any]] = []
    # 先合并孤立标签行（如“教材”后紧跟书名）
    merged_lines: list[str] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if re.fullmatch(r"(?:教材|参考书|课程教材|推荐教材|课程群|COURSE\s+GROUP)", ln, re.I) and i + 1 < len(lines):
            merged_lines.append(f"{ln}：{lines[i + 1]}")
            i += 2
            continue
        merged_lines.append(ln)
        i += 1

    for ln in merged_lines:
        if len(ln) < 6:
            continue
        # 跳过纯章节标题、纯编号或纯小标题
        if re.match(r"^(?:第\s*\d+\s*页|【第\s*\d+|0\.\d+\s|1\.\d+\s|page\s*\.?\s*\d+)", ln, re.I):
            continue
        if re.fullmatch(r"(?:学术诚信与抄袭|课程群|COURSE\s+GROUP[:：]?\s*课程群|Behavior\s+and\s+academic\s+integrity|课程群二维码)", ln, re.I):
            continue
        if ln.endswith(")") and "(" not in ln and len(ln) < 12:
            continue
        # 跳过讲义学科例句、课堂判断表格、SQL 语法与示例应用列表
        if re.search(
            r"不是\s*DBMS|等同于\s*DBMS|快速判断|数据冗余|数据不一致|并发控制|"
            r"\|\s*是\s*/\s*不是|\|\s*通常不算\s*\||分散在四个地方|辅导员的\s*Excel|班长的微信群统计|"
            r"(?<![A-Za-z])(?:GROUP\s+BY|ORDER\s+BY|SELECT\s+\*|CREATE\s+TABLE)(?![A-Za-z])|"
            r"小红书文案|投资分析助手|职业规划答疑|名义小组技术|易错点\s*\d+",
            ln,
            re.I,
        ):
            continue
        for cat_id, cat_label, pattern in _RULE_CATEGORIES:
            if not pattern.search(ln):
                continue
            # 规则行需具备实质约束/渠道/教材信息，而非仅出现一个孤立关键词
            if cat_id == "materials" and not re.search(r"《|》|版|出版社|author|edition|Python|Gurobi|MATLAB|SPSS|Stata|R\b|先修|基础", ln, re.I):
                continue
            if cat_id == "communication" and not re.search(r"密码|昵称|扫码|群|UMU|Canvas|雨课堂|邮件|联系|预约|平台|链接|https?://", ln, re.I):
                continue
            if cat_id == "project" and not re.search(r"\d|人|组|周|分|展示|报告|互评|同伴|评估|提交|选[题报]", ln, re.I):
                continue
            if cat_id == "attendance" and not re.search(r"%|分|次|通知|请假|豁免|缺席|迟到|点名|质量|参与|出勤", ln, re.I):
                continue
            results.append({
                "category": cat_id,
                "category_label": cat_label,
                "summary": ln,
                "evidence": [{
                    "source": source,
                    "source_kind": source_kind,
                    "page": page,
                    "document_id": document_id,
                    "excerpt": ln[:200],
                }],
            })
            break
    return results


def _extract_course_info_from_page(text: str, info: dict[str, Any]) -> None:
    main_text = _normalize_text(re.split(r"\[演讲者备注\]", text, maxsplit=1)[0])
    if _HIDDEN_SLIDE_RE.search(main_text[:160]):
        return
    flat = re.sub(r"\s+", " ", main_text)
    if not info.get("course_code"):
        m = re.search(r"(?:课程代码|Course\s*Code)\s*[（(]?[^）)\n]{0,20}[）)]?\s*[:：|]?\s*([A-Z]{2,6}\d{3,5}[A-Z]?)", flat, re.I)
        if not m:
            m = re.search(r"\b([A-Z]{3,5}\d{4}[A-Z]?)\b", flat[:300])
        if m:
            info["course_code"] = m.group(1).upper()
    if not info.get("credits"):
        m = re.search(r"(?:学分|\bCredits?\b)\s*[（(]?[^）)\n]{0,20}[）)]?\s*[:：|]\s*(\d(?:\.\d)?)\b", flat, re.I)
        if m:
            info["credits"] = m.group(1)
    if not info.get("credit_hours"):
        m = re.search(r"(?:学时|\bCredit\s*Hours?\b)\s*[（(]?[^）)\n]{0,20}[）)]?\s*[:：|]\s*(\d{1,3})\b", flat, re.I)
        if m:
            info["credit_hours"] = m.group(1)
    if not info.get("school"):
        m = re.search(r"(?:开课院系|\bSchool\b)\s*[（(]?[^）)\n]{0,20}[）)]?\s*[:：|]\s*([\u4e00-\u9fff]{3,20}(?:学院|系))", flat, re.I)
        if m:
            info["school"] = m.group(1)
    if not info.get("prerequisites"):
        for ln in main_text.splitlines():
            m = re.search(r"(?:先修课程|\bPrerequisites?\b)\s*[（(]?[^）)\n]{0,20}[）)]?\s*[:：|]\s*([^\n|；;]{2,60})", ln, re.I)
            if m:
                val = _clean_line(m.group(1), 60)
                if val and not re.match(r"^(?:后续课程|post|none|无)$", val, re.I):
                    info["prerequisites"] = val
                    break


def _merge_contacts(raw_contacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_email: dict[str, dict[str, Any]] = {}
    name_only: list[dict[str, Any]] = []
    role_rank = {"instructor": 0, "ta": 1, "course": 2, "unknown": 3}

    def merge_into(dst: dict[str, Any], src: dict[str, Any]) -> None:
        if role_rank.get(src["role"], 3) < role_rank.get(dst["role"], 3):
            dst["role"] = src["role"]
        if src.get("name") and (
            not dst.get("name")
            or (len(src["name"]) > len(dst["name"]) and dst["name"] in src["name"])
            or (bool(re.search(r"[\u4e00-\u9fff]", src["name"])) and not re.search(r"[\u4e00-\u9fff]", dst["name"]))
        ):
            dst["name"] = src["name"]
        for addr in src.get("emails", []):
            if addr not in dst["emails"]:
                dst["emails"].append(addr)
        for phone in src.get("phones", []):
            if phone not in dst["phones"]:
                dst["phones"].append(phone)
        if src.get("office") and not dst.get("office"):
            dst["office"] = src["office"]
        if src.get("office_hours"):
            if not dst.get("office_hours"):
                dst["office_hours"] = src["office_hours"]
            elif src["office_hours"] not in dst["office_hours"]:
                dst["office_hours"] = (dst["office_hours"] + "；" + src["office_hours"])[:220]
        existing_ev = {(e.get("source"), e.get("page")) for e in dst["evidence"]}
        for ev in src.get("evidence", []):
            key = (ev.get("source"), ev.get("page"))
            if key not in existing_ev and len(dst["evidence"]) < 5:
                dst["evidence"].append(ev)
                existing_ev.add(key)

    for item in raw_contacts:
        emails = item.get("emails") or []
        if emails:
            primary = emails[0].casefold()
            if primary in by_email:
                merge_into(by_email[primary], item)
            else:
                by_email[primary] = {
                    "role": item["role"],
                    "name": item.get("name", ""),
                    "emails": list(dict.fromkeys(emails)),
                    "phones": list(dict.fromkeys(item.get("phones", []))),
                    "office": item.get("office", ""),
                    "office_hours": item.get("office_hours", ""),
                    "evidence": list(item.get("evidence", []))[:5],
                }
        else:
            name_only.append(item)

    # 将仅有姓名的线索合并进已有邮箱联系人（避免同一老师重复两条）
    remaining_name_only: list[dict[str, Any]] = []
    for item in name_only:
        nm = item.get("name", "").strip()
        if not nm:
            continue
        matched = False
        for existing in by_email.values():
            ex_name = existing.get("name", "")
            if ex_name and (nm in ex_name or ex_name in nm):
                merge_into(existing, item)
                matched = True
                break
        if not matched:
            existing_no = next(
                (row for row in remaining_name_only if row["role"] == item["role"] and (nm in row["name"] or row["name"] in nm)),
                None,
            )
            if existing_no is not None:
                merge_into(existing_no, item)
            else:
                remaining_name_only.append({
                    "role": item["role"],
                    "name": nm,
                    "emails": [],
                    "phones": list(dict.fromkeys(item.get("phones", []))),
                    "office": item.get("office", ""),
                    "office_hours": item.get("office_hours", ""),
                    "evidence": list(item.get("evidence", []))[:3],
                })

    merged = list(by_email.values()) + remaining_name_only
    merged.sort(key=lambda row: (role_rank.get(row["role"], 3), not bool(row["emails"]), row.get("name", "")))
    return merged[:16]


def _dedupe_items(items: list[dict[str, Any]], key_fn: Callable[[dict[str, Any]], str], limit: int) -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for item in items:
        key = re.sub(r"[\s，,。；;：:（）()\[\]【】]+", "", key_fn(item)).casefold()
        if not key:
            continue
        if key in seen:
            existing_ev = {(e.get("source"), e.get("page")) for e in seen[key]["evidence"]}
            for ev in item.get("evidence", []):
                ev_key = (ev.get("source"), ev.get("page"))
                if ev_key not in existing_ev and len(seen[key]["evidence"]) < 4:
                    seen[key]["evidence"].append(ev)
                    existing_ev.add(ev_key)
            continue
        seen[key] = item
        order.append(key)
        if len(order) >= limit:
            break
    return [seen[k] for k in order]


def _format_evidence_ref(ev: dict[str, Any]) -> str:
    src = str(ev.get("source") or "课程资料")
    page = ev.get("page")
    if type(page) is int and page > 0:
        return f"{src} p.{page}"
    return src


def render_profile_markdown(profile: dict[str, Any]) -> str:
    """将结构化课程档案渲染为简洁可读的 Markdown 页面。"""
    course = profile.get("course") or "未命名课程"
    term = profile.get("term") or ""
    code = profile.get("course_code") or (profile.get("course_info") or {}).get("course_code") or ""
    header_meta = " · ".join(part for part in (term, code) if part)
    lines = [
        f"# {course} · 课程基础信息",
        "",
        f"> {header_meta}" if header_meta else "> 课程基础信息档案",
        "",
    ]
    contacts = profile.get("contacts") or []
    lines.append("## 任课教师与助教")
    if contacts:
        role_labels = {"instructor": "任课教师", "ta": "助教", "course": "课程联系", "unknown": "课程联系人"}
        for c in contacts:
            role_label = role_labels.get(c.get("role", ""), "联系人")
            parts = []
            if c.get("name"):
                parts.append(c["name"])
            if c.get("emails"):
                parts.append("邮箱：" + "、".join(c["emails"]))
            if c.get("phones"):
                parts.append("电话：" + "、".join(c["phones"]))
            if c.get("office"):
                parts.append("办公室：" + c["office"])
            if c.get("office_hours"):
                parts.append("答疑：" + c["office_hours"])
            refs = "；".join(_format_evidence_ref(ev) for ev in (c.get("evidence") or [])[:2])
            suffix = f"（来源：{refs}）" if refs else ""
            lines.append(f"- **{role_label}**：" + " | ".join(parts) + suffix)
    else:
        lines.append("- 已扫描资料中暂未载明教师或助教联系方式。")
    lines.append("")

    schedules = profile.get("schedule_and_location") or []
    lines.append("## 上课时间与教室")
    if schedules:
        for item in schedules:
            refs = "；".join(_format_evidence_ref(ev) for ev in (item.get("evidence") or [])[:2])
            suffix = f"（来源：{refs}）" if refs else ""
            lines.append(f"- {item['summary']}{suffix}")
    else:
        lines.append("- 已扫描资料中暂未载明教室或上课时间。")
    lines.append("")

    grading = profile.get("grading") or []
    lines.append("## 考核方式与成绩构成")
    if grading:
        for item in grading:
            refs = "；".join(_format_evidence_ref(ev) for ev in (item.get("evidence") or [])[:2])
            suffix = f"（来源：{refs}）" if refs else ""
            lines.append(f"- {item['summary']}{suffix}")
    else:
        lines.append("- 已扫描资料中暂未载明考核方式。")
    lines.append("")

    rules = profile.get("rules") or []
    lines.append("## 课程规则与重要要求")
    if rules:
        for item in rules:
            label = item.get("category_label") or item.get("category") or "规则"
            refs = "；".join(_format_evidence_ref(ev) for ev in (item.get("evidence") or [])[:2])
            suffix = f"（来源：{refs}）" if refs else ""
            lines.append(f"- **{label}**：{item['summary']}{suffix}")
    else:
        lines.append("- 已扫描资料中暂未载明具体课程规则。")
    lines.append("")

    cinfo = profile.get("course_info") or {}
    meta_parts = []
    if cinfo.get("course_code"):
        meta_parts.append(f"课程代码：{cinfo['course_code']}")
    if cinfo.get("credits"):
        meta_parts.append(f"学分：{cinfo['credits']}")
    if cinfo.get("credit_hours"):
        meta_parts.append(f"学时：{cinfo['credit_hours']}")
    if cinfo.get("school"):
        meta_parts.append(f"开课院系：{cinfo['school']}")
    if cinfo.get("prerequisites"):
        meta_parts.append(f"先修课程：{cinfo['prerequisites']}")
    if meta_parts:
        lines.append("## 课程基本信息")
        lines.append("- " + " | ".join(meta_parts))
        lines.append("")

    note = profile.get("coverage_note") or ""
    if note:
        lines.append(f"> {note}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def _course_key(term_id: str, course_id: str, term: str, course: str) -> str:
    return _hash(json.dumps([term_id or term, course_id or course], ensure_ascii=False))[:32]


def _compact_profile_for_directory(profile: dict[str, Any]) -> dict[str, Any]:
    """用于 Wiki 目录页的紧凑摘要，控制体积同时保留最常查的底层信息。"""
    contacts = [
        {
            "role": c.get("role", "unknown"),
            "name": c.get("name", ""),
            "emails": list(c.get("emails") or [])[:3],
            "office": c.get("office", ""),
            "office_hours": c.get("office_hours", ""),
        }
        for c in (profile.get("contacts") or [])[:6]
    ]
    classrooms = list(dict.fromkeys(
        item["classroom"] for item in (profile.get("schedule_and_location") or []) if item.get("classroom")
    ))[:4]
    schedules = [item["summary"] for item in (profile.get("schedule_and_location") or [])[:3]]
    grading = [item["summary"] for item in (profile.get("grading") or [])[:3]]
    rules = [
        {"category": item.get("category", "general"), "category_label": item.get("category_label", "规则"), "summary": item["summary"]}
        for item in (profile.get("rules") or [])[:6]
    ]
    return {
        "contract": PROFILE_CONTRACT,
        "course_key": profile.get("course_key", ""),
        "contacts": contacts,
        "classrooms": classrooms,
        "schedule_and_location": schedules,
        "grading": grading,
        "rules": rules,
        "course_info": profile.get("course_info") or {},
        "sources_scanned_count": len(profile.get("sources_scanned") or []),
    }


_SHORT_COURSE_CODE_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,6}\d{3,5}[A-Za-z]?)(?![A-Za-z0-9])")
_ACRONYM_STOPWORDS = frozenset({
    "课程", "老师", "教师", "助教", "邮箱", "邮件", "教室", "地点", "时间",
    "考核", "成绩", "评分", "规则", "要求", "作业", "考试", "期末", "期中",
    "信息", "档案", "大纲", "教材", "答疑", "学期", "本周", "这周", "大学",
})


def _extract_short_course_code(course_code: str) -> str:
    m = _SHORT_COURSE_CODE_RE.search(course_code or "")
    return m.group(1).casefold() if m else ""


def _is_ordered_cjk_acronym(abbr: str, full_name: str) -> bool:
    """判断 2-4 字中文简称是否为课程名的保序首字缩写（如 中宏->中级宏观经济学、管会->管理会计）。"""
    if not (2 <= len(abbr) <= 4) or len(abbr) >= len(full_name):
        return False
    if abbr in _ACRONYM_STOPWORDS:
        return False
    if not all("\u4e00" <= ch <= "\u9fff" for ch in abbr):
        return False
    if abbr[0] != full_name[0]:
        return False
    pos = 0
    for ch in abbr:
        idx = full_name.find(ch, pos)
        if idx < 0:
            return False
        pos = idx + 1
    return True


def _match_course_score(query: str, course_name: str, course_code: str = "") -> int:
    q = re.sub(r"[\s《》「」“”\"'()（）]+", "", query).casefold()
    name = re.sub(r"[\s《》「」“”\"'()（）]+", "", course_name).casefold()
    code = (course_code or "").strip().casefold()
    short_code = _extract_short_course_code(course_code)
    if not q or not name:
        return 0
    if q == name or (code and q == code) or (short_code and q == short_code):
        return 100
    if name in q:
        return 90
    if short_code and len(short_code) >= 4 and short_code in q:
        return 88
    if len(q) >= 2 and q in name:
        return 80
    # 去掉“与/和/及/（...）”后的主前缀匹配（如“文本分析”匹配“文本分析与大模型”）
    prefix = re.split(r"与|和|及|[（(]", course_name, maxsplit=1)[0].strip().casefold()
    if len(prefix) >= 2 and (prefix == q or prefix in q or q in prefix):
        return 75
    if code and len(code) >= 4 and code in q:
        return 70
    # 课程名较长前缀出现在含额外修饰词的问句中（如“这学期市场调研”包含“市场调研”）
    if len(name) >= 3:
        for plen in range(len(name) - 1, 1, -1):
            sub = name[:plen]
            if (plen >= 3 or plen * 2 >= len(name)) and sub not in _ACRONYM_STOPWORDS and sub in q:
                return 60 + min(plen * 3, 14)
    # 常见中文课程首字保序简称（如 中宏、管会、数结、马原）
    if _is_ordered_cjk_acronym(q, name):
        return 65
    return 0


def _extract_course_hints_from_question(question: str) -> list[str]:
    """从自然问句中剥离学期/时间与基础信息查询词，提取候选课程简称/人名列表。"""
    cleaned = re.sub(r"\b20\d{2}\s*[-–/]\s*20\d{2}\b", " ", question)
    cleaned = re.sub(r"\b(?:Fall|Spring|Summer|Winter)\b", " ", cleaned, flags=re.I)
    cleaned = re.sub(
        r"(?:第[一二三四1234]学期|这学期|本学期|上学期|今年|本周|这周|秋季学期|春季学期|夏季学期|秋季|春季|秋冬|春夏|"
        r"请问|帮我|查一下|查查|看看|告诉我|想知道|一下|这门课|这门|这个|那个|课程|课的|的)",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?:老师|教师|教授|任课|主讲|助教|\bTAs?\b|邮箱|邮件地址|邮件|email|e-?mail|联系方式|联系|电话|办公室|office\s*hours?|"
        r"答疑时间|答疑安排|答疑|办公时间|上课时间|上课地点|教室|地点|位置|考核方式|考核标准|考核|成绩构成|成绩占比|成绩|评分标准|评分|平时分|"
        r"总评|期末|期中|考试|占比|比例|权重|课程规则|规则|要求|规定|考勤|出勤|请假|迟交|抄袭|微信群|课程群|密码|教材|参考书|组队|"
        r"基础信息|基本信息|档案|作业|什么时候|是什么|是啥|在哪上|在哪|在哪里|怎么算|怎么|多少|有哪些|怎么联系|是谁|叫什么)",
        " ",
        cleaned,
        flags=re.I,
    )
    tokens = [t.strip(" ?？。！!，,；;：:和与及") for t in re.split(r"[\s?？。！!，,；;：:]+", cleaned)]
    return [t for t in dict.fromkeys(tokens) if len(t) >= 2]


def _extract_course_hint_from_question(question: str) -> str:
    """从自然问句中剥离基础信息查询词，提取首选课程简称。"""
    hints = _extract_course_hints_from_question(question)
    return hints[0] if hints else ""


class CourseProfileStore:
    """课程基础信息档案的提取、缓存、落盘与只读查询服务。"""

    def __init__(self, knowledge: CompiledKnowledge, *, output_root: Path | None = None):
        self.knowledge = knowledge
        self.source_root = Path(knowledge.settings().archive_root) / "Knowledge Markdown"
        self.root = output_root if output_root is not None else self.source_root
        _safe(self.root)
        self.manifest_path = _safe(self.root, PROFILE_MANIFEST_PATH)

    def _load_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.is_file():
            return {"version": 1, "contract": PROFILE_CONTRACT, "revision": PROFILE_REVISION, "courses": {}}
        try:
            data = _json(self.manifest_path, limit=MAX_PROFILE_MANIFEST_BYTES)
        except CompiledKnowledgeError:
            return {"version": 1, "contract": PROFILE_CONTRACT, "revision": PROFILE_REVISION, "courses": {}}
        if (
            data.get("version") != 1
            or data.get("contract") != PROFILE_CONTRACT
            or type(data.get("courses")) is not dict
        ):
            return {"version": 1, "contract": PROFILE_CONTRACT, "revision": PROFILE_REVISION, "courses": {}}
        return data

    def _save_manifest(self, state: dict[str, Any]) -> None:
        payload = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
        if len(payload.encode("utf-8")) > MAX_PROFILE_MANIFEST_BYTES:
            raise CompiledKnowledgeError("课程基础信息清单超过上限，未覆盖。")
        _atomic_write(self.manifest_path, payload)

    def _write_markdown_companion(self, profile: dict[str, Any], previous_sha: str = "") -> tuple[str, str]:
        term_dir = _safe_name(profile.get("term") or "未分类学期")
        course_dir = f"{_safe_name(profile.get('course') or '未分类课程')}-{profile['course_key'][:8]}"
        relative = f"Wiki/{term_dir}/{course_dir}/course-profile.md"
        target = _safe(self.root, relative)
        markdown = profile["summary_markdown"]
        if len(markdown.encode("utf-8")) > MAX_PROFILE_MARKDOWN_BYTES:
            markdown = markdown[:15000] + "\n"
        payload = (
            f"---\ntype: course-profile\ncontract: {PROFILE_CONTRACT}\n"
            f"course: {json.dumps(profile.get('course', ''), ensure_ascii=False)}\n"
            f"term: {json.dumps(profile.get('term', ''), ensure_ascii=False)}\n"
            f"term_id: {json.dumps(profile.get('term_id', ''), ensure_ascii=False)}\n"
            f"course_id: {json.dumps(profile.get('course_id', ''), ensure_ascii=False)}\n"
            f"---\n\n{markdown}"
        )
        new_sha = _hash(payload)
        if target.exists():
            try:
                existing = _read_bytes(target, MAX_PROFILE_MARKDOWN_BYTES).decode("utf-8")
            except (CompiledKnowledgeError, UnicodeError):
                return relative, previous_sha
            if existing == payload:
                return relative, new_sha
            # 尊重用户人工编辑过的 course-profile.md
            if previous_sha and _hash(existing) != previous_sha:
                return relative, previous_sha
            if not previous_sha and "type: course-profile" not in existing[:200]:
                return relative, previous_sha
        _atomic_write(target, payload)
        return relative, new_sha

    def _load_sync_manifest(self) -> dict[str, Any]:
        try:
            marker = _safe(self.source_root, "99_System/Course-Sync.json")
            if marker.is_file():
                data = _json(marker)
                if type(data.get("items")) is dict:
                    return data
        except CompiledKnowledgeError:
            pass
        return {"items": {}}

    def _db_course_extras(self) -> dict[tuple[str, str], dict[str, Any]]:
        """从本地 SQLite 读取课程代码、Canvas syllabus、公告与课表教室（只读）。"""
        engine = getattr(self.knowledge, "engine", None)
        if engine is None:
            return {}
        try:
            from sqlalchemy import select
            from sqlalchemy.orm import Session
            from sjtu_learning_assistant.course_scope import term_identity
            from sjtu_learning_assistant.models import Announcement, Course
        except Exception:
            return {}
        extras: dict[tuple[str, str], dict[str, Any]] = {}
        try:
            with Session(engine) as session:
                courses = list(session.scalars(select(Course)))
                by_pk: dict[int, tuple[str, str]] = {}
                for row in courses:
                    raw = row.raw_data if isinstance(row.raw_data, dict) else {}
                    t_id, t_name = term_identity(raw, row.term_name)
                    scope = (t_id, str(row.source_id))
                    by_pk[row.id] = scope
                    extras[scope] = {
                        "term_id": t_id,
                        "term": t_name,
                        "course_id": str(row.source_id),
                        "course": row.name or "",
                        "course_code": row.course_code or "",
                        "syllabus_body": str(raw.get("syllabus_body") or ""),
                        "teachers": raw.get("teachers") if isinstance(raw.get("teachers"), list) else [],
                        "announcements": [],
                        "timetable": [],
                    }
                if by_pk:
                    anns = list(
                        session.scalars(
                            select(Announcement)
                            .where(Announcement.is_active.is_(True))
                            .order_by(Announcement.posted_at.asc(), Announcement.id.asc())
                        )
                    )
                    for ann in anns:
                        scope = by_pk.get(ann.course_id)
                        if scope is None:
                            continue
                        plain = content_to_plain_text(ann.body or "") or ""
                        if not (ann.title or plain):
                            continue
                        extras[scope]["announcements"].append({
                            "id": ann.id,
                            "title": ann.title or "",
                            "body": plain[:4000],
                        })
                # 课表会话（如果已导入）
                try:
                    from sjtu_learning_assistant.models import TimetableCourse, TimetableSession
                    tt_courses = list(session.scalars(select(TimetableCourse)))
                    if tt_courses:
                        tt_sessions = list(session.scalars(select(TimetableSession)))
                        sessions_by_tt: dict[int, list[Any]] = {}
                        for s in tt_sessions:
                            sessions_by_tt.setdefault(s.timetable_course_id, []).append(s)
                        for tt in tt_courses:
                            tt_name = (tt.course_name or "").strip().casefold()
                            tt_code = (tt.course_code or "").strip().casefold()
                            tt_short = _extract_short_course_code(tt.course_code or "")
                            tt_term = (tt.term or "").strip().casefold()
                            for scope, info in extras.items():
                                info_term = (info["term"] or "").strip().casefold()
                                if tt_term and info_term and tt_term != info_term:
                                    continue
                                info_code = info["course_code"].strip().casefold()
                                info_short = _extract_short_course_code(info["course_code"])
                                code_match = bool(
                                    (tt_code and info_code == tt_code)
                                    or (tt_short and info_short and tt_short == info_short)
                                )
                                name_match = bool(tt_name and info["course"].strip().casefold() == tt_name)
                                if code_match or name_match:
                                    for s in sessions_by_tt.get(tt.id, []):
                                        if s.classroom or s.day or s.period:
                                            info["timetable"].append({
                                                "week": s.week,
                                                "day": s.day,
                                                "period": s.period,
                                                "duration": s.duration,
                                                "classroom": s.classroom or "",
                                            })
                except Exception:
                    pass
        except Exception:
            return {}
        return extras

    def _collect_groups(self, catalog: tuple | None = None) -> list[dict[str, Any]]:
        """汇总所有课程分组（知识库文档 + DB 课程），确保无课件课程也能由公告/课表建档。"""
        catalog = self.knowledge._catalog() if catalog is None else catalog
        sources, documents, _, _ = catalog
        by_source = {src["id"]: src for src in sources}
        db_extras = self._db_course_extras()

        groups: dict[str, dict[str, Any]] = {}
        # 优先去重同一课程文件（与 CourseWiki 一致的自然顺序）
        def doc_priority(doc: dict[str, Any]) -> tuple[int, str]:
            rank = 0 if (doc["source_id"] == "automatic-courses" and doc.get("contract") == "course-summary-v1") else (
                1 if doc["source_id"] == "current-term-md" else 2
            )
            return rank, doc.get("relative_path", "")

        # 按 (term, course) 建唯一身份索引，将无 term_id/course_id 的同课文档归并到已登记课程，避免产生幽灵重复分组
        unique_by_term_course: dict[tuple[str, str], tuple[str, str]] = {}
        term_course_counts: dict[tuple[str, str], int] = {}
        for (t_id, c_id), extra in db_extras.items():
            tc = (extra["term"], extra["course"])
            term_course_counts[tc] = term_course_counts.get(tc, 0) + 1
            unique_by_term_course[tc] = (t_id, c_id)
        for doc in documents:
            t_id, c_id = doc.get("term_id", ""), doc.get("course_id", "")
            if t_id and c_id:
                parts = PurePosixPath(doc["relative_path"]).parts
                t_name = doc.get("term_name") or (parts[0] if len(parts) >= 3 else "")
                c_name = doc.get("course_name") or (parts[1] if len(parts) >= 3 else "")
                if t_name and c_name:
                    tc = (t_name, c_name)
                    if tc not in unique_by_term_course:
                        term_course_counts[tc] = 1
                        unique_by_term_course[tc] = (t_id, c_id)
                    elif unique_by_term_course[tc] != (t_id, c_id):
                        term_course_counts[tc] = 2

        seen_file_ids: set[str] = set()
        for doc in sorted(documents, key=doc_priority):
            if (
                doc["source_id"] not in {"automatic-courses", "current-term-md"}
                and not doc["source_id"].startswith("automatic-recording-asr")
            ):
                continue
            file_id = doc.get("course_file_source_id")
            if file_id:
                if file_id in seen_file_ids:
                    continue
                seen_file_ids.add(file_id)
            parts = PurePosixPath(doc["relative_path"]).parts
            term = doc.get("term_name") or (parts[0] if len(parts) >= 3 else "未分类学期")
            course = doc.get("course_name") or (parts[1] if len(parts) >= 3 else doc.get("folder") or "未分类课程")
            term_id = doc.get("term_id", "")
            course_id = doc.get("course_id", "")
            if not term_id and not course_id and term_course_counts.get((term, course)) == 1:
                term_id, course_id = unique_by_term_course[(term, course)]
            key = _course_key(term_id, course_id, term, course)
            group = groups.setdefault(key, {
                "course_key": key,
                "term": term,
                "course": course,
                "term_id": term_id,
                "course_id": course_id,
                "documents": [],
                "source_roots": by_source,
                "db_extra": db_extras.get((term_id, course_id)),
            })
            group["documents"].append(doc)

        # 也纳入本地 DB 中尚无课件 MD 但有公告/课表的课程
        for (t_id, c_id), extra in db_extras.items():
            key = _course_key(t_id, c_id, extra["term"], extra["course"])
            if key not in groups:
                groups[key] = {
                    "course_key": key,
                    "term": extra["term"],
                    "course": extra["course"],
                    "term_id": t_id,
                    "course_id": c_id,
                    "documents": [],
                    "source_roots": by_source,
                    "db_extra": extra,
                }
            elif groups[key].get("db_extra") is None:
                groups[key]["db_extra"] = extra

        return sorted(groups.values(), key=lambda g: (g["term"], g["course"], g["course_key"]))

    def _group_fingerprint(self, group: dict[str, Any], sync_items: dict[str, Any]) -> str:
        doc_sigs = []
        for doc in sorted(group["documents"], key=lambda d: d["id"]):
            orig = doc.get("original_path") or ""
            sync_item = sync_items.get(orig) if isinstance(sync_items, dict) else None
            doc_sigs.append({
                "id": doc["id"],
                "rel": doc.get("relative_path", ""),
                "status": doc.get("status", ""),
                "contract": doc.get("contract", ""),
                "sync_doc": sync_item.get("document") if isinstance(sync_item, dict) else "",
                "source_hash": sync_item.get("source_hash") if isinstance(sync_item, dict) else "",
                "mirror_hash": sync_item.get("mirror_hash") if isinstance(sync_item, dict) else "",
            })
        extra = group.get("db_extra") or {}
        extra_sig = {
            "course_code": extra.get("course_code", ""),
            "syllabus_sha": _hash(extra.get("syllabus_body", "")) if extra.get("syllabus_body") else "",
            "teachers": extra.get("teachers", []),
            "announcements": [(a["id"], _hash(a["title"] + "\n" + a["body"])) for a in extra.get("announcements", [])],
            "timetable": extra.get("timetable", []),
        }
        return _hash(
            PROFILE_REVISION
            + json.dumps({"docs": doc_sigs, "extra": extra_sig}, ensure_ascii=False, sort_keys=True)
        )

    def _read_raw_pages_for_doc(
        self,
        doc: dict[str, Any],
        sync_items: dict[str, Any],
        *,
        is_logistics: bool,
        allow_original_fallback: bool,
    ) -> list[tuple[int | None, str, str]]:
        """返回 (page_number, text, source_kind) 列表；优先读取已保存的 90_Inbox 原始页提取。"""
        results: list[tuple[int | None, str, str]] = []
        orig = doc.get("original_path") or ""
        sync_item = sync_items.get(orig) if isinstance(sync_items, dict) else None
        page_limit = MAX_LOGISTICS_PAGES if is_logistics else MAX_NON_LOGISTICS_COVER_PAGES

        # 1. 优先读取 90_Inbox/Documents/<id>/<hash>/pages/page-XXXX.md（无须重新解析 PDF/PPTX）
        if isinstance(sync_item, dict) and isinstance(sync_item.get("document"), str):
            try:
                doc_rel = sync_item["document"]
                pages_dir = _safe(self.source_root, str(PurePosixPath(doc_rel).parent / "pages"))
                if pages_dir.is_dir():
                    page_files = sorted(pages_dir.glob("page-*.md"))
                    for pf in page_files[:page_limit]:
                        m = re.match(r"page-(\d+)\.md$", pf.name)
                        pnum = int(m.group(1)) if m else None
                        raw_md = _read_bytes(pf, MAX_PAGE_MD_BYTES).decode("utf-8", errors="ignore")
                        raw_text = _extract_raw_section_from_page_md(raw_md)
                        if raw_text:
                            results.append((pnum, raw_text, "courseware_page"))
            except (CompiledKnowledgeError, OSError, UnicodeError):
                pass

        # 2. 读取目录内 Markdown（local-text/foundation 本身含完整页文本；summary 含总结的考核/规则）
        source_meta = doc.get("_source_meta")
        md_text = ""
        if source_meta is not None:
            try:
                md_text = self.knowledge._text(source_meta, doc)
            except (CompiledKnowledgeError, UnicodeError):
                md_text = ""
        if md_text:
            fm, md_body = _strip_frontmatter(md_text)
            converted_by = fm.get("converted_by", "")
            is_local_raw = converted_by in ("local-text", "local-text-fallback") or doc.get("contract") == "local-foundation-md-v1"
            if is_local_raw and not results:
                for pnum, chunk in _split_md_pages(md_text)[:page_limit]:
                    results.append((pnum, chunk, "courseware_page"))
            elif md_body.strip():
                # 摘要 MD 始终补充扫描（仅正文，跳过 YAML frontmatter）
                results.append((None, md_body[:12000], "courseware_md"))

        # 3. 若既无 90_Inbox/pages 也非 local-text，且属于高信号课程介绍/大纲原件，回退提取原件前 N 页
        if not any(kind == "courseware_page" for _, _, kind in results) and allow_original_fallback and orig:
            try:
                archive = Path(self.knowledge.settings().archive_root)
                orig_path = _safe(archive, orig)
                if orig_path.is_file() and orig_path.stat().st_size <= MAX_FALLBACK_SOURCE_BYTES:
                    from sjtu_learning_assistant.ai_attachments import extract_document_units
                    extracted = extract_document_units(orig_path, orig_path.name)
                    for idx, unit in enumerate(extracted.units[:page_limit], 1):
                        if unit.strip():
                            results.append((idx, unit, "courseware_page"))
            except Exception:
                pass

        return results

    def _build_profile(self, group: dict[str, Any], sync_items: dict[str, Any], fingerprint: str) -> dict[str, Any]:
        contacts: list[dict[str, Any]] = []
        schedules: list[dict[str, Any]] = []
        gradings: list[dict[str, Any]] = []
        rules: list[dict[str, Any]] = []
        course_info: dict[str, Any] = {}
        sources_scanned: list[dict[str, Any]] = []

        extra = group.get("db_extra") or {}
        if extra.get("course_code"):
            course_info["course_code"] = extra["course_code"]
        for teacher in extra.get("teachers") or []:
            if isinstance(teacher, dict) and teacher.get("display_name"):
                contacts.append({
                    "role": "instructor",
                    "name": _clean_line(teacher["display_name"], 60),
                    "emails": [teacher["email"]] if isinstance(teacher.get("email"), str) and "@" in teacher["email"] else [],
                    "phones": [],
                    "office": "",
                    "office_hours": "",
                    "evidence": [{
                        "source": "Canvas 课程信息",
                        "source_kind": "course_metadata",
                        "page": None,
                        "document_id": "",
                        "excerpt": _clean_line(teacher["display_name"], 120),
                    }],
                })

        # 按“导论/大纲/第一章优先”排序扫描课件
        docs = list(group["documents"])
        docs.sort(key=lambda d: (
            _is_reference_book(d.get("title", ""), d.get("relative_path", "")),
            not _is_logistics_candidate(d.get("title", ""), d.get("relative_path", "")),
            d.get("relative_path", ""),
        ))

        fallback_used = 0
        for idx, doc in enumerate(docs):
            if doc.get("source_id", "").startswith("automatic-recording-asr"):
                # 机器转写长稿不参与联系邮箱提取，避免噪音；只在缺少课件时略过
                continue
            title = doc.get("title") or PurePosixPath(doc["relative_path"]).name
            rel = doc.get("original_path") or doc.get("relative_path", "")
            if _is_reference_book(title, rel):
                continue
            is_logistics = _is_logistics_candidate(title, rel) or idx < 2
            allow_fallback = is_logistics and fallback_used < MAX_FALLBACK_FILES_PER_COURSE
            doc_with_src = {**doc, "_source_meta": group["source_roots"].get(doc["source_id"])}
            before_pages = len(sources_scanned)
            pages = self._read_raw_pages_for_doc(
                doc_with_src,
                sync_items,
                is_logistics=is_logistics,
                allow_original_fallback=allow_fallback,
            )
            if allow_fallback and any(kind == "courseware_page" for _, _, kind in pages):
                orig = doc.get("original_path") or ""
                sync_item = sync_items.get(orig) if isinstance(sync_items, dict) else None
                if not (isinstance(sync_item, dict) and sync_item.get("document")):
                    fallback_used += 1
            if not pages:
                continue
            source_label = PurePosixPath(rel).name or title
            page_count = sum(1 for _, _, k in pages if k == "courseware_page")
            sources_scanned.append({
                "source": source_label,
                "citation": rel,
                "source_kind": "courseware_page" if page_count else "courseware_md",
                "document_id": doc.get("id", ""),
                "pages_scanned": page_count,
            })
            for pnum, text, kind in pages:
                is_cover = (pnum is not None and pnum <= 3) or is_logistics
                c_list, oh_list = _extract_contacts_from_page(
                    text,
                    source=source_label,
                    source_kind=kind,
                    page=pnum,
                    document_id=doc.get("id", ""),
                    is_cover=is_cover,
                )
                contacts.extend(c_list)
                schedules.extend(oh_list)
                if is_logistics or (kind == "courseware_page" and pnum is not None and pnum <= 3):
                    schedules.extend(_extract_schedule_from_page(
                        text, source=source_label, source_kind=kind, page=pnum, document_id=doc.get("id", ""),
                    ))
                    gradings.extend(_extract_grading_from_page(
                        text, source=source_label, source_kind=kind, page=pnum, document_id=doc.get("id", ""),
                    ))
                    rules.extend(_extract_rules_from_page(
                        text, source=source_label, source_kind=kind, page=pnum, document_id=doc.get("id", ""),
                    ))
                    _extract_course_info_from_page(text, course_info)
            _ = before_pages

        # Canvas syllabus_body
        syllabus = content_to_plain_text(extra.get("syllabus_body") or "") or ""
        if syllabus.strip():
            sources_scanned.append({
                "source": "Canvas 课程大纲",
                "citation": "Canvas syllabus",
                "source_kind": "course_metadata",
                "document_id": "",
                "pages_scanned": 1,
            })
            c_list, oh_list = _extract_contacts_from_page(
                syllabus, source="Canvas 课程大纲", source_kind="course_metadata", page=None, document_id="", is_cover=True,
            )
            contacts.extend(c_list)
            schedules.extend(oh_list)
            schedules.extend(_extract_schedule_from_page(
                syllabus, source="Canvas 课程大纲", source_kind="course_metadata", page=None, document_id="",
            ))
            gradings.extend(_extract_grading_from_page(
                syllabus, source="Canvas 课程大纲", source_kind="course_metadata", page=None, document_id="",
            ))
            rules.extend(_extract_rules_from_page(
                syllabus, source="Canvas 课程大纲", source_kind="course_metadata", page=None, document_id="",
            ))
            _extract_course_info_from_page(syllabus, course_info)

        # 课程公告
        for ann in extra.get("announcements") or []:
            ann_text = f"{ann['title']}\n{ann['body']}"
            ann_label = f"课程公告：{ann['title'][:40]}"
            c_list, oh_list = _extract_contacts_from_page(
                ann_text, source=ann_label, source_kind="announcement", page=None, document_id="", is_cover=False,
            )
            s_list = _extract_schedule_from_page(
                ann_text, source=ann_label, source_kind="announcement", page=None, document_id="",
            )
            g_list = _extract_grading_from_page(
                ann_text, source=ann_label, source_kind="announcement", page=None, document_id="",
            )
            r_list = _extract_rules_from_page(
                ann_text, source=ann_label, source_kind="announcement", page=None, document_id="",
            )
            if c_list or oh_list or s_list or g_list or r_list:
                sources_scanned.append({
                    "source": ann_label,
                    "citation": f"announcement:{ann['id']}",
                    "source_kind": "announcement",
                    "document_id": "",
                    "pages_scanned": 1,
                })
                contacts.extend(c_list)
                schedules.extend(oh_list)
                schedules.extend(s_list)
                gradings.extend(g_list)
                rules.extend(r_list)

        # 课表教室与时间
        tt_rows = extra.get("timetable") or []
        if tt_rows:
            day_names = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}
            grouped_tt: dict[tuple[Any, Any, Any, str], list[int]] = {}
            for row in tt_rows:
                key = (row.get("day"), row.get("period"), row.get("duration"), row.get("classroom", ""))
                grouped_tt.setdefault(key, [])
                if type(row.get("week")) is int:
                    grouped_tt[key].append(row["week"])
            for (day, period, duration, room), weeks in grouped_tt.items():
                w_text = f"第{min(weeks)}-{max(weeks)}周 " if weeks else ""
                d_text = day_names.get(day, f"周{day}") if day else ""
                p_text = f"第{period}-{period + (duration or 1) - 1}节" if type(period) is int else ""
                summary = " ".join(part for part in (w_text.strip(), d_text, p_text, room) if part)
                if summary:
                    schedules.insert(0, {
                        "kind": "timetable",
                        "summary": summary,
                        "classroom": room,
                        "evidence": [{
                            "source": "本地课表同步",
                            "source_kind": "timetable",
                            "page": None,
                            "document_id": "",
                            "excerpt": summary,
                        }],
                    })
            sources_scanned.append({
                "source": "本地课表同步",
                "citation": "timetable",
                "source_kind": "timetable",
                "document_id": "",
                "pages_scanned": len(grouped_tt),
            })

        merged_contacts = _merge_contacts(contacts)
        merged_schedules = _dedupe_items(schedules, lambda x: x.get("summary", ""), MAX_SCHEDULE_ITEMS)
        # 去掉已经被更完整时间地点行包含的重复子行
        compact_schedules: list[dict[str, Any]] = []
        for idx_s, s_item in enumerate(merged_schedules):
            s_text = s_item.get("summary", "")
            if any(idx_s != idx_o and len(o.get("summary", "")) > len(s_text) and s_text in o.get("summary", "")
                   for idx_o, o in enumerate(merged_schedules)):
                continue
            compact_schedules.append(s_item)
        merged_schedules = compact_schedules
        merged_grading = _dedupe_items(gradings, lambda x: x.get("summary", ""), MAX_GRADING_ITEMS)
        # 按分类上限去重规则
        per_cat_count: dict[str, int] = {}
        filtered_rules: list[dict[str, Any]] = []
        for item in _dedupe_items(rules, lambda x: x.get("summary", ""), MAX_TOTAL_RULES * 2):
            cat = item.get("category", "general")
            if per_cat_count.get(cat, 0) >= MAX_RULES_PER_CATEGORY:
                continue
            per_cat_count[cat] = per_cat_count.get(cat, 0) + 1
            filtered_rules.append(item)
            if len(filtered_rules) >= MAX_TOTAL_RULES:
                break

        profile: dict[str, Any] = {
            "contract": PROFILE_CONTRACT,
            "revision": PROFILE_REVISION,
            "course_key": group["course_key"],
            "term": group["term"],
            "course": group["course"],
            "term_id": group["term_id"],
            "course_id": group["course_id"],
            "course_code": course_info.get("course_code", ""),
            "fingerprint": fingerprint,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "extraction_mode": "deterministic",
            "contacts": merged_contacts,
            "schedule_and_location": merged_schedules,
            "grading": merged_grading,
            "rules": filtered_rules,
            "course_info": course_info,
            "sources_scanned": sources_scanned[:40],
            "coverage_note": "基于本课程已扫描课件原页、Markdown、课程公告与课表自动提取；未出现字段表示已扫描资料中暂未载明，具体提交或变动请以原始课程页面为准。",
        }
        profile["summary_markdown"] = render_profile_markdown(profile)
        return profile

    @scoped_reads
    def refresh_all(self, *, only_course_key: str = "", catalog: tuple | None = None, cancelled: Callable = lambda: False) -> dict[str, Any]:
        """调用方持有输出锁；扫描课件与课程元数据并落盘 99_System/Course-Profiles.json 与可读 MD。"""
        state = self._load_manifest()
        courses_map = state.setdefault("courses", {})
        sync_items = self._load_sync_manifest().get("items", {})
        groups = self._collect_groups(catalog)
        built = cached = 0
        changed = False
        for group in groups:
            if cancelled():
                break
            key = group["course_key"]
            if only_course_key and key != only_course_key:
                continue
            fp = self._group_fingerprint(group, sync_items)
            existing = courses_map.get(key)
            if (
                isinstance(existing, dict)
                and existing.get("fingerprint") == fp
                and existing.get("revision") == PROFILE_REVISION
                and existing.get("contract") == PROFILE_CONTRACT
            ):
                cached += 1
                continue
            prev_md_sha = existing.get("markdown_sha256", "") if isinstance(existing, dict) else ""
            profile = self._build_profile(group, sync_items, fp)
            md_path, md_sha = self._write_markdown_companion(profile, prev_md_sha)
            profile["markdown_path"] = md_path
            profile["markdown_sha256"] = md_sha
            courses_map[key] = profile
            built += 1
            changed = True
        if changed or not self.manifest_path.is_file():
            state["revision"] = PROFILE_REVISION
            self._save_manifest(state)
        return {
            "built": built,
            "cached": cached,
            "total_courses": len(groups),
            "contract": PROFILE_CONTRACT,
        }

    def _resolve_profile(
        self,
        group: dict[str, Any],
        state: dict[str, Any],
        sync_items: dict[str, Any],
    ) -> dict[str, Any]:
        key = group["course_key"]
        fp = self._group_fingerprint(group, sync_items)
        existing = state.get("courses", {}).get(key)
        if (
            isinstance(existing, dict)
            and existing.get("fingerprint") == fp
            and existing.get("revision") == PROFILE_REVISION
            and existing.get("contract") == PROFILE_CONTRACT
        ):
            return existing
        return self._build_profile(group, sync_items, fp)

    @scoped_reads
    def get_profile_for_group(
        self,
        *,
        term_id: str = "",
        course_id: str = "",
        term: str = "",
        course: str = "",
        catalog: tuple | None = None,
    ) -> dict[str, Any] | None:
        """只读获取单门课程档案：须提供明确课程标识，绝不回落到无关首课；尊重人工修改的 course-profile.md。"""
        if not ((term_id and course_id) or (term and course)):
            return None
        state = self._load_manifest()
        sync_items = self._load_sync_manifest().get("items", {})
        groups = self._collect_groups(catalog)
        matches = []
        for group in groups:
            if term_id and course_id:
                if group["term_id"] == term_id and group["course_id"] == course_id:
                    matches.append(group)
            elif term and course:
                if group["term"] == term and group["course"] == course:
                    matches.append(group)
        if len(matches) != 1:
            return None
        return self._resolve_profile(matches[0], state, sync_items)

    @scoped_reads
    def lookup(
        self,
        *,
        term_id: object = "",
        course_id: object = "",
        query: object = "",
        section: object = "all",
    ) -> dict[str, Any]:
        """供 Agent/MCP/Dashboard 查询课程基础信息档案；只读，绝不猜测跨学期同名课程。"""
        from sjtu_learning_assistant.course_scope import validate_scope
        if section not in ("all", "contacts", "schedule", "grading", "rules"):
            raise CompiledKnowledgeError("section 参数无效。")
        if type(term_id) is not str or type(course_id) is not str or type(query) is not str:
            raise CompiledKnowledgeError("课程档案查询参数无效。")
        if len(query) > 200 or "\x00" in query:
            raise CompiledKnowledgeError("query 参数无效。")
        try:
            validate_scope(term_id, [course_id] if course_id else None)
        except ValueError:
            raise CompiledKnowledgeError("课程范围参数无效。") from None

        state = self._load_manifest()
        sync_items = self._load_sync_manifest().get("items", {})
        groups = self._collect_groups()
        filtered = [
            g for g in groups
            if (not term_id or g["term_id"] == term_id) and (not course_id or g["course_id"] == course_id)
        ]

        # 若未指定精确 course_id，则按 query 定位课程（支持课程全称、代码、简称及教师/助教姓名反查）
        if not course_id and query.strip():
            hints = _extract_course_hints_from_question(query) or [query.strip()]
            scored = []
            for g in filtered:
                code = (g.get("db_extra") or {}).get("course_code", "")
                score = max(
                    _match_course_score(query, g["course"], code),
                    *(_match_course_score(h, g["course"], code) for h in hints),
                )
                if score > 0:
                    scored.append((score, g))
            if scored:
                top_score = max(s for s, _ in scored)
                matched = [g for s, g in scored if s == top_score]
                # 若问题中明确包含某个学期名称，则进一步收敛到该学期
                term_filtered = [g for g in matched if g["term"] and g["term"] in query]
                matched = term_filtered or matched
                # 同一学期同门课若有已关联身份项，过滤掉无身份幽灵项
                identified = [g for g in matched if g.get("term_id") and g.get("course_id")]
                if identified and len(identified) < len(matched):
                    id_pairs = {(g["term"], g["course"]) for g in identified}
                    matched = [g for g in matched if (g.get("term_id") and g.get("course_id")) or (g["term"], g["course"]) not in id_pairs]
            else:
                # 课程名未直接命中时，按任课教师/助教姓名反查（如“史正煜老师邮箱是什么”）
                q_norm = re.sub(r"\s+", "", query).casefold()
                person_matches = []
                for g in filtered:
                    prof = self._resolve_profile(g, state, sync_items)
                    hit = False
                    for contact in prof.get("contacts") or []:
                        cname = (contact.get("name") or "").strip()
                        if not cname:
                            continue
                        parts = [p for p in re.findall(r"[\u4e00-\u9fff]{2,4}|[A-Za-z]{3,24}", cname) if len(p) >= 2]
                        if any(p.casefold() in q_norm for p in parts):
                            hit = True
                            break
                        if any(h.casefold() in cname.casefold() for h in hints if len(h) >= 2):
                            hit = True
                            break
                    if hit:
                        person_matches.append(g)
                if person_matches:
                    term_filtered = [g for g in person_matches if g["term"] and g["term"] in query]
                    matched = term_filtered or person_matches
                else:
                    matched = []
        else:
            matched = filtered

        if not matched:
            return {
                "status": "not_found",
                "query": query,
                "term_id": term_id,
                "course_id": course_id,
                "available_courses": [
                    {"term": g["term"], "term_id": g["term_id"], "course": g["course"], "course_id": g["course_id"]}
                    for g in groups[:20]
                ],
                "note": "未匹配到本地课程档案；请核对课程名称或使用 list_courses 确认准确的 term_id 和 course_id。",
            }

        if len(matched) > 1 and (course_id or query.strip()):
            # 同名跨学期或歧义匹配：严格澄清，不混拼不同学期的邮箱或考核规则
            return {
                "status": "ambiguous",
                "query": query,
                "matches": [
                    {"term": g["term"], "term_id": g["term_id"], "course": g["course"], "course_id": g["course_id"]}
                    for g in matched[:12]
                ],
                "note": "匹配到多门课程或跨学期同名课程，请指定准确的 term_id 和 course_id 后再读取课程基础信息。",
            }

        if len(matched) > 1:
            # 无任何筛选条件时返回全库课程紧凑档案概览
            overview_items = []
            for g in matched[:20]:
                prof = self._resolve_profile(g, state, sync_items)
                overview_items.append({
                    "term": prof["term"],
                    "term_id": prof["term_id"],
                    "course": prof["course"],
                    "course_id": prof["course_id"],
                    "profile": _compact_profile_for_directory(prof),
                })
            return {
                "status": "directory",
                "count": len(matched),
                "items": overview_items,
                "truncated": len(matched) > 20,
                "note": "已返回本地课程基础信息概览；传入 term_id、course_id 或课程名可获取完整档案与来源引用。",
            }

        target = matched[0]
        profile = self._resolve_profile(target, state, sync_items)

        scanned_names = list(dict.fromkeys(
            str(s.get("source") or "") for s in profile.get("sources_scanned", []) if s.get("source")
        ))[:8]
        result: dict[str, Any] = {
            "status": "ready",
            "contract": PROFILE_CONTRACT,
            "course_key": profile["course_key"],
            "term": profile["term"],
            "course": profile["course"],
            "term_id": profile["term_id"],
            "course_id": profile["course_id"],
            "course_code": profile.get("course_code", ""),
            "updated_at": profile.get("updated_at", ""),
            "sources_scanned_count": len(profile.get("sources_scanned", [])),
            "sources_scanned": scanned_names,
            "coverage_note": profile.get("coverage_note", ""),
        }
        if section in ("all", "contacts"):
            result["contacts"] = profile.get("contacts", [])
        if section in ("all", "schedule"):
            result["schedule_and_location"] = profile.get("schedule_and_location", [])
        if section in ("all", "grading"):
            result["grading"] = profile.get("grading", [])
        if section in ("all", "rules"):
            result["rules"] = profile.get("rules", [])
        if section == "all":
            result["course_info"] = profile.get("course_info", {})
            result["summary_markdown"] = profile.get("summary_markdown", "")
        return result

    @scoped_reads
    def directory_summaries(
        self,
        catalog: tuple | None = None,
        *,
        only_course_keys: set[str] | None = None,
    ) -> dict[str, dict[str, Any]]:
        """只读返回每个 course_key 的紧凑课程档案，供 Wiki 目录页按范围快速挂载（不读取范围外历史课程）。"""
        state = self._load_manifest()
        sync_items = self._load_sync_manifest().get("items", {})
        groups = self._collect_groups(catalog)
        result: dict[str, dict[str, Any]] = {}
        for group in groups:
            key = group["course_key"]
            if only_course_keys is not None and key not in only_course_keys:
                continue
            prof = self._resolve_profile(group, state, sync_items)
            result[key] = _compact_profile_for_directory(prof)
        return result

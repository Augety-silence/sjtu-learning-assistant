"""随版本发布的应用功能知识树；不读取用户数据、凭据或网络。"""
from __future__ import annotations

from copy import deepcopy
import re

from sjtu_learning_assistant import __version__

GUIDE_REVISION = "2026-11-29-player-idle"
APP_OVERVIEW = (
    "SJTU Learning Assistant 的工作台包含概览、日程、消息、作业中心、课程资料、课程视频、交大云盘、课程知识库和 AI 助手。"
    "总设置统一管理通用、外观、AI 偏好、模型用量、账户与连接、本地存储、诊断与反馈、软件更新。"
    "AI 导航提供技能配置、MCP 服务、工作区、全部任务和总设置；综合助手可调用获授权服务，资料库助手仅访问本地资料。"
    "React 界面经 DesktopBridge 调用 Python DashboardService；SQLite/归档保存学习数据，AgentLoop 组织工具与模型。"
    "功能入口、使用方法与能力边界通过 get_app_guide 读取。应用指南不是当前账号连接状态，也不是课程知识库。"
)

GUIDE_ITEMS = ({'id': 'architecture',
  'title': '应用架构与功能地图',
  'group': '应用',
  'entry': '工作台 → 左侧导航',
  'keywords': ['架构', '结构', '模块', '功能地图', '知识树', '项目架构', '整体项目'],
  'steps': ['界面是 dashboard-web 的 React/TypeScript；App.tsx 负责页面入口，v2/Shell.tsx 负责 2.0 导航。',
            '桌面使用 desktop_app.py 和 pywebview 原生窗口，DesktopBridge 将界面操作交给 DashboardService。',
            'Python 服务管理 SQLite 学习数据、本地归档、课程知识编译、视频、原生日历与 AI 工具。',
            'AgentLoop 组织模型、上下文与工具调用；ReadOnlyToolRegistry 注册并校验工具；agent_presets 控制两个助手的权限。',
            '应用指南是独立的静态功能树；课程 Wiki 是用户学习内容，二者分别检索。'],
  'limits': '说明随版本打包；不代表当前账号已连接任何服务，也不包含账户凭据。',
  'modules': ['dashboard-web/src/App.tsx',
              'dashboard-web/src/v2/Shell.tsx',
              'desktop_app.py',
              'sjtu_learning_assistant/dashboard_service.py',
              'sjtu_learning_assistant/agent_runtime/loop.py',
              'sjtu_learning_assistant/agent_runtime/tools.py']},
 {'id': 'settings',
  'title': '总设置与发送快捷键',
  'group': '设置',
  'entry': '工作台 → 设置 → 通用',
  'keywords': ['设置', '个性化', '通用', '快捷键', '发送', 'Enter', '字号', '字体', '行号'],
  'steps': ['在工作台打开设置；AI 左侧底部的设置也直接进入总设置。',
            '通用中调整对话字号（小/默认/大）、发送快捷键（Enter 或 ⌘/Ctrl+Enter）和代码块行号。',
            '个性化设置已合并到总设置，不再有独立 AI 个性化面板。',
            '左侧搜索设置可按字号、模型、存储等关键词定位；修改自动保存，已有会话立即采用偏好。'],
  'limits': '偏好保存在这台设备；改变字号不会放大操作按钮。',
  'modules': ['dashboard-web/src/components/SettingsView.tsx',
              'dashboard-web/src/components/SettingsPreferences.tsx',
              'dashboard-web/src/v2/Settings.tsx',
              'sjtu_learning_assistant/local_settings.py']},
 {'id': 'appearance',
  'title': '外观与深色模式',
  'group': '设置',
  'entry': '设置 → 外观',
  'keywords': ['外观', '主题', '深色', '黑夜', '浅色', '风格'],
  'steps': ['选择浅色、深色、跟随系统或 Aime 风格；每种风格有预览。'],
  'limits': '跟随系统依据系统当前外观。',
  'modules': ['dashboard-web/src/components/ThemePreview.tsx',
              'dashboard-web/src/components/SettingsView.tsx']},
 {'id': 'ai-preferences',
  'title': 'AI 回复偏好',
  'group': '设置',
  'entry': '设置 → AI 偏好',
  'keywords': ['回复语言', '附件阅读', '深度', '语言', 'AI偏好'],
  'steps': ['选择回复语言与附件阅读深度。', '对话字号、发送快捷键、代码行号在设置 → 通用。'],
  'limits': '阅读深度影响附件上下文；不解除助手权限限制。',
  'modules': ['dashboard-web/src/components/SettingsPreferences.tsx']},
 {'id': 'connections',
  'title': '模型与账户配置',
  'group': '设置',
  'entry': '设置 → 账户与连接 → AI 模型',
  'keywords': ['模型配置', '连接', '密钥', 'API', 'deepseek', '模型', 'Canvas', '邮箱', '账号'],
  'steps': ['在账户与连接选择 Canvas、交大邮箱、交大云盘或 AI 模型的配置入口。',
            'AI 模型浮层中设置服务地址、模型名称与密钥；聊天模型和语音识别使用对应配置页签。',
            '模型用量分类查看实际 token 统计。'],
  'limits': '密钥存入系统凭据存储；配置路径不能证明连接已成功。不要把密钥发送到聊天。',
  'modules': ['dashboard-web/src/components/SettingsView.tsx',
              'sjtu_learning_assistant/credential_store.py']},
 {'id': 'mcp',
  'title': 'Tavily 与 MCP 服务配置',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 左侧 MCP 服务，或总设置 → MCP 服务 → 服务卡片配置浮层（课程知识库服务在列表下方）',
  'keywords': ['MCP', 'tavily', '联网搜索', '网页检索', '工具权限', '重新连接', '搜索服务'],
  'steps': ['打开 AI 助手左侧的 MCP 服务，使用添加入口导入 MCP JSON 配置。',
            '点服务卡片打开配置浮层；Tavily 的本地 npx 服务需要 TAVILY_API_KEY 环境变量。',
            '启用服务，重新连接以发现工具，并授权 tavily_search；连接成功且工具已授权后综合助手才能使用。',
            '在配置浮层用测试搜索词验证实际返回的来源。',
            '资料库助手禁止外部 MCP；需要联网时切换综合助手。', '列表下方的课程知识库是本机只读 stdio MCP 服务，点击服务项查看5个知识工具并复制连接配置；由其他客户端按需启动，不读邮箱或日历，也不导入应用自身形成回环。'],
  'limits': '仅提供已启用且获授权的工具；未连接、未发现工具、缺少授权或上游限流会导致搜索失败。没有有效结果不能推断查询对象没有公开资料。',
  'modules': ['dashboard-web/src/components/AIExternalMCP.tsx', 'sjtu_learning_assistant/external_mcp.py']},
 {'id': 'skills',
  'title': '外部技能导入与启用',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 左侧 技能配置 → 技能卡片配置浮层',
  'keywords': ['技能', 'skill', 'SKILL.md', '启用', '脚本'],
  'steps': ['在技能配置导入原始技能包，保留 SKILL.md、scripts 和资源文件结构。', '点击技能卡片在浮层查看、启用或停用；对话中选择本轮使用的技能。', '脚本执行还需要单独授权。'],
  'limits': '综合助手可运行获授权脚本；资料库助手只读取技能文件，不执行脚本或外部服务。',
  'modules': ['dashboard-web/src/components/AIExtensionSkills.tsx',
              'sjtu_learning_assistant/skill_packages.py']},
 {'id': 'agents',
  'title': '两个助手与权限',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 左侧 当前 Agent 下拉',
  'keywords': ['助手', 'agent', '综合助手', '资料库助手', '权限'],
  'steps': ['通过当前 Agent 下拉选择综合助手或资料库助手。', '综合助手可连接获授权的 MCP、工作区、原生日历和技能。', '资料库助手仅读取本地课程、知识库、已选附件和技能文件。'],
  'limits': '资料库助手不连接外部 MCP、日历或执行脚本；两者都能查询本应用指南。',
  'modules': ['agent_presets/manifest.json', 'sjtu_learning_assistant/agent_runtime/presets.py']},
 {'id': 'workspace',
  'title': '本地文件与工作区',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 左侧 工作区 → 选择文件夹',
  'keywords': ['工作区', '本地文件', '读写', '文件编辑', '本地编辑', '文件夹'],
  'steps': ['选择本机文件夹作为 AI 工作区；也可更换文件夹或取消授权。',
            '综合助手可列出和读取工作区中的文件，支持文本、Markdown、代码及可解析的 PDF/Office 文档。',
            '修改会生成预览与待确认提议；在界面确认后才写入，应用前核对文件版本并备份。'],
  'limits': '仅访问授权工作区，不能任意扫描电脑。已读文件与文件修改提议是不同状态。',
  'modules': ['dashboard-web/src/components/AIWorkspacePanel.tsx',
              'sjtu_learning_assistant/ai_workspace.py']},
 {'id': 'office-output',
  'title': 'Word、PPT 与文件输出',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 工作区授权 → 对话提出文件输出需求 → 确认提议',
  'keywords': ['Word', 'PPT', 'docx', 'pptx', 'XML', 'Office', '输出', '生成文档'],
  'steps': ['切换综合助手并授权工作区；说明文件名、格式与内容。',
            '模型使用 propose_office_document 提议生成 DOCX、PPTX 或 XLSX，使用结构化内容生成 Office XML 包。',
            '检查生成预览，确认后文件写入工作区；Markdown 等文本使用 propose_file_change。'],
  'limits': '仅有文字回复不表示文件已生成；必须收到有效提议并确认写入。旧版 doc/ppt 二进制格式不等于 docx/pptx。',
  'modules': ['sjtu_learning_assistant/office_documents.py', 'sjtu_learning_assistant/ai_workspace.py']},
 {'id': 'materials',
  'title': '课程文件与浮动预览',
  'group': '学习',
  'entry': '工作台 → 课程资料 / 课程知识库 → 文件列表 → 预览',
  'keywords': ['课程资料', '课程知识库', '文件预览', 'PDF', 'Markdown', '文档搜索', '正文', '预览', '高亮'],
  'steps': ['左侧选择课程或文件夹，右侧显示该层文件和下级文件夹。',
            '选择文件后使用预览入口或空格打开浮动预览；退出预览返回文件列表。',
            'PDF 搜索在正文文本层标注命中；Markdown、DOCX、PPTX 支持内嵌可视预览与文字搜索。',
            '搜索栏显示命中数量，并可前后定位命中；正文高亮用于发现匹配文字。'],
  'limits': '需要文件已下载；扫描 PDF 没有文本层时不能直接文字检索。Office 格式支持与转换结果以实际预览为准。',
  'modules': ['dashboard-web/src/components/FilePreviewDialog.tsx',
              'dashboard-web/src/components/PdfSearchPreview.tsx',
              'dashboard-web/src/components/OfficePreview.tsx']},
 {'id': 'knowledge',
  'title': '课程知识树与编译',
  'group': '学习',
  'entry': '工作台 → 课程知识库',
  'keywords': ['知识树', 'Wiki', '编译', '精炼', '索引', '知识库', '课程知识'],
  'steps': ['按学期和课程浏览资料与知识页面，查看转换、精炼总结和可读课堂 MD 的实际状态。',
            '问学习知识时助手浏览课程 Wiki，再读取相关 MD 或原课件核对正文。',
            '问本软件功能时读取应用指南，不把课程资料当作应用说明。'],
  'limits': '目录已就绪不等于编译已完成；部分完成的知识不能代表整门课程。',
  'modules': ['sjtu_learning_assistant/compiled_knowledge.py',
              'sjtu_learning_assistant/knowledge_wiki.py',
              'dashboard-web/src/components/KnowledgeCompilerView.tsx']},
 {'id': 'video',
  'title': '视频播放与字幕搜索',
  'group': '学习',
  'entry': '工作台 → 课程视频 → 选择课程和录像 → 学习工具栏的字幕搜索',
  'keywords': ['视频', '字幕', '播放器', '在线观看', '录像', '时间戳', '音量', '全屏'],
  'steps': ['选择课程和具体录像进行播放，加载时显示动态进度。', '当前字幕位于视频画面内下方；在讲义、字幕、课件上方的工具栏搜索关键词，命中文字会高亮。', '点击字幕段落或命中项可定位相应播放时间；字幕随播放同步。', '播放开始默认隐藏控件；鼠标操作可显示，停止操作3秒后渐隐，暂停时保持可见。↑/↓按5%调节音量；按住左右方向键变速时，↑/↓继续调整临时速度。', '打开 PPT 分屏后，课件按视频时间切页；可拖动课件正文或悬停出现的移动图标，从四边和四角独立调整宽高。悬停查看页码、时间和操作说明。'],
  'limits': '需要视频可播放且有字幕；未生成或读取失败时不能凭空提供字幕段落。',
  'modules': ['dashboard-web/src/components/VideosView.tsx',
              'dashboard-web/src/components/VideoTranscript.tsx',
              'dashboard-web/src/components/VideoSlidePane.tsx',
              'dashboard-web/src/components/VideoCaptions.tsx']},
 {'id': 'calendar',
  'title': 'Mac 日历与日程',
  'group': '学习',
  'entry': '工作台 → 日程 → Mac 日历右侧配置浮层',
  'keywords': ['日历', '日程', 'Mac', '苹果', '提醒', '双向同步', 'Windows', 'Outlook', '全天'],
  'steps': ['日程右上角切换日、周、月；全天事项显示在冻结区域，时间网格单独滚动。',
            '点击 Mac 日历右侧配置入口展开浮层，连接后授予系统日历完整访问权限。',
            '综合助手可读取系统日历与日程，也能创建或修改获授权的可写日历；日期时间必须带时区。',
            '在网格点击时间创建日程，默认半小时；当天 23:59/24:00 截止事项显示在全天区并标注截止时间。'],
  'limits': 'Mac 使用 EventKit；需连接和完整授权。Windows 当前不支持同等原生双向同步，使用已有本地日程/ICS 能力，不能声称已接入 Outlook。',
  'modules': ['dashboard-web/src/v2/Schedule.tsx',
              'dashboard-web/src/v2/nativeCalendar.tsx',
              'sjtu_learning_assistant/native_calendar.py']},
 {'id': 'tasks',
  'title': '会话中断与任务状态',
  'group': 'AI 助手',
  'entry': 'AI 助手 → 会话输入框 / 全部任务',
  'keywords': ['会话', '任务', '中断', '暂停', '停止', '感叹号', '完成度', '补充', '干预'],
  'steps': ['运行时输入框的发送位置切为停止；新增文字后可发送补充指令调整当前执行。', '左侧全部任务查看会话和执行状态；黄色感叹号表示任务未完成或出现问题。'],
  'limits': '中断不撤销已经执行的写入；未完成事项需按执行记录判断，不能把模型口头确认当作成功。',
  'modules': ['dashboard-web/src/components/AITaskState.tsx',
              'sjtu_learning_assistant/chat_steering.py',
              'sjtu_learning_assistant/agent_runtime/loop.py']},
 {'id': 'sync',
  'title': '同步与云盘下载',
  'group': '学习',
  'entry': '工作台 → 顶部 同步 / 交大云盘',
  'keywords': ['自动同步', '下载', '云盘', '同步'],
  'steps': ['顶部同步按钮展开单层滚动的同步面板。', '交大云盘下载进度从顶部下载入口打开，下载状态保留在该面板。', '设置 → 本地存储可选择归档与自动下载偏好。'],
  'limits': 'Canvas、邮箱、云盘依赖各自连接；日历授权单独配置。',
  'modules': ['dashboard-web/src/App.tsx', 'dashboard-web/src/components/SettingsView.tsx']},
 {'id': 'updates',
  'title': '检查更新与诊断',
  'group': '设置',
  'entry': '设置 → 软件更新 / 诊断与反馈',
  'keywords': ['更新', '升级', '版本', 'GitHub', '诊断', '反馈', '日志'],
  'steps': ['软件更新中检查新版，检测到符合条件的 GitHub Release 后进入下载更新流程。', '诊断与反馈可导出诊断包用于排查错误。'],
  'limits': '需要可用的版本资产和网络；同版本号本地部署不等于发布新的远端版本。',
  'modules': ['dashboard-web/src/components/SettingsView.tsx', 'sjtu_learning_assistant/update_service.py']},
 {'id': 'study-navigation',
  'title': '作业提交与消息',
  'group': '学习',
  'entry': '工作台 → 作业中心 / 消息',
  'keywords': ['作业', '提交', '消息', '邮件', '公告', '概览', '备份'],
  'steps': ['工作台左侧概览汇总学习状态；作业中心按课程和提交状态查看作业，打开作业详情进入提交操作。',
            '作业提交按 Canvas 支持的方式选择文本、网址或文件，检查内容后在提交确认窗口确认；提交结果需以 Canvas 验证为准。',
            '消息页面查看邮件、Canvas 公告和作业消息，支持筛选、搜索和详情；搜索词在正文高亮并自动定位，可用上下箭头逐个跳转。外链悬浮显示真实网址，点击确认后在浏览器打开。上方写邮件打开草稿，填写收件人、可选抄送与密送、主题和纯文本正文，确认邮件后再点击确认发送。关闭浮窗保留当前页面草稿。可添加附件或拖入文件，多选、移除及确认附件列表；支持文档、图片、音频、视频等原文件，最多20个且总大小20MB。',
            '邮件发送复用总设置中保存的交大邮箱密码，SMTP SSL 465；成功只表示已提交发件服务器，连接中断时检查发送状态，不能自动重发。AI 当前不开放自动发信工具。',
            '归档下载偏好在总设置 → 本地存储；邮件外部资源开关在总设置 → 通用。'],
  'limits': '作业提交需要 Canvas 连接及该作业允许的提交方式；外部工具和不允许在线提交的作业按实际页面提示操作。',
  'modules': ['dashboard-web/src/components/AssignmentsView.tsx',
              'dashboard-web/src/components/MessagesView.tsx',
              'dashboard-web/src/components/MailComposer.tsx']})

_FEATURE = re.compile(r"作业|提交|消息|邮件|公告|概览|归档|设置|快捷键|字号|字体|行号|外观|主题|深色|浅色|模型|tavily|mcp|skill|技能|工作区|文件|预览|pdf|word|ppt|docx|pptx|xml|字幕|视频|音量|全屏|日程|日历|提醒|知识库|知识树|同步|更新|诊断|助手|agent|会话|任务|下载|云盘", re.I)
_HELP = re.compile(r"在哪|哪里|哪儿|哪个位置|入口|路径|如何|怎么|怎样|如何使用|使用方法|教程|配置|是否支持|能不能|支持.{0,8}吗|找不到|设置不了|不能用|不生效", re.I)
_ARCHITECTURE = re.compile(r"(?:应用|软件|项目|app).{0,8}(?:架构|结构|模块|功能地图)|(?:架构|功能地图).{0,8}(?:应用|软件|项目)", re.I)
_RESEARCH = re.compile(r"^(?:请|帮我)?(?:在线(?:搜索|检索|查询)|联网(?:查|搜))|搜索.{0,8}(?:官网|文档)|网上", re.I)


def is_app_guide_question(text: str) -> bool:
    """仅路由应用操作问句，保留课程问答、实际文件/日历写入和公开研究。"""
    if _RESEARCH.search(text):
        return False
    if _ARCHITECTURE.search(text):
        return True
    if re.search(r"作业|邮件|消息|公告", text) and not re.search(r"在哪|哪里|哪儿|入口|路径|提交|配置|筛选|搜索|怎么用|如何使用|打开", text):
        return False
    return bool(_FEATURE.search(text) and _HELP.search(text))


def get_app_guide(query: str = "", section_id: str = "") -> dict:
    """按稳定节点 ID 或语义关键词获取有界说明；每次返回新副本。"""
    tree = [dict(id=row["id"], title=row["title"], group=row["group"], entry=row["entry"]) for row in GUIDE_ITEMS]
    selected = []
    if section_id:
        selected = [row for row in GUIDE_ITEMS if row["id"] == section_id]
        if not selected:
            raise ValueError("应用指南节点不存在，请使用返回的节点 ID。")
    elif query:
        lowered = query.casefold()
        scored = [(sum(len(word) for word in row["keywords"] if word.casefold() in lowered), index, row) for index, row in enumerate(GUIDE_ITEMS)]
        selected = [row for score, _, row in sorted(scored, key=lambda value: (-value[0], value[1])) if score > 0][:6]
    else:
        selected = [GUIDE_ITEMS[0]]
    return deepcopy(dict(status="ready", source="bundled_app_guide", version=__version__, revision=GUIDE_REVISION,
                         overview=APP_OVERVIEW, tree=tree, items=selected, count=len(selected),
                         note="只描述版本能力，未读取当前账号连接或任务状态。"))

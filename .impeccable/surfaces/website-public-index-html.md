---
version: 1
slug: "website-public-index-html"
primary_target: "website/public/index.html"
related_targets: ["website/public/learning-scenes.js","website/public/learning-scenes.css","website/public/boot.js","website/public/story-runtime.js","website/public/explore.js"]
---

## Direction contract

MODE: Persuade。访客先了解主要功能，再进入对应演示或选择桌面应用下载。

THESIS: 在主站既有黑白灰首末页中，以主要功能横向相册提供连续、可探索的产品入口。

OWN-WORLD: 这是主站既有视觉世界的局部扩展，沿用黑白灰、系统字体、背景曲线和首末下载布局。当前相册使用半透明白玻璃外框和半透明小画面，功能标题与说明通过文字大小和明暗区分；相册此前的浅灰内容面与上下线由当前玻璃规范覆盖，其他页面分隔保持原样。保留已有设计文件与桌面 App 的蓝色表面记录；本 brief 不重设 App 配色，不修订全库历史设计漂移。

STORY: 一张功能片展示一个主要能力及其真实演示样例，访客可横向翻片，或直接进入当前功能。相册包含 13 张片、12 个模块，AI 问卷与 Word 作品拆片。首屏默认学习概览，末页默认问卷试看；两处状态独立。功能片不是五主题菜单，不包含旧汇流 logo 或 1／2／3 编号步骤。

FIRST VIEWPORT: 主站标题与介绍保持原位置，相册位于介绍下方，下载渠道保持独立。桌面相册占用固定 256px，预览区 192px；不超过 760px 宽时固定 320px，预览区 244px。桌面小画面与功能文案左右排列，窄屏上下排列。控制行独立承载箭头、13 个位置点、自动开关和当前功能入口；长内容局部滚动或换行，切片不移动页面标题或下载区。

FORM: 横向单轨道翻片，400ms 过渡，默认每 5s 自动前进。过渡旧片隐藏并设为不可交互，结束或取消后清除副本。控制行 hover 与相册 focus 暂停自动翻片，小画面阅读视觉继续播放。手动关闭自动、后台、离屏、隐藏容器、页面挂起与减少动态效果执行硬暂停，同时停止轨道与小画面视觉；减少动态效果保留手动切片。

FINISH: 功能入口按下表定位 module 与 scene。成功进入后不残留加载提示，返回相册不显示旧成功或加载消息；失败保留明确原因。首末下载与原功能目录继续可用。样例保留公开问卷、历史回放、仿真输出和已嵌入文件的真实边界，不显示真实账号完成率或虚构效率指标。

## Current glass surface

相册稳定外框采用 rgba(255,255,255,.56) 的半透明白、18px backdrop-filter 背景模糊、14px 圆角及轻中性阴影，上下边框均为 0px。小画面采用 rgba(255,255,255,.38)，无边框；媒体缩略画面使用微透明灰。此规范覆盖此前浅灰底、白色实体小画面与上下细边界，不引入旧蓝色或黄色。背景模糊作用于外框后的画面，正文与轨道保持清晰，既有 256／320px 固定空间、JS、横滑与功能定位不变。

## Functional mapping

| 功能片 | module | scene |
|---|---|---|
| 学习概览（prepare） | overview | product-overview |
| 课程资料（reading） | materials | product-materials |
| 作业中心（assignment） | assignments | system-assignment-file |
| 问卷试看（outcome） | assistant | survey-story |
| AI 作品（artwork） | assistant | system-ai-artworks |
| 日程安排（calendar） | calendar | product-calendar-connect |
| 课程知识库（knowledge） | knowledge | product-knowledge |
| 消息与邮件（messages） | messages | system-mail-send |
| 文件分享（cloud） | cloud | workflow-cloud-share |
| 视频与字幕（media） | media | workflow-media-results |
| 网页与水源（web） | web | system-ai-community-sidebar |
| MCP 接入（mcp） | mcp | system-ai-mcp |
| 模型与语音（settings） | settings | system-settings-ai |

## Evidence and review boundary

视觉依据是用户提供的旧 logo 与五主题／编号步骤截图，以及本轮候选桌面截图 `browser_screenshots/44039794-cbfd-45f4-aa47-86738feebab4/feature-album-desktop.png`。独立审阅结论为 ship，仅覆盖此桌面画面：功能标题、样例、控制行和首屏下载操作层级清楚，无遮挡；黑白灰与既有背景保留。截图由本轮执行者捕获，审阅者只读比较图片，没有操作共享浏览器。结论不包含手机真机或末页视觉通过。

本次玻璃态截图 `browser_screenshots/44039794-cbfd-45f4-aa47-86738feebab4/feature-album-glass-desktop.png` 与此前灰底／上下线版本对比，独立结论为 ship：AI 作品片外框的透明层次与主站协调，上下线消失，小画面无边框，文字与控制行清晰，未见遮盖或突兀颜色。此次审阅仅覆盖该桌面截图的静态视觉；没有重新操作浏览器，不扩展为手机、末页、GPU 性能或全部 13 张片的玻璃态视觉验收。

本轮执行者已实测 5s 自动从 prepare 进入 reading、400ms 轨道变化、过渡副本清除，以及问卷进入／返回无残留提示。另对 320、390、768、1280、1470、1920px 六档宽度的全部 13 张卡执行 CSS 投影，切片前后相册高度、页面标题位置和下载区位置变化均为 0px。320／390px 档外框为 320px，其余档为 256px。这些结果是 CSS 投影，不是真机、硬件触摸或全部浏览器验收。

## Scope preservation

已有 `.impeccable/surfaces/dashboard-web-src-app-tsx.md` 记录蓝色 App 世界，`docs/development/DESIGN.md` 保留桌面 App 的现有 token 与历史增量。它们与本次主站表面具有不同目标和历史上下文，普通主站扩展保留这些文件。本轮只追加主站规范和本 brief，不创建替代全库设计世界，不修改旧记录或生成全库漂移修复。

## Glass release receipt

正式dc2760d、Product showcase 50709978727完整检查及部署success，六项资源指纹一致。本机1470×693刷新后无临时样式，首末相册rgba白.56、blur18px、上下边0和圆角14px。13卡12模块14屏、固定256px、无溢出、过渡归一与四下载白字通过。独立视觉ship仍仅覆盖AI作品桌面截图，未验证真机触控或GPU性能。


### 2026-12-21：底部短块动效

相册小画面底部使用（5）个固定（4×8px）的中性短块，上下错相移动，周期（1.25s）、相位间隔（150ms）；取消旧横线scaleX伸缩。只动画translateY与透明度，不改变外框、标题或下载位置。手动暂停、后台、离屏与减少动态效果停止短块；装饰容器aria-hidden，不代表任务进度。云端候选确认上下变化、尺寸和布局稳定、暂停及恢复；本机后台确认暂停行为。


### 2026-12-21：延长底部短块

最新样式覆盖此前5块及固定4px宽度：使用24块，底部区域左右留16px、最大220px，块宽按区域分配且动画期间不变；高度保持8px，仅translateY和透明度动画。保留玻璃、暂停、无障碍与固定内容空间。六尺寸13片CSS投影无越界和位置变化，云端候选上下跳动/暂停/恢复正常。


### 2026-12-21：对外自动相册

最新交互覆盖此前自动开关与hover/focus暂停规范：首末相册移除暂停/自动按钮，每5秒自动翻片，控制区鼠标停留或键盘焦点不停止，手动选择后重新开始周期。旧保存的auto:false恢复自动，按key保留片选择。左右箭头、圆点与当前功能入口保留，24短块与玻璃样式不变。后台、离屏、页面挂起与系统减少动态效果继续管理计时和动效；不显示控制暂停的入口。云端候选真实自动和功能跳转通过，六尺寸CSS投影无漂移或越界。


### 2026-12-21：切片律动及流线层次

新旧功能片的短块继承同一播放相位；整组在400ms横滑内轻抬4px后落回，完成与中断清理，过期取消回调不影响当前动画。日常24块/220px上下律动、自动轮播及无暂停按钮保留。首末墨流源alpha为.14/.105/.075/.065，功能页连接线opacity为.2且宽度仍.65px，原路径和文字避让不改。此条覆盖较浅线色；只提升背景层次，不新增颜色、logo或布局位移。

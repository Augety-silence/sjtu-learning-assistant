# SJTU UI 组件库

按需求文档的「已有前端 → Storybook → 共用主题与组件 → 产品演示」路线整理。当前作为学习助手的应用内组件库，应用版本保持 **2.1.4**。

## 使用

新页面从统一入口导入；旧组件路径已转导出同一实现，无需同时修改业务页面。

```tsx
import { Button, Field, Input, Dialog, Panel } from "@/ui";

<Field label="名称" hint="请输入显示名称" error={error} required>
  {(control) => <Input {...control} required value={name} onChange={e => setName(e.target.value)} />}
</Field>
<Button loading={saving} loadingLabel="保存中…">保存</Button>
<Dialog open={open} onOpenChange={setOpen} title="设置">内容</Dialog>
```

应用已加载 productionStyles，无需重复加载主题或覆盖用户主题偏好。新建独立预览入口时导入 `@/ui/styles`，设置 `document.documentElement.dataset.uiRelease = "2"`，调用 `applyThemeMode(mode)` 并在卸载时执行返回的清理函数。

## 组件契约

| 分类 | 组件 | 主要接口 |
| --- | --- | --- |
| 操作 | Button | variant、size、loading、disabled、原生按钮属性 |
| 输入 | Input、Field | 原生属性/ref、invalid；label、hint、error、render prop |
| 导航 | Tabs / List / Trigger / Content、FilterChip | Radix 受控/非受控标签；pressed、count |
| 信息 | MetaTag、StatusBadge、InfoTooltip | tone；提示的 label 和 children |
| 数据 | Table / Header / Body / Row / Head / Cell | 原生表格语义、溢出滚动与长文本 |
| 内容 | LoadingState、EmptyState、ErrorState、Section、Panel | 状态文案、异步重试、操作区域 |
| 弹层 | Dialog | open/onOpenChange、title、description、footer、initialFocusRef |
| 辅助 | LoadingSpinner、SelectionIndicator、SecretInput | 动效与减少动态效果；模拟输入显示/隐藏 |

Field 的 required 展示必填标记；原生 required 由具体控件传入。Dialog 是受控组件，不保存业务草稿。关闭时卸载内容，父组件可按业务需要保存草稿。

## 主题规范

`styles/tokens-design.css`、`tokens-features.css`、`tokens-monochrome.css`、`tokens-control-metrics.css` 从现有样式中提取 root 变量，保留条件、值与载入顺序。现有应用和 Storybook 使用同一个 `productionStyles.ts`。新增表单、面板和弹窗使用语义变量；现有组件的样式类保留兼容。

- 颜色：`--surface-page`、`--surface-subtle`、`--text-primary`、`--border-subtle`、`--action-primary`、`--status-*`。
- 字体：`--ui-font-sans`；字号标题 25px、正文 14px、说明 12px。
- 间距：`--ui-space-1/2/3/4/6` 对应 4/8/12/16/24px。
- 尺寸：标准控件 36px、紧凑控件 32px、行内控件 28px。
- 圆角：控件 7px、面板 10px、弹窗 12px；阴影 `--shadow-popover`。

当前面向单个 Web 产品，使用 CSS 变量。Reka 面向 Vue；Style Dictionary 与 Figma Code Connect 留给后续跨产品或设计稿映射需求。

## 预览与验证

在 `dashboard-web` 执行：

```sh
npm install --ignore-scripts
npm run storybook
npm run check-storybook
npm test -- src/test/ProductPreview.test.tsx src/test/ComponentLibrary.test.tsx --maxWorkers=1 --minWorkers=1
npm run build
npm run build-storybook
```

组件预览地址：`http://127.0.0.1:6006`。默认展示「实际产品 / 完整页面 / 01 概览与完整导航」。

## 实际产品与业务组件

完整页面直接使用生产 `App.tsx`、原有路由、V2Shell 侧栏和 `productionStyles.ts`，并覆盖概览、日程、消息、作业中心、课程资料、课程视频、交大云盘、课程知识库、AI 工作区、设置和校内网页 11 个主页面。可在完整应用内切换导航；独立页面故事便于比较布局。

业务组件目录展示真实消息双栏、云盘浏览、课程资料树、知识库阅读、AI 回复与工具执行卡、Activity 轨迹面板和文件修改差异。基础控件与这些页面继续共用组件实例和主题变量。原先独立模拟的日程页面已移除。

产品预览数据使用项目自编视觉夹具整理，包含同一课程的消息、作业、PDF 课件、合成视频、字幕和知识库条目。`product/PreviewBridge.ts` 替换预览 iframe 的服务 Bridge；Storage、会话、个人日程、文件夹、已读状态和文件修改状态只保存在内存中，切换故事或刷新后重置。预览不读取已有本机配置。未知操作返回明确错误。

可操作：主导航、消息筛选和已读、文件树与 PDF 预览、视频选择与播放和字幕/课件、云盘新建文件夹/重命名/删除/模拟分享、知识库目录/搜索/分页/阅读、个人日程编辑、新建 AI 会话/演示回复、外观和 AI 偏好设置、AI 修改差异与确认。

需要真实桌面环境的登录、发信、上传下载、外部网页、模型请求及系统文件操作仍在桌面应用运行；预览只展示相应入口。请勿将预览数据结果当成校园接口联调结果。

主题工具栏与应用共用浅色、深色、系统及 Aime 主题，尺寸工具可检查窄屏。完整 App 禁用自动 Docs，避免同一 iframe 同时挂载多份应用。基础组件文档保留。

Storybook 使用独立 Vite 配置，构建在 `storybook-static`；PDF 的字体/CMap/wasm 资源通过静态目录挂载到该输出，不改写应用 `dist`。遥测关闭，仅本地预览。

验证命令：`npm run check-storybook`、`npm test -- src/test/ProductPreview.test.tsx src/test/ComponentLibrary.test.tsx --maxWorkers=1 --minWorkers=1`、`npm run build`、`npm run build-storybook`。当前覆盖 11 个真实页面的首屏业务内容与接口、导航、已读、云盘创建弹窗、AI 发送、文件修改卡和预览隔离。

## 后续页面扩展

先用已有组件实现新页面，再为新增交互补默认、disabled、loading、error 与窄屏示例。跨两个产品复用时再拆 npm workspace 包，并将完整应用样式进一步缩减成独立组件主题。

参考项目：Storybook、Radix Primitives；使用现有组件实现与公开框架接口，没有照搬其他产品代码。


## 产品展示与实现映射（2026-12-08）

入口为 Storybook 的「产品展示 / 产品与组件」，展示页只挂载一份生产 App，切换课程资料、视频、日程、AI 工作区和消息场景。51条Story入口共用现有组件和生产主题。五类组件目录可搜索，每组提供预览及代码；源码直接读取本项目组件。

| Dela 已观察结构 | 本项目对应实现 |
| --- | --- |
| 主页交互区域与旁侧说明 | ProductShowcase、ProductPreview、生产 App |
| 五类目录、搜索、预览/代码 | ProductShowcase、@/ui、原始组件源码 |
| 按钮、表单、弹窗与反馈状态 | 本项目受控组件与既有状态API |
| Agent发送/停止及事件回读 | PreviewBridge、aiPreview内存任务及生产对话UI |
| 实际产品主题共享 | productionStyles、现有Storybook主题 |

参考实读：https://dela.changyo.me/ 与 https://dela.changyo.me/components 。本地浏览器实测Button计数0→1及预览/代码切换；公开Dela src/ui/README确认基础组件、Agent层和tokens职责。REA6.4.0实际分析发布chunk 0cz1d0mv5g_q7.js（112594字节），Evidence ev_9839ce07c2f4643d9e4e097188c979f2ed1ca4a726e04252646405fda77ee473。单chunk静态结果只有6个graph节点，动态模块关系未完整恢复；没有服务器源码、全部源映射或全部运行态证据，不能声称全站代码1:1还原。

修复演示版本为package实际版本、消息source_id回读、AI在途/停止/恢复及content_delta游标。新增8行为回归，关联28项及全量107文件778项通过；Storybook类型、lint368文件、生产构建和Storybook构建通过。宿主目录滚动不修改App路由hash；退出恢复宿主存储、桥接和主题。

公开展示运行合成数据与内存状态；真实授权、系统日历、Keychain、文件操作和模型请求沿用桌面环境。演示结果不作为真实校园联调结果。

GitHub Pages发布本仓库Storybook静态输出，前端测试、lint、类型及构建通过后部署；应用CI同步补充Storybook门禁。部署URL与浏览器截图按实际回执更新根README和交接。


第三轮发布复核修复预览退出丢失宿主history.state及已有data-product-preview标记。新增1项实际状态恢复回归，基线1 failed/4 passed，修后关联29项、前端全量107文件779项通过（55.27秒）。

REA追加完整发布资产10e3hixzufw28.js与05j7cwn_6n6rk.js共29195字节，Evidence ev_09383003452c1b8632e0510c7f4455fb87e3f10892a60654ee74680f9d016b10。普通静态字节观察可定位FeatureCard/FeaturesSection、DownloadButton和BackLink、减少动态效果分支、观察器disconnect及pointer/Escape监听释放。REA语义覆盖为unknown、1252项Unknown，未恢复Turbopack工厂和动态导入；2bes6f7l-e6b1.js只下载65708/103052字节，排除出成功证据。没有将静态推断表述成实际运行。

## 2026-12-09 全页面交互与动效本机验收

起点 `f388e4d94ac4abc0c645ca288c224b3002f4bb4f`；源码提交 `a5b41f358f1cabacd7ff6b9ec9f76ac74ece7331`。固定主仓库 `/Users/bytedance/Projects/sjtu-sso-2.1.0`、origin `https://github.com/Augety-silence/sjtu-learning-assistant.git`、分支 `aime/1796044800-sso-210` 保持。每个 Agent 实际五项 Git 核对，保留已有工作；共享索引、提交和文档由主 Agent 管理。维护 HEAD 为本节所在提交，完整身份由收尾 `git rev-parse HEAD` 回读定位。

新增 `tests/fixtures/product-gallery.html` 与 `product-page.html`，继续复用生产App、既有组件和主题；11完整页、3状态及24旧入口提供逐步点击/输入/播放反馈。Gallery可选390/768/1024/1280/1440宽度；缩放只作用展示舞台，实际iframe布局按所选视口计算。

`window.__SJTU_GALLERY__` 提供scenes、select、run、pause、snapshot，播放等待真实控件与状态；取消、切页和卸载抑制晚到写回。Storage、Bridge、导航与合成会话隔离；离线同源Blob文档在切页/重播/卸载释放，嵌套页同样释放。尊重减少动态效果，实际业务仍由桌面层执行。

最终冻结源码：前端 114 文件/868 项全部通过；lint 386 文件、TypeScript与生产构建、Storybook类型、exporter 6 项及diff检查通过。全量/静态检查源码指纹 `550c4085e087ef6ec08e7e19e88fe067a307afafd04115778e43b9812c93ac79`，日志位于 `/private/tmp/sjtu-ui-final-20261209/blob-final-summary.json`；构建使用隔离 HOME、空 envDir 与仓库外 outDir。111/854、112/862、112/863和113/865等中间结果分别保留，不归作最后新增代码结果。Python及其测试本批未改，未重跑后端；上一轮2956/936/1仅作为接续基线。

真实本机 Chrome：源码入口38/38和两种窄窗76/76对应离线Blob承载改造前，生产App/组件此后未变；最终Blob版单HTML另有38/38及390×600、768×500共76/76全部通过，严格对应06cfb6f产物。临时Vite停止后端口connect_ex=61，PDF、视频、AI对话与水源社区四条关键流程全部步骤再次通过，外部资源请求为0。主栏受控PointerEvent拖到左右、宽度340边界、取消恢复与cursor/userSelect清理均实际通过。 各页检查真实控件、输入回读、选中/展开/正文、错误和视口；PDF要求非白Canvas，视频要求实际加载并推进时间。媒体、社区与AI内容均为明确标注的自编合成数据，AI回复不调用真实模型。

唯一最终交互文件：`/Users/bytedance/Downloads/SJTU-页面交互与动效验收-20261209.html`，20454311字节，SHA256 `06cfb6fbdc260740ee59d3101870355c6bddde930bbee68e08194cef72fb590e`；与工作区交付文件逐字节一致。包含11完整产品页、3反馈状态及24旧专项入口；可逐页自动演示或直接点击、输入、暂停及重播。434内嵌资源逐字节审计，动态JS/CSS、视频、PDF字体/CMap与Worker资源均在HTML内。源码及170个内嵌文本资源秘密模式扫描通过，仓库8个非UTF-8文件和264个内嵌二进制资源未作文本秘密扫描。

本机file://自动导航明确返回url_not_allowed；没有更换浏览器引擎或绕过入口。最终验收使用同一单HTML原样本机加载，并在停止服务后完成关键流程，不将其记作file://直接自动导航成功。最终文件仍按用户指定HTML格式交付，位于下载目录。

正常安装应用仍为2.1.4、此前2795f4b生产基线，本轮没有实装新源码或更改登录配置；旧正常软件水源授权/付费模型验收不套用于本批。此轮属于macOS Chrome合成交互及受控DOM事件验收，不扩展到Windows、真实触屏、全部原生WebView或复杂Office实机。Office夹具展示自编笔记的实际差异，未声称复杂DOCX/PPTX全量渲染。遵循用户暂停云端要求，无fetch、push、GitHub/CI请求或部署；本批提交仅留本机，没有对应新CI。临时Vite已停止，浏览器会话已归还；收尾工作区以本机Git核对为准。后续实装和云端同步按用户新任务接续，版本与发行标签保持。


### 2026-12-09 HTML 显示纠错

源码 `f807b0d1c3084f59bce8356b604cb0106a2c868f` 修复交付宿主及旧独立组件页缺少样式标记、空白加载误判和可见错误反馈。旧06cfb6fb外层漏验已明确更正；最终49a58802单HTML在本机Chrome全新加载，38入口、76窄子视口、2窄宿主、3失败/恢复和停服务4流程全部通过。115文件/875项、lint387、TS/生产构建/Storybook通过；之后仅两exporter变化，前端指纹保持，最后exporter10/10通过。更新下载目录同名HTML，20,460,893字节，完整SHA与责任/证据见PROJECT_HANDOFF及ablation-regressions最新节。仍仅本地提交，暂停云端；版本2.1.4、正常App/真实登录保持，合成演示不代替真实校园授权验收。


### 2026-12-09 本地文件来源修复

源码 `4be61c6e2b5c113ae2212d593c4435517002a5e2` 修复用户实际49a58802文件的内部白屏：file主/嵌套页使用srcdoc继承来源，HTTP保留Blob；来源异常与加载/重试在预览区可见。新115文件/879项、lint387、TS/生产构建/Storybook和exporter11项通过，HTTP38入口/76窄视口回归通过；**真实file仍待用户刷新原文件确认**，不以HTTP或合成测试替代。截图中的下载文件已直接更新，最终SHA c5d4edd10383800d88a73048e414ee32b11ed320f4ac8282b77636fdadbe3b85。七个今日云端审计均已完成，无当前挂起；旧GitHub CI6成功/Mac取消，未重跑或推送。本批仅本机提交，正常App/版本/登录保持，责任及边界详见PROJECT_HANDOFF与ablation-regressions最新节。

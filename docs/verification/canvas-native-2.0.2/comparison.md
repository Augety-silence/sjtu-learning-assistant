# Canvas Helper 对比与本地重构

对比对象是仓库内精选的 SJTU Canvas Helper 参考包，固定提交为 `8f57a2b1c50998b4b2b7e53168824625d7e81b78`，共13个TS/TSX/Rust源码文件。包含预览、下载表格、事件、文件AI、Rust客户端与解析器；不包含上游所有代码和历史。

基线产品源码范围包含 `dashboard-web/src`、`sjtu_learning_assistant`、桌面入口和打包运行时hook，排除测试、第三方依赖、生成产物与参考目录。原始参考快照确实是完整保留的上游文件，有ORIGIN及MIT许可证；这是显式标注的调研材料，不是生产代码。

本次连续词法检查去除注释和空白，对相同词法序列使用40个token阈值；对归一化标识符和字面值的结构序列使用120个token阈值。未检出达到阈值的重复片段。结果说明本次范围未发现大段连续重复，不能证明所有历史代码均为独立创作，也不构成抄袭裁定。Rust到Python的算法相似还需按实现语义判断，不能用此扫描替代。

| 主题 | 相同点 | 参考包实现 | 本系统实现与差异 |
|---|---|---|---|
| 桌面架构 | 使用WebView与React | Tauri/Rust，MUI组件与Tauri命令/事件 | Python/pywebview，桌面桥接、本地SQLite、现有React组件 |
| 预览入口 | 统一预览多种文件 | preview_modal、DocViewer与BasicRenderers插件列表 | FilePreviewDialog/浮窗共用NativePreviewBody；以MaterialPreview内容类型分发 |
| PDF | 页面、文本层、缩放与容器尺寸变化 | react-pdf的Document/Page与模块worker，预览Blob | 直接使用pdfjs-dist本机引擎、文本搜索和高亮；独立取消及Blob释放，适配原生file页面 |
| Word/PPT | 借助第三方格式渲染库 | 注册外部/自定义渲染器，docx-preview依赖 | 本地DOCX/PPTX页面渲染，后端清理宏/外链/嵌入对象，隔离frame与CSP；本次修正Office内容类型 |
| Canvas | 课程、文件、作业等标准接口及Bearer鉴权 | Rust reqwest客户端，Canvas路径与请求模型 | Python httpx客户端/同步服务，分页上限、去重、ETag及同源凭据保护；标准API路径相同不等于源码复制 |
| 下载/同步 | 进度、失败与重试 | file_download_table组件内任务状态，Tauri进度，最多5次指数等待 | 本地归档及持久任务服务，跨页恢复、正文优先及内容恢复策略；进度不是由参考表格承载 |
| 文件AI | 文件内容供模型回答、流式结果 | file_ai_chat_modal与Tauri流事件；Rust PDF/DOCX文本解析 | 综合/资料库助手与AgentLoop、工具权限、敏感数据脱敏、配置确认及自动续接，Python媒体解析 |

共同的直接前端依赖是 React、React DOM、docx-preview、react-markdown、remark-gfm。使用同一个上游库不意味着两边业务源码相同；依赖许可继续分别保留。

本次重构包括：

1. `lib/nativePreview.ts`定义内容分发与资源身份，Office有明确类型，文本降级副本不受原PDF/Office名称误导。
2. `components/NativePreviewBody.tsx`供普通/悬浮窗口共用渲染入口，窗口只管理交互与显现。
3. `lib/useLocalPreviewSource.ts`管理异步解码、取消及Blob释放，晚到结果不回填新文件。
4. 参考包保持原样，README和第三方声明明确调研来源。没有把参考代码更换名称后宣称原创，也没有删除已有第三方库的许可。

此处“本地原生实现”指符合现有Python/pywebview内容协议的内部模块，窗口仍以WebView渲染；没有声称已经改成纯AppKit界面。

复现命令：`python scripts/audit_canvas_reference.py --output /tmp/canvas-reference-audit.json`。源码清单哈希与扫描结果保存在同目录的 before.json 和 after.json。前端/扫描回归与macOS真机渲染、冻结包、启动和安装结果以本目录最终JSON记录为准。


本轮完成了独立预览模块重构和 2.0.2 本地可回退安装。参考源码子集未检出达到阈值的大段连续重复；保留参考包原作者与 MIT 声明。完整前端 658 项通过，其后新增资源请求身份回归并定向执行 9 项通过；字体修正后 68 项相关前端测试通过。macOS 后端 44 项及 9 子测试通过。合成文本、Markdown、PDF、DOCX、PPTX 在两种宽度、两种主题、普通/悬浮窗口共 40 组原生检查通过。

追加修正：完整生产样式的级联和 PostCSS 前缀曾将 AI 菜单、设置分类、操作按钮覆盖为更大字号。生产界面与原生验收现共用 productionStyles 入口，并额外用生产构建的完整 CSS 验证和记录哈希。主导航、AI 菜单、会话标题、设置入口与设置分类统一 13px；连接卡标题 14px，状态和操作 13px；搜索设置 12px，分区标题 15px。对话正文与输入仍服从小/默认/大（14/15/17px）偏好，两种宽度和深浅主题实测通过，无横向溢出或 JS 异常。

独立评审关闭了 3 条 P2：预览 A→B→A 复用已撤销 Blob、设置按钮被全局 important 覆盖、验收脚本忽略 CSS 实际路径。分别以请求身份隔离、定向字号覆盖和严格解析路径/记录源哈希修复。最终安装核对主程序及 277 个前端文件一致，70,448 学习保护文件无变化，AI 已恢复，在途和排队为 0。固定 2.0.2，只做本地提交，不推送 GitHub、不发布新 Release；Windows 真机未验证。安装及回退位置见 installation.json。

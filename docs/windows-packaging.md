# Windows 打包与更新检查

当前发布目标：Windows 10/11 x64，安装器 EXE 和便携 ZIP。Windows 日程支持应用内个人日程及 ICS 导出；Apple EventKit 和 Outlook 双向同步不属于 Windows 已实现能力。

| 常见问题 | 本项目处理方式 | 验收入口 |
| --- | --- | --- |
| PowerShell 中文编码、脚本失败后仍继续 | 发行和构建全程 Python UTF-8，测试文件显式 UTF-8/LF；原生命令严格失败；npm 垫片显式检查退出码 | Windows preflight 完整测试、构建脚本 |
| 中文用户名、空格路径、长路径 | Path/结构化参数传递；PE 清单包含 longPathAware，用户数据存入 LocalAppData | 原生启动和便携包中文路径测试 |
| ZIP 遗漏隐藏资源 | Python 收录完整文件，CRC 与 SHA-256 回读后再生成最终 ZIP | package_windows_portable.py |
| WebView2 未安装或启动白屏 | 安装器检测机器/用户注册表并提供官方安装入口；便携版也需 WebView2 | 隔离冻结程序 startup 自检 |
| Office 模板、PDF 资源遗漏 | docx/pptx 实体模块和模板、PDF 静态资源随包收集 | Office 冻结回读、前端资源验证 |
| MCP 子进程编码或版本错配 | 知识服务验证动态版本、中文全文命中、只读权限；标准检索 MCP 检查独立运行 | verify_knowledge_mcp_bundle.py、check_packaged_mcp.py |
| FFmpeg 工具链或 DLL 缺失 | MSYS2 的实际 Bash 路径显式传入；源码构建专用 FFmpeg，静态系统依赖及媒体自检 | verify_ffmpeg.py |
| 升级时 EXE/DLL 被占用 | 助手从独立目录运行，等待原进程退出；Windows 32/33 短暂锁最多等待30秒 | 自动更新测试、原生启动清理门禁 |
| 更新后无法启动或权限不足 | 退出前验证新包与可写目录；替换失败恢复旧包，保留备份及卸载入口 | 启动自检、原子回退测试 |
| 原生启动自检进程不退出 | 关闭测试窗口、清理隔离目录并写完报告后结束冻结自检进程；保留真实退出码、原生启动、目录清理和资源摘要门禁 | frontend_self_test.py、原生启动验收 |
| 并发回归误报或工作线程遗留 | 事件屏障持续到断言完成；Windows 复制/扫描允许有界等待，收尾验证线程退出 | ASR 检查点并行导入测试 |
| Tavily 的 npx 找不到 | stdio 服务需另行安装 Node.js（含 npx）；可配置程序完整路径，应用不会把 CI 的 Node 安装冒充用户运行时 | MCP 服务重新连接 |
| 系统凭据或日历接口跨平台误用 | Windows 使用系统凭据后端及 tzdata，不导入 macOS GUI/EventKit | Windows spec 排除、日历及凭据测试 |

便携版必须完整解压后运行，不能在 ZIP 内启动。建议保存在当前用户可写的固定目录。安装版若安装到管理员目录，自动更新不能静默绕过系统权限，应通过安装器覆盖安装。长路径仍受 Windows 系统策略约束，应用清单不会擅自修改系统设置。

发行流水线先运行 Windows 全量测试，再原生构建 EXE、便携 ZIP、WebView2 启动、Office、MCP 和 FFmpeg 检查。macOS 与 Windows 都通过、下载的三个 GitHub 附件字节校验一致后，草稿才转为正式 Latest。CI 原生验收不等于已覆盖所有 Windows 用户机器、杀毒软件或企业策略。

本版修复以 2.0.5 为新补丁版本发布，2.0.1 标签与附件保留。应用检查到较新正式版本后自动下载并校验，数据和账号配置保持原位。

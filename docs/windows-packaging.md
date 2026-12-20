# Windows 打包与更新检查

当前发布目标：Windows 10/11 x64，安装器 EXE 和便携 ZIP。Windows 日程支持应用内个人日程及 ICS 导出；Apple EventKit 和 Outlook 双向同步不属于 Windows 已实现能力。

| 常见问题 | 本项目处理方式 | 验收入口 |
| --- | --- | --- |
| PowerShell 中文编码、脚本失败后仍继续 | 发行和构建全程 Python UTF-8，测试文件显式 UTF-8/LF；原生命令严格失败；npm 垫片显式检查退出码 | Windows preflight 完整测试、构建脚本 |
| Edge 提示“很少有人下载”、发布者未知 | 原生核对自身 EXE 和最终 Setup 的 Authenticode；有受信任证书时绑定发布者和时间戳，无证书明确标为未签名 | windows_release_signing.py、windows-download-trust.json |
| 中文用户名、空格路径、长路径 | Path/结构化参数传递；PE 清单包含 longPathAware，用户数据存入 LocalAppData | 原生启动和便携包中文路径测试 |
| ZIP 遗漏隐藏资源 | Python 收录完整文件，CRC 与 SHA-256 回读后再生成最终 ZIP | package_windows_portable.py |
| WebView2 未安装或启动白屏 | 安装器检测机器/用户注册表，缺少时运行随包且已验签的官方引导程序，复核失败则停止；便携版也需 WebView2 | 隔离冻结程序 startup 自检 |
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

## Windows 下载信任提示

Edge 的“很少有人下载”和“发布者未知”属于 SmartScreen 下载信誉与签名身份检查。构建、安装、SHA-256 校验通过不能替代受信任代码签名；有效签名也不能保证新版本没有信誉提示。[微软说明](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)明确区分发布者信誉和文件哈希信誉。::cite[1]

请从本项目 GitHub Release 下载，核对该版本的 `.sha256` 和 `windows-download-trust.json`。后者记录最终 Setup、便携 ZIP、包内主程序的摘要及真实签名状态；`publisher_verified: false` 表示未验证受信任发布者。便携 ZIP 同样可能受到系统检查，不作为绕过提示的方法。遇到“很少有人下载”时，仅在来源与摘要都已核对后按浏览器的“保留 → 显示详细信息 → 仍然保留”流程继续；不要关闭 SmartScreen。若出现明确恶意软件、签名无效或摘要不一致提示，应停止使用该文件。

构建默认使用 `SJTU_WINDOWS_SIGNING_MODE=unsigned`，不生成自签名证书，也不把它称为可信发行。有真实代码签名身份时，设置：

GitHub 的证书申请、专用签名 runner、仓库变量和完整验收步骤见[正式代码签名接入](windows-code-signing.md)。配置不完整时停止初始化，证书缺失或验签失败时停止打包。

```powershell
$env:SJTU_WINDOWS_SIGNING_MODE = "required"
$env:SJTU_WINDOWS_CERTIFICATE_SHA1 = "代码签名证书的40位SHA1指纹"
$env:SJTU_WINDOWS_PUBLISHER_SUBJECT = "该证书完整Subject"
$env:SJTU_WINDOWS_TIMESTAMP_URL = "http://timestamp.digicert.com"
# 可选：Windows SDK 中 signtool.exe 的完整路径。
$env:SJTU_WINDOWS_SIGNTOOL_PATH = "C:\Program Files (x86)\Windows Kits\10\bin\版本\x64\signtool.exe"
./scripts/build_windows_app.ps1
```

证书和私钥应由授权签名环境提供在当前用户的 `My` 证书存储，代码不导出私钥、不接受命令行密码。主 EXE 在原生验收和打 ZIP 前签名，Setup 在真实安装验收和生成最终摘要前签名。两者都使用 SHA-256、RFC 3161 时间戳，执行 `signtool verify /pa /all /tw` 及系统 Authenticode 检查；证书、发布者、时间戳不符或部分配置都会停止构建。[SignTool 官方文档](https://learn.microsoft.com/en-us/windows/win32/seccrypto/signtool)。::cite[11]

目前未配置受信任 Windows 代码签名证书的构建仍为未签名验证版，下载清单不会宣称消除 SmartScreen 提示。稳定使用同一发布者签名有助于形成可识别身份，但不能预先测量或保证微软文件信誉。

发行流水线先运行 Windows 全量测试，再原生构建 EXE、便携 ZIP、WebView2 启动、Office、MCP、FFmpeg、音频时长和真实 Setup 安装检查。双端同一提交均通过后，按[正式发行流程](development/releasing.md)核对候选资产与校验文件。默认发行从草稿发布；本轮用户授权的 2.1.5 同版本替换先持久备份旧资产，再通过精确 tag 租约和逐资产校验完成。CI 原生验收不等于已覆盖所有 Windows 用户机器、杀毒软件或企业策略。

当前开发基线为 2.1.7，正式发行与临时验证版以对应 GitHub Release 为准。失败重试不递增版本；相同版本不保证自动更新入口提示升级，可重新下载覆盖安装，数据与账号配置保持原资料线。兼容根因与防复发措施见[Windows 兼容性记录](development/windows-compatibility.md)。

## 历史版本约定

2026-11-30 曾将本机修复作为 2.0.3 候选，之前 2.0.2 作为补丁发行。下述历史约定不作为当前发布操作：当时候选未正式发布时允许按旧对象租约更新，已正式发布的历史版本保留。当前同版本替换范围仅为用户明确授权的 v2.1.5，其他历史发行保留。

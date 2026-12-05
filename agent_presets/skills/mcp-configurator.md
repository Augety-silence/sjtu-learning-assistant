---
name: mcp-configurator
description: 通用 MCP-connect 配置技能，读取用户现有配置、适配标准 JSON、绑定本机凭据、下载与安装配置包、保存和验证任意 MCP 服务。适用于下载ZIP、解压、安装、设置环境变量、登录获取key，以及添加、导入、接入、修复飞书/Lark、腾讯文档、Tavily、GitHub、文件系统、Python、HTTP/SSE 及其他服务，无需指定技能或逐步指导。
author: "zhoujirui"
---

# MCP-connect

用户要配置本应用时直接执行。AI 配置入口新建独立会话并预填通用提示，用户发送后开始；不继承原对话任务、草稿或临时密钥引用。

1. get_mcp_config 读取实际配置及本会话凭据引用；复用已有服务名和本机启动程序完整路径，不删除其他服务。
2. 有 JSON 按字段适配；有服务名按需读取实例；有官方文档用 read_mcp_setup_doc 读取公开 HTTPS 正文。未知服务不发明包名、密钥字段或 OAuth 地址，只补充会影响接入的缺失信息。
3. 提供 ZIP 或安装链接时，实际调用 download_mcp_package；需要浏览器登录态或指定内置浏览器时 browser=true，也可 campus_web_download。在 read_mcp_package_file 中读取SKILL、README、安装脚本，再用 install_mcp_package 导入技能或解压服务文件；env放本机引用并加密保存，供本机技能进程读取。上游要求另一个主机的安装脚本时，适配到本应用管理器，先完成可执行的下载/导入工作，不泛泛拒绝。
4. 选择 stdio、HTTP 或 SSE。用 list_skill_files、read_skill_file 读取此包的参考；可调用 run_skill_script 运行模板生成与配置检查，不安装另一份客户端。
5. 使用本机会话的 masked_config 引用保存 env/headers，官方要求参数凭据时放入对应密钥参数。save_mcp_config 在本机恢复原值并加密保存，模型与历史不接触原值。已有持久凭据可在新会话重新取得引用。
6. 接入请求直接保存并 verify_mcp_service；条件具备时 probe=true 做一次最小只读验证，必要时提供真实 tool 和 arguments。不因连接通过就宣称业务 API 已验证，不为验证扩大权限。只要求保存模板时保留空凭据并说明待配置。
7. 按回执给出服务名称、保存/连接/业务验证状态和具体缺项。用户授权、key、token缺失时给出已查证的官方教程链接、登录/获取入口和简短步骤，优先使用 get_mcp_config 的 credential_guides 或参考；未知服务先读取官方文档，不猜链接。文档权限或工具权限缺失时说明具体缺项，不重新问导入目标，不把“不能点击界面”当成没有配置能力。

技能 id 为 builtin-mcp-configurator；不用手动勾选才能触发。界面保持简洁，实例留在包内按需读取。

- [常用服务实例](references/common-services.md)：飞书、Lark、腾讯文档、Tavily、GitHub、文件系统等；服务说明和标准配置保存在 [实例数据](references/common-services.json)。
- [本应用接入契约](references/configuration-patterns.md)：字段、传输、凭据及工具验证适配。
- [安装与凭据获取](references/install-and-auth.md)：ZIP安装、本机环境变量、官方授权教程及腾讯文档两种token。
- [状态与排错](references/troubleshooting.md)：缺凭据、OAuth、依赖、权限和业务验证失败。
- [生成模板](scripts/make_config.py)：--example feishu（或其他实例名），只生成一个空凭据配置。
- [检查配置](scripts/check_config.py)：--json 传入标准 JSON 或本机会话引用；检查结构、依赖和缺项，不保存、不联网、不输出密钥。

OAuth 是否可自动进行以主机和上游实际支持为准；飞书应用身份、用户身份、腾讯文档空间 token 等不能互相替代。配置 MCP 不授予发消息、上传项目或更改其他客户端的权限。

# 下载、安装与凭据获取

安装流程：download_mcp_package → read_mcp_package_file → install_mcp_package → save_mcp_config（服务文件包需要）→ verify_mcp_service。浏览器下载用 browser=true，复用应用内WKWebView登录态，完成后返回本机文件引用和SHA256。手动点击网页下载仍可用原生保存对话框。

kind=auto自动识别；skill导入SKILL.md、参考及脚本，archive将服务文件解压到本机配置包目录，返回真实路径。下载/解压不执行任意setup脚本。对已提供安装目标的请求直接完成这些动作，再根据审阅的实际启动方式配置stdio；尚缺工具链或特殊系统安装步骤时报告具体依赖。npx可通过用户要求的MCP启动流程安装服务，不向用户声称只能手动操作。

env中密钥使用本会话引用，原值存入本机加密库并注入获准运行的技能进程；不是将引用字符串设置为密钥。环境变量按服务/技能保存，适用于Finder启动及重启，不写Shell全局配置。输出脱敏。

## 腾讯文档

官方技能包 https://cdn.addon.tencentsuite.com/static/tencent-docs.zip 包含setup.sh和参考，原脚本为mcporter主机。本应用导入后直接适配已有MCP管理器，注册tencent-docs、slide-mcp、doc-mcp、sheet-mcp、form-mcp五个远程服务，不执行上游setup.sh。

- 技能说明与配置教程：https://docs.qq.com/open/document/mcp/skill/
- 个人版授权/获取token：https://docs.qq.com/scenario/open-claw.html?nlc=1；用QQ或微信在官方页面完成授权，将token填入本应用本机配置输入，保存为TENCENT_DOCS_TOKEN。
- 空间token官方教程：https://docs.qq.com/open/document/mcp/get-token/；进入https://docs.qq.com/desktop/wikispace选空间，右上角≡ → 使用MCP → 获取MCP token，资格以实际页面提示为准。

空间token与个人版token不要混用；不能把已有未知类型Authorization自动复制到五个个人版服务。没有明确个人token时保留现有服务并安装空模板，提示个人授权教程；有token后连接并核验真实工具。安装成功不等于鉴权或业务查询通过。

## 其他常见服务

| 服务 | 官方教程 | 获取入口与操作 |
| --- | --- | --- |
| 飞书 | https://github.com/larksuite/lark-openapi-mcp/blob/main/docs/usage/configuration/configuration-zh.md | https://open.feishu.cn/app 登录选择应用，凭证与基础信息取得APP_ID/APP_SECRET；用户身份按官方OAuth说明授权 |
| Lark | https://github.com/larksuite/lark-openapi-mcp/blob/main/docs/usage/configuration/configuration.md | https://open.larksuite.com/app 选择国际版应用并配置对应凭据和权限 |
| Tavily | https://docs.tavily.com/documentation/quickstart | https://app.tavily.com/ 登录控制台创建/复制API key |
| GitHub | https://github.com/github/github-mcp-server | https://github.com/settings/personal-access-tokens 按官方服务选择OAuth或最小所需权限的PAT |

需要key时最终回复至少给出官方教程链接、获取入口、下一步填入的字段，不能只有“请提供密钥”。未知服务用read_mcp_setup_doc读取官方说明后提供真实链接；上游授权需要用户本人完成时，先安装/保存可完成的内容，再给准确入口。

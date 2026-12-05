# 常用接入实例

按用户指定平台选择一个实例；不批量添加示例。实例参数保存在 common-services.json，make_config.py 按名称生成标准 JSON，凭据均为空值。

| 实例名称 | 方式 | 关键适配 |
| --- | --- | --- |
| feishu | npx stdio | APP_ID、APP_SECRET；应用身份与用户身份分开核验 |
| lark | npx stdio | 国际域名及对应应用凭据 |
| tencent-docs | HTTP | 腾讯文档空间的 MCP token，Authorization 格式核对官方说明 |
| tencent-docs-skill | ZIP技能 + HTTP | 个人版授权token，本机TENCENT_DOCS_TOKEN及五个品类服务 |
| tavily | npx stdio | TAVILY_API_KEY；验证一次搜索 |
| tavily-http | HTTP | 远程鉴权请求头 |
| github | HTTP | GitHub 官方服务，PAT 权限应满足具体工具 |
| filesystem | npx stdio | 仅用户指定文件夹，替换示例路径 |
| memory | npx stdio | 记忆存储；写入权限不能当成只读 |
| fetch | uvx stdio | 本机 uvx 和网络可达性 |
| python | Python stdio | 实际解释器和服务脚本绝对路径 |
| http | HTTP | 自建或其他供应商 URL，按文档决定鉴权 |
| sse | SSE | 旧式 SSE 端点，不猜测地址 |

飞书优先使用官方支持的环境变量，避免将密钥硬编码在 args；个人资料需要对应用户访问令牌或官方 OAuth，应用身份不代表用户身份。需要开启 OAuth 时核对服务自身的回调配置和主机能力，不能用交大的网页登录态替代飞书授权。

腾讯文档 MCP token 与 OpenAPI 的 Access-Token、Client-Id、Open-Id 组合不同；按当前空间的 MCP 配置获取 token，不混用其他接口凭据。官方工具说明为 https://docs.qq.com/open/document/mcp/tool-introduce/，token 说明为 https://docs.qq.com/open/document/mcp/get-token/。

GitHub 官方说明为 https://github.com/github/github-mcp-server；配置服务不包含上传本项目、创建 Release 或发送消息的授权。用户不要求此服务时不配置。

其他服务：有 JSON 就按实际字段接入，有文档就读取官方文档。Notion、Slack、数据库和云平台等不受本实例名单限制；不要凭平台名发明包名、环境变量或 OAuth 地址。

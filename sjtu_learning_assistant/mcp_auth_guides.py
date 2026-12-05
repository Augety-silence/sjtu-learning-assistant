"""缺少MCP凭据时返回官方教程；个人授权与空间token分别说明。"""

GUIDES = {
    'tencent-docs': {
        'official_tutorial': 'https://docs.qq.com/open/document/mcp/skill/',
        'login_or_key_url': 'https://docs.qq.com/scenario/open-claw.html?nlc=1',
        'steps': ['使用QQ或微信在官方页面登录并完成授权，获取个人版token。',
                  '在本应用配置会话粘贴token，本机保存为TENCENT_DOCS_TOKEN并绑定MCP请求头。'],
        'space_token_tutorial': 'https://docs.qq.com/open/document/mcp/get-token/',
        'space_token_steps': ['进入https://docs.qq.com/desktop/wikispace并选择目标空间。',
                              '右上角≡ → 使用MCP → 获取MCP token；以官方页面实际资格提示为准。'],
        'distinction': '空间token用于空间API；ZIP技能的个人授权token和品类接口需按对应官方说明配置。不要混用。',
    },
    'feishu': {
        'official_tutorial': 'https://github.com/larksuite/lark-openapi-mcp/blob/main/docs/usage/configuration/configuration-zh.md',
        'login_or_key_url': 'https://open.feishu.cn/app',
        'steps': ['在飞书开放平台登录并选择应用，在凭证与基础信息取得App ID和App Secret。',
                  '按目标文档配置应用权限与可访问范围；需要用户身份时按官方OAuth教程授权。'],
    },
    'lark': {
        'official_tutorial': 'https://github.com/larksuite/lark-openapi-mcp/blob/main/docs/usage/configuration/configuration.md',
        'login_or_key_url': 'https://open.larksuite.com/app',
        'steps': ['登录Lark开发者平台选择应用，取得对应环境的App ID和App Secret。',
                  '按官方配置说明选择应用或用户身份、权限和国际版域名。'],
    },
    'tavily': {
        'official_tutorial': 'https://docs.tavily.com/documentation/quickstart',
        'login_or_key_url': 'https://app.tavily.com/',
        'steps': ['登录Tavily控制台，创建或复制API key。', '在本应用配置会话填写TAVILY_API_KEY，再验证搜索。'],
    },
    'github': {
        'official_tutorial': 'https://github.com/github/github-mcp-server',
        'login_or_key_url': 'https://github.com/settings/personal-access-tokens',
        'steps': ['按官方服务说明选择OAuth或个人访问令牌。', '令牌仅授予目标仓库和任务需要的权限，再填写本应用鉴权配置。'],
    },
}


def credential_guide(identity):
    name=identity.lower()
    key='tencent-docs' if name in {'slide-mcp','doc-mcp','sheet-mcp','form-mcp'} or 'tencent' in name else next(
        (k for k in GUIDES if k in name),None)
    return GUIDES.get(key, {})

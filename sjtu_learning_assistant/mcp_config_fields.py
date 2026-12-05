"""MCP 参数中的凭据位置识别；只解析配置，不执行命令。"""
import re

PLACEHOLDERS = frozenset({'你的密钥', 'your-api-key', 'your-api-key-here', '<your-api-key>',
                          'your_secret', 'your_app_secret', 'your_token', 'YOUR_TOKEN',
                          'YOUR_API_KEY', 'YOUR_APP_SECRET'})


def secret_option(value):
    if value in ('-s', '-u'):
        return True
    if not isinstance(value, str) or not value.startswith('--'):
        return False
    name = re.sub(r'[^a-z0-9]', '', value[2:].split('=', 1)[0].lower())
    return name.endswith(('apikey', 'secret', 'secretkey', 'token', 'password', 'passwd', 'credential'))


def credential_args(args):
    """返回 (下标, 参数前缀, 值)，支持 --token=x 和 --token x。"""
    if not isinstance(args, list):
        return []
    result = []
    for index, value in enumerate(args):
        if not isinstance(value, str):
            continue
        flag, separator, secret = value.partition('=')
        if secret_option(flag):
            if separator:
                result.append((index, flag + '=', secret))
            elif index + 1 < len(args) and isinstance(args[index + 1], str):
                result.append((index + 1, '', args[index + 1]))
    return result


def empty_credential(value):
    return not value.strip() or value in PLACEHOLDERS or value.strip().lower() in ('bearer', 'basic')

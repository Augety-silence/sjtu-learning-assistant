"""问卷文本边界：题目备注是纯文本，选项信息只放在选项中。"""
import html
import re


def plain_text(value):
    text = str(value)
    for _ in range(2):
        text = html.unescape(text)
    text = re.sub(r'<(script|style)\b[^>]*>.*?</\1\s*>', '', text, flags=re.I | re.S)
    text = re.sub(r'<br\s*/?>|</(?:p|div|li|h[1-6])\s*>', '\n', text, flags=re.I)
    text = re.sub(r'</?(?:p|div|span|strong|em|b|i|u|ul|ol|li|h[1-6]|a|img)\b[^>]*>', '', text, flags=re.I)
    text = re.sub(r'[\u200b-\u200d\u2060\ufeff]', '', text)
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('**', '').replace('```', '')
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def choice_details(description, choices):
    """仅搬移能与选项逐字对应的行；无法确定的场景说明原样保留。"""
    updated = list(choices)
    remaining = []
    for line in description.splitlines():
        matched = False
        for index, choice in enumerate(choices):
            compact = re.sub(r'\s+', '', choice)
            content = re.sub(r'\s+', '', line)
            if not compact or not content.startswith(compact):
                continue
            suffix = content[len(compact):]
            if suffix and suffix[0] not in '（(:：':
                continue
            # 保留选项解释，同时去掉备注区里重复的一整行选项。
            updated[index] = line.strip()
            matched = True
            break
        if not matched:
            remaining.append(line)
    return '\n'.join(remaining).strip(), updated

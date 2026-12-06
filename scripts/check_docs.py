#!/usr/bin/env python3
"""核对当前维护文档的本地链接与发行版本；历史证据不作当前文档门禁。"""
from pathlib import Path
import json
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sjtu_learning_assistant import __version__


def main():
    docs = [ROOT / name for name in (
        'README.md', 'CONTRIBUTING.md', 'PROJECT_HANDOFF.md',
        'STUDENT_PRODUCT_ROADMAP.md', 'docs/README.md',
        'docs/releases/README.md', 'docs/archive/README.md',
        f'docs/releases/v{__version__}.md',
    )]
    for directory in ('docs/user-guide', 'docs/development'):
        docs.extend(sorted((ROOT / directory).glob('*.md')))
    errors = []
    count = 0
    for path in docs:
        if not path.is_file():
            errors.append(f'缺少当前文档：{path.relative_to(ROOT)}')
            continue
        text = re.sub(r'```.*?```', '', path.read_text(encoding='utf-8'), flags=re.S)
        for match in re.finditer(r'!?\[[^\]\n]*\]\((<[^>\n]+>|[^)\s]+)(?:\s+[^)\n]*)?\)', text):
            target = match.group(1).strip('<>')
            url = urlsplit(target)
            if url.scheme or target.startswith(('#', '/')):
                continue
            relative = unquote(url.path)
            if not relative:
                continue
            destination = (path.parent / relative).resolve()
            count += 1
            if not destination.is_relative_to(ROOT) or not destination.exists():
                errors.append(f'{path.relative_to(ROOT)}：链接不存在 {relative}')
    package = json.loads((ROOT / 'dashboard-web/package.json').read_text())
    lock = json.loads((ROOT / 'dashboard-web/package-lock.json').read_text())
    if not package['version'] == lock['version'] == lock['packages']['']['version'] == __version__:
        errors.append('Python、前端 package 与 lock 根包版本不一致')
    for name in ('README.md', 'PROJECT_HANDOFF.md', 'docs/README.md'):
        if __version__ not in (ROOT / name).read_text():
            errors.append(f'{name} 没有当前版本 {__version__}')
    if errors:
        print('\n'.join(errors), file=sys.stderr)
        return 1
    print(f'当前文档 {len(docs)} 份，本地链接 {count} 项和版本 {__version__} 校验通过。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

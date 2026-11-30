"""比较产品源码与仓库内固定版本的 Canvas Helper 参考包，不作法律结论。"""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

REFERENCE_PATH = Path('docs/sjtu-learning-assistant-file-capability-plan/reference/SJTU-Canvas-Helper')
REFERENCE_REVISION = '8f57a2b1c50998b4b2b7e53168824625d7e81b78'
LEXEMES = re.compile(
    r'''(?P<comment>/\*[\s\S]*?\*/|//[^\n]*)|(?P<string>"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|`(?:\\.|[^`\\])*`)|(?P<id>[^\W\d]\w*)|(?P<number>\d+(?:\.\d+)?)|(?P<op>[^\s])'''
)
PYTHON_LEXEMES = re.compile(
    r'''(?P<comment>\#[^\n]*)|(?P<string>"""[\s\S]*?"""|\x27\x27\x27[\s\S]*?\x27\x27\x27|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*')|(?P<id>[^\W\d]\w*)|(?P<number>\d+(?:\.\d+)?)|(?P<op>[^\s])'''
)
KEYWORDS = set('import from as type export default const let var function return if else async await void class new public private def with for in try catch finally raise None True False null true false use pub fn impl mut struct match Some Ok Err self Self'.split())


def lex_source(path: Path) -> tuple[list[str], list[str], list[int]]:
    text = path.read_text(encoding='utf-8-sig')
    breaks = [m.start() for m in re.finditer('\n', text)]
    exact, shape, lines = [], [], []
    scanner = PYTHON_LEXEMES if path.suffix == '.py' else LEXEMES
    for token in scanner.finditer(text):
        kind = token.lastgroup
        if kind == 'comment':
            continue
        value = token.group()
        if kind == 'string':
            value = 'STR:' + value[1:-1]
        exact.append(value)
        shape.append('ID' if kind == 'id' and value not in KEYWORDS else 'STR' if kind == 'string' else 'NUM' if kind == 'number' else value)
        lines.append(bisect.bisect_left(breaks, token.start()) + 1)
    return exact, shape, lines


def find_blocks(reference: dict, runtime: dict, *, mode: str, seed: int, minimum: int) -> list[dict]:
    """匹配连续词法序列；结构匹配只用于列出人工检查候选。"""
    column = 0 if mode == 'exact' else 1
    index = defaultdict(list)
    for name, values in reference.items():
        sequence = values[column]
        for offset in range(len(sequence) - seed + 1):
            index[tuple(sequence[offset:offset + seed])].append((name, offset))
    results = []
    for name, values in runtime.items():
        sequence = values[column]
        for offset in range(len(sequence) - seed + 1):
            for ref_name, ref_offset in index.get(tuple(sequence[offset:offset + seed]), ()):
                other = reference[ref_name][column]
                if offset and ref_offset and sequence[offset - 1] == other[ref_offset - 1]:
                    continue
                count = seed
                while offset + count < len(sequence) and ref_offset + count < len(other) and sequence[offset + count] == other[ref_offset + count]:
                    count += 1
                if count < minimum:
                    continue
                results.append(dict(mode=mode, runtime=name, reference=ref_name, tokens=count,
                                    runtime_lines=[values[2][offset], values[2][offset + count - 1]],
                                    reference_lines=[reference[ref_name][2][ref_offset], reference[ref_name][2][ref_offset + count - 1]]))
    return sorted(results, key=lambda row: row['tokens'], reverse=True)


def audit(root: Path) -> dict:
    reference_root = root / REFERENCE_PATH
    reference_files = sorted(p for p in reference_root.rglob('*') if p.suffix in {'.ts', '.tsx', '.rs'})
    if not reference_files:
        raise ValueError('没有找到仓库内的 Canvas Helper 参考源码。')
    runtime_files = sorted(p for base in (root / 'dashboard-web/src', root / 'sjtu_learning_assistant', root / 'packaging/runtime_hooks')
                           for p in base.rglob('*') if p.suffix in {'.py', '.ts', '.tsx', '.js'} and '/test/' not in p.as_posix() and '.test.' not in p.name)
    if (root / 'desktop_app.py').is_file():
        runtime_files.append(root / 'desktop_app.py')
    reference = {p.relative_to(reference_root).as_posix(): lex_source(p) for p in reference_files}
    runtime = {p.relative_to(root).as_posix(): lex_source(p) for p in runtime_files}
    matches = find_blocks(reference, runtime, mode='exact', seed=20, minimum=40)
    matches += find_blocks(reference, runtime, mode='shape', seed=60, minimum=120)
    reference_package = json.loads((reference_root / 'package.json').read_text())
    runtime_package = json.loads((root / 'dashboard-web/package.json').read_text())
    shared = sorted(set(reference_package['dependencies']) & set(runtime_package['dependencies']))
    return dict(reference_revision=REFERENCE_REVISION, reference_source_files=len(reference_files), runtime_source_files=len(runtime_files),
                reference_scope='仅仓库内精选参考包，未覆盖上游完整仓库与历史',
                method='去注释/空白后的连续词法序列≥40；标识符/字面值归一化后连续序列≥120。结果是人工核对线索，不证明独立创作，也不裁定抄袭。',
                matches=matches, shared_direct_dependencies=shared,
                runtime_manifest={p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in runtime_files},
                reference_manifest={p.relative_to(reference_root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in reference_files})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({key: value for key, value in report.items() if not key.endswith('_manifest')}, ensure_ascii=False))


if __name__ == '__main__':
    main()

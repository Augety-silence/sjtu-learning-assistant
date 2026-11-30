"""源代码比对必须能检出复制、改名片段，并忽略注释中的假命中。"""
import importlib.util
from pathlib import Path

script = Path(__file__).resolve().parents[1] / 'scripts/audit_canvas_reference.py'
spec = importlib.util.spec_from_file_location('canvas_reference_audit', script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_detects_exact_and_identifier_renamed_sequences(tmp_path):
    reference = tmp_path / 'reference.ts'
    copied = tmp_path / 'copied.ts'
    renamed = tmp_path / 'renamed.ts'
    # 不重复的足够长表达式，避免只是在比较标点和循环模板。
    reference.write_text('export function calculate(input) {\n' + '\n'.join(f'const step{i} = input.value{i} + {i};' for i in range(35)) + '\nreturn step34;\n}')
    copied.write_text('// header changed\n' + reference.read_text().replace(' ', '  '))
    renamed.write_text(reference.read_text().replace('calculate', 'process').replace('input', 'source').replace('step', 'value'))
    refs = {'reference.ts': module.lex_source(reference)}
    exact = module.find_blocks(refs, {'copied.ts': module.lex_source(copied)}, mode='exact', seed=20, minimum=40)
    structural = module.find_blocks(refs, {'renamed.ts': module.lex_source(renamed)}, mode='shape', seed=60, minimum=120)
    assert exact and exact[0]['tokens'] > 200
    assert structural and structural[0]['tokens'] > 200
    assert exact[0]['runtime_lines'][0] == 2


def test_comments_are_ignored_and_string_urls_are_preserved(tmp_path):
    path = tmp_path / 'example.ts'
    path.write_text('/* repeated fake code */ const url = "https://example.test/#fragment"; // unrelated\n')
    exact, _, _ = module.lex_source(path)
    assert 'repeated' not in exact
    assert 'STR:https://example.test/#fragment' in exact
    python = tmp_path / 'example.py'
    python.write_text('url = "https://example.test/#fragment" # comment\n')
    exact, _, _ = module.lex_source(python)
    assert 'comment' not in exact
    assert 'STR:https://example.test/#fragment' in exact

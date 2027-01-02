"""Selected-file recovery, coordinated under the existing course compiler lock."""
from __future__ import annotations
import json
from pathlib import Path
from .document_text import DocumentTextError, extract_document
from .knowledge_documents import MAX_COMPILED_TEXT_CHARS, digest, safe_destination


def issue_items(state):
    result = []
    for relative, item in state.get('items', {}).items():
        if item.get('status') == 'missing':
            continue
        recovery = item.get('last_recovery') if isinstance(item.get('last_recovery'), dict) else None
        if item.get('status') in ('completed', 'retained') and (not recovery or recovery.get('status') != 'completed'):
            continue
        if (item.get('status') == 'source_only' and item.get('text_ready') is True
                and item.get('local_only') is True and not recovery
                and '压缩比' in str(item.get('error', ''))):
            continue
        if item.get('status') not in ('failed', 'pending', 'source_only') and not item.get('auto_paused') and not recovery:
            continue
        if item.get('status') == 'pending' and not item.get('error') and not item.get('auto_paused') and not recovery:
            continue
        reason = '课件已恢复，完整 Markdown 已保存。' if item.get('status') == 'completed' else item.get('error') or (item.get('diagnosis') or {}).get('reason') or '多模态复核尚未完成。'
        if item.get('status') == 'completed':
            advice = '可在课程资料中查看恢复后的 Markdown。'
        elif item.get('status') == 'source_only':
            advice = '已保存可阅读原文；图表、公式和视觉复核仍待处理。'
        elif '压缩比' in reason:
            advice = '压缩包安全校验未通过。请重新导出 PDF，或导入核对过的 Markdown。'
        elif '100 MiB' in reason:
            advice = '原件继续保留，超大 PPTX 仅提取静态文字。视觉复核需拆分原件。'
        elif '超时' in reason:
            advice = '上次请求结果不确定。重试会保留检查点，未返回的请求可能再次计费。'
        elif '人工' in reason or '损坏' in reason:
            advice = '先检查已有稿和检查点；不会覆盖人工修改。可另存人工 Markdown。'
        elif '余额' in reason or '402' in reason:
            advice = '核对语音/模型账户余额后重试；也可先保留本地原文。'
        elif '渲染' in reason or 'Pdfium' in reason:
            advice = '先提取本地文字，或在 Office 中导出 PDF 后作为新课件同步。'
        else:
            advice = '重试仅处理这份课件；若复核预算耗尽，可保留本地原文或导入人工稿。'
        result.append(dict(source_id=digest(relative.encode())[:16], name=Path(relative).name,
                           course=str(Path(relative).parent), status=item.get('status'),
                           reason=reason, advice=advice, text_ready=bool(item.get('text_ready')),
                           retryable=(item.get('status') == 'failed' and item.get('text_ready') is True
                                      and not item.get('local_only') and not item.get('last_recovery')
                                      and type(item.get('attempts')) is int and 0 < item['attempts'] < 8
                                      and ('超时' in reason or 'DashboardError' in reason)
                                      and (item.get('diagnosis') or {}).get('code') in
                                      (None, 'ready', 'request_outcome_unknown')),
                           last_recovery=item.get('last_recovery')))
    return result[:200]


def recover_local(source, target, path, relative, item, publish, markdown=None):
    safe_destination(source, path)
    if not path.is_file() or path.stat().st_size > 100 * 1024 * 1024:
        raise DocumentTextError('来源不可用或超过100 MiB。')
    source_hash = digest(path.read_bytes())
    mirror = safe_destination(target, target / 'Courses' / (relative + '.md'))
    if markdown is None and item.get('text_ready') and mirror.is_file() and f"source_sha256: {source_hash}" in mirror.read_text(encoding="utf-8")[:2000]:
        if digest(mirror.read_bytes()) != item.get('mirror_hash'):
            raise DocumentTextError('已有正文经过人工修改，已保留；请在资料中直接阅读。')
    else:
        if markdown is None:
            extracted = extract_document(path, path.name, max_chars=MAX_COMPILED_TEXT_CHARS)
            if extracted.truncated:
                raise DocumentTextError('本地正文达到上限，请分拆原课件或导入人工 Markdown。')
            markdown = '\n\n'.join(f'## 第 {n} 页\n\n{text}' for n, text in enumerate(extracted.units, 1))
            method = 'local-text-fallback'
        else:
            if not isinstance(markdown, str) or not markdown.strip() or len(markdown.encode()) > 8 * 1024 * 1024:
                raise DocumentTextError('人工 Markdown 须为非空 UTF-8 文本，且不超过8 MiB。')
            method = 'user-markdown'
        if digest(path.read_bytes()) != source_hash:
            raise DocumentTextError('来源在转换期间变化，请重新选择课件。')
        body = ('---\ntype: course-document\nsource: ' + json.dumps(relative, ensure_ascii=False)
                + '\nsource_sha256: ' + source_hash + '\nconverted_by: ' + method
                + '\nmultimodal_status: unreviewed\n---\n\n# ' + path.stem
                + '\n\n> 原文可阅读；图表、公式和视觉复核未完成。\n\n' + markdown + '\n')
        publish(item, mirror, body)
        if method == 'local-text-fallback':
            item.update(contract='course-lecture-v2', source_relative=relative, source_hash=source_hash)
    item.update(status='source_only', text_ready=True, local_only=True, quality_status='source-only')
    # Keep paid response files, attempts, diagnostics and retry budgets intact.
    return mirror

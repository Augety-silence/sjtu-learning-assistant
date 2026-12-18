#!/usr/bin/env python3
"""盘点、有限真实问答与显式已审批次恢复；报告仅保存到指定私有目录。"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine
from sjtu_learning_assistant.agent_runtime import AgentLoop, AgentPreset, ReadOnlyToolRegistry
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.database import APP_SUPPORT_DIR, DEFAULT_SQLITE_PATH
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import SettingsStore


def inventory(knowledge, wiki):
    catalog = knowledge._catalog()
    groups = wiki._snapshot(catalog, allow_partial=True)
    state = wiki._state()
    courses = []
    for group in groups:
        record = state['courses'].get(group['id'], {})
        publication = None
        try:
            publication = wiki._verified_publication(group, record)
        except Exception:
            pass
        courses.append(dict(term=group['term'], course=group['course'], term_id=group['term_id'],
                            course_id=group['course_id'], documents=len(group['documents']),
                            eligible=len(group['ready']), published=len(publication['source_ids']) if publication else 0,
                            current_status=publication['status'] if publication else (
                                'failed' if record.get('fingerprint') == group['fingerprint'] and record.get('status') == 'failed' else 'pending'),
                            record_status=record.get('status', 'pending'), build_status=record.get('build_status', 'pending'),
                            fingerprint_matches=record.get('fingerprint') == group['fingerprint'],
                            error_category=record.get('error_category'), retry_at=record.get('retry_at'),
                            ineligible=[dict(id=d['id'], title=d['title'], reason=d.get('input_status', 'contract_or_status'))
                                        for d in group['documents'] if d['id'] not in {r['id'] for r in group['ready']}]))
    return dict(documents=len(catalog[1]), catalog_issues=catalog[2], catalog_truncated=catalog[3], courses=courses)


class RecordingClient:
    supports_request_checks = True
    supports_streaming = True

    def __init__(self, client, on_request=lambda: None):
        self.client, self.requests, self.responses = client, [], []
        self.on_request = on_request

    def chat_completion(self, messages, **kwargs):
        return self._invoke(self.client.chat_completion, messages, kwargs)

    def chat_completion_stream(self, messages, **kwargs):
        return self._invoke(self.client.chat_completion_stream, messages, kwargs)

    def _invoke(self, method, messages, kwargs):
        self.requests.append(json.loads(json.dumps(messages)))
        self.on_request()
        try:
            response = method(messages, **kwargs)
        except Exception as error:
            self.responses.append(dict(error_type=type(error).__name__,
                partial_response=getattr(error, 'partial_response', None)))
            raise
        self.responses.append(json.loads(json.dumps(response)))
        return response


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--real', action='store_true')
    parser.add_argument('--question', action='append', default=[])
    parser.add_argument('--follow-up', action='store_true')
    parser.add_argument('--isolated-wiki', type=Path)
    parser.add_argument('--source-id', action='append', default=[])
    parser.add_argument('--recover-course-id', default='', help='只从当前有效的已独立审校批次恢复指定课程发布，不调用模型。')
    parser.add_argument('--import-reviewed-wiki', type=Path, help='显式导入同课程当前来源的单批已独立审校发布，不调用模型。')
    parser.add_argument('--max-steps', type=int, default=6)
    parser.add_argument('--max-tokens', type=int, default=4096)
    parser.add_argument('--timeout-seconds', type=int, default=300)
    args = parser.parse_args()
    if len(args.question) > 3 or args.real and not args.question:
        parser.error('真实验证需要1到3个明确问题。')
    if not 512 <= args.max_tokens <= 8192 or not 1 <= args.max_steps <= 6:
        parser.error('max-tokens 需为512到8192，max-steps需为1到6。')
    if not 1 <= args.timeout_seconds <= 600:
        parser.error('timeout-seconds 需为1到600。')
    if args.import_reviewed_wiki and (args.isolated_wiki or args.recover_course_id or
            not 1 <= len(args.source_id) <= 6 or len(set(args.source_id)) != len(args.source_id)):
        parser.error('已审校导入需要1到6个不同source-id，不能同时隔离构建或恢复课程。')
    settings = SettingsStore().load()
    engine = create_engine('sqlite+pysqlite:///file:' + quote(str(DEFAULT_SQLITE_PATH)) + '?mode=ro&uri=true')
    knowledge = CompiledKnowledge(lambda: settings, APP_SUPPORT_DIR / 'local-projects.json', engine=engine)
    wiki = CourseWiki(knowledge)
    report = dict(inventory=inventory(knowledge, wiki), real_model=args.real, production_wiki_written=False,
                  chat_transport='streaming', max_steps=args.max_steps, max_tokens=args.max_tokens,
                  timeout_seconds=args.timeout_seconds, questions=[])
    clients = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    def save():
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0)
        with os.fdopen(os.open(args.output, flags, 0o600), 'wb') as output:
            if os.name != 'nt':
                os.fchmod(output.fileno(), 0o600)
            output.write(json.dumps(report, ensure_ascii=False, indent=2).encode('utf-8'))
    save()
    try:
        report['phase'] = 'source_fingerprints'
        save()
        paths = []
        catalog = knowledge._catalog()
        by_id = {s['id']: s for s in catalog[0]}
        for document in catalog[1]:
            source = by_id[document['source_id']]
            paths.append(Path(source['root']) / document['relative_path'])
            if document.get('original_path'):
                paths.append(Path(settings.archive_root) / document['original_path'])
        before = {str(p): file_hash(p) for p in paths if p.is_file()}
        production_marker = wiki.marker
        manifest_before = file_hash(production_marker) if production_marker.is_file() else None
        manifest_state_before = wiki._state()
        if args.import_reviewed_wiki:
            from sjtu_learning_assistant.knowledge_documents import target_lock
            selected = [document for document in catalog[1] if document['id'] in args.source_id]
            if {document['id'] for document in selected} != set(args.source_id):
                raise RuntimeError('已审校导入来源不存在。')
            donor_knowledge = copy.copy(knowledge)
            donor_knowledge._catalog = lambda: (catalog[0], selected, [], False)
            donor = CourseWiki(donor_knowledge, output_root=args.import_reviewed_wiki)
            groups = donor._building_snapshot()[0]
            if len(groups) != 1:
                raise RuntimeError('已审校导入需要唯一学期课程。')
            with target_lock(wiki.root):
                report['publication_import'] = wiki.adopt_reviewed_publication(donor, only=groups[0]['id'])
            report['production_wiki_written'] = report['publication_import']['imported'] > 0
            report['inventory_after_import'] = inventory(knowledge, wiki)
            save()
        if args.recover_course_id:
            from sjtu_learning_assistant.knowledge_documents import target_lock
            groups = [g for g in wiki._snapshot(catalog, allow_partial=True) if g['course_id'] == args.recover_course_id]
            if len(groups) != 1:
                raise RuntimeError('课程不能唯一定位。')
            with target_lock(wiki.root):
                report['publication_recovery'] = wiki.recover_publications(only=groups[0]['id'])
            report['production_wiki_written'] = report['publication_recovery']['recovered'] > 0
            report['inventory_after_recovery'] = inventory(knowledge, wiki)
            save()
        if args.real:
            from sjtu_learning_assistant.ai_keychain import get_ai_api_key
            from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
            key = get_ai_api_key()
            if not key:
                raise RuntimeError('已保存的模型凭据不可读取。')
            client = OpenAIClassificationClient(api_key=key, base_url=settings.ai_base_url, model=settings.ai_model)
            clients.append(client)
            if args.isolated_wiki:
                if not 1 <= len(args.source_id) <= 2:
                    parser.error('隔离构建只允许1到2份已指定原始 MD。')
                original_catalog = knowledge._catalog()
                documents = [d for d in original_catalog[1] if d['id'] in args.source_id]
                if len(documents) != len(set(args.source_id)):
                    raise RuntimeError('指定来源不存在。')
                knowledge._catalog = lambda: (original_catalog[0], documents, [], False)
                def runner(model, system, content):
                    import httpx
                    current = OpenAIClassificationClient(api_key=key, base_url=settings.ai_base_url, model=model,
                                                          timeout=httpx.Timeout(connect=15, read=240, write=60, pool=15))
                    clients.append(current)
                    response = current.chat_completion([dict(role='system', content=system), dict(role='user', content=content)],
                                                       system_prompt=False, knowledge_compilation=True, max_tokens=8192, temperature=0.1,
                                                       response_format={'type': 'json_object'})
                    return response.get('content', '')
                wiki = CourseWiki(knowledge, runner, output_root=args.isolated_wiki)
                report['isolated_build'] = wiki.refresh()
                knowledge.wiki = wiki.browse
                report['isolated_inventory'] = inventory(knowledge, wiki)
            history = []
            for question in args.question:
                recording = RecordingClient(client)
                observed_runs = []
                observed_status = []
                def on_event(kind, payload):
                    if kind == 'status' and payload.get('state') == 'citation_corrected':
                        observed_status.append(payload)
                    if kind == 'tool':
                        observed_runs.append(payload)
                        report['active_question'] = dict(question=question, status='executing',
                                                        tool_runs=observed_runs, model_requests=recording.requests)
                        save()
                def on_request():
                    report['active_question'] = dict(question=question, status='requesting', tool_runs=observed_runs,
                                                    model_requests=recording.requests)
                    save()
                recording.on_request = on_request
                selected = AgentPreset('verify', '有限验证', '', ('list_courses', 'browse_knowledge_wiki',
                                       'search_compiled_knowledge', 'read_compiled_knowledge'), '按本轮已读资料回答。')
                registry = ReadOnlyToolRegistry(engine, compiled_knowledge=knowledge)
                history.append(dict(role='user', content=question))
                try:
                    result = AgentLoop(recording, registry, selected, max_steps=args.max_steps, timeout_seconds=args.timeout_seconds).run(
                        history, user_text=question, max_tokens=args.max_tokens, temperature=0, event_callback=on_event)
                    report['questions'].append(dict(question=question, status=result.status, content=result.content,
                                                    steps=result.steps, tool_runs=result.tool_runs, model_requests=recording.requests,
                                                    model_responses=recording.responses,
                                                    citation_corrections=observed_status))
                    if args.follow_up:
                        history.append(dict(role='assistant', content=result.content))
                    else:
                        history = []
                except Exception as exc:
                    report['questions'].append(dict(question=question, status='failed', error_type=type(exc).__name__,
                                                    error_category=getattr(exc, 'category', None),
                                                    tool_runs=observed_runs,
                                                    model_requests=recording.requests))
                    report['questions'][-1]['model_responses'] = recording.responses
                report.pop('active_question', None)
                save()
        report['phase'] = 'final_fingerprints'
        save()
        after = {path: file_hash(Path(path)) for path in before if Path(path).is_file()}
        report['production_md_and_originals_unchanged'] = before == after
        report['production_wiki_manifest_unchanged'] = manifest_before == (file_hash(production_marker) if production_marker.is_file() else None)
        if not report['production_wiki_manifest_unchanged']:
            manifest_state_after = CourseWiki(knowledge)._state()
            old = manifest_state_before.get('courses', {})
            new = manifest_state_after.get('courses', {})
            report['production_wiki_manifest_changes'] = [dict(id=identity,
                before_status=old.get(identity, {}).get('status'), after_status=new.get(identity, {}).get('status'),
                before_build_status=old.get(identity, {}).get('build_status'), after_build_status=new.get(identity, {}).get('build_status'))
                for identity in sorted(set(old) | set(new)) if old.get(identity) != new.get(identity)]
        report['verified_file_count'] = len(before)
    finally:
        report['phase'] = 'closing_clients'
        save()
        for client in clients:
            client.close()
        engine.dispose()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        report['phase'] = 'finished'
        save()
    print(json.dumps(dict(real_model=args.real, production_md_and_originals_unchanged=report.get('production_md_and_originals_unchanged'),
                         production_wiki_written=report['production_wiki_written'],
                         verified_file_count=report.get('verified_file_count'),
                         questions=[dict(question=q['question'], status=q['status'], tools=[r['tool_name'] for r in q.get('tool_runs', [])],
                                         error_type=q.get('error_type')) for q in report['questions']]), ensure_ascii=False))
    if ((args.real and any(q['status'] != 'completed' for q in report['questions']))
            or (args.real or args.import_reviewed_wiki or args.recover_course_id)
            and not report.get('production_md_and_originals_unchanged')):
        raise SystemExit(1)


if __name__ == '__main__':
    main()

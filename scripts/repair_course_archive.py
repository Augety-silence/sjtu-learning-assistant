"""本地课内原件归档：默认只读预览；显式apply才备份并整理，禁止模型和网络。"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine
from sjtu_learning_assistant.archive_service import ArchiveService
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_documents import target_lock
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
from sjtu_learning_assistant.local_settings import SettingsStore


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def backup_system_indexes(system, destination):
    for path in system.rglob('*'):
        if path.is_symlink():
            raise RuntimeError('系统索引包含符号链接；停止整理。')
    # Windows 禁止读取正在持有字节锁的文件；只排除本次运行锁，保留所有资料。
    lock_path = system / 'Document-Compiler.lock'
    shutil.copytree(system, destination, ignore=lambda directory, names: [
        name for name in names if Path(directory) / name == lock_path])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error('数据库不存在；未创建新库。')
    if args.apply and args.evidence.exists():
        parser.error('apply须使用全新证据目录，以免覆盖旧备份。')
    args.evidence.mkdir(parents=True, exist_ok=True)
    original_settings = args.profile / 'settings.json'
    if not original_settings.is_file() or original_settings.is_symlink():
        parser.error('设置文件不可用。')
    # load含旧配置迁移；在证据副本上执行，preview不写用户设置。
    settings_copy = args.evidence / 'settings-snapshot.json'
    shutil.copy2(original_settings, settings_copy)
    settings_store = SettingsStore(settings_copy)
    settings = settings_store.load(environ={})
    archive = Path(settings.archive_root).expanduser().absolute()
    if args.evidence.resolve().is_relative_to(archive.resolve()):
        parser.error('证据目录须位于归档目录之外，避免备份被再次整理。')
    if not archive.is_dir():
        parser.error('归档目录不可用。')
    uri = 'sqlite:///file:' + quote(str(args.database.resolve()), safe='/') + ('?uri=true' if args.apply else '?mode=ro&uri=true')
    engine = create_engine(uri)
    service = ArchiveService(engine, archive_root=archive, organize_by_category=False,
        use_recent_active_courses=True, ai_enabled=False)
    contexts = service._load_contexts(course_ids=None)
    planned = service._planned_paths(contexts)
    selected = []
    for context in contexts:
        if context.download_status != 'downloaded' or not context.local_path:
            continue
        source = Path(context.local_path).expanduser().absolute()
        destination = planned[context.source_id]
        if source == destination and source.is_file() and not source.is_symlink():
            continue
        try:
            source = service._safe_source(source)
            selected.append(dict(source_id=context.source_id, source=str(source), destination=str(destination),
                bytes=source.stat().st_size, destination_exists=destination.exists()))
        except Exception as exc:
            selected.append(dict(source_id=context.source_id, source=str(source),
                destination=str(destination), blocked=type(exc).__name__))
    preview = dict(read_only=not args.apply, model_calls=0, network_calls=0,
        downloaded=sum(c.download_status == 'downloaded' and bool(c.local_path) for c in contexts),
        needs_organize=len(selected), backup_bytes=sum(row.get('bytes', 0) for row in selected), items=selected)
    (args.evidence / 'archive-preview.json').write_text(json.dumps(preview, ensure_ascii=False, indent=2), encoding='utf-8')
    if not args.apply:
        print(json.dumps({key: value for key, value in preview.items() if key != 'items'}, ensure_ascii=False))
        engine.dispose()
        return
    # 应在应用后台任务暂停或软件退出后执行；原生进程的sync锁不能跨进程复用。
    backup = args.evidence / 'backup'
    backup.mkdir()
    with sqlite3.connect('file:' + quote(str(args.database.resolve()), safe='/') + '?mode=ro', uri=True) as source_db:
        with sqlite3.connect(backup / args.database.name) as backup_db:
            source_db.backup(backup_db)
    for name in ('settings.json', 'local-projects.json'):
        source = args.profile / name
        if source.is_file() and not source.is_symlink():
            shutil.copy2(source, backup / name)
    knowledge_root = archive / 'Knowledge Markdown'
    # 在正式写入前以相同输出锁收集系统索引和每一份需移动原件，保留人工编辑。
    knowledge_root.mkdir(exist_ok=True)
    with target_lock(knowledge_root, wait_timeout=30):
        system = knowledge_root / '99_System'
        if system.is_dir():
            backup_system_indexes(system, backup / '99_System')
        originals = backup / 'originals'
        originals.mkdir()
        receipts = []
        for row in selected:
            if row.get('blocked'):
                continue  # 本条由正式能力返回失败，不尝试规避路径检查。
            source = service._safe_source(Path(row['source']))
            before_hash = digest(source)
            label = hashlib.sha256(row['source_id'].encode()).hexdigest()[:24]
            destination = originals / label
            shutil.copy2(source, destination)
            if digest(destination) != before_hash or digest(source) != before_hash:
                raise RuntimeError('备份期间原件发生变化；未执行整理。')
            receipts.append(dict(**row, backup_path=str(destination), sha256=before_hash))
        (backup / 'original-receipts.json').write_text(json.dumps(receipts, ensure_ascii=False, indent=2), encoding='utf-8')
    summary = service.organize_current_term(all_courses=True, only_changed_paths=True, lock_wait_seconds=30)
    wiki = dict(updated=0, issues=[])
    if summary.knowledge_migrated:
        with target_lock(knowledge_root, wait_timeout=30):
            wiki = CourseWiki(CompiledKnowledge(lambda: settings,
                args.profile / 'local-projects.json', engine=engine)).refresh_existing_paths()
    output = dict(organize=asdict(summary), wiki=wiki, backup=str(backup), model_calls=0, network_calls=0)
    (args.evidence / 'archive-result.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(dict(moved=summary.moved, unchanged=summary.unchanged, failed=summary.failed,
        knowledge_migrated=summary.knowledge_migrated, wiki_paths_updated=wiki['updated'],
        knowledge_issues=list(summary.knowledge_issues), wiki_issues=wiki['issues']), ensure_ascii=False))
    engine.dispose()


if __name__ == '__main__':
    main()

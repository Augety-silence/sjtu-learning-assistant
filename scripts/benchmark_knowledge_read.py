"""在应用同一份本地数据上只读测量知识入口，不调用模型或网络。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
import tempfile
import shutil
import cProfile
import pstats
import io
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.local_settings import SettingsStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', required=True, type=Path)
    parser.add_argument('--database', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--only', choices=('all', 'sources', 'wiki'), default='all')
    parser.add_argument('--runs', type=int, choices=range(1, 6), default=3)
    parser.add_argument('--cpu-profile', action='store_true')
    args = parser.parse_args()
    if not args.database.is_file():
        parser.error('数据库不存在；未创建新库。')
    engine = create_engine('sqlite:///file:' + quote(str(args.database.resolve()), safe='/') + '?mode=ro&uri=true')
    original_settings = args.profile / 'settings.json'
    if not original_settings.is_file() or original_settings.is_symlink():
        parser.error('设置文件不可用。')
    temporary = tempfile.TemporaryDirectory()
    snapshot = Path(temporary.name) / 'settings.json'
    shutil.copy2(original_settings, snapshot)
    settings = SettingsStore(snapshot).load(environ={})
    knowledge = CompiledKnowledge(lambda: settings, args.profile / 'local-projects.json', engine=engine)
    observations = []
    profiler = cProfile.Profile() if args.cpu_profile else None
    if profiler is not None:
        profiler.enable()

    def observe(name, call):
        times, data = [], None
        before = knowledge._read_cache.metrics()
        for _ in range(args.runs):
            start = time.perf_counter()
            data = call()
            times.append(round(time.perf_counter() - start, 6))
        summary = dict(count=data.get('count'), returned=len(data.get('items', [])),
                       next_offset=data.get('next_offset'), scope_status=data.get('scope_status'))
        if name.startswith('wiki'):
            summary['returned_topics'] = sum(len(row.get('topics', [])) for row in data.get('items', []))
        after = knowledge._read_cache.metrics()
        observations.append(dict(operation=name, cold_seconds=times[0], warm_seconds=times[1:],
            result=summary, disk_reads=after['disk_reads']-before['disk_reads'],
            disk_bytes=after['disk_bytes']-before['disk_bytes'], cache_hits=after['cache_hits']-before['cache_hits'],
            byte_evictions=after['byte_evictions']-before['byte_evictions'],
            disk_reads_by_type={key: after['disk_reads_by_type'][key]-before['disk_reads_by_type'][key]
                                for key in after['disk_reads_by_type']}))
        return data

    if args.only in ('all', 'sources'):
        observe('sources', knowledge.sources)
    if args.only in ('all', 'wiki'):
        observe('wiki_preview', knowledge.wiki)
        wiki = observe('wiki_current_full', lambda: knowledge.wiki(scope='current_term', include_topics='all', limit=20))
        page_id = next((row['page_id'] for row in wiki['items'] if row.get('page_id')), None)
        if page_id:
            observe('wiki_page', lambda: knowledge.wiki(page_id=page_id))
    if args.only == 'all':
        catalog = observe('catalog', lambda: knowledge.search(limit=20))
        if catalog['items']:
            observe('read', lambda: knowledge.read(catalog['items'][0]['id']))
    output = dict(read_only=True, model_calls=0, network_calls=0, operations=observations,
                  cache=knowledge._read_cache.metrics())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if profiler is not None:
        profiler.disable()
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats('cumulative').print_stats(35)
        args.output.with_suffix('.profile.txt').write_text(stream.getvalue(), encoding='utf-8')
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(output, ensure_ascii=False))
    engine.dispose()
    temporary.cleanup()


if __name__ == '__main__':
    main()

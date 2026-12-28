"""Read-only snapshots of knowledge compilation and recording progress."""
from __future__ import annotations

import hashlib
import re
from datetime import datetime
from pathlib import Path


class KnowledgeProgressMixin:
    @staticmethod
    def _knowledge_progress_group(value):
        """只保存进度元数据，文件路径、正文和任意服务响应不进入模型上下文。"""
        if type(value) is not dict:
            return None
        keys = ('status', 'phase', 'enabled', 'total', 'existing', 'completed', 'pending', 'failed',
                'unsupported', 'unavailable', 'ai_completed', 'ai_failed', 'truncated', 'inventory')
        output = {key: value[key] for key in keys if key in value
                  and (value[key] is None or key in {'enabled', 'truncated'} and type(value[key]) is bool or
                       key not in {'enabled', 'truncated'} and type(value[key]) is int and 0 <= value[key] <= 10**9)}
        for key in ('status', 'phase'):
            if key in value:
                output[key] = KnowledgeProgressMixin._knowledge_progress_code(value[key])
        if type(value.get('inventory')) is dict:
            output['inventory'] = {key: item for key, item in value['inventory'].items()
                if key in {'downloaded_records', 'local_originals', 'supported', 'unsupported_local',
                    'untracked_local', 'untracked_supported', 'missing_local', 'truncated', 'registered',
                    'unregistered', 'database_total', 'not_downloaded', 'markdown_only'}
                and (item is None or type(item) is bool or type(item) is int and 0 <= item <= 10**9)}
        issues = value.get('issues')
        issues = issues if type(issues) is list else []
        output['issues'] = [dict(code=item.get('code') if type(item) is dict and item.get('code') in
            {'manifest', 'conversion', 'source', 'timeout', 'ai_validation', 'draft', 'markdown'} else 'reported_issue')
            for item in issues[:5]]
        invalid = any(key in value and (key not in output or output[key] is None)
            for key in keys if key not in {'status', 'phase', 'inventory'})
        inventory = output.get('inventory', {})
        invalid = invalid or any(item is None or key != 'truncated' and type(item) is not int
            for key, item in inventory.items())
        output['counts_complete'] = (type(output.get('total')) is int and not invalid and not bool(
            output.get('truncated') or output.get('inventory', {}).get('truncated') or issues))
        if 'status' in value:
            timestamp = value.get('scanned_at')
            try:
                if type(timestamp) is str and len(timestamp) <= 35:
                    output['scanned_at'] = datetime.fromisoformat(timestamp).isoformat()
            except ValueError:
                pass
            output['counts_complete'] = (output['counts_complete'] and 'scanned_at' in output
                and output.get('status') in {'idle', 'complete', 'completed'})
        if not output['counts_complete']:
            output['status'] = 'partial'
        return output

    @staticmethod
    def _knowledge_progress_code(value):
        return value if type(value) is str and value in {'unknown', 'ready', 'complete', 'completed',
            'partial', 'idle', 'queued', 'running', 'failed', 'paused', 'blocked', 'disabled',
            'error', 'closed', 'draining', 'discovering', 'awaiting_consent', 'blocked_account',
            'needs_ai', 'waiting_ai', 'waiting_model', 'model_returned', 'local_text', 'ai_summary',
            'wiki', 'page_saved', 'pending', 'checking_source', 'extracting', 'transcribing',
            'publishing', 'importing', 'outcome_unknown', 'response_saved', 'sending', 'asr_completed',
            'skipped_source_text', 'school_waiting', 'checkpoint_error', 'configuration_changed',
            'publication_error', 'user_edit_protected', 'not_scanned'} else 'unknown'

    def _knowledge_progress_snapshot(self):
        """AI 状态查询只读既有进度，不构造 worker、启动扫描或接续模型请求。"""
        settings = self._effective_settings()
        result = dict(readonly=True, status='ready', md=None, transcripts=None, asr=None,
                      issues=[], updated_at=self.now().isoformat(),
                      evidence_limits=dict(observation='single_snapshot', activity_change_verified=False,
                          worker_health_verified=False,
                          counting_note='单次本地快照，未验证worker健康或进度变化；running仅为队列报告，不能据此保证正在推进或没卡死。等待/失败状态也不等于已核卡死。'))
        try:
            progress = self.markdown_sync_progress()
            result['md'] = dict(courses=self._knowledge_progress_group(progress.get('courses')),
                current_term=self._knowledge_progress_group(progress.get('current_term_md')),
                automatic=bool(progress.get('automatic')), ai_ready=bool(progress.get('ai_ready')),
                current={key: self._knowledge_progress_code(item) for key, item in progress.get('current', {}).items()
                         if key in {'status', 'phase'} and item is not None},
                recoveries=[])
            result['md']['current'].update(kind='worker_phase_snapshot', scope='course_summary_worker')
            result['transcripts'] = self._knowledge_progress_group(progress.get('transcripts'))
            if result['md']['courses'] is not None:
                result['md']['courses']['scope'] = 'local_course_files'
                result['md']['courses']['kind'] = 'local_original_markdown'
                result['md']['courses']['counting_note'] = 'completed为本地原件对应MD可读，ai_completed为其中总结完成数；与本学期worker队列可能重叠，不能相加。'
            if result['md']['current_term'] is not None:
                result['md']['current_term']['scope'] = 'current_term_worker'
                result['md']['current_term']['kind'] = 'course_markdown_worker'
                result['md']['current_term']['counting_note'] = '本学期worker扫描的课程文件；completed为队列转MD完成，existing为已登记下载或本地已有原件，不等于MD完成；pending/failed仅属此队列。'
            if result['transcripts'] is not None:
                result['transcripts']['scope'] = 'registered_subtitle_sources'
                result['transcripts']['kind'] = 'official_subtitle_markdown'
                result['transcripts']['counting_note'] = '仅本机已登记字幕目录；completed为lesson.md和original.md可读，ai_completed为其中总结完成；unavailable为校方暂无字幕(source_empty)，不是未完成或ASR失败。ASR见独立asr组；未扫描录像的漏录数量未知。'
            from .markdown_progress import _safe
            archive, videos = Path(settings.archive_root), self.local_projects_path.parent / 'transcripts/v1/videos'
            if not _safe(archive, archive) or not archive.is_dir():
                result['md']['courses'] = None
                result['issues'].append('course_inventory_unavailable')
            else:
                from .markdown_progress import _json
                marker = archive / 'Knowledge Markdown/99_System/Course-Sync.json'
                try:
                    if not _safe(archive, marker):
                        raise ValueError('unsafe_course_manifest')
                    manifest = _json(marker)
                    if (type(manifest.get('version')) is not int or manifest['version'] != 1 or manifest.get('source_root') != str(archive)
                            or type(manifest.get('items')) is not dict):
                        raise ValueError('invalid_course_manifest')
                except Exception:
                    result['issues'].append('course_manifest_unavailable')
                    if result['md']['courses'] is not None:
                        result['md']['courses'].update(counts_complete=False, status='partial')
            if not _safe(videos.parent, videos) or not videos.is_dir():
                result['transcripts'] = None
                result['issues'].append('transcript_inventory_unavailable')
            recoveries = progress.get('recoveries')
            for source in recoveries[:5] if type(recoveries) is list else []:
                if type(source) is not dict:
                    continue
                target = dict(status=self._knowledge_progress_code(source.get('status')),
                    attempts=source.get('attempts') if type(source.get('attempts')) is int and 0 <= source['attempts'] <= 10**9 else None,
                    auto_paused=source.get('auto_paused') if type(source.get('auto_paused')) is bool else None)
                if type(source.get('source_id')) is str and re.fullmatch(r'[a-f0-9]{16}', source['source_id']):
                    target['source_id'] = source['source_id']
                recovery = source.get('last_recovery')
                if type(recovery) is dict:
                    target['last_recovery'] = {key: self._knowledge_progress_code(recovery[key])
                        for key in ('status', 'phase') if key in recovery}
                    target['last_recovery'].update({key: recovery[key] for key in ('calls', 'max_calls', 'current_page')
                        if type(recovery.get(key)) is int and 0 <= recovery[key] <= 10**9})
                    timestamp = recovery.get('updated_at')
                    try:
                        if type(timestamp) is str and len(timestamp) <= 35:
                            target['last_recovery']['updated_at'] = datetime.fromisoformat(timestamp).isoformat()
                    except ValueError:
                        pass
                result['md']['recoveries'].append(target)
            if (any(value is None or value.get('counts_complete') is False for value in
                    (result['md']['courses'], result['md']['current_term'], result['transcripts']))):
                result['issues'].append('content_counts_incomplete')
        except Exception:
            result['issues'].append('markdown_progress_unavailable')
        result['asr'] = self._passive_recording_progress(settings)
        if result['issues'] or result['asr'].get('status') != 'ready':
            result['status'] = 'partial'
        return result

    def _passive_recording_progress(self, settings):
        from .markdown_progress import _json, _safe
        result = dict(status='unavailable', source='local_checkpoint', kind='recording_asr_jobs',
            enabled=bool(settings.recording_asr_enabled), paused=bool(settings.recording_asr_paused),
            provider=settings.asr_provider if settings.asr_provider in {'sjtu', 'siliconflow'} else 'unknown',
            requested_scope=settings.recording_asr_scope if settings.recording_asr_scope in {'current_term', 'all_unfinished'} else 'unknown',
            scope='all_registered', scope_applied=False,
            counts=None, counts_complete=False, jobs_preview=[], issues=[], coverage_complete=False,
            remote_verified=False,
            counts_scope='registered_jobs_in_scope', gap_scope='registered_jobs_only',
            total_recordings=None, missing_recordings=None, unobserved_sources='unknown',
            counting_note='仅已登记且在scope内的ASR任务；counts_complete只表示这些计数完整，不证明学校录播全量或扫描完整。completed为本地任务完成；skipped_source_text为已有文本而跳过ASR，不计为ASR执行完成；requests为请求次数。coverage_complete=false时未扫描来源和漏录数未知，已登记等待项不能称为唯一缺口；remote_verified=false时不能保证远端全部完成。')
        coverage = getattr(self, '_recording_asr_coverage', {})
        coverage = coverage if type(coverage) is dict else {}
        result['coverage'] = {key: coverage[key] for key in ('total_courses', 'scanned_courses', 'missing_sources')
            if type(coverage.get(key)) is int and 0 <= coverage[key] <= 10**9}
        result['coverage']['status'] = self._knowledge_progress_code(coverage.get('status'))
        result['coverage_complete'] = (coverage.get('status') == 'complete'
            and type(coverage.get('inaccessible_courses')) is list and not coverage['inaccessible_courses']
            and type(coverage.get('missing_sources')) is int and coverage['missing_sources'] == 0
            and type(coverage.get('total_courses')) is int and type(coverage.get('scanned_courses')) is int
            and 0 <= coverage['total_courses'] == coverage['scanned_courses'] <= 10**9)
        worker = getattr(self, '_recording_asr_instance', None)
        job_states = {'queued', 'pending', 'checking_source', 'extracting', 'transcribing', 'publishing',
            'importing', 'completed', 'failed', 'outcome_unknown', 'response_saved', 'asr_completed',
            'skipped_source_text', 'school_waiting', 'checkpoint_error', 'configuration_changed',
            'publication_error', 'user_edit_protected', 'blocked_account'}
        def preview(job):
            chunks = job.get('chunks', [])
            chunk_rows = chunks[:8] if type(chunks) is list else []
            identity = job.get('source_id')
            identity = identity if type(identity) is str and len(identity) <= 64 else 'unknown'
            total = job.get('chunk_count', len(chunk_rows))
            completed = job.get('completed_chunks', sum(type(row) is dict and row.get('state') == 'completed' for row in chunk_rows))
            counts = dict(chunks_total=total if type(total) is int and 0 <= total <= 8 else None,
                chunks_completed=completed if type(completed) is int and 0 <= completed <= 8 else None,
                outcome_unknown=bool(job.get('outcome_unknown') or job.get('state') == 'outcome_unknown'
                    or any(type(row) is dict and row.get('state') in {'outcome_unknown', 'sending'} for row in chunk_rows)),
                remote_task_pending=bool(job.get('remote_task_id') or any(type(row) is dict and row.get('school_task_id')
                    and row.get('state') != 'completed' for row in chunk_rows)))
            return dict(ref=hashlib.sha256(identity.encode()).hexdigest()[:16],
                state=job['state'] if type(job.get('state')) is str and job['state'] in job_states else 'unknown',
                attempts=job.get('attempts') if type(job.get('attempts')) is int and 0 <= job['attempts'] <= 3 else None,
                error_code='reported_error' if job.get('error') else None,
                **counts)
        def preview_priority(row):
            # 未知结果与学校在途任务最需用户看到；同级以不透明 ref 固定顺序。
            rank = (0 if row['outcome_unknown'] or row['state'] == 'checkpoint_error'
                else 1 if row['remote_task_pending'] or row['state'] == 'school_waiting'
                else 3 if row['state'] in {'completed', 'skipped_source_text'} else 2)
            return rank, row['ref']
        if worker is not None:
            try:
                state = worker.status()
                if type(state) is not dict or type(state.get('counts')) is not dict:
                    raise ValueError('invalid_worker_status')
                previews = state.get('jobs_preview')
                if type(previews) is not list:
                    raise ValueError('invalid_worker_preview')
                if any(type(row) is not dict for row in previews[:10]):
                    result['issues'].append('worker_preview_incomplete')
                valid_counts = {key: count for key, count in state['counts'].items()
                    if key in job_states | {'total', 'requests'}
                    and type(count) is int and 0 <= count <= 10**9}
                if (len(valid_counts) != len(state['counts']) or type(valid_counts.get('total')) is not int
                        or valid_counts.get('total') != sum(value for key, value in valid_counts.items() if key in job_states)):
                    result['issues'].append('worker_counts_incomplete')
                result.update(status='ready', source='existing_worker', state=self._knowledge_progress_code(state.get('state')),
                    scope=result['requested_scope'], scope_applied=True,
                    counts=valid_counts, counts_complete=not result['issues'],
                    consent=state.get('consent') if type(state.get('consent')) is bool else None,
                    jobs_preview=sorted([preview(row) for row in previews[:10] if type(row) is dict],
                        key=preview_priority)[:5])
                if type(state.get('paused')) is bool:
                    result['paused'] = state['paused']
                if state.get('error') or state.get('drain_error'):
                    result['issues'].append('worker_reports_error')
                if result['counts'].get('checkpoint_error'):
                    result['counts_complete'] = False
                    result['issues'].append('job_checkpoint_unavailable')
                if result['issues'] or not result['coverage_complete']:
                    result['status'] = 'partial'
                return result
            except Exception:
                result['issues'].append('worker_status_unavailable')
                return result
        root = self.local_projects_path.parent / 'recording-asr' / 'v1'
        def read(path):
            if not _safe(root, path) or not path.is_file() or path.stat().st_size > 2 * 1024 * 1024:
                raise ValueError('unsafe_or_large_checkpoint')
            return _json(path)
        try:
            manifest = read(root / 'manifest.json')
            if (type(manifest.get('version')) is not int or manifest['version'] != 1
                    or any(type(manifest.get(key)) is not bool for key in ('consent', 'paused'))):
                raise ValueError('invalid_manifest')
            result.update(consent=manifest['consent'], paused=manifest['paused'] or result['paused'])
        except Exception:
            result['issues'].append('manifest_unavailable')
        jobs = root / 'jobs'
        if not _safe(root, jobs) or not jobs.is_dir():
            result['issues'].append('job_inventory_unavailable')
            return result
        counts, previews, entries, bytes_read = {}, [], 0, 0
        try:
            for directory in jobs.iterdir():
                if entries >= 500:
                    result['issues'].append('job_inventory_truncated')
                    break
                entries += 1
                path = directory / 'job.json'
                try:
                    if not _safe(root, path) or not path.is_file():
                        raise ValueError('unsafe_job_checkpoint')
                    bytes_read += path.stat().st_size
                    if bytes_read > 8 * 1024 * 1024:
                        result['issues'].append('job_inventory_truncated')
                        break
                    job = read(path)
                    identity = job.get('source_id')
                    if (type(identity) is not str or not re.fullmatch(r'sjtu-video:[1-9][0-9]{0,18}:[1-9][0-9]{0,18}', identity)
                            or directory.name != hashlib.sha256(identity.encode()).hexdigest()[:16]
                            or type(job.get('state')) is not str or job['state'] not in job_states
                            or type(job.get('attempts')) is not int or not 0 <= job['attempts'] <= 3
                            or type(job.get('request_count')) is not int or not 0 <= job['request_count'] <= 10**9
                            or type(job.get('chunks')) is not list or len(job['chunks']) > 8
                            or any(type(row) is not dict for row in job['chunks'])):
                        raise ValueError('invalid_job')
                    counts[job['state']] = counts.get(job['state'], 0) + 1
                    previews = sorted([*previews, preview(job)], key=preview_priority)[:5]
                except Exception:
                    if 'job_checkpoint_unavailable' not in result['issues']:
                        result['issues'].append('job_checkpoint_unavailable')
            result.update(status='partial' if result['issues'] or not result['coverage_complete'] else 'ready', counts=counts or {},
                counts_complete=not result['issues'], observed_jobs=sum(counts.values()), jobs_preview=previews)
        except Exception:
            result['issues'].append('job_inventory_unavailable')
        return result

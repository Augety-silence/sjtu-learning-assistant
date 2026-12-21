"""通过运行中软件读取原转录任务；不上传、不点击、不修改课程关联。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
from datetime import datetime

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--task-id', required=True)
    args = parser.parse_args()
    from sjtu_learning_assistant.campus_web_automation import CampusWebClient
    from sjtu_learning_assistant.sjtu_transcription import NativeSchoolRecordingBackend, SchoolRecordingBackend
    task_id = SchoolRecordingBackend._task_id(args.task_id)
    root = args.evidence.resolve()
    if not root.is_relative_to((PROJECT / 'evidence').resolve()):
        parser.error('证据须保存在本机项目 evidence 目录。')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    def expired(*_):
        raise TimeoutError('原任务读取超过50秒；保留原任务，不重复上传。')
    if hasattr(signal, 'SIGALRM'):
        signal.signal(signal.SIGALRM, expired)
        signal.alarm(50)
    client = CampusWebClient(args.profile)
    response = client.call('transcription_query', dict(action='task', task_id=task_id), 'transcription-feedback-read')
    result = NativeSchoolRecordingBackend(lambda: (), lambda identity: response).poll(task_id)
    stamp = datetime.now().astimezone().strftime('%Y%m%d_%H%M%S_%f')
    path = root / (stamp + '-' + task_id + '.json')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(dict(task_id=task_id, response=response, result=result), stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    text = result.get('original_text')
    print(json.dumps(dict(task_id=task_id, status=result.get('status'),
        error_code=result.get('error_code'), remote_state=result.get('remote_state'),
        characters=len(text) if isinstance(text, str) else 0,
        text_sha256=hashlib.sha256(text.encode()).hexdigest() if isinstance(text, str) else None,
        auth_verified=response.get('auth_verified'), verified=response.get('verified'),
        read_only=response.get('read_only'), source=result.get('source'),
        uploaded=False, course_association_changed=False), ensure_ascii=False))


if __name__ == '__main__':
    main()

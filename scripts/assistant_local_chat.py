"""通过运行中桌面软件的普通 AI 入口发送原话，并在项目中保存执行痕迹。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from datetime import datetime

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient


def save(root, name, payload):
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("session", "send", "status"))
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--content")
    parser.add_argument("--task-id")
    parser.add_argument("--request-id")
    parser.add_argument("--after-sequence", type=int, default=0)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    client = CampusWebClient(args.profile)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if args.action == "status":
        if not args.task_id:
            parser.error("读取任务状态需要task-id")
        result = client.call("assistant_task_status", dict(task_id=args.task_id,
                             after_sequence=args.after_sequence), args.session_id)
    else:
        session = client.call("assistant_chat_session", dict(session_id=args.session_id), args.session_id)
        save(args.evidence, stamp + "-session-before.json", session)
        if args.action == "session":
            result = session
        else:
            if not args.content:
                parser.error("发送消息需要content")
            active = session.get("active_task")
            if active and active.get("status") in {"queued", "running"}:
                if active.get("cancel_requested"):
                    raise RuntimeError("原任务正在停止，未发送补充。")
                if not args.request_id:
                    parser.error("运行中补充需要稳定request-id，重试沿用同一个值")
                op = "assistant_chat_steer"
                payload = dict(session_id=args.session_id, task_id=active["id"],
                               content=args.content, request_id=args.request_id)
            else:
                op = "assistant_chat_stream_start"
                payload = dict(session_id=args.session_id, content=args.content)
            # 先落原话与真实入口；发生传输异常时先查任务和会话，不盲重发。
            save(args.evidence, stamp + "-intent.json", dict(operation=op, arguments=payload))
            result = client.call(op, payload, args.session_id)
    save(args.evidence, stamp + "-result.json", result)
    task = result.get("task") or result.get("active_task") or {}
    print(json.dumps(dict(saved=True, session_id=args.session_id,
                         task_id=task.get("id") or result.get("task_id"),
                         status=task.get("status"), events=len(result.get("events", [])),
                         evidence=str(args.evidence)), ensure_ascii=False))


if __name__ == "__main__":
    main()

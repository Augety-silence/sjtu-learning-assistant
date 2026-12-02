#!/usr/bin/env python3
"""安装版默认英文回复与同一会话续问验收；不修改真实偏好。"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant.campus_web_automation import CampusWebClient
from sjtu_learning_assistant.database import APP_SUPPORT_DIR, DEFAULT_SQLITE_PATH
from sjtu_learning_assistant.local_settings import SettingsStore

QUESTIONS = ("看一下我们现在的对话是否正常进行。", "再用一句话说明我们现在的对话是否正常。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "followup", "status"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if sys.platform != "darwin" or args.output.is_symlink():
        parser.error("需要本机 macOS 和普通输出文件。")
    client = CampusWebClient(APP_SUPPORT_DIR)
    settings = APP_SUPPORT_DIR / "settings.json"
    digest = lambda: hashlib.sha256(settings.read_bytes()).hexdigest()
    if args.action == "start":
        if args.output.exists():
            parser.error("输出已有验收记录。")
        language = SettingsStore(settings).load().ai_reply_language
        if language != "en":
            parser.error("此验收要求当前偏好已保存为 en，不自动修改用户设置。")
        if not client.call("test_ai_authorize", {}, "local-ai-acceptance").get("authorized"):
            parser.error("应用模型凭据未就绪。")
        report = dict(before_hash=digest(), reply_language=language, runs=[])
    else:
        report = json.loads(args.output.read_text())
    if args.action in ("start", "followup"):
        if args.action == "followup":
            if len(report["runs"]) != 1 or not report["runs"][-1].get("result", {}).get("completed"):
                parser.error("先完成并读取本轮第一次回复。")
        task = client.call("test_ai_start", {"scenario": "reply_language"}, "local-ai-acceptance")
        if report["runs"] and task["session_id"] != report["runs"][0]["task"]["session_id"]:
            parser.error("应用已重启或验收会话不一致，停止续问。")
        report["runs"].append(dict(task=task, question=QUESTIONS[len(report["runs"])]))
    else:
        run = report["runs"][-1]
        run["result"] = client.call("test_ai_status", {"task_id": run["task"]["task_id"]}, "local-ai-acceptance")
        if run["result"]["completed"]:
            with sqlite3.connect("file:" + quote(str(DEFAULT_SQLITE_PATH)) + "?mode=ro", uri=True) as db:
                rows = db.execute("SELECT role,content FROM ai_chat_messages WHERE session_id=? ORDER BY sequence", (run["task"]["session_id"],)).fetchall()
            questions = [content for role, content in rows if role == "user"]
            assert questions == list(QUESTIONS[:len(report["runs"])]), "非本轮固定无附件问句。"
            assert rows[-1][0] == "assistant", "最终回复尚未持久化。"
            run["answer"] = rows[-1][1]
            run["english_reply"] = len(re.findall("[A-Za-z]", run["answer"])) >= 10 and not re.search("[\u4e00-\u9fff]", run["answer"])
    report["settings_unchanged"] = digest() == report["before_hash"]
    report["same_session"] = len({item["task"]["session_id"] for item in report["runs"]}) == 1
    report["passed"] = len(report["runs"]) == 2 and report["same_session"] and report["settings_unchanged"] and all(item.get("english_reply") for item in report["runs"])
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    args.output.chmod(0o600)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

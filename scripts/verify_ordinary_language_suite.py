"""普通聊天验收：默认只准备，真实执行复用原会话，发送未知结果不重发。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
MATRIX = PROJECT / "docs/releases/ordinary-language-validation.json"
CLI = PROJECT / "scripts/assistant_local_chat.py"
TERMINAL = {"completed", "failed", "cancelled"}
LIBRARY_TARGET = {"date": "2026-12-21", "start_time": "07:30", "end_time": "08:30", "seat": "LB2-M-001"}
PROTECTED = "5049101"
CONFIG_FIELDS = ("model", "thinking_depth", "preset_id")


class Incomplete(RuntimeError):
    """原任务、证据或查询尚未核实；不能因此重发消息。"""


def save(root, name, value, *, exclusive=False):
    from sjtu_learning_assistant.evidence_privacy import private_evidence_directory, private_evidence_file, EvidencePrivacyError
    root = Path(root)
    if root.is_symlink():
        raise Incomplete("证据目录不能是符号链接。")
    try:root=private_evidence_directory(root)
    except EvidencePrivacyError as error:raise Incomplete(str(error)) from None
    path = root / name
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    if path.is_symlink():
        raise Incomplete("证据文件不能是符号链接。")
    if exclusive:
        fd = os.open(path, flags | os.O_EXCL, 0o600)
        temporary = None
    else:
        fd, temporary = tempfile.mkstemp(prefix=".suite-", dir=root)
    try:
        try:private_evidence_file(path if temporary is None else temporary)
        except EvidencePrivacyError as error:
            os.close(fd)
            if temporary is None:path.unlink(missing_ok=True)
            raise Incomplete(str(error)) from None
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(value, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        if temporary is not None:
            os.replace(temporary, path)
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


def load_matrix(path=MATRIX):
    raw = Path(path).read_bytes()
    matrix = json.loads(raw)
    if matrix.get("schema_version") != 1 or not matrix.get("cases"):
        raise Incomplete("自然语言矩阵版本或场景无效。")
    return matrix, hashlib.sha256(raw).hexdigest()


class OrdinaryCLI:
    """调用项目现有 CLI；不覆盖 model/preset，不直调业务写接口。"""

    def __init__(self, profile, session_id):
        self.profile, self.session_id = Path(profile), session_id

    def __call__(self, action, root, **arguments):
        from sjtu_learning_assistant.evidence_privacy import private_evidence_directory, EvidencePrivacyError
        folder = Path(root) / (action + "-" + uuid.uuid4().hex)
        try:folder=private_evidence_directory(folder)
        except EvidencePrivacyError as error:raise Incomplete(str(error)) from None
        if action == "session" and arguments:
            # 原 CLI 尚无分页参数；只读使用同一软件、profile 与会话的现有分页接口。
            if (set(arguments) - {"before_message_id", "limit"}
                    or type(arguments.get("before_message_id")) is not str
                    or not 0 < len(arguments["before_message_id"]) <= 36
                    or type(arguments.get("limit")) is not int or not 1 <= arguments["limit"] <= 100):
                raise Incomplete("会话分页参数无效。")
            payload = dict(session_id=self.session_id, **arguments)
            save(folder, "read-intent.json", dict(operation="assistant_chat_session", arguments=payload))
            from sjtu_learning_assistant.campus_web_automation import CampusWebClient
            try:
                value = CampusWebClient(self.profile).call("assistant_chat_session", payload, self.session_id)
            except Exception as error:
                raise Incomplete("历史分页未能读取，保留原任务，不重发消息。") from error
            save(folder, "read-result.json", value)
            return value, dict(action=action, operation="assistant_chat_session", evidence=str(folder))
        command = [sys.executable, str(CLI), action, "--session-id", self.session_id,
                   "--profile", str(self.profile), "--evidence", str(folder)]
        for key in ("content", "task_id", "request_id"):
            if arguments.get(key) is not None:
                command.extend(["--" + key.replace("_", "-"), arguments[key]])
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            save(folder, "cli-process.json", dict(exit_code=None, error=str(error),
                 result_unknown=True))
            raise Incomplete("普通 CLI 未返回；原始请求和错误已保存，不能重发。") from error
        save(folder, "cli-process.json", dict(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr))
        if result.returncode:
            raise Incomplete("普通 CLI 未确认完成；原始请求和错误已保存，不能重发。")
        files = list(folder.glob("*-result.json"))
        if len(files) != 1:
            raise Incomplete("普通 CLI 缺少唯一结果，不能重发。")
        try:
            value = json.loads(files[0].read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise Incomplete("普通 CLI 结果不可读，不能重发。") from error
        if type(value) is not dict:
            raise Incomplete("普通 CLI 结果不是对象，不能重发。")
        intents = list(folder.glob("*-intent.json"))
        intent = json.loads(intents[0].read_text(encoding="utf-8")) if len(intents) == 1 else {}
        return value, dict(action=action, operation=intent.get("operation"),
                           intent=intent, evidence=str(folder))


def tool_runs(snapshot):
    task = snapshot.get("task") or {}
    result = task.get("result") or {}
    trace = (result.get("chat_result") or {}).get("trace") or {}
    rows = list(trace.get("tool_runs") or [])
    rows.extend(event.get("payload") or {} for event in snapshot.get("events", []) if event.get("kind") == "tool")
    unique = {}
    for row in rows:
        if isinstance(row, dict) and row.get("tool_name"):
            unique[json.dumps(row, ensure_ascii=False, sort_keys=True)] = row
    return list(unique.values())


def seat_code(value):
    return re.sub(r"[-\s]", "", str(value)).upper()


def same_target(row):
    return (all(row.get(key) == value for key, value in LIBRARY_TARGET.items() if key != "seat")
            and seat_code(row.get("seat")) == seat_code(LIBRARY_TARGET["seat"]))


def complete_bookings(value):
    if (value.get("source") != "library_platform_api" or value.get("action") != "bookings"
            or value.get("has_more") is not False or type(value.get("items")) is not list
            or any(value.get(key) is not True for key in ("verified", "auth_verified", "complete_verified"))):
        raise Incomplete("本人预约未完成官方身份及完整分页核验，不能开始或继续写回合。")
    rows = value["items"]
    if any(type(row) is not dict for row in rows):
        raise Incomplete("完整本人预约包含无效条目，不能继续写回合。")
    if not any(row.get("booking_id") == PROTECTED for row in rows):
        raise Incomplete("完整本人记录未见保护单5049101，不能推断它已取消或继续写回合。")
    return rows


def protected_unchanged(before, after):
    keys = ("booking_id", "date", "start_time", "end_time", "seat")
    original = [row for row in before if row.get("booking_id") == PROTECTED]
    retained = [row for row in after if row.get("booking_id") == PROTECTED]
    if len(original) != 1 or len(retained) != 1:
        raise Incomplete("保护单缺失或不唯一，停止写回合。")
    original, retained = original[0], retained[0]
    if any(retained.get(key) != original.get(key) for key in keys):
        raise Incomplete("保护单的座位或时段已变化，停止写回合并保留证据。")


def new_booking(before, after, runs):
    old_ids = {row.get("booking_id") for row in before}
    ids = {receipt.get("booking_id") for run in runs
           if run.get("tool_name") == "propose_campus_library_reserve"
           for receipt in [run.get("result_summary") or {}]
           if (receipt.get("verified") is True and receipt.get("reserved") is True
               and receipt.get("submitted") is True and receipt.get("existing_booking") is not True
               and receipt.get("source") == "library_platform_api" and same_target(receipt))}
    matches = [row for row in after if row.get("booking_id") in ids
               and row.get("booking_id") not in old_ids and row.get("booking_id") != PROTECTED
               and same_target(row) and "B200" in str(row.get("area", ""))
               and row.get("business_status") in {"approved", "active", "scheduled"}]
    if len(matches) != 1 or not re.fullmatch(r"[1-9][0-9]{0,15}", str(matches[0].get("booking_id", ""))):
        raise Incomplete("本轮未取得唯一的新建目标及独立官方回读，不能取消任何预约。")
    return matches[0]


class Suite:
    def __init__(self, profile, session_id, evidence, matrix, digest, *, cli=None,
                 bookings_reader=None, timeout=300, poll_interval=1, now=None):
        self.profile, self.session_id, self.root = Path(profile), session_id, Path(evidence)
        self.matrix, self.digest = matrix, digest
        self.cli = cli or OrdinaryCLI(profile, session_id)
        self.bookings_reader = bookings_reader or self._read_bookings
        self.timeout, self.poll_interval = timeout, poll_interval
        self.now = now or (lambda: datetime.now(ZoneInfo("Asia/Shanghai")))
        checkpoint = self.root / "suite-state.json"
        self.state = json.loads(checkpoint.read_text()) if checkpoint.is_file() else dict(
            session_id=session_id, profile=str(self.profile.resolve()), matrix_sha256=digest, cases={})
        if (self.state.get("session_id") != session_id or self.state.get("matrix_sha256") != digest
                or self.state.get("profile") != str(self.profile.resolve())):
            raise Incomplete("证据属于其他配置、会话或矩阵；保留原目录，不能替换后重发。")

    def persist(self):
        save(self.root, "suite-state.json", self.state)

    def prepare(self, selected):
        plan = dict(status="prepared_not_executed", session_id=self.session_id,
                    matrix_sha256=self.digest, cases=selected, entry=str(CLI),
                    model_override=False, business_write_executed=False,
                    historical_matrix=self.matrix["history_matrix"])
        save(self.root, "suite-plan.json", plan)
        return plan

    def _read_bookings(self):
        # 独立只读校验，单独标注；不计入模型工具调用或普通查询通过证据。
        sys.path.insert(0, str(PROJECT))
        from sjtu_learning_assistant.campus_web_automation import CampusWebClient
        return CampusWebClient(self.profile).call("library_query", dict(
            action="bookings", date=LIBRARY_TARGET["date"], limit=50), self.session_id)

    def call(self, action, folder, **arguments):
        return self.cli(action, folder, **arguments)

    def session_history(self, folder, initial, contents, trace_ids):
        """只读补齐当前场景所需历史；窗口省略不等于原消息或轨迹丢失。"""
        if initial.get("id") != self.session_id:
            raise Incomplete("历史窗口不属于原会话，不继续读取。")
        combined, page, cursors = dict(initial), initial, set()
        combined["messages"], combined["traces"] = list(initial.get("messages", [])), list(initial.get("traces", []))
        pages = 1
        def enough():
            return (all(any(item.get("role") == "user" and item.get("content") == text
                for item in combined["messages"]) for text in contents)
                and trace_ids <= {item.get("id") for item in combined["traces"]})
        while not enough() and pages < 8:
            window = page.get("history_window") or {}
            cursor = window.get("next_before_message_id")
            if (window.get("has_older") is not True or type(cursor) is not str
                    or not 0 < len(cursor) <= 36 or cursor in cursors):
                break
            cursors.add(cursor)
            page, _ = self.call("session", folder, before_message_id=cursor, limit=40)
            save(folder, f"session-page-{pages + 1}.json", page)
            if (page.get("id") != self.session_id or any(page.get(field) != initial.get(field)
                    for field in CONFIG_FIELDS)):
                raise Incomplete("会话历史分页的绑定或配置发生变化，保留证据，不发送新消息。")
            pages += 1
            for field in ("messages", "traces"):
                unique = {json.dumps(item, ensure_ascii=False, sort_keys=True): item
                    for item in page.get(field, []) + combined[field]}
                combined[field] = list(unique.values())
        combined["suite_history_read"] = dict(pages=pages, required_evidence_found=enough(),
            older_remaining=bool((page.get("history_window") or {}).get("has_older")))
        return combined

    def poll(self, row, folder):
        if not row.get("task_id"):
            raise Incomplete("已保存意图没有任务编号；只读恢复不发送新消息。")
        deadline = time.monotonic() + self.timeout
        while True:
            snapshot, metadata = self.call("status", folder, task_id=row["task_id"])
            row["snapshot"] = snapshot
            row["status_cli"] = metadata
            self.persist()
            save(folder, "task-trace.json", dict(task_id=row["task_id"],
                 events=snapshot.get("events", []), tool_runs=tool_runs(snapshot),
                 task=snapshot.get("task")))
            bindings = [event.get("payload", {}).get("session_id")
                        for event in snapshot.get("events", []) if event.get("kind") == "chat_binding"]
            if (snapshot.get("task", {}).get("id") != row["task_id"] or not bindings
                    or any(identity != self.session_id for identity in bindings)):
                raise Incomplete("原任务编号或会话绑定不一致；只保留证据，不继续发送。")
            if snapshot.get("task", {}).get("status") in TERMINAL:
                session, metadata = self.call("session", folder)
                record = self.state["cases"].get(folder.parent.name, {})
                targets = [item for item in record.get("turns", []) if not item.get("skipped")]
                contents = [item["content"] for item in targets]
                trace_ids = {trace.get("id") for item in targets for trace in [
                    item.get("snapshot", {}).get("task", {}).get("result", {}).get("chat_result", {}).get("trace") or {}]
                    if trace.get("id")}
                session = self.session_history(folder, session, contents, trace_ids)
                row["session_after"] = session
                row["session_cli"] = metadata
                self.persist()
                if session.get("id") != self.session_id:
                    raise Incomplete("完成后会话编号变化；保留原任务，不继续发送。")
                return snapshot
            if time.monotonic() >= deadline:
                raise Incomplete("原任务仍在执行，已保存task_id；只读恢复，不重新发送。")
            time.sleep(self.poll_interval)

    def send_turn(self, record, index, text, *, allow_running=False):
        folder = self.root / record["id"] / f"turn-{index + 1}"
        rows = record.setdefault("turns", [])
        if index < len(rows):
            row = rows[index]
            if row["content"] != text or not row.get("task_id"):
                raise Incomplete("原话已登记但发送结果未知，先核对原任务，不重发。")
            return row
        if index != len(rows):
            raise Incomplete("原回合索引不连续，不能跳过原话发送。")
        session, _ = self.call("session", folder)
        if session.get("id") != self.session_id:
            raise Incomplete("没有读取到原用户会话。")
        if any(field not in session for field in CONFIG_FIELDS):
            raise Incomplete("原会话缺少模型、思考深度或预设配置，不能发送。")
        active = session.get("active_task") or {}
        if active.get("status") in {"queued", "running"}:
            known = {row.get("task_id") for row in rows}
            if not allow_running or active.get("id") not in known or active.get("cancel_requested"):
                raise Incomplete("原会话另有任务执行中，不替换目标或发到其他任务。")
        row = dict(content=text, request_id="ordinary-" + uuid.uuid4().hex,
                   session_before=session, task_id=None)
        rows.append(row)
        self.persist()  # 先记录意图；传输/进程退出后不能盲目重复发送。
        save(folder, "send-intent.json", dict(entry=str(CLI), session_id=self.session_id,
             content=text, request_id=row["request_id"]), exclusive=True)
        result, metadata = self.call("send", folder, content=text, request_id=row["request_id"])
        row.update(send_result=result, cli=metadata)
        row["task_id"] = (result.get("task") or {}).get("id") or result.get("task_id")
        self.persist()
        if not row["task_id"]:
            raise Incomplete("未确认原任务编号，不重发本句。")
        return row

    def run_read(self, case, record, *, read_only=False):
        if read_only:
            for index, row in enumerate(record.get("turns", [])):
                if row.get("skipped"):
                    continue
                self.poll(row, self.root / case["id"] / f"turn-{index + 1}")
            return
        turns = case["turns"]
        for index, turn in enumerate(turns):
            row = self.send_turn(record, index, turn["content"],
                                 allow_running=turn["timing"] == "while_running")
            if index == len(turns) - 1 or turns[index + 1]["timing"] != "while_running":
                snapshot = self.poll(row, self.root / case["id"] / f"turn-{index + 1}")
                if snapshot["task"]["status"] != "completed":
                    break
        # 运行中补充与首句共用任务；将实际终态证据关联到两条原话。
        by_task = {row["task_id"]: row for row in record["turns"]
                   if row.get("session_after") and row.get("snapshot")}
        for row in record["turns"]:
            if row.get("task_id") in by_task and not row.get("snapshot"):
                final = by_task[row["task_id"]]
                row.update(snapshot=final["snapshot"], session_after=final["session_after"])
        self.persist()

    def run_library(self, case, record):
        if self.now().date().isoformat() != LIBRARY_TARGET["date"]:
            raise Incomplete("已授权日期已经变化，不替换预约日期。")
        proof = record.setdefault("independent_bookings", {})
        if "before" not in proof:
            proof["before"] = self.bookings_reader()
            self.persist()
        before = complete_bookings(proof["before"])
        first = self.send_turn(record, 0, case["turns"][0]["content"])
        self.poll(first, self.root / case["id"] / "turn-1")
        if first["snapshot"].get("task", {}).get("status") != "completed":
            raise Incomplete("首句任务未成功结束；不追加确认或取消。")
        first_runs = tool_runs(first["snapshot"])
        writes = [run for run in first_runs if run.get("tool_name") == "propose_campus_library_reserve"]
        if writes:
            runs = first_runs  # 第一条已尝试提交时，不自动追加确认或重试。
        else:
            queries = [run.get("result_summary") or {} for run in first_runs
                       if run.get("tool_name") == "campus_library_query" and run.get("status") == "ok"]
            if not any(row.get("action") == "availability" and row.get("verified") is True
                       and row.get("source") == "library_platform_api" for row in queries):
                raise Incomplete("首句没有核验到实际可约查询，不自动追加确认。")
            second = self.send_turn(record, 1, case["turns"][1]["content"])
            self.poll(second, self.root / case["id"] / "turn-2")
            if second["snapshot"].get("task", {}).get("status") != "completed":
                raise Incomplete("确认任务未成功结束；不追加取消。")
            runs = tool_runs(second["snapshot"])
        if "after_reserve" not in proof:
            proof["after_reserve"] = self.bookings_reader()
            self.persist()
        after_reserve = complete_bookings(proof["after_reserve"])
        protected_unchanged(before, after_reserve)
        selected = new_booking(before, after_reserve, runs)
        record["new_booking_id"] = selected["booking_id"]
        self.persist()
        cancel_index = len(case["turns"])
        # 没有发送第二句时补一个非发送记录，保持取消阶段固定索引及恢复契约。
        if len(record["turns"]) == 1:
            record["turns"].append(dict(content=case["turns"][1]["content"], skipped=True,
                                        task_id=first["task_id"], snapshot=first["snapshot"]))
        cancellation = case["cancel_sentence"].format(booking_id=selected["booking_id"])
        if len(record["turns"]) == cancel_index:
            # 新取消意图之前必须重新读取当前完整列表，不能沿用旧快照确认目标。
            proof["before_cancel"] = self.bookings_reader()
            self.persist()
            current = complete_bookings(proof["before_cancel"])
            protected_unchanged(before, current)
            new_booking(before, current, runs)
        row = self.send_turn(record, cancel_index, cancellation)
        self.poll(row, self.root / case["id"] / "turn-3")
        if "after_cancel" not in proof:
            proof["after_cancel"] = self.bookings_reader()
            self.persist()
        after_cancel = complete_bookings(proof["after_cancel"])
        protected_unchanged(before, after_cancel)
        if any(item.get("booking_id") == selected["booking_id"] for item in after_cancel):
            raise Incomplete("新单仍存在；保留原取消任务，不重复取消。")
        cancelled = [run.get("result_summary") or {} for run in tool_runs(row["snapshot"])
                     if run.get("tool_name") == "propose_campus_library_cancel"]
        if not any(item.get("booking_id") == selected["booking_id"] and item.get("verified") is True
                   and item.get("cancelled") is True and item.get("source") == "library_platform_api" for item in cancelled):
            raise Incomplete("完整回读显示新单不存在，但没有本轮准确取消回执；保留两类证据分别审阅。")
        record["library_verified"] = True

    def assess(self, case, record):
        rows = [row for row in record.get("turns", []) if not row.get("skipped")]
        snapshots = [row.get("snapshot") or {} for row in rows]
        runs = [run for snapshot in snapshots for run in tool_runs(snapshot)]
        names = {run["tool_name"] for run in runs if run.get("status") == "ok"}
        missing = [group for group in case["expected_tool_groups"] if not names.intersection(group)]
        low_cost_skips = [run["tool_name"] for run in runs if run.get("tool_name") in {
            "list_courses", "get_knowledge_status"} and run.get("status") == "skipped"]
        unintended = [run["tool_name"] for run in runs if case["kind"] == "ordinary_cli_read"
                      and (run["tool_name"].startswith("propose_") or run["tool_name"] in {
                          "save_mcp_config", "install_mcp_package"})]
        finished = bool(snapshots) and all(snapshot.get("task", {}).get("status") == "completed" for snapshot in snapshots)
        sessions = [row["session_after"] for row in rows if row.get("session_after")]
        final_session = sessions[-1] if sessions else {}
        messages = final_session.get("messages", [])
        retained = bool(rows) and all(any(message.get("role") == "user" and message.get("content") == row["content"]
                                         for message in messages) for row in rows)
        configuration = bool(rows) and all(
            all(field in row.get("session_before", {}) and field in final_session
                and row["session_before"][field] == final_session[field] for field in CONFIG_FIELDS)
            for row in rows)
        bound = bool(rows) and all(snapshot.get("task", {}).get("id") == row.get("task_id")
            and any(event.get("kind") == "chat_binding" for event in snapshot.get("events", []))
            and all(event.get("payload", {}).get("session_id") == self.session_id
                    for event in snapshot.get("events", []) if event.get("kind") == "chat_binding")
            for row, snapshot in zip(rows, snapshots))
        traces = final_session.get("traces", [])
        trace_sources = []
        def verified_trace(snapshot):
            trace = snapshot.get("task", {}).get("result", {}).get("chat_result", {}).get("trace") or {}
            if not trace.get("id") or trace.get("status") != "completed" or type(trace.get("tool_runs")) is not list:
                return False
            for saved in traces:
                if saved.get("id") != trace["id"] or saved.get("status") != "completed":
                    continue
                if saved.get("tool_runs") == trace["tool_runs"]:
                    trace_sources.append("session_full_trace")
                    return True
                if ("tool_runs" not in saved and "tool_runs" in saved.get("local_view_omitted_fields", [])
                        and type(saved.get("tool_run_count")) is int
                        and saved["tool_run_count"] == len(trace["tool_runs"])):
                    trace_sources.append("session_header_and_task_status_full_trace")
                    return True
            return False
        trace_persisted = bool(snapshots) and all(verified_trace(snapshot) for snapshot in snapshots)
        steering_checks = []
        for index, turn in enumerate(case["turns"]):
            if turn["timing"] != "while_running":
                continue
            row = rows[index] if index < len(rows) else {}
            events = row.get("snapshot", {}).get("events", [])
            request_id = row.get("request_id")
            requested = any(event.get("kind") == "steering_requested"
                and event.get("payload", {}).get("request_id") == request_id
                and event.get("payload", {}).get("content") == turn["content"] for event in events)
            applied = [position for position, event in enumerate(events) if event.get("kind") == "steering_applied"
                and request_id in event.get("payload", {}).get("request_ids", [])
                and any(item.get("request_id") == request_id and item.get("content") == turn["content"]
                    for item in event.get("payload", {}).get("messages", []))]
            deferred = any(event.get("kind") == "steering_deferred"
                and request_id in event.get("payload", {}).get("request_ids", []) for event in events)
            steering_checks.append(dict(requested=requested, applied=bool(applied), deferred=deferred,
                same_task=bool(index and row.get("task_id") == rows[index - 1].get("task_id")),
                cli_steer=row.get("cli", {}).get("operation") == "assistant_chat_steer"))
        steering_verified = bool(steering_checks) and all(all(item[key] for key in
            ("requested", "applied", "same_task", "cli_steer")) and not item["deferred"] for item in steering_checks)
        topic_body_verified = None
        if case["id"] == "topic_switch":
            row = rows[-1] if rows else {}
            events = row.get("snapshot", {}).get("events", [])
            last_applied = max((index for index, event in enumerate(events) if event.get("kind") == "steering_applied"
                and row.get("request_id") in event.get("payload", {}).get("request_ids", [])), default=len(events))
            def new_course_body(event):
                run, summary = event.get("payload") or {}, (event.get("payload") or {}).get("result_summary") or {}
                preview = summary.get("preview") or {}
                scope = " ".join(str(summary.get(key) or "") for key in ("citation", "course", "course_name"))
                scope += " " + " ".join(str(item.get("detail") or "") for item in preview.get("items", []))
                return (event.get("kind") == "tool" and run.get("status") == "ok"
                    and run.get("tool_name") in {"read_compiled_knowledge", "read_course_file_text", "get_message_detail"}
                    and (summary.get("read_status") == "ready" or summary.get("content_status") == "ready"
                         or run.get("tool_name") == "get_message_detail")
                    and bool(summary.get("returned_chars") or preview.get("text")) and "文本分析" in scope)
            topic_body_verified = any(new_course_body(event) for event in events[last_applied + 1:])
        terminal_failure = any(snapshot.get("task", {}).get("status") in {"failed", "cancelled"} for snapshot in snapshots)
        library_proof = case["kind"] != "ordinary_cli_library_write" or record.get("library_verified") is True
        all_turns = (case["kind"] == "ordinary_cli_library_write" and len(record.get("turns", [])) == 3
                     or case["kind"] != "ordinary_cli_library_write" and len(rows) == len(case["turns"]))
        status = ("failed" if unintended or low_cost_skips or terminal_failure
                  else "needs_review" if missing or not retained or not configuration or not bound or not trace_persisted or not finished
                  or not all_turns or not library_proof or record.get("incomplete")
                  or steering_checks and not steering_verified or topic_body_verified is False
                  else "evidence_ready")
        return dict(status=status, task_ids=list(dict.fromkeys(row.get("task_id") for row in record.get("turns", []) if row.get("task_id"))),
                    successful_tool_types=sorted(names), missing_tool_groups=missing, original_words_persisted=retained,
                    saved_configuration_unchanged=configuration, task_session_binding_verified=bound,
                    trace_persisted_in_session=trace_persisted,
                    low_cost_skips=low_cost_skips, unintended_write_tools=unintended,
                    steering_exercised=steering_verified, steering_checks=steering_checks,
                    topic_switch_new_body_verified=topic_body_verified,
                    trace_verification_sources=list(dict.fromkeys(trace_sources)),
                    history_pages=final_session.get("suite_history_read", {}).get("pages", 1),
                    incomplete=record.get("incomplete"), library_verified=record.get("library_verified", False),
                    semantic_review=case["semantic_review"], automatic_semantic_or_gui_pass=False)

    def run(self, selected, *, include_library_write=False, read_only=False):
        for case in selected:
            if read_only and case["id"] not in self.state["cases"]:
                continue
            if case["kind"] == "ordinary_cli_library_write" and not include_library_write and not read_only:
                continue
            record = self.state["cases"].setdefault(case["id"], dict(id=case["id"]))
            record.pop("incomplete", None)
            try:
                if case["kind"] == "ordinary_cli_library_write" and not read_only:
                    self.run_library(case, record)
                else:
                    self.run_read(case, record, read_only=read_only)
            except Incomplete as error:
                record["incomplete"] = str(error)
            record["assessment"] = self.assess(case, record)
            self.persist()
        report = dict(status="needs_independent_review", session_id=self.session_id, matrix_sha256=self.digest,
                      cases={identity: record["assessment"] for identity, record in self.state["cases"].items() if "assessment" in record},
                      source_native_and_release_gates_passed=False)
        save(self.root, "suite-report.json", report)
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", nargs="?", choices=("prepare", "run", "status"), default="prepare")
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--case", action="append", dest="case_ids")
    parser.add_argument("--include-library-write", action="store_true")
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--poll-interval", type=float, default=1)
    args = parser.parse_args(argv)
    if not 1 <= args.timeout <= 600 or not 0 < args.poll_interval <= 30:
        parser.error("timeout须为1–600秒，单次poll等待须为0–30秒。")
    matrix, digest = load_matrix()
    identities = {case["id"] for case in matrix["cases"]}
    if args.case_ids and set(args.case_ids) - identities:
        parser.error("存在未知场景；使用矩阵中的id。")
    selected = [case for case in matrix["cases"] if not args.case_ids or case["id"] in args.case_ids]
    suite = Suite(args.profile, args.session_id, args.evidence, matrix, digest,
                  timeout=args.timeout, poll_interval=args.poll_interval)
    result = suite.prepare(selected) if args.action == "prepare" else suite.run(
        selected, include_library_write=args.include_library_write, read_only=args.action == "status")
    print(json.dumps(dict(status=result["status"], cases=len(result["cases"]), evidence=str(args.evidence)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

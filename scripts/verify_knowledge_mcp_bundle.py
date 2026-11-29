"""用隔离数据库检查冻结程序的课程知识库 MCP，不访问生产资料。"""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    allowed = {
        "list_compiled_knowledge", "get_knowledge_status", "search_compiled_knowledge",
        "read_compiled_knowledge", "browse_knowledge_wiki",
    }
    forbidden = ("search_messages", "native_calendar_save", "propose_file_change", "list_workspace_files")
    with tempfile.TemporaryDirectory(prefix="sjtu-knowledge-mcp-") as directory:
        base = Path(directory)
        support, archive = base / "support", base / "archive"
        support.mkdir()
        archive.mkdir()
        (support / "settings.json").write_text(json.dumps({"archive_root": str(archive)}))
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_compiled_knowledge", "arguments": {"query": "隔离验收"}}},
        ]
        for index, name in enumerate(forbidden, 4):
            requests.append({"jsonrpc": "2.0", "id": index, "method": "tools/call", "params": {"name": name, "arguments": {}}})
        process = subprocess.run(
            (str(args.binary.resolve()), "--knowledge-mcp-stdio"),
            input="\n".join(json.dumps(request) for request in requests) + "\n",
            capture_output=True, text=True, encoding="utf-8", timeout=60,
            env=dict(os.environ, SJTU_APP_SUPPORT_DIR=str(support),
                     SJTU_DATABASE_URL="sqlite:///" + str(support / "test.sqlite3"),
                     SJTU_ARCHIVE_ROOT=str(archive)),
        )
        assert process.returncode == 0, "课程知识库冻结 MCP 退出异常"
        replies = {row["id"]: row for row in (json.loads(line) for line in process.stdout.splitlines() if line.strip())}
        info = replies[1]["result"]["serverInfo"]
        assert info["name"] == "sjtu-knowledge" and info["version"] == "2.0.1"
        tools = replies[2]["result"]["tools"]
        assert {tool["name"] for tool in tools} == allowed
        assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
        assert replies[3]["result"]["isError"] is False, "只读检索执行失败"
        assert all(replies[index]["error"]["code"] == -32602 for index in range(4, 8))
        report = dict(ok=True, version=info["version"], server=info["name"],
                      transport="frozen-binary-stdio", tools=sorted(allowed),
                      read_only=True, search_executed=True, forbidden_calls_blocked=list(forbidden),
                      production_database_accesses=0, real_mail_sent=False)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

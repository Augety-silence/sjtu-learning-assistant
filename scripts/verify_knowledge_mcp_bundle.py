"""用隔离数据库检查冻结程序的课程知识库 MCP，不访问生产资料。"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sjtu_learning_assistant import __version__


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    allowed = {
        "list_compiled_knowledge", "get_knowledge_status", "search_compiled_knowledge",
        "read_compiled_knowledge", "browse_knowledge_wiki", "get_course_profile",
    }
    forbidden = ("search_messages", "native_calendar_save", "propose_file_change", "list_workspace_files")
    with tempfile.TemporaryDirectory(prefix="sjtu-knowledge-mcp-") as directory:
        base = Path(directory).resolve()
        support, archive = base / "support", base / "archive"
        support.mkdir()
        archive.mkdir()
        (support / "settings.json").write_text(json.dumps({"archive_root": str(archive)}), encoding="utf-8")
        isolated_env = dict(os.environ, SJTU_APP_SUPPORT_DIR=str(support),
                            SJTU_DATABASE_URL="sqlite:///" + str(support / "test.sqlite3"),
                            SJTU_ARCHIVE_ROOT=str(archive))
        # 模拟已初始化的应用资料库；所有建表和样本文档只存在于临时目录。
        subprocess.run(
            (sys.executable, "-c", "from sjtu_learning_assistant.database import create_database_engine; "
             "from sjtu_learning_assistant.models import Base; "
             "engine=create_database_engine(); Base.metadata.create_all(engine); engine.dispose()"),
            env=isolated_env, check=True, timeout=30,
        )
        relative = "学期/合成课程/课件/笔记.txt"
        original = archive / relative
        original.parent.mkdir(parents=True)
        original.write_bytes("合成原件".encode("utf-8"))
        mirror = archive / "Knowledge Markdown" / "Courses" / (relative + ".md")
        mirror.parent.mkdir(parents=True)
        mirror.write_bytes("# 知识库检索验收\n隔离验收：正文读取成功。\n".encode("utf-8"))
        marker = archive / "Knowledge Markdown" / "99_System" / "Course-Sync.json"
        marker.parent.mkdir()
        marker.write_text(json.dumps({"version": 1, "source_root": str(archive),
                                     "items": {relative: {"text_ready": True, "status": "completed", "contract": "course-summary-v1"}}}), encoding="utf-8", newline="\n")
        # 真实源码构建合成 Wiki，冻结程序独立读取地图、概念及 MD。
        # 不依赖冻结 MCP 提供写工具；不触碰生产资料或调用模型。
        build_source = '''
import json
from sjtu_learning_assistant.database import create_database_engine
from sjtu_learning_assistant.compiled_knowledge import CompiledKnowledge
from sjtu_learning_assistant.knowledge_wiki import CourseWiki
def runner(model, system, content):
    data=json.loads(content); ids=[s['id'] for s in data['sources']]
    if 'draft' in data:
        return json.dumps(dict(approved=True, covered_documents=ids, issues=[]))
    return json.dumps(dict(title='合成课程知识地图', overview='隔离来源 '+f'[source:{ids[0]}]',
        covered_documents=ids, concepts=[dict(name='正文验收', aliases=['读取资料'],
        markdown='隔离验收正文读取成功。 '+f'[source:{ids[0]}]', source_ids=ids)], relations=[]))
engine=create_database_engine()
try:
    knowledge=CompiledKnowledge(engine=engine); wiki=CourseWiki(knowledge, runner)
    assert wiki.refresh()['built']==1
    course=wiki.browse()['items'][0]
    print(json.dumps(dict(map_id=course['page_id'], concept_id=course['topics'][0]['id'],
                         document_id=course['documents'][0]['id'])))
finally:
    engine.dispose()
'''
        built = subprocess.run((sys.executable, "-c", build_source), env=isolated_env, check=True,
                               capture_output=True, text=True, encoding="utf-8", timeout=30)
        identities = json.loads(built.stdout)
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "search_compiled_knowledge", "arguments": {"query": "隔离验收"}}},
        ]
        for index, name in enumerate(forbidden, 4):
            requests.append({"jsonrpc": "2.0", "id": index, "method": "tools/call", "params": {"name": name, "arguments": {}}})
        for identity, name, arguments in (
            (8, "browse_knowledge_wiki", {}),
            (9, "browse_knowledge_wiki", {"page_id": identities["map_id"]}),
            (10, "browse_knowledge_wiki", {"page_id": identities["concept_id"]}),
            (11, "read_compiled_knowledge", {"document_id": identities["document_id"]}),
        ):
            requests.append({"jsonrpc": "2.0", "id": identity, "method": "tools/call",
                             "params": {"name": name, "arguments": arguments}})
        process = subprocess.run(
            (str(args.binary.resolve()), "--knowledge-mcp-stdio"),
            input="\n".join(json.dumps(request) for request in requests) + "\n",
            capture_output=True, text=True, encoding="utf-8", timeout=60,
            env=isolated_env,
        )
        require(process.returncode == 0, "课程知识库冻结 MCP 退出异常")
        replies = {row["id"]: row for row in (json.loads(line) for line in process.stdout.splitlines() if line.strip())}
        info = replies[1]["result"]["serverInfo"]
        require(info["name"] == "sjtu-knowledge" and info["version"] == __version__, "MCP 身份或版本不一致")
        tools = replies[2]["result"]["tools"]
        require({tool["name"] for tool in tools} == allowed, "MCP 工具范围不一致")
        require(all(tool["annotations"]["readOnlyHint"] for tool in tools), "MCP 工具不是只读")
        require(replies[3]["result"]["isError"] is False, "只读检索执行失败")
        require("正文读取成功" in json.dumps(replies[3], ensure_ascii=False), "冻结 MCP 未返回真实样本文字")
        require(original.read_text(encoding="utf-8") == "合成原件", "样本原件被修改")
        require(all(replies[index]["error"]["code"] == -32602 for index in range(4, 8)), "越权调用未阻止")
        require(all(replies[index]["result"]["isError"] is False for index in range(8, 12)), "冻结 Wiki/MD 链路失败")
        require("合成课程知识地图" in json.dumps(replies[9], ensure_ascii=False), "冻结地图正文不可读")
        require(identities["document_id"] in json.dumps(replies[10]), "冻结概念来源ID不一致")
        require("正文读取成功" in json.dumps(replies[11], ensure_ascii=False), "冻结原 MD 不可读")
        report = dict(ok=True, version=info["version"], server=info["name"],
                      transport="frozen-binary-stdio", tools=sorted(allowed),
                      read_only=True, search_executed=True, synthetic_text_found=True,
                      wiki_map_read=True, wiki_concept_read=True, source_markdown_read=True,
                      synthetic_original_unchanged=True, forbidden_calls_blocked=list(forbidden),
                      production_database_accesses=0, real_mail_sent=False)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""冻结包应用知识树烟测；隔离数据库与固定模型，不触碰生产数据。"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from sqlalchemy import create_engine
from .app_guide import get_app_guide
from .agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry


class FixedClient:
    def chat_completion(self, messages, **kwargs):
        if "bundled_app_guide" not in messages[0]["content"]:
            raise RuntimeError("冻结包缺少应用指南上下文。")
        if not kwargs["tools"] or any(row["function"]["name"] != "get_app_guide" for row in kwargs["tools"]):
            raise RuntimeError("应用操作问答暴露了无关工具。")
        return {"content": "设置 → 通用 → 发送快捷键。", "finish_reason": "stop", "tool_calls": []}


def verify():
    engine = create_engine("sqlite://")
    try:
        _, presets = PresetLoader().load()
        registry = ReadOnlyToolRegistry(engine)
        cases = []
        for identity in ("general", "knowledge"):
            loop = AgentLoop(FixedClient(), registry, presets[identity])
            question = "发送快捷键在哪"
            result = loop.run([{"role": "user", "content": question}], user_text=question, max_tokens=500, temperature=0)
            cases.append(dict(agent=identity, ok=result.status == "completed" and
                              [row["tool_name"] for row in result.tool_runs] == ["get_app_guide"]))
        guide = get_app_guide(section_id="architecture")
        return dict(ok=all(row["ok"] for row in cases) and guide["count"] == 1,
                    version=guide["version"], revision=guide["revision"], nodes=len(guide["tree"]),
                    isolated_database=True, live_model=False, production_writes=0, cases=cases)
    finally:
        engine.dispose()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = verify()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

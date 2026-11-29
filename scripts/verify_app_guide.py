"""应用指南验证；--live 使用本机已配置模型，只发送应用操作问题。"""
import argparse
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    from sjtu_learning_assistant.app_guide_self_test import verify
    if not args.live:
        report = verify()
    else:
        from sqlalchemy import create_engine
        from sjtu_learning_assistant.ai_keychain import get_ai_api_key
        from sjtu_learning_assistant.ai_classifier import OpenAIClassificationClient
        from sjtu_learning_assistant.local_settings import SettingsStore
        from sjtu_learning_assistant.agent_runtime import AgentLoop, PresetLoader, ReadOnlyToolRegistry
        settings = SettingsStore().load()
        key = get_ai_api_key()
        engine = create_engine("sqlite://")
        client = OpenAIClassificationClient(api_key=key, base_url=settings.ai_base_url,
                                             model=settings.ai_model, timeout=45, limiter=lambda: None)
        key = None
        try:
            _, presets = PresetLoader().load()
            registry = ReadOnlyToolRegistry(engine)
            cases = []
            for question, expected in (("发送快捷键在哪？简短告诉我入口", ("设置", "通用")),
                                      ("怎么配置 Tavily 联网搜索？告诉我正确页面与工具权限", ("MCP", "tavily_search")),
                                      ("Word/PPT 怎么输出？告诉我入口和确认步骤", ("工作区", "确认")),
                                      ("我们应用的整体项目架构是怎样的？简短介绍前后端与AI模块", ("Python", "AgentLoop"))):
                started = time.monotonic()
                result = AgentLoop(client, registry, presets["general"], timeout_seconds=90).run(
                    [{"role": "user", "content": question}], user_text=question, max_tokens=1200, temperature=0)
                tools = [row["tool_name"] for row in result.tool_runs]
                cases.append(dict(question=question, answer=result.content, status=result.status, tools=tools,
                                  seconds=round(time.monotonic()-started, 2),
                                  ok=result.status == "completed" and tools and set(tools) == {"get_app_guide"}
                                  and all(word.casefold() in result.content.casefold() for word in expected)))
            report = dict(ok=all(row["ok"] for row in cases), live_model=True, model=settings.ai_model,
                          isolated_database=True, production_user_data_writes=0, cases=cases)
        finally:
            client.close()
            engine.dispose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(dict(ok=report["ok"], live_model=args.live), ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

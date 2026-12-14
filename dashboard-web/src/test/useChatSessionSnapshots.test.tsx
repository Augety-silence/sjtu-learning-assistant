// @vitest-environment jsdom
import { afterEach, expect, it } from "vitest";
import type { AIChatSession } from "@/lib/types";
import { useChatSessionSnapshots } from "@/lib/useChatSessionSnapshots";
import { act, cleanup, renderHook } from "@/test/render";

const session = (id: string): AIChatSession => ({
  id,
  title: id,
  model: "auto",
  thinking_depth: "standard",
  preset_id: "general",
  messages: [{ id: id + "-user", role: "user", content: "分析资料" }],
  traces: [],
});
afterEach(cleanup);

it("切到其他会话后原任务的流式正文和轨迹仍更新，返回合并历史不会丢失", () => {
  const { result } = renderHook(useChatSessionSnapshots);
  act(() => result.current.setActive(session("a")));
  act(() => result.current.setActive(session("b")));
  act(() =>
    result.current.updateSession(
      "a",
      (current) =>
        current && {
          ...current,
          messages: [
            ...current.messages,
            { id: "stream-task-a", role: "assistant", content: "第一段结论" },
          ],
          traces: [
            {
              id: "stream-task-a",
              preset_id: "general",
              status: "running",
              steps: 1,
              tool_runs: [],
            },
          ],
        },
    ),
  );
  expect(result.current.active?.id).toBe("b");
  act(() =>
    result.current.setActive(result.current.mergeSession(session("a"))),
  );
  expect(
    result.current.active?.messages.map((message) => message.content),
  ).toEqual(["分析资料", "第一段结论"]);
  expect(result.current.active?.traces[0].id).toBe("stream-task-a");
});

it("后台任务完成后保留最终回答，旧运行快照不能重新激活已完成任务", () => {
  const { result } = renderHook(useChatSessionSnapshots);
  act(() => result.current.setActive(session("a")));
  act(() => result.current.setActive(session("b")));
  act(() => {
    result.current.updateSession(
      "a",
      (current) =>
        current && {
          ...current,
          active_task: null,
          messages: [
            ...current.messages,
            { id: "answer-a", role: "assistant", content: "最终结论" },
          ],
        },
    );
    result.current.markTaskCompleted("a", "task-a");
  });
  act(() =>
    result.current.setActive(
      result.current.mergeSession({
        ...session("a"),
        active_task: {
          id: "task-a",
          status: "running",
          user_message_id: "a-user",
          cancel_requested: false,
        },
      }),
    ),
  );
  expect(result.current.active?.messages[1].content).toBe("最终结论");
  expect(result.current.active?.active_task).toBeNull();
});

it("同一会话的新任务仍可从后台绑定，不能因旧任务已完成而屏蔽", () => {
  const { result } = renderHook(useChatSessionSnapshots);
  act(() => result.current.setActive(session("a")));
  act(() => result.current.markTaskCompleted("a", "task-old"));
  act(() =>
    result.current.setActive(
      result.current.mergeSession({
        ...session("a"),
        active_task: {
          id: "task-new",
          status: "running",
          user_message_id: "a-user",
          cancel_requested: false,
        },
      }),
    ),
  );
  expect(result.current.active?.active_task?.id).toBe("task-new");
});

it("后台确认用户消息后替换待发送标识，空历史正文不覆盖已见回答", () => {
  const { result } = renderHook(useChatSessionSnapshots);
  act(() =>
    result.current.setActive({
      ...session("a"),
      messages: [
        { id: "pending-1", role: "user", content: "分析资料" },
        { id: "answer-a", role: "assistant", content: "已见回答" },
      ],
    }),
  );
  act(() =>
    result.current.setActive(
      result.current.mergeSession({
        ...session("a"),
        messages: [
          session("a").messages[0],
          { id: "answer-a", role: "assistant", content: "" },
        ],
      }),
    ),
  );
  expect(result.current.active?.messages).toHaveLength(2);
  expect(result.current.active?.messages[0].id).toBe("a-user");
  expect(result.current.active?.messages[1].content).toBe("已见回答");
});

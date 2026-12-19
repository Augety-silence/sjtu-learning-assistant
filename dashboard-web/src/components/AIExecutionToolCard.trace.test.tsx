// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { TraceRun } from "@/components/AIExecutionToolCard";
import { AI_CHAT_STREAM_EVENT, resumeAiChatMessageTask } from "@/lib/api";
import type { AIToolRun } from "@/lib/types";
import { cleanup, render, screen } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const run: AIToolRun = {
  tool_name: "campus_web_read",
  phase: "model",
  status: "ok",
  arguments_summary: {},
  result_summary: { status: "needs_login", verified: false },
};

it("把已入库的事件时间和身份传给工具卡，不接受payload伪造关联", async () => {
  const observed: Record<string, unknown>[] = [];
  const receive = (event: Event) => {
    observed.push((event as CustomEvent<Record<string, unknown>>).detail);
  };
  window.addEventListener(AI_CHAT_STREAM_EVENT, receive);
  const bridge = vi.fn().mockResolvedValue({
    ok: true,
    data: {
      task: {
        id: "task-metadata-test",
        status: "completed",
        result: { chat_result: { assistant_message: { content: "已读取" } } },
      },
      events: [
        {
          kind: "tool",
          sequence: 3,
          created_at: "2026-12-19T12:34:56Z",
          payload: {
            ...run,
            task_id: "wrong",
            session_id: "wrong",
            sequence: 99,
            created_at: "wrong",
          },
        },
      ],
      next_sequence: 3,
    },
  });
  vi.stubGlobal("pywebview", { api: { invoke: bridge } });
  try {
    await resumeAiChatMessageTask(
      "session-metadata-test",
      "task-metadata-test",
    );
    const event = observed.find((item) => item.type === "tool");
    expect(event?.run).toMatchObject({
      task_id: "task-metadata-test",
      session_id: "session-metadata-test",
      sequence: 3,
      created_at: "2026-12-19T12:34:56Z",
      result_summary: { status: "needs_login", verified: false },
    });
    expect(event).toMatchObject({
      sequence: 3,
      created_at: "2026-12-19T12:34:56Z",
    });
  } finally {
    window.removeEventListener(AI_CHAT_STREAM_EVENT, receive);
  }
});

it("调用ok不标成业务核验成功，显示真实记录时间与原始结果", () => {
  const { container } = render(
    <TraceRun
      run={{
        ...run,
        created_at: "2026-12-19T12:34:56Z",
        task_id: "task-1",
        sequence: 3,
      }}
    />,
  );
  expect(
    screen.getByText(
      /调用：ok · 结果状态：needs_login · 业务核验 verified=false/,
    ),
  ).toBeTruthy();
  const time = container.querySelector("time");
  expect(time?.getAttribute("datetime")).toBe("2026-12-19T12:34:56.000Z");
  expect(time?.getAttribute("title")).toContain("记录时间（本地）");
  expect(screen.getByText(/"sequence": 3/)).toBeTruthy();
});

it("旧记录不虚构时间，未知执行结果不显示未执行", () => {
  const { container } = render(
    <TraceRun
      run={{
        ...run,
        status: "rejected",
        created_at: "invalid",
        result_summary: { status: "error", error: "请求超时" },
      }}
    />,
  );
  expect(container.querySelector("time")).toBeNull();
  expect(
    screen.getByText(/调用：rejected · 结果状态：error · 请求超时/),
  ).toBeTruthy();
  expect(screen.queryByText(/未执行/)).toBeNull();
});

it("旧版无时区时间按UTC处理，实际执行时间优先于事件入库时间", () => {
  const { container } = render(
    <TraceRun
      run={{
        ...run,
        started_at: "2026-12-19T12:34:56",
        created_at: "2026-12-19T12:35:00Z",
      }}
    />,
  );
  expect(container.querySelector("time")?.getAttribute("datetime")).toBe(
    "2026-12-19T12:34:56.000Z",
  );
  expect(container.querySelector("time")?.getAttribute("title")).toContain(
    "执行时间（本地）",
  );
});

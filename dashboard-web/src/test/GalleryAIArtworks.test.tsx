// @vitest-environment jsdom
import { createHash } from "node:crypto";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AIChatMessageBubble } from "@/components/AIChatMessageBubble";
import { fileChangeIds } from "@/components/AIFileChangeCard";
import {
  applyAiFileChange,
  getAiFileChange,
  previewAiFileChange,
} from "@/lib/api";
import type {
  AIChatSendResult,
  AIFileChange,
  AITaskSnapshot,
  MaterialPreview,
} from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";
import { createAIPreview } from "@/ui/product/aiPreview";
import { createProductData } from "@/ui/product/fixtures";

vi.mock("@/lib/api", () => ({
  getAiFileChange: vi.fn(),
  applyAiFileChange: vi.fn(),
  rejectAiFileChange: vi.fn(),
  previewAiFileChange: vi.fn(),
  openAiFileChange: vi.fn(),
  exportAiFileChange: vi.fn(),
}));

let now = 0;
beforeEach(() => {
  now = Date.parse("2026-12-09T10:00:00Z");
  vi.spyOn(Date, "now").mockImplementation(() => now);
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: true,
      addListener() {},
      removeListener() {},
      addEventListener() {},
      removeEventListener() {},
    })),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

function setup() {
  const data = createProductData();
  const dispatch = createAIPreview(data, 1000);
  const send = (content = "生成一份课程复习计划作品") =>
    dispatch("ai_chat_stream_start", {
      session_id: data.aiSession.id,
      content,
    }) as AITaskSnapshot;
  const finish = (task: AITaskSnapshot) => {
    now += 1200;
    const completed = dispatch("ai_task_status", {
      task_id: task.task.id,
    }) as AITaskSnapshot;
    return (completed.task.result as { chat_result: AIChatSendResult })
      .chat_result;
  };
  return { dispatch, send, finish };
}

it("生成完成后呈现独立学习作品及明确仿真正文", () => {
  const { dispatch, send, finish } = setup();
  const result = finish(send());
  const ids = fileChangeIds(result.trace.tool_runs);
  expect(ids).toHaveLength(1);
  const change = dispatch("ai_file_change_get", { change_id: ids[0] }) as {
    path: string;
    diff: string;
    status: string;
  };
  expect(change.path).toContain("复习计划");
  expect(change.diff).toContain("AI 仿真作品");
  expect(change.diff).toContain("阶段");
  expect(change.status).toBe("pending");
  const second = finish(send("重新生成课程总结作品"));
  expect(fileChangeIds(second.trace.tool_runs)[0]).not.toBe(ids[0]);
  expect(dispatch("ai_file_change_get", { change_id: ids[0] })).toEqual(change);
});

it("取消不发布作品，删除运行会话后不会出现晚到作品", () => {
  const { dispatch, send } = setup();
  const task = send();
  dispatch("ai_task_cancel", { task_id: task.task.id });
  now += 5000;
  const cancelled = dispatch("ai_task_status", {
    task_id: task.task.id,
  }) as AITaskSnapshot;
  expect(cancelled.task.status).toBe("cancelled");
  expect(cancelled.task.result).toBeUndefined();
  const running = send();
  dispatch("ai_chat_delete", {
    session_id: (
      dispatch("ai_chat_sessions", {}) as { items: { id: string }[] }
    ).items[0].id,
  });
  expect(() =>
    dispatch("ai_task_status", { task_id: running.task.id }),
  ).toThrow("演示任务不存在");
});

it("生产消息卡片能展开作品正文并确认，反向操作被拒绝", async () => {
  const { dispatch, send, finish } = setup();
  const result = finish(send());
  const changeId = fileChangeIds(result.trace.tool_runs)[0];
  vi.mocked(getAiFileChange).mockImplementation(
    async (id) => dispatch("ai_file_change_get", { change_id: id }) as never,
  );
  vi.mocked(applyAiFileChange).mockImplementation(
    async (id) => dispatch("ai_file_change_apply", { change_id: id }) as never,
  );
  render(
    <AIChatMessageBubble
      message={result.assistant_message}
      trace={result.trace}
      agentName="学习助手（仿真）"
      onOpenActivity={() => {}}
      onRevealAttachment={() => {}}
      showCodeLineNumbers={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "查看差异" }));
  expect(screen.getByLabelText("修改差异").textContent).toContain(
    "AI 仿真作品",
  );
  fireEvent.click(screen.getByRole("button", { name: "确认写入" }));
  await screen.findByText("已写入");
  expect(
    (
      dispatch("ai_file_change_get", { change_id: changeId }) as {
        status: string;
      }
    ).status,
  ).toBe("applied");
  expect(() =>
    dispatch("ai_file_change_reject", { change_id: changeId }),
  ).toThrow("已确认");
});

it("放弃作品保留正文但不能确认，未知作品交由原有桥接处理", () => {
  const { dispatch, send, finish } = setup();
  const changeId = fileChangeIds(finish(send()).trace.tool_runs)[0];
  const rejected = dispatch("ai_file_change_reject", { change_id: changeId });
  expect(dispatch("ai_file_change_reject", { change_id: changeId })).toEqual(
    rejected,
  );
  expect(() =>
    dispatch("ai_file_change_apply", { change_id: changeId }),
  ).toThrow("已放弃");
  expect(
    dispatch("ai_file_change_get", { change_id: "unknown" }),
  ).toBeUndefined();
});

it("Word作品是真实OOXML字节，摘要与正文一致且生产预览实际显示", async () => {
  const { dispatch, send, finish } = setup();
  const result = finish(send("生成一份 Word 课程复习计划文档作品"));
  const changeId = fileChangeIds(result.trace.tool_runs)[0];
  const change = dispatch("ai_file_change_get", {
    change_id: changeId,
  }) as AIFileChange;
  const preview = dispatch("ai_file_change_preview", {
    change_id: changeId,
  }) as MaterialPreview;
  expect(preview.kind).toBe("office");
  if (preview.kind !== "office") throw new Error("缺少Office作品");
  const bytes = Buffer.from(preview.data_url.split(",")[1], "base64");
  expect(bytes.readUInt32LE(0)).toBe(0x04034b50);
  expect(change.artifact?.size).toBe(bytes.length);
  expect(change.artifact?.sha256).toBe(
    createHash("sha256").update(bytes).digest("hex"),
  );
  expect(bytes.toString("utf8")).toContain("AI 仿真作品");
  expect(bytes.toString("utf8")).toContain("word/document.xml");
  vi.mocked(getAiFileChange).mockImplementation(
    async (id) => dispatch("ai_file_change_get", { change_id: id }) as never,
  );
  vi.mocked(previewAiFileChange).mockImplementation(
    async (id) =>
      dispatch("ai_file_change_preview", { change_id: id }) as never,
  );
  render(
    <AIChatMessageBubble
      message={result.assistant_message}
      trace={result.trace}
      agentName="学习助手（仿真）"
      onOpenActivity={() => {}}
      onRevealAttachment={() => {}}
      showCodeLineNumbers={false}
    />,
  );
  fireEvent.click(await screen.findByRole("button", { name: "预览文件" }));
  const dialog = await screen.findByRole("dialog");
  const frame = dialog.querySelector("iframe")!;
  // jsdom不加载srcdoc，此处只补文档容器；Office预览与真实DOCX解析均使用生产实现。
  frame.contentDocument!.body.innerHTML =
    '<div id="renderer-styles"></div><div id="stage"></div><div id="sizing"></div>';
  fireEvent.load(frame);
  await waitFor(() =>
    expect(frame.contentDocument!.body.textContent).toContain(
      "AI 仿真作品 · 隔离演示工作区",
    ),
  );
  expect(frame.contentDocument!.body.textContent).toContain("三个阶段");
  expect(applyAiFileChange).not.toHaveBeenCalled();
});

it("空消息被拒绝，重复发送不能创建第二个并行任务", () => {
  const { send } = setup();
  expect(() => send(" ")).toThrow("请输入演示消息");
  send();
  expect(() => send()).toThrow("此演示会话仍有任务在运行");
});

it("运行中补充指令幂等并更新作品，完成与取消后拒绝新补充", () => {
  const { dispatch, send, finish } = setup();
  const task = send();
  const session = (
    dispatch("ai_chat_sessions", {}) as { items: { id: string }[] }
  ).items[0];
  const payload = {
    session_id: session.id,
    task_id: task.task.id,
    request_id: "request-1",
    content: "增加一次限时练习",
  };
  const steering = dispatch("ai_chat_steer", payload);
  expect(dispatch("ai_chat_steer", payload)).toEqual(steering);
  const result = finish(task);
  expect(result.assistant_message.content).toContain("增加一次限时练习");
  const change = dispatch("ai_file_change_get", {
    change_id: fileChangeIds(result.trace.tool_runs)[0],
  }) as AIFileChange;
  expect(change.diff).toContain("补充指令：增加一次限时练习");
  expect(() =>
    dispatch("ai_chat_steer", { ...payload, request_id: "request-2" }),
  ).toThrow("演示任务已结束");
  const cancelled = send();
  dispatch("ai_task_cancel", { task_id: cancelled.task.id });
  expect(() =>
    dispatch("ai_chat_steer", { ...payload, task_id: cancelled.task.id }),
  ).toThrow("演示任务已结束");
});

it("真实本机正文作为明确来源节选进入作品，打开与导出传递真实字节", () => {
  vi.stubGlobal("__SJTU_LOCAL_RESOURCES__", {
    capturedAt: "2026-12-09",
    source: "本机课程资料",
    resources: [
      {
        id: "local-test-syllabus",
        name: "建模与优化课程大纲.docx",
        course: "建模与优化",
        relativePath: "课程资料/课程大纲.docx",
        kind: "office",
        mime: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        bytes: 100,
        sha256: "a".repeat(64),
        modifiedAt: "2026-12-08",
        dataUrl: "data:application/octet-stream;base64,UEs=",
        text: "真实课程正文节选：对偶问题与原问题的关系。",
      },
    ],
    errors: [],
  });
  const { dispatch, send, finish } = setup();
  const sessionId = (
    dispatch("ai_chat_sessions", {}) as { items: { id: string }[] }
  ).items[0].id;
  expect(() =>
    dispatch("ai_chat_stream_start", {
      session_id: sessionId,
      content: "生成作品",
      attachment_ids: [999],
    }),
  ).toThrow("附件已不可用");
  const result = finish(
    dispatch("ai_chat_stream_start", {
      session_id: sessionId,
      content: "根据建模课程资料生成 Word 复习计划",
      attachment_ids: [810001],
    }) as AITaskSnapshot,
  );
  expect(result.user_message.attachments?.[0]).toMatchObject({
    id: 810001,
    name: "建模与优化课程大纲.docx",
  });
  const changeId = fileChangeIds(result.trace.tool_runs)[0];
  expect(
    (dispatch("ai_file_change_get", { change_id: changeId }) as AIFileChange)
      .diff,
  ).toContain("真实课程正文节选：对偶问题与原问题的关系。");
  const opened = vi.fn(),
    exported = vi.fn();
  window.addEventListener("sjtu-gallery-artwork-open", opened);
  window.addEventListener("sjtu-gallery-artwork-export", exported);
  try {
    expect(() =>
      dispatch("ai_file_change_open", { change_id: changeId }),
    ).toThrow("请先确认");
    dispatch("ai_file_change_apply", { change_id: changeId });
    dispatch("ai_file_change_open", { change_id: changeId });
    dispatch("ai_file_change_reveal", { change_id: changeId });
    expect(opened).toHaveBeenCalledTimes(2);
    expect((opened.mock.calls[1][0] as CustomEvent).detail.reveal).toBe(true);
    expect(
      dispatch("ai_file_change_export", { change_id: changeId }),
    ).toMatchObject({ status: "exported", simulation: true });
    const detail = (exported.mock.calls[0][0] as CustomEvent).detail;
    expect(
      Buffer.from(detail.data_url.split(",")[1], "base64").readUInt32LE(0),
    ).toBe(0x04034b50);
  } finally {
    window.removeEventListener("sjtu-gallery-artwork-open", opened);
    window.removeEventListener("sjtu-gallery-artwork-export", exported);
  }
  const answer = finish(send("对偶问题是什么"));
  expect(answer.assistant_message.content).toContain(
    "真实课程正文节选：对偶问题与原问题的关系。",
  );
  expect(answer.assistant_message.content).not.toContain("TF-IDF");
  expect(answer.trace.tool_runs[0].tool_name).toBe("read_local_resource");
});

it("两个会话分别运行，取消一个不会污染另一会话的结果", () => {
  const { dispatch, send } = setup();
  const original = send("生成第一份学习计划");
  const second = dispatch("ai_chat_new", { model: "deepseek-chat" }) as {
    id: string;
  };
  const independent = dispatch("ai_chat_stream_start", {
    session_id: second.id,
    content: "生成第二份课程总结",
  }) as AITaskSnapshot;
  dispatch("ai_task_cancel", { task_id: original.task.id });
  now += 1500;
  const completed = dispatch("ai_task_status", {
    task_id: independent.task.id,
  }) as AITaskSnapshot;
  expect(completed.task.status).toBe("completed");
  const result = (completed.task.result as { chat_result: AIChatSendResult })
    .chat_result;
  expect(result.session.id).toBe(second.id);
  expect(result.user_message.content).toBe("生成第二份课程总结");
  expect(fileChangeIds(result.trace.tool_runs)).toHaveLength(1);
  expect(
    (
      dispatch("ai_task_status", {
        task_id: original.task.id,
      }) as AITaskSnapshot
    ).task.result,
  ).toBeUndefined();
});

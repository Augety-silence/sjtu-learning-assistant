import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  AI_CHAT_STREAM_EVENT,
  authorizeArchiveRoot,
  commitTimetableImport,
  createAiChatSession,
  createVideoSlidesPdf,
  deleteBackupToken,
  executeRestore,
  exportDebugBundle,
  getAiPresets,
  getArchiveDetail,
  getArchiveJobEvents,
  getArchiveJobs,
  getArchiveList,
  getBackupStatus,
  getMessageResource,
  getSettings,
  getTimetableSchedule,
  getTimetableStatus,
  getTranscriptBatch,
  getTranscriptLearningSegments,
  getTranscriptV2Artifacts,
  getVideoSlideImage,
  getVideoSlides,
  getVideoSubtitles,
  ingestAiAttachment,
  invoke,
  nextTranscriptPlaybackSequence,
  openExternal,
  openMailAttachment,
  planRestore,
  prepareTranscriptPlayback,
  previewTimetableFile,
  previewTimetableSample,
  readTranscriptArtifact,
  readTranscriptV2Artifact,
  registerAssignmentLocalFile,
  resumeAiChatMessageTask,
  retryArchive,
  revealMailAttachment,
  saveBackupToken,
  sendAiChatMessage,
  startArchive,
  startCloudBackup,
  startTranscriptBatch,
  steerAiChatTask,
  updateSettings,
  updateTranscriptPlayback,
} from "@/lib/api";

beforeEach(() => {
  vi.stubGlobal("window", globalThis);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("pywebview bridge client", () => {
  it.each([undefined, {}, { chat_result: null }])(
    "已完成任务缺少对话结果%j时发送和读取保留同任务身份，不再创建任务",
    async (result) => {
      const bridge = vi.fn().mockResolvedValue({
        ok: true,
        data: {
          task: { id: "task-completed-missing", status: "completed", result },
          next_sequence: 1,
          events: [],
        },
      });
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });
      const expected = {
        category: "completed_result_unavailable",
        retryable: false,
        task_id: "task-completed-missing",
      };
      await expect(
        sendAiChatMessage(
          "session-1",
          "分析资料",
          "auto",
          "standard",
          "general",
        ),
      ).rejects.toMatchObject(expected);
      await expect(
        resumeAiChatMessageTask("session-1", "task-completed-missing"),
      ).rejects.toMatchObject(expected);
      expect(bridge.mock.calls.map(([action]) => action)).toEqual([
        "ai_chat_stream_start",
        "ai_task_status",
      ]);
      expect(bridge).toHaveBeenLastCalledWith("ai_task_status", {
        task_id: "task-completed-missing",
        after_sequence: 0,
      });
    },
  );
  it("补充指令带会话、任务和幂等标识提交", async () => {
    const data = {
      task_id: "task-a",
      user_message: { id: "7", role: "user", content: "限制到第 4 页" },
    };
    const bridge = vi.fn().mockResolvedValue({ ok: true, data });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await expect(
      steerAiChatTask("session-a", "task-a", "限制到第 4 页", "request-1", [7]),
    ).resolves.toEqual(data);
    expect(bridge).toHaveBeenCalledWith("ai_chat_steer", {
      session_id: "session-a",
      task_id: "task-a",
      content: "限制到第 4 页",
      request_id: "request-1",
      attachment_ids: [7],
    });
  });

  it("补充提交的瞬时失败有界重试并始终沿用原标识", async () => {
    vi.useFakeTimers();
    try {
      const bridge = vi.fn().mockResolvedValue({
        ok: false,
        error: { code: "bridge_failed", message: "桥接失败" },
      });
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });
      const result = steerAiChatTask(
        "session-a",
        "task-a",
        "补充",
        "request-fixed",
      ).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(1_000);
      expect(await result).toMatchObject({ category: "steering_unconfirmed" });
      expect(bridge).toHaveBeenCalledTimes(3);
      for (const call of bridge.mock.calls)
        expect(call).toEqual([
          "ai_chat_steer",
          {
            session_id: "session-a",
            task_id: "task-a",
            content: "补充",
            request_id: "request-fixed",
          },
        ]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("补充提交的终态拒绝不重试", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: false,
      error: { code: "task_finished", message: "任务已结束" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await expect(
      steerAiChatTask("session-a", "task-a", "补充", "request-new"),
    ).rejects.toThrow("任务已结束");
    expect(bridge).toHaveBeenCalledOnce();
  });

  it("补充已应用事件不能覆盖绑定的会话和任务", async () => {
    const dispatchEvent = vi.fn();
    const customEvent = vi.fn(function (
      this: { detail: unknown },
      _name: string,
      options: { detail: unknown },
    ) {
      this.detail = options.detail;
    });
    vi.stubGlobal("dispatchEvent", dispatchEvent);
    vi.stubGlobal("CustomEvent", customEvent);
    const chatResult = {
      session: { id: "session-a" },
      trace: { id: "trace-a" },
      user_message: { id: "1", role: "user", content: "读取课件" },
      assistant_message: { id: "2", role: "assistant", content: "完成" },
    };
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: {
        task: {
          id: "task-a",
          status: "completed",
          result: { chat_result: chatResult },
        },
        next_sequence: 2,
        events: [
          {
            kind: "steering_applied",
            payload: {
              type: "content_delta",
              session_id: "wrong",
              task_id: "wrong",
              request_ids: ["request-1"],
            },
          },
        ],
      },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await resumeAiChatMessageTask("session-a", "task-a");
    expect(customEvent).toHaveBeenCalledWith("sjtu-ai-chat-stream", {
      detail: {
        type: "steering_applied",
        session_id: "session-a",
        task_id: "task-a",
        request_ids: ["request-1"],
      },
    });
  });

  it("allocates safe playback sequence values across adapter remounts", () => {
    const firstMount = nextTranscriptPlaybackSequence(0, 1_797_000_000_000);
    const secondMount = nextTranscriptPlaybackSequence(0, 1_797_000_000_100);
    expect(Number.isSafeInteger(firstMount)).toBe(true);
    expect(Number.isSafeInteger(secondMount)).toBe(true);
    expect(secondMount).toBeGreaterThan(firstMount);
  });

  it("bridges automatic preparation, playhead updates and timed learning reads", async () => {
    const bridge = vi
      .fn()
      .mockResolvedValue({ ok: true, data: { segments: [] } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await prepareTranscriptPlayback(12, "sjtu-video:12:99", 45, 2);
    expect(bridge).toHaveBeenLastCalledWith("transcript_playback_prepare", {
      course_id: 12,
      source_id: "sjtu-video:12:99",
      position_seconds: 45,
      playback_rate: 2,
    });
    await updateTranscriptPlayback(12, "sjtu-video:12:99", 90, 1, 7);
    expect(bridge).toHaveBeenLastCalledWith("transcript_playback_update", {
      course_id: 12,
      source_id: "sjtu-video:12:99",
      position_seconds: 90,
      playback_rate: 1,
      seq: 7,
    });
    await getTranscriptLearningSegments(12, "sjtu-video:12:99");
    expect(bridge).toHaveBeenLastCalledWith("transcript_learning_segments", {
      course_id: 12,
      source_id: "sjtu-video:12:99",
    });
  });
  it("invokes the allowlisted bridge without fetch", async () => {
    const bridge = vi
      .fn()
      .mockResolvedValue({ ok: true, data: { status: "ok" } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    const fetchSpy = vi.fn();
    vi.stubGlobal("fetch", fetchSpy);
    await expect(invoke<{ status: string }>("health")).resolves.toEqual({
      status: "ok",
    });
    expect(bridge).toHaveBeenCalledWith("health", {});
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("keeps bridge polling cleanup bound to the window that started it", async () => {
    vi.useFakeTimers();
    try {
      const hostWindow = {
        setTimeout: globalThis.setTimeout,
        clearTimeout: globalThis.clearTimeout,
        setInterval: globalThis.setInterval,
        clearInterval: globalThis.clearInterval,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      } as unknown as Window;
      vi.stubGlobal("window", hostWindow);
      const result = invoke("health").catch((error: unknown) => error);
      vi.unstubAllGlobals();
      await vi.advanceTimersByTimeAsync(15_000);
      const timeoutError = await result;
      expect(timeoutError).toBeInstanceOf(Error);
      expect((timeoutError as Error).message).toContain("桌面 Bridge 尚未就绪");
    } finally {
      vi.useRealTimers();
    }
  });

  it("exports the debug bundle without renderer-controlled paths", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { status: "created", filename: "debug.zip", size: 321 },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await expect(exportDebugBundle()).resolves.toEqual({
      status: "created",
      filename: "debug.zip",
      size: 321,
    });
    expect(bridge).toHaveBeenCalledWith("debug_bundle_export", {});
  });

  it("dispatches remote subtitle and slide PDF actions with only source_id", async () => {
    const bridge = vi.fn().mockResolvedValue({ ok: true, data: {} });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await getVideoSubtitles("sjtu-video:12:99");
    expect(bridge).toHaveBeenLastCalledWith("video_subtitles", {
      source_id: "sjtu-video:12:99",
    });
    await createVideoSlidesPdf("sjtu-video:12:99");
    expect(bridge).toHaveBeenLastCalledWith("video_slides_pdf", {
      source_id: "sjtu-video:12:99",
    });
  });

  it("requests synchronized slide metadata and images without renderer-controlled URLs", async () => {
    const bridge = vi.fn().mockResolvedValue({ ok: true, data: {} });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await getVideoSlides("sjtu-video:12:99");
    expect(bridge).toHaveBeenLastCalledWith("video_slides_metadata", {
      source_id: "sjtu-video:12:99",
    });
    await getVideoSlideImage("sjtu-video:12:99", 7);
    expect(bridge).toHaveBeenLastCalledWith("video_slide_image", {
      source_id: "sjtu-video:12:99",
      page_index: 7,
    });
  });

  it("surfaces sanitized bridge errors", async () => {
    vi.stubGlobal("pywebview", {
      api: {
        invoke: vi.fn().mockResolvedValue({
          ok: false,
          error: { code: "operation_failed", message: "操作失败" },
        }),
      },
    });
    await expect(invoke("overview")).rejects.toThrow("操作失败");
  });

  it("loads settings through the non-secret status action only", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { archive_root: "/tmp/archive" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await getSettings();
    expect(bridge).toHaveBeenCalledOnce();
    expect(bridge).toHaveBeenCalledWith("settings_status", {});
  });

  it("sends only the settings update payload through the bridge", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { mail_account: "student-id" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await updateSettings({ mail_account: "student-id" });
    expect(bridge).toHaveBeenCalledWith("settings_update", {
      mail_account: "student-id",
    });
  });

  it("uses the rich message resource and mail attachment bridge DTOs", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { data_url: "data:image/png;base64,a" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await getMessageResource("announcement", "message-1", "resource-1");
    expect(bridge).toHaveBeenLastCalledWith("message_resource", {
      kind: "announcement",
      source_id: "message-1",
      resource_id: "resource-1",
    });
    await openMailAttachment("mail-1", "attachment-1");
    expect(bridge).toHaveBeenLastCalledWith("mail_attachment_open", {
      kind: "email",
      source_id: "mail-1",
      attachment_id: "attachment-1",
    });
    await revealMailAttachment("mail-1", "attachment-1");
    expect(bridge).toHaveBeenLastCalledWith("mail_attachment_reveal", {
      kind: "email",
      source_id: "mail-1",
      attachment_id: "attachment-1",
    });
  });

  it("完成事件只带有摘要，500字之后的结果仍可提取且完整回复不受影响", async () => {
    const content =
      "已完成。" +
      "背景说明".repeat(200) +
      "\n## 提交方式\n- 通过邮件提交\n- 大附件使用云盘";
    const chatResult = {
      session: { id: "session-summary" },
      trace: { id: "trace-summary" },
      user_message: { id: "1", role: "user", content: "查询项目" },
      assistant_message: { id: "2", role: "assistant", content },
    };
    const nativeBridge = {
      api: {
        invoke: vi.fn(async (action: string) => ({
          ok: true,
          data: {
            task: {
              id: "task-summary",
              status:
                action === "ai_chat_stream_start" ? "running" : "completed",
              ...(action === "ai_task_status"
                ? { result: { chat_result: chatResult } }
                : {}),
            },
            events: [],
            next_sequence: 1,
          },
        })),
      },
    };
    vi.stubGlobal("pywebview", nativeBridge);
    vi.stubGlobal(
      "window",
      Object.assign(new EventTarget(), {
        pywebview: nativeBridge,
        setTimeout,
        clearTimeout,
      }),
    );
    const receive = vi.fn();
    window.addEventListener(AI_CHAT_STREAM_EVENT, receive);
    try {
      const result = await sendAiChatMessage(
        "session-summary",
        "查询项目",
        "deepseek-chat",
        "standard",
        "general",
      );
      const complete = receive.mock.calls
        .map(([event]) => (event as CustomEvent).detail)
        .find((detail) => detail.type === "complete");
      expect(complete.summary).toBe("通过邮件提交");
      expect(result.assistant_message.content).toBe(content);
    } finally {
      window.removeEventListener(AI_CHAT_STREAM_EVENT, receive);
    }
  });

  it("sends the complete agent preset contract for new sessions and turns", async () => {
    const chatResult = {
      session: { id: "session-1" },
      trace: { id: "trace-1" },
      user_message: { id: "1", role: "user", content: "查询课程文件" },
      assistant_message: { id: "2", role: "assistant", content: "结果" },
    };
    const bridge = vi.fn(async (action: string) => {
      if (action === "ai_presets") {
        return { ok: true, data: { default_preset_id: "general", items: [] } };
      }
      if (action === "ai_chat_stream_start") {
        return {
          ok: true,
          data: {
            task: { id: "task-1", status: "running" },
            events: [],
            next_sequence: 1,
          },
        };
      }
      if (action === "ai_task_status") {
        return {
          ok: true,
          data: {
            task: {
              id: "task-1",
              status: "completed",
              result: { chat_result: chatResult },
            },
            events: [],
            next_sequence: 2,
          },
        };
      }
      return { ok: true, data: {} };
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await getAiPresets();
    expect(bridge).toHaveBeenLastCalledWith("ai_presets", {});

    await createAiChatSession("auto", "standard", "general");
    expect(bridge).toHaveBeenLastCalledWith("ai_chat_new", {
      model: "auto",
      thinking_depth: "standard",
      preset_id: "general",
    });

    await sendAiChatMessage(
      "session-1",
      "查询课程文件",
      "deepseek-chat",
      "deep",
      "review-planner",
    );
    expect(bridge).toHaveBeenCalledWith("ai_chat_stream_start", {
      session_id: "session-1",
      content: "查询课程文件",
      model: "deepseek-chat",
      thinking_depth: "deep",
      preset_id: "review-planner",
    });
    expect(bridge).toHaveBeenCalledWith("ai_task_status", {
      task_id: "task-1",
      after_sequence: 1,
    });
  });

  it("does not report cancellation when the cancel bridge call fails", async () => {
    const controller = new AbortController();
    const bridge = vi.fn(async (action: string) => {
      if (action === "ai_chat_stream_start") {
        return {
          ok: true,
          data: {
            task: { id: "task-cancel-fails", status: "running" },
            events: [],
            next_sequence: 1,
          },
        };
      }
      if (action === "ai_task_cancel") {
        return {
          ok: false,
          error: { code: "cancel_rejected", message: "停止请求失败" },
        };
      }
      return { ok: true, data: {} };
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    const result = sendAiChatMessage(
      "session-1",
      "停止这个任务",
      "auto",
      "standard",
      "general",
      undefined,
      {
        signal: controller.signal,
        onTaskStart: () => controller.abort(),
      },
    ).catch((error: unknown) => error);

    const error = await result;
    expect(error).toMatchObject({
      name: "BridgeInvocationError",
      message: "停止请求失败",
    });
    expect(error).not.toMatchObject({ category: "cancelled" });
    expect(bridge).toHaveBeenCalledWith("ai_task_cancel", {
      task_id: "task-cancel-fails",
    });
  });

  it("keeps a timed-out task resumable when cancellation is not confirmed", async () => {
    vi.useFakeTimers();
    try {
      const bridge = vi.fn(async (action: string) => {
        if (action === "ai_chat_stream_start") {
          return {
            ok: true,
            data: {
              task: { id: "task-timeout", status: "running" },
              events: [],
              next_sequence: 1,
            },
          };
        }
        if (action === "ai_task_status") {
          return {
            ok: true,
            data: {
              task: { id: "task-timeout", status: "running" },
              events: [],
              next_sequence: 1,
            },
          };
        }
        if (action === "ai_task_cancel") {
          return {
            ok: true,
            data: {
              task: {
                id: "task-timeout",
                status: "running",
                cancel_requested: false,
              },
              events: [],
              next_sequence: 1,
            },
          };
        }
        return { ok: true, data: {} };
      });
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });

      const result = sendAiChatMessage(
        "session-1",
        "等待超时",
        "auto",
        "standard",
        "general",
      ).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(181_000);

      await expect(result).resolves.toMatchObject({
        category: "cancel_unconfirmed",
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("retries an initial resume status read before preserving the task", async () => {
    vi.useFakeTimers();
    try {
      const bridge = vi.fn(async () => ({
        ok: false,
        error: { code: "bridge_failed", message: "Bridge 暂时不可用" },
      }));
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });

      const result = resumeAiChatMessageTask("session-1", "task-resume").catch(
        (error: unknown) => error,
      );
      await vi.advanceTimersByTimeAsync(1_000);

      await expect(result).resolves.toMatchObject({
        category: "resume_unconfirmed",
      });
      expect(bridge).toHaveBeenCalledTimes(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("preserves a running task when status polling temporarily loses the bridge", async () => {
    vi.useFakeTimers();
    try {
      const bridge = vi.fn(async (action: string) =>
        action === "ai_chat_stream_start"
          ? {
              ok: true,
              data: {
                task: { id: "task-live", status: "running" },
                events: [],
                next_sequence: 0,
              },
            }
          : {
              ok: false,
              error: { code: "bridge_failed", message: "Bridge 暂时不可用" },
            },
      );
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });
      const result = sendAiChatMessage(
        "session-1",
        "继续后台执行",
        "auto",
        "standard",
        "general",
      ).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(1500);
      await expect(result).resolves.toMatchObject({
        category: "resume_unconfirmed",
      });
      expect(bridge.mock.calls.map(([action]) => action)).not.toContain(
        "ai_task_cancel",
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not cancel a task after polling ownership is transferred", async () => {
    vi.useFakeTimers();
    try {
      const pollController = new AbortController();
      const bridge = vi.fn(async (action: string) => {
        if (action === "ai_chat_stream_start") {
          return {
            ok: true,
            data: {
              task: { id: "task-detached", status: "running" },
              events: [],
              next_sequence: 1,
            },
          };
        }
        if (action === "ai_task_status") {
          pollController.abort();
          return {
            ok: false,
            error: { code: "poll_failed", message: "轮询失败" },
          };
        }
        return { ok: true, data: {} };
      });
      vi.stubGlobal("pywebview", { api: { invoke: bridge } });

      const result = sendAiChatMessage(
        "session-1",
        "接管任务",
        "auto",
        "standard",
        "general",
        undefined,
        { pollSignal: pollController.signal },
      ).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(1_000);

      await expect(result).resolves.toMatchObject({ category: "detached" });
      expect(bridge).not.toHaveBeenCalledWith("ai_task_cancel", {
        task_id: "task-detached",
      });
    } finally {
      vi.useRealTimers();
    }
  });

  it("binds a dropped assignment path to its native capability", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { cancelled: false, name: "answer.pdf" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await registerAssignmentLocalFile("/safe/answer.pdf", "native-capability");

    expect(bridge).toHaveBeenCalledWith("register_local_file", {
      path: "/safe/answer.pdf",
      drop_token: "native-capability",
    });
  });

  it("sends a dropped path only to the attachment ingest bridge action", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { id: 7, name: "notes.md", status: "local" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await ingestAiAttachment("/tmp/notes.md");

    expect(bridge).toHaveBeenCalledWith("ai_attachment_ingest", {
      path: "/tmp/notes.md",
    });
  });

  it("sends an explicit local-retention choice for the backup contract", async () => {
    const bridge = vi.fn().mockResolvedValue({
      ok: true,
      data: { status: "idle" },
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await getBackupStatus();
    expect(bridge).toHaveBeenLastCalledWith("backup_status", {});
    await startCloudBackup(false);
    expect(bridge).toHaveBeenLastCalledWith("backup_start", {
      remove_local: false,
    });
  });

  it("sends the token only to Keychain save and uses an empty delete payload", async () => {
    const bridge = vi
      .fn()
      .mockResolvedValueOnce({ ok: true, data: { configured: true } })
      .mockResolvedValueOnce({ ok: true, data: { configured: false } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    const token = ["private", "pan", "token"].join("-");

    const saved = await saveBackupToken(token);
    expect(saved).toEqual({ configured: true });
    expect(JSON.stringify(saved)).not.toContain(token);
    expect(bridge).toHaveBeenLastCalledWith("backup_token_save", { token });

    await expect(deleteBackupToken()).resolves.toEqual({ configured: false });
    expect(bridge).toHaveBeenLastCalledWith("backup_token_delete", {});
  });

  it("routes external URLs through the bridge", async () => {
    const bridge = vi
      .fn()
      .mockResolvedValue({ ok: true, data: { status: "opened" } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await openExternal("https://example.edu");
    expect(bridge).toHaveBeenCalledWith("open_external", {
      url: "https://example.edu",
    });
  });
});

describe("cloud archive bridge payloads", () => {
  it("uses bounded backend pagination and exact detail/job payloads", async () => {
    const bridge = vi.fn().mockResolvedValue({ ok: true, data: { items: [] } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await getArchiveList({
      limit: 20,
      query: "week",
      status: "archived",
      sort: "size_desc",
      cursor: "next-20",
    });
    expect(bridge).toHaveBeenLastCalledWith("archive_list", {
      limit: 20,
      query: "week",
      status: "archived",
      sort: "size_desc",
      cursor: "next-20",
    });
    await getArchiveList({ limit: 20, offset: 40 });
    expect(bridge).toHaveBeenLastCalledWith("archive_list", {
      limit: 20,
      offset: 40,
    });
    await getArchiveDetail("entry-1");
    expect(bridge).toHaveBeenLastCalledWith("archive_detail", {
      entry_id: "entry-1",
    });
    await getArchiveJobs(12, "failed");
    expect(bridge).toHaveBeenLastCalledWith("archive_jobs", {
      limit: 12,
      status: "failed",
    });
    await getArchiveJobEvents("job-1");
    expect(bridge).toHaveBeenLastCalledWith("archive_job_events", {
      job_id: "job-1",
    });
  });

  it("keeps native picker and restore payloads allowlisted", async () => {
    const bridge = vi
      .fn()
      .mockResolvedValue({ ok: true, data: { id: "result" } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await startArchive("request-1");
    expect(bridge).toHaveBeenLastCalledWith("archive_start", {
      idempotency_key: "request-1",
    });
    await retryArchive("job-1");
    expect(bridge).toHaveBeenLastCalledWith("archive_retry", {
      job_id: "job-1",
    });
    await authorizeArchiveRoot();
    expect(bridge).toHaveBeenLastCalledWith("archive_authorize_root", {});
    await planRestore("entry-1", {
      versionId: "version-2",
      mode: "choose_location",
      authorizedRootId: "root-1",
    });
    expect(bridge).toHaveBeenLastCalledWith("restore_plan", {
      entry_id: "entry-1",
      version_id: "version-2",
      mode: "choose_location",
      authorized_root_id: "root-1",
    });
    await executeRestore("restore-1", "compare", true);
    expect(bridge).toHaveBeenLastCalledWith("restore_execute", {
      job_id: "restore-1",
      conflict_policy: "compare",
      confirm_create_dirs: true,
    });
  });

  it("uses the schedule bridge contract without renderer-side file reads", async () => {
    const bridge = vi.fn().mockResolvedValue({ ok: true, data: {} });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });

    await getTimetableStatus();
    expect(bridge).toHaveBeenLastCalledWith("timetable_status", {});
    await getTimetableSchedule(
      "2026-09-28T00:00:00.000Z",
      "2026-11-09T00:00:00.000Z",
    );
    expect(bridge).toHaveBeenLastCalledWith("timetable_schedule", {
      startAt: "2026-09-28T00:00:00.000Z",
      endAt: "2026-11-09T00:00:00.000Z",
    });
    await previewTimetableFile();
    expect(bridge).toHaveBeenLastCalledWith("timetable_preview_local_file", {});
    await previewTimetableSample();
    expect(bridge).toHaveBeenLastCalledWith(
      "timetable_load_bundled_sample",
      {},
    );
    await commitTimetableImport("opaque-preview-id");
    expect(bridge).toHaveBeenLastCalledWith("timetable_commit_preview", {
      previewId: "opaque-preview-id",
    });
  });

  it("sends only opaque transcript identifiers through the bridge", async () => {
    const bridge = vi.fn().mockResolvedValue({ ok: true, data: { jobs: [] } });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    await startTranscriptBatch(12, ["sjtu-video:12:99"]);
    expect(bridge).toHaveBeenLastCalledWith("transcript_batch_start", {
      course_id: 12,
      source_ids: ["sjtu-video:12:99"],
    });
    const id = "a".repeat(32);
    await getTranscriptBatch(id);
    expect(bridge).toHaveBeenLastCalledWith("transcript_batch_get", {
      batch_id: id,
    });
    await readTranscriptArtifact(`${id}:summary`);
    expect(bridge).toHaveBeenLastCalledWith("transcript_artifact_read", {
      artifact_id: `${id}:summary`,
    });
    await getTranscriptV2Artifacts(id);
    expect(bridge).toHaveBeenLastCalledWith("transcript_v2_artifacts", {
      job_id: id,
    });
    const v2ArtifactId = `${id}:v2:${"b".repeat(32)}`;
    await readTranscriptV2Artifact(v2ArtifactId);
    expect(bridge).toHaveBeenLastCalledWith("transcript_v2_artifact_read", {
      artifact_id: v2ArtifactId,
    });
  });
});

it("等待用户确认超过执行期限仍保持任务，确认后继续收到最终结果", async () => {
  vi.useFakeTimers();
  try {
    const start = Date.now();
    let confirmed = false;
    const task = {
      id: "wait-task",
      status: "running",
      cancel_requested: false,
    };
    const bridge = vi.fn(async (action: string) => {
      if (action === "ai_chat_stream_start")
        return {
          ok: true,
          data: {
            task,
            events: [
              { kind: "status", payload: { state: "waiting_confirmation" } },
            ],
            next_sequence: 1,
          },
        };
      if (action === "ai_task_status")
        return {
          ok: true,
          data: confirmed
            ? {
                task: {
                  ...task,
                  status: "completed",
                  result: {
                    chat_result: {
                      session: { id: "wait-session" },
                      assistant_message: { content: "已保存" },
                    },
                  },
                },
                events: [],
                next_sequence: 2,
              }
            : { task, events: [], next_sequence: 1 },
        };
      throw new Error("不应取消正在等待确认的任务");
    });
    vi.stubGlobal("pywebview", { api: { invoke: bridge } });
    const result = sendAiChatMessage(
      "wait-session",
      "改主题",
      "auto",
      "standard",
      "general",
    ).catch((error) => error);
    await vi.advanceTimersByTimeAsync(1000);
    vi.setSystemTime(start + 3_600_000);
    await vi.advanceTimersByTimeAsync(1000);
    confirmed = true;
    await vi.advanceTimersByTimeAsync(1000);
    expect(await result).toMatchObject({
      assistant_message: { content: "已保存" },
    });
    expect(bridge.mock.calls.some((call) => call[0] === "ai_task_cancel")).toBe(
      false,
    );
  } finally {
    vi.useRealTimers();
  }
});

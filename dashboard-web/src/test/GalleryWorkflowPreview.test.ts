// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  ArchiveEntry,
  ArchiveJob,
  ArchiveListResult,
  BackupStatus,
  KnowledgeCompilerTask,
  RestorePlan,
  TranscriptBatch,
} from "@/lib/types";
import { createProductData } from "@/ui/product/fixtures";
import type { GalleryLocalResource } from "@/ui/product/galleryLocalResources";
import { createGallerySettingsPreview } from "@/ui/product/gallerySettingsPreview";
import { createGalleryWorkflowPreview } from "@/ui/product/galleryWorkflowPreview";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";

function setup() {
  const data = createProductData();
  const bridge = createGalleryWorkflowPreview(data);
  const settings = createGallerySettingsPreview(data);
  const read = async <T>(
    action: string,
    payload: Record<string, unknown> = {},
  ): Promise<T> => {
    return (bridge(action, payload) ?? settings(action, payload)) as T;
  };
  return { read };
}
const resource: GalleryLocalResource = {
  id: "local-note-1",
  name: "本机课件原文.md",
  course: "课程A",
  relativePath: "课程A/本机课件原文.md",
  kind: "text",
  mime: "text/markdown",
  bytes: 24,
  sha256: "a".repeat(64),
  modifiedAt: "2026-12-09T00:00:00Z",
  dataUrl: "data:text/plain,test",
  text: "# 原文课件\n\n这段正文来自本机文件节选。",
};
function localData() {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09T00:00:00Z",
    source: "已授权本机文件节选",
    resources: [resource],
    errors: [],
  };
}
afterEach(() => {
  vi.useRealTimers();
  delete window.__SJTU_LOCAL_RESOURCES__;
  delete window.__SJTU_GALLERY_SCENE__;
});

describe("隔离归档、知识与媒体工作流", () => {
  it("媒体场景以对象身份保留慢速操作窗口，随后回读新增材料", async () => {
    vi.useFakeTimers();
    window.__SJTU_GALLERY_SCENE__ = { id: "workflow-media-cancel" };
    const { read } = setup();
    const first = await read<TranscriptBatch>("transcript_playback_prepare", {
      source_id: "visual-video-1",
      course_id: 1001,
    });
    vi.advanceTimersByTime(16000);
    expect(
      await read("transcript_batch_get", { batch_id: first.id }),
    ).toMatchObject({
      jobs: [expect.objectContaining({ status: "organizing" })],
    });
    vi.advanceTimersByTime(2500);
    expect(
      await read("transcript_batch_get", { batch_id: first.id }),
    ).toMatchObject({
      jobs: [expect.objectContaining({ status: "completed" })],
    });
    expect(
      await read("transcript_artifacts", { job_id: first.jobs[0].id }),
    ).toMatchObject({
      items: expect.arrayContaining([
        expect.objectContaining({ kind: "lesson" }),
      ]),
    });
  });

  it("归档真实节选资源后列表和详情可回读，同幂等键不会重复归档", async () => {
    localData();
    const { read } = setup();
    const first = await read<ArchiveJob>("archive_start", {
      idempotency_key: "gallery-archive-once",
      source_id: resource.id,
    });
    const again = await read<ArchiveJob>("archive_start", {
      idempotency_key: "gallery-archive-once",
      source_id: resource.id,
    });
    expect(again.id).toBe(first.id);
    const list = await read<ArchiveListResult>("archive_list", {
      query: resource.name,
    });
    expect(list.items).toHaveLength(1);
    expect(
      await read<ArchiveEntry>("archive_detail", { entry_id: first.entry_id }),
    ).toMatchObject({
      filename: resource.name,
      versions: [expect.objectContaining({ sha256: resource.sha256 })],
    });
    expect(
      await read("archive_job_events", { job_id: first.id }),
    ).toMatchObject({
      items: [
        expect.objectContaining({ message: expect.stringMatching(/仿真/) }),
      ],
    });
  });
  it("无效归档/计划/目标给出错误，归档失败可重试并更新状态", async () => {
    const { read } = setup();
    await expect(
      read("archive_detail", { entry_id: "missing" }),
    ).rejects.toThrow();
    await expect(read("archive_start", { cancelled: true })).rejects.toThrow(
      /未选择/,
    );
    const job = await read<ArchiveJob>("archive_start", {
      preview_failure: true,
    });
    expect(job.status).toBe("failed");
    const retry = await read<ArchiveJob>("archive_retry", { job_id: job.id });
    expect(retry.status).toBe("completed");
    expect(retry.attempt_count).toBe(2);
    await expect(
      read("restore_execute", {
        job_id: "missing",
        conflict_policy: "overwrite",
      }),
    ).rejects.toThrow();
  });
  it("恢复先核对计划和授权，执行对照与另存可回读且重复执行幂等", async () => {
    const { read } = setup();
    const entry = (await read<ArchiveListResult>("archive_list")).items[0];
    await expect(
      read("restore_plan", {
        entry_id: entry.id,
        mode: "choose_location",
        authorized_root_id: "unknown",
      }),
    ).rejects.toThrow(/授权/);
    const root = await read<{ id: string }>("archive_authorize_root");
    const plan = await read<RestorePlan>("restore_plan", {
      entry_id: entry.id,
      mode: "choose_location",
      authorized_root_id: root.id,
    });
    expect(plan.target).toMatch(/演示/);
    const payload = {
      job_id: plan.job.id,
      conflict_policy: "compare",
      confirm_create_dirs: true,
    };
    const done = await read<ArchiveJob>("restore_execute", payload);
    expect(done.status).toBe("completed");
    expect(done.target).toBe(plan.target);
    expect(await read("restore_execute", payload)).toMatchObject({
      id: done.id,
      status: "completed",
    });
    await expect(
      read("restore_execute", { ...payload, conflict_policy: "overwrite" }),
    ).rejects.toThrow(/执行|策略/);
  });
  it("备份启动后进度与完成可观察，重复启动不建第二个任务，凭据不回显", async () => {
    vi.useFakeTimers();
    const { read } = setup();
    expect(await read("backup_start", { remove_local: true })).toMatchObject({
      status: "started",
      preview: true,
    });
    expect(await read("backup_start", { remove_local: true })).toMatchObject({
      status: "already_running",
    });
    expect((await read<BackupStatus>("backup_status")).status).toBe("running");
    vi.advanceTimersByTime(1600);
    const finished = await read<BackupStatus>("backup_status");
    expect(finished.status).toBe("finished");
    expect(finished.last_result?.local_removed).toBe(0);
    const token = "never-return-" + "backup-token";
    await read("backup_token_save", { token });
    expect(JSON.stringify(await read("backup_status"))).not.toContain(token);
  });
  it("知识编译读取实际节选，取消后不会晚到完成，重启才发布可读结果", async () => {
    vi.useFakeTimers();
    localData();
    const { read } = setup();
    const payload = {
      source_root: "/演示资源",
      target_root: "/演示知识库",
      mode: "documents",
    };
    expect(await read("knowledge_compiler_start", payload)).toMatchObject({
      status: "started",
      task: { status: "running" },
    });
    expect(await read("knowledge_compiler_start", payload)).toMatchObject({
      status: "already_running",
    });
    await read("knowledge_compiler_cancel");
    vi.advanceTimersByTime(3000);
    expect(
      (await read<KnowledgeCompilerTask>("knowledge_compiler_status")).status,
    ).toBe("cancelled");
    await read("knowledge_compiler_start", payload);
    vi.advanceTimersByTime(1600);
    expect(
      (await read<KnowledgeCompilerTask>("knowledge_compiler_status")).status,
    ).toBe("completed");
    const docs = await read<{ items: { id: string }[] }>(
      "compiled_knowledge_search",
      { query: "原文课件", source_id: "gallery-compiled" },
    );
    expect(docs.items).toHaveLength(1);
    const output = await read<{ text: string }>("compiled_knowledge_read", {
      document_id: docs.items[0].id,
    });
    expect(output.text).toContain(resource.text);
    expect(output.text).toMatch(/原文|节选/);
  });
  it("课件同步开关回读，保留本地正文完成待处理项，并避免虚构缺失正文", async () => {
    localData();
    const { read } = setup();
    await read("settings_update", { course_markdown_enabled: false });
    expect(await read("course_markdown_status")).toMatchObject({
      enabled: false,
      status: "disabled",
    });
    await read("settings_update", { course_markdown_enabled: true });
    expect(await read("course_markdown_status")).toMatchObject({
      enabled: true,
    });
    expect(
      await read("course_markdown_recover", {
        source_id: resource.id,
        action: "local_text",
      }),
    ).toMatchObject({ status: "completed", preview: true });
    await expect(
      read("course_markdown_recover", {
        source_id: "unknown",
        action: "local_text",
      }),
    ).rejects.toThrow(/正文|资源/);
  });
  it("媒体任务取消与重试稳定，完成后读取明确仿真字幕产物", async () => {
    vi.useFakeTimers();
    const { read } = setup();
    const started = await read<TranscriptBatch>("transcript_batch_start", {
      course_id: 1001,
      source_ids: ["visual-video-1"],
    });
    const id = started.jobs[0].id;
    expect(await read("transcript_cancel", { job_id: id })).toMatchObject({
      jobs: [expect.objectContaining({ status: "cancelled" })],
    });
    vi.advanceTimersByTime(2000);
    expect(
      await read("transcript_batch_get", { batch_id: started.id }),
    ).toMatchObject({
      jobs: [expect.objectContaining({ status: "cancelled" })],
    });
    await read("transcript_retry", { job_id: id });
    vi.advanceTimersByTime(1600);
    expect(await read("transcript_jobs")).toMatchObject({
      items: [expect.objectContaining({ id, status: "completed" })],
    });
    const artifacts = await read<{ items: { id: string }[] }>(
      "transcript_artifacts",
      { job_id: id },
    );
    const content = await read<{ content: string }>(
      "transcript_artifact_read",
      { artifact_id: artifacts.items[0].id },
    );
    expect(content.content).toMatch(/仿真/);
  });
  it("字幕与截图导出返回可展示数据，未知媒体明确报错，会话互不串状态", async () => {
    const first = setup(),
      second = setup();
    expect(await first.read("subtitle_sync_all")).toMatchObject({
      status: "completed",
      preview: true,
    });
    expect(
      await first.read("video_subtitles", { source_id: "visual-video-1" }),
    ).toMatchObject({ status: "ready", vtt: expect.stringContaining("仿真") });
    expect(
      await first.read("video_slides_pdf", { source_id: "visual-video-1" }),
    ).toMatchObject({
      status: "ready",
      preview: true,
      data_url: expect.stringMatching(/^data:application\/pdf/),
    });
    await expect(
      first.read("video_screenshot_pdf", {
        source_id: "unknown",
        interval_seconds: 60,
      }),
    ).rejects.toThrow(/媒体|视频/);
    const before = await second.read<{ items: ArchiveJob[] }>("archive_jobs");
    await first.read("archive_start");
    expect(
      (await second.read<{ items: ArchiveJob[] }>("archive_jobs")).items,
    ).toHaveLength(before.items.length);
  });
  it("正常播放直接创建整理批次，完成后有讲义与字幕结果，重复准备复用批次", async () => {
    vi.useFakeTimers();
    const { read } = setup();
    const payload = { source_id: "visual-video-1", course_id: 1001 };
    const first = await read<TranscriptBatch>(
      "transcript_playback_prepare",
      payload,
    );
    expect(first.jobs).toHaveLength(1);
    expect(first.jobs[0].status).toBe("organizing");
    expect(await read("transcript_playback_prepare", payload)).toMatchObject({
      id: first.id,
    });
    vi.advanceTimersByTime(1600);
    expect(await read("transcript_learning_segments", payload)).toMatchObject({
      status: "ready",
      document: { content: expect.stringContaining("未调用模型") },
      segments: [
        expect.objectContaining({
          start_ms: 0,
          end_ms: 10000,
          content: expect.stringContaining("变量"),
        }),
        expect.objectContaining({
          start_ms: 10000,
          end_ms: 20000,
          content: expect.stringContaining("对偶"),
        }),
        expect.objectContaining({
          start_ms: 20000,
          end_ms: 30000,
          content: expect.stringContaining("note_3_duality.pdf"),
        }),
      ],
    });
    expect(
      await read("transcript_artifacts", { job_id: first.jobs[0].id }),
    ).toMatchObject({
      items: expect.arrayContaining([
        expect.objectContaining({ kind: "lesson_summary" }),
      ]),
    });
  });
  it("导出打开派发实际PDF预览事件，未识别导出仍交给其他模块", async () => {
    const { read } = setup(),
      opened = vi.fn();
    window.addEventListener("sjtu-gallery-artwork-open", opened);
    const pdf = await read<{ reveal_token: string }>("video_slides_pdf", {
      source_id: "visual-video-1",
    });
    expect(
      await read("academic_export_reveal", { token: pdf.reveal_token }),
    ).toMatchObject({ status: "preview" });
    expect((opened.mock.calls[0][0] as CustomEvent).detail).toMatchObject({
      simulation: true,
      preview: {
        kind: "pdf",
        name: "仿真课件演示.pdf",
        data_url: expect.stringMatching(/^data:application\/pdf/),
      },
    });
    window.removeEventListener("sjtu-gallery-artwork-open", opened);
    expect(
      await read("academic_export_reveal", { token: "unknown" }),
    ).toBeUndefined();
  });
});

it("实际仿真桥接让媒体导出进入PDF作品预览，未知凭证仍反馈错误", async () => {
  const bridge = createPreviewBridge();
  const opened = vi.fn();
  window.addEventListener("sjtu-gallery-artwork-open", opened);
  try {
    const result = await bridge.invoke<{ reveal_token: string }>(
      "video_slides_pdf",
      {
        source_id: "visual-video-1",
      },
    );
    expect(result.ok).toBe(true);
    const preview = await bridge.invoke("academic_export_reveal", {
      token: result.data!.reveal_token,
    });
    expect(preview.ok).toBe(true);
    expect(opened).toHaveBeenCalledOnce();
    expect((opened.mock.calls[0][0] as CustomEvent).detail).toMatchObject({
      simulation: true,
      preview: {
        kind: "pdf",
        data_url: expect.stringMatching(/^data:application\/pdf/),
      },
    });
    expect(
      (await bridge.invoke("academic_export_reveal", { token: "unknown" })).ok,
    ).toBe(false);
  } finally {
    window.removeEventListener("sjtu-gallery-artwork-open", opened);
  }
});

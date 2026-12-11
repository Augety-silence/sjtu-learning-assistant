// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import type { TranscriptBatch } from "@/lib/types";
import { createProductData } from "@/ui/product/fixtures";
import { createGalleryWorkflowPreview } from "@/ui/product/galleryWorkflowPreview";

const sourceId = "visual-video-1";
const title = "课堂仿真：原问题与对偶问题";
afterEach(() => {
  vi.useRealTimers();
  delete window.__SJTU_LOCAL_RESOURCES__;
});

it("课堂动画使用建模与优化元数据，保留现有录像路由与其他课程内容", () => {
  const data = createProductData();
  const video = data.media.items.find((item) => item.source_id === sourceId)!;
  expect(video).toMatchObject({
    name: title,
    course_name: "建模与优化",
    duration: 30,
    week_number: 3,
    teaching_class: "课堂仿真",
    playback: {
      source_id: sourceId,
      name: title,
      action: "play_remote_video",
      transport: "fixture",
    },
  });
  expect(video.playback?.url).toContain("player-fixture");
  expect(data.assignment.name).toBe("实验报告：文本分类基线");
});

it("字幕逐章覆盖30秒，并与原问题、对偶下界和本机材料动画一致", () => {
  const read = createGalleryWorkflowPreview(createProductData());
  const subtitles = read("video_subtitles", { source_id: sourceId }) as {
    cue_count: number;
    vtt: string;
    message: string;
  };
  expect(subtitles.cue_count).toBe(3);
  const cues = subtitles.vtt.trim().split("\n\n").slice(1);
  expect(cues).toHaveLength(3);
  expect(cues[0]).toContain("00:00:00.000 --> 00:00:10.000");
  expect(cues[0]).toMatch(/变量.*约束/);
  expect(cues[1]).toContain("00:00:10.000 --> 00:00:20.000");
  expect(cues[1]).toMatch(/对偶.*下界/);
  expect(cues[1]).toContain("满足条件");
  expect(cues[2]).toContain("00:00:20.000 --> 00:00:30.000");
  expect(cues[2]).toContain("note_3_duality.pdf");
  expect(cues[2]).toContain("建模与优化2026大纲.docx");
  for (const cue of cues) expect(cue).toContain("课堂仿真");
});

it("生产整理流程回读同一三章讲义与字幕，不冒充课堂录音或模型结果", () => {
  vi.useFakeTimers();
  const read = createGalleryWorkflowPreview(createProductData());
  const payload = { source_id: sourceId, course_id: 1001 };
  const batch = read("transcript_playback_prepare", payload) as TranscriptBatch;
  expect(
    (read("transcript_playback_prepare", payload) as TranscriptBatch).id,
  ).toBe(batch.id);
  expect(batch.course_name).toBe("建模与优化");
  expect(batch.jobs[0].title).toBe(title);
  expect(read("transcript_learning_segments", payload)).toMatchObject({
    status: "processing",
    segments: [],
  });
  vi.advanceTimersByTime(1600);
  const result = read("transcript_learning_segments", payload) as {
    document: { title: string; content: string };
    segments: {
      start_ms: number;
      end_ms: number;
      title: string;
      content: string;
    }[];
  };
  expect(result.document.title).toBe(title);
  expect(result.document.content).toContain("未调用模型");
  expect(result.document.content).toContain("note_3_duality.pdf");
  expect(result.document.content).toContain("建模与优化2026大纲.docx");
  expect(
    result.segments.map(({ start_ms, end_ms }) => [start_ms, end_ms]),
  ).toEqual([
    [0, 10000],
    [10000, 20000],
    [20000, 30000],
  ]);
  expect(result.segments[1].content).toMatch(/下界.*满足条件/);
  const raw = read("transcript_artifact_read", {
    artifact_id: batch.jobs[0].id + ":raw_vtt",
  }) as { content: string };
  expect(raw.content).toBe(
    (read("video_subtitles", payload) as { vtt: string }).vtt,
  );
  const notes = read("transcript_artifact_read", {
    artifact_id: batch.jobs[0].id + ":lesson_summary",
  }) as { content: string };
  expect(notes.content).toContain(title);
  expect(notes.content).toContain("对偶");
  expect(notes.content).toContain("课堂仿真");
});

it("其他录像继续使用既有仿真字幕与讲义，不被新课堂主题覆盖", () => {
  vi.useFakeTimers();
  const data = createProductData();
  data.media.items.push({
    ...data.media.items[0],
    source_id: "other-video",
    name: "其他录像",
  });
  const read = createGalleryWorkflowPreview(data);
  const payload = { source_id: "other-video", course_id: 1001 };
  expect(read("video_subtitles", payload)).toMatchObject({
    cue_count: 2,
    vtt: expect.stringContaining("阅读课程资料"),
  });
  read("transcript_playback_prepare", payload);
  vi.advanceTimersByTime(1600);
  expect(read("transcript_learning_segments", payload)).toMatchObject({
    document: { title: "仿真课程讲义" },
    segments: [
      expect.objectContaining({ title: "仿真阅读准备" }),
      expect.objectContaining({ title: "仿真实验要点" }),
    ],
  });
});

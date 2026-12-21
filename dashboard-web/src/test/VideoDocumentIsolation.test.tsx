// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  type VideoLearningSegmentsResult,
  VideoSynchronizedLearning,
} from "@/components/VideoSynchronizedLearning";
import type { CourseVideoItem } from "@/components/VideosView";
import { act, cleanup, render, screen } from "@/test/render";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const video: CourseVideoItem = {
  id: "sjtu-video:12:99",
  title: "测试录像",
  courseName: "测试课程",
  source: "video_space",
};
const document = {
  status: "ready",
  title: "课堂讲义",
  content: "# 已归档课堂讲义\n\n这份讲义仍可以阅读。\n",
};

function renderLecture(result: VideoLearningSegmentsResult) {
  const load = vi.fn().mockResolvedValue(result);
  const retry = vi.fn();
  render(
    <VideoSynchronizedLearning
      quiet
      video={video}
      playbackTime={0}
      refreshing={false}
      onLoad={load}
      onSeek={vi.fn()}
      onRetry={retry}
    />,
  );
  return { load, retry };
}

describe("归档讲义与字幕错误隔离", () => {
  it("保留可读讲义并明确显示字幕失败，且不自动重试", async () => {
    vi.useFakeTimers();
    const { load, retry } = renderLecture({
      status: "empty",
      segments: [],
      document,
      processingState: "failed",
      isProcessing: false,
      processingDone: false,
      autoRetryable: false,
      errorCode: "local_subtitle_corrupt",
      errorMessage: "本地字幕文件已损坏或无法读取，请重新获取字幕。",
    });
    await act(async () => undefined);
    expect(screen.getByText("这份讲义仍可以阅读。")).toBeTruthy();
    expect(screen.getByRole("alert").textContent).toContain("重新获取字幕");
    expect(screen.queryByText("学习材料与校对均已完成")).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20_000);
    });
    expect(load).toHaveBeenCalledOnce();
    expect(retry).not.toHaveBeenCalled();
  });

  it("正常讲义仍直接展示且不新增错误提示", async () => {
    renderLecture({ status: "ready", segments: [], document });
    expect(await screen.findByText("这份讲义仍可以阅读。")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("无效讲义正文不会因分段错误而显示", async () => {
    renderLecture({
      status: "empty",
      segments: [],
      document: { status: "error", message: "讲义完整性校验失败" },
      errorMessage: "请重新获取字幕。",
    });
    expect(await screen.findByText("讲义完整性校验失败")).toBeTruthy();
    expect(screen.queryByText("这份讲义仍可以阅读。")).toBeNull();
  });
});

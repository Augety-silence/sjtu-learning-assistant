// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FilePreviewDialog } from "@/components/FilePreviewDialog";
import { RichPreviewContent } from "@/components/RichPreviewContent";
import { VideoTranscript } from "@/components/VideoTranscript";
import { parseVttCues } from "@/lib/videoSubtitles";
import { createProductData } from "@/ui/product/fixtures";
import { createGalleryWorkflowPreview } from "@/ui/product/galleryWorkflowPreview";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";
import { createWorkflowGalleryScenes } from "@/ui/product/workflowGalleryScenes";

beforeEach(() => {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: true,
      addEventListener() {},
      removeEventListener() {},
    })),
  );
  Object.defineProperty(document.body, "innerText", {
    configurable: true,
    get() {
      return this.textContent || "";
    },
  });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    x: 0,
    y: 0,
    width: 240,
    height: 36,
    top: 0,
    left: 0,
    right: 240,
    bottom: 36,
    toJSON() {},
  } as DOMRect);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  delete window.__SJTU_GALLERY_SCENE__;
});

function ActualSubtitles({ drawer = false }: { drawer?: boolean }) {
  const [position, seek] = useState(0);
  const read = createGalleryWorkflowPreview(createProductData());
  const result = read("video_subtitles", { source_id: "visual-video-1" }) as {
    vtt: string;
  };
  return (
    <div className={drawer ? "transcript-detail-drawer" : undefined}>
      <VideoTranscript
        cues={parseVttCues(result.vtt)}
        playbackTime={position}
        onSeek={seek}
        sourceId="visual-video-1"
      />
    </div>
  );
}
const scenes = () => createWorkflowGalleryScenes();
const run = (step: Parameters<typeof playGalleryStep>[1]) =>
  playGalleryStep(
    document,
    step,
    new AbortController().signal,
    () => {},
    0.01,
    350,
  );

it("新课堂仿真字幕满足演示观察，并实际点击下一章定位到10秒", async () => {
  render(<ActualSubtitles />);
  const scene = scenes().find(
    (scene) => scene.id === "workflow-media-results",
  )!;
  for (const label of [
    "看到可点的仿真字幕",
    "定位下一段字幕",
    "核实字幕定位高亮",
  ]) {
    const step = scene.steps.find((step) => step.label === label)!;
    const result = await run(step);
    expect(result.status, label + ": " + result.detail).toBe("passed");
  }
  const active = document.querySelector(
    ".video-transcript-segment[aria-current='true']",
  );
  expect(active?.getAttribute("aria-label")).toContain("00:10");
  expect(active?.textContent).toContain("对偶");
  expect(document.querySelectorAll(".video-transcript-segment")).toHaveLength(
    3,
  );
});

it("原始字幕抽屉的演示观察匹配实际课堂仿真标记", async () => {
  render(<ActualSubtitles drawer />);
  const scene = scenes().find((scene) => scene.id === "workflow-media-cancel")!;
  const step = scene.steps.find((step) => step.label === "核实字幕的仿真标记")!;
  const result = await run(step);
  expect(result.status, result.detail).toBe("passed");
  expect(
    document.querySelector(".transcript-detail-drawer")?.textContent,
  ).toContain("note_3_duality.pdf");
});

it("讲义演示观察匹配生产阅读组件渲染的新三章整理结果", async () => {
  vi.useFakeTimers();
  const read = createGalleryWorkflowPreview(createProductData());
  const payload = { source_id: "visual-video-1", course_id: 1001 };
  read("transcript_playback_prepare", payload);
  vi.advanceTimersByTime(1600);
  const result = read("transcript_learning_segments", payload) as {
    document: { title: string; content: string };
  };
  vi.useRealTimers();
  render(
    <RichPreviewContent
      kind="markdown"
      title={result.document.title}
      content={result.document.content}
    />,
  );
  const scene = scenes().find(
    (scene) => scene.id === "workflow-media-results",
  )!;
  const step = scene.steps.find((step) => step.label === "核对讲义输出")!;
  expect((await run(step)).status).toBe("passed");
  expect(document.body.textContent).toContain("原问题与对偶");
  expect(document.body.textContent).toContain("建模与优化2026大纲.docx");
});

function ActualPreviewClose() {
  const [open, setOpen] = useState(true);
  return (
    <>
      <ActualSubtitles />
      {open && (
        <FilePreviewDialog
          preview={{
            kind: "text",
            name: "关闭行为回归",
            text: "复用生产预览关闭控件；PDF字节绘制由浏览器验收。",
          }}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

it("媒体末态实际关闭生产预览，回到首章播放，并保留PDF绘制核验而不重复搜索", async () => {
  const scene = scenes().find(
    (scene) => scene.id === "workflow-media-results",
  )!;
  expect(scene.steps.some((step) => step.readiness === "pdf-painted")).toBe(
    true,
  );
  expect(scene.steps.some((step) => step.kind === "input")).toBe(false);
  render(<ActualPreviewClose />);
  expect(document.querySelector("[role='dialog']")).not.toBeNull();
  for (const label of [
    "关闭PDF回到课堂动画",
    "确认PDF窗口关闭",
    "回到动画首章",
  ]) {
    const result = await run(scene.steps.find((step) => step.label === label)!);
    expect(result.status, label + ": " + result.detail).toBe("passed");
  }
  expect(document.querySelector("[role='dialog']")).toBeNull();
  expect(
    document
      .querySelector(".video-transcript-segment[aria-current='true']")
      ?.getAttribute("aria-label"),
  ).toContain("00:00");
  expect(scene.steps.at(-1)).toMatchObject({
    selector: "video",
    readiness: "video-playing",
  });
});

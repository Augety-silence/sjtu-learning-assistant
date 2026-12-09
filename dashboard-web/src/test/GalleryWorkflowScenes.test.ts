// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { GalleryLocalResource } from "@/ui/product/galleryLocalResources";
import { createWorkflowGalleryScenes } from "@/ui/product/workflowGalleryScenes";

const resource: GalleryLocalResource = {
  id: "real-note",
  name: "真实课程讲义.md",
  course: "课程A",
  relativePath: "课程A/真实课程讲义.md",
  kind: "text",
  mime: "text/markdown",
  bytes: 42,
  sha256: "a".repeat(64),
  modifiedAt: "2026-12-09T00:00:00Z",
  dataUrl: "data:text/plain,original",
  text: "从本机文件取得的课程正文。",
};
describe("工作流自动演示脚本", () => {
  it("所有流程复用生产入口，操作之后能检查具体结果，选择器有效", () => {
    const scenes = createWorkflowGalleryScenes([resource]);
    expect(new Set(scenes.map((scene) => scene.id)).size).toBe(scenes.length);
    for (const scene of scenes) {
      expect(scene.path).toBe("tests/fixtures/product-page.html");
      expect(scene.steps.some((step) => step.kind === "click")).toBe(true);
      expect(
        scene.steps.some(
          (step) =>
            step.kind === "observe" &&
            (step.text || step.readiness || step.absent),
        ),
      ).toBe(true);
      for (const step of scene.steps)
        for (const selector of [step.selector, step.scope])
          if (selector)
            expect(() => document.querySelector(selector)).not.toThrow();
    }
  });
  it("恢复必须先取消重开、建立计划、选对照再执行；媒体必须取消后重试", () => {
    const scenes = createWorkflowGalleryScenes();
    const restore = scenes.find(
      (scene) => scene.id === "workflow-archive-restore",
    )!.steps;
    const target = restore.map((step) => step.text || step.selector || "");
    expect(target.indexOf("button[aria-label='关闭恢复对话框']")).toBeLessThan(
      target.indexOf("检查原路径"),
    );
    expect(target.indexOf("检查原路径")).toBeLessThan(
      target.indexOf("执行对照"),
    );
    expect(target.indexOf("仅对照")).toBeLessThan(target.indexOf("执行对照"));
    const media = scenes
      .find((scene) => scene.id === "workflow-media-cancel")!
      .steps.map((step) => step.text);
    expect(media.indexOf("取消任务")).toBeLessThan(
      media.indexOf("重新生成课堂材料"),
    );
    expect(media.indexOf("重新生成课堂材料")).toBeLessThan(
      media.indexOf("课堂材料已就绪"),
    );
  });
  it("真实资源名称进入输入和阅读流程，缺正文的资源不冒充编译结果", () => {
    const scene = createWorkflowGalleryScenes([resource]).find(
      (scene) => scene.id === "workflow-knowledge-sync",
    )!;
    expect(
      scene.steps.some(
        (step) => step.kind === "input" && step.value === "真实课程讲义",
      ),
    ).toBe(true);
    expect(
      scene.steps.some(
        (step) => step.kind === "observe" && step.text === resource.name,
      ),
    ).toBe(true);
    const missing = createWorkflowGalleryScenes([
      { ...resource, text: undefined },
    ]).find((scene) => scene.id === "workflow-knowledge-sync")!;
    expect(missing.steps.some((step) => step.text === "保留本地正文")).toBe(
      false,
    );
    expect(missing.description).toMatch(/没有正文/);
  });
});

// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

vi.hoisted(() => {
  window.__SJTU_LOCAL_RESOURCES__ = {
    capturedAt: "2026-12-09",
    source: "回归测试合成资源",
    errors: [],
    resources: [
      {
        id: "local-note",
        name: "合成数据库笔记.md",
        course: "合成数据库课程",
        relativePath: "课程/笔记.md",
        kind: "text",
        mime: "text/markdown",
        bytes: 3,
        sha256: "a".repeat(64),
        modifiedAt: "2026-12-09",
        dataUrl: "data:text/markdown;base64,YWJj",
        text: "# 数据库恢复技术\n\n日志恢复通过检查点和重做恢复一致状态。",
      },
    ],
  };
});

import { ProductPreview } from "@/ui/product/ProductPreview";
import { playGalleryStep } from "@/ui/product/productGalleryPlayback";
import { galleryScenes } from "@/ui/product/productGalleryScenes";

beforeEach(() => {
  document.documentElement.dataset.uiRelease = "2";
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
      unobserve() {}
      disconnect() {}
    },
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
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

import { createProductData } from "@/ui/product/fixtures";
import { createGalleryCalendarPreview } from "@/ui/product/galleryCalendarPreview";

it("连接后一次增加八门课程，重复连接不重复创建，时间来源明确", () => {
  const courses = Array.from(
    { length: 8 },
    (_, index) => `测试本机课程${index + 1}`,
  );
  const reader = createGalleryCalendarPreview(
    createProductData(),
    false,
    courses,
  );
  expect(
    (reader("native_calendar_events") as { items: unknown[] }).items,
  ).toHaveLength(0);
  reader("native_calendar_connect");
  reader("native_calendar_connect");
  const items = (
    reader("native_calendar_events") as {
      items: { id: string; title: string; notes: string }[];
    }
  ).items;
  const linked = items.filter((event) =>
    event.id.startsWith("gallery-linked-course"),
  );
  expect(linked.map((event) => event.title).sort()).toEqual(
    [...courses].sort(),
  );
  expect(linked.every((event) => event.notes.includes("演示编排"))).toBe(true);
  expect(
    (reader("native_calendar_status") as { preview_course_count: number })
      .preview_course_count,
  ).toBe(8);
});
it("生产日历连接前后展示增量课程与连接反馈", async () => {
  const previous = window.__SJTU_GALLERY_SCENE__;
  window.__SJTU_GALLERY_SCENE__ = { id: "product-calendar-connect" };
  try {
    const scene = galleryScenes.find(
      (entry) => entry.id === "product-calendar-connect",
    )!;
    render(<ProductPreview view="calendar" />);
    for (const step of scene.steps) {
      const result = await playGalleryStep(
        document,
        step,
        new AbortController().signal,
        () => {},
        0.05,
        3000,
        { reducedMotion: true },
      );
      expect(result.status, step.label + "：" + result.detail).toBe("passed");
    }
    expect(screen.getByLabelText("演示连接结果").textContent).toContain(
      "新增 1 门课程安排",
    );
    expect(
      document.querySelectorAll(
        ".v2-time-grid [data-schedule-source='local-sync']",
      ).length,
    ).toBe(1);
    expect(
      document.querySelector(".v2-time-grid [data-schedule-source='manual']")
        ?.textContent,
    ).toContain("课件复习 · 手动添加");
    expect(screen.getByLabelText("日程同步结果").textContent).toContain(
      "1 项本地同步",
    );
  } finally {
    if (previous) window.__SJTU_GALLERY_SCENE__ = previous;
    else delete window.__SJTU_GALLERY_SCENE__;
  }
}, 15000);
it("自动演示保留成果，不执行内容删除或取消授权", () => {
  for (const scene of galleryScenes)
    for (const step of scene.steps)
      if (step.kind === "click")
        expect(step.text || "").not.toMatch(/^(删除|确认删除日程|取消授权)$/);
});

it("周末连接的八门课程仍全部在当前周，手动新建与编辑回读保留来源", () => {
  vi.useFakeTimers();
  try {
    vi.setSystemTime(new Date(2026, 11, 13, 23, 30));
    const data = createProductData();
    const reader = createGalleryCalendarPreview(
      data,
      false,
      Array.from({ length: 8 }, (_, i) => `测试课程${i}`),
    );
    reader("native_calendar_connect");
    const events = (
      reader("native_calendar_events") as {
        items: { start_at: string; origin: string }[];
      }
    ).items;
    expect(events).toHaveLength(8);
    const begin = new Date(2026, 11, 7).getTime(),
      end = new Date(2026, 11, 14).getTime();
    expect(
      events.every(
        (event) =>
          Date.parse(event.start_at) >= begin &&
          Date.parse(event.start_at) < end &&
          event.origin === "local-sync",
      ),
    ).toBe(true);
    const payload = {
      request_id: "new-manual",
      calendar_id: "preview-calendar",
      title: "人工复习",
      start_at: data.daysFromNow(0, 13),
      end_at: data.daysFromNow(0, 14),
    };
    const created = reader("native_calendar_save", payload) as {
      id: string;
      revision: string;
      origin: string;
    };
    const edited = reader("native_calendar_save", {
      ...payload,
      id: created.id,
      revision: created.revision,
      request_id: "edit-manual",
      title: "人工复习已调整",
    }) as { origin: string };
    expect(created.origin).toBe("manual");
    expect(edited.origin).toBe("manual");
    expect(
      (
        reader("native_calendar_events") as { items: { origin: string }[] }
      ).items.filter((event) => event.origin === "manual"),
    ).toHaveLength(1);
  } finally {
    vi.useRealTimers();
  }
});

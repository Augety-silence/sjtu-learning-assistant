// @vitest-environment jsdom

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AssignmentsView } from "@/components/AssignmentsView";
import { ToastProvider } from "@/components/Toast";
import { installPreviewEnvironment } from "@/ui/product/PreviewEnvironment";

let restore: (() => void) | undefined;
beforeEach(() => {
  document.documentElement.dataset.uiRelease = "2";
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: false,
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
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  restore?.();
  restore = undefined;
  vi.unstubAllGlobals();
});

import type { AssignmentItem, SubmissionResult } from "@/lib/types";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";

describe("演示作业提交闭环", () => {
  it("空文本失败后可重试，确认结果与详情和筛选回读一致", async () => {
    const bridge = createPreviewBridge();
    const p = { course_id: 1001, assignment_id: 42 };
    expect((await bridge.invoke("submit_text", { ...p, text: " " })).ok).toBe(
      false,
    );
    const next = await bridge.invoke<SubmissionResult>("submit_text", {
      ...p,
      text: "实验比较词袋与TF-IDF，记录F1与误分类来源。",
    });
    expect(next.ok).toBe(true);
    expect(next.data?.preview).toBe(true);
    expect(next.data?.verified).toBe(true);
    const detail = await bridge.invoke<AssignmentItem>("detail", p);
    expect(detail.data?.submission?.attempt).toBe(1);
    expect(detail.data?.submission?.workflow_state).toBe("submitted");
    const filtered = await bridge.invoke<{ items: AssignmentItem[] }>(
      "assignments_list",
      { category: "unsubmitted" },
    );
    expect(filtered.data?.items.some((i) => i.id === "42")).toBe(false);
    const repeated = await bridge.invoke<SubmissionResult>("submit_text", {
      ...p,
      text: "实验比较词袋与TF-IDF，记录F1与误分类来源。",
    });
    expect(repeated.data?.attempt).toBe(1);
    expect(
      (
        await bridge.invoke<SubmissionResult>("submit_text", {
          ...p,
          text: "修订报告",
        })
      ).data?.attempt,
    ).toBe(2);
  });
  it("网址校验和文件选择只提交已选择资源，未知作业拒绝", async () => {
    const b = createPreviewBridge(),
      p = { course_id: 1001, assignment_id: 42 };
    expect(
      (await b.invoke("submit_url", { ...p, url: "javascript:alert(1)" })).ok,
    ).toBe(false);
    expect(
      (
        await b.invoke<SubmissionResult>("submit_url", {
          ...p,
          url: "https://example.invalid/report",
        })
      ).data?.submission_type,
    ).toBe("online_url");
    expect(
      (await b.invoke("submit_local_file", { ...p, path: "/etc/passwd" })).ok,
    ).toBe(false);
    expect(
      (
        await b.invoke("submit_text", {
          ...p,
          assignment_id: 999,
          text: "报告",
        })
      ).ok,
    ).toBe(false);
  });
});

describe("生产作业组件确认与取消", () => {
  it("取消不提交，确认后真实页面展示隔离回执并回读已提交状态", async () => {
    const runtime = installPreviewEnvironment("assignments", "light", "ready");
    restore = runtime.restore;
    render(
      <ToastProvider>
        <AssignmentsView />
      </ToastProvider>,
    );
    fireEvent.click(await screen.findByText("实验报告：文本分类基线"));
    const textarea = await screen.findByRole("textbox", { name: "文本内容" });
    fireEvent.change(textarea, {
      target: { value: "实验报告正文：比较词袋与TF-IDF基线" },
    });
    fireEvent.click(screen.getByRole("button", { name: "准备提交文本" }));
    let dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(runtime.bridge.calls).not.toContain("submit_text");
    expect((textarea as HTMLTextAreaElement).value).toContain("实验报告正文");
    fireEvent.click(screen.getByRole("button", { name: "准备提交文本" }));
    dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "确认提交" }));
    expect(await screen.findByText("演示提交已验证（隔离状态）")).toBeTruthy();
    await waitFor(() => expect(runtime.bridge.calls).toContain("detail"));
    expect(
      runtime.bridge.calls.filter((a) => a === "submit_text"),
    ).toHaveLength(1);
    expect(
      (
        await runtime.bridge.invoke<AssignmentItem>("detail", {
          course_id: 1001,
          assignment_id: 42,
        })
      ).data?.submission?.attempt,
    ).toBe(1);
  });
});

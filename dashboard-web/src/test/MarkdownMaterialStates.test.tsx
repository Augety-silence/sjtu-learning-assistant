// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, expect, it, vi } from "vitest";
import { MarkdownSyncProgress } from "@/components/MarkdownSyncProgress";
import { getMarkdownSyncProgress } from "@/lib/api";
import type { MarkdownSyncProgressState } from "@/lib/types";
import { cleanup, fireEvent, render, screen } from "@/test/render";

vi.mock("@/lib/api", () => ({ getMarkdownSyncProgress: vi.fn() }));
const group = {
  total: 0,
  completed: 0,
  pending: 0,
  failed: 0,
  ai_completed: 0,
  ai_failed: 0,
  issues: [],
  truncated: false,
};
const base: MarkdownSyncProgressState = {
  courses: group,
  transcripts: group,
  automatic: false,
  ai_ready: false,
  ai_model: "",
  updated_at: "",
  current: { status: null, phase: null, current_file: null },
  current_term_md: {
    enabled: true,
    status: "idle",
    total: 0,
    existing: 0,
    completed: 0,
    pending: 0,
    failed: 0,
  },
};
const originalInnerWidth = window.innerWidth;
afterEach(() => {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: originalInnerWidth,
  });
  cleanup();
  vi.clearAllMocks();
});

it("展开资料明细，原件与 MD 的状态、失败类型和等待条件分别展示", async () => {
  vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
    ...base,
    current_term_md: {
      ...base.current_term_md!,
      material_states_total: 61,
      material_states: [
        {
          id: "1",
          name: "课件一.pdf",
          original_status: "local",
          md_status: "failed",
          failure_code: "conversion_failed",
          wake_on: ["manual_review"],
        },
        {
          id: "2",
          name: "课件二.pptx",
          original_status: "cloud",
          md_status: "blocked",
          failure_code: "auth_required",
          wake_on: ["cloud_credentials"],
        },
        {
          id: "3",
          name: "课件三.txt",
          original_status: "cached",
          md_status: "ready",
          failure_code: null,
          wake_on: [],
        },
        {
          id: "4",
          name: "课件四.bin",
          original_status: "unverified",
          md_status: "unsupported",
          failure_code: "unsupported_format",
          wake_on: ["source_version", "converter_revision"],
        },
        {
          id: "5",
          name: "课件五.pdf",
          original_status: "available",
          md_status: "unverified",
          failure_code: "/private/not-public",
          wake_on: ["/private/not-public"],
        },
        {
          id: "6",
          name: "课件六.pdf",
          original_status: "available",
          md_status: "pending",
          failure_code: "transfer_failed",
          wake_on: ["manual_review"],
        },
      ],
    },
  });
  render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
  const summary = await screen.findByText(/逐项查看原件与 MD 状态/);
  expect(summary.textContent).toContain("6 / 61");
  fireEvent.click(summary);
  const textFor = (name: string) =>
    screen.getByText(name).closest("li")?.textContent;
  expect(textFor("课件一.pdf")).toContain("原件：本地已保留；MD：转换失败。");
  expect(textFor("课件一.pdf")).toContain("等待条件：人工检查");
  expect(textFor("课件二.pptx")).toContain("原因：云盘授权不可用");
  expect(textFor("课件二.pptx")).toContain("等待条件：云盘授权更新");
  expect(textFor("课件三.txt")).toContain("原件：临时缓存；MD：可阅读。");
  expect(textFor("课件四.bin")).toContain("原件版本更新 / 转换器更新");
  expect(textFor("课件五.pdf")).toContain("类型未知");
  expect(textFor("课件五.pdf")).not.toMatch(/private|自动重试/);
  expect(textFor("课件六.pdf")).toContain("原件传输失败");
  expect(textFor("课件六.pdf")).toContain("人工检查");
});

it("旧后端只有汇总时不虚构逐项状态", async () => {
  vi.mocked(getMarkdownSyncProgress).mockResolvedValue(base);
  render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
  await screen.findByText("本学期后台补齐");
  expect(screen.queryByText(/逐项查看原件与 MD 状态/)).toBeNull();
});

it("窄屏 360px 下超长文件名与原件/MD 双状态同时完整呈现并具备换行样式", async () => {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: 360,
  });
  const longPdf = `${"A".repeat(120)}.pdf`;
  const longPptx = `${"B".repeat(120)}.pptx`;
  vi.mocked(getMarkdownSyncProgress).mockResolvedValue({
    ...base,
    current_term_md: {
      ...base.current_term_md!,
      material_states_total: 2,
      material_states: [
        {
          id: "long-1",
          name: longPdf,
          original_status: "local",
          md_status: "ready",
          failure_code: null,
          wake_on: [],
        },
        {
          id: "long-2",
          name: longPptx,
          original_status: "cloud",
          md_status: "blocked",
          failure_code: "auth_required",
          wake_on: ["cloud_credentials"],
        },
      ],
    },
  });

  render(<MarkdownSyncProgress embedded onNavigate={vi.fn()} />);
  const summary = await screen.findByText(/逐项查看原件与 MD 状态/);
  fireEvent.click(summary);

  const list = screen.getByRole("list", { name: "资料双状态明细" });
  const items = list.querySelectorAll("li");
  expect(items).toHaveLength(2);
  expect(items[0].querySelector("strong")?.textContent).toBe(longPdf);
  expect(items[0].textContent).toContain("原件：本地已保留；MD：可阅读。");
  expect(items[1].querySelector("strong")?.textContent).toBe(longPptx);
  expect(items[1].textContent).toContain("原件：云端已登记；MD：等待依赖。");

  const featuresCss = readFileSync(
    resolve(process.cwd(), "src/v2/features.css"),
    "utf8",
  );
  expect(featuresCss).toContain(
    '.markdown-progress-window ul[aria-label="资料双状态明细"]{display:grid;gap:8px;margin-top:8px',
  );
  expect(featuresCss).toContain(
    '.markdown-progress-window ul[aria-label="资料双状态明细"] li{min-width:0;overflow-wrap:anywhere}',
  );
  expect(featuresCss).toContain(
    '.markdown-progress-window ul[aria-label="资料双状态明细"] li>strong{display:block;overflow-wrap:anywhere;word-break:break-word}',
  );
  expect(featuresCss).toContain(
    ".markdown-progress-window details>summary{overflow-wrap:anywhere;cursor:pointer}",
  );
});

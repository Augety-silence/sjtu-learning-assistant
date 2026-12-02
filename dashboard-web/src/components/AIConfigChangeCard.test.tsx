// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  AIConfigChangeCard,
  configChangeIds,
} from "@/components/AIConfigChangeCard";
import { getAiConfigChange } from "@/lib/api";
import type { AIConfigChange } from "@/lib/types";

vi.mock("@/lib/api", () => ({ getAiConfigChange: vi.fn() }));
const pending: AIConfigChange = {
  proposal_id: "a".repeat(32),
  target: "ai",
  title: "AI 模型",
  changes: { ai_base_url: "https://api.example.com/v1" },
  before: { ai_base_url: "https://old.example.com/v1" },
  has_credential: true,
  status: "pending",
  error: "",
};
beforeEach(() => {
  vi.mocked(getAiConfigChange).mockReset();
  vi.mocked(getAiConfigChange).mockResolvedValue(pending);
});
it("确认前仅预览，确认后更新状态且不展示密钥", async () => {
  render(
    <AIConfigChangeCard sessionId="session" proposalId={pending.proposal_id} />,
  );
  await screen.findByText("https://api.example.com/v1");
  expect(getAiConfigChange).toHaveBeenCalledTimes(1);
  expect(screen.getByText(/本地加密暂存/)).toBeTruthy();
  vi.mocked(getAiConfigChange).mockResolvedValue({
    ...pending,
    status: "applied",
  });
  fireEvent.click(screen.getByRole("button", { name: "确认保存" }));
  await screen.findByText("已保存");
  expect(getAiConfigChange).toHaveBeenLastCalledWith(
    "session",
    pending.proposal_id,
    "apply",
  );
  expect(screen.queryByRole("button", { name: "确认保存" })).toBeNull();
});
it("失效与失败状态不允许直接重放写入", async () => {
  vi.mocked(getAiConfigChange).mockResolvedValue({
    ...pending,
    status: "expired",
    error: "请重新输入配置",
  });
  render(
    <AIConfigChangeCard sessionId="session" proposalId={pending.proposal_id} />,
  );
  await screen.findByText("请重新输入配置");
  expect(screen.queryByRole("button", { name: "确认保存" })).toBeNull();
});
it("只从成功配置工具中提取去重后的提议 ID", () => {
  expect(
    configChangeIds([
      {
        tool_name: "propose_system_config",
        phase: "model",
        status: "ok",
        arguments_summary: {},
        result_summary: { proposal_id: pending.proposal_id },
      },
      {
        tool_name: "propose_system_config",
        phase: "model",
        status: "rejected",
        arguments_summary: {},
        result_summary: { proposal_id: "b".repeat(32) },
      },
    ]),
  ).toEqual([pending.proposal_id]);
});

afterEach(cleanup);

it.each([
  {
    target: "asr",
    key: "asr_provider",
    before: "siliconflow",
    after: "sjtu",
    label: "语音输入来源",
    text: "交大转录",
  },
  {
    target: "browser",
    key: "campus_web_access_mode",
    before: "confirm",
    after: "full",
    label: "浏览器访问权限",
    text: "完全访问",
  },
  {
    target: "canvas",
    key: "canvas_skipped_course_ids",
    before: [],
    after: ["123", "456"],
    label: "跳过同步的课程",
    text: "123、456",
  },
])(
  "配置提议正确显示 $label，确认前不保存",
  async ({ target, key, before, after, label, text }) => {
    vi.mocked(getAiConfigChange).mockResolvedValue({
      ...pending,
      target,
      changes: { [key]: after },
      before: { [key]: before },
      has_credential: false,
    });
    render(
      <AIConfigChangeCard
        sessionId="session"
        proposalId={pending.proposal_id}
      />,
    );
    await screen.findByText(label);
    expect(screen.getByText(text)).toBeTruthy();
    expect(screen.getByRole("button", { name: "确认保存" })).toBeTruthy();
    expect(getAiConfigChange).toHaveBeenCalledTimes(1);
  },
);

it("自然对话确认后自动刷新卡片，不需要再次点击", async () => {
  render(
    <AIConfigChangeCard sessionId="session" proposalId={pending.proposal_id} />,
  );
  await screen.findByRole("button", { name: "确认保存" });
  fireEvent(
    window,
    new CustomEvent("sjtu-ai-config-resolved", {
      detail: { ...pending, status: "applied", session_id: "session" },
    }),
  );
  await screen.findByText("已保存");
  expect(screen.queryByRole("button", { name: "确认保存" })).toBeNull();
  expect(getAiConfigChange).toHaveBeenCalledTimes(1);
});

it("网页操作确认后显示待核对", async () => {
  const web = {
    ...pending,
    proposal_id: `web-${"c".repeat(32)}`,
    target: "campus_web",
    title: "交大问卷 · 点击",
    changes: { 操作: "点击保存草稿" },
    before: {},
    has_credential: false,
  };
  vi.mocked(getAiConfigChange).mockResolvedValue(web);
  render(
    <AIConfigChangeCard sessionId="session" proposalId={web.proposal_id} />,
  );
  await screen.findByRole("button", { name: "确认执行" });
  expect(screen.getByRole("region", { name: "网页操作提议" })).toBeTruthy();
  vi.mocked(getAiConfigChange).mockResolvedValue({ ...web, status: "applied" });
  fireEvent.click(screen.getByRole("button", { name: "确认执行" }));
  await screen.findByText("已执行，待核对");
  expect(
    configChangeIds([
      {
        tool_name: "propose_campus_web_action",
        phase: "model",
        status: "ok",
        arguments_summary: {},
        result_summary: { proposal_id: web.proposal_id },
      },
    ]),
  ).toEqual([web.proposal_id]);
});

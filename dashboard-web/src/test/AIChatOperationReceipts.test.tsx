// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { AIChatOperationReceipts } from "@/components/AIChatOperationReceipts";
import type { CampusOperationReceipt } from "@/lib/types";
import { cleanup, fireEvent, render, screen } from "@/test/render";

const receipt: CampusOperationReceipt = {
  id: "read-1",
  action: "survey_read",
  title: "咖啡消费问卷",
  questionnaire_id: 162695,
  revision: "a".repeat(24),
  question_count: 15,
  answer_field_count: 32,
  published: true,
  answer_count: 0,
  fill_url: "https://wj.sjtu.edu.cn/q/gELS2zsN",
  source: "campus_native",
  created_at: "2026-12-14T10:00:00Z",
};

describe("生产应用操作回执", () => {
  it("显示真实操作状态及链接，不伪装为模型回复", () => {
    const open = vi.fn();
    render(<AIChatOperationReceipts receipts={[receipt]} onOpen={open} />);
    expect(screen.getByRole("region", { name: "应用执行回执" })).toBeTruthy();
    expect(screen.getByText(/15题、32个回答字段，0答卷/)).toBeTruthy();
    expect(screen.getByText(/问卷状态已核验/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "打开填写链接" }));
    expect(open).toHaveBeenCalledWith(receipt.fill_url);
    cleanup();
  });
  it("没有回执时保持原聊天界面", () => {
    const { container } = render(<AIChatOperationReceipts onOpen={vi.fn()} />);
    expect(container.textContent).toBe("");
    cleanup();
  });
});

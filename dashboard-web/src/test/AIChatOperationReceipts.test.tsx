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
  it("图书馆取消回执显示真实目标与本地时间", () => {
    render(
      <AIChatOperationReceipts
        onOpen={vi.fn()}
        receipts={[
          {
            id: "library-cancel-1",
            action: "library_cancel",
            title: "图书馆座位预约",
            status: "cancelled",
            verified: true,
            booking_id: "987654",
            date: "2030-01-02",
            start_time: "08:00",
            end_time: "09:00",
            seat: "TEST-A-001",
            source: "campus_native",
            result_source: "library_platform_api",
            created_at: "2030-01-01T10:00:00Z",
          },
        ]}
      />,
    );
    expect(screen.getByText(/预约已取消/)).toBeTruthy();
    expect(
      screen.getByText(/TEST-A-001 · 2030-01-02 · 08:00–09:00/),
    ).toBeTruthy();
    expect(screen.getByText(/预约编号 987654/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "打开填写链接" })).toBeNull();
    cleanup();
  });
  it("空列表回执只说明当前查询范围内不存在", () => {
    render(
      <AIChatOperationReceipts
        onOpen={vi.fn()}
        receipts={[
          {
            id: "library-read-1",
            action: "library_query",
            title: "图书馆座位预约",
            status: "absent",
            verified: true,
            booking_id: "987654",
            complete_verified: true,
            absence_verified: true,
            count: 0,
            source: "campus_native",
            result_source: "library_platform_api",
          },
        ]}
      />,
    );
    expect(screen.getByText("当前查询范围中没有该预约")).toBeTruthy();
    expect(screen.queryByText(/预约已取消/)).toBeNull();
    cleanup();
  });
  it("待审核回执不显示为审核通过或已经生效", () => {
    render(
      <AIChatOperationReceipts
        onOpen={vi.fn()}
        receipts={[
          {
            id: "pending-review",
            action: "library_reserve",
            title: "图书馆座位预约",
            status: "verified",
            verified: true,
            business_status: "awaiting_review",
            booking_id: "987654",
            source: "campus_native",
            result_source: "library_platform_api",
          },
        ]}
      />,
    );
    expect(screen.getByText("已提交，等待审核")).toBeTruthy();
    expect(screen.queryByText(/预约已审核通过|预约生效中/)).toBeNull();
    cleanup();
  });
});

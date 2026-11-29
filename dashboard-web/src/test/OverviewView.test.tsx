// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { OverviewView } from "@/components/OverviewView";
import { invoke } from "@/lib/api";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn(),
  getCalendar: vi.fn().mockResolvedValue({ month_events: [] }),
  getTimetableSchedule: vi.fn().mockResolvedValue({ events: [] }),
}));
vi.mock("@/v2/nativeCalendar", () => ({
  useNativeCalendar: () => ({ loading: false, events: [], ready: false }),
}));
const empty = {
  courses: 0,
  upcoming_deadlines: 0,
  unread_emails: 0,
  deadlines: [],
  messages: [],
};
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(invoke).mockResolvedValue(empty);
});
afterEach(cleanup);
it("摘要与操作对应，空状态读数准确", async () => {
  const navigate = vi.fn();
  render(<OverviewView navigate={navigate} />);
  const summary = await screen.findByLabelText("学习概览");
  expect(within(summary).getAllByText("0")).toHaveLength(3);
  fireEvent.click(within(summary).getByRole("button", { name: /未读邮件/ }));
  expect(navigate).toHaveBeenCalledWith("messages");
});
it("截止事项按时间排序，点击定位作业", async () => {
  const onAssignment = vi.fn();
  const due = new Date(Date.now() + 3600000).toISOString();
  vi.mocked(invoke).mockResolvedValue({
    ...empty,
    deadlines: [
      {
        source_id: "late",
        title: "较晚",
        due_at: "2099-01-01",
        course: "课程",
        url: null,
      },
      {
        source_id: "soon",
        title: "即将截止",
        due_at: due,
        course: "课程",
        url: "https://oc.sjtu.edu.cn/courses/1/assignments/2",
      },
    ],
  });
  const { container } = render(
    <OverviewView navigate={vi.fn()} onAssignment={onAssignment} />,
  );
  await screen.findAllByText("即将截止");
  const rows = container.querySelectorAll(".v2-content-row");
  expect(rows[0].textContent).toContain("即将截止");
  fireEvent.click(rows[0]);
  expect(onAssignment).toHaveBeenCalledWith({ courseId: 1, assignmentId: 2 });
});
it("失败显示重试并恢复内容", async () => {
  vi.mocked(invoke)
    .mockRejectedValueOnce(new Error("读取失败"))
    .mockResolvedValue(empty);
  render(<OverviewView navigate={vi.fn()} />);
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await screen.findByLabelText("学习概览");
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(2));
});

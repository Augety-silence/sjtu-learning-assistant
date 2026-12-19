// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CampusMonitorTasks, type MonitorTask } from "./CampusMonitorTasks";

const task: MonitorTask = {
  id: "a".repeat(32),
  target: "library_seat",
  mode: "notify",
  date: "2026-12-19",
  start_time: "09:00",
  end_time: "18:00",
  duration_minutes: 60,
  state: "paused",
  checked_at: "2026-12-19T16:39:13.439062+08:00",
};
const props = {
  busy: "",
  confirmDelete: "",
  setConfirmDelete: vi.fn(),
  onEdit: vi.fn(),
  onControl: vi.fn(async () => {}),
};
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});
it("恢复为主操作，删除需确认，保留任务不会发删除请求", () => {
  const view = render(<CampusMonitorTasks {...props} tasks={[task]} />);
  expect(
    screen
      .getByRole("button", { name: "恢复跟踪" })
      .classList.contains("primary"),
  ).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "恢复跟踪" }));
  expect(props.onControl).toHaveBeenCalledWith(task, "resume");
  props.onControl.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "删除任务" }));
  expect(props.setConfirmDelete).toHaveBeenCalledWith(task.id);
  expect(props.onControl).not.toHaveBeenCalled();
  view.rerender(
    <CampusMonitorTasks {...props} confirmDelete={task.id} tasks={[task]} />,
  );
  const group = screen.getByRole("group", { name: "删除任务确认" });
  fireEvent.click(within(group).getByRole("button", { name: "保留任务" }));
  expect(props.setConfirmDelete).toHaveBeenCalledWith("");
  expect(props.onControl).not.toHaveBeenCalled();
  fireEvent.click(within(group).getByRole("button", { name: "确认删除任务" }));
  expect(props.onControl).toHaveBeenCalledWith(task, "delete");
});
it("显示易读上海时间，后端失败状态与错误消息保持原意", () => {
  render(
    <CampusMonitorTasks
      {...props}
      tasks={[{ ...task, state: "failed", message: "请求频繁，请稍后重试" }]}
    />,
  );
  expect(screen.getByText("最近检查：2026-12-19 16:39:13")).toBeTruthy();
  expect(screen.queryByText(/T16:39:13/)).toBeNull();
  expect(screen.getByText("检查未完成")).toBeTruthy();
  expect(screen.getByText("请求频繁，请稍后重试")).toBeTruthy();
  expect(screen.queryByText("等待重试")).toBeNull();
});
it("只按限流字段展示等待重试与下次时间，冷却内不能立即检查", () => {
  const value = {
    ...task,
    state: "failed",
    error_category: "rate_limited",
    retryable: true,
    next_check_at: "2099-12-19T16:41:00+08:00",
    message: "请求频繁，已暂停查询，将自动重试",
    scanned_areas: 1,
    total_areas: 4,
    has_more: true,
  };
  const view = render(<CampusMonitorTasks {...props} tasks={[value]} />);
  expect(screen.getByText("等待重试")).toBeTruthy();
  expect(screen.getByText("下次检查：2099-12-19 16:41:00")).toBeTruthy();
  expect(screen.getByText("本次已查 1/4 个区域")).toBeTruthy();
  const check = screen.getByRole("button", { name: "立即检查" });
  expect(check.hasAttribute("disabled")).toBe(true);
  fireEvent.click(check);
  expect(props.onControl).not.toHaveBeenCalled();
  view.rerender(
    <CampusMonitorTasks
      {...props}
      tasks={[
        {
          ...value,
          next_check_at: "2020-12-19T16:41:00+08:00",
          has_more: false,
        },
      ]}
    />,
  );
  expect(
    screen.getByRole("button", { name: "立即检查" }).hasAttribute("disabled"),
  ).toBe(false);
  expect(screen.queryByText(/本次已查/)).toBeNull();
});
it("操作进行中，危险确认与其他任务操作保持禁用", () => {
  render(
    <CampusMonitorTasks
      {...props}
      busy={task.id}
      confirmDelete={task.id}
      tasks={[task]}
    />,
  );
  for (const button of screen.getAllByRole("button"))
    expect(button.hasAttribute("disabled")).toBe(true);
});

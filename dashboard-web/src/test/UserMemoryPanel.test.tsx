// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { UserMemoryPanel } from "@/components/UserMemoryPanel";
import {
  clearUserMemory,
  deleteUserMemory,
  getUserMemory,
  saveUserMemory,
  setUserMemoryEnabled,
} from "@/lib/api";
import type { UserMemoryStatus } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/v2/Settings", () => ({ useSettingsSectionActive: () => true }));
vi.mock("@/lib/api", () => ({
  clearUserMemory: vi.fn(),
  deleteUserMemory: vi.fn(),
  getUserMemory: vi.fn(),
  saveUserMemory: vi.fn(),
  setUserMemoryEnabled: vi.fn(),
}));
const baseline: UserMemoryStatus = {
  enabled: true,
  domain_enabled: {
    library: true,
    study: true,
    interaction: true,
    productivity: true,
  },
  items: [
    {
      domain: "library",
      key: "seat",
      value: "LB2-M-030",
      source: "user_explicit",
      confidence: 1,
      version: 7,
      updated_at: 1797850800,
      expires_at: 1799060400,
      enabled: true,
    },
  ],
  total: 1,
  schema_version: 1,
};
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(getUserMemory).mockResolvedValue(structuredClone(baseline));
  vi.mocked(saveUserMemory).mockResolvedValue(baseline.items[0]);
});
afterEach(cleanup);

it("修改冲突保留输入和原记忆，不误报保存成功", async () => {
  render(<UserMemoryPanel />);
  fireEvent.click(await screen.findByRole("button", { name: "修改常用座位" }));
  fireEvent.change(screen.getByRole("textbox", { name: "记忆内容" }), {
    target: { value: "LB2-M-001" },
  });
  vi.mocked(saveUserMemory).mockRejectedValueOnce(
    new Error("记忆已更新，请重新读取。"),
  );
  fireEvent.click(screen.getByRole("button", { name: "保存修改" }));
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "记忆已更新，请重新读取。",
  );
  expect(screen.getByRole("textbox", { name: "记忆内容" })).toHaveProperty(
    "value",
    "LB2-M-001",
  );
  expect(screen.getByText("LB2-M-030")).toBeTruthy();
  expect(saveUserMemory).toHaveBeenCalledWith({
    domain: "library",
    key: "seat",
    value: "LB2-M-001",
    expected_version: 7,
    profile: "default",
  });
  expect(screen.queryByText("偏好已保存。")).toBeNull();
});

it("关闭仍显示保存内容，删除带版本并只改变当前账户", async () => {
  render(<UserMemoryPanel />);
  await screen.findByText("LB2-M-030");
  vi.mocked(getUserMemory).mockResolvedValue({ ...baseline, enabled: false });
  fireEvent.click(screen.getByRole("switch", { name: "使用个人记忆" }));
  expect(
    await screen.findByText("个人记忆已暂停，保存的内容仍保留。"),
  ).toBeTruthy();
  expect(setUserMemoryEnabled).toHaveBeenCalledWith(false, "default");
  expect(screen.getByText("LB2-M-030")).toBeTruthy();
  vi.mocked(getUserMemory).mockResolvedValue({
    ...baseline,
    enabled: false,
    items: [],
    total: 0,
  });
  fireEvent.click(screen.getByRole("button", { name: "忘记常用座位" }));
  expect(await screen.findByText("已忘记这条偏好。")).toBeTruthy();
  expect(deleteUserMemory).toHaveBeenCalledWith({
    domain: "library",
    key: "seat",
    expected_version: 7,
    profile: "default",
  });
});

it("切换账户清除旧输入，清空仅作用于所选账户", async () => {
  render(<UserMemoryPanel />);
  await screen.findByText("LB2-M-030");
  fireEvent.change(screen.getByRole("textbox", { name: "记忆内容" }), {
    target: { value: "不能带入另一账户" },
  });
  fireEvent.change(screen.getByRole("combobox", { name: "记忆账户" }), {
    target: { value: "secondary" },
  });
  await waitFor(() =>
    expect(getUserMemory).toHaveBeenLastCalledWith("secondary"),
  );
  expect(screen.getByRole("textbox", { name: "记忆内容" })).toHaveProperty(
    "value",
    "",
  );
  fireEvent.click(screen.getByRole("button", { name: "清空此账户记忆" }));
  expect(await screen.findByText("该账户的个人记忆已清空。")).toBeTruthy();
  expect(clearUserMemory).toHaveBeenCalledWith("secondary");
});

it("新偏好使用明确字段，服务失败显示错误而不生成虚假内容", async () => {
  vi.mocked(getUserMemory).mockResolvedValue({
    ...baseline,
    items: [],
    total: 0,
  });
  render(<UserMemoryPanel />);
  const input = await screen.findByRole("textbox", { name: "记忆内容" });
  fireEvent.change(input, { target: { value: " B200中区 " } });
  vi.mocked(saveUserMemory).mockRejectedValueOnce(new Error("磁盘暂不可写"));
  fireEvent.click(screen.getByRole("button", { name: "添加记忆" }));
  expect(await screen.findByRole("alert")).toHaveProperty(
    "textContent",
    "磁盘暂不可写",
  );
  expect(saveUserMemory).toHaveBeenCalledWith({
    domain: "library",
    key: "area",
    value: "B200中区",
    expected_version: 0,
    profile: "default",
  });
  expect(input).toHaveProperty("value", " B200中区 ");
});

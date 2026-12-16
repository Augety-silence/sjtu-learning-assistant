// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  SCHOOL_MODEL_APPLICATION_URL,
  SchoolModelAPI,
} from "@/components/SchoolModelAPI";
import { getSettings, invoke } from "@/lib/api";
import type { SettingsStatus } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn(),
  getSettings: vi.fn(),
  openExternal: vi.fn(),
}));
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(invoke).mockResolvedValue({
    phase: "not_applied",
    message: "",
    saved: false,
  });
});
afterEach(cleanup);

it("等待申请审批不会自动申请或标为完成，已有key保留手动入口", async () => {
  const configured = vi.fn();
  const manual = vi.fn();
  render(
    <SchoolModelAPI
      guided
      onChange={vi.fn()}
      onConfigured={configured}
      onManualKey={manual}
      onOpenBrowser={vi.fn()}
    />,
  );
  await screen.findByText(/已提交的申请请查看进度并等待审批/);
  expect(screen.getByText("申请与审批说明").closest("details")?.open).toBe(
    true,
  );
  expect(
    screen.getByText(/提交后等待邮箱发送 API 密钥，收到后点击“自动连接”/),
  ).toBeTruthy();
  const steps = Array.from(
    screen
      .getByText("申请与审批说明")
      .closest("details")!
      .querySelectorAll("li"),
  );
  expect(steps[1].textContent).toBe(
    "先阅读申请须知与责任承诺，由本人确认符合后勾选承诺，再点击“Start（开始）”进入正式表单。",
  );
  expect(steps[2].textContent).toBe(
    "填写本人联系邮箱与真实用途，例如课程学习或本人科研，由本人核对并提交。",
  );
  expect(invoke).toHaveBeenCalledWith("school_model_status");
  expect(invoke).not.toHaveBeenCalledWith("school_model_check");
  expect(configured).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "已有 API Key" }));
  expect(manual).toHaveBeenCalledOnce();
});

it("申请和进度在现有内联浏览器打开，不改变页面或自动提交", async () => {
  const browser = vi.fn();
  const configured = vi.fn();
  const hash = window.location.hash;
  render(
    <SchoolModelAPI
      guided
      onChange={vi.fn()}
      onConfigured={configured}
      onOpenBrowser={browser}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "打开申请" }));
  expect(browser).toHaveBeenCalledWith("portal", SCHOOL_MODEL_APPLICATION_URL);
  expect(
    screen.getByText(
      "已打开申请页。请先阅读申请须知与责任承诺，由本人确认符合后勾选，再点击“Start（开始）”进入正式表单；填写本人联系邮箱与真实用途，核对后提交并等待审批。",
    ),
  ).toBeTruthy();
  expect(invoke).not.toHaveBeenCalledWith(
    "school_model_import",
    expect.anything(),
  );
  fireEvent.click(screen.getByRole("button", { name: "查看进度" }));
  expect(browser).toHaveBeenLastCalledWith("portal", undefined);
  expect(window.location.hash).toBe(hash);
  expect(configured).not.toHaveBeenCalled();
  expect(invoke).not.toHaveBeenCalledWith("school_model_check");
});

it("本次学校导入保存后通知一次，刷新状态失败也不漏报", async () => {
  const configured = vi.fn();
  const change = vi.fn();
  vi.mocked(invoke).mockImplementation(async (operation) => {
    if (operation === "school_model_check")
      return {
        phase: "ready",
        saved: false,
        account_revision: "account-1",
        settings_revision: 2,
        selected_instance: "instance-1",
      } as never;
    if (operation === "school_model_import")
      return {
        phase: "connected",
        saved: true,
        message: "本次导入已保存",
      } as never;
    return { phase: "not_applied", saved: false, message: "" } as never;
  });
  vi.mocked(getSettings).mockRejectedValue(new Error("read-status-failed"));
  render(
    <SchoolModelAPI
      guided
      onChange={change}
      onConfigured={configured}
      onOpenBrowser={vi.fn()}
    />,
  );
  await screen.findByText(/尚未找到已批准申请/);
  fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
  await waitFor(() => expect(configured).toHaveBeenCalledOnce());
  expect(invoke).toHaveBeenCalledWith("school_model_import", {
    account_revision: "account-1",
    settings_revision: 2,
    instance_id: "instance-1",
    connect_current: true,
  });
  expect(
    await screen.findByText("连接已保存，配置状态暂时无法刷新。"),
  ).toBeTruthy();
  expect(change).not.toHaveBeenCalled();
});

it("历史连接状态不重复通知，主动导入后同步真实设置", async () => {
  const configured = vi.fn();
  const change = vi.fn();
  const settings = { ai_key_saved: true } as SettingsStatus;
  vi.mocked(invoke).mockImplementation(async (operation) => {
    if (operation === "school_model_check")
      return { phase: "ready", saved: false } as never;
    return { phase: "connected", saved: true, message: "已连接" } as never;
  });
  vi.mocked(getSettings).mockResolvedValue(settings);
  render(
    <SchoolModelAPI
      guided
      onChange={change}
      onConfigured={configured}
      onOpenBrowser={vi.fn()}
    />,
  );
  await screen.findByText("已连接");
  expect(configured).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
  await waitFor(() => expect(change).toHaveBeenCalledExactlyOnceWith(settings));
  expect(configured).toHaveBeenCalledOnce();
});

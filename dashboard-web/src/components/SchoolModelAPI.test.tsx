import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSettings, invoke } from "@/lib/api";
import { SchoolModelAPI } from "./SchoolModelAPI";

vi.mock("@/lib/api", () => ({ invoke: vi.fn(), getSettings: vi.fn() }));
const row = {
  phase: "idle",
  message: "",
  applied: false,
  has_key: false,
  saved: false,
  active: false,
  text_verified: false,
  records: [],
};
const ready = {
  ...row,
  phase: "ready",
  applied: true,
  has_key: true,
  account_revision: "synthetic-revision",
  settings_revision: 3,
  selected_instance: "10",
  records: [{ entry_id: "10", instance_id: "10" }],
};

describe("学校模型API", () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });

  it("一键获取通过检查再导入，不要求复制密钥", async () => {
    const change = vi.fn();
    let state: Record<string, unknown> = row;
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "school_model_check") {
        state = ready;
        return { ...row, phase: "checking" } as never;
      }
      if (action === "school_model_import") {
        state = {
          ...ready,
          phase: "connected",
          saved: true,
          active: true,
          text_verified: true,
          message: "学校 API 已保存，模型文本调用通过。",
        };
        return { ...ready, phase: "importing" } as never;
      }
      return state as never;
    });
    render(<SchoolModelAPI onChange={change} />);
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await waitFor(
      () =>
        expect(invoke).toHaveBeenCalledWith("school_model_import", {
          account_revision: "synthetic-revision",
          settings_revision: 3,
          instance_id: "10",
          connect_current: true,
        }),
      { timeout: 2500 },
    );
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1), {
      timeout: 2500,
    });
    expect(
      screen.getByText("学校 API 已保存，模型文本调用通过。"),
    ).toBeTruthy();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([name]) => name === "school_model_import"),
    ).toHaveLength(1);
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("登录失效显示官方侧栏入口，不虚报密钥保存", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...row,
      phase: "needs_login",
      message: "需要官方认证",
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await screen.findByRole("button", { name: "登录交我办" });
    expect(screen.getByText("需要官方认证")).toBeTruthy();
    expect(screen.queryByText(/文本调用已通过/)).toBeNull();
  });

  it("尚未申请时展开步骤，不显示记录编号和手动密钥输入", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...row,
      phase: "not_applied",
      message: "尚未申请",
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await screen.findByText("尚未申请");
    expect(
      screen.getByText("还没申请？查看申请指引").closest("details"),
    ).toHaveProperty("open", true);
    expect(screen.getByRole("button", { name: "前往交我办" })).toBeTruthy();
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("button", { name: "刷新申请状态" })).toBeNull();
  });

  it("同步完成的导入也刷新配置，显式请求切换到学校接口", async () => {
    const change = vi.fn();
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "school_model_check") return ready as never;
      if (action === "school_model_import")
        return {
          ...ready,
          phase: "connected",
          saved: true,
          active: true,
          text_verified: true,
        } as never;
      return row as never;
    });
    render(<SchoolModelAPI onChange={change} />);
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
    expect(invoke).toHaveBeenCalledWith(
      "school_model_import",
      expect.objectContaining({ connect_current: true }),
    );
    expect(localStorage.getItem("sjtu.ai.connection-source")).toBe("school");
  });
});
// @vitest-environment jsdom

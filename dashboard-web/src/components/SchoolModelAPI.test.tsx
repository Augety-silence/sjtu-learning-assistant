import {
  act,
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

describe("学校模型连接状态并发回归", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });
  it("旧状态晚到不能中断已经启动的一键连接", async () => {
    vi.useFakeTimers();
    let finishInitial!: (value: unknown) => void;
    let reads = 0;
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_status") {
        reads += 1;
        if (reads === 1)
          return new Promise((resolve) => {
            finishInitial = resolve;
          }) as never;
        return Promise.resolve(ready) as never;
      }
      if (action === "school_model_check")
        return Promise.resolve({
          ...row,
          phase: "checking",
          message: "正在检查",
        }) as never;
      return Promise.resolve({ ...ready, phase: "importing" }) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      finishInitial({ ...row, message: "旧连接状态" });
    });
    expect(screen.queryByText("旧连接状态")).toBeNull();
    expect(
      screen
        .getByRole("button", { name: "正在连接…" })
        .hasAttribute("disabled"),
    ).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(invoke).toHaveBeenCalledWith(
      "school_model_import",
      expect.objectContaining({ connect_current: true }),
    );
  });
  it("慢状态读取有界，超时后仍可恢复自动连接", async () => {
    vi.useFakeTimers();
    let reads = 0;
    let finishStalled!: (value: unknown) => void;
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_status") {
        reads += 1;
        if (reads === 1) return Promise.resolve(row) as never;
        if (reads === 2)
          return new Promise((resolve) => {
            finishStalled = resolve;
          }) as never;
        return Promise.resolve(ready) as never;
      }
      if (action === "school_model_check")
        return Promise.resolve({ ...row, phase: "checking" }) as never;
      return Promise.resolve({ ...ready, phase: "importing" }) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(reads).toBe(2);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(22_000);
    });
    expect(invoke).toHaveBeenCalledWith(
      "school_model_import",
      expect.objectContaining({ connect_current: true }),
    );
    await act(async () => {
      finishStalled(row);
    });
  });
  it("父组件更新回调不重新读取状态，完成后使用最新回调", async () => {
    vi.useFakeTimers();
    const first = vi.fn();
    const latest = vi.fn();
    let finishImport!: (value: unknown) => void;
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve(ready) as never;
      if (action === "school_model_import")
        return new Promise((resolve) => {
          finishImport = resolve;
        }) as never;
      return Promise.resolve(row) as never;
    });
    const { rerender } = render(<SchoolModelAPI onChange={first} />);
    await act(async () => {});
    rerender(<SchoolModelAPI onChange={latest} />);
    await act(async () => {});
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "school_model_status"),
    ).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      finishImport({ ...ready, phase: "connected" });
    });
    expect(first).not.toHaveBeenCalled();
    expect(latest).toHaveBeenCalledTimes(1);
  });
});

describe("学校模型导入在途状态", () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });
  it("同步检查完成后慢导入期间保持按钮禁用，避免重复导入", async () => {
    let finishImport!: (value: unknown) => void;
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve(ready) as never;
      if (action === "school_model_import")
        return new Promise((resolve) => {
          finishImport = resolve;
        }) as never;
      return Promise.resolve(row) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    const button = screen.getByRole("button", { name: "正在连接…" });
    expect(button.hasAttribute("disabled")).toBe(true);
    fireEvent.click(button);
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "school_model_import"),
    ).toHaveLength(1);
    await act(async () => {
      finishImport({ ...ready, phase: "connected" });
    });
  });
});

describe("学校模型轮询释放", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });
  it("两次底层读取卡住时不叠加第三次，关闭后晚到状态不自动导入", async () => {
    vi.useFakeTimers();
    const finishes: Array<(value: unknown) => void> = [];
    let reads = 0;
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve({ ...row, phase: "checking" }) as never;
      if (action === "school_model_status") {
        reads += 1;
        if (reads === 1) return Promise.resolve(row) as never;
        return new Promise((resolve) => {
          finishes.push(resolve);
        }) as never;
      }
      return Promise.resolve(row) as never;
    });
    const { unmount } = render(<SchoolModelAPI onChange={vi.fn()} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(65_000);
    });
    expect(reads).toBe(3);
    unmount();
    await act(async () => {
      for (const finish of finishes) finish(ready);
    });
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "school_model_import"),
    ).toHaveLength(0);
  });
});

describe("学校模型导入响应晚到", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });
  it("已轮询确认连接后，旧导入响应不能恢复importing", async () => {
    vi.useFakeTimers();
    let finishImport!: (value: unknown) => void;
    let connected = false;
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve(ready) as never;
      if (action === "school_model_import") {
        connected = true;
        return new Promise((resolve) => {
          finishImport = resolve;
        }) as never;
      }
      return Promise.resolve(
        connected ? { ...ready, phase: "connected", message: "已连接" } : row,
      ) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByText("已连接")).toBeTruthy();
    await act(async () => {
      finishImport({ ...ready, phase: "importing", message: "旧导入状态" });
    });
    expect(screen.queryByText("旧导入状态")).toBeNull();
    expect(
      screen
        .getByRole("button", { name: "使用致远一号配置" })
        .hasAttribute("disabled"),
    ).toBe(false);
  });
});

describe("学校模型独立轮询完成导入", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
  });

  it("导入桥接不返回但轮询已连接时结束Busy并停止轮询", async () => {
    vi.useFakeTimers();
    let imports = 0;
    let finishImport!: (value: unknown) => void;
    const busy = vi.fn();
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve(ready) as never;
      if (action === "school_model_import") {
        imports += 1;
        return new Promise((resolve) => {
          finishImport = resolve;
        }) as never;
      }
      return Promise.resolve(
        imports ? { ...ready, phase: "connected", message: "已连接" } : row,
      ) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} onBusyChange={busy} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByText("已连接")).toBeTruthy();
    expect(
      screen
        .getByRole("button", { name: "使用致远一号配置" })
        .hasAttribute("disabled"),
    ).toBe(false);
    expect(busy).toHaveBeenLastCalledWith(false);
    const reads = vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "school_model_status").length;
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000);
    });
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "school_model_status"),
    ).toHaveLength(reads);
    await act(async () => {
      finishImport({ ...ready, phase: "importing" });
    });
  });

  it("上一轮导入晚到finally不解除新一轮在途导入", async () => {
    vi.useFakeTimers();
    const finishes: Array<(value: unknown) => void> = [];
    const busy = vi.fn();
    let imports = 0;
    vi.mocked(getSettings).mockResolvedValue({ ai_key_saved: true } as never);
    vi.mocked(invoke).mockImplementation((action) => {
      if (action === "school_model_check")
        return Promise.resolve(ready) as never;
      if (action === "school_model_import") {
        imports += 1;
        return new Promise((resolve) => {
          finishes.push(resolve);
        }) as never;
      }
      return Promise.resolve(
        imports === 1 ? { ...ready, phase: "connected" } : row,
      ) as never;
    });
    render(<SchoolModelAPI onChange={vi.fn()} onBusyChange={busy} />);
    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(
      screen
        .getByRole("button", { name: "使用致远一号配置" })
        .hasAttribute("disabled"),
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "使用致远一号配置" }));
    await act(async () => {});
    expect(imports).toBe(2);
    await act(async () => {
      finishes[0]({ ...ready, phase: "importing" });
    });
    expect(
      screen
        .getByRole("button", { name: "正在连接…" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(busy).toHaveBeenLastCalledWith(true);
    await act(async () => {
      finishes[1]({ ...ready, phase: "connected" });
    });
    expect(
      screen
        .getByRole("button", { name: "使用致远一号配置" })
        .hasAttribute("disabled"),
    ).toBe(false);
  });
});

import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { getSettings, invoke, openExternal } from "@/lib/api";
import { SchoolModelAPI } from "./SchoolModelAPI";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn(),
  getSettings: vi.fn(),
  openExternal: vi.fn(),
}));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    await screen.findByText("需要官方认证");
    const progress = screen.getByRole("button", { name: "查看进度" });
    expect(screen.queryByRole("button", { name: "登录交我办" })).toBeNull();
    expect(screen.queryByText(/文本调用已通过/)).toBeNull();
    vi.mocked(invoke).mockResolvedValueOnce({ site: "portal" } as never);
    fireEvent.click(progress);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "portal",
        profile: "default",
      }),
    );
    await waitFor(() =>
      expect(localStorage.getItem("sjtu.ai.browser-site")).toBe("portal"),
    );
  });

  it("未匹配时保留折叠审批帮助，不显示记录编号和密钥输入", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...row,
      phase: "not_applied",
      message: "尚未申请",
    });
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await screen.findByText(/未匹配到已批准申请/);
    expect(
      screen.getByText("申请与审批说明").closest("details"),
    ).toHaveProperty("open", false);
    expect(screen.getByRole("button", { name: "查看进度" })).toBeTruthy();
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
      screen.getByRole("button", { name: "自动连接" }).hasAttribute("disabled"),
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(screen.getByText("已连接")).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "自动连接" }).hasAttribute("disabled"),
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
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
    await act(async () => {});
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1000);
    });
    expect(
      screen.getByRole("button", { name: "自动连接" }).hasAttribute("disabled"),
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "自动连接" }));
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
      screen.getByRole("button", { name: "自动连接" }).hasAttribute("disabled"),
    ).toBe(false);
  });
});

describe("学校API首次申请引导", () => {
  afterEach(cleanup);
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    window.location.hash = "";
    vi.mocked(invoke).mockResolvedValue(row as never);
  });
  it("首次申请无需先检查就有一键入口和本人填写说明", () => {
    vi.mocked(invoke).mockReturnValue(new Promise(() => {}) as never);
    render(<SchoolModelAPI guided onChange={vi.fn()} />);
    expect(screen.getByRole("button", { name: "打开申请" })).toBeTruthy();
    const help = screen.getByText("申请与审批说明").closest("details");
    expect(help).toHaveProperty("open", true);
    expect(within(help!).getByText(/填写本人联系邮箱与真实用途/)).toBeTruthy();
    expect(within(help!).getByText(/由本人核对并提交/)).toBeTruthy();
    expect(
      within(help!).getByText(
        /提交后等待邮箱发送 API 密钥，收到后点击“自动连接”/,
      ),
    ).toBeTruthy();
    expect(within(help!).queryByText(/审批结果将通过/)).toBeNull();
    expect(screen.getByRole("button", { name: "自动连接" })).toBeTruthy();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "school_model_check"),
    ).toBe(false);
  });
  it("首次申请仅导航精确官方表单并按返回web展开AI右侧", async () => {
    vi.mocked(invoke).mockImplementation(
      async (action) =>
        (action === "campus_web_navigate"
          ? { site: "web", status: "opened" }
          : row) as never,
    );
    const opened = vi.fn();
    window.addEventListener("sjtu-open-ai-browser", opened);
    try {
      render(<SchoolModelAPI onChange={vi.fn()} />);
      fireEvent.click(screen.getByRole("button", { name: "打开申请" }));
      await waitFor(() =>
        expect(invoke).toHaveBeenCalledWith("campus_web_navigate", {
          site: "portal",
          profile: "default",
          action: "url",
          url: "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start",
        }),
      );
      await waitFor(() => expect(opened).toHaveBeenCalledTimes(1));
      expect(localStorage.getItem("sjtu.ai.browser-site")).toBe("web");
      expect(localStorage.getItem("sjtu.ai.browser-open")).toBe("true");
      expect(window.location.hash).toBe("#/ai-chat");
      expect(
        vi
          .mocked(invoke)
          .mock.calls.some(
            ([action]) =>
              action === "school_model_check" ||
              action === "school_model_import" ||
              action === "propose_campus_web_action",
          ),
      ).toBe(false);
    } finally {
      window.removeEventListener("sjtu-open-ai-browser", opened);
    }
  });
  it("首次申请未匹配已办结不会断言用户尚未申请", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...row,
      phase: "not_applied",
      message: "尚未申请",
    } as never);
    render(<SchoolModelAPI onChange={vi.fn()} onManualKey={vi.fn()} />);
    await screen.findByText(/未匹配到已批准申请/);
    expect(screen.queryByText("尚未申请")).toBeNull();
    expect(screen.getByRole("button", { name: "查看进度" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "手动填写" })).toBeTruthy();
  });
  it("首次申请进度只打开交我办，不触发申请或导入", async () => {
    vi.mocked(invoke).mockImplementation(
      async (action) =>
        (action === "campus_web_open" ? { site: "portal" } : row) as never,
    );
    render(<SchoolModelAPI onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "查看进度" }));
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("campus_web_open", {
        site: "portal",
        profile: "default",
      }),
    );
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([action]) =>
            action === "school_model_check" || action === "school_model_import",
        ),
    ).toBe(false);
  });
  it("首次申请关闭后迟到导航不会跳页或展开窗口", async () => {
    let finish!: (value: unknown) => void;
    vi.mocked(invoke).mockImplementation((action) =>
      action === "campus_web_navigate"
        ? (new Promise((yes) => {
            finish = yes;
          }) as never)
        : (Promise.resolve(row) as never),
    );
    const view = render(<SchoolModelAPI onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "打开申请" }));
    await waitFor(() => expect(finish).toBeTruthy());
    view.unmount();
    await act(async () => {
      finish({ site: "web" });
    });
    expect(localStorage.getItem("sjtu.ai.browser-open")).toBeNull();
    expect(window.location.hash).toBe("");
  });
  it("首次申请导航在途阻止重复打开、并发连接和手动切换", async () => {
    let finish!: (value: unknown) => void;
    const manual = vi.fn();
    vi.mocked(invoke).mockImplementation((action) =>
      action === "campus_web_navigate"
        ? (new Promise((yes) => {
            finish = yes;
          }) as never)
        : (Promise.resolve(row) as never),
    );
    render(<SchoolModelAPI onChange={vi.fn()} onManualKey={manual} />);
    const apply = screen.getByRole("button", { name: "打开申请" });
    const connect = screen.getByRole("button", { name: "自动连接" });
    fireEvent.click(apply);
    fireEvent.click(apply);
    fireEvent.click(connect);
    const fallback = screen.getByRole("button", { name: "手动填写" });
    expect(fallback.hasAttribute("disabled")).toBe(true);
    fireEvent.click(fallback);
    expect(manual).not.toHaveBeenCalled();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "campus_web_navigate"),
    ).toHaveLength(1);
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "school_model_check"),
    ).toBe(false);
    await act(async () => {
      finish({ site: "web" });
    });
  });
  it("首次申请内嵌失败后仅由用户选择系统浏览器回退", async () => {
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "campus_web_navigate") throw new Error("内嵌浏览器不可用");
      return row as never;
    });
    vi.mocked(openExternal).mockResolvedValue({ status: "opened" });
    render(<SchoolModelAPI onChange={vi.fn()} onManualKey={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "打开申请" }));
    const external = await screen.findByRole("button", {
      name: "浏览器打开",
    });
    expect(openExternal).not.toHaveBeenCalled();
    fireEvent.click(external);
    await waitFor(() =>
      expect(openExternal).toHaveBeenCalledWith(
        "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start",
      ),
    );
    expect(await screen.findByText(/该浏览器不共享 App 认证/)).toBeTruthy();
    expect(localStorage.getItem("sjtu.ai.browser-open")).toBeNull();
    expect(window.location.hash).toBe("");
    expect(screen.getByRole("button", { name: "手动填写" })).toBeTruthy();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "school_model_import"),
    ).toBe(false);
  });
});

describe("配置内学校官方网页入口", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    window.location.hash = "";
    vi.mocked(invoke).mockResolvedValue(row as never);
  });
  afterEach(cleanup);
  it("有配置宿主时申请和进度交给宿主，保持路由与AI侧栏状态", async () => {
    const open = vi.fn();
    window.location.hash = "/settings";
    render(<SchoolModelAPI onChange={vi.fn()} onOpenBrowser={open} />);
    fireEvent.click(await screen.findByRole("button", { name: "打开申请" }));
    expect(open).toHaveBeenLastCalledWith(
      "portal",
      "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start",
    );
    await waitFor(() =>
      expect(
        (screen.getByRole("button", { name: "查看进度" }) as HTMLButtonElement)
          .disabled,
      ).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "查看进度" }));
    expect(open).toHaveBeenLastCalledWith("portal", undefined);
    expect(open).toHaveBeenCalledTimes(2);
    expect(window.location.hash).toBe("#/settings");
    expect(localStorage.getItem("sjtu.ai.browser-open")).toBeNull();
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(
          ([name]) =>
            name === "campus_web_open" || name === "campus_web_navigate",
        ),
    ).toBe(false);
  });
});

describe("学校模型卡片操作布局", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    vi.mocked(invoke).mockResolvedValue(row as never);
  });
  afterEach(cleanup);

  it("主次操作分组，短按钮保留动作，审批帮助默认折叠", async () => {
    const manual = vi.fn();
    const open = vi.fn();
    render(
      <SchoolModelAPI
        onChange={vi.fn()}
        onManualKey={manual}
        onOpenBrowser={open}
      />,
    );
    await screen.findByText("连接状态待确认。");
    const actions = screen.getByRole("group", { name: "模型操作" });
    const tools = screen.getByRole("group", { name: "其他模型操作" });
    expect(actions.classList.contains("school-model-actions")).toBe(true);
    expect(tools.classList.contains("school-model-tools")).toBe(true);
    expect(
      within(actions)
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual(["打开申请", "自动连接"]);
    expect(
      within(actions)
        .getByRole("button", { name: "打开申请" })
        .classList.contains("v2-button-default"),
    ).toBe(true);
    expect(
      within(actions)
        .getByRole("button", { name: "自动连接" })
        .classList.contains("v2-button-outline"),
    ).toBe(true);
    expect(
      within(tools)
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual(["查看进度", "手动填写"]);
    for (const button of within(tools).getAllByRole("button"))
      expect(button.classList.contains("v2-button-ghost")).toBe(true);
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.queryByText(/一键打开官方申请表/)).toBeNull();
    const help = screen.getByText("申请与审批说明").closest("details");
    expect(help).toHaveProperty("open", false);
    expect(within(help!).getByText(/提交后等待邮箱发送 API 密钥/)).toBeTruthy();
    expect(within(help!).getByText(/校园网或学校 VPN/)).toBeTruthy();
    fireEvent.click(within(tools).getByRole("button", { name: "手动填写" }));
    expect(manual).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["idle", "", "连接状态待确认。"],
    ["not_applied", "尚未申请", "未匹配到已批准申请，请查看进度。"],
    ["key_missing", "", "未取得可用密钥，请查看进度或手动填写。"],
  ])(
    "状态%s保持事实，不把未知或未匹配说成没申请或已连接",
    async (phase, message, expected) => {
      vi.mocked(invoke).mockResolvedValue({ ...row, phase, message } as never);
      render(<SchoolModelAPI onChange={vi.fn()} />);
      await screen.findByText(expected);
      expect(screen.getAllByRole("status")).toHaveLength(1);
      expect(screen.queryByText("尚未申请")).toBeNull();
      expect(
        screen.queryByText(/连接成功|模型已连接|文本调用已通过/),
      ).toBeNull();
    },
  );

  it("已保存但未验证的状态明确，后台原因完整呈现", async () => {
    vi.mocked(invoke).mockResolvedValue({ ...row, saved: true } as never);
    const view = render(<SchoolModelAPI onChange={vi.fn()} />);
    await screen.findByText("密钥已保存，连接未验证。");
    expect(screen.queryByText(/连接成功|文本调用已通过/)).toBeNull();
    view.unmount();
    const reason =
      "已保存的密钥未通过验证：校园网连接中断，请连接校园网或 VPN 后重试。";
    vi.mocked(invoke).mockResolvedValue({
      ...row,
      saved: true,
      message: reason,
    } as never);
    render(<SchoolModelAPI onChange={vi.fn()} />);
    await screen.findByText(reason);
    expect(screen.getAllByRole("status")).toHaveLength(1);
  });
});

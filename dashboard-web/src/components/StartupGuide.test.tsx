// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";
import { StartupGuide, type StartupGuideProps } from "./StartupGuide";

afterEach(cleanup);

function props(overrides: Partial<StartupGuideProps> = {}): StartupGuideProps {
  return {
    canvasKeySaved: null,
    aiKeySaved: null,
    onConfigureCanvas: vi.fn(),
    onConfigureAI: vi.fn(),
    onNavigate: vi.fn(),
    onTryAI: vi.fn(),
    onStepChange: vi.fn(),
    onDismiss: vi.fn(),
    onComplete: vi.fn(),
    ...overrides,
  };
}

describe("StartupGuide", () => {
  it("按顺序前进并可返回上一项，开始阶段允许先用基础课业", () => {
    const callbacks = props();
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
    expect(screen.getByText("1 / 7")).toBeTruthy();
    expect(
      screen.getByRole("heading", { name: "开始你的学习工作区" }),
    ).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "返回" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "下一步" }));
    expect(
      screen.getByRole("heading", { name: "连接 Canvas 课程" }),
    ).toBeTruthy();
    expect(callbacks.onStepChange).toHaveBeenLastCalledWith(2);
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(screen.getByText("1 / 7")).toBeTruthy();
    expect(callbacks.onStepChange).toHaveBeenLastCalledWith(1);
    expect(callbacks.onComplete).not.toHaveBeenCalled();
  });

  it("稍后配置与 Escape 暂时关闭，不把未配置当作完成", () => {
    const callbacks = props({ initialStep: 5 });
    render(<StartupGuide {...callbacks} />);
    fireEvent.click(screen.getByRole("button", { name: "稍后配置" }));
    expect(callbacks.onDismiss).toHaveBeenCalledOnce();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(callbacks.onDismiss).toHaveBeenCalledTimes(2);
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    expect(callbacks.onConfigureAI).not.toHaveBeenCalled();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("课程连接只打开原设置，不推进步骤或启动同步", () => {
    const callbacks = props({ initialStep: 2, canvasKeySaved: true });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText(/Canvas · 凭据已保存/)).toBeTruthy();
    expect(screen.queryByText("Canvas 连接成功")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "连接 Canvas" }));
    expect(callbacks.onConfigureCanvas).toHaveBeenCalledOnce();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    expect(callbacks.onNavigate).not.toHaveBeenCalled();
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
  });

  it("课程资料只按需导航，并展示传入的同步事实", () => {
    const callbacks = props({
      initialStep: 3,
      syncStatus: "正在同步当前学期：4 / 8 门课程",
    });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText("正在同步当前学期：4 / 8 门课程")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "查看课程" }));
    fireEvent.click(screen.getByRole("button", { name: "查看资料" }));
    expect(vi.mocked(callbacks.onNavigate).mock.calls).toEqual([
      ["overview"],
      ["materials"],
    ]);
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    expect(callbacks.onConfigureCanvas).not.toHaveBeenCalled();
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
  });

  it("选择本地资料目录复用设置，不自行写入目录或开关", () => {
    const callbacks = props({ initialStep: 4 });
    render(<StartupGuide {...callbacks} />);
    fireEvent.click(screen.getByRole("button", { name: "选择资料目录" }));
    expect(callbacks.onNavigate).toHaveBeenCalledExactlyOnceWith("settings");
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    expect(callbacks.onConfigureAI).not.toHaveBeenCalled();
    expect(callbacks.onComplete).not.toHaveBeenCalled();
  });

  it("学校模型连接显示保存状态并复用申请回调", () => {
    const callbacks = props({ initialStep: 5, aiKeySaved: true });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText(/AI · 凭据已保存/)).toBeTruthy();
    expect(screen.queryByText(/模型是否可用请在模型设置中验证/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "申请并连接学校模型" }));
    expect(callbacks.onConfigureAI).toHaveBeenCalledOnce();
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it.each([null, false])(
    "AI 凭据为 %s 时保留准确状态，允许跳过试用",
    (aiKeySaved) => {
      const callbacks = props({ initialStep: 6, aiKeySaved });
      render(<StartupGuide {...callbacks} />);
      expect(
        screen.getByText(
          aiKeySaved === null ? "AI · 状态待确认" : "AI · 待配置",
        ),
      ).toBeTruthy();
      const tryButton = screen.getByRole("button", {
        name: "带着这个问题试用 AI",
      });
      expect((tryButton as HTMLButtonElement).disabled).toBe(true);
      fireEvent.click(tryButton);
      expect(callbacks.onTryAI).not.toHaveBeenCalled();
      fireEvent.click(screen.getByRole("button", { name: "下一步" }));
      expect(screen.getByText("7 / 7")).toBeTruthy();
      expect(callbacks.onStepChange).toHaveBeenLastCalledWith(7);
      expect(callbacks.onComplete).not.toHaveBeenCalled();
    },
  );

  it("AI 试用只把具体问题交给草稿回调，不自动配置或标记完成", () => {
    const callbacks = props({ initialStep: 6, aiKeySaved: true });
    render(<StartupGuide {...callbacks} />);
    fireEvent.click(
      screen.getByRole("button", { name: "带着这个问题试用 AI" }),
    );
    expect(callbacks.onTryAI).toHaveBeenCalledExactlyOnceWith(
      "帮我规划本周的复习安排",
    );
    expect(callbacks.onConfigureAI).not.toHaveBeenCalled();
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("AI 状态读取完成后可继续试用，保留当前步骤", () => {
    const callbacks = props({ initialStep: 6, aiKeySaved: null });
    const view = render(<StartupGuide {...callbacks} />);
    expect(
      (
        screen.getByRole("button", {
          name: "带着这个问题试用 AI",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    view.rerender(<StartupGuide {...callbacks} aiKeySaved={true} />);
    expect(screen.getByText("6 / 7")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: "带着这个问题试用 AI" }),
    );
    expect(callbacks.onTryAI).toHaveBeenCalledExactlyOnceWith(
      "帮我规划本周的复习安排",
    );
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("焦点进入当前步骤，Tab 在引导内循环且返回后聚焦新标题", async () => {
    render(<StartupGuide {...props()} />);
    const firstHeading = screen.getByRole("heading", {
      name: "开始你的学习工作区",
    });
    await waitFor(() => expect(document.activeElement).toBe(firstHeading));
    const next = screen.getByRole("button", { name: "下一步" });
    next.focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "稍后配置" }),
    );
    fireEvent.click(next);
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: "连接 Canvas 课程" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "返回" }));
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: "开始你的学习工作区" }),
    );
  });

  it("从保存步骤续接，仅最终完成按钮标记引导完成", () => {
    const callbacks = props({ initialStep: 7 });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText("7 / 7")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "完成并开始使用" }));
    expect(callbacks.onComplete).toHaveBeenCalledOnce();
    expect(callbacks.onDismiss).not.toHaveBeenCalled();
    expect(callbacks.onConfigureCanvas).not.toHaveBeenCalled();
    expect(callbacks.onConfigureAI).not.toHaveBeenCalled();
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
  });
  it("真实配置区与进度同时呈现，关闭配置不推进步骤", () => {
    const callbacks = props({
      initialStep: 2,
      configurationActive: true,
      content: (
        <section aria-label="实际配置">
          <button type="button" onClick={callbacksClose}>
            返回配置
          </button>
        </section>
      ),
    });
    function callbacksClose() {
      callbacks.onConfigureCanvas();
    }
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText("2 / 7")).toBeTruthy();
    expect(screen.getByRole("region", { name: "实际配置" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "连接 Canvas" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "返回配置" }));
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    expect(screen.getByText("2 / 7")).toBeTruthy();
  });
  it("界面内容承载说明，不生成介绍段落或功能列表", () => {
    render(
      <StartupGuide
        {...props()}
        content={<button type="button">实际课程入口</button>}
      />,
    );
    expect(screen.getByRole("button", { name: "实际课程入口" })).toBeTruthy();
    expect(
      document.querySelector(".startup-guide-step p,.startup-guide-step li"),
    ).toBeNull();
  });
  it("原生网页转发到document的Escape先回配置，稍后按钮仍能退出", () => {
    const browserBack = vi.fn();
    const callbacks = props({
      initialStep: 2,
      configurationActive: true,
      content: (
        <section className="campus-browser-screen">
          <button type="button" data-campus-browser-back onClick={browserBack}>
            返回配置
          </button>
        </section>
      ),
    });
    render(<StartupGuide {...callbacks} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(browserBack).toHaveBeenCalledOnce();
    expect(callbacks.onDismiss).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "稍后配置" }));
    expect(callbacks.onDismiss).toHaveBeenCalledOnce();
  });
});

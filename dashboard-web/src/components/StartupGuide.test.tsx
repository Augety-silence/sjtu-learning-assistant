// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";
import type { OnboardingStatus } from "@/lib/onboarding";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";
import { StartupGuide, type StartupGuideProps } from "./StartupGuide";

afterEach(cleanup);
function verification(verified: string[] = []): OnboardingStatus {
  return {
    checks: {
      browser: {
        verified: verified.includes("browser"),
        status: "checked",
        message: "登录检查结果",
      },
      canvas: {
        verified: verified.includes("canvas"),
        status: "checked",
        message: "课程读取结果",
      },
      ai: {
        verified: verified.includes("ai"),
        status: "checked",
        message: "模型检查结果",
      },
    },
    all_required_verified: verified.length === 3,
  };
}
function props(overrides: Partial<StartupGuideProps> = {}): StartupGuideProps {
  return {
    verification: verification(),
    canvasKeySaved: null,
    aiKeySaved: null,
    onVerify: vi.fn(),
    onConfigureCanvas: vi.fn(),
    onConfigureAI: vi.fn(),
    onConfigureSpeech: vi.fn(),
    onNavigate: vi.fn(),
    onTryAI: vi.fn(),
    onStepChange: vi.fn(),
    onDismiss: vi.fn(),
    onComplete: vi.fn(),
    ...overrides,
  };
}
function button(name: string): HTMLButtonElement {
  return screen.getByRole("button", { name }) as HTMLButtonElement;
}

describe("四步实际配置引导", () => {
  it("第一步承载实际工作面，未检查不能跳过登录", () => {
    const callbacks = props({ content: <input aria-label="学校登录工作面" /> });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByRole("dialog", { name: "首次使用引导" })).toBeTruthy();
    expect(screen.getByText("1 / 4")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "登录与网络" })).toBeTruthy();
    expect(screen.getByLabelText("学校登录工作面")).toBeTruthy();
    expect(button("返回").disabled).toBe(true);
    expect(button("下一步").disabled).toBe(true);
    fireEvent.click(button("下一步"));
    fireEvent.click(
      screen.getByRole("button", { name: /^首次读取与连接确认/ }),
    );
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("检查只交给真实检查回调，回执通过后仍停在同一步", () => {
    const callbacks = props();
    const view = render(<StartupGuide {...callbacks} />);
    fireEvent.click(button("检查登录与网络"));
    expect(callbacks.onVerify).toHaveBeenCalledExactlyOnceWith("browser");
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    view.rerender(
      <StartupGuide {...callbacks} verification={verification(["browser"])} />,
    );
    expect(screen.getByText("1 / 4")).toBeTruthy();
    expect(button("下一步").disabled).toBe(false);
    fireEvent.click(button("下一步"));
    expect(
      screen.getByRole("heading", { name: "连接 Canvas 课程" }),
    ).toBeTruthy();
    expect(callbacks.onStepChange).toHaveBeenLastCalledWith(2);
    fireEvent.click(button("返回"));
    expect(callbacks.onStepChange).toHaveBeenLastCalledWith(1);
  });

  it("凭据保存标记和机器状态字符串不代替verified事实", () => {
    const status = verification();
    status.checks.canvas.status = "verified";
    const callbacks = props({
      initialStep: 2,
      canvasKeySaved: true,
      verification: status,
    });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText("凭据已保存，仍需验证连接")).toBeTruthy();
    expect(button("下一步").disabled).toBe(true);
    fireEvent.click(button("读取并验证课程"));
    expect(callbacks.onVerify).toHaveBeenCalledExactlyOnceWith("canvas");
    expect(callbacks.onConfigureCanvas).not.toHaveBeenCalled();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("AI检查成功仍要求前置登录和课程已验证", () => {
    const callbacks = props({
      initialStep: 3,
      aiKeySaved: true,
      verification: verification(["ai"]),
    });
    render(<StartupGuide {...callbacks} />);
    expect(button("下一步").disabled).toBe(true);
    fireEvent.click(button("验证 AI 连接"));
    expect(callbacks.onVerify).toHaveBeenCalledExactlyOnceWith("ai");
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
  });

  it("无验证回执时显示未确认，不提供旧的泛览和语音巡览", () => {
    render(
      <StartupGuide {...props({ initialStep: 3, verification: undefined })} />,
    );
    expect(screen.getByText("状态未确认，请执行检查")).toBeTruthy();
    expect(screen.getByText("配置状态未确认")).toBeTruthy();
    expect(button("下一步").disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "试用 AI" })).toBeNull();
    expect(screen.queryByRole("button", { name: "配置语音" })).toBeNull();
    expect(screen.queryByRole("textbox", { name: "试用问题" })).toBeNull();
  });

  it("检查进行中不重复发请求或推进步骤", () => {
    const callbacks = props({
      checking: "browser",
      verification: verification(["browser"]),
    });
    render(<StartupGuide {...callbacks} />);
    expect(button("检查登录与网络").disabled).toBe(true);
    expect(button("下一步").disabled).toBe(true);
    fireEvent.click(button("检查登录与网络"));
    expect(callbacks.onVerify).not.toHaveBeenCalled();
  });

  it("暂存和Escape退出不标完成，不修改当前步骤", () => {
    const callbacks = props({ initialStep: 3 });
    render(<StartupGuide {...callbacks} />);
    fireEvent.click(button("暂存并退出"));
    fireEvent.keyDown(document, { key: "Escape" });
    expect(callbacks.onDismiss).toHaveBeenCalledTimes(2);
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    expect(screen.getByText("3 / 4")).toBeTruthy();
  });

  it("官方登录或申请的Escape先返回同一步，表单草稿保持", () => {
    const browserBack = vi.fn();
    const callbacks = props({
      initialStep: 2,
      configurationActive: true,
      content: (
        <section className="campus-browser-screen">
          <input aria-label="Canvas 草稿" defaultValue="未保存的输入" />
          <button type="button" data-campus-browser-back onClick={browserBack}>
            返回配置
          </button>
        </section>
      ),
    });
    const view = render(<StartupGuide {...callbacks} />);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(browserBack).toHaveBeenCalledOnce();
    expect(callbacks.onDismiss).not.toHaveBeenCalled();
    view.rerender(
      <StartupGuide
        {...callbacks}
        verification={verification(["browser", "canvas"])}
      />,
    );
    expect(screen.getByLabelText("Canvas 草稿")).toHaveProperty(
      "value",
      "未保存的输入",
    );
    expect(screen.getByText("2 / 4")).toBeTruthy();
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it.each(["browser", "canvas", "ai"])(
    "缺少%s验证时最终完成保持禁用",
    (missing) => {
      const status = verification(
        ["browser", "canvas", "ai"].filter((target) => target !== missing),
      );
      status.all_required_verified = true;
      const callbacks = props({
        initialStep: 4,
        verification: status,
        canvasKeySaved: true,
        aiKeySaved: true,
      });
      render(<StartupGuide {...callbacks} />);
      expect(button("完成配置").disabled).toBe(true);
      fireEvent.click(button("完成配置"));
      expect(callbacks.onComplete).not.toHaveBeenCalled();
    },
  );

  it("三项实际验证通过后仅手动完成才发完成回调", () => {
    const callbacks = props({
      verification: verification(["browser", "canvas", "ai"]),
    });
    render(<StartupGuide {...callbacks} />);
    for (let index = 0; index < 3; index += 1)
      fireEvent.click(button("下一步"));
    expect(screen.getByText("4 / 4")).toBeTruthy();
    expect(screen.getByRole("list", { name: "连接验证结果" })).toBeTruthy();
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    fireEvent.click(button("完成配置"));
    expect(callbacks.onComplete).toHaveBeenCalledOnce();
    expect(callbacks.onTryAI).not.toHaveBeenCalled();
    expect(callbacks.onNavigate).not.toHaveBeenCalled();
  });

  it("最终确认可重新检查各连接，不改变当前步骤", () => {
    const callbacks = props({ initialStep: 4 });
    render(<StartupGuide {...callbacks} />);
    fireEvent.click(button("重新检查登录与网络"));
    fireEvent.click(button("重新检查连接 Canvas 课程"));
    fireEvent.click(button("重新检查配置 AI API"));
    expect(vi.mocked(callbacks.onVerify!).mock.calls).toEqual([
      ["browser"],
      ["canvas"],
      ["ai"],
    ]);
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
  });

  it("已验证步骤可用列表切换，焦点和Tab始终留在工作面", async () => {
    const callbacks = props({
      verification: verification(["browser", "canvas", "ai"]),
    });
    render(<StartupGuide {...callbacks} />);
    await waitFor(() =>
      expect(document.activeElement).toBe(
        screen.getByRole("heading", { name: "登录与网络" }),
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: /^配置 AI API/ }));
    expect(callbacks.onStepChange).toHaveBeenLastCalledWith(3);
    expect(document.activeElement).toBe(
      screen.getByRole("heading", { name: "配置 AI API" }),
    );
    button("下一步").focus();
    fireEvent.keyDown(document, { key: "Tab" });
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: /^登录与网络/ }),
    );
  });

  it("过期的第7步入参不能越过最终验证门禁", () => {
    const callbacks = props({ initialStep: 7 });
    render(<StartupGuide {...callbacks} />);
    expect(screen.getByText("4 / 4")).toBeTruthy();
    expect(button("完成配置").disabled).toBe(true);
  });
});

describe("原生登录和保存过程的动作锁", () => {
  it.each(["actionBusy", "checking"])(
    "%s时所有切步和验证禁用，暂存仍可用",
    (kind) => {
      const callbacks = props({
        initialStep: 2,
        verification: verification(["browser", "canvas", "ai"]),
        ...(kind === "actionBusy"
          ? { actionBusy: true }
          : { checking: "canvas" }),
      });
      render(<StartupGuide {...callbacks} />);
      expect(button("返回").disabled).toBe(true);
      expect(button("下一步").disabled).toBe(true);
      for (const step of document.querySelectorAll<HTMLButtonElement>(
        ".startup-guide-sidebar button",
      )) {
        expect(step.disabled).toBe(true);
        fireEvent.click(step);
      }
      fireEvent.click(button("返回"));
      fireEvent.click(button("下一步"));
      expect(callbacks.onStepChange).not.toHaveBeenCalled();
      expect(button("读取并验证课程").disabled).toBe(true);
      expect(button("暂存并退出").disabled).toBe(false);
      fireEvent.click(button("暂存并退出"));
      expect(callbacks.onDismiss).toHaveBeenCalledOnce();
      expect(callbacks.onComplete).not.toHaveBeenCalled();
    },
  );
  it("已验证的最终步骤在原生工作进行时仍不能完成或重验", () => {
    const callbacks = props({
      initialStep: 4,
      verification: verification(["browser", "canvas", "ai"]),
      actionBusy: true,
    });
    render(<StartupGuide {...callbacks} />);
    expect(button("完成配置").disabled).toBe(true);
    expect(button("重新检查登录与网络").disabled).toBe(true);
    fireEvent.click(button("完成配置"));
    expect(callbacks.onComplete).not.toHaveBeenCalled();
    expect(callbacks.onVerify).not.toHaveBeenCalled();
  });
  it("原生网页返回解锁后保持原步骤，再允许用户手动前进", () => {
    const callbacks = props({
      initialStep: 2,
      verification: verification(["browser", "canvas"]),
      actionBusy: true,
    });
    const view = render(<StartupGuide {...callbacks} />);
    expect(button("下一步").disabled).toBe(true);
    view.rerender(<StartupGuide {...callbacks} actionBusy={false} />);
    expect(screen.getByText("2 / 4")).toBeTruthy();
    expect(button("下一步").disabled).toBe(false);
    expect(callbacks.onStepChange).not.toHaveBeenCalled();
    fireEvent.click(button("下一步"));
    expect(callbacks.onStepChange).toHaveBeenCalledExactlyOnceWith(3);
  });
});

describe("连接检查布局稳定", () => {
  it("检查前后保留表单节点与按钮名称，使用固定的图标占位", () => {
    const callbacks = props({
      initialStep: 3,
      verification: verification(["browser", "canvas", "ai"]),
      content: <input aria-label="未保存草稿" defaultValue="draft" />,
    });
    const view = render(<StartupGuide {...callbacks} />);
    const input = screen.getByLabelText("未保存草稿");
    const check = button("验证 AI 连接");
    view.rerender(<StartupGuide {...callbacks} checking="ai" />);
    expect(button("验证 AI 连接")).toBe(check);
    expect(check.getAttribute("aria-busy")).toBe("true");
    expect(check.disabled).toBe(true);
    expect(check.querySelector(".startup-guide-button-icon")).toBeTruthy();
    expect(screen.getByLabelText("未保存草稿")).toBe(input);
    expect(input).toHaveProperty("value", "draft");
    fireEvent.click(check);
    expect(callbacks.onVerify).not.toHaveBeenCalled();
    view.rerender(<StartupGuide {...callbacks} />);
    expect(button("验证 AI 连接")).toBe(check);
    expect(check.getAttribute("aria-busy")).toBeNull();
    expect(check.disabled).toBe(false);
  });
});

describe("配置内容验证状态布局", () => {
  it("使用配置表单时不插入或移除重复的凭据提示，保留相同表单节点", () => {
    const callbacks = props({
      initialStep: 3,
      aiKeySaved: true,
      verification: verification(["browser", "canvas"]),
    });
    const content = (
      <div data-testid="stable-configuration">
        <input defaultValue="kept-draft" />
      </div>
    );
    const view = render(<StartupGuide {...callbacks} content={content} />);
    const before = screen.getByTestId("stable-configuration");
    expect(document.querySelector(".startup-guide-saved-status")).toBeNull();
    view.rerender(
      <StartupGuide {...callbacks} checking="ai" content={content} />,
    );
    expect(document.querySelector(".startup-guide-saved-status")).toBeNull();
    view.rerender(
      <StartupGuide
        {...callbacks}
        verification={verification(["browser", "canvas", "ai"])}
        content={content}
      />,
    );
    expect(document.querySelector(".startup-guide-saved-status")).toBeNull();
    expect(screen.getByTestId("stable-configuration")).toBe(before);
    expect(before.querySelector("input")?.value).toBe("kept-draft");
  });
});

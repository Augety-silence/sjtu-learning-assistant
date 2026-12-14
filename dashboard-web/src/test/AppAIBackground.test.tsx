// @vitest-environment jsdom
import { MotionConfig } from "motion/react";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "@/App";
import { AI_CHAT_STREAM_EVENT } from "@/lib/api";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

const lifecycle = vi.hoisted(() => ({ mounts: 0, unmounts: 0 }));

vi.mock("@/components/AIChatView", () => ({
  AIChatView: function Workspace(props: {
    visible?: boolean;
    requestedSession?: { sessionId: string; revision: number };
    onActiveSessionChange?: (id: string | null) => void;
    onBack: () => void;
  }) {
    const [draft, setDraft] = useState("");
    const [session, setSession] = useState("session-a");
    useEffect(() => {
      lifecycle.mounts++;
      return () => {
        lifecycle.unmounts++;
      };
    }, []);
    useEffect(() => {
      if (props.requestedSession) setSession(props.requestedSession.sessionId);
    }, [props.requestedSession]);
    useEffect(() => {
      props.onActiveSessionChange?.(props.visible ? session : null);
    }, [props.visible, props.onActiveSessionChange, session]);
    return (
      <div>
        <span>当前会话：{session}</span>
        <textarea
          aria-label="测试草稿"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button onClick={props.onBack}>返回工作台</button>
      </div>
    );
  },
}));
vi.mock("@/components/AppShell", () => ({
  AppShell: ({
    children,
    setView,
  }: {
    children: React.ReactNode;
    setView: (view: string) => void;
  }) => (
    <div>
      <button onClick={() => setView("ai-chat")}>打开AI助手</button>
      {children}
    </div>
  ),
}));
vi.mock("@/components/OverviewView", () => ({
  OverviewView: () => <div>工作台页面</div>,
}));
vi.mock("@/lib/useStartupGuide", () => ({
  useStartupGuide: () => ({
    visible: false,
    progress: { step: 1 },
    onStepChange: () => {},
    dismiss: () => {},
    complete: () => {},
  }),
}));
vi.mock("@/lib/api", async (original) => ({
  ...(await original<typeof import("@/lib/api")>()),
  invoke: vi.fn(async (action: string) => {
    if (action === "capabilities")
      return { courses: { items: [] }, media: {}, update: {}, mcp: {} };
    if (action === "sync_status")
      return { last_synced: null, running: false, modules: [] };
    return {};
  }),
  getSettings: vi.fn(async () => ({
    theme_mode: "light",
    ai_chat_font_size: "standard",
    ai_reply_language: "zh",
  })),
}));

beforeEach(() => {
  localStorage.clear();
  window.location.hash = "/overview";
  lifecycle.mounts = 0;
  lifecycle.unmounts = 0;
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

it("App切到工作台再返回保留同一执行宿主及草稿，不重新构造工作区", async () => {
  render(
    <MotionConfig isStatic>
      <App />
    </MotionConfig>,
  );
  fireEvent.click(await screen.findByText("打开AI助手"));
  const composer = await screen.findByLabelText("测试草稿");
  fireEvent.change(composer, { target: { value: "尚未完成的草稿" } });
  fireEvent.click(screen.getByText("返回工作台"));
  expect(await screen.findByText("工作台页面")).toBeTruthy();
  expect(screen.queryByLabelText("测试草稿")).toBeNull();
  expect(lifecycle.unmounts).toBe(0);
  fireEvent.click(screen.getByText("打开AI助手"));
  expect(await screen.findByLabelText("测试草稿")).toHaveProperty(
    "value",
    "尚未完成的草稿",
  );
  expect(lifecycle.mounts).toBe(1);
});

it("离开AI后收到后台完成通知，返回动作打开对应会话且不发送新任务", async () => {
  render(
    <MotionConfig isStatic>
      <App />
    </MotionConfig>,
  );
  fireEvent.click(await screen.findByText("打开AI助手"));
  await screen.findByLabelText("测试草稿");
  fireEvent.click(screen.getByText("返回工作台"));
  await screen.findByText("工作台页面");
  act(() =>
    window.dispatchEvent(
      new CustomEvent(AI_CHAT_STREAM_EVENT, {
        detail: {
          type: "complete",
          task_id: "task-b",
          session_id: "session-b",
          session_title: "后台任务",
          summary: "课程整理结果已就绪",
        },
      }),
    ),
  );
  expect(await screen.findByText("后台任务：课程整理结果已就绪")).toBeTruthy();
  fireEvent.click(screen.getByText("返回对话"));
  await waitFor(() =>
    expect(screen.getByText("当前会话：session-b")).toBeTruthy(),
  );
  expect(lifecycle.mounts).toBe(1);
});

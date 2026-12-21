// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CompiledKnowledgeBrowser } from "@/components/CompiledKnowledgeBrowser";
import {
  getCourseMarkdownStatus,
  getKnowledgeMCPConfig,
  listCompiledKnowledgeSources,
  openCompiledKnowledge,
  readCompiledKnowledge,
  searchCompiledKnowledge,
} from "@/lib/api";
import type { CompiledKnowledgePage } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn().mockResolvedValue({
    terms: [],
    count: 0,
    complete: false,
    refreshed_at: null,
  }),
  getKnowledgeMCPConfig: vi.fn(),
  getCourseMarkdownStatus: vi.fn(),
  listCompiledKnowledgeSources: vi.fn(),
  openCompiledKnowledge: vi.fn(),
  readCompiledKnowledge: vi.fn(),
  searchCompiledKnowledge: vi.fn(),
}));

const source = {
  id: "automatic-courses",
  name: "自动课件 Markdown",
  kind: "automatic" as const,
  root: "/archive/Knowledge Markdown/Courses",
  count: 87,
};
const document = {
  id: "a".repeat(32),
  source_id: source.id,
  source_name: source.name,
  title: "第一讲.pptx.md",
  relative_path: "数据库/第一讲.pptx.md",
  status: "pending" as const,
  match_offset: 0,
  snippet: "",
};
const page: CompiledKnowledgePage = {
  ...document,
  text: "# 数据库\n\n关系代数",
  citation: "数据库/第一讲.pptx.md",
  section: "第 1 页",
  offset: 0,
  next_offset: null,
  total_chars: 13,
  truncated: false,
};

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(listCompiledKnowledgeSources).mockResolvedValue({
    items: [source],
    count: 87,
    issues: [],
    truncated: false,
  });
  vi.mocked(searchCompiledKnowledge).mockResolvedValue({
    items: [document],
    count: 87,
    next_offset: 20,
    issues: [],
    truncated: false,
  });
  vi.mocked(readCompiledKnowledge).mockResolvedValue(page);
  vi.mocked(openCompiledKnowledge).mockResolvedValue({ status: "opened" });
  vi.mocked(getKnowledgeMCPConfig).mockResolvedValue({
    command: "/Applications/App/Contents/MacOS/App",
    args: ["--knowledge-mcp-stdio"],
    transport: "stdio",
    read_only: true,
    tools: [],
  });
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    status: "disabled",
    enabled: false,
    total: 0,
    text_ready: 0,
    completed: 0,
    pending: 0,
    failed: 0,
    output_root: "/archive",
    daily_limit: 0,
    calls_today: 0,
    issues: [],
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("同步期间刷新当前搜索，新增资料可见且不关闭正文或清除搜索草稿，结束后停止轮询", async () => {
  const view = render(<CompiledKnowledgeBrowser />);
  await screen.findByRole("button", { name: /第一讲\.pptx\.md/ });
  const input = screen.getByRole("searchbox", { name: "搜索知识点" });
  fireEvent.change(input, { target: { value: "关系" } });
  fireEvent.submit(screen.getByRole("search", { name: "知识点搜索" }));
  await screen.findByRole("button", { name: /第一讲\.pptx\.md/ });
  await openFirst();
  await screen.findByText("关系代数");
  fireEvent.change(input, { target: { value: "未提交的新关键词" } });
  const added = { ...document, id: "b".repeat(32), title: "第二讲.pptx.md" };
  vi.mocked(searchCompiledKnowledge).mockResolvedValue({
    items: [document, added],
    count: 2,
    next_offset: null,
    issues: [],
    truncated: false,
  });
  vi.useFakeTimers();
  view.rerender(<CompiledKnowledgeBrowser syncing />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(screen.getByText("第二讲.pptx.md")).toBeTruthy();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByText("关系代数")).toBeTruthy();
  expect((input as HTMLInputElement).value).toBe("未提交的新关键词");
  expect(searchCompiledKnowledge).toHaveBeenLastCalledWith(
    "关系",
    "",
    0,
    "",
    undefined,
    false,
  );
  const before = vi.mocked(searchCompiledKnowledge).mock.calls.length;
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    status: "running",
    enabled: true,
    total: 2,
    completed: 1,
    pending: 1,
    failed: 0,
    output_root: "/archive",
    daily_limit: 0,
    calls_today: 0,
    issues: [],
  });
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
  });
  expect(vi.mocked(searchCompiledKnowledge).mock.calls.length).toBe(before + 1);
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    status: "completed",
    enabled: true,
    total: 2,
    completed: 2,
    pending: 0,
    failed: 0,
    output_root: "/archive",
    daily_limit: 0,
    calls_today: 0,
    issues: [],
  });
  vi.mocked(searchCompiledKnowledge).mockRejectedValueOnce(
    new Error("目录暂时不可读"),
  );
  await act(async () => {
    await vi.advanceTimersByTimeAsync(5000);
  });
  expect(screen.getByText("第二讲.pptx.md")).toBeTruthy();
  expect(screen.getByRole("dialog")).toBeTruthy();
  expect(screen.getByText(/目录暂时不可读，已保留当前目录/)).toBeTruthy();
  view.rerender(<CompiledKnowledgeBrowser syncing={false} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
  const completed = vi.mocked(searchCompiledKnowledge).mock.calls.length;
  await act(async () => {
    await vi.advanceTimersByTimeAsync(20000);
  });
  expect(vi.mocked(searchCompiledKnowledge).mock.calls.length).toBe(completed);
});

it("未生成知识库展示配置入口，读取失败不显示空目录", async () => {
  vi.mocked(listCompiledKnowledgeSources).mockResolvedValue({
    items: [],
    count: 0,
    issues: [],
    truncated: false,
  });
  vi.mocked(searchCompiledKnowledge).mockResolvedValue({
    items: [],
    count: 0,
    issues: [],
    truncated: false,
    next_offset: null,
  });
  const configure = vi.fn();
  render(<CompiledKnowledgeBrowser onConfigure={configure} />);
  await screen.findByText("尚未生成课程知识库");
  fireEvent.click(screen.getByRole("button", { name: "配置知识库生成" }));
  expect(configure).toHaveBeenCalledOnce();
  cleanup();
  vi.mocked(listCompiledKnowledgeSources).mockRejectedValueOnce(
    new Error("知识目录读取失败"),
  );
  render(<CompiledKnowledgeBrowser onConfigure={configure} />);
  await screen.findByText("知识目录读取失败");
  expect(screen.queryByText("尚未生成课程知识库")).toBeNull();
  expect(screen.queryByText("当前目录为空")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await screen.findByText("尚未生成课程知识库");
});

it("资料检索失败明确报错，重试后恢复列表", async () => {
  vi.mocked(searchCompiledKnowledge).mockRejectedValueOnce(
    new Error("资料目录暂时离线"),
  );
  render(<CompiledKnowledgeBrowser />);
  await screen.findByText("资料目录暂时离线");
  expect(screen.queryByText("当前目录为空")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await screen.findByRole("button", { name: /第一讲\.pptx\.md/ });
});

async function openFirst() {
  const list = await screen.findByRole("list", { name: "知识库文件列表" });
  fireEvent.click(
    await within(list).findByRole("button", { name: /第一讲\.pptx\.md/ }),
  );
}
describe("当前知识目录与悬浮阅读", () => {
  it("列表不自动嵌入正文，点击后在浮层阅读，关闭返回目录", async () => {
    render(<CompiledKnowledgeBrowser />);
    await screen.findByRole("button", { name: /第一讲\.pptx\.md/ });
    expect(readCompiledKnowledge).not.toHaveBeenCalled();
    await openFirst();
    expect(await screen.findByText("关系代数")).toBeTruthy();
    const dialog = screen.getByRole("dialog");
    expect(dialog.closest(".v2-knowledge-file-layout")).toBeNull();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭文件预览" }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      screen.getByRole("button", { name: /第一讲\.pptx\.md/ }),
    ).toBeTruthy();
  });
  it("空格预览与鼠标点击使用相同文档", async () => {
    render(<CompiledKnowledgeBrowser />);
    fireEvent.keyDown(
      await screen.findByRole("button", { name: /第一讲\.pptx\.md/ }),
      { key: " " },
    );
    await screen.findByText("关系代数");
    expect(readCompiledKnowledge).toHaveBeenCalledWith(document.id, 0);
  });
  it("显示目录不完整与本地定位失败", async () => {
    vi.mocked(searchCompiledKnowledge).mockResolvedValue({
      items: [document],
      count: 1,
      next_offset: null,
      issues: ["索引部分损坏"],
      truncated: true,
    } as never);
    vi.mocked(openCompiledKnowledge).mockRejectedValue(
      new Error("无法在本地显示"),
    );
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    await screen.findByText("关系代数");
    expect(screen.getByText("索引部分损坏")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "在本地显示" }));
    await screen.findAllByText("无法在本地显示");
  });
  it("正文加载失败保留目录，重试恢复", async () => {
    vi.mocked(readCompiledKnowledge).mockRejectedValueOnce(
      new Error("暂时无法读取"),
    );
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    await screen.findAllByText("暂时无法读取");
    fireEvent.click(
      within(screen.getByRole("dialog")).getByRole("button", { name: "重试" }),
    );
    await screen.findByText("关系代数");
  });
  it("迟到的旧文档正文不能覆盖新文件", async () => {
    const other = {
      ...document,
      id: "b".repeat(32),
      title: "第二讲.md",
      relative_path: "数据库/第二讲.md",
    };
    vi.mocked(searchCompiledKnowledge).mockResolvedValue({
      items: [document, other],
      count: 2,
      next_offset: null,
      issues: [],
      truncated: false,
    });
    let late!: (p: CompiledKnowledgePage) => void;
    vi.mocked(readCompiledKnowledge).mockImplementation((id) =>
      id === document.id
        ? new Promise((resolve) => {
            late = resolve;
          })
        : Promise.resolve({ ...page, ...other, text: "第二讲正文" }),
    );
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    fireEvent.click(screen.getByRole("button", { name: "关闭文件预览" }));
    fireEvent.click(screen.getByRole("button", { name: /第二讲\.md/ }));
    await screen.findByText("第二讲正文");
    await act(async () => {
      late(page);
    });
    expect(screen.queryByText("关系代数")).toBeNull();
  });
  it("关闭文件预览后迟到正文不重新打开浮层", async () => {
    let late!: (p: CompiledKnowledgePage) => void;
    vi.mocked(readCompiledKnowledge).mockImplementation(
      () =>
        new Promise((resolve) => {
          late = resolve;
        }),
    );
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    fireEvent.click(screen.getByRole("button", { name: "关闭文件预览" }));
    await act(async () => {
      late(page);
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("有版本标记的分页自动读取完整正文", async () => {
    vi.mocked(readCompiledKnowledge)
      .mockResolvedValueOnce({
        ...page,
        text: "前段",
        total_chars: 4,
        next_offset: 2,
        content_sha256: "same",
      })
      .mockResolvedValueOnce({
        ...page,
        text: "后段",
        offset: 2,
        total_chars: 4,
        next_offset: null,
        content_sha256: "same",
      });
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    await screen.findByText("前段后段");
    expect(readCompiledKnowledge).toHaveBeenLastCalledWith(document.id, 2);
  });
  it("自动续页遇版本变化不混合正文", async () => {
    vi.mocked(readCompiledKnowledge)
      .mockResolvedValueOnce({
        ...page,
        text: "前段",
        total_chars: 4,
        next_offset: 2,
        content_sha256: "old",
      })
      .mockResolvedValueOnce({
        ...page,
        text: "后段",
        offset: 2,
        total_chars: 4,
        next_offset: null,
        content_sha256: "new",
      });
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    await screen.findAllByText(/版本已变化/);
    expect(screen.queryByText("前段后段")).toBeNull();
  });
  it("后续结果使用已提交关键词，未提交输入不改变检索范围", async () => {
    render(<CompiledKnowledgeBrowser />);
    await screen.findByRole("button", { name: /第一讲/ });
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "关系" },
    });
    fireEvent.click(screen.getByRole("button", { name: "搜索正文" }));
    await waitFor(() =>
      expect(searchCompiledKnowledge).toHaveBeenLastCalledWith(
        "关系",
        "",
        0,
        "",
        undefined,
        false,
      ),
    );
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "索引" },
    });
    fireEvent.click(screen.getByRole("button", { name: "下一组结果" }));
    await waitFor(() =>
      expect(searchCompiledKnowledge).toHaveBeenLastCalledWith(
        "关系",
        "",
        20,
        "",
        undefined,
        false,
      ),
    );
  });
  it("不加载正文中的外部图片、脚本和可执行链接", async () => {
    vi.mocked(readCompiledKnowledge).mockResolvedValue({
      ...page,
      text: "![远程](https://example.com/x.png) [网站](https://example.com) <script>window.bad=1</script>",
    });
    render(<CompiledKnowledgeBrowser />);
    await openFirst();
    const body = await screen.findByLabelText("Markdown 正文预览");
    expect(body.querySelector("img,script,a[href^='http']")).toBeNull();
  });
  it("目录刷新从错误状态恢复", async () => {
    vi.mocked(searchCompiledKnowledge).mockRejectedValueOnce(
      new Error("目录暂不可用"),
    );
    render(<CompiledKnowledgeBrowser />);
    await screen.findByText("目录暂不可用");
    fireEvent.click(screen.getByRole("button", { name: "刷新结果" }));
    await screen.findByRole("button", { name: /第一讲/ });
  });
});
it("首段立即可阅读，慢速后续正文在后台补齐", async () => {
  let complete!: (page: CompiledKnowledgePage) => void;
  vi.mocked(readCompiledKnowledge)
    .mockResolvedValueOnce({
      ...page,
      text: "首段可读",
      total_chars: 8,
      next_offset: 4,
      content_sha256: "same",
    })
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          complete = resolve;
        }),
    );
  render(<CompiledKnowledgeBrowser />);
  await openFirst();
  await screen.findByText("首段可读");
  expect(screen.queryByText("正在读取文件…")).toBeNull();
  await act(async () =>
    complete({
      ...page,
      text: "后续正文",
      offset: 4,
      total_chars: 8,
      next_offset: null,
      content_sha256: "same",
    }),
  );
  await screen.findByText("首段可读后续正文");
});
it("资料目录不显示以库存作为已完成数量的假进度", async () => {
  vi.mocked(getCourseMarkdownStatus).mockResolvedValue({
    status: "running",
    active: false,
    enabled: true,
    total: 102,
    completed: 0,
    pending: 102,
    failed: 0,
    output_root: "/archive",
    daily_limit: 0,
    calls_today: 0,
    issues: [],
  });
  render(<CompiledKnowledgeBrowser />);
  await screen.findByRole("button", { name: /第一讲/ });
  expect(screen.queryByText(/课件处理中/)).toBeNull();
  expect(screen.queryByText(/0\/102/)).toBeNull();
});
it("内部哈希目录显示真实课程名称，路径仍用于准确读取", async () => {
  const hash = "f".repeat(64);
  vi.mocked(searchCompiledKnowledge).mockResolvedValue({
    items: [],
    folders: [{ source_id: source.id, path: hash, name: "数据结构", count: 3 }],
    count: 3,
    next_offset: null,
    issues: [],
    truncated: false,
  });
  render(<CompiledKnowledgeBrowser />);
  const files = await screen.findByRole("list", { name: "知识库文件列表" });
  fireEvent.click(within(files).getByRole("button", { name: /数据结构/ }));
  await waitFor(() =>
    expect(searchCompiledKnowledge).toHaveBeenLastCalledWith(
      "",
      source.id,
      0,
      hash,
      undefined,
      true,
    ),
  );
  const path = screen.getByRole("navigation", { name: "知识库路径" });
  expect(path.textContent).toContain("数据结构");
  expect(path.textContent).not.toContain(hash);
});

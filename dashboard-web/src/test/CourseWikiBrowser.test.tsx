// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { CourseWikiBrowser } from "@/components/CourseWikiBrowser";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import { browseCourseWiki, readCompiledKnowledge } from "@/lib/api";
import type {
  CourseWikiCourse,
  CourseWikiDirectory,
  CourseWikiPage,
} from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";
import { createKnowledgePreview } from "@/ui/product/knowledgePreview";

vi.mock("@/components/CompiledKnowledgeBrowser", () => ({
  CompiledKnowledgeBrowser: () => <section>既有资料目录</section>,
}));
vi.mock("@/lib/api", () => ({
  browseCourseWiki: vi.fn(),
  readCompiledKnowledge: vi.fn(),
}));
const course: CourseWikiCourse = {
  id: "a".repeat(32),
  course: "马克思主义基本原理",
  term: "2026 秋季",
  term_id: "term:30",
  course_id: "1",
  status: "partial",
  page_id: "b".repeat(32),
  topics: [{ id: "c".repeat(32), title: "实践与认识" }],
  document_count: 6,
  compiled_count: 6,
  published_count: 3,
  coverage: "partial",
};
const pending: CourseWikiCourse = {
  ...course,
  id: "e".repeat(32),
  course: "尚未发布课程",
  status: "pending",
  page_id: null,
  topics: [],
  published_count: 0,
};
const directory: CourseWikiDirectory = {
  items: [course, pending],
  count: 2,
  next_offset: null,
  issues: [],
  catalog_complete: true,
  truncated: false,
};
const text = "# 课程概览\n\n已经审校的知识点。";
const page: CourseWikiPage = {
  id: course.page_id as string,
  title: course.course,
  text,
  offset: 0,
  next_offset: null,
  total_chars: Array.from(text).length,
  source_ids: ["source-a"],
  citation: "Wiki/课程/index.md",
  term_id: course.term_id,
  course_id: course.course_id,
  status: "partial",
  truncated: false,
  content_sha256: "1".repeat(64),
};
const mock = vi.mocked(browseCourseWiki);
beforeEach(() => {
  vi.clearAllMocks();
  mock.mockImplementation(
    async (payload) =>
      (payload?.page_id
        ? { ...page, id: payload.page_id }
        : directory) as never,
  );
});
afterEach(cleanup);

it("Wiki未生成可进入配置，目录读取失败不误报为空", async () => {
  mock.mockResolvedValueOnce({ ...directory, items: [], count: 0 });
  const configure = vi.fn();
  render(<CourseWikiBrowser onConfigure={configure} />);
  await screen.findByText("暂无课程 Wiki");
  fireEvent.click(screen.getByRole("button", { name: "配置知识库生成" }));
  expect(configure).toHaveBeenCalledOnce();
  cleanup();
  mock.mockRejectedValueOnce(new Error("Wiki目录暂时离线"));
  render(<CourseWikiBrowser onConfigure={configure} />);
  await screen.findByText("Wiki目录暂时离线");
  expect(screen.queryByText("暂无课程 Wiki")).toBeNull();
});
async function chooseCourse() {
  fireEvent.change(
    await screen.findByRole("combobox", { name: "筛选 Wiki 课程" }),
    { target: { value: course.id } },
  );
}
async function openOverview() {
  await chooseCourse();
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
}
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((yes) => {
    resolve = yes;
  });
  return { promise, resolve };
}
it("默认保留资料页签，并能进入独立课程Wiki目录", async () => {
  mock.mockResolvedValue({ ...directory, items: [], count: 0 });
  render(<KnowledgeCompilerView />);
  expect(
    screen
      .getByRole("tab", { name: "资料 Markdown" })
      .getAttribute("aria-selected"),
  ).toBe("true");
  expect(mock).not.toHaveBeenCalled();
  fireEvent.mouseDown(screen.getByRole("tab", { name: "课程 Wiki" }), {
    button: 0,
    ctrlKey: false,
  });
  expect(await screen.findByText("暂无课程 Wiki")).toBeTruthy();
  fireEvent.mouseDown(screen.getByRole("tab", { name: "资料 Markdown" }), {
    button: 0,
    ctrlKey: false,
  });
  expect(screen.getByText("既有资料目录")).toBeTruthy();
});
it("部分正式发布可展开和阅读，关闭后返回原课程目录", async () => {
  render(<CourseWikiBrowser />);
  await openOverview();
  const dialog = await screen.findByRole("dialog");
  expect(await within(dialog).findByText("已经审校的知识点。")).toBeTruthy();
  expect(dialog.textContent).toContain("部分已发布，当前页面可阅读");
  expect(dialog.textContent).toContain("来源覆盖 3/6");
  fireEvent.click(within(dialog).getByRole("button", { name: "关闭文件预览" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByRole("list", { name: "Wiki 知识点列表" })).toBeTruthy();
});
it("未发布课程可查看状态，但不请求不存在的Wiki正文", async () => {
  render(<CourseWikiBrowser />);
  fireEvent.change(
    await screen.findByRole("combobox", { name: "筛选 Wiki 课程" }),
    { target: { value: pending.id } },
  );
  expect(screen.getByText("尚未发布课程 · 待生成 Wiki")).toBeTruthy();
  expect(
    screen.queryByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  ).toBeNull();
  expect(mock.mock.calls.every((call) => !call[0]?.page_id)).toBe(true);
});
it("搜索发送生产query并反馈空目录", async () => {
  render(<CourseWikiBrowser />);
  await screen.findByRole("list", { name: "Wiki 知识点列表" });
  mock.mockResolvedValue({ ...directory, items: [], count: 0 });
  fireEvent.change(screen.getByRole("searchbox", { name: "搜索 Wiki 课程" }), {
    target: { value: "高数" },
  });
  fireEvent.click(screen.getByRole("button", { name: "搜索 Wiki" }));
  expect(
    await screen.findByText("未找到匹配课程或知识点，请调整关键词。"),
  ).toBeTruthy();
  expect(mock).toHaveBeenLastCalledWith(
    {
      query: "高数",
      offset: 0,
      limit: 20,
      scope: "current_term",
      include_topics: "all",
    },
    expect.any(AbortSignal),
  );
});
it("本学期目录自动读完全部批次并平铺所有知识点", async () => {
  const more = {
    ...course,
    id: "f".repeat(32),
    course: "数据库",
    topics: Array.from({ length: 10 }, (_, i) => ({
      id: `topic-${i}`,
      title: `数据库概念${i}`,
    })),
  };
  mock
    .mockResolvedValueOnce({ ...directory, next_offset: 20 })
    .mockResolvedValueOnce({ ...directory, items: [more], next_offset: null });
  render(<CourseWikiBrowser />);
  await screen.findByRole("button", { name: /数据库概念9/ });
  expect(screen.getAllByRole("listitem")).toHaveLength(11);
  expect(screen.queryByRole("button", { name: /下一组/ })).toBeNull();
  expect(mock).toHaveBeenLastCalledWith(
    {
      query: "",
      offset: 20,
      limit: 20,
      scope: "current_term",
      include_topics: "all",
    },
    expect.any(AbortSignal),
  );
});
it("首批先展示，后续批次失效仍保留已读取知识点", async () => {
  const later = deferred<CourseWikiDirectory>();
  mock
    .mockResolvedValueOnce({ ...directory, next_offset: 20 })
    .mockReturnValueOnce(later.promise);
  render(<CourseWikiBrowser />);
  await screen.findByRole("button", { name: /实践与认识/ });
  await act(async () => later.resolve({ ...directory, next_offset: 20 }));
  await screen.findByText("Wiki 目录分页未前进，已读取的知识点保留。");
  expect(screen.getByRole("button", { name: /实践与认识/ })).toBeTruthy();
});
it("快速搜索取消旧owner，迟到旧目录不覆盖新结果", async () => {
  const old = deferred<CourseWikiDirectory>();
  mock.mockReturnValueOnce(old.promise);
  render(<CourseWikiBrowser />);
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(1));
  const signal = mock.mock.calls[0][1];
  mock.mockResolvedValueOnce({
    ...directory,
    items: [{ ...course, course: "新搜索结果" }],
  });
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "新的" },
  });
  fireEvent.click(screen.getByRole("button", { name: "搜索 Wiki" }));
  await screen.findByRole("button", { name: /新搜索结果/ });
  expect(signal?.aborted).toBe(true);
  await act(async () => old.resolve(directory));
  expect(
    screen.queryByRole("button", { name: /马克思主义基本原理/ }),
  ).toBeNull();
});
it("手动取消目录读取后忽略迟到回执", async () => {
  const late = deferred<CourseWikiDirectory>();
  mock.mockReturnValueOnce(late.promise);
  render(<CourseWikiBrowser />);
  fireEvent.click(await screen.findByRole("button", { name: "取消读取" }));
  await act(async () => late.resolve(directory));
  expect(screen.getByText("已取消目录读取，已有结果保留。")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Wiki 知识点列表" })).toBeNull();
});
it("目录失败可重试，保留实际错误反馈", async () => {
  mock.mockRejectedValueOnce(new Error("目录暂不可读"));
  render(<CourseWikiBrowser />);
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("目录暂不可读");
  fireEvent.click(within(alert).getByRole("button", { name: "重试" }));
  await screen.findByRole("list", { name: "Wiki 知识点列表" });
  expect(screen.queryByText("目录暂不可读")).toBeNull();
});
it("关闭读取中的浮层不接受迟到正文", async () => {
  render(<CourseWikiBrowser />);
  await chooseCourse();
  const late = deferred<CourseWikiPage>();
  mock.mockReturnValueOnce(late.promise as never);
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
  const dialog = screen.getByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "关闭文件预览" }));
  await act(async () => late.resolve(page));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByText("已经审校的知识点。")).toBeNull();
});
it("正文手动取消及重新读取遵循当前owner", async () => {
  render(<CourseWikiBrowser />);
  await chooseCourse();
  const late = deferred<CourseWikiPage>();
  mock.mockReturnValueOnce(late.promise as never);
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
  fireEvent.click(
    within(screen.getByRole("dialog")).getByRole("button", {
      name: "取消读取",
    }),
  );
  await act(async () => late.resolve(page));
  expect(screen.queryByText("已经审校的知识点。")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "重新读取" }));
  expect(await screen.findByText("已经审校的知识点。")).toBeTruthy();
});
it("同一正式版本按生产offset继续读取全文", async () => {
  const first = "# 开头\n\n",
    second = "后续正文。",
    end = Array.from(first).length;
  render(<CourseWikiBrowser />);
  await chooseCourse();
  mock.mockResolvedValueOnce({
    ...page,
    text: first,
    total_chars: end + second.length,
    next_offset: end,
  } as never);
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
  await screen.findByRole("button", { name: "继续阅读" });
  mock.mockResolvedValueOnce({
    ...page,
    text: second,
    offset: end,
    total_chars: end + second.length,
  } as never);
  fireEvent.click(screen.getByRole("button", { name: "继续阅读" }));
  expect(await screen.findByText(second)).toBeTruthy();
  expect(screen.queryByRole("button", { name: "继续阅读" })).toBeNull();
  expect(mock).toHaveBeenLastCalledWith(
    {
      page_id: page.id,
      course_id: course.course_id,
      term_id: course.term_id,
      offset: end,
      max_chars: 12000,
    },
    expect.any(AbortSignal),
  );
});
it("分页版本改变时保留旧正文，重新从头读取可恢复", async () => {
  const first = "# 开头\n\n",
    second = "后续正文。",
    end = Array.from(first).length;
  render(<CourseWikiBrowser />);
  await chooseCourse();
  mock.mockResolvedValueOnce({
    ...page,
    text: first,
    total_chars: end + second.length,
    next_offset: end,
  } as never);
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
  await screen.findByRole("button", { name: "继续阅读" });
  mock.mockResolvedValueOnce({
    ...page,
    text: second,
    offset: end,
    total_chars: end + second.length,
    content_sha256: "2".repeat(64),
  } as never);
  fireEvent.click(screen.getByRole("button", { name: "继续阅读" }));
  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toContain("版本或来源已变化");
  expect(screen.getByRole("heading", { name: "开头" })).toBeTruthy();
  expect(screen.queryByText(second)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "从头阅读" }));
  expect(await screen.findByText("已经审校的知识点。")).toBeTruthy();
});
it("正文读取失败可重试，不离开课程", async () => {
  render(<CourseWikiBrowser />);
  await chooseCourse();
  mock.mockRejectedValueOnce(new Error("正文暂不可读"));
  fireEvent.click(
    screen.getByRole("button", { name: /马克思主义基本原理.*课程概览/ }),
  );
  const alert = await screen.findByRole("alert");
  fireEvent.click(within(alert).getByRole("button", { name: "重试" }));
  expect(await screen.findByText("已经审校的知识点。")).toBeTruthy();
});
it("切回资料页签时取消Wiki的未完成请求", async () => {
  const late = deferred<CourseWikiDirectory>();
  mock.mockReturnValueOnce(late.promise);
  render(<KnowledgeCompilerView />);
  fireEvent.mouseDown(screen.getByRole("tab", { name: "课程 Wiki" }), {
    button: 0,
    ctrlKey: false,
  });
  await waitFor(() => expect(mock).toHaveBeenCalledTimes(1));
  const signal = mock.mock.calls[0][1];
  fireEvent.mouseDown(screen.getByRole("tab", { name: "资料 Markdown" }), {
    button: 0,
    ctrlKey: false,
  });
  expect(signal?.aborted).toBe(true);
  await act(async () => late.resolve(directory));
  expect(screen.getByText("既有资料目录")).toBeTruthy();
});
it("HTML Wiki夹具明确仿真且支持部分发布与正文分页", () => {
  const preview = createKnowledgePreview();
  const listing = preview("compiled_knowledge_wiki", {
    query: "文本",
  }) as CourseWikiDirectory;
  expect(listing.items.length).toBeGreaterThan(0);
  expect(listing.items[0].course).toContain("仿真");
  const partial = listing.items.find((item) => item.status === "partial");
  expect(partial?.published_count).toBeGreaterThan(0);
  const first = preview("compiled_knowledge_wiki", {
    page_id: partial?.page_id,
    max_chars: 10,
  }) as CourseWikiPage;
  const last = preview("compiled_knowledge_wiki", {
    page_id: partial?.page_id,
    offset: first.next_offset,
    max_chars: 12000,
  }) as CourseWikiPage;
  expect(first.text + last.text).toContain("AI 仿真");
  expect(last.next_offset).toBeNull();
});

it("快速切换概念时迟到旧正文不能覆盖新概念", async () => {
  const concepts = [
    { id: "c".repeat(32), title: "概念甲" },
    { id: "d".repeat(32), title: "概念乙" },
  ];
  mock.mockImplementation(
    async (payload) =>
      (payload?.page_id
        ? { ...page, id: payload.page_id, topics: concepts }
        : directory) as never,
  );
  render(<CourseWikiBrowser />);
  await openOverview();
  await screen.findByText("已经审校的知识点。");
  const old = deferred<CourseWikiPage>();
  mock.mockReturnValueOnce(old.promise as never);
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Wiki 概念导航" })).getByRole(
      "button",
      { name: "概念甲" },
    ),
  );
  mock.mockResolvedValueOnce({
    ...page,
    id: concepts[1].id,
    text: "新概念正文",
    total_chars: 5,
    topics: [],
  } as never);
  fireEvent.click(
    within(screen.getByRole("navigation", { name: "Wiki 概念导航" })).getByRole(
      "button",
      { name: "概念乙" },
    ),
  );
  await screen.findByText("新概念正文");
  await act(async () => old.resolve({ ...page, id: concepts[0].id }));
  expect(screen.queryByText("已经审校的知识点。")).toBeNull();
  expect(screen.getByText("新概念正文")).toBeTruthy();
});
it("课程概览保留全部概念导航，短引用直读原文后可返回", async () => {
  const id = "7".repeat(64);
  const allTopics = Array.from({ length: 12 }, (_, i) => ({
    id: `concept-${i}`,
    title: `完整概念${i}`,
  }));
  mock.mockImplementation(
    async (payload) =>
      (payload?.page_id
        ? {
            ...page,
            text: `查证结论 [source:${id}]`,
            total_chars: Array.from(`查证结论 [source:${id}]`).length,
            source_ids: [id],
            topics: allTopics.slice(0, 6),
          }
        : { ...directory, items: [{ ...course, topics: allTopics }] }) as never,
  );
  vi.mocked(readCompiledKnowledge).mockResolvedValue({
    id,
    title: "原始讲义",
    text: "原始查证正文",
    total_chars: 6,
    offset: 0,
    next_offset: null,
    source_id: "automatic",
    source_name: "原文",
    relative_path: "讲义.md",
    citation: "讲义.md",
    section: "正文",
    status: "completed",
    truncated: false,
  });
  render(<CourseWikiBrowser />);
  await openOverview();
  await screen.findByRole("link", { name: "来源 1" });
  expect(
    within(
      screen.getByRole("navigation", { name: "Wiki 概念导航" }),
    ).getAllByRole("button"),
  ).toHaveLength(12);
  fireEvent.click(screen.getByRole("link", { name: "来源 1" }));
  await screen.findByText("原始查证正文");
  expect(readCompiledKnowledge).toHaveBeenCalledWith(id, 0);
  fireEvent.click(screen.getByRole("button", { name: "返回 Wiki" }));
  await screen.findByRole("link", { name: "来源 1" });
  expect(screen.queryByText("原始查证正文")).toBeNull();
});

it("类型筛选和紧凑视图只更新本地显示，切换课程重置类型", async () => {
  const topics = [
    ...course.topics,
    { id: "theory", title: "概率公式" },
    { id: "method", title: "预测模型" },
  ];
  mock.mockResolvedValueOnce({
    ...directory,
    items: [{ ...course, topics }, pending],
  });
  render(<CourseWikiBrowser />);
  const list = await screen.findByRole("list", { name: "Wiki 知识点列表" });
  expect(within(list).getAllByRole("listitem")).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "理论 1" }));
  fireEvent.click(screen.getByRole("button", { name: "紧凑列表" }));
  expect(list.dataset.compact).toBe("true");
  expect(within(list).getAllByRole("listitem")).toHaveLength(1);
  expect(within(list).getByText("概率公式")).toBeTruthy();
  await chooseCourse();
  expect(within(list).getAllByRole("listitem")).toHaveLength(3);
  expect(mock).toHaveBeenCalledTimes(1);
});

it("搜索时将别名命中置顶，保留课程内其他概念，清除后恢复目录", async () => {
  const topics = [
    { id: "aa", title: "案例" },
    { id: "bb", title: "选择运算", aliases: ["WHERE"] },
  ];
  mock
    .mockResolvedValueOnce(directory)
    .mockResolvedValueOnce({ ...directory, items: [{ ...course, topics }] });
  render(<CourseWikiBrowser />);
  await screen.findByText("实践与认识");
  fireEvent.change(screen.getByRole("searchbox"), {
    target: { value: "where" },
  });
  fireEvent.click(screen.getByRole("button", { name: "搜索 Wiki" }));
  await screen.findByText("匹配");
  const items = screen.getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0].textContent).toContain("选择运算");
  fireEvent.click(screen.getByRole("button", { name: "清空搜索" }));
  await screen.findByText("实践与认识");
  expect(mock.mock.calls.at(-1)?.[0]?.query).toBe("");
});

it("从知识点直接进入后，导航标识当前页并可返回课程概览", async () => {
  render(<CourseWikiBrowser />);
  fireEvent.click(await screen.findByRole("button", { name: /实践与认识/ }));
  const dialog = await screen.findByRole("dialog");
  const nav = within(dialog).getByRole("navigation", { name: "Wiki 概念导航" });
  expect(
    within(nav)
      .getByRole("button", { name: "实践与认识" })
      .getAttribute("aria-current"),
  ).toBe("page");
  fireEvent.click(within(dialog).getByRole("button", { name: "课程概览" }));
  await within(dialog).findByText("已经审校的知识点。");
  expect(mock.mock.calls.at(-1)?.[0]?.page_id).toBe(course.page_id);
});

it("区分来源已变化与首次待生成，旧版本没有阅读入口", async () => {
  mock.mockResolvedValueOnce({
    ...directory,
    items: [{ ...pending, fallback_reason: "wiki_stale" }],
  });
  render(<CourseWikiBrowser />);
  await screen.findByText("尚未发布课程 · 资料已更新，待重新生成");
  expect(screen.queryByRole("button", { name: /课程概览/ })).toBeNull();
  expect(mock).toHaveBeenCalledTimes(1);
});

it("云端恢复后已发布来源数高于本地目录文档数时进度条截断为 100% 且文案合理", async () => {
  mock.mockResolvedValueOnce({
    ...directory,
    items: [
      {
        ...course,
        status: "partial",
        document_count: 17,
        published_count: 53,
      },
    ],
  });
  const { container } = render(<CourseWikiBrowser />);
  const btn = await screen.findByRole("button", {
    name: /马克思主义基本原理 课程概览.*来源覆盖 53 份/,
  });
  expect(btn.textContent).toContain("来源 53 份");
  expect(btn.textContent).not.toContain("53/17");
  const meterFill = container.querySelector(
    ".wiki-meter > span",
  ) as HTMLElement | null;
  expect(meterFill?.style.width).toBe("100%");
});

it("选中课程后立即展示课程基础信息，并可打开完整课程档案页", async () => {
  const courseWithProfile: CourseWikiCourse = {
    ...course,
    course: "市场调研分析",
    profile_ref: "profile",
    profile: {
      contacts: [
        {
          role: "instructor",
          name: "史正煜",
          emails: ["zyshi05@sjtu.edu.cn"],
        },
        {
          role: "ta",
          name: "任雯琦",
          emails: ["28461937yddbnj@sjtu.edu.cn"],
        },
      ],
      classrooms: ["上院508"],
      schedule_and_location: ["周五 6-8节 上院508"],
      grading: ["个人评估 50%；小组项目 50%"],
      rules: [
        {
          category: "communication",
          category_label: "课程平台与沟通渠道",
          summary: "微信群入群密码：2026",
        },
      ],
    },
  };
  mock.mockImplementation(async (payload) => {
    if (payload?.page_id === "profile") {
      const profileText =
        "# 市场调研分析 · 课程基础信息\n\nzyshi05@sjtu.edu.cn";
      return {
        ...page,
        id: "profile",
        title: "市场调研分析 · 课程基础信息",
        text: profileText,
        total_chars: Array.from(profileText).length,
        status: "completed",
      } as never;
    }
    return (
      payload?.page_id
        ? { ...page, id: payload.page_id }
        : { ...directory, items: [courseWithProfile] }
    ) as never;
  });

  render(<CourseWikiBrowser />);
  fireEvent.change(
    await screen.findByRole("combobox", { name: "筛选 Wiki 课程" }),
    {
      target: { value: courseWithProfile.id },
    },
  );
  const profileSection = await screen.findByRole("region", {
    name: "课程基础信息",
  });
  expect(profileSection.textContent).toContain("zyshi05@sjtu.edu.cn");
  expect(profileSection.textContent).toContain("个人评估 50%；小组项目 50%");
  fireEvent.click(
    within(profileSection).getByRole("button", { name: "查看完整档案" }),
  );
  const dialog = await screen.findByRole("dialog");
  await within(dialog).findByText(/zyshi05@sjtu\.edu\.cn/);
  expect(mock.mock.calls.at(-1)?.[0]?.page_id).toBe("profile");
});

it("未关联学期和课程 ID 的孤立 Wiki 分组不显示无效的课程基础信息按钮", async () => {
  const unlinkedCourse: CourseWikiCourse = {
    ...course,
    id: "orphan-group",
    term_id: "",
    course_id: "",
    profile_ref: undefined,
    profile: undefined,
  };
  mock.mockImplementation(async (payload) => {
    return (
      payload?.page_id
        ? {
            ...page,
            id: payload.page_id,
            term_id: "",
            course_id: "",
          }
        : { ...directory, items: [unlinkedCourse] }
    ) as never;
  });

  render(<CourseWikiBrowser />);
  fireEvent.click(await screen.findByRole("button", { name: /实践与认识/ }));
  const dialog = await screen.findByRole("dialog");
  expect(
    within(dialog).queryByRole("button", { name: "课程基础信息" }),
  ).toBeNull();
});

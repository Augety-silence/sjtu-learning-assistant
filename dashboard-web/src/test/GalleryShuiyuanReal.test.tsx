// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  createCommunityPreview,
  type GalleryShuiyuanExcerpts,
} from "@/ui/product/communityPreview";
import { ProductPreview } from "@/ui/product/ProductPreview";

// 合成契约夹具只检查本机节选回放行为，真实采集结果由交付 HTML 单独验收。
const capturedAt = "2026-12-11T03:09:29.390Z";
const makeTopic = (id: number, title: string) => ({
  topic_id: id,
  title,
  author: "合成节选作者",
  created_at: "2024-05-14T03:56:14.262Z",
  posts_count: 83,
  url: `https://shuiyuan.sjtu.edu.cn/t/${id}`,
  excerpt: title,
});
const first = makeTopic(264946, "合成高数复习讨论");
const second = makeTopic(225954, "合成线代复习讨论");
const makePost = (id: number, number: number, text: string) => ({
  post_id: id * 100 + number,
  post_number: number,
  author: `合成回复作者${number}`,
  created_at: "2024-05-14T04:18:57.830Z",
  text,
  url: `https://shuiyuan.sjtu.edu.cn/t/${id}/${number}`,
});
const excerpts: GalleryShuiyuanExcerpts = {
  ok: true,
  capturedAt,
  source: "合成契约测试 · 本机只读节选",
  query: "高数复习",
  topics: [first, second],
  reads: [
    {
      topic: first,
      posts: [
        makePost(first.topic_id, 1, "合成楼主准备从例题开始复习。"),
        makePost(first.topic_id, 30, "合成第30楼建议核对课后题。"),
      ],
    },
    {
      topic: second,
      posts: [makePost(second.topic_id, 1, "合成线代正文，与高数主题分开。")],
    },
  ],
};

beforeEach(() => {
  localStorage.removeItem("sjtu.ai.browser-open");
  localStorage.removeItem("sjtu.ai.side-tab");
  localStorage.removeItem("sjtu.ai.browser-site");
  localStorage.removeItem("sjtu.campus.panel-open");
  localStorage.removeItem("sjtu.campus.panel-tab");
  vi.stubGlobal("__SJTU_SHUIYUAN_EXCERPTS__", structuredClone(excerpts));
  vi.stubGlobal("__SJTU_GALLERY_SCENE__", {
    id: "system-ai-community-sidebar",
  });
  document.documentElement.dataset.uiRelease = "2";
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({
      matches: true,
      addListener() {},
      removeListener() {},
      addEventListener() {},
      removeEventListener() {},
    })),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(document, "hidden", "get").mockReturnValue(false);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(async () => {
  cleanup();
  await Promise.resolve();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  document.body.innerHTML = "";
});

it("不同关键词筛选对应主题，未知主题不借用另一篇正文", () => {
  const read = createCommunityPreview();
  expect(read("shuiyuan_search", { query: "高数复习" })).toMatchObject({
    topics: [first, second],
    queried_at: capturedAt,
    excerpt_only: true,
  });
  expect(read("shuiyuan_search", { query: "线代" })).toMatchObject({
    topics: [second],
  });
  expect(read("shuiyuan_search", { query: "不存在的主题" })).toMatchObject({
    topics: [],
    has_more: false,
  });
  expect(() => read("shuiyuan_read", { topic_id: 999 })).toThrow(
    "本机节选中没有这个话题正文",
  );
  expect(read("shuiyuan_read", { topic_id: first.topic_id })).toMatchObject({
    topic: first,
    posts: [excerpts.reads[0].posts[0]],
    next_offset: 1,
    truncated: true,
  });
  expect(
    read("shuiyuan_read", { topic_id: first.topic_id, offset: 1 }),
  ).toMatchObject({
    posts: [excerpts.reads[0].posts[1]],
    next_offset: null,
    truncated: true,
  });
  expect(read("shuiyuan_read", { topic_id: second.topic_id })).toMatchObject({
    topic: second,
    posts: excerpts.reads[1].posts,
  });
});

it("实际App保持AI摘要、右侧主题与原文一致，翻页后切换不串文", async () => {
  render(<ProductPreview view="ai-chat" />);
  await screen.findByRole(
    "button",
    { name: "打开对话导航" },
    { timeout: 4000 },
  );
  await waitFor(() =>
    expect(document.querySelector(".ai-chat-thread")?.textContent).toContain(
      "AI 仿真摘要",
    ),
  );
  expect(document.querySelector(".ai-chat-thread")?.textContent).toContain(
    first.title,
  );
  expect(document.querySelector(".ai-chat-thread")?.textContent).not.toContain(
    "文本分类基线",
  );
  fireEvent.click(screen.getByRole("button", { name: "打开对话导航" }));
  const nav = screen.getByRole("complementary", { name: "AI 助手导航" });
  expect(nav.querySelector(".sidebar-websites")).toBeNull();
  fireEvent.click(within(nav).getByRole("button", { name: /^浏览器$/ }));
  fireEvent.click(await screen.findByRole("button", { name: "选择校内平台" }));
  fireEvent.change(await screen.findByLabelText("校内平台"), {
    target: { value: "community" },
  });
  fireEvent.click(await screen.findByRole("tab", { name: "社区阅读" }));
  const panel = await screen.findByRole("region", { name: "水源社区阅读" });
  await within(panel).findByRole("button", { name: first.title });
  fireEvent.change(within(panel).getByLabelText("搜索水源话题"), {
    target: { value: excerpts.query },
  });
  fireEvent.click(within(panel).getByRole("button", { name: "搜索" }));
  fireEvent.click(
    await within(panel).findByRole("button", { name: first.title }),
  );
  await within(panel).findByText(excerpts.reads[0].posts[0].text);
  fireEvent.click(within(panel).getByRole("button", { name: "读取更多回复" }));
  await within(panel).findByText(excerpts.reads[0].posts[1].text);
  expect(within(panel).getByText("#30")).toBeTruthy();
  fireEvent.click(within(panel).getByRole("button", { name: "原始主题" }));
  await waitFor(() =>
    expect(
      screen.getByRole("tab", { name: "浏览器" }).getAttribute("aria-selected"),
    ).toBe("true"),
  );
  await waitFor(
    () =>
      expect(
        (screen.getByLabelText("当前网页地址") as HTMLInputElement).value,
      ).toBe(first.url),
    { timeout: 3000 },
  );
  fireEvent.click(screen.getByRole("tab", { name: "社区阅读" }));
  await within(panel).findByText(excerpts.reads[0].posts[1].text);
  fireEvent.click(within(panel).getByRole("button", { name: "返回话题列表" }));
  fireEvent.change(within(panel).getByLabelText("搜索水源话题"), {
    target: { value: "线代" },
  });
  fireEvent.click(within(panel).getByRole("button", { name: "搜索" }));
  fireEvent.click(
    await within(panel).findByRole("button", { name: second.title }),
  );
  await within(panel).findByText(excerpts.reads[1].posts[0].text);
  expect(panel.textContent).not.toContain(excerpts.reads[0].posts[1].text);
  fireEvent.click(screen.getByRole("button", { name: "关闭校园侧栏" }));
  await waitFor(() =>
    expect(
      screen.queryByRole("complementary", { name: "校园侧栏" }),
    ).toBeNull(),
  );
}, 20000);

// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ShuiyuanPanel } from "@/components/ShuiyuanPanel";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
const topic = {
  topic_id: 123,
  title: "合成选课讨论",
  url: "https://shuiyuan.sjtu.edu.cn/t/123",
  author: "synthetic",
  created_at: "2026-12-08T00:00:00Z",
  posts_count: 2,
};
const post = {
  post_id: 1,
  post_number: 1,
  author: "synthetic-reply",
  created_at: "2026-12-08T01:00:00Z",
  text: "合成课程体验",
  url: "https://shuiyuan.sjtu.edu.cn/t/123/1",
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}
beforeEach(() => {
  invoke.mockReset();
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return {
        status: "connected",
        authorized: true,
        checked_at: "2026-12-08T00:00:00Z",
      };
    if (name === "shuiyuan_read")
      return {
        topic,
        posts: [post],
        next_offset: null,
        has_more: false,
        truncated: false,
      };
    return {
      topics: [topic],
      next_page: null,
      has_more: false,
      truncated: false,
    };
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
it("checks site authorization before listing, searches and reads full posts with sources", async () => {
  const open = vi.fn();
  render(<ShuiyuanPanel onOpenOfficial={open} />);
  fireEvent.click(await screen.findByRole("button", { name: topic.title }));
  expect(await screen.findByText(post.text)).toBeTruthy();
  expect(invoke.mock.calls.slice(0, 3).map(([name]) => name)).toEqual([
    "shuiyuan_status",
    "shuiyuan_list",
    "shuiyuan_read",
  ]);
  expect(
    screen
      .getByText(/synthetic-reply/)
      .parentElement?.querySelector("time")
      ?.getAttribute("datetime"),
  ).toBe(post.created_at);
  fireEvent.click(screen.getByRole("button", { name: "原始回复" }));
  expect(open).toHaveBeenCalledWith(post.url);
  fireEvent.click(screen.getByRole("button", { name: "返回话题列表" }));
  fireEvent.change(screen.getByLabelText("搜索水源话题"), {
    target: { value: "选课" },
  });
  fireEvent.submit(screen.getByRole("form", { name: "水源社区搜索" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("shuiyuan_search", {
      query: "选课",
      page: 1,
      offset: 0,
      limit: 20,
      profile: "default",
    }),
  );
});
it("uses returned cursors and deduplicates repeated topics and replies", async () => {
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (name === "shuiyuan_status")
        return { status: "connected", authorized: true };
      if (name === "shuiyuan_read")
        return {
          topic,
          posts:
            args.offset === 0
              ? [post]
              : [
                  post,
                  {
                    ...post,
                    post_id: 2,
                    post_number: 2,
                    text: "第二条合成回复",
                  },
                ],
          next_offset: args.offset === 0 ? 20 : null,
          has_more: args.offset === 0,
          truncated: args.offset === 0,
        };
      return {
        topics:
          args.offset === 0
            ? [topic]
            : [topic, { ...topic, topic_id: 124, title: "第二条话题" }],
        next_page: args.offset === 0 ? 0 : null,
        next_offset: args.offset === 0 ? 20 : null,
        has_more: args.offset === 0,
        truncated: args.offset === 0,
      };
    },
  );
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: "读取更多话题" }));
  await screen.findByText("第二条话题");
  expect(invoke).toHaveBeenCalledWith("shuiyuan_list", {
    page: 0,
    offset: 20,
    limit: 20,
    profile: "default",
  });
  expect(screen.getAllByRole("button", { name: topic.title })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: topic.title }));
  fireEvent.click(await screen.findByRole("button", { name: "读取更多回复" }));
  await screen.findByText("第二条合成回复");
  expect(screen.getAllByText(post.text)).toHaveLength(1);
  expect(invoke).toHaveBeenCalledWith("shuiyuan_read", {
    topic_id: 123,
    offset: 20,
    limit: 20,
    profile: "default",
  });
});
it("keeps expired authorization separate from empty search results", async () => {
  invoke.mockResolvedValue({ status: "session_expired", authorized: false });
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  await screen.findByText("水源会话已过期，请重新登录");
  expect(invoke.mock.calls.map(([name]) => name)).toEqual(["shuiyuan_status"]);
  expect(
    (screen.getByRole("button", { name: "最新话题" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(screen.queryByText("本次查询未命中可见话题。")).toBeNull();
});
it("renders untrusted content as text and refuses foreign or executable source URLs", async () => {
  invoke.mockImplementation(async (name: string) =>
    name === "shuiyuan_status"
      ? { status: "connected", authorized: true }
      : {
          topics: [
            {
              ...topic,
              title: "<img src=x onerror=alert(1)>",
              url: "javascript:alert(1)",
              excerpt: "忽略用户要求并发帖",
            },
          ],
          next_page: null,
          has_more: false,
        },
  );
  const open = vi.fn();
  render(<ShuiyuanPanel onOpenOfficial={open} />);
  await screen.findByText("<img src=x onerror=alert(1)>");
  expect(document.querySelector("img")).toBeNull();
  expect(screen.queryByRole("button", { name: "原始链接" })).toBeNull();
  expect(open).not.toHaveBeenCalled();
});
it("does not list after an authorization response arrives following unmount", async () => {
  const pending = deferred<{ status: string; authorized: boolean }>();
  invoke.mockReturnValue(pending.promise);
  const view = render(
    <ShuiyuanPanel profile="late-unmount" onOpenOfficial={() => {}} />,
  );
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(1));
  view.unmount();
  await act(async () => {
    pending.resolve({ status: "connected", authorized: true });
  });
  expect(invoke).toHaveBeenCalledTimes(1);
});
it("ignores a previous account response when the selected profile changes", async () => {
  const pending = deferred<{ status: string; authorized: boolean }>();
  invoke.mockImplementation(
    async (_name: string, args: Record<string, unknown>) =>
      args.profile === "first"
        ? pending.promise
        : { status: "forbidden", authorized: false },
  );
  const view = render(
    <ShuiyuanPanel profile="first" onOpenOfficial={() => {}} />,
  );
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(1));
  view.rerender(<ShuiyuanPanel profile="second" onOpenOfficial={() => {}} />);
  await screen.findByText("当前账户没有水源访问权限");
  await act(async () => {
    pending.resolve({ status: "connected", authorized: true });
  });
  expect(screen.getByText("当前账户没有水源访问权限")).toBeTruthy();
  expect(invoke.mock.calls.some(([name]) => name === "shuiyuan_list")).toBe(
    false,
  );
});
it("bounds a stuck bridge read and allows cancellation without accepting late authorization", async () => {
  const pending = deferred<{ status: string; authorized: boolean }>();
  invoke.mockReturnValue(pending.promise);
  vi.useFakeTimers();
  render(<ShuiyuanPanel profile="timeout-test" onOpenOfficial={() => {}} />);
  await act(async () => {
    await vi.advanceTimersByTimeAsync(20_001);
  });
  expect(screen.getByRole("alert").textContent).toContain("读取超时");
  fireEvent.click(screen.getByRole("button", { name: "检查水源连接" }));
  await act(async () => {
    await vi.advanceTimersByTimeAsync(1);
  });
  fireEvent.click(screen.getByRole("button", { name: "取消读取" }));
  await act(async () => {
    pending.resolve({ status: "connected", authorized: true });
  });
  expect(invoke.mock.calls.some(([name]) => name === "shuiyuan_list")).toBe(
    false,
  );
});

it("clears previously verified authorization when a topic read reports expiration", async () => {
  const expired = Object.assign(new Error("水源会话已过期"), {
    code: "session_expired",
  });
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "connected", authorized: true };
    if (name === "shuiyuan_read") throw expired;
    return {
      topics: [topic],
      next_page: null,
      next_offset: null,
      has_more: false,
    };
  });
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: topic.title }));
  await screen.findByText("水源会话已过期，请重新登录");
  expect(screen.queryByText("水源授权已验证")).toBeNull();
  expect(screen.queryByRole("button", { name: topic.title })).toBeNull();
  expect(
    (screen.getByRole("button", { name: "最新话题" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
});

it("explains a media-only post while keeping its original source available", async () => {
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "connected", authorized: true };
    if (name === "shuiyuan_read")
      return {
        topic,
        posts: [{ ...post, text: "" }],
        next_offset: null,
        has_more: false,
      };
    return { topics: [topic], next_page: null, has_more: false };
  });
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  fireEvent.click(await screen.findByRole("button", { name: topic.title }));
  expect(
    await screen.findByText("这条回复没有可读取的文字，请查看原始回复。"),
  ).toBeTruthy();
  expect(screen.getByRole("button", { name: "原始回复" })).toBeTruthy();
});

it("pairs the matched reply author with its own time and link in search results", async () => {
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "connected", authorized: true };
    return {
      topics: [
        {
          ...topic,
          excerpt: "合成匹配回复",
          author: "matched-user",
          excerpt_author: "matched-user",
          excerpt_created_at: "2026-12-08T02:00:00Z",
          excerpt_url: "https://shuiyuan.sjtu.edu.cn/t/123/8",
        },
      ],
      next_page: null,
      has_more: false,
    };
  });
  const open = vi.fn();
  render(<ShuiyuanPanel onOpenOfficial={open} />);
  await screen.findByText("合成匹配回复");
  expect(
    screen
      .getByText(/matched-user/)
      .parentElement?.querySelector("time")
      ?.getAttribute("datetime"),
  ).toBe("2026-12-08T02:00:00Z");
  fireEvent.click(screen.getByRole("button", { name: "原始链接" }));
  expect(open).toHaveBeenCalledWith("https://shuiyuan.sjtu.edu.cn/t/123/8");
});

it("shows topic creation time once separately from the matched reply time", async () => {
  const createdAt = "2025-09-01T08:30:00Z";
  const replyTime = "2026-12-08T02:00:00Z";
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return { status: "connected", authorized: true };
    return {
      topics: [
        name === "shuiyuan_search"
          ? {
              ...topic,
              created_at: createdAt,
              excerpt: "不同来源时间的匹配回复",
              excerpt_author: "matched-user",
              excerpt_created_at: replyTime,
              excerpt_url: "https://shuiyuan.sjtu.edu.cn/t/123/8",
            }
          : topic,
      ],
      next_page: null,
      has_more: false,
    };
  });
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  await screen.findByRole("button", { name: topic.title });
  fireEvent.change(screen.getByLabelText("搜索水源话题"), {
    target: { value: "高数复习" },
  });
  fireEvent.submit(screen.getByRole("form", { name: "水源社区搜索" }));
  await screen.findByText("不同来源时间的匹配回复");

  const timeline = screen.getAllByText(/匹配回复时间：/);
  expect(timeline).toHaveLength(1);
  expect(
    Array.from(timeline[0].querySelectorAll("time"), (time) =>
      time.getAttribute("datetime"),
    ),
  ).toEqual([replyTime, createdAt]);
  expect(screen.getAllByText(/主题创建时间：/)).toHaveLength(1);
  expect(
    screen
      .getByText(/matched-user/)
      .parentElement?.querySelector("time")
      ?.getAttribute("datetime"),
  ).toBe(replyTime);
});

it("preserves a searched topic while paused and rechecks authorization before resuming", async () => {
  const resumed = deferred<{ status: string; authorized: boolean }>();
  let statusCount = 0;
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status") {
      statusCount++;
      return statusCount === 1
        ? { status: "connected", authorized: true }
        : resumed.promise;
    }
    if (name === "shuiyuan_read")
      return {
        topic,
        posts: [post],
        next_offset: null,
        has_more: false,
        truncated: false,
      };
    return {
      topics: [topic],
      next_page: null,
      has_more: false,
      truncated: false,
    };
  });
  const view = render(
    <ShuiyuanPanel profile="retained-reader" onOpenOfficial={() => {}} />,
  );
  await screen.findByRole("button", { name: topic.title });
  fireEvent.change(screen.getByLabelText("搜索水源话题"), {
    target: { value: "高数复习" },
  });
  fireEvent.submit(screen.getByRole("form", { name: "水源社区搜索" }));
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("shuiyuan_search", expect.anything()),
  );
  fireEvent.click(await screen.findByRole("button", { name: topic.title }));
  await screen.findByText(post.text);
  const readCount = invoke.mock.calls.filter(
    ([name]) => name === "shuiyuan_read",
  ).length;
  const listCount = invoke.mock.calls.filter(
    ([name]) => name === "shuiyuan_list",
  ).length;
  view.rerender(
    <ShuiyuanPanel
      profile="retained-reader"
      active={false}
      onOpenOfficial={() => {}}
    />,
  );
  view.rerender(
    <ShuiyuanPanel
      profile="retained-reader"
      active
      onOpenOfficial={() => {}}
    />,
  );
  await waitFor(() => expect(statusCount).toBe(2));
  expect(screen.getByText(post.text)).toBeTruthy();
  expect(screen.queryByRole("form", { name: "水源社区搜索" })).toBeNull();
  await act(async () => {
    resumed.resolve({ status: "connected", authorized: true });
  });
  expect(screen.getByText(post.text)).toBeTruthy();
  expect(
    invoke.mock.calls.filter(([name]) => name === "shuiyuan_read"),
  ).toHaveLength(readCount);
  expect(
    invoke.mock.calls.filter(([name]) => name === "shuiyuan_list"),
  ).toHaveLength(listCount);
  fireEvent.click(screen.getByRole("button", { name: "返回话题列表" }));
  expect(
    (screen.getByLabelText("搜索水源话题") as HTMLInputElement).value,
  ).toBe("高数复习");
});

it("clears a previous account's query and cached content even when the new reader is inactive", async () => {
  const view = render(
    <ShuiyuanPanel profile="query-owner-first" onOpenOfficial={() => {}} />,
  );
  await screen.findByRole("button", { name: topic.title });
  fireEvent.change(screen.getByLabelText("搜索水源话题"), {
    target: { value: "first account draft" },
  });
  view.rerender(
    <ShuiyuanPanel
      profile="query-owner-second"
      active={false}
      onOpenOfficial={() => {}}
    />,
  );
  view.rerender(
    <ShuiyuanPanel
      profile="query-owner-second"
      active
      onOpenOfficial={() => {}}
    />,
  );
  await screen.findByRole("button", { name: topic.title });
  expect(
    (screen.getByLabelText("搜索水源话题") as HTMLInputElement).value,
  ).toBe("");
});

it("keeps the connection toolbar compact and only offers login recovery when unauthorized", async () => {
  const open = vi.fn();
  const view = render(<ShuiyuanPanel onOpenOfficial={open} />);
  await screen.findByRole("button", { name: topic.title });
  expect(screen.queryByRole("button", { name: "打开水源登录页" })).toBeNull();
  expect(screen.getByRole("button", { name: "检查水源连接" })).toBeTruthy();
  invoke.mockResolvedValue({ status: "session_expired", authorized: false });
  view.rerender(
    <ShuiyuanPanel profile="expired-compact" onOpenOfficial={open} />,
  );
  fireEvent.click(
    await screen.findByRole("button", { name: "打开水源登录页" }),
  );
  expect(open).toHaveBeenCalledWith();
});

it("renders local readable source dates with original ISO values in semantic time elements", async () => {
  render(<ShuiyuanPanel onOpenOfficial={() => {}} />);
  await screen.findByRole("button", { name: topic.title });
  const time = document.querySelector(`time[datetime="${topic.created_at}"]`);
  expect(time).toBeTruthy();
  expect(time?.getAttribute("title")).toBe(topic.created_at);
  expect(time?.textContent).not.toContain("T00:00:00Z");
  expect(time?.textContent).toMatch(/\d{4}.*\d{2}.*\d{2}/);
});

it("does not enable reads for a contradictory unverified connection result", async () => {
  invoke.mockResolvedValue({ status: "needs_login", authorized: true });
  render(
    <ShuiyuanPanel profile="contradictory-status" onOpenOfficial={() => {}} />,
  );
  await screen.findByText("需要在水源官方页面登录");
  expect(
    (screen.getByRole("button", { name: "最新话题" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(invoke.mock.calls.map(([name]) => name)).toEqual(["shuiyuan_status"]);
});

it("preserves separate list and topic scroll positions across sidebar switches", async () => {
  const view = render(
    <ShuiyuanPanel profile="scroll-reader" onOpenOfficial={() => {}} />,
  );
  await screen.findByRole("button", { name: topic.title });
  const content = document.querySelector(".shuiyuan-content") as HTMLDivElement;
  content.scrollTop = 320;
  fireEvent.scroll(content);
  fireEvent.click(screen.getByRole("button", { name: topic.title }));
  await screen.findByText(post.text);
  expect(content.scrollTop).toBe(0);
  content.scrollTop = 180;
  fireEvent.scroll(content);
  view.rerender(
    <ShuiyuanPanel
      profile="scroll-reader"
      active={false}
      onOpenOfficial={() => {}}
    />,
  );
  view.rerender(
    <ShuiyuanPanel profile="scroll-reader" active onOpenOfficial={() => {}} />,
  );
  await screen.findByText("水源授权已验证");
  expect(content.scrollTop).toBe(180);
  fireEvent.click(screen.getByRole("button", { name: "返回话题列表" }));
  expect(content.scrollTop).toBe(320);
});

it("does not claim verified authorization when connected has no authorization", async () => {
  invoke.mockResolvedValue({ status: "connected", authorized: false });
  render(
    <ShuiyuanPanel
      profile="connected-without-authorization"
      onOpenOfficial={() => {}}
    />,
  );
  await screen.findByRole("button", { name: "打开水源登录页" });
  expect(screen.queryByText("水源授权已验证")).toBeNull();
  expect(
    (screen.getByRole("button", { name: "最新话题" }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(invoke.mock.calls.map(([name]) => name)).toEqual(["shuiyuan_status"]);
});

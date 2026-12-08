// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useShuiyuanReader } from "@/hooks/useShuiyuanReader";

const invoke = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ invoke }));
const topic = {
  topic_id: 123,
  title: "合成阅读",
  author: "synthetic",
  created_at: "2026-12-08T00:00:00Z",
  url: "https://shuiyuan.sjtu.edu.cn/t/123",
};
const post = {
  post_id: 1,
  post_number: 1,
  author: "synthetic-reply",
  created_at: "2026-12-08T01:00:00Z",
  text: "已读回复",
  url: "https://shuiyuan.sjtu.edu.cn/t/123/1",
};
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((done, fail) => {
    resolve = done;
    reject = fail;
  });
  return { promise, resolve, reject };
}
const listing = {
  topics: [topic],
  next_page: null,
  has_more: false,
  truncated: false,
};
const reading = {
  topic,
  posts: [post],
  next_offset: null,
  has_more: false,
  truncated: false,
};
beforeEach(() => {
  invoke.mockReset();
  invoke.mockImplementation(async (name: string) =>
    name === "shuiyuan_status"
      ? { status: "connected", authorized: true }
      : name === "shuiyuan_read"
        ? reading
        : listing,
  );
});
afterEach(cleanup);

it("does not perform any reads while initially inactive", async () => {
  const view = renderHook(
    ({ active }) => useShuiyuanReader("inactive-initial", active),
    { initialProps: { active: false } },
  );
  await act(async () => {
    await Promise.resolve();
  });
  expect(invoke).not.toHaveBeenCalled();
  view.rerender({ active: true });
  await waitFor(() =>
    expect(view.result.current.listing?.topics).toHaveLength(1),
  );
  expect(invoke.mock.calls.map(([name]) => name)).toEqual([
    "shuiyuan_status",
    "shuiyuan_list",
  ]);
});

it("drops a paused read's late result and retries its intent only after a fresh authorization check", async () => {
  const late = deferred<typeof reading>();
  const resumed = deferred<{ status: string; authorized: boolean }>();
  let statuses = 0;
  let readCount = 0;
  invoke.mockImplementation(async (name: string) => {
    if (name === "shuiyuan_status")
      return ++statuses === 1
        ? { status: "connected", authorized: true }
        : resumed.promise;
    if (name === "shuiyuan_read")
      return ++readCount === 1
        ? late.promise
        : { ...reading, posts: [{ ...post, text: "重新授权后的回复" }] };
    return listing;
  });
  const view = renderHook(
    ({ active }) => useShuiyuanReader("late-paused-read", active),
    { initialProps: { active: true } },
  );
  await waitFor(() => expect(view.result.current.authorized).toBe(true));
  act(() => view.result.current.loadTopic(topic));
  await waitFor(() => expect(readCount).toBe(1));
  view.rerender({ active: false });
  expect(view.result.current.busy).toBe(false);
  await act(async () => {
    late.resolve(reading);
  });
  expect(view.result.current.reading).toBeNull();
  view.rerender({ active: true });
  await waitFor(() => expect(statuses).toBe(2));
  expect(readCount).toBe(1);
  expect(view.result.current.authorized).toBe(false);
  await act(async () => {
    resumed.resolve({ status: "connected", authorized: true });
  });
  await waitFor(() =>
    expect(view.result.current.reading?.posts[0].text).toBe("重新授权后的回复"),
  );
  expect(readCount).toBe(2);
});

it("clears cached account data when resumed authorization is denied", async () => {
  let statuses = 0;
  invoke.mockImplementation(async (name: string) =>
    name === "shuiyuan_status"
      ? {
          status: ++statuses === 1 ? "connected" : "session_expired",
          authorized: statuses === 1,
        }
      : listing,
  );
  const view = renderHook(
    ({ active }) => useShuiyuanReader("denied-resume", active),
    { initialProps: { active: true } },
  );
  await waitFor(() => expect(view.result.current.listing).not.toBeNull());
  act(() => view.result.current.setQuery("保留检索词"));
  view.rerender({ active: false });
  view.rerender({ active: true });
  await waitFor(() =>
    expect(view.result.current.connection?.status).toBe("session_expired"),
  );
  expect(view.result.current.listing).toBeNull();
  expect(view.result.current.reading).toBeNull();
  expect(view.result.current.query).toBe("保留检索词");
  expect(
    invoke.mock.calls.filter(([name]) => name === "shuiyuan_list"),
  ).toHaveLength(1);
});

it("does not reuse an in-flight status response from the previous visibility period", async () => {
  const first = deferred<{ status: string; authorized: boolean }>();
  let statuses = 0;
  invoke.mockImplementation(async (name: string) =>
    name === "shuiyuan_status"
      ? ++statuses === 1
        ? first.promise
        : { status: "forbidden", authorized: false }
      : listing,
  );
  const view = renderHook(
    ({ active }) => useShuiyuanReader("fresh-status-epoch", active),
    { initialProps: { active: true } },
  );
  await waitFor(() => expect(statuses).toBe(1));
  view.rerender({ active: false });
  view.rerender({ active: true });
  await waitFor(() =>
    expect(view.result.current.connection?.status).toBe("forbidden"),
  );
  expect(statuses).toBe(2);
  await act(async () => {
    first.resolve({ status: "connected", authorized: true });
  });
  expect(view.result.current.authorized).toBe(false);
  expect(
    invoke.mock.calls.filter(([name]) => name === "shuiyuan_list"),
  ).toHaveLength(0);
});

it("cancels a pagination waiter without losing already read replies or accepting late additions", async () => {
  const late = deferred<typeof reading>();
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (name === "shuiyuan_status")
        return { status: "connected", authorized: true };
      if (name === "shuiyuan_read")
        return args.offset === 0
          ? { ...reading, next_offset: 20, has_more: true }
          : late.promise;
      return listing;
    },
  );
  const view = renderHook(() => useShuiyuanReader("cancel-pagination"));
  await waitFor(() => expect(view.result.current.listing).not.toBeNull());
  act(() => view.result.current.loadTopic(topic));
  await waitFor(() =>
    expect(view.result.current.reading?.next_offset).toBe(20),
  );
  act(() => view.result.current.loadMoreReplies());
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("shuiyuan_read", {
      profile: "cancel-pagination",
      topic_id: 123,
      offset: 20,
      limit: 20,
    }),
  );
  act(() => view.result.current.cancel());
  expect(view.result.current.busy).toBe(false);
  expect(view.result.current.reading?.posts).toEqual([post]);
  await act(async () => {
    late.resolve({
      ...reading,
      posts: [{ ...post, post_id: 2, text: "晚到回复" }],
    });
  });
  expect(view.result.current.reading?.posts).toEqual([post]);
});

it("isolates rejected requests and pending intents across account switches", async () => {
  const late = deferred<typeof reading>();
  invoke.mockImplementation(
    async (name: string, args: Record<string, unknown>) => {
      if (args.profile === "account-b")
        return { status: "forbidden", authorized: false };
      if (name === "shuiyuan_status")
        return { status: "connected", authorized: true };
      if (name === "shuiyuan_read") return late.promise;
      return listing;
    },
  );
  const view = renderHook(({ profile }) => useShuiyuanReader(profile), {
    initialProps: { profile: "account-a" },
  });
  await waitFor(() => expect(view.result.current.listing).not.toBeNull());
  act(() => {
    view.result.current.setQuery("账户A检索词");
    view.result.current.loadTopic(topic);
  });
  await waitFor(() =>
    expect(invoke).toHaveBeenCalledWith("shuiyuan_read", expect.anything()),
  );
  view.rerender({ profile: "account-b" });
  await waitFor(() =>
    expect(view.result.current.connection?.status).toBe("forbidden"),
  );
  await act(async () => {
    late.reject(
      Object.assign(new Error("旧账户会话过期"), { code: "session_expired" }),
    );
  });
  expect(view.result.current.error).toBe("");
  expect(view.result.current.query).toBe("");
  expect(view.result.current.listing).toBeNull();
  expect(view.result.current.reading).toBeNull();
  expect(view.result.current.connection?.status).toBe("forbidden");
});

it("keeps uncancelable bridge concurrency bounded during repeated status refreshes", async () => {
  const pending = deferred<{ status: string; authorized: boolean }>();
  invoke.mockReturnValue(pending.promise);
  const view = renderHook(() => useShuiyuanReader("bounded-refresh"));
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(1));
  act(() => view.result.current.checkConnection());
  await waitFor(() => expect(invoke).toHaveBeenCalledTimes(2));
  act(() => view.result.current.checkConnection());
  await waitFor(() =>
    expect(view.result.current.error).toContain("两次读取均未响应"),
  );
  expect(invoke).toHaveBeenCalledTimes(2);
  await act(async () => {
    pending.resolve({ status: "connected", authorized: true });
  });
  expect(view.result.current.authorized).toBe(false);
});

it("refreshes the current search after verifying authorization and keeps the input query", async () => {
  const view = renderHook(() => useShuiyuanReader("refresh-search"));
  await waitFor(() => expect(view.result.current.listing).not.toBeNull());
  act(() => view.result.current.setQuery("高数复习"));
  act(() => view.result.current.search());
  await waitFor(() =>
    expect(view.result.current.appliedQuery).toBe("高数复习"),
  );
  await waitFor(() => expect(view.result.current.busy).toBe(false));
  const before = invoke.mock.calls.length;
  act(() => view.result.current.checkConnection());
  await waitFor(() =>
    expect(invoke.mock.calls.slice(before).map(([name]) => name)).toEqual([
      "shuiyuan_status",
      "shuiyuan_search",
    ]),
  );
  expect(view.result.current.query).toBe("高数复习");
});

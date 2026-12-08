import { useCallback, useEffect, useId, useRef, useState } from "react";
import { invoke } from "@/lib/api";
import { createBoundedReadPool } from "@/lib/boundedReadPool";

export type ShuiyuanConnection = {
  status: string;
  authorized: boolean;
  checked_at?: string;
};
export type ShuiyuanTopic = {
  topic_id: number;
  title: string;
  url: string;
  author?: string;
  created_at?: string;
  posts_count?: number;
  excerpt?: string;
  excerpt_author?: string;
  excerpt_created_at?: string;
  excerpt_url?: string;
  author_role?: string;
};
export type ShuiyuanPost = {
  post_id: number;
  post_number: number;
  author: string;
  created_at: string;
  text: string;
  url: string;
};
export type ShuiyuanListing = {
  topics: ShuiyuanTopic[];
  next_page: number | null;
  next_offset?: number | null;
  has_more: boolean;
  truncated: boolean;
  queried_at?: string;
};
export type ShuiyuanReading = {
  topic: ShuiyuanTopic;
  posts: ShuiyuanPost[];
  next_offset: number | null;
  has_more: boolean;
  truncated: boolean;
  queried_at?: string;
};
type ReaderState = {
  profile: string;
  connection: ShuiyuanConnection | null;
  verified: boolean;
  listing: ShuiyuanListing | null;
  reading: ShuiyuanReading | null;
  query: string;
  appliedQuery: string;
  busy: boolean;
  error: string;
};
type Intent =
  | {
      kind: "listing";
      query: string;
      page: number;
      offset: number;
      append: boolean;
    }
  | { kind: "topic"; topic: ShuiyuanTopic; offset: number; append: boolean };
const reads = createBoundedReadPool(20_000);
const authorizationErrors = new Set([
  "needs_login",
  "session_expired",
  "forbidden",
]);
const emptyState = (profile: string): ReaderState => ({
  profile,
  connection: null,
  verified: false,
  listing: null,
  reading: null,
  query: "",
  appliedQuery: "",
  busy: false,
  error: "",
});
function uniqueBy<T>(items: T[], identity: (item: T) => number): T[] {
  return [...new Map(items.map((item) => [identity(item), item])).values()];
}

/** One account owns its cached view. Visibility cancels waiters; resuming always verifies the site. */
export function useShuiyuanReader(profile = "default", active = true) {
  const instance = useId();
  const [state, setState] = useState(() => emptyState(profile));
  const stateRef = useRef(state);
  stateRef.current = state;
  const context = useRef({ profile, active });
  context.current = { profile, active };
  const request = useRef<AbortController | null>(null);
  const epoch = useRef(0);
  const pending = useRef<Intent | null>(null);
  const verified = useRef(false);

  const run = useCallback(
    async <T>(
      operation: string,
      args: Record<string, unknown>,
      apply: (value: T) => void,
    ) => {
      if (!context.current.active || context.current.profile !== profile)
        return;
      request.current?.abort();
      const controller = new AbortController();
      request.current = controller;
      setState((previous) => ({ ...previous, busy: true, error: "" }));
      const isCurrent = () =>
        !controller.signal.aborted &&
        request.current === controller &&
        context.current.active &&
        context.current.profile === profile;
      try {
        const result = await reads<T>(
          `shuiyuan:${profile}`,
          () => invoke<T>(operation, { ...args, profile }),
          controller.signal,
          "水源读取超时，请稍后重试。",
          JSON.stringify({
            operation,
            args,
            profile,
            instance,
            epoch: epoch.current,
          }),
        );
        if (isCurrent()) apply(result);
      } catch (reason) {
        if (isCurrent()) {
          const code =
            reason instanceof Error && "code" in reason
              ? String(reason.code)
              : "";
          if (authorizationErrors.has(code)) {
            verified.current = false;
            pending.current = null;
            setState((previous) => ({
              ...previous,
              connection: { status: code, authorized: false },
              verified: false,
              listing: null,
              reading: null,
            }));
          }
          setState((previous) => ({
            ...previous,
            error:
              reason instanceof Error
                ? reason.message
                : "水源读取失败，请稍后重试。",
          }));
        }
      } finally {
        if (isCurrent()) setState((previous) => ({ ...previous, busy: false }));
      }
    },
    [instance, profile],
  );

  const perform = useCallback(
    (intent: Intent) => {
      if (
        !verified.current ||
        !context.current.active ||
        context.current.profile !== profile
      )
        return;
      pending.current = intent;
      if (intent.kind === "listing") {
        if (!intent.append)
          setState((previous) => ({
            ...previous,
            reading: null,
            listing: null,
            appliedQuery: intent.query,
          }));
        void run<ShuiyuanListing>(
          intent.query ? "shuiyuan_search" : "shuiyuan_list",
          {
            ...(intent.query ? { query: intent.query } : {}),
            page: intent.page,
            offset: intent.offset,
            limit: 20,
          },
          (next) => {
            pending.current = null;
            setState((previous) => ({
              ...previous,
              appliedQuery: intent.query,
              listing: {
                ...next,
                topics: uniqueBy(
                  [
                    ...(intent.append ? (previous.listing?.topics ?? []) : []),
                    ...next.topics,
                  ],
                  (topic) => topic.topic_id,
                ),
              },
            }));
          },
        );
      } else {
        void run<ShuiyuanReading>(
          "shuiyuan_read",
          { topic_id: intent.topic.topic_id, offset: intent.offset, limit: 20 },
          (next) => {
            pending.current = null;
            setState((previous) => ({
              ...previous,
              reading: {
                ...next,
                posts: uniqueBy(
                  [
                    ...(intent.append &&
                    previous.reading?.topic.topic_id === intent.topic.topic_id
                      ? previous.reading.posts
                      : []),
                    ...next.posts,
                  ],
                  (post) => post.post_id,
                ),
              },
            }));
          },
        );
      }
    },
    [profile, run],
  );

  const checkConnection = useCallback(
    (refresh = true) => {
      if (!context.current.active || context.current.profile !== profile)
        return;
      const snapshot =
        stateRef.current.profile === profile
          ? stateRef.current
          : emptyState(profile);
      let restore = pending.current;
      if (refresh && !restore) {
        restore = snapshot.reading
          ? {
              kind: "topic",
              topic: snapshot.reading.topic,
              offset: 0,
              append: false,
            }
          : snapshot.listing
            ? {
                kind: "listing",
                query: snapshot.appliedQuery,
                page: snapshot.appliedQuery ? 1 : 0,
                offset: 0,
                append: false,
              }
            : null;
      }
      verified.current = false;
      epoch.current++;
      setState((previous) => ({
        ...previous,
        connection: null,
        verified: false,
      }));
      void run<ShuiyuanConnection>("shuiyuan_status", {}, (next) => {
        const authorized =
          next.authorized === true && next.status === "connected";
        verified.current = authorized;
        setState((previous) => ({
          ...previous,
          connection: { ...next, authorized },
          verified: authorized,
          ...(!authorized ? { listing: null, reading: null } : {}),
        }));
        if (!authorized) pending.current = null;
        else if (restore) perform(restore);
        else if (!snapshot.listing && !snapshot.reading)
          perform({
            kind: "listing",
            query: "",
            page: 0,
            offset: 0,
            append: false,
          });
      });
    },
    [perform, profile, run],
  );

  useEffect(() => {
    request.current?.abort();
    verified.current = false;
    if (stateRef.current.profile !== profile) {
      pending.current = null;
      setState(emptyState(profile));
    } else
      setState((previous) => ({ ...previous, busy: false, verified: false }));
    if (active) checkConnection(false);
    return () => request.current?.abort();
  }, [active, profile, checkConnection]);

  const owned = state.profile === profile ? state : emptyState(profile);
  const authorized =
    active && owned.verified && owned.connection?.status === "connected";
  const cancel = () => {
    request.current?.abort();
    pending.current = null;
    setState((previous) => ({ ...previous, busy: false }));
  };
  return {
    ...owned,
    busy: active && owned.busy,
    authorized: Boolean(authorized),
    setQuery: (query: string) =>
      setState((previous) => ({ ...previous, query })),
    checkConnection: () => checkConnection(true),
    cancel,
    search: () => {
      const query = stateRef.current.query.trim();
      if (query)
        perform({ kind: "listing", query, page: 1, offset: 0, append: false });
    },
    showLatest: () =>
      perform({
        kind: "listing",
        query: "",
        page: 0,
        offset: 0,
        append: false,
      }),
    loadMoreTopics: () => {
      const listing = stateRef.current.listing;
      if (listing?.next_page != null)
        perform({
          kind: "listing",
          query: stateRef.current.appliedQuery,
          page: listing.next_page,
          offset: listing.next_offset ?? 0,
          append: true,
        });
    },
    loadTopic: (topic: ShuiyuanTopic) =>
      perform({ kind: "topic", topic, offset: 0, append: false }),
    loadMoreReplies: () => {
      const reading = stateRef.current.reading;
      if (reading?.next_offset != null)
        perform({
          kind: "topic",
          topic: reading.topic,
          offset: reading.next_offset,
          append: true,
        });
    },
    backToListing: () => {
      cancel();
      setState((previous) => ({ ...previous, reading: null }));
    },
  };
}

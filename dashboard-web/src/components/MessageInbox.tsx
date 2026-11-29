import { Search, SquarePen } from "lucide-react";
import type { ReactNode, RefObject } from "react";
import { Button } from "@/components/ui/Button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import type { MessageFilter, MessageItem } from "@/lib/types";
import { V2MessageList } from "@/v2/MessageList";

const messageKey = (item: MessageItem) => `${item.kind}:${item.source_id}`;
export function MessageInbox({
  items,
  query,
  total,
  unreadCount,
  selectedKey,
  detailItem,
  rowRefs,
  onSelect,
  onOpen,
  nextOffset,
  loadingMore,
  loadMore,
}: {
  items: MessageItem[];
  query: string;
  total: number;
  unreadCount: number;
  selectedKey: string | null;
  detailItem: MessageItem | null;
  rowRefs: Map<string, HTMLButtonElement>;
  onSelect: (key: string) => void;
  onOpen: (item: MessageItem) => void;
  nextOffset: number | null;
  loadingMore: boolean;
  loadMore: () => Promise<void>;
}) {
  return (
    <V2MessageList
      items={items}
      total={total}
      unreadCount={unreadCount}
      selectedKey={selectedKey ?? (detailItem && messageKey(detailItem))}
      rowRefs={rowRefs}
      onSelect={onSelect}
      onOpen={onOpen}
      nextOffset={nextOffset}
      loadingMore={loadingMore}
      loadMore={loadMore}
    />
  );
}
export function MessageToolbar({
  info,
  kinds,
  kind,
  setKind,
  query,
  setQuery,
  searchRef,
  allTabRef,
  busyKey,
  unreadCount,
  markCurrentFilterRead,
  onCompose,
}: {
  info: ReactNode;
  kinds: Array<{
    value: MessageFilter;
    label: string;
  }>;
  kind: MessageFilter;
  setKind: (kind: MessageFilter) => void;
  query: string;
  setQuery: (query: string) => void;
  searchRef: RefObject<HTMLInputElement | null>;
  allTabRef: RefObject<HTMLButtonElement | null>;
  busyKey: string | null;
  unreadCount: number;
  markCurrentFilterRead: () => Promise<void>;
  onCompose?: () => void;
}) {
  return (
    <div className="message-toolbar">
      {info}
      {onCompose && (
        <Button variant="outline" size="sm" onClick={onCompose}>
          <SquarePen size={15} />
          写邮件
        </Button>
      )}
      <label className="search-control">
        <Search aria-hidden="true" />
        <input
          ref={searchRef}
          type="search"
          aria-label="搜索消息"
          placeholder="搜索标题、正文、发件人或课程"
          value={query}
          maxLength={160}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>
      <Tabs
        value={kind}
        onValueChange={(value) => setKind(value as MessageFilter)}
      >
        <TabsList indicator aria-label="消息类型">
          {kinds.map((item) => (
            <TabsTrigger
              key={item.value}
              value={item.value}
              ref={item.value === "all" ? allTabRef : undefined}
            >
              {item.label}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
      <Button
        type="button"
        variant="outline"
        size="sm"
        aria-label="将当前筛选中的消息全部标记为已读"
        disabled={!unreadCount || busyKey !== null}
        onClick={() => void markCurrentFilterRead()}
      >
        {busyKey === "all" ? "处理中…" : "当前筛选全部已读"}
      </Button>
    </div>
  );
}
export function isEditableTarget(target: EventTarget | null) {
  return (
    target instanceof Element &&
    Boolean(
      target.closest(
        'input, textarea, select, [contenteditable="true"], [role="textbox"]',
      ),
    )
  );
}
export function messageShortcutHint() {
  const platform = navigator.platform || navigator.userAgent;
  return /Mac|iPhone|iPad/i.test(platform)
    ? "J/K 选择 · ↩ 打开 · R 已读 · ⇧R 全部已读"
    : "J/K 选择 · Enter 打开 · R 已读 · Shift+R 全部已读";
}

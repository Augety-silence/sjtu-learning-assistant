import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import deadlinesClearIllustration from "@/assets/empty-states/deadlines-clear.webp";
import { ContentReveal } from "@/components/ContentReveal";
import { EmptyState, ErrorState, LoadingState } from "@/components/States";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/Button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/Table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/Tabs";
import { invoke, openExternal } from "@/lib/api";
import { deadlineDistance, formatDateTime } from "@/lib/format";
import type { Deadline } from "@/lib/types";
import { uiClock } from "@/lib/uiClock";
import { useCompactViewport } from "@/lib/useCompactViewport";

const windows = [
  { value: "24h", label: "24 小时" },
  { value: "7d", label: "7 天" },
  { value: "14d", label: "14 天" },
];
type DeadlineGroupId = "today" | "week" | "later" | "undated";
interface DeadlineGroup {
  id: DeadlineGroupId;
  label: string;
  items: Deadline[];
}
const groupLabels: Record<DeadlineGroupId, string> = {
  today: "今天",
  week: "本周",
  later: "更晚",
  undated: "无日期",
};
export function groupDeadlines(
  items: Deadline[],
  now = new Date(),
): DeadlineGroup[] {
  const shanghaiOffset = 8 * 60 * 60 * 1000;
  const shanghaiNow = new Date(now.getTime() + shanghaiOffset);
  const endOfToday =
    Date.UTC(
      shanghaiNow.getUTCFullYear(),
      shanghaiNow.getUTCMonth(),
      shanghaiNow.getUTCDate() + 1,
    ) -
    shanghaiOffset -
    1;
  const daysUntilSunday = (7 - shanghaiNow.getUTCDay()) % 7;
  const endOfWeek = endOfToday + daysUntilSunday * 24 * 60 * 60 * 1000;
  const groups: Record<DeadlineGroupId, Deadline[]> = {
    today: [],
    week: [],
    later: [],
    undated: [],
  };
  for (const item of items) {
    if (!item.due_at) {
      groups.undated.push(item);
      continue;
    }
    const due = new Date(item.due_at);
    if (Number.isNaN(due.getTime())) {
      groups.undated.push(item);
    } else if (due.getTime() <= endOfToday) {
      groups.today.push(item);
    } else if (due.getTime() <= endOfWeek) {
      groups.week.push(item);
    } else {
      groups.later.push(item);
    }
  }
  const datedSort = (left: Deadline, right: Deadline) => {
    const byTime =
      new Date(left.due_at as string).getTime() -
      new Date(right.due_at as string).getTime();
    return byTime;
  };
  groups.today.sort(datedSort);
  groups.week.sort(datedSort);
  groups.later.sort(datedSort);
  return (Object.keys(groupLabels) as DeadlineGroupId[])
    .map((id) => ({ id, label: groupLabels[id], items: groups[id] }))
    .filter((group) => group.items.length > 0);
}
export function DeadlinesView({ embedded = false }: { embedded?: boolean }) {
  const [windowValue, setWindowValue] = useState("7d");
  const [items, setItems] = useState<Deadline[] | null>(null);
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());
  const compact = useCompactViewport();
  const { showToast } = useToast();
  const loadRequestRef = useRef(0);
  const load = useCallback(async () => {
    const requestId = ++loadRequestRef.current;
    setItems(null);
    setError("");
    try {
      const data = await invoke<{
        items: Deadline[];
      }>("deadlines", {
        window: windowValue,
      });
      if (requestId === loadRequestRef.current) setItems(data.items);
    } catch (reason) {
      if (requestId !== loadRequestRef.current) return;
      setError(reason instanceof Error ? reason.message : "未知错误");
    }
  }, [windowValue]);
  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => {
    const timer = uiClock.setInterval(() => setNow(Date.now()), 30000);
    return () => uiClock.clearInterval(timer);
  }, []);
  const groups = useMemo(
    () => groupDeadlines(items ?? [], new Date(now)),
    [items, now],
  );
  const releaseText = (item: Deadline) =>
    formatDateTime(item.unlock_at ?? item.published_at ?? null);
  const open = async (url: string | null) => {
    if (!url) return;
    try {
      await openExternal(url);
      showToast({ kind: "success", message: "已在浏览器打开截止事项。" });
    } catch (reason) {
      showToast({
        kind: "error",
        message: reason instanceof Error ? reason.message : "链接打开失败",
        action: { label: "重试", onClick: () => void open(url) },
      });
    }
  };
  return (
    <ContentReveal
      className="section-stack deadlines-page"
      ready={items !== null || Boolean(error)}
    >
      <div className="calm-deadline-toolbar">
        {!embedded && (
          <div>
            <h2>待处理任务</h2>
            <p>查看所选时间范围内任务的发布、开放与截止时间。</p>
          </div>
        )}
        <Tabs value={windowValue} onValueChange={setWindowValue}>
          <TabsList
            indicator
            indicatorRadius={15}
            className="calm-horizon-list"
            aria-label="截止时间范围"
          >
            {windows.map((item) => (
              <TabsTrigger
                className="calm-horizon-trigger"
                key={item.value}
                value={item.value}
              >
                {item.label}
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
      </div>
      {error ? (
        <ErrorState message={error} retry={load} />
      ) : items === null ? (
        <LoadingState />
      ) : items.length === 0 ? (
        <EmptyState
          title="当前范围没有截止事项"
          description="系统中有数据后，所选时间范围内的待完成作业会显示在这里。"
          illustration={<img src={deadlinesClearIllustration} alt="" />}
          action={
            <Button variant="outline" size="sm" onClick={() => void load()}>
              重新检查
            </Button>
          }
        />
      ) : compact ? (
        <div className="deadline-mobile-list" aria-label="截止事项列表">
          {groups.map((group) => (
            <section className="deadline-mobile-group" key={group.id}>
              <h3>
                {group.label}
                <span>{group.items.length}</span>
              </h3>
              <div className="list-surface">
                {group.items.map((item) => (
                  <button
                    type="button"
                    className="deadline-card"
                    key={item.source_id}
                    disabled={!item.url}
                    onClick={() => void open(item.url)}
                  >
                    <span className="deadline-card-title">{item.title}</span>
                    <span className="deadline-card-course">{item.course}</span>
                    <span className="deadline-card-meta">
                      <span>{releaseText(item)}</span>
                      <span>{formatDateTime(item.due_at)}</span>
                      <span className="status-warning">
                        {deadlineDistance(item.due_at)}
                      </span>
                    </span>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <div className="table-surface deadline-table">
          <Table aria-label="按日期分组的截止事项">
            <TableHeader>
              <TableRow>
                <TableHead className="deadline-title">事项</TableHead>
                <TableHead className="deadline-course">课程</TableHead>
                <TableHead className="deadline-release">发布/开放</TableHead>
                <TableHead className="deadline-time">截止时间</TableHead>
                <TableHead className="deadline-state">状态</TableHead>
              </TableRow>
            </TableHeader>
            {groups.map((group) => (
              <TableBody key={group.id} aria-label={group.label}>
                <TableRow className="deadline-group-row">
                  <TableCell colSpan={5}>
                    <strong>{group.label}</strong>
                    <span>{group.items.length} 项</span>
                  </TableCell>
                </TableRow>
                {group.items.map((item) => (
                  <TableRow key={item.source_id}>
                    <TableCell>
                      <button
                        type="button"
                        className="table-link"
                        disabled={!item.url}
                        onClick={() => void open(item.url)}
                      >
                        {item.title}
                      </button>
                    </TableCell>
                    <TableCell>{item.course}</TableCell>
                    <TableCell>{releaseText(item)}</TableCell>
                    <TableCell title={formatDateTime(item.due_at)}>
                      {formatDateTime(item.due_at)}
                    </TableCell>
                    <TableCell>
                      <span className="status-warning">
                        {deadlineDistance(item.due_at)}
                      </span>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            ))}
          </Table>
        </div>
      )}
    </ContentReveal>
  );
}

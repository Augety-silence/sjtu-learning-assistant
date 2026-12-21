import { type Dispatch, type SetStateAction, useRef } from "react";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { V2Button } from "@/v2/primitives";
import {
  type Action,
  formatCampusQueryTime,
  type Result,
  type Row,
  rowName,
  rows,
  seatCount,
  text,
} from "./campusFacilitiesData";

type Props = {
  result: Result;
  bookingKind: "meeting_bookings" | "library_bookings";
  bookingStatus: string;
  tab: string;
  action: Action;
  profile: "default" | "secondary";
  campus: string;
  room: string;
  roomLabel: string;
  start: string;
  end: string;
  date: string;
  query: string;
  busy: boolean;
  checkResult: Result | null;
  page: number;
  offset: number;
  setRoom: Dispatch<SetStateAction<string>>;
  setRoomLabel: Dispatch<SetStateAction<string>>;
  setStart: Dispatch<SetStateAction<string>>;
  setEnd: Dispatch<SetStateAction<string>>;
  invalidateCheck: () => void;
  setError: Dispatch<SetStateAction<string>>;
  setPage: Dispatch<SetStateAction<number>>;
  setOffset: Dispatch<SetStateAction<number>>;
  request: (next: Action, parameters?: Row) => Promise<void>;
};
export function CampusFacilitiesResults({
  result,
  bookingKind,
  bookingStatus,
  tab,
  action,
  profile,
  campus,
  room,
  roomLabel,
  start,
  end,
  date,
  query,
  busy,
  checkResult,
  page,
  offset,
  setRoom,
  setRoomLabel,
  setStart,
  setEnd,
  invalidateCheck,
  setError,
  setPage,
  setOffset,
  request,
}: Props) {
  const slotForm = useRef<HTMLFormElement>(null);
  const items = rows(result.items);
  const libraries = rows(result.libraries);
  const campuses = rows(result.campuses);
  const empty = !items.length && !libraries.length && !campuses.length;
  return (
    <>
      {tab === "seats" && (
        <>
          <p className="campus-facilities-summary">
            当前空位 {result.remain ?? 0} / 总座位 {result.total ?? 0}
          </p>
          <div className="campus-facilities-grid">
            {libraries.map((library, index) => (
              <article key={text(library.id) || index}>
                <h3 className="campus-facilities-count-title">
                  <strong>{rowName(library)}</strong>{" "}
                  <span>{seatCount(library)}</span>
                </h3>
                {rows(library.floors ?? library.children).map((floor, fi) => (
                  <div
                    className="campus-facilities-floor"
                    key={text(floor.id) || fi}
                  >
                    <h4 className="campus-facilities-count-title">
                      <strong>{rowName(floor)}</strong>{" "}
                      <span>{seatCount(floor)}</span>
                    </h4>
                    {rows(floor.areas ?? floor.children).map((area, ai) => (
                      <div
                        className="campus-facilities-seat"
                        key={text(area.id) || ai}
                      >
                        <span>
                          {rowName(area)}
                          {area.deptOnly || area.onlyUsedByDept
                            ? " · 限院系"
                            : ""}
                        </span>
                        <strong>{seatCount(area)}</strong>
                      </div>
                    ))}
                  </div>
                ))}
                <V2Button
                  onClick={() => requestAIWebsite("library_seat", profile)}
                >
                  在应用内选座
                </V2Button>
              </article>
            ))}
          </div>
          <p className="campus-facilities-note">
            空位每 120 秒刷新。选座和预约以官方服务结果为准。
          </p>
        </>
      )}
      {tab === "occupancy" && (
        <div className="campus-facilities-grid">
          {items.map((item, index) => (
            <article key={text(item.id) || index}>
              <h3>{rowName(item)}</h3>
              <p className="campus-facilities-summary">
                {text(item.count) || "0"} 人
                {item.max != null ? ` / ${text(item.max)}` : ""}
              </p>
            </article>
          ))}
        </div>
      )}
      {tab === "search" && (
        <div className="campus-facilities-results">
          {action === "holdings" && <h3>全部馆藏</h3>}
          {items.map((item, index) => (
            <article key={text(item.record_id) || index}>
              <h3>
                {action === "holdings"
                  ? text(item.library) || "馆舍未提供"
                  : rowName(item)}
              </h3>
              {action === "holdings" ? (
                <p>
                  {[
                    item.sub_location,
                    item.call_number,
                    item.status_label ?? item.status,
                  ]
                    .map(text)
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              ) : (
                <>
                  <p>
                    {[item.authors, item.publisher, item.date]
                      .map(text)
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  {item.holdings && <p>{text(item.holdings)}</p>}
                  {item.record_id && (
                    <V2Button
                      disabled={busy}
                      onClick={() =>
                        void request("holdings", {
                          record_id: text(item.record_id),
                        })
                      }
                    >
                      查看全部馆藏
                    </V2Button>
                  )}
                </>
              )}
            </article>
          ))}
          {action === "search" && typeof result.total === "number" && (
            <div className="campus-facilities-pagination">
              <span>共 {result.total} 条</span>
              <V2Button
                disabled={busy || offset === 0}
                onClick={() => {
                  const next = Math.max(0, offset - 20);
                  setOffset(next);
                  void request("search", {
                    query: query.trim(),
                    offset: next,
                    limit: 20,
                  });
                }}
              >
                上一页
              </V2Button>
              <V2Button
                disabled={busy || offset + 20 >= result.total}
                onClick={() => {
                  const next = offset + 20;
                  setOffset(next);
                  void request("search", {
                    query: query.trim(),
                    offset: next,
                    limit: 20,
                  });
                }}
              >
                下一页
              </V2Button>
            </div>
          )}
        </div>
      )}
      {tab === "spaces" && (
        <>
          {!campus && campuses.length > 0 && (
            <p className="campus-facilities-note">请选择馆舍后查询对应空间。</p>
          )}
          <div className="campus-facilities-grid">
            {items.map((item, index) => (
              <article key={text(item.id) || index}>
                <h3>{rowName(item)}</h3>
                <p>
                  {text(item.capacity ?? item.total_count)}
                  {item.capacity != null ? " 人" : ""}
                </p>
                <V2Button
                  onClick={() => requestAIWebsite("library_space", profile)}
                >
                  在应用内预约
                </V2Button>
              </article>
            ))}
          </div>
        </>
      )}
      {tab === "rooms" && (
        <>
          <div className="campus-facilities-grid">
            {items.map((item, index) => (
              <article key={text(item.id) || index}>
                <h3>{rowName(item)}</h3>
                <p>
                  {text(item.number)} · 容量 {text(item.capacity) || "未提供"}
                  {item.participant_count != null
                    ? ` · 参会人数 ${text(item.participant_count)}`
                    : ""}
                </p>
                <p>
                  {[item.open_time, item.close_time]
                    .map(text)
                    .filter(Boolean)
                    .join(" — ")}
                </p>
                {rows(item.reservations).map((reservation, ri) => (
                  <p key={ri}>
                    {text(reservation.start_time ?? reservation.yykssj)} —{" "}
                    {text(reservation.end_time ?? reservation.yyjssj)}
                    {text(reservation.status)
                      ? ` · ${text(reservation.status)}`
                      : ""}
                  </p>
                ))}
                <V2Button
                  onClick={() => {
                    setRoom(text(item.id ?? item.number ?? item.name));
                    setRoomLabel(rowName(item));
                    invalidateCheck();
                    slotForm.current?.scrollIntoView?.({
                      block: "nearest",
                      behavior: "smooth",
                    });
                    slotForm.current
                      ?.querySelector<HTMLInputElement>("input")
                      ?.focus({ preventScroll: true });
                  }}
                >
                  选择时段
                </V2Button>
              </article>
            ))}
          </div>
          <form
            ref={slotForm}
            className="campus-facilities-controls campus-facilities-slot"
            onSubmit={(event) => {
              event.preventDefault();
              if (start >= end) {
                setError("结束时间须晚于开始时间。");
                return;
              }
              void request("check", {
                room: room.trim(),
                date,
                start_time: start,
                end_time: end,
              });
            }}
          >
            <label>
              会议室
              <input
                value={roomLabel || room}
                onChange={(event) => {
                  setRoom(event.target.value);
                  setRoomLabel("");
                  invalidateCheck();
                }}
                placeholder="房间编号或完整名称"
                required
                maxLength={100}
              />
            </label>
            <label>
              开始时间
              <input
                type="time"
                value={start}
                onChange={(event) => {
                  setStart(event.target.value);
                  invalidateCheck();
                }}
                required
              />
            </label>
            <label>
              结束时间
              <input
                type="time"
                value={end}
                onChange={(event) => {
                  setEnd(event.target.value);
                  invalidateCheck();
                }}
                required
              />
            </label>
            <V2Button type="submit" disabled={busy || !room.trim()}>
              检查时段
            </V2Button>
            <V2Button onClick={() => requestAIWebsite("meeting", profile)}>
              在应用内预约
            </V2Button>
          </form>
          {checkResult && (
            <p className="campus-facilities-note" role="status">
              {checkResult.status === "needs_login"
                ? checkResult.message || "请先在官方页面登录。"
                : `${checkResult.available === true ? "该时段可预约" : checkResult.available === false ? "该时段暂不可预约" : "时段尚未确认"}${checkResult.message ? `：${checkResult.message}` : ""}`}
            </p>
          )}
          <p className="campus-facilities-note">
            时段检查只核验当前可用性。提交后可能待审核，最终状态以“我的预约”为准。
          </p>
          {typeof result.total === "number" && (
            <div className="campus-facilities-pagination">
              <span>
                第 {page} 页 · 共 {result.total} 间
              </span>
              <V2Button
                disabled={busy || page === 1}
                onClick={() => {
                  const next = page - 1;
                  setPage(next);
                  void request("rooms", {
                    date,
                    page: next,
                    limit: 20,
                    ...(query.trim() ? { name: query.trim() } : {}),
                  });
                }}
              >
                上一页
              </V2Button>
              <V2Button
                disabled={busy || page * 20 >= result.total}
                onClick={() => {
                  const next = page + 1;
                  setPage(next);
                  void request("rooms", {
                    date,
                    page: next,
                    limit: 20,
                    ...(query.trim() ? { name: query.trim() } : {}),
                  });
                }}
              >
                下一页
              </V2Button>
            </div>
          )}
        </>
      )}
      {tab === "meeting_bookings" && (
        <div className="campus-facilities-results">
          {items.map((item, index) => (
            <article key={text(item.id ?? item.yyid) || index}>
              <h3>{rowName(item)}</h3>
              <p>
                {[
                  item.date ?? item.yyrq,
                  item.start_time,
                  item.end_time,
                  item.time ?? item.yysj,
                ]
                  .map(text)
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <p>
                {text(item.topic ?? item.subject)}
                {item.status || item.status_label
                  ? ` · ${text(item.status_label ?? item.status)}`
                  : ""}
              </p>
            </article>
          ))}
          <div className="campus-facilities-pagination">
            <span>
              第 {page} 页
              {typeof result.total === "number"
                ? ` · 共 ${result.total} 条`
                : ""}
            </span>
            <V2Button
              disabled={busy || page === 1}
              onClick={() => {
                const next = page - 1;
                setPage(next);
                void request(bookingKind, {
                  page: next,
                  limit: 20,
                  ...(bookingKind === "meeting_bookings"
                    ? { booking_status: bookingStatus }
                    : {}),
                });
              }}
            >
              上一页
            </V2Button>
            <V2Button
              disabled={
                busy ||
                page >= 100 ||
                !(
                  result.has_more ||
                  (typeof result.total === "number" && page * 20 < result.total)
                )
              }
              onClick={() => {
                const next = page + 1;
                setPage(next);
                void request(bookingKind, {
                  page: next,
                  limit: 20,
                  ...(bookingKind === "meeting_bookings"
                    ? { booking_status: bookingStatus }
                    : {}),
                });
              }}
            >
              下一页
            </V2Button>
          </div>
          {bookingKind === "library_bookings" && (
            <p className="campus-facilities-note">
              图书馆空间默认查询今天至未来 30 天的预约。
            </p>
          )}
        </div>
      )}
      {empty && (
        <p className="campus-facilities-note">
          本次查询没有返回记录，请核对日期、筛选条件或登录状态。
        </p>
      )}
      {result.queried_at && (
        <footer className="campus-facilities-source">
          查询于 {formatCampusQueryTime(result.queried_at)}
        </footer>
      )}
    </>
  );
}

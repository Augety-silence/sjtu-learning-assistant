import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import { uiClock } from "@/lib/uiClock";
import { V2DatePicker } from "@/v2/DatePicker";
import { V2Button } from "@/v2/primitives";
import { CampusFacilityMonitor } from "./CampusFacilityMonitor";
import "./campus-facilities.css";
import { CampusFacilitiesResults } from "./CampusFacilitiesResults";
import {
  type Action,
  type Result,
  type Row,
  rowName,
  rows,
  text,
  today,
} from "./campusFacilitiesData";

const tabs = [
  ["seats", "图书馆空位"],
  ["occupancy", "在馆人数"],
  ["search", "馆藏检索"],
  ["spaces", "图书馆空间"],
  ["rooms", "会议室"],
  ["meeting_bookings", "我的预约"],
] as const;
type Tab = (typeof tabs)[number][0];
export function CampusFacilitiesView({
  profile = "default",
  active = true,
}: {
  profile?: "default" | "secondary";
  active?: boolean;
}) {
  const [tab, setTab] = useState<Tab>("seats");
  const [response, setResponse] = useState<{
    tab: Tab;
    profile: string;
    action: Action;
    data: Result;
  } | null>(null);
  // 结果按业务和账户归属显示，切换标签的首轮渲染也不能沿用旧结果。
  const result =
    response?.tab === tab && response.profile === profile
      ? response.data
      : null;
  const action = response?.action ?? tab;
  const [checkResult, setCheckResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [queries, setQueries] = useState({ search: "", rooms: "" });
  const query = tab === "search" || tab === "rooms" ? queries[tab] : "";
  const [appliedQuery, setAppliedQuery] = useState("");
  const [date, setDate] = useState(today);
  const [campus, setCampus] = useState("");
  const [campusMenu, setCampusMenu] = useState<Row[]>([]);
  const [room, setRoom] = useState("");
  const [roomLabel, setRoomLabel] = useState("");
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("10:00");
  const [bookingKind, setBookingKind] = useState<
    "meeting_bookings" | "library_bookings"
  >("meeting_bookings");
  const [bookingStatus, setBookingStatus] = useState("yyy");
  const [page, setPage] = useState(1);
  const [offset, setOffset] = useState(0);
  const sequence = useRef(0);
  const mounted = useRef(false);
  const invalidateCheck = useCallback(() => {
    sequence.current++;
    setBusy(false);
    setCheckResult(null);
  }, []);
  const request = useCallback(
    async (next: Action, parameters: Row = {}) => {
      const identity = ++sequence.current;
      setBusy(true);
      setError("");
      if (next !== "check") setResponse(null);
      else setCheckResult(null);
      try {
        const value = await invoke<Result>("campus_facilities_query", {
          action: next,
          profile,
          ...parameters,
        });
        if (!mounted.current || sequence.current !== identity) return;
        if (!value || !["ok", "needs_login", "error"].includes(value.status))
          throw new Error("业务返回格式无效，请稍后重试。");
        if (next === "check") setCheckResult(value);
        else {
          setResponse({ tab, profile, action: next, data: value });
          if (
            next === "spaces" &&
            value.status === "ok" &&
            Array.isArray(value.campuses)
          )
            setCampusMenu(rows(value.campuses));
          if (next === "search" || next === "rooms")
            setAppliedQuery(text(parameters.query ?? parameters.name));
        }
        if (value.status === "error")
          setError(value.message || "查询未完成，请稍后重试。");
      } catch (reason) {
        if (mounted.current && sequence.current === identity)
          setError(
            reason instanceof Error
              ? reason.message
              : "查询未完成，请稍后重试。",
          );
      } finally {
        if (mounted.current && sequence.current === identity) setBusy(false);
      }
    },
    [profile, tab],
  );
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      sequence.current++;
    };
  }, []);
  useEffect(() => {
    setQueries({ search: "", rooms: "" });
    setCampusMenu([]);
    setCampus("");
    setRoom("");
    setRoomLabel("");
  }, [profile]);
  useEffect(() => {
    if (!active) return;
    sequence.current++;
    setResponse(null);
    setCheckResult(null);
    setBusy(false);
    setError("");
    setPage(1);
    setOffset(0);
    if (tab === "search") return;
    void request(tab, tab === "rooms" || tab === "spaces" ? { date } : {});
    if (tab !== "seats") return;
    const timer = uiClock.setInterval(() => {
      void request("seats");
    }, 120000);
    return () => uiClock.clearInterval(timer);
    // The date is an editable draft; only an explicit query applies changes.
  }, [active, tab, request]);
  const campuses = campusMenu;
  const officialSite =
    tab === "rooms" ||
    (tab === "meeting_bookings" && bookingKind === "meeting_bookings")
      ? "meeting"
      : tab === "spaces" || tab === "meeting_bookings"
        ? "library_space"
        : tab === "search"
          ? "library"
          : "library_seat";
  const refresh = () => {
    if (tab === "search") {
      setOffset(0);
      void request("search", { query: query.trim(), limit: 20, offset: 0 });
    } else if (tab === "rooms") {
      setPage(1);
      void request("rooms", {
        date,
        page: 1,
        limit: 20,
        ...(query.trim() ? { name: query.trim() } : {}),
      });
    } else if (tab === "spaces")
      void request("spaces", { date, ...(campus ? { campus } : {}) });
    else if (tab === "meeting_bookings")
      void request(
        bookingKind,
        bookingKind === "meeting_bookings"
          ? { booking_status: bookingStatus, page: 1, limit: 20 }
          : {},
      );
    else void request(tab);
  };
  return (
    <section className="campus-facilities" aria-label="图书馆与会议室">
      <header className="campus-facilities-heading">
        <h2>图书馆与会议室</h2>
        <V2Button onClick={() => requestAIWebsite(officialSite, profile)}>
          打开官方服务
        </V2Button>
      </header>
      <div className="campus-facilities-toolbar">
        <div
          className="campus-facilities-tabs"
          role="tablist"
          aria-label="校园服务"
        >
          {tabs.map(([id, label]) => (
            <V2Button
              key={id}
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
            >
              {label}
            </V2Button>
          ))}
        </div>
        <V2Button
          className="campus-facilities-refresh"
          disabled={busy || (tab === "search" && !query.trim())}
          onClick={refresh}
        >
          <RefreshCw size={14} aria-hidden="true" />
          刷新
        </V2Button>
      </div>
      {tab !== "seats" && tab !== "occupancy" && (
        <form
          className="campus-facilities-controls"
          onSubmit={(event) => {
            event.preventDefault();
            refresh();
          }}
        >
          {(tab === "search" || tab === "rooms") && (
            <label>
              {tab === "search" ? "检索词" : "会议室名称"}
              <input
                value={query}
                maxLength={200}
                onChange={(event) =>
                  setQueries((previous) => ({
                    ...previous,
                    [tab]: event.target.value,
                  }))
                }
                placeholder={
                  tab === "search" ? "书名、作者或 ISBN" : "全部会议室"
                }
              />
            </label>
          )}
          {(tab === "spaces" || tab === "rooms") && (
            <label>
              查询日期
              <V2DatePicker
                label="查询日期"
                value={date}
                disabled={busy}
                validationMessage="请填写有效日期（YYYY-MM-DD）。"
                onChange={(nextDate) => {
                  setDate(nextDate);
                  setCheckResult(null);
                }}
              />
            </label>
          )}
          {tab === "spaces" && (
            <label>
              馆舍
              <select
                aria-label="馆舍"
                value={campus}
                onChange={(event) => setCampus(event.target.value)}
              >
                <option value="">先查看馆舍菜单</option>
                {campuses.map((item, index) => (
                  <option key={text(item.id) || index} value={text(item.id)}>
                    {rowName(item)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {tab === "meeting_bookings" && (
            <>
              <label>
                预约类型
                <select
                  value={bookingKind}
                  onChange={(event) => {
                    setBookingKind(event.target.value as typeof bookingKind);
                    setResponse(null);
                    setPage(1);
                    invalidateCheck();
                  }}
                >
                  <option value="meeting_bookings">学生中心会议室</option>
                  <option value="library_bookings">图书馆空间</option>
                </select>
              </label>
              {bookingKind === "meeting_bookings" && (
                <label>
                  预约状态
                  <select
                    value={bookingStatus}
                    onChange={(event) => {
                      setBookingStatus(event.target.value);
                      setResponse(null);
                      setPage(1);
                      invalidateCheck();
                    }}
                  >
                    <option value="yyy">已预约</option>
                    <option value="dqr">待确认</option>
                    <option value="dsh">待审核</option>
                    <option value="yqx">已取消</option>
                    <option value="yjs">已结束</option>
                  </select>
                </label>
              )}
            </>
          )}
          <V2Button
            type="submit"
            disabled={busy || (tab === "search" && !query.trim())}
          >
            {busy ? "正在查询" : "查询"}
          </V2Button>
        </form>
      )}
      {error && (
        <p className="campus-facilities-error" role="alert">
          {error}
        </p>
      )}
      {result?.status === "needs_login" && (
        <div className="campus-facilities-note" role="status">
          <p>{result.message || "请在应用内的官方页面完成登录后重新查询。"}</p>
          <V2Button
            onClick={() =>
              requestAIWebsite(result.site || officialSite, profile)
            }
          >
            在应用内登录
          </V2Button>
        </div>
      )}
      {busy && <p role="status">正在读取官方服务…</p>}
      {tab === "search" && !result && !busy && (
        <p className="campus-facilities-note">
          输入检索词，查询交大图书馆书目及馆藏。
        </p>
      )}
      {result?.status === "ok" && (
        <CampusFacilitiesResults
          result={result}
          tab={tab}
          action={action}
          profile={profile}
          campus={campus}
          room={room}
          roomLabel={roomLabel}
          start={start}
          end={end}
          date={date}
          query={appliedQuery}
          bookingKind={bookingKind}
          bookingStatus={bookingStatus}
          busy={busy}
          checkResult={checkResult}
          page={page}
          offset={offset}
          setRoom={setRoom}
          setRoomLabel={setRoomLabel}
          setStart={setStart}
          setEnd={setEnd}
          invalidateCheck={invalidateCheck}
          setError={setError}
          setPage={setPage}
          setOffset={setOffset}
          request={request}
        />
      )}
      <CampusFacilityMonitor profile={profile} active={active} />
    </section>
  );
}

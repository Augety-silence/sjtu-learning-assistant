import { useEffect, useRef, useState } from "react";
import { requestAIWebsite } from "@/lib/aiWebsiteNavigation";
import { invoke } from "@/lib/api";
import { V2Button } from "@/v2/primitives";
import { type Row, rows, text } from "./campusFacilitiesData";

type Target = "library_seat" | "library_space" | "meeting";
type Selection = { campus: string; area: string; room: string };
type LocationResult = {
  status: string;
  libraries?: Row[];
  items?: Row[];
  campuses?: Row[];
  total?: number;
  has_more?: boolean;
  message?: string;
  site?: Target;
};
function match(items: Row[], value: string) {
  if (!value) return undefined;
  const ids = items.filter((item) => text(item.id) === value);
  if (ids.length) return ids.length === 1 ? ids[0] : undefined;
  const names = items.filter(
    (item) => text(item.name) === value || text(item.raw_name) === value,
  );
  return names.length === 1 ? names[0] : undefined;
}
export type CampusLocationCatalog = {
  campus: Record<string, string>;
  area: Record<string, string>;
  room: Record<string, string>;
};
function historical(items: Row[], value: string) {
  return value && !match(items, value) ? (
    <option value={value}>历史位置：{value}（待核验）</option>
  ) : null;
}
export function CampusMonitorLocation({
  target,
  date,
  profile,
  campus,
  area,
  room,
  disabled,
  onChange,
  onReady,
  onSummary,
  onCatalog,
}: Selection & {
  target: Target;
  date: string;
  profile: "default" | "secondary";
  disabled: boolean;
  onChange: (selection: Selection) => void;
  onReady: (ready: boolean) => void;
  onSummary: (summary: string) => void;
  onCatalog?: (target: Target, catalog: CampusLocationCatalog) => void;
}) {
  const [data, setData] = useState<LocationResult | null>(null);
  const [dataScope, setDataScope] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const callbacks = useRef({ onChange, onReady, onSummary, onCatalog });
  callbacks.current = { onChange, onReady, onSummary, onCatalog };
  const sequence = useRef(0);
  const queryCampus = target === "library_space" ? campus : "";
  const scope = JSON.stringify([target, date, profile, queryCampus]);
  useEffect(() => {
    const identity = ++sequence.current;
    let live = true;
    setLoading(true);
    setError("");
    setData(null);
    callbacks.current.onReady(false);
    const read = async () => {
      try {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(date))
          throw new Error("请先选择有效日期。");
        const action =
          target === "library_seat"
            ? "seats"
            : target === "library_space"
              ? "spaces"
              : "rooms";
        let value = await invoke<LocationResult>("campus_facilities_query", {
          action,
          profile,
          ...(action === "seats" ? {} : { date }),
          ...(action === "spaces" && queryCampus
            ? { campus: queryCampus }
            : {}),
          ...(action === "rooms" ? { page: 1, limit: 50 } : {}),
        });
        if (!live || identity !== sequence.current) return;
        if (value?.status === "needs_login") {
          setData(value);
          setDataScope(scope);
          return;
        }
        if (
          value?.status !== "ok" ||
          (action === "seats" &&
            !Array.isArray(value.libraries ?? value.items)) ||
          (action === "spaces" && !Array.isArray(value.campuses)) ||
          (action === "rooms" && !Array.isArray(value.items))
        )
          throw new Error("位置列表暂不可用，请重试。");
        if (action === "rooms") {
          const combined = rows(value.items);
          let page = 1;
          while (
            value.has_more ||
            (typeof value.total === "number" && combined.length < value.total)
          ) {
            if (++page > 20) throw new Error("会议室列表未读全，请重试。");
            const next = await invoke<LocationResult>(
              "campus_facilities_query",
              { action, profile, date, page, limit: 50 },
            );
            if (!live || identity !== sequence.current) return;
            if (next?.status === "needs_login") {
              setData(next);
              setDataScope(scope);
              return;
            }
            if (
              next?.status !== "ok" ||
              !Array.isArray(next.items) ||
              next.items.length === 0
            )
              throw new Error("会议室列表未读全，请重试。");
            combined.push(...rows(next.items));
            value = { ...next, total: next.total ?? value.total };
          }
          value = {
            ...value,
            items: [
              ...new Map(
                combined.map((item) => [text(item.id), item]),
              ).values(),
            ],
          };
        }
        if (live && identity === sequence.current) {
          setData(value);
          setDataScope(scope);
        }
      } catch (reason) {
        if (live && identity === sequence.current)
          setError(
            reason instanceof Error
              ? reason.message
              : "位置列表暂不可用，请重试。",
          );
      } finally {
        if (live && identity === sequence.current) setLoading(false);
      }
    };
    void read();
    return () => {
      live = false;
      sequence.current++;
      callbacks.current.onReady(false);
    };
  }, [target, date, profile, queryCampus, revision]);
  const libraries = rows(data?.libraries ?? data?.items);
  const campuses = target === "library_seat" ? libraries : rows(data?.campuses);
  const selectedCampus = match(campuses, campus);
  const areas: Row[] = (
    campus ? (selectedCampus ? [selectedCampus] : []) : libraries
  ).flatMap((library) =>
    rows(library.floors).flatMap((floor) =>
      rows(floor.areas).map((item) => ({
        ...item,
        campus_id: library.id,
        raw_name: item.name,
        name: `${text(library.name)} · ${text(floor.name)} · ${text(item.name)}`,
      })),
    ),
  );
  const roomItems = rows(data?.items);
  const available =
    !loading && !error && dataScope === scope && data?.status === "ok";
  const ready =
    available &&
    (target === "meeting"
      ? roomItems.length > 0 && (!room || !!match(roomItems, room))
      : target === "library_space"
        ? !!selectedCampus && (!room || !!match(roomItems, room))
        : libraries.length > 0 &&
          (!campus || !!selectedCampus) &&
          (!area || !!match(areas, area)));
  useEffect(() => {
    callbacks.current.onReady(ready);
  }, [ready, target, campus, area, room]);
  const summary =
    target === "meeting"
      ? room
        ? text(match(roomItems, room)?.name) || room
        : "全部会议室"
      : [
          campus
            ? text(selectedCampus?.name) || campus
            : target === "library_space"
              ? "未选择馆舍"
              : "全部馆舍",
          target === "library_seat"
            ? area
              ? text(match(areas, area)?.raw_name) || area
              : "全部区域"
            : room
              ? text(match(roomItems, room)?.name) || room
              : "全部空间",
        ].join(" · ");
  useEffect(() => {
    callbacks.current.onSummary(summary);
  }, [summary]);
  useEffect(() => {
    if (data?.status !== "ok" || dataScope !== scope) return;
    const libraryRows = rows(
      data.libraries ?? (target === "library_seat" ? data.items : []),
    );
    const allAreas = libraryRows.flatMap((library) =>
      rows(library.floors).flatMap((floor) => rows(floor.areas)),
    );
    const labels = (items: Row[]) =>
      Object.fromEntries(
        items
          .filter((item) => text(item.id) && text(item.name))
          .map((item) => [text(item.id), text(item.name)]),
      );
    callbacks.current.onCatalog?.(target, {
      campus: labels(
        target === "library_seat" ? libraryRows : rows(data.campuses),
      ),
      area: labels(allAreas),
      room: labels(target === "library_seat" ? [] : rows(data.items)),
    });
  }, [data, target, dataScope, scope]);
  // Keep exact historical names visible, and canonicalize only an unambiguous official match.
  useEffect(() => {
    if (!available) return;
    const canonicalCampus =
      selectedCampus && campus ? text(selectedCampus.id) : campus;
    const selectedArea = target === "library_seat" ? match(areas, area) : null;
    const selectedRoom =
      target !== "library_seat" ? match(roomItems, room) : null;
    const next = {
      campus: canonicalCampus,
      area: selectedArea && area ? text(selectedArea.id) : area,
      room: selectedRoom && room ? text(selectedRoom.id) : room,
    };
    if (next.campus !== campus || next.area !== area || next.room !== room)
      callbacks.current.onChange(next);
  }, [available, campus, area, room, selectedCampus, areas, roomItems, target]);
  return (
    <div className="campus-monitor-location">
      <div className="campus-monitor-fields">
        {target !== "meeting" && (
          <label>
            馆舍
            <select
              value={campus}
              disabled={disabled || !available}
              onChange={(event) =>
                onChange({ campus: event.target.value, area: "", room: "" })
              }
            >
              <option value="">
                {target === "library_space" ? "请选择馆舍" : "全部馆舍"}
              </option>
              {historical(campuses, campus)}
              {campuses.map((item) => (
                <option key={text(item.id)} value={text(item.id)}>
                  {text(item.name)}
                </option>
              ))}
            </select>
          </label>
        )}
        {target === "library_seat" ? (
          <label>
            区域
            <select
              value={area}
              disabled={disabled || !available}
              onChange={(event) => {
                const value = event.target.value;
                const selected = match(areas, value);
                onChange({
                  campus: selected ? text(selected.campus_id) : campus,
                  area: value,
                  room: "",
                });
              }}
            >
              <option value="">{campus ? "馆内全部区域" : "全部区域"}</option>
              {historical(areas, area)}
              {areas.map((item) => (
                <option key={text(item.id)} value={text(item.id)}>
                  {text(item.name)}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label>
            {target === "meeting" ? "会议室" : "房间"}
            <select
              value={room}
              disabled={
                disabled ||
                !available ||
                (target === "library_space" && !selectedCampus)
              }
              onChange={(event) =>
                onChange({
                  campus: target === "meeting" ? "" : campus,
                  area: "",
                  room: event.target.value,
                })
              }
            >
              <option value="">
                {target === "meeting" ? "全部会议室" : "馆内全部空间"}
              </option>
              {historical(roomItems, room)}
              {roomItems.map((item) => (
                <option key={text(item.id)} value={text(item.id)}>
                  {text(item.name)}
                  {item.number ? ` · ${text(item.number)}` : ""}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {loading && (
        <p className="campus-monitor-note" role="status">
          正在读取官方位置…
        </p>
      )}
      {error && (
        <div className="campus-monitor-location-error">
          <p role="alert">{error}</p>
          <V2Button
            disabled={disabled}
            onClick={() => setRevision((value) => value + 1)}
          >
            重试位置列表
          </V2Button>
        </div>
      )}
      {data?.status === "needs_login" && (
        <div className="campus-monitor-location-error">
          <p>{data.message || "请先登录官方服务后重试位置列表。"}</p>
          <V2Button
            onClick={() => requestAIWebsite(data.site || target, profile)}
          >
            在应用内登录
          </V2Button>
          <V2Button onClick={() => setRevision((value) => value + 1)}>
            重试位置列表
          </V2Button>
        </div>
      )}
      {available &&
        ((target === "library_seat" && libraries.length === 0) ||
          (target === "meeting" && roomItems.length === 0)) && (
          <div className="campus-monitor-location-error">
            <p>暂未返回可选位置，请重试。</p>
            <V2Button onClick={() => setRevision((value) => value + 1)}>
              重试位置列表
            </V2Button>
          </div>
        )}
      {available && !ready && (campus || area || room) && (
        <p className="campus-monitor-note">
          历史位置未在当前列表中核验，请重新选择。
        </p>
      )}
    </div>
  );
}

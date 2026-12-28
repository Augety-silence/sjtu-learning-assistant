import { Plus, RefreshCw, Save } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useToast } from "@/components/Toast";
import { invoke } from "@/lib/api";
import { uiClock } from "@/lib/uiClock";
import { V2DatePicker } from "@/v2/DatePicker";
import { V2Button } from "@/v2/primitives";
import {
  type CampusLocationCatalog,
  CampusMonitorLocation,
} from "./CampusMonitorLocation";
import { CampusMonitorTasks, type MonitorTask } from "./CampusMonitorTasks";
import { today } from "./campusFacilitiesData";
import "./campus-facility-monitor.css";

type Target = "library_seat" | "library_space" | "meeting";
type Mode = "notify" | "auto_book";
type Snapshot = { tasks: MonitorTask[] };
export function CampusFacilityMonitor({
  profile = "default",
  active = true,
}: {
  profile?: "default" | "secondary";
  active?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <section className="campus-monitor" aria-label="持续跟踪与提醒">
      <header>
        <div>
          <h3>持续跟踪与提醒</h3>
        </div>
        <V2Button
          className="v2-button-outline"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? "收起跟踪任务" : "管理跟踪任务"}
        </V2Button>
      </header>
      {expanded && <CampusMonitorPanel profile={profile} active={active} />}
    </section>
  );
}
function CampusMonitorPanel({
  profile,
  active,
}: {
  profile: "default" | "secondary";
  active: boolean;
}) {
  const { showToast } = useToast();
  const [tasks, setTasks] = useState<MonitorTask[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [editing, setEditing] = useState("");
  const [target, setTarget] = useState<Target>("library_seat");
  const [mode, setMode] = useState<Mode>("notify");
  const [date, setDate] = useState(today);
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("18:00");
  const [duration, setDuration] = useState("60");
  const [refresh, setRefresh] = useState("60");
  const [campus, setCampus] = useState("");
  const [area, setArea] = useState("");
  const [room, setRoom] = useState("");
  const [phone, setPhone] = useState("");
  const [topic, setTopic] = useState("");
  const [participants, setParticipants] = useState("");
  const [grant, setGrant] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState("");
  const [lastRead, setLastRead] = useState("");
  const [locationReady, setLocationReady] = useState(false);
  const [readyScope, setReadyScope] = useState("");
  const locationScope = JSON.stringify([
    target,
    date,
    profile,
    campus,
    area,
    room,
  ]);
  const acceptLocationReady = useCallback(
    (ready: boolean) => {
      setLocationReady(ready);
      setReadyScope(ready ? locationScope : "");
    },
    [locationScope],
  );
  const [locationSummary, setLocationSummary] = useState("");
  const [locationCatalogs, setLocationCatalogs] = useState<
    Record<string, CampusLocationCatalog>
  >({});
  const mounted = useRef(false);
  const generation = useRef(0);
  const inFlight = useRef(false);
  const mutation = useRef(false);
  const load = useCallback(
    async (force = false) => {
      if (inFlight.current && !force) return;
      inFlight.current = true;
      const identity = ++generation.current;
      try {
        const value = await invoke<Snapshot>("campus_monitor_list", {});
        if (!mounted.current || identity !== generation.current) return;
        if (!value || !Array.isArray(value.tasks))
          throw new Error("暂时无法读取跟踪任务，请重试。");
        setTasks(
          value.tasks.filter((task) => (task.profile || "default") === profile),
        );
        setLoading(false);
        setError("");
        setLastRead(new Date().toLocaleTimeString("zh-CN", { hour12: false }));
      } catch (reason) {
        if (mounted.current && identity === generation.current) {
          setLoading(false);
          setError(
            reason instanceof Error
              ? reason.message
              : "暂时无法读取跟踪任务，请重试。",
          );
        }
      } finally {
        if (identity === generation.current) inFlight.current = false;
      }
    },
    [profile],
  );
  useEffect(() => {
    mounted.current = true;
    setEditing("");
    setGrant(false);
    setTasks([]);
    setLoading(true);
    return () => {
      mounted.current = false;
      generation.current++;
    };
  }, [load]);
  useEffect(() => {
    if (!active) return;
    void load(true);
    const timer = uiClock.setInterval(() => void load(), 10000);
    return () => uiClock.clearInterval(timer);
  }, [active, load]);
  useEffect(() => {
    setGrant(false);
  }, [
    target,
    mode,
    date,
    start,
    end,
    duration,
    campus,
    area,
    room,
    phone,
    topic,
    participants,
    profile,
  ]);
  const edit = (task: MonitorTask) => {
    if (busy) return;
    setEditing(task.id);
    setTarget(task.target);
    setMode(task.target === "library_space" ? "notify" : task.mode);
    setDate(task.date);
    setStart(task.start_time);
    setEnd(task.end_time);
    setDuration(String(task.duration_minutes || 60));
    setRefresh(String(task.refresh_seconds || 60));
    setCampus(task.preferences?.campus || "");
    setArea(task.preferences?.area || "");
    setRoom(task.preferences?.room || "");
    setPhone(task.booking_details?.phone || "");
    setTopic(task.booking_details?.topic || "");
    setParticipants(
      (task.booking_details?.participants || [])
        .map((person) => `${person.jaccount}:${person.name || ""}`)
        .join("\n"),
    );
    setGrant(false);
    setError("");
  };
  const reset = () => {
    setEditing("");
    setGrant(false);
    setError("");
  };
  const cacheCatalog = useCallback(
    (target: Target, catalog: CampusLocationCatalog) => {
      setLocationCatalogs((current) => {
        const old = current[target];
        return {
          ...current,
          [target]: {
            campus: { ...old?.campus, ...catalog.campus },
            area: { ...old?.area, ...catalog.area },
            room: { ...old?.room, ...catalog.room },
          },
        };
      });
    },
    [],
  );
  const positionLabel = (task: MonitorTask) => {
    const catalog = locationCatalogs[task.target];
    const parts = (["campus", "area", "room"] as const)
      .map((key) => {
        const value = task.preferences?.[key];
        if (!value) return "";
        return (
          catalog?.[key][value] ||
          (/^\d+$|^[0-9a-f-]{16,}$/i.test(value)
            ? "已指定位置（编辑查看）"
            : value)
        );
      })
      .filter(Boolean);
    return (
      [...new Set(parts)].join(" · ") ||
      (task.target === "meeting"
        ? "全部会议室"
        : task.target === "library_seat"
          ? "全部馆舍 · 全部区域"
          : "全部空间")
    );
  };
  const changeLocation = useCallback(
    (selection: { campus: string; area: string; room: string }) => {
      setCampus(selection.campus);
      setArea(selection.area);
      setRoom(selection.room);
      setGrant(false);
      setLocationReady(false);
    },
    [],
  );
  const save = async () => {
    if (mutation.current) return;
    if (
      !date ||
      !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(start) ||
      !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(end) ||
      start >= end
    ) {
      setError("请填写有效日期，结束时间须晚于开始时间。");
      return;
    }
    if (!locationReady || readyScope !== locationScope) {
      setError("请先读取官方位置并选择有效范围。");
      return;
    }
    const minutes = Number(duration),
      seconds = Number(refresh);
    if (!Number.isInteger(minutes) || minutes < 1 || minutes > 720) {
      setError("使用时长须为 1 至 720 分钟。");
      return;
    }
    if (!Number.isInteger(seconds) || seconds < 30 || seconds > 600) {
      setError("检查间隔须为 30 至 600 秒。");
      return;
    }
    const availableMinutes =
      Number(end.slice(0, 2)) * 60 +
      Number(end.slice(3)) -
      Number(start.slice(0, 2)) * 60 -
      Number(start.slice(3));
    if (minutes > availableMinutes) {
      setError("使用时长不能超过所选时间窗口。");
      return;
    }
    if (mode === "auto_book" && !grant) {
      setError("请先确认本次预约的时间和位置授权。");
      return;
    }
    if (phone.trim() && !/^1[3-9]\d{9}$/.test(phone.trim())) {
      setError("请填写有效的联系电话。");
      return;
    }
    const people: { jaccount: string; name: string }[] = [];
    for (const line of participants
      .split("\n")
      .map((item) => item.trim())
      .filter(Boolean)) {
      const split = line.replace("：", ":").split(":");
      if (split.length !== 2 || !split[0].trim() || !split[1].trim()) {
        setError("参会人请按“账号:姓名”填写，一行一人。");
        return;
      }
      people.push({ jaccount: split[0].trim(), name: split[1].trim() });
    }
    mutation.current = true;
    setBusy("save");
    setError("");
    try {
      await invoke("campus_monitor_save", {
        ...(editing ? { id: editing } : {}),
        target,
        mode,
        profile,
        date,
        start_time: start,
        end_time: end,
        duration_minutes: minutes,
        refresh_seconds: seconds,
        preferences: {
          ...(campus.trim() ? { campus: campus.trim() } : {}),
          ...(area.trim() ? { area: area.trim() } : {}),
          ...(room.trim() ? { room: room.trim() } : {}),
        },
        ...(mode === "auto_book" ? { grant: true } : {}),
        ...(target === "meeting" && mode === "auto_book"
          ? {
              booking_details: {
                ...(phone.trim() ? { phone: phone.trim() } : {}),
                ...(topic.trim() ? { topic: topic.trim() } : {}),
                ...(people.length ? { participants: people } : {}),
              },
            }
          : {}),
      });
      if (!mounted.current) return;
      setEditing("");
      setGrant(false);
      showToast({
        kind: "success",
        message:
          mode === "auto_book"
            ? "已保存一次预约授权，等待符合条件的空位。"
            : "已开启持续跟踪，出现符合条件的空位时提醒。",
      });
      await load(true);
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof Error ? reason.message : "跟踪任务未保存，请重试。",
        );
    } finally {
      mutation.current = false;
      if (mounted.current) setBusy("");
    }
  };
  const control = async (
    task: MonitorTask,
    action: "pause" | "resume" | "delete" | "check",
  ) => {
    if (mutation.current) return;
    mutation.current = true;
    setBusy(task.id);
    setError("");
    try {
      await invoke(
        action === "check" ? "campus_monitor_check" : "campus_monitor_control",
        action === "check" ? { id: task.id } : { id: task.id, action },
      );
      if (!mounted.current) return;
      setConfirmDelete("");
      if (action === "delete" && editing === task.id) reset();
      await load(true);
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof Error
            ? reason.message
            : "任务状态尚未更新，请重试。",
        );
    } finally {
      mutation.current = false;
      if (mounted.current) setBusy("");
    }
  };
  return (
    <div className="campus-monitor-panel">
      {error && (
        <p role="alert" className="campus-monitor-error">
          {error}
        </p>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
        aria-label="跟踪任务设置"
      >
        <div className="campus-monitor-fields campus-monitor-primary-fields">
          <label>
            跟踪服务
            <select
              value={target}
              disabled={!!busy}
              onChange={(event) => {
                const next = event.target.value as Target;
                setTarget(next);
                setCampus("");
                setArea("");
                setRoom("");
                setGrant(false);
                setLocationReady(false);
                if (next === "library_space") setMode("notify");
              }}
            >
              <option value="library_seat">图书馆座位</option>
              <option value="library_space">图书馆研讨空间</option>
              <option value="meeting">学生中心会议室</option>
            </select>
          </label>
          <label>
            发现空位后
            <select
              value={mode}
              disabled={!!busy}
              onChange={(event) =>
                setMode(
                  target === "library_space"
                    ? "notify"
                    : (event.target.value as Mode),
                )
              }
            >
              <option value="notify">立即提醒我</option>
              {target !== "library_space" && (
                <option value="auto_book">按提前授权预约一次</option>
              )}
            </select>
          </label>
          <label>
            使用日期
            <V2DatePicker
              value={date}
              onChange={(value) => {
                setDate(value);
                setGrant(false);
                setLocationReady(false);
              }}
              label="使用日期"
              min={today()}
              disabled={!!busy}
              validationMessage="请选择今天或之后的日期。"
            />
          </label>
          <label>
            时间窗口开始
            <input
              type="text"
              pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
              placeholder="HH:mm"
              maxLength={5}
              value={start}
              required
              disabled={!!busy}
              onChange={(event) => setStart(event.target.value)}
            />
          </label>
          <label>
            时间窗口结束
            <input
              type="text"
              pattern="(?:[01][0-9]|2[0-3]):[0-5][0-9]"
              placeholder="HH:mm"
              maxLength={5}
              value={end}
              required
              disabled={!!busy}
              onChange={(event) => setEnd(event.target.value)}
            />
          </label>
          <label>
            使用时长（分钟）
            <input
              type="number"
              min={1}
              max={720}
              step={1}
              value={duration}
              disabled={!!busy}
              onChange={(event) => setDuration(event.target.value)}
              required
            />
          </label>
        </div>
        <CampusMonitorLocation
          target={target}
          date={date}
          profile={profile}
          campus={campus}
          area={area}
          room={room}
          disabled={!!busy}
          onChange={changeLocation}
          onReady={acceptLocationReady}
          onSummary={setLocationSummary}
          onCatalog={cacheCatalog}
        />
        <p className="campus-monitor-note">
          应用运行时每 {refresh || "60"} 秒检查。
        </p>
        {target === "library_space" && (
          <p className="campus-monitor-note">图书馆空间支持空闲提醒。</p>
        )}
        {mode === "auto_book" && (
          <div className="campus-monitor-grant">
            <p className="campus-monitor-scope">
              {date} · {start}—{end} · {duration || "60"} 分钟
              <br />
              {locationSummary}
            </p>
            <label>
              <input
                type="checkbox"
                checked={grant}
                disabled={
                  !!busy || !locationReady || readyScope !== locationScope
                }
                onChange={(event) => setGrant(event.target.checked)}
              />
              <span>授权按以上范围预约一次</span>
            </label>
          </div>
        )}
        <details className="campus-monitor-details">
          <summary>更多设置</summary>
          <div className="campus-monitor-fields">
            <label>
              检查间隔（秒）
              <input
                type="number"
                min={30}
                max={600}
                step={1}
                value={refresh}
                disabled={!!busy}
                onChange={(event) => setRefresh(event.target.value)}
                required
              />
            </label>
            {target === "meeting" && mode === "auto_book" && (
              <>
                <label>
                  联系电话
                  <input
                    type="tel"
                    value={phone}
                    maxLength={11}
                    disabled={!!busy}
                    onChange={(event) => setPhone(event.target.value)}
                  />
                </label>
                <label>
                  预约事由
                  <input
                    value={topic}
                    maxLength={200}
                    disabled={!!busy}
                    onChange={(event) => setTopic(event.target.value)}
                  />
                </label>
                <label className="campus-monitor-participants">
                  参会人
                  <textarea
                    value={participants}
                    maxLength={2000}
                    disabled={!!busy}
                    onChange={(event) => setParticipants(event.target.value)}
                    placeholder="账号:姓名，一行一人"
                    rows={3}
                  />
                </label>
              </>
            )}
          </div>
          {mode === "auto_book" && (
            <p className="campus-monitor-note">
              仅在以上范围提交一次；登录或必填信息缺失时等待补充，提交后以官方回执为准。
            </p>
          )}
        </details>
        <div className="campus-monitor-actions">
          <V2Button
            className="primary"
            type="submit"
            disabled={
              !!busy ||
              !locationReady ||
              readyScope !== locationScope ||
              (mode === "auto_book" && !grant)
            }
          >
            {editing ? (
              <Save size={14} aria-hidden="true" />
            ) : (
              <Plus size={14} aria-hidden="true" />
            )}
            {busy === "save"
              ? "正在保存"
              : editing
                ? "保存任务修改"
                : "创建跟踪任务"}
          </V2Button>
          {editing && (
            <V2Button
              className="v2-button-outline"
              disabled={!!busy}
              onClick={reset}
            >
              取消编辑
            </V2Button>
          )}
        </div>
      </form>
      <div className="campus-monitor-list-heading">
        <h4>我的跟踪任务</h4>
        <V2Button
          className="v2-button-outline"
          disabled={!!busy || loading}
          onClick={() => void load(true)}
        >
          <RefreshCw size={14} aria-hidden="true" />
          刷新任务
        </V2Button>
      </div>
      {loading ? (
        <p role="status">正在读取跟踪任务…</p>
      ) : error && tasks.length === 0 ? null : tasks.length === 0 ? (
        <p className="campus-monitor-note">还没有跟踪任务。</p>
      ) : (
        <CampusMonitorTasks
          tasks={tasks}
          positionLabel={positionLabel}
          busy={busy}
          confirmDelete={confirmDelete}
          setConfirmDelete={setConfirmDelete}
          onEdit={edit}
          onControl={control}
        />
      )}
      {lastRead && <p className="campus-monitor-read">更新于 {lastRead}</p>}
    </div>
  );
}

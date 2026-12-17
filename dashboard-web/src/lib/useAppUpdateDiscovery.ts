import { useCallback, useEffect, useRef, useState } from "react";
import { discoverUpdates } from "@/lib/api";
import type { UpdateCheckResult } from "@/lib/types";

export const UPDATE_DISCOVERY_INTERVAL_MS = 4 * 60 * 60 * 1000;
const REQUEST_TIMEOUT_MS = 45_000;

function validResult(value: UpdateCheckResult) {
  if (
    !value ||
    typeof value.current_version !== "string" ||
    typeof value.latest_version !== "string" ||
    value.current_version.length > 80 ||
    value.latest_version.length > 80 ||
    typeof value.update_available !== "boolean"
  ) {
    throw new Error("版本检查未返回有效结果，请稍后重新检查。");
  }
  return value;
}

export function useAppUpdateDiscovery() {
  const [result, setResult] = useState<UpdateCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(false);
  const generation = useRef(0);
  const pending = useRef(false);
  const nextCheck = useRef(0);
  const request = useRef<AbortController | null>(null);
  const run = useCallback(async (force = false) => {
    if (
      !mounted.current ||
      pending.current ||
      (!force && (document.hidden || Date.now() < nextCheck.current))
    )
      return;
    pending.current = true;
    const epoch = generation.current;
    const controller = new AbortController();
    request.current = controller;
    const timeout = window.setTimeout(
      () => controller.abort(),
      REQUEST_TIMEOUT_MS,
    );
    setChecking(true);
    setError("");
    try {
      const next = validResult(await discoverUpdates(controller.signal));
      if (!mounted.current || epoch !== generation.current) return;
      setResult(next);
      setError(next.discovery?.error?.message ?? "");
      const scheduled = Date.parse(next.discovery?.next_check_at ?? "");
      nextCheck.current =
        !next.discovery?.error &&
        Number.isFinite(scheduled) &&
        scheduled > Date.now()
          ? Math.min(scheduled, Date.now() + UPDATE_DISCOVERY_INTERVAL_MS)
          : Date.now() + UPDATE_DISCOVERY_INTERVAL_MS;
    } catch (reason) {
      if (mounted.current && epoch === generation.current) {
        setError(
          controller.signal.aborted
            ? "版本检查超时，请稍后重新检查。"
            : reason instanceof Error
              ? reason.message
              : "暂时无法检查新版本。",
        );
        nextCheck.current = Date.now() + UPDATE_DISCOVERY_INTERVAL_MS;
      }
    } finally {
      window.clearTimeout(timeout);
      if (request.current === controller) request.current = null;
      pending.current = false;
      if (mounted.current && epoch === generation.current) setChecking(false);
    }
  }, []);
  const refresh = useCallback(() => run(true), [run]);
  useEffect(() => {
    mounted.current = true;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const schedule = () => {
      if (disposed) return;
      clearTimeout(timer);
      timer = setTimeout(
        check,
        Math.max(
          1000,
          nextCheck.current > Date.now()
            ? nextCheck.current - Date.now()
            : UPDATE_DISCOVERY_INTERVAL_MS,
        ),
      );
    };
    const check = () => {
      void run().finally(schedule);
    };
    const foreground = () => {
      if (!document.hidden && Date.now() >= nextCheck.current) check();
    };
    // 在 effect 完成后开始，StrictMode 的重复装卸不会重复发起请求。
    timer = setTimeout(check, 0);
    window.addEventListener("focus", foreground);
    document.addEventListener("visibilitychange", foreground);
    return () => {
      disposed = true;
      mounted.current = false;
      generation.current += 1;
      clearTimeout(timer);
      request.current?.abort();
      window.removeEventListener("focus", foreground);
      document.removeEventListener("visibilitychange", foreground);
    };
  }, [run]);
  return { result, checking, error, refresh };
}

export type AppUpdateDiscovery = ReturnType<typeof useAppUpdateDiscovery>;

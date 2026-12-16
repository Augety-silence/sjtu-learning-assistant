import { useCallback, useEffect, useRef, useState } from "react";
import { getSettings } from "@/lib/api";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import type { OnboardingStatus } from "@/lib/onboarding";
import {
  readStartupGuideState,
  type StartupGuideState,
  saveStartupGuideState,
} from "@/lib/startupGuideState";
import type { SettingsStatus } from "@/lib/types";

export function useStartupGuide(
  onSettings: (settings: SettingsStatus) => void,
  verification?: OnboardingStatus,
) {
  const [progress, setProgress] = useState(readStartupGuideState);
  const progressRef = useRef(progress);
  const [visible, setVisible] = useState(false);
  const [credentials, setCredentials] = useState<{
    canvas: boolean | null;
    ai: boolean | null;
  }>({ canvas: null, ai: null });
  const [settingsError, setSettingsError] = useState<string | null>(null);
  const [settingsChecking, setSettingsChecking] = useState(false);
  const initialRead = useRef(true);
  const refreshRef = useRef<() => void>(() => {});
  const updateProgress = useCallback(
    (status: StartupGuideState["status"], step: number) => {
      const safeStep = Number.isFinite(step)
        ? Math.min(4, Math.max(1, Math.floor(step)))
        : 1;
      const next = { status, step: safeStep };
      progressRef.current = next;
      setProgress(next);
      saveStartupGuideState(next);
    },
    [],
  );
  useEffect(() => {
    let alive = true;
    let version = 0;
    const openInitially = (hasSavedCredential = false) => {
      if (!initialRead.current) return;
      initialRead.current = false;
      const saved = progressRef.current;
      if (saved?.status === "later") return;
      if (saved?.status !== "active" && hasSavedCredential) return;
      updateProgress("active", saved?.status === "active" ? saved.step : 1);
      setVisible(true);
    };
    const accept = (settings: SettingsStatus) => {
      const next = {
        canvas:
          !settings.credential_status_error &&
          typeof settings.canvas_token_saved === "boolean"
            ? settings.canvas_token_saved
            : null,
        ai:
          !settings.credential_status_error &&
          typeof settings.ai_key_saved === "boolean"
            ? settings.ai_key_saved
            : null,
      };
      setCredentials(next);
      setSettingsError(
        settings.credential_status_error ||
          (next.canvas === null || next.ai === null ? "配置状态未确认" : null),
      );
      onSettings(settings);
      openInitially(next.canvas === true || next.ai === true);
    };
    const read = () => {
      const request = ++version;
      setSettingsChecking(true);
      void getSettings()
        .then((settings) => {
          if (alive && request === version) accept(settings);
        })
        .catch((reason: unknown) => {
          if (alive && request === version) {
            setCredentials({ canvas: null, ai: null });
            setSettingsError(
              reason instanceof Error ? reason.message : "配置状态读取失败",
            );
            openInitially();
          }
        })
        .finally(() => {
          if (alive && request === version) setSettingsChecking(false);
        });
    };
    refreshRef.current = read;
    const refresh = (event: Event) => {
      const detail = (event as CustomEvent<Partial<SettingsStatus>>).detail;
      if (
        detail &&
        typeof detail.canvas_token_saved === "boolean" &&
        typeof detail.ai_key_saved === "boolean" &&
        typeof detail.theme_mode === "string"
      ) {
        ++version;
        setSettingsChecking(false);
        accept(detail as SettingsStatus);
      } else {
        read();
      }
    };
    read();
    window.addEventListener(SETTINGS_CHANGED_EVENT, refresh);
    return () => {
      alive = false;
      refreshRef.current = () => {};
      window.removeEventListener(SETTINGS_CHANGED_EVENT, refresh);
    };
  }, [onSettings, updateProgress]);
  const refresh = useCallback(() => refreshRef.current(), []);
  const open = () => {
    const step =
      progressRef.current?.status === "completed"
        ? 1
        : (progressRef.current?.step ?? 1);
    updateProgress("active", step);
    setVisible(true);
  };
  return {
    visible,
    progress,
    credentials,
    settingsError,
    settingsChecking,
    refresh,
    open,
    leave: () => {
      updateProgress("active", progressRef.current?.step ?? 1);
      setVisible(false);
    },
    onStepChange: (step: number) => updateProgress("active", step),
    dismiss: () => {
      updateProgress("later", progressRef.current?.step ?? 1);
      setVisible(false);
    },
    complete: () => {
      if (
        verification?.checks.browser.verified !== true ||
        verification.checks.canvas.verified !== true ||
        verification.checks.ai.verified !== true
      )
        return false;
      updateProgress("completed", 4);
      setVisible(false);
      return true;
    },
  };
}

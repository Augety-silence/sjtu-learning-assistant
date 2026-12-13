import { useCallback, useEffect, useRef, useState } from "react";
import { getSettings } from "@/lib/api";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";
import {
  readStartupGuideState,
  type StartupGuideState,
  saveStartupGuideState,
} from "@/lib/startupGuideState";
import type { SettingsStatus } from "@/lib/types";

export function useStartupGuide(
  onSettings: (settings: SettingsStatus) => void,
) {
  const [progress, setProgress] = useState(readStartupGuideState);
  const progressRef = useRef(progress);
  const [visible, setVisible] = useState(false);
  const [credentials, setCredentials] = useState<{
    canvas: boolean | null;
    ai: boolean | null;
  }>({ canvas: null, ai: null });
  const initialRead = useRef(true);
  const updateProgress = useCallback(
    (status: StartupGuideState["status"], step: number) => {
      const next = { status, step };
      progressRef.current = next;
      setProgress(next);
      saveStartupGuideState(next);
    },
    [],
  );
  useEffect(() => {
    let alive = true;
    let version = 0;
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
      onSettings(settings);
      if (initialRead.current) {
        initialRead.current = false;
        const saved = progressRef.current;
        if (
          saved?.status === "active" ||
          (!saved && next.canvas === false && next.ai === false)
        ) {
          updateProgress("active", saved?.step ?? 1);
          setVisible(true);
        }
      }
    };
    const read = () => {
      const request = ++version;
      void getSettings()
        .then((settings) => {
          if (alive && request === version) accept(settings);
        })
        .catch(() => {
          if (alive && request === version) {
            initialRead.current = false;
            setCredentials({ canvas: null, ai: null });
          }
        });
    };
    const refresh = (event: Event) => {
      const detail = (event as CustomEvent<Partial<SettingsStatus>>).detail;
      // 完整的保存回执可直接使用；只有刷新信号或部分回执时重读真实状态。
      if (
        detail &&
        typeof detail.canvas_token_saved === "boolean" &&
        typeof detail.ai_key_saved === "boolean" &&
        typeof detail.theme_mode === "string"
      ) {
        ++version;
        accept(detail as SettingsStatus);
      } else {
        read();
      }
    };
    read();
    window.addEventListener(SETTINGS_CHANGED_EVENT, refresh);
    return () => {
      alive = false;
      window.removeEventListener(SETTINGS_CHANGED_EVENT, refresh);
    };
  }, [onSettings, updateProgress]);
  const open = () => {
    const step =
      progressRef.current?.status === "completed"
        ? 1
        : (progressRef.current?.step ?? 1);
    updateProgress("active", step);
    setVisible(true);
  };
  const leave = () => {
    updateProgress("active", progressRef.current?.step ?? 1);
    setVisible(false);
  };
  return {
    visible,
    progress,
    credentials,
    open,
    leave,
    onStepChange: (step: number) => updateProgress("active", step),
    dismiss: () => {
      updateProgress("later", progressRef.current?.step ?? 1);
      setVisible(false);
    },
    complete: () => {
      updateProgress("completed", 7);
      setVisible(false);
    },
  };
}

import { LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  cancelDictation,
  finishDictation,
  startDictation,
  uploadDictation,
} from "@/lib/api";
import { uiClock } from "@/lib/uiClock";

type Capture = {
  nativeId?: string;
  recorder?: MediaRecorder;
  stream?: MediaStream;
  parts?: Blob[];
};
export function AIVoiceInput({
  onText,
  onStatus,
}: {
  onText: (text: string) => boolean | void;
  onStatus: (status: string) => void;
}) {
  const [state, setState] = useState<
    "idle" | "starting" | "recording" | "transcribing"
  >("idle");
  const [visible, setVisible] = useState(document.visibilityState !== "hidden");
  useEffect(() => {
    const refresh = () => setVisible(document.visibilityState !== "hidden");
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, []);
  const [seconds, setSeconds] = useState(0);
  const capture = useRef<Capture | null>(null);
  const revision = useRef(0);
  const textCallback = useRef(onText);
  const statusCallback = useRef(onStatus);
  textCallback.current = onText;
  statusCallback.current = onStatus;
  const stopTracks = (current: Capture | null) =>
    current?.stream?.getTracks().forEach((track) => track.stop());
  const cancel = () => {
    revision.current += 1;
    const current = capture.current;
    capture.current = null;
    if (current?.nativeId) void cancelDictation(current.nativeId).catch(fail);
    else {
      current?.recorder?.stop();
      stopTracks(current);
    }
    setState("idle");
    statusCallback.current("");
  };
  const cancelRef = useRef(cancel);
  cancelRef.current = cancel;
  useEffect(() => {
    if (state === "idle") return;
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.isComposing) {
        event.preventDefault();
        cancelRef.current();
      }
    };
    document.addEventListener("keydown", onEscape);
    return () => document.removeEventListener("keydown", onEscape);
  }, [state]);
  useEffect(
    () => () => {
      revision.current += 1;
      const current = capture.current;
      capture.current = null;
      if (current?.nativeId)
        void cancelDictation(current.nativeId).catch(() => undefined);
      if (current?.recorder?.state === "recording") current.recorder.stop();
      stopTracks(current);
    },
    [],
  );
  const fail = (reason: unknown) => {
    statusCallback.current(
      reason instanceof Error
        ? reason.message
        : "语音输入失败，请检查语音配置和麦克风权限。",
    );
    setState("idle");
  };
  const finish = async () => {
    const current = capture.current;
    if (!current) return;
    capture.current = null;
    const version = revision.current;
    setState("transcribing");
    statusCallback.current("");
    try {
      let result: { text: string };
      if (current.nativeId) result = await finishDictation(current.nativeId);
      else {
        const recorder = current.recorder;
        if (!recorder) throw new Error("录音未启动。");
        const blob = await new Promise<Blob>((resolve, reject) => {
          recorder.onerror = () => reject(new Error("录音中断，请重新开始。"));
          recorder.onstop = () =>
            resolve(new Blob(current.parts, { type: recorder.mimeType }));
          recorder.stop();
        });
        stopTracks(current);
        result = await uploadDictation(blob);
      }
      if (version !== revision.current) return;
      textCallback.current(result.text);
      setState("idle");
    } catch (reason) {
      if (version === revision.current) fail(reason);
    } finally {
      stopTracks(current);
    }
  };
  const finishRef = useRef(finish);
  finishRef.current = finish;
  useEffect(() => {
    if (state !== "recording") return;
    const timer = uiClock.setInterval(() => setSeconds((n) => n + 1), 1000);
    const limit = window.setTimeout(() => void finishRef.current(), 60_000);
    return () => {
      uiClock.clearInterval(timer);
      window.clearTimeout(limit);
    };
  }, [state]);
  const start = async () => {
    const version = ++revision.current;
    setState("starting");
    statusCallback.current("");
    try {
      let current: Capture;
      // WKWebView's file origin does not expose reliable getUserMedia. Use the App recorder.
      if (/Mac/.test(navigator.platform) && window.pywebview?.api) {
        const result = await startDictation();
        current = { nativeId: result.recording_id };
      } else {
        if (
          !navigator.mediaDevices?.getUserMedia ||
          typeof MediaRecorder === "undefined"
        )
          throw new Error(
            "此窗口不支持麦克风，请使用本地 App 或在语音配置中选择音频转写。",
          );
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: true,
        });
        try {
          const mimeType = [
            "audio/webm;codecs=opus",
            "audio/mp4",
            "audio/ogg;codecs=opus",
          ].find((type) => MediaRecorder.isTypeSupported(type));
          if (!mimeType)
            throw new Error("当前录音格式不受支持，请选择音频转写。");
          const recorder = new MediaRecorder(stream, { mimeType });
          current = { recorder, stream, parts: [] };
          recorder.ondataavailable = (event) => {
            if (event.data.size) current.parts?.push(event.data);
          };
          recorder.start(1000);
        } catch (reason) {
          stream.getTracks().forEach((track) => track.stop());
          throw reason;
        }
      }
      if (version !== revision.current) {
        if (current.nativeId) void cancelDictation(current.nativeId);
        else {
          current.recorder?.stop();
          stopTracks(current);
        }
        return;
      }
      capture.current = current;
      setSeconds(0);
      setState("recording");
    } catch (reason) {
      if (version === revision.current) fail(reason);
    }
  };
  return (
    <button
      type="button"
      className="ai-voice-button"
      data-voice-state={state}
      data-voice-visible={visible}
      aria-label={
        state === "recording"
          ? "停止录音并转写"
          : state === "starting"
            ? "正在启动录音"
            : state === "transcribing"
              ? "正在转写"
              : "语音输入"
      }
      aria-pressed={state === "recording"}
      aria-busy={state === "starting" || state === "transcribing"}
      aria-description={
        state === "recording"
          ? `录音 ${seconds} 秒，点击停止并转写，Escape 取消`
          : state !== "idle"
            ? "Escape 取消本次语音输入"
            : undefined
      }
      disabled={state === "starting" || state === "transcribing"}
      onClick={() => void (state === "recording" ? finish() : start())}
    >
      {state === "starting" || state === "transcribing" ? (
        <LoaderCircle className="ai-spin" />
      ) : (
        <svg
          className="ai-voice-wave"
          viewBox="0 0 24 24"
          fill="currentColor"
          aria-hidden="true"
        >
          <rect x="1" y="10" width="3" height="4" rx="1.5" />
          <rect x="6" y="6" width="3" height="12" rx="1.5" />
          <rect x="11" y="3" width="3" height="18" rx="1.5" />
          <rect x="16" y="8" width="3" height="8" rx="1.5" />
          <rect x="21" y="10" width="3" height="4" rx="1.5" />
        </svg>
      )}
    </button>
  );
}

import { LoaderCircle, Mic, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  cancelDictation,
  finishDictation,
  startDictation,
  uploadDictation,
} from "@/lib/api";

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
  const [seconds, setSeconds] = useState(0);
  const capture = useRef<Capture | null>(null);
  const revision = useRef(0);
  const textCallback = useRef(onText);
  const statusCallback = useRef(onStatus);
  textCallback.current = onText;
  statusCallback.current = onStatus;
  const stopTracks = (current: Capture | null) =>
    current?.stream?.getTracks().forEach((track) => track.stop());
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
    statusCallback.current("正在识别录音…");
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
      if (textCallback.current(result.text) !== false)
        statusCallback.current("识别文字已加入草稿，可编辑后发送。");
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
    const timer = window.setInterval(() => setSeconds((n) => n + 1), 1000);
    const limit = window.setTimeout(() => void finishRef.current(), 60_000);
    return () => {
      window.clearInterval(timer);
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
      statusCallback.current("录音中，停止后将发送到配置的语音接口识别。");
    } catch (reason) {
      if (version === revision.current) fail(reason);
    }
  };
  return (
    <>
      <button
        type="button"
        className="ai-voice-button"
        aria-label={state === "recording" ? "停止录音并转写" : "语音输入"}
        aria-pressed={state === "recording"}
        disabled={state === "starting" || state === "transcribing"}
        title={
          state === "recording"
            ? `录音 ${seconds} 秒，点击停止并转写`
            : "语音输入 · 使用设置中的语音接口"
        }
        onClick={() => void (state === "recording" ? finish() : start())}
      >
        {state === "starting" || state === "transcribing" ? (
          <LoaderCircle className="ai-spin" />
        ) : state === "recording" ? (
          <Square />
        ) : (
          <Mic />
        )}
      </button>
      {state === "recording" && (
        <button
          type="button"
          className="ai-voice-cancel"
          aria-label="取消录音"
          onClick={() => {
            revision.current += 1;
            const current = capture.current;
            capture.current = null;
            if (current?.nativeId)
              void cancelDictation(current.nativeId).catch(fail);
            else {
              current?.recorder?.stop();
              stopTracks(current);
            }
            setState("idle");
            statusCallback.current("录音已取消。");
          }}
        >
          取消
        </button>
      )}
    </>
  );
}

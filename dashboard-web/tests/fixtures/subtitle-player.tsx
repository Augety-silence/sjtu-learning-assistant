import "@/productionStyles";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { syncCaptionTrack, VideoCaptions } from "@/components/VideoCaptions";

function Player() {
  const ref = useRef<HTMLVideoElement>(null);
  const [sample, setSample] = useState<{ url: string; vtt: string; cues: { startMs: number; endMs: number; text: string }[] } | null>(null);
  const [subtitle, setSubtitle] = useState("");
  const [playing,setPlaying]=useState(false);
  const [currentTime,setCurrentTime]=useState(0);
  useEffect(() => {
    const load = async () => {
      const result = await window.pywebview.api.invoke("sample", {});
      if (result.ok) {
        setSample(result.data);
        setSubtitle(URL.createObjectURL(new Blob([result.data.vtt], { type: "text/vtt" })));
      }
    };
    if (window.pywebview?.api) void load();
    else window.addEventListener("pywebviewready", () => void load(), { once: true });
  }, []);
  return <main style={{ padding: "clamp(12px, 3vw, 20px)", width: "100%", minWidth: 0 }}><p>合成课程录像：点击播放后时间与字幕同步推进，播放器随窗口宽度缩放。</p><div className="video-player-shell" style={{ width: "100%", height: "auto", aspectRatio: "16/9", marginBlock: 12 }}>
    {sample && <><video ref={ref} style={{position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain"}} controls preload="metadata" src={sample.url} onPlay={()=>setPlaying(true)} onPause={()=>setPlaying(false)} onTimeUpdate={event=>setCurrentTime(event.currentTarget.currentTime)}>
      <track kind="subtitles" src={subtitle} srcLang="zh" label="中文字幕" default onLoad={() => ref.current && syncCaptionTrack(ref.current)} />
    </video><VideoCaptions videoRef={ref} cues={sample.cues} /></>}
  </div><output aria-label="播放状态">{playing?"播放中":"等待播放"} · {currentTime.toFixed(1)} 秒</output><button type="button" onClick={() => { if (ref.current) { ref.current.muted = true; void ref.current.play(); } }}>播放</button></main>;
}
createRoot(document.getElementById("root")!).render(<Player />);

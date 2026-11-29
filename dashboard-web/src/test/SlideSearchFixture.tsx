import { useState } from "react";
import { createRoot } from "react-dom/client";
import { FloatingDocumentPreview } from "@/components/FloatingDocumentPreview";
import { RichPreviewContent } from "@/components/RichPreviewContent";
import { ToastProvider } from "@/components/Toast";
import { VideosView } from "@/components/VideosView";
import { applyThemeMode } from "@/lib/theme";
import { MailComposeFixture } from "@/test/MailComposeFixture";
import videoUrl from "./assets/player-fixture.mp4";
import "@/index.css";
import "@/v2/design.css";
import "@/v2/features.css";
import "@/v2/video.css";
import "@/ui-2.css";

document.documentElement.dataset.uiRelease = "2";
applyThemeMode("light");
const lesson = {
  id: "synthetic-slides",
  title: "课件同步与字幕搜索验收",
  courseName: "合成课程",
  source: "video_space" as const,
  supportsSlidesPdf: true,
  supportsSubtitle: true,
  playbackUrl: videoUrl,
};
const vtt =
  "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n优化第一段\n\n00:00:02.000 --> 00:00:04.000\n优化第二段\n\n00:00:04.000 --> 00:00:08.000\n优化第三段\n";
function Fixture() {
  const [preview, setPreview] = useState(false);
  const [mailView, setMailView] = useState(false);
  return (
    <ToastProvider>
      <main
        style={{
          padding: 16,
          minHeight: "100vh",
          background: "var(--v2-bg)",
          color: "var(--v2-ink)",
        }}
      >
        <header style={{ display: "flex", gap: 16, marginBottom: 12 }}>
          <button type="button" onClick={() => setMailView(true)}>
            消息与发信验收
          </button>
          <button type="button" onClick={() => applyThemeMode("dark")}>
            深色验收
          </button>
          <button type="button" onClick={() => setPreview(true)}>
            文档预览验收
          </button>
        </header>
        {mailView ? (
          <MailComposeFixture />
        ) : (
          <VideosView
            videos={[lesson]}
            onLoadSubtitles={async () => ({
              subtitleVtt: vtt,
              subtitleStatus: "ready",
              subtitleMessage: "合成字幕",
            })}
            onLoadLearningSegments={async () => ({
              status: "empty",
              segments: [],
              document: {
                status: "ready",
                title: "已有课堂总结",
                content:
                  "# 已有课堂总结\n\n**优化理论**课堂 Markdown 可直接阅读。",
              },
            })}
            onSyncAllSubtitles={async () => {}}
            onLoadSlides={async () => ({
              status: "ready",
              message: "",
              pages: [
                { index: 0, timeMs: 1000 },
                { index: 1, timeMs: 2000 },
                { index: 2, timeMs: 4000 },
              ],
            })}
            onLoadSlideImage={async (_video, index) =>
              "data:image/svg+xml," +
              encodeURIComponent(
                `<svg xmlns="http://www.w3.org/2000/svg" width="960" height="600"><rect width="960" height="600" fill="${["#f3eadb", "#dfefeb", "#e7e7f2"][index]}"/><text x="120" y="220" font-size="72">课件第 ${index + 1} 页</text><text x="120" y="330" font-size="36">真实播放时间同步 · 合成资料</text></svg>`,
              )
            }
          />
        )}
        {preview && (
          <FloatingDocumentPreview
            title={"文档标题长度测试".repeat(12) + ".md"}
            onClose={() => setPreview(false)}
          >
            <RichPreviewContent
              kind="markdown"
              title="合成文档"
              content={"# 优化方法\n\n优化第一段\n\n优化第二段"}
            />
          </FloatingDocumentPreview>
        )}
      </main>
    </ToastProvider>
  );
}
createRoot(document.getElementById("root")!).render(<Fixture />);

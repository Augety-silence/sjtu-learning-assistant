import "./galleryAssetBase";
import "./galleryDiagnostics";
import playerFixture from "../../test/assets/player-fixture.mp4";
import { installPreviewEnvironment } from "./PreviewEnvironment";

/** 给本轮 Gallery 补齐原本依赖原生验收脚本的合成桥接；常规入口保持原行为。 */
function hostedByGallery() {
  let cursor: Window = window;
  for (let i = 0; i < 4; i++) {
    try {
      if (cursor.__SJTU_GALLERY__) return true;
      if (cursor.parent === cursor) return false;
      cursor = cursor.parent;
    } catch {
      return false;
    }
  }
  return false;
}
export const isGalleryFixture =
  hostedByGallery() || new URLSearchParams(location.search).has("gallery");
if (isGalleryFixture) {
  const environment = installPreviewEnvironment("overview", "light", "ready");
  // 旧专项夹具会替换自己的 pywebview mock；仅 Gallery 放开该字段。
  Object.defineProperty(window, "pywebview", {
    ...Object.getOwnPropertyDescriptor(window, "pywebview"),
    writable: true,
  });
  const bridge = environment.bridge;
  window.addEventListener("unload", environment.restore, { once: true });
  const api = {
    invoke: <T>(action: string, payload: Record<string, unknown> = {}) => {
      if (action === "sample")
        return Promise.resolve({
          ok: true,
          data: {
            url: playerFixture,
            vtt: "WEBVTT\n\n00:00:00.000 --> 00:00:03.000\n文本分类与误差分析\n\n00:00:03.000 --> 00:00:07.000\n固定划分并比较宏平均 F1\n",
            cues: [
              { startMs: 0, endMs: 3000, text: "文本分类与误差分析" },
              { startMs: 3000, endMs: 7000, text: "固定划分并比较宏平均 F1" },
            ],
          },
        });
      return bridge.invoke<T>(action, payload);
    },
    media: async () => playerFixture,
  };
  Object.assign(window.pywebview!, { api });
}

if (isGalleryFixture)
  window.addEventListener("load", () => {
    const samples = document.getElementById("control-samples");
    if (samples) samples.hidden = false;
  });

import { AnimatePresence } from "motion/react";
import { useEffect, useRef, useState } from "react";
import App from "@/App";
import { FilePreviewDialog } from "@/components/FilePreviewDialog";
import type { MaterialPreview, ThemeMode, ViewName } from "@/lib/types";
import { V2Button, V2Dialog } from "@/v2/primitives";
import {
  galleryLocalResourcePreview,
  getGalleryLocalResources,
} from "./galleryLocalResources";
import type { PreviewScenario } from "./PreviewBridge";
import { PreviewEnvironment } from "./PreviewEnvironment";
import "./ProductPreview.css";

function PreviewOperations() {
  const [preview, setPreview] = useState<MaterialPreview | null>(null);
  const [picker, setPicker] = useState(false);
  const [feedback, setFeedback] = useState("");
  const pending = useRef<((id: string | null) => void) | null>(null);
  const closePicker = (id: string | null) => {
    const resolve = pending.current;
    pending.current = null;
    setPicker(false);
    resolve?.(id);
  };
  useEffect(() => {
    const previous = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__;
    window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__ = () =>
      new Promise((resolve) => {
        pending.current?.(null);
        pending.current = resolve;
        setPicker(true);
      });
    const resource = (event: Event) => {
      const id = (event as CustomEvent<{ id: string }>).detail.id;
      const value = galleryLocalResourcePreview(id);
      if (value) setPreview(value);
      else setFeedback("该本机文件未读取，无法打开预览，请重试导出。");
    };
    const open = (event: Event) =>
      setPreview(
        (event as CustomEvent<{ preview: MaterialPreview }>).detail.preview,
      );
    const urls = new Set<string>();
    const exportFile = (event: Event) => {
      try {
        const detail = (
          event as CustomEvent<{
            name: string;
            data_url?: string;
            dataUrl?: string;
            mime: string;
          }>
        ).detail;
        const source = detail.data_url || detail.dataUrl || "";
        const comma = source.indexOf(",");
        if (comma < 0) throw new Error("文件字节缺失。");
        const binary = source.slice(0, comma).includes(";base64")
          ? atob(source.slice(comma + 1))
          : decodeURIComponent(source.slice(comma + 1));
        const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
        const url = URL.createObjectURL(
          new Blob([bytes], { type: detail.mime }),
        );
        urls.add(url);
        const a = document.createElement("a");
        a.href = url;
        a.download = detail.name;
        a.dataset.showcaseLink = "true";
        document.body.append(a);
        a.click();
        a.remove();
        setFeedback(
          `已发起下载：${detail.name}（${bytes.length.toLocaleString()} 字节），请查看浏览器下载列表。`,
        );
      } catch (error) {
        setFeedback(
          error instanceof Error ? error.message : "导出失败，请重试。",
        );
      }
    };
    window.addEventListener("sjtu-gallery-resource-preview", resource);
    window.addEventListener("sjtu-gallery-artwork-open", open);
    window.addEventListener("sjtu-gallery-artwork-export", exportFile);
    return () => {
      pending.current?.(null);
      pending.current = null;
      window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__ = previous;
      window.removeEventListener("sjtu-gallery-resource-preview", resource);
      window.removeEventListener("sjtu-gallery-artwork-open", open);
      window.removeEventListener("sjtu-gallery-artwork-export", exportFile);
      for (const url of urls) URL.revokeObjectURL(url);
    };
  }, []);
  const bundle = getGalleryLocalResources();
  return (
    <>
      <AnimatePresence>
        {preview && (
          <FilePreviewDialog
            key={preview.name}
            preview={preview}
            onClose={() => setPreview(null)}
          />
        )}
      </AnimatePresence>
      {picker && (
        <V2Dialog
          title="选择已读取的本机学习文件"
          onClose={() => closePicker(null)}
        >
          <p>
            文件来自本机学习目录，保留原始字节。选择和提交只作用于当前演示。
          </p>
          <div className="gallery-resource-picker">
            {bundle?.resources.map((file) => (
              <V2Button key={file.id} onClick={() => closePicker(file.id)}>
                <strong>{file.name}</strong>
                <span>
                  {file.course} · {(file.bytes / 1024).toFixed(1)} KB
                </span>
              </V2Button>
            ))}
          </div>
          {bundle?.errors.map((file) => (
            <p role="alert" key={file.id}>
              {file.name}：{file.message}
            </p>
          ))}
          {!bundle?.resources.length && (
            <p role="alert">本次HTML没有嵌入实际学习文件。</p>
          )}
          <V2Button onClick={() => closePicker(null)}>取消选择文件</V2Button>
        </V2Dialog>
      )}
      {feedback && (
        <V2Dialog title="文件操作反馈" onClose={() => setFeedback("")}>
          <p role="status">{feedback}</p>
          <V2Button onClick={() => setFeedback("")}>关闭反馈</V2Button>
        </V2Dialog>
      )}
    </>
  );
}
/** 完整生产 App；所有演示写入均隔离在当前iframe内存。 */
export function ProductPreview({
  view = "overview",
  theme = "light",
  scenario = "ready",
  reducedMotion = "always",
}: {
  view?: ViewName;
  theme?: ThemeMode;
  scenario?: PreviewScenario;
  reducedMotion?: "always" | "user";
}) {
  return (
    <div className="sjtu-product-preview">
      <PreviewEnvironment
        key={`${view}:${theme}:${scenario}`}
        view={view}
        theme={theme}
        scenario={scenario}
        reducedMotion={reducedMotion}
      >
        <App />
        <PreviewOperations />
      </PreviewEnvironment>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";

type SourceRequest = { input: string | null; mime: string };
type LocalSource = { request: SourceRequest; url: string };

/** 每个预览持有自己的 Blob；切换或关闭后取消解码并释放原生资源。 */
export function useLocalPreviewSource(
  input: string | null,
  mime: string,
): string | null {
  const request = useMemo(() => ({ input, mime }), [input, mime]);
  const [source, setSource] = useState<LocalSource | null>(null);
  useEffect(() => {
    const { input, mime } = request;
    if (!input) {
      setSource(null);
      return;
    }
    const controller = new AbortController();
    let ownedUrl: string | null = null;
    const publish = (url: string) => {
      if (!controller.signal.aborted) setSource({ request, url });
    };
    // Blob URL 避免 Windows WebView2 的 data URL 长度限制，异步解码可保持关闭可用。
    const header = input.slice(0, input.indexOf(",") + 1).toLowerCase();
    if (
      header.startsWith("data:") &&
      header.slice(5).split(";", 1)[0] === mime.toLowerCase() &&
      /;base64,$/.test(header) &&
      typeof fetch === "function" &&
      typeof URL.createObjectURL === "function"
    ) {
      void fetch(input, { signal: controller.signal })
        .then((response) => response.blob())
        .then((blob) => {
          if (controller.signal.aborted) return;
          ownedUrl = URL.createObjectURL(new Blob([blob], { type: mime }));
          publish(ownedUrl);
        })
        .catch(() => publish(input));
    } else {
      publish(input);
    }
    return () => {
      controller.abort();
      if (ownedUrl) URL.revokeObjectURL(ownedUrl);
    };
  }, [request]);
  return source?.request === request ? source.url : null;
}

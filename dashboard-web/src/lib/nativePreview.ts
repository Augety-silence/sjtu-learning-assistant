import { selectPreviewer } from "@/lib/previewerRegistry";
import type { MaterialPreview } from "@/lib/types";

type PreviewOf<K extends MaterialPreview["kind"]> = Extract<
  MaterialPreview,
  { kind: K }
>;

/** 按桌面服务已解析的内容分发；文件名只细分已提取的文本。 */
export type NativePreview =
  | {
      renderer: "spreadsheet";
      label: "Excel";
      content: PreviewOf<"spreadsheet">;
    }
  | { renderer: "office"; label: "Word" | "PPT"; content: PreviewOf<"office"> }
  | { renderer: "pdf"; label: "PDF"; content: PreviewOf<"pdf"> }
  | { renderer: "image"; label: "图片"; content: PreviewOf<"image"> }
  | {
      renderer: "markdown" | "code" | "text";
      label: "Markdown" | "代码" | "文本";
      content: PreviewOf<"text">;
    };

export function resolveNativePreview(content: MaterialPreview): NativePreview {
  switch (content.kind) {
    case "spreadsheet":
      return { renderer: "spreadsheet", label: "Excel", content };
    case "office":
      return {
        renderer: "office",
        label: content.format === "docx" ? "Word" : "PPT",
        content,
      };
    case "pdf":
      return { renderer: "pdf", label: "PDF", content };
    case "image":
      return { renderer: "image", label: "图片", content };
    case "text": {
      const selected = /(?:\.md| · MD)$/i.test(content.name)
        ? "markdown"
        : selectPreviewer("text/plain", content.name);
      if (selected === "markdown")
        return { renderer: "markdown", label: "Markdown", content };
      if (selected === "code")
        return { renderer: "code", label: "代码", content };
      // 转写正文可能沿用 PDF/Office 文件名；它仍是可阅读的文本。
      return { renderer: "text", label: "文本", content };
    }
  }
}

export function nativePreviewIdentity(preview: NativePreview): string | null {
  const content = preview.content;
  switch (content.kind) {
    case "spreadsheet":
    case "text":
      return null;
    case "office":
      return `office:${content.format}:${content.data_url}`;
    default:
      return `${content.kind}:${content.data_url}`;
  }
}

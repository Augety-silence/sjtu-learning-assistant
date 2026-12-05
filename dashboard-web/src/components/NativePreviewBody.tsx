import { OfficePreview } from "@/components/OfficePreview";
import { PdfSearchPreview } from "@/components/PdfSearchPreview";
import { RichPreviewContent } from "@/components/RichPreviewContent";
import { SpreadsheetPreview } from "@/components/SpreadsheetPreview";
import type { NativePreview } from "@/lib/nativePreview";

/** 普通窗口与自由悬浮窗口共用同一内容入口。 */
export function NativePreviewBody({
  preview,
  pdfSource,
  onReady,
}: {
  preview: NativePreview;
  pdfSource: string | null;
  onReady?: () => void;
}) {
  switch (preview.renderer) {
    case "spreadsheet":
      return <SpreadsheetPreview content={preview.content} onReady={onReady} />;
    case "office":
      return (
        <OfficePreview
          key={`${preview.content.format}:${preview.content.data_url}`}
          dataUrl={preview.content.data_url}
          format={preview.content.format}
          title={preview.content.name}
          note={preview.content.note}
          onReady={onReady}
        />
      );
    case "pdf":
      return pdfSource ? (
        <PdfSearchPreview
          sourceUrl={pdfSource}
          title={preview.content.name}
          pages={preview.content.search_pages}
          note={preview.content.search_note}
          onReady={onReady}
        />
      ) : null;
    case "image":
      return (
        <RichPreviewContent
          kind="image"
          title={preview.content.name}
          sourceUrl={preview.content.data_url}
          alt={preview.content.name}
        />
      );
    default:
      return (
        <RichPreviewContent
          kind={preview.renderer}
          title={preview.content.name}
          content={preview.content.text}
        />
      );
  }
}

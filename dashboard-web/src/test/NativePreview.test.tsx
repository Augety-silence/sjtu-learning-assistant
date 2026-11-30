// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { FilePreviewContent } from "@/components/FilePreviewDialog";
import {
  nativePreviewIdentity,
  resolveNativePreview,
} from "@/lib/nativePreview";
import { cleanup, render, screen } from "@/test/render";

afterEach(cleanup);

describe("桌面预览内容分发", () => {
  it("Office 使用独立内容类型，标签和资源身份保留格式", () => {
    const word = resolveNativePreview({
      kind: "office",
      format: "docx",
      name: "课件.pptx",
      data_url: "same-data",
    });
    const ppt = resolveNativePreview({
      kind: "office",
      format: "pptx",
      name: "课件.docx",
      data_url: "same-data",
    });
    expect(word.renderer).toBe("office");
    expect(word.label).toBe("Word");
    expect(ppt.label).toBe("PPT");
    expect(nativePreviewIdentity(word)).not.toBe(nativePreviewIdentity(ppt));
  });

  it("沿用 PDF/Office 名称的转写正文仍可阅读", () => {
    render(
      <FilePreviewContent
        preview={{ kind: "text", name: "课程.pdf", text: "转写正文" }}
      />,
    );
    expect(screen.getByText("转写正文")).toBeTruthy();
    expect(
      screen.queryByText("你仍可关闭预览，并在资料列表中打开或下载该文件。"),
    ).toBeNull();
    expect(
      resolveNativePreview({ kind: "text", name: "课件.docx", text: "正文" })
        .renderer,
    ).toBe("text");
  });

  it("使用服务解析的图片类型，避免扩展名覆盖内容", () => {
    render(
      <FilePreviewContent
        preview={{
          kind: "image",
          name: "预览副本.docx",
          data_url: "data:image/png;base64,test",
        }}
      />,
    );
    expect(screen.getByRole("img", { name: "预览副本.docx" })).toBeTruthy();
  });

  it("Markdown 与代码仍采用对应的文本展示", () => {
    expect(
      resolveNativePreview({ kind: "text", name: "转写 · MD", text: "# 标题" })
        .renderer,
    ).toBe("markdown");
    expect(
      resolveNativePreview({ kind: "text", name: "例子.py", text: "print(1)" })
        .renderer,
    ).toBe("code");
    expect(
      resolveNativePreview({ kind: "text", name: "无扩展名", text: "正文" })
        .renderer,
    ).toBe("text");
  });
});

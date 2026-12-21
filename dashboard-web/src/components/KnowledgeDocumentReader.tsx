import { type RefObject, useMemo } from "react";
import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { ContentSearch, useSearchHighlight } from "@/components/ContentSearch";
import { Button } from "@/components/ui/Button";
import type { CompiledKnowledgePage } from "@/lib/types";
import "@/components/knowledge-reading.css";

export function KnowledgeDocumentReader({
  page,
  reading,
  position,
  onContinue,
  onSource,
}: {
  page: CompiledKnowledgePage | null;
  reading: boolean;
  position: { ref: RefObject<HTMLDivElement | null>; onScroll: () => void };
  onContinue: () => void;
  onSource?: (id: string) => void;
}) {
  return (
    <ContentSearch
      resetKey={page?.id}
      className="knowledge-reader-search"
      note={
        page?.next_offset != null
          ? "搜索已加载正文，继续阅读后会包含后续内容。"
          : undefined
      }
    >
      <KnowledgeDocumentBody
        page={page}
        reading={reading}
        position={position}
        onContinue={onContinue}
        onSource={onSource}
      />
    </ContentSearch>
  );
}

function KnowledgeDocumentBody({
  page,
  reading,
  position,
  onContinue,
  onSource,
}: Parameters<typeof KnowledgeDocumentReader>[0]) {
  const highlight = useSearchHighlight();
  const sources = useMemo(
    () => [...new Set(page?.source_ids ?? [])],
    [page?.source_ids],
  );
  const markdown = useMemo(() => {
    const text =
      page?.offset === 0
        ? page.text.replace(/^---\r?\n[\s\S]*?\r?\n---\r?\n/, "")
        : (page?.text ?? "");
    return text.replace(
      /\[source:([a-zA-Z0-9_-]{8,64})\]/g,
      (_match, id: string) => {
        const index = sources.indexOf(id);
        return index >= 0
          ? `[来源 ${index + 1}](#knowledge-source-${index + 1})`
          : "［来源待核］";
      },
    );
  }, [page?.text, page?.offset, sources]);
  return (
    <div
      ref={position.ref}
      onScroll={position.onScroll}
      className="compiled-knowledge-reader"
      aria-label="Markdown 正文预览"
      tabIndex={0}
    >
      {page && (
        <>
          {page.error && (
            <p role="alert">
              尚未完成：{page.error} 当前显示已保存原文，不是完整知识稿。
            </p>
          )}
          <div className="rich-preview-markdown">
            <ReactMarkdown
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[
                [
                  rehypeKatex,
                  {
                    trust: false,
                    throwOnError: false,
                    maxExpand: 1000,
                    maxSize: 10,
                  },
                ],
                highlight,
              ]}
              skipHtml
              components={{
                img: ({ alt }) => (
                  <span>［{alt || "页图"}：请在结果目录查看］</span>
                ),
                a: ({ children, href }) => {
                  const source = href?.match(/^#knowledge-source-(\d+)$/);
                  if (source) {
                    const index = Number(source[1]) - 1;
                    return (
                      <a
                        href={href}
                        className="knowledge-source-citation"
                        onClick={(event) => {
                          if (onSource && sources[index]) {
                            event.preventDefault();
                            onSource(sources[index]);
                          }
                        }}
                      >
                        {children}
                      </a>
                    );
                  }
                  return href?.startsWith("#") ? (
                    <a href={href}>{children}</a>
                  ) : (
                    <span>{children}</span>
                  );
                },
                h1: ({ children }) => (
                  <h1
                    id={String(children)
                      .replace(/[–—]/g, "-")
                      .replace(/\s+/g, "-")}
                  >
                    {children}
                  </h1>
                ),
              }}
            >
              {markdown}
            </ReactMarkdown>
          </div>
          {!!sources.length && (
            <section className="knowledge-source-list" aria-label="引用来源">
              <h2>引用来源</h2>
              <ol>
                {sources.map((id, index) => (
                  <li key={id} id={`knowledge-source-${index + 1}`}>
                    {onSource ? (
                      <button
                        type="button"
                        className="knowledge-source-link"
                        onClick={() => onSource(id)}
                      >
                        查看来源 {index + 1}
                      </button>
                    ) : (
                      <span>来源 {index + 1}</span>
                    )}
                  </li>
                ))}
              </ol>
            </section>
          )}
          {page.next_offset != null && (
            <Button
              variant="outline"
              disabled={reading}
              onClick={() => onContinue()}
            >
              继续阅读
            </Button>
          )}
        </>
      )}
    </div>
  );
}

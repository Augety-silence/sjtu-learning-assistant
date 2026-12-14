import {
  Children,
  Component,
  isValidElement,
  memo,
  type ReactNode,
} from "react";
import ReactMarkdown from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { remarkExecutionStrong } from "@/lib/executionMarkdown";
import { parseMessageLink } from "@/lib/messageLink";
import { rehypeStreamFade, type useStreamFade } from "@/lib/streamReveal";

function safeMarkdownUrl(url: string, key: string) {
  const value = url.trim();
  if (key === "href" && parseMessageLink(value)) return value;
  if (key === "href" && /^(https?:\/\/|mailto:)/i.test(value)) return value;
  if (key !== "href" && /^https?:\/\//i.test(value)) return value;
  return null;
}

// 旧 WKWebView 不支持 GFM 自动链接内部的 lookbehind，降级 CommonMark。
export function safeRemarkPlugins() {
  try {
    new RegExp("(?<=a)b");
    return [remarkGfm];
  } catch {
    return [];
  }
}
const remarkPlugins = safeRemarkPlugins();
const executionPlugins = [...remarkPlugins, remarkExecutionStrong];

// 不把超长正文、密集代码行或极深引用反复送入递归解析器；原文始终可读。
export function shouldUseMarkdownSource(content: string) {
  if (content.length > 24000) return true;
  let lines = 1;
  for (const char of content) {
    if (char === "\n" && ++lines > 400) return true;
  }
  return /^(?: {0,3}>[ \t]?){64}/m.test(content) || /^ {256}/m.test(content);
}

function MarkdownSource({
  content,
  reason,
}: {
  content: string;
  reason: string;
}) {
  return (
    <>
      <p role="status">{reason}</p>
      <details>
        <summary>展开原文（共 {content.length} 字）</summary>
        <pre>{content}</pre>
      </details>
    </>
  );
}

class MarkdownBoundary extends Component<
  { content: string; children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <MarkdownSource
        content={this.props.content}
        reason="此段内容暂时无法格式化，展开原文可继续阅读。"
      />
    ) : (
      this.props.children
    );
  }
}

function NumberedCodeBlock({ children }: { children?: ReactNode }) {
  const child = Children.count(children) === 1 ? Children.only(children) : null;
  if (!isValidElement<{ children?: ReactNode; className?: string }>(child))
    return <pre>{children}</pre>;
  const source = String(child.props.children ?? "").replace(/\n$/, "");
  return (
    <pre className="ai-code-with-lines">
      <code className={child.props.className}>
        {source.split("\n").map((line, index) => (
          <span className="ai-code-line" key={`${index}-${line}`}>
            <span className="ai-code-line-number" aria-hidden="true">
              {index + 1}
            </span>
            <span>{line || " "}</span>
          </span>
        ))}
      </code>
    </pre>
  );
}

// 主答案和执行说明共用相同的清洗、链接和远程图片规则。
export const MessageMarkdown = memo(function MessageMarkdown({
  content,
  showCodeLineNumbers = false,
  clip = false,
  fade = null,
  execution = false,
}: {
  content: string;
  showCodeLineNumbers?: boolean;
  clip?: boolean;
  fade?: ReturnType<typeof useStreamFade>;
  execution?: boolean;
}) {
  if (shouldUseMarkdownSource(content))
    return (
      <div className="ai-markdown">
        <MarkdownSource
          content={content}
          reason="内容较长或层级较多，展开原文可阅读全部内容。"
        />
      </div>
    );
  const markdown = (
    <MarkdownBoundary content={content}>
      <ReactMarkdown
        remarkPlugins={execution ? executionPlugins : remarkPlugins}
        rehypePlugins={
          fade ? [rehypeSanitize, [rehypeStreamFade, fade]] : [rehypeSanitize]
        }
        urlTransform={safeMarkdownUrl}
        components={{
          a: ({ node: _node, ...props }) =>
            parseMessageLink(props.href ?? "") ? (
              <a
                {...props}
                onClick={(event) => {
                  event.preventDefault();
                  window.dispatchEvent(
                    new CustomEvent("sjtu-open-message", {
                      detail: props.href,
                    }),
                  );
                }}
              />
            ) : (
              <a {...props} target="_blank" rel="noreferrer" />
            ),
          // 不自动请求模型输出中的图片地址，避免资料通过 URL 外泄。
          img: ({ src, alt }) => (
            <span title={typeof src === "string" ? src : undefined}>
              [图片：{alt || "外部图片"}]
            </span>
          ),
          table: ({ node: _node, ...props }) => (
            <div
              className="ai-markdown-table"
              role="region"
              aria-label="表格内容"
              tabIndex={0}
            >
              <table {...props} />
            </div>
          ),
          ...(showCodeLineNumbers
            ? {
                pre: ({ node: _node, children }) => (
                  <NumberedCodeBlock>{children}</NumberedCodeBlock>
                ),
              }
            : {}),
        }}
      >
        {content}
      </ReactMarkdown>
    </MarkdownBoundary>
  );
  return (
    <div className="ai-markdown">
      {clip ? <div className="ai-markdown-clip">{markdown}</div> : markdown}
    </div>
  );
});

import { LibraryBig } from "lucide-react";
import { useState } from "react";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { getKnowledgeMCPConfig } from "@/lib/api";

export function KnowledgeMCPConnection() {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState("");
  const [error, setError] = useState("");
  const [tools, setTools] = useState<string[]>([]);
  return (
    <>
      <div
        className="extension-row knowledge-mcp-service"
        data-service-id="sjtu-knowledge"
      >
        <LibraryBig size={19} aria-hidden="true" />
        <button
          className="extension-row-info"
          aria-label="课程知识库服务配置"
          type="button"
          onClick={async () => {
            setOpen(true);
            setError("");
            setConfig("");
            try {
              const result = await getKnowledgeMCPConfig();
              if (!result.read_only)
                throw new Error("课程知识库服务的只读配置无效。");
              setTools(result.tools);
              setConfig(
                JSON.stringify(
                  {
                    mcpServers: {
                      "sjtu-knowledge": {
                        command: result.command,
                        args: result.args,
                        ...(result.env ? { env: result.env } : {}),
                      },
                    },
                  },
                  null,
                  2,
                ),
              );
            } catch (reason) {
              setError(
                reason instanceof Error ? reason.message : "连接配置读取失败",
              );
            }
          }}
        >
          <strong>课程知识库</strong>
          <span>本机 stdio · 只读 · 按需启动</span>
        </button>
      </div>
      {open && (
        <ExtensionConfigDialog
          title="课程知识库 MCP"
          onClose={() => setOpen(false)}
        >
          <div className="knowledge-mcp-config">
            <p>客户端连接后按需启动，提供本机课程知识库的只读检索。</p>
            {error ? (
              <p role="alert">{error}</p>
            ) : config ? (
              <>
                <div
                  className="extension-tool-list"
                  aria-label="课程知识库只读工具"
                >
                  {tools.map((name) => (
                    <div className="extension-tool" key={name}>
                      <code>{name}</code>
                      <span>只读</span>
                    </div>
                  ))}
                </div>
                <textarea
                  aria-label="课程知识库 MCP 配置"
                  value={config}
                  readOnly
                  rows={12}
                />
              </>
            ) : (
              <p role="status">正在读取配置…</p>
            )}
          </div>
        </ExtensionConfigDialog>
      )}
    </>
  );
}

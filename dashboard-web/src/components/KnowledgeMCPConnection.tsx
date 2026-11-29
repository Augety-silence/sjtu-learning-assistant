import { useState } from "react";
import { ExtensionConfigDialog } from "@/components/ExtensionConfigDialog";
import { getKnowledgeMCPConfig } from "@/lib/api";

export function KnowledgeMCPConnection() {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState("");
  const [error, setError] = useState("");
  return (
    <>
      <button
        type="button"
        onClick={async () => {
          setOpen(true);
          setError("");
          setConfig("");
          try {
            const result = await getKnowledgeMCPConfig();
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
        连接课程知识库
      </button>
      {open && (
        <ExtensionConfigDialog
          title="课程知识库 MCP"
          onClose={() => setOpen(false)}
        >
          <p>将只读课程知识库连接到其他 AI 客户端。</p>
          {error ? (
            <p role="alert">{error}</p>
          ) : config ? (
            <textarea
              aria-label="课程知识库 MCP 配置"
              value={config}
              readOnly
              rows={12}
            />
          ) : (
            <p role="status">正在读取配置…</p>
          )}
        </ExtensionConfigDialog>
      )}
    </>
  );
}

import { useState } from "react";
import { AIChatMessageBubble } from "@/components/AIChatMessageBubble";
import { AIChatTracePanel } from "@/components/AIChatTracePanel";
import { Button } from "../components/Button";
import { createProductData } from "./fixtures";

export function BusinessAIExample({
  fileChange = false,
  activityOnly = false,
}: {
  fileChange?: boolean;
  activityOnly?: boolean;
}) {
  const [activity, setActivity] = useState(activityOnly);
  const session = createProductData().aiSession;
  const trace = session.traces![0];
  const message = session.messages[1];
  if (fileChange) {
    const proposal = {
      tool_name: "propose_file_change",
      phase: "model" as const,
      status: "ok" as const,
      arguments_summary: { path: "08_Skills/arxiv-guide.md" },
      result_summary: { change_id: "a".repeat(32), added: 32, removed: 0 },
    };
    message.content = "已生成学习笔记的修改提议，请查看差异。";
    message.tool_runs = [proposal];
    trace.tool_runs = [proposal];
  }
  return (
    <div className="sjtu-business-ai">
      <div>
        {!activityOnly && (
          <AIChatMessageBubble
            message={message}
            trace={trace}
            agentName="综合助手"
            onOpenActivity={() => setActivity(true)}
            onRevealAttachment={() => {}}
            showCodeLineNumbers={false}
          />
        )}
        {!activity && (
          <Button variant="outline" onClick={() => setActivity(true)}>
            查看执行轨迹
          </Button>
        )}
      </div>
      {activity && (
        <AIChatTracePanel
          open
          onClose={() => setActivity(false)}
          preset={null}
          traces={[trace]}
          busy={false}
          runningTaskId={null}
        />
      )}
    </div>
  );
}

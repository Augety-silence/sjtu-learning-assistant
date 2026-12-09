// 2.0 全页面视觉夹具的示例数据，生产入口不引用本文件。
const now = new Date().toISOString();
export function extraProductData(action: string): unknown {
  if (action === "markdown_sync_progress")
    return {
      courses: {
        total: 210,
        completed: 189,
        pending: 18,
        failed: 3,
        ai_completed: 152,
        ai_failed: 3,
        issues: [{ name: "第三章课件.pdf", code: "network" }],
        truncated: false,
      },
      transcripts: {
        total: 76,
        completed: 76,
        pending: 0,
        failed: 0,
        ai_completed: 65,
        ai_failed: 0,
        issues: [],
        truncated: false,
      },
      automatic: true,
      ai_ready: true,
      current: {
        status: "running",
        phase: "local_text",
        current_file: "课程讲义.pdf",
      },
      updated_at: new Date().toISOString(),
    };
  if (action === "sync_automation_status")
    return { enabled: true, interval_seconds: 900 };
  if (action === "knowledge_mcp_config")
    return {
      command: "SJTU Learning Assistant",
      args: ["--knowledge-mcp-stdio"],
      read_only: true,
      transport: "stdio",
      tools: ["search_compiled_knowledge"],
    };
  if (action === "course_markdown_status")
    return {
      enabled: true,
      status: "running",
      output_root: "课程知识库",
      daily_limit: 300,
      calls_today: 12,
      total: 38,
      completed: 32,
      pending: 4,
      failed: 2,
      issues: ["2 个产物等待手动重试"],
    };
  if (action === "provider_usage_summary")
    return {
      periods: Object.fromEntries(
        ["today", "week", "all"].map((key) => [
          key,
          {
            calls: 0,
            metrics: Object.fromEntries(
              ["input", "output", "cache", "total"].map((metric) => [
                metric,
                { tokens: 0, reported_calls: 0, missing_calls: 0 },
              ]),
            ),
          },
        ]),
      ),
      first_recorded_at: null,
      timezone: "Asia/Shanghai",
      scope: "local",
    };
  if (action === "ai_workspace_status")
    return {
      configured: true,
      available: true,
      name: "学习工作区",
      path: null,
      reason: null,
    };
  if (action === "course_catalog")
    return {
      count: 1,
      complete: true,
      refreshed_at: now,
      terms: [
        {
          id: "term-1",
          name: "2026 秋",
          courses: [
            {
              id: "1001",
              name: "文本分析与大模型",
              current: true,
              access: "available",
            },
          ],
        },
      ],
    };
  return undefined;
}

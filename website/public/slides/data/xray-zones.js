/**
 * P10 业务层透视（上）可编辑热区与底层 SQLite / 内嵌浏览器联动映射
 */
window.XRAY_ZONES = [
  {
    id: 1,
    badge: "①",
    color: "blue",
    title: "左侧能力与会话栏",
    support: "技能权限清单 + 会话任务列表",
    tables: "agent_presets · ai_chat_sessions · ai_tasks",
    desc: "限定助手可用工具边界，持久化全部历史对话与后台任务。"
  },
  {
    id: 2,
    badge: "②",
    color: "red",
    title: "顶部提问指令栏",
    support: "消息记录 + 会话级附件池",
    tables: "ai_chat_messages · ai_chat_message_attachments",
    desc: "提问与 Word/PDF 严格绑定当前会话，按预算脱敏提取不串用。"
  },
  {
    id: 3,
    badge: "③",
    color: "red",
    title: "中部流式推理与工具回执",
    support: "独立任务账本 + 增量事件流 + 轨迹",
    tables: "ai_tasks · ai_task_events · ai_agent_traces",
    desc: "每步工具调用与回执按序落盘，前端游标增量拉取，切页不断。"
  },
  {
    id: 4,
    badge: "④",
    color: "blue",
    title: "右侧内嵌浏览器侧栏",
    support: "内嵌校内网页 + 实时监听 AI 内容输出",
    tables: "campus_web_session · campus_web_automation · ai_task_events",
    desc: "侧栏支持内嵌浏览器直开交大问卷等站点，并实时监听同步 AI 输出结果与执行轨迹。"
  }
];

/**
 * P10 业务层透视（上）可编辑热区坐标与底层 SQLite 映射（大字凝练版）
 */
window.XRAY_ZONES = [
  {
    id: 1,
    badge: "①",
    color: "blue",
    rect: { left: 0.7, top: 12.0, width: 16.7, height: 80.2 },
    title: "左侧能力与会话栏",
    support: "技能权限清单 + 会话任务列表",
    tables: "agent_presets · ai_chat_sessions · ai_tasks",
    desc: "限定助手可用工具边界，持久化全部历史对话与后台任务。"
  },
  {
    id: 2,
    badge: "②",
    color: "red",
    rect: { left: 18.8, top: 5.3, width: 79.6, height: 6.1 },
    title: "顶部提问指令栏",
    support: "消息记录 + 会话级附件池",
    tables: "ai_chat_messages · ai_chat_message_attachments",
    desc: "提问与 Word/PDF 严格绑定当前会话，按预算脱敏提取不串用。"
  },
  {
    id: 3,
    badge: "③",
    color: "red",
    rect: { left: 27.6, top: 17.4, width: 62.0, height: 38.6 },
    title: "中部流式推理与工具回执",
    support: "独立任务账本 + 增量事件流 + 轨迹",
    tables: "ai_tasks · ai_task_events · ai_agent_traces",
    desc: "每步工具调用与回执按序落盘，前端游标增量拉取，切页不断。"
  },
  {
    id: 4,
    badge: "④",
    color: "blue",
    rect: { left: 27.6, top: 82.6, width: 62.0, height: 15.8 },
    title: "底部输入与“修改前确认”",
    support: "真实用量账单 + 备份 + 速率限流",
    tables: "ai_usage_records · ai-runtime (10 RPM / 300K TPM)",
    desc: "核算真实 Token 账单；改文件前强制预览备份，外发自动限流。"
  }
];

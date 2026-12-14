import { useCallback, useRef, useState } from "react";
import type { AIChatSession } from "@/lib/types";

type SessionUpdate = (session: AIChatSession | null) => AIChatSession | null;

/** The persistent workspace host retains each conversation independently of its visible page. */
export function useChatSessionSnapshots() {
  const snapshots = useRef(new Map<string, AIChatSession>());
  const completedTasks = useRef(new Map<string, Set<string>>());
  const messageAliases = useRef(new Map<string, Map<string, string>>());
  const resolveMessageId = useCallback(
    (sessionId: string, messageId: string) =>
      messageAliases.current.get(sessionId)?.get(messageId) ?? messageId,
    [],
  );
  const aliasMessage = useCallback(
    (sessionId: string, previousId: string, messageId: string) => {
      const aliases =
        messageAliases.current.get(sessionId) ?? new Map<string, string>();
      const previous = aliases.get(previousId) ?? previousId;
      if (previous === messageId) return;
      for (const [id, target] of aliases)
        if (target === previous) aliases.set(id, messageId);
      aliases.set(previousId, messageId);
      aliases.set(previous, messageId);
      messageAliases.current.set(sessionId, aliases);
    },
    [],
  );
  const activeRef = useRef<AIChatSession | null>(null);
  const [active, setState] = useState<AIChatSession | null>(null);
  const setActive = useCallback(
    (change: AIChatSession | null | SessionUpdate) => {
      const next =
        typeof change === "function" ? change(activeRef.current) : change;
      activeRef.current = next;
      if (next) snapshots.current.set(next.id, next);
      setState(next);
    },
    [],
  );
  const updateSession = useCallback(
    (sessionId: string, update: SessionUpdate) => {
      const previous = snapshots.current.get(sessionId) ?? null;
      const next = update(previous);
      if (!next) return;
      snapshots.current.set(sessionId, next);
      if (activeRef.current?.id === sessionId) {
        activeRef.current = next;
        setState(next);
      }
    },
    [],
  );
  const markTaskCompleted = useCallback(
    (sessionId: string, taskId: string | null) => {
      if (!taskId) return;
      const completed =
        completedTasks.current.get(sessionId) ?? new Set<string>();
      completed.add(taskId);
      completedTasks.current.set(sessionId, completed);
    },
    [],
  );
  const mergeSession = useCallback(
    (server: AIChatSession, completedTaskId?: string): AIChatSession => {
      const cached = snapshots.current.get(server.id);
      if (!cached) return server;
      const messages = cached.messages.filter(
        (message) =>
          !completedTaskId || message.id !== `stream-${completedTaskId}`,
      );
      for (const incoming of server.messages) {
        const incomingId =
          messageAliases.current.get(server.id)?.get(incoming.id) ??
          incoming.id;
        const index = messages.findIndex(
          (local) =>
            local.id === incomingId ||
            (local.id.startsWith("pending-") &&
              local.role === "user" &&
              incoming.role === "user" &&
              local.content === incoming.content),
        );
        if (index < 0) messages.push(incoming);
        else {
          const local = messages[index];
          if (local.id.startsWith("pending-") && local.id !== incomingId)
            aliasMessage(server.id, local.id, incomingId);
          messages[index] = {
            ...local,
            ...incoming,
            id: incomingId,
            content: incoming.content.trim() ? incoming.content : local.content,
            attachments: incoming.attachments ?? local.attachments,
            reasoning_content:
              incoming.reasoning_content ?? local.reasoning_content,
          };
        }
      }
      const traces = cached.traces.filter(
        (trace) => !completedTaskId || trace.id !== `stream-${completedTaskId}`,
      );
      for (const incoming of server.traces) {
        const index = traces.findIndex((local) => local.id === incoming.id);
        if (index < 0) traces.push(incoming);
        else
          traces[index] = {
            ...traces[index],
            ...incoming,
            tool_runs: incoming.tool_runs.length
              ? incoming.tool_runs
              : traces[index].tool_runs,
          };
      }
      const task = server.active_task;
      return {
        ...cached,
        ...server,
        messages,
        traces,
        active_task:
          task && completedTasks.current.get(server.id)?.has(task.id)
            ? null
            : task,
      };
    },
    [aliasMessage],
  );
  const dropSession = useCallback((sessionId: string) => {
    snapshots.current.delete(sessionId);
    completedTasks.current.delete(sessionId);
    messageAliases.current.delete(sessionId);
  }, []);
  return {
    active,
    setActive,
    updateSession,
    mergeSession,
    markTaskCompleted,
    resolveMessageId,
    aliasMessage,
    dropSession,
  };
}

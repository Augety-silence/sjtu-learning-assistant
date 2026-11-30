import { createContext } from "react";
import type {
  AIChatSession,
  AIManagedAttachment,
  AIModel,
  AIThinkingDepth,
} from "@/lib/types";

export interface AIComposerDraft {
  draft: string;
  attachments: AIManagedAttachment[];
  model?: AIModel;
  depth?: AIThinkingDepth;
}
export const composerDrafts = new Map<string, AIComposerDraft>();
export function draftSession(presetId: string): AIChatSession {
  return {
    id: `draft-${presetId}`,
    title: "新对话",
    model: "auto",
    thinking_depth: "standard",
    preset_id: presetId,
    messages: [],
    traces: [],
  };
}
export const AIComposerDraftContext = createContext<Map<
  string,
  AIComposerDraft
> | null>(null);

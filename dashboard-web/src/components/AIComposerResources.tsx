import {
  ArrowLeft,
  BookOpenCheck,
  Check,
  FolderOpen,
  LoaderCircle,
  Paperclip,
  Plus,
  Server,
  UserRound,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { AIAgentPreset, AIExtensionSkill } from "@/lib/types";
import { AIFloatingMenu } from "./AIFloatingMenu";
import { AISelectedSkillPicker } from "./AISelectedSkills";
export function AIComposerResources({
  presets,
  selectedPresetId,
  onSelectPreset,
  skills,
  selectedSkills,
  onSelectSkills,
  attachmentBusy,
  attachmentLimit,
  busy,
  onPickAttachment,
  onOpenWorkspace,
  onOpenResources,
}: {
  presets: AIAgentPreset[];
  selectedPresetId: string;
  onSelectPreset: (id: string) => void;
  skills: AIExtensionSkill[];
  selectedSkills: string[];
  onSelectSkills: (ids: string[]) => void;
  attachmentBusy: boolean;
  attachmentLimit: boolean;
  busy?: boolean;
  onPickAttachment: () => void;
  onOpenWorkspace?: () => void;
  onOpenResources?: (page: "skills" | "mcp") => void;
}) {
  const [view, setView] = useState<"main" | "agents" | "skills" | null>(null);
  const anchor = useRef<HTMLButtonElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const close = () => {
    setView(null);
    queueMicrotask(() => anchor.current?.focus());
  };
  useEffect(() => {
    if (view)
      queueMicrotask(() =>
        content.current
          ?.querySelector<HTMLElement>(
            'button[aria-selected="true"],button:not([disabled]),input',
          )
          ?.focus(),
      );
  }, [view]);
  const choose = (action: () => void) => {
    close();
    action();
  };
  return (
    <>
      <button
        ref={anchor}
        type="button"
        className="ai-attachment-button"
        aria-label="唤起技能与工具"
        aria-haspopup="dialog"
        aria-expanded={view !== null}
        onClick={() => setView(view ? null : "main")}
      >
        {attachmentBusy ? (
          <LoaderCircle className="ai-spin" aria-hidden="true" />
        ) : (
          <Plus aria-hidden="true" />
        )}
      </button>
      {view && (
        <AIFloatingMenu anchorRef={anchor} onClose={close} width={300}>
          <div
            ref={content}
            className="ai-resource-actions"
            role="dialog"
            aria-label="添加与控制"
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                e.stopPropagation();
                close();
              }
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                const items = Array.from(
                  content.current?.querySelectorAll<HTMLElement>(
                    "button:not([disabled]),input:not([disabled])",
                  ) || [],
                );
                const i = items.indexOf(document.activeElement as HTMLElement);
                e.preventDefault();
                items[
                  (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) %
                    items.length
                ]?.focus();
              }
            }}
          >
            {view === "main" ? (
              <div role="menu" aria-label="添加与控制">
                <button
                  type="button"
                  role="menuitem"
                  disabled={attachmentBusy || attachmentLimit}
                  onClick={() => choose(onPickAttachment)}
                >
                  <Paperclip />
                  添加本地文件
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => setView("agents")}
                >
                  <UserRound />
                  选择助理
                  <span className="ai-resource-current">
                    {presets.find((p) => p.id === selectedPresetId)?.name}
                  </span>
                </button>
                <button
                  type="button"
                  role="menuitem"
                  disabled={busy}
                  onClick={() => setView("skills")}
                >
                  <BookOpenCheck />
                  选择技能
                  {selectedSkills.length ? ` · ${selectedSkills.length}` : ""}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => choose(() => onOpenWorkspace?.())}
                >
                  <FolderOpen />
                  工作区文件
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => choose(() => onOpenResources?.("skills"))}
                >
                  <BookOpenCheck />
                  技能配置
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => choose(() => onOpenResources?.("mcp"))}
                >
                  <Server />
                  MCP 与工具权限
                </button>
              </div>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => setView("main")}
                  aria-label="返回添加菜单"
                >
                  <ArrowLeft />
                  返回
                </button>
                {view === "agents" ? (
                  <div
                    className="ai-choice-menu ai-resource-agent-options"
                    role="listbox"
                    aria-label="Agent 预设"
                  >
                    {presets.map((p) => (
                      <button
                        type="button"
                        role="option"
                        key={p.id}
                        aria-selected={p.id === selectedPresetId}
                        onClick={() => choose(() => onSelectPreset(p.id))}
                      >
                        <span>
                          <strong>{p.name}</strong>
                          <small>{p.description}</small>
                        </span>
                        {p.id === selectedPresetId && <Check />}
                      </button>
                    ))}
                  </div>
                ) : (
                  <AISelectedSkillPicker
                    skills={skills}
                    selected={selectedSkills}
                    onChange={onSelectSkills}
                    busy={busy}
                  />
                )}
              </>
            )}
          </div>
        </AIFloatingMenu>
      )}
    </>
  );
}

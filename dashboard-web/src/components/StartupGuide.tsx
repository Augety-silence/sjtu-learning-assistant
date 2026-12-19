import { Check, Circle, LoaderCircle } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import type { OnboardingCheck, OnboardingStatus } from "@/lib/onboarding";
import { useModalFocus } from "@/lib/useModalFocus";
import "./StartupGuide.css";

type VerificationTarget = "browser" | "canvas" | "ai";
export interface StartupGuideProps {
  suspended?: boolean;
  initialStep?: number;
  verification?: OnboardingStatus;
  checking?: VerificationTarget | null;
  actionBusy?: boolean;
  onVerify?: (target: VerificationTarget) => void;
  content?: ReactNode;
  canvasKeySaved?: boolean | null;
  aiKeySaved?: boolean | null;
  syncStatus?: string;
  configurationActive?: boolean;
  onConfigureCanvas?: () => void;
  onConfigureAI?: () => void;
  onConfigureSpeech?: () => void;
  onNavigate?: (view: "overview" | "materials" | "settings") => void;
  onTryAI?: (prompt: string) => void;
  onStepChange: (step: number) => void;
  onDismiss: () => void;
  onComplete: () => void;
}
const stages = [
  {
    title: "登录与网络",
    goal: "登录学校账户，确认网络可访问官方服务。",
    target: "browser",
    action: "检查登录与网络",
  },
  {
    title: "连接 Canvas 课程",
    goal: "连接 Canvas，读取并核对当前可见课程。",
    target: "canvas",
    action: "读取并验证课程",
  },
  {
    title: "配置 AI API",
    goal: "保存 API 配置，并通过实际请求确认模型可用。",
    target: "ai",
    action: "验证 AI 连接",
  },
  {
    title: "首次读取与连接确认",
    goal: "核对登录、课程读取和 AI 连接的验证结果。",
    target: null,
    action: null,
  },
] as const;
const targets: VerificationTarget[] = ["browser", "canvas", "ai"];
function validStep(value: number) {
  return Number.isFinite(value)
    ? Math.min(4, Math.max(1, Math.floor(value)))
    : 1;
}
function savedLabel(saved: boolean | null | undefined) {
  return saved === true
    ? "凭据已保存，仍需验证连接"
    : saved === false
      ? "待配置"
      : "配置状态未确认";
}
function checkMessage(check: OnboardingCheck | undefined) {
  return (
    check?.message ||
    (check?.verified === true ? "已验证" : "状态未确认，请执行检查")
  );
}

export function StartupGuide({
  suspended = false,
  initialStep = 1,
  verification,
  checking = null,
  actionBusy = false,
  onVerify,
  content,
  canvasKeySaved,
  aiKeySaved,
  syncStatus,
  onStepChange,
  onDismiss,
  onComplete,
}: StartupGuideProps) {
  const [step, setStep] = useState(() => validStep(initialStep));
  const dialogRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const stage = stages[step - 1];
  const isVerified = (target: VerificationTarget) =>
    verification?.checks[target]?.verified === true;
  const allVerified = targets.every(isVerified);
  const readyThrough = (count: number) =>
    targets.slice(0, count).every(isVerified);
  const currentCheck = stage.target
    ? verification?.checks[stage.target]
    : undefined;
  const actionsLocked = actionBusy || Boolean(checking);
  const nextAllowed = readyThrough(step) && !actionsLocked;
  const dismissTopLayer = () => {
    const browserBack = dialogRef.current?.querySelector<HTMLButtonElement>(
      ".campus-browser-screen [data-campus-browser-back]",
    );
    if (browserBack && !browserBack.closest("[hidden],[aria-hidden='true']")) {
      browserBack.click();
    } else {
      onDismiss();
    }
  };
  useModalFocus(dialogRef, dismissTopLayer, {
    initialFocusRef: headingRef,
    active: !suspended,
    shouldRestoreFocus: () => !suspended,
  });
  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
    if (!suspended) headingRef.current?.focus({ preventScroll: true });
  }, [step, suspended]);
  const moveTo = (next: number) => {
    const target = validStep(next);
    if (actionsLocked || (target > step && !readyThrough(target - 1))) return;
    setStep(target);
    onStepChange(target);
  };
  const complete = () => {
    if (allVerified && !actionsLocked) onComplete();
  };
  return createPortal(
    <div
      className="startup-guide-layer"
      data-modal-layer
      hidden={suspended}
      style={suspended ? { display: "none" } : undefined}
    >
      <div
        ref={dialogRef}
        className="startup-guide-dialog"
        role="dialog"
        aria-modal={!suspended}
        aria-labelledby="startup-guide-title"
        tabIndex={-1}
      >
        <header className="startup-guide-header">
          <div className="startup-guide-heading">
            <h1 id="startup-guide-title">首次使用引导</h1>
            <span aria-label={`第 ${step} 步，共 4 步`}>{step} / 4</span>
          </div>
          <progress value={step} max={4} aria-label="首次使用引导进度" />
        </header>
        <div className="startup-guide-workspace">
          <aside className="startup-guide-sidebar">
            <nav aria-label="配置步骤">
              <ol>
                {stages.map((item, index) => {
                  const verified = item.target
                    ? isVerified(item.target)
                    : allVerified;
                  const available =
                    !actionsLocked &&
                    (index + 1 <= step || readyThrough(index));
                  return (
                    <li key={item.title}>
                      <button
                        type="button"
                        aria-current={step === index + 1 ? "step" : undefined}
                        disabled={!available}
                        onClick={() => moveTo(index + 1)}
                      >
                        <span
                          className="startup-guide-step-number"
                          aria-hidden="true"
                        >
                          {verified ? <Check /> : index + 1}
                        </span>
                        <span>{item.title}</span>
                        <span className="sr-only">
                          {verified ? "已验证" : "待验证"}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </nav>
            <p className="startup-guide-goal">{stage.goal}</p>
          </aside>
          <div ref={bodyRef} className="startup-guide-body">
            <section className="startup-guide-step">
              <h2 ref={headingRef} tabIndex={-1}>
                {stage.title}
              </h2>
              {stage.target ? (
                <div className="startup-guide-verification">
                  <div
                    className="startup-guide-status"
                    role="status"
                    aria-live="polite"
                    data-verified={currentCheck?.verified === true}
                  >
                    {currentCheck?.verified === true ? (
                      <Check aria-hidden="true" />
                    ) : (
                      <Circle aria-hidden="true" />
                    )}
                    <span>{checkMessage(currentCheck)}</span>
                  </div>
                  {onVerify && (
                    <Button
                      type="button"
                      variant="outline"
                      disabled={actionsLocked}
                      aria-busy={checking === stage.target || undefined}
                      className="startup-guide-verify-button"
                      onClick={() => onVerify(stage.target!)}
                    >
                      <span
                        className="startup-guide-button-icon"
                        aria-hidden="true"
                      >
                        {checking === stage.target && (
                          <LoaderCircle className="startup-guide-spinner" />
                        )}
                      </span>
                      <span>{stage.action}</span>
                    </Button>
                  )}
                </div>
              ) : (
                <ul
                  className="startup-guide-checklist"
                  aria-label="连接验证结果"
                >
                  {targets.map((target, index) => (
                    <li key={target}>
                      {isVerified(target) ? (
                        <Check aria-hidden="true" />
                      ) : (
                        <Circle aria-hidden="true" />
                      )}
                      <div>
                        <strong>{stages[index].title}</strong>
                        <span>
                          {checkMessage(verification?.checks[target])}
                        </span>
                      </div>
                      {onVerify && (
                        <Button
                          type="button"
                          variant="outline"
                          disabled={actionsLocked}
                          aria-busy={checking === target || undefined}
                          className="startup-guide-recheck-button"
                          aria-label={`重新检查${stages[index].title}`}
                          onClick={() => onVerify(target)}
                        >
                          <span
                            className="startup-guide-button-icon"
                            aria-hidden="true"
                          >
                            {checking === target && (
                              <LoaderCircle className="startup-guide-spinner" />
                            )}
                          </span>
                          <span>重新检查</span>
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {stage.target === "canvas" && content == null && (
                <span className="startup-guide-saved-status">
                  {isVerified("canvas")
                    ? "凭据已保存，连接已验证"
                    : savedLabel(canvasKeySaved)}
                </span>
              )}
              {stage.target === "ai" && content == null && (
                <span className="startup-guide-saved-status">
                  {isVerified("ai")
                    ? "凭据已保存，连接已验证"
                    : savedLabel(aiKeySaved)}
                </span>
              )}
              {content != null && (
                <div className="startup-guide-preview">{content}</div>
              )}
              {step === 4 && syncStatus && (
                <span className="startup-guide-read-status" role="status">
                  {syncStatus}
                </span>
              )}
            </section>
          </div>
        </div>
        <footer className="startup-guide-footer">
          <Button
            type="button"
            variant="outline"
            disabled={step === 1 || actionsLocked}
            onClick={() => moveTo(step - 1)}
          >
            返回
          </Button>
          <div className="startup-guide-footer-actions">
            <Button type="button" variant="ghost" onClick={onDismiss}>
              暂存并退出
            </Button>
            {step === 4 ? (
              <Button
                type="button"
                disabled={!allVerified || actionsLocked}
                onClick={complete}
              >
                完成配置
              </Button>
            ) : (
              <Button
                type="button"
                disabled={!nextAllowed}
                onClick={() => moveTo(step + 1)}
              >
                下一步
              </Button>
            )}
          </div>
        </footer>
      </div>
    </div>,
    document.body,
  );
}

import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { useModalFocus } from "@/lib/useModalFocus";
import "./StartupGuide.css";

export interface StartupGuideProps {
  initialStep?: number;
  canvasKeySaved: boolean | null;
  aiKeySaved: boolean | null;
  syncStatus?: string;
  content?: ReactNode;
  configurationActive?: boolean;
  onConfigureCanvas: () => void;
  onConfigureAI: () => void;
  onConfigureSpeech?: () => void;
  onNavigate: (view: "overview" | "materials" | "settings") => void;
  onTryAI: (prompt: string) => void;
  onStepChange: (step: number) => void;
  onDismiss: () => void;
  onComplete: () => void;
}
const titles = [
  "学习工作区",
  "连接 Canvas 课程",
  "查看课程与资料",
  "连接学校 AI",
  "配置语音输入",
  "试用 AI",
  "开始使用",
];
const trialPrompt = "帮我规划本周的复习安排";
function validStep(value: number) {
  return Number.isFinite(value)
    ? Math.min(7, Math.max(1, Math.floor(value)))
    : 1;
}
function savedLabel(saved: boolean | null) {
  return saved === true
    ? "凭据已保存"
    : saved === false
      ? "待配置"
      : "状态待确认";
}

export function StartupGuide({
  initialStep = 1,
  canvasKeySaved,
  aiKeySaved,
  syncStatus,
  content,
  configurationActive = false,
  onConfigureCanvas,
  onConfigureAI,
  onConfigureSpeech,
  onNavigate,
  onTryAI,
  onStepChange,
  onDismiss,
  onComplete,
}: StartupGuideProps) {
  const [step, setStep] = useState(() => validStep(initialStep));
  const dialogRef = useRef<HTMLDivElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const dismissTopLayer = () => {
    const browserBack = dialogRef.current?.querySelector<HTMLButtonElement>(
      ".campus-browser-screen [data-campus-browser-back]",
    );
    if (browserBack) browserBack.click();
    else onDismiss();
  };
  useModalFocus(dialogRef, dismissTopLayer, { initialFocusRef: headingRef });
  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
    headingRef.current?.focus({ preventScroll: true });
  }, [step]);
  const moveTo = (next: number) => {
    const target = validStep(next);
    setStep(target);
    onStepChange(target);
  };
  return createPortal(
    <div className="startup-guide-layer" data-modal-layer>
      <div
        ref={dialogRef}
        className="startup-guide-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="startup-guide-title"
        tabIndex={-1}
      >
        <header className="startup-guide-header">
          <div className="startup-guide-heading">
            <h1 id="startup-guide-title">首次使用引导</h1>
            <span aria-label={`第 ${step} 步，共 7 步`}>{step} / 7</span>
          </div>
          <progress value={step} max={7} aria-label="首次使用引导进度" />
        </header>
        <div ref={bodyRef} className="startup-guide-body">
          <section className="startup-guide-step">
            <h2 ref={headingRef} tabIndex={-1}>
              {titles[step - 1]}
            </h2>
            {(step === 2 || step === 4) && !configurationActive && (
              <span role="status" className="startup-guide-status">
                {step === 2 ? "Canvas" : "AI"} ·{" "}
                {savedLabel(step === 2 ? canvasKeySaved : aiKeySaved)}
              </span>
            )}
            {content && <div className="startup-guide-preview">{content}</div>}
            {!configurationActive && (
              <div className="startup-guide-actions">
                {step === 2 && (
                  <Button type="button" onClick={onConfigureCanvas}>
                    连接 Canvas
                  </Button>
                )}
                {step === 3 && (
                  <>
                    <Button
                      type="button"
                      onClick={() => onNavigate("overview")}
                    >
                      查看课程
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => onNavigate("materials")}
                    >
                      查看资料
                    </Button>
                    {syncStatus && <span role="status">{syncStatus}</span>}
                  </>
                )}
                {step === 4 && (
                  <Button type="button" onClick={onConfigureAI}>
                    连接学校 AI
                  </Button>
                )}
                {step === 5 && (
                  <Button type="button" onClick={onConfigureSpeech}>
                    配置语音
                  </Button>
                )}
                {step === 6 && (
                  <>
                    <input
                      className="startup-guide-trial"
                      aria-label="试用问题"
                      value={trialPrompt}
                      readOnly
                    />
                    <Button
                      type="button"
                      disabled={aiKeySaved !== true}
                      onClick={() => onTryAI(trialPrompt)}
                    >
                      试用 AI
                    </Button>
                    {aiKeySaved !== true && (
                      <>
                        <span role="status">AI · {savedLabel(aiKeySaved)}</span>
                        <Button
                          type="button"
                          variant="outline"
                          onClick={onConfigureAI}
                        >
                          连接 AI 模型
                        </Button>
                      </>
                    )}
                  </>
                )}
              </div>
            )}
          </section>
        </div>
        <footer className="startup-guide-footer">
          <Button
            type="button"
            variant="outline"
            disabled={step === 1}
            onClick={() => moveTo(step - 1)}
          >
            返回
          </Button>
          <div className="startup-guide-footer-actions">
            <Button type="button" variant="ghost" onClick={onDismiss}>
              稍后配置
            </Button>
            {step === 7 ? (
              <Button type="button" onClick={onComplete}>
                开始使用
              </Button>
            ) : (
              <Button type="button" onClick={() => moveTo(step + 1)}>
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

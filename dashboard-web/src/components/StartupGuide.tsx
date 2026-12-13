import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/ui/Button";
import { useModalFocus } from "@/lib/useModalFocus";
import "./StartupGuide.css";

export interface StartupGuideProps {
  /** 1–7；父页面负责保存和在返回时恢复。 */
  initialStep?: number;
  canvasKeySaved: boolean | null;
  aiKeySaved: boolean | null;
  syncStatus?: string;
  onConfigureCanvas: () => void;
  onConfigureAI: () => void;
  onNavigate: (view: "overview" | "materials" | "settings") => void;
  /** 仅预填问题，由用户在 AI 页主动发送。 */
  onTryAI: (prompt: string) => void;
  onStepChange: (step: number) => void;
  onDismiss: () => void;
  onComplete: () => void;
}

const titles = [
  "开始你的学习工作区",
  "连接 Canvas 课程",
  "查看课程与资料",
  "选择本地资料目录",
  "申请并连接学校 AI",
  "带着一个问题试用 AI",
  "准备好，开始自由探索",
] as const;
const trialPrompt = "帮我规划本周的复习安排";

function validStep(value: number) {
  return Number.isFinite(value)
    ? Math.min(7, Math.max(1, Math.floor(value)))
    : 1;
}

export function StartupGuide({
  initialStep = 1,
  canvasKeySaved,
  aiKeySaved,
  syncStatus,
  onConfigureCanvas,
  onConfigureAI,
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
  useModalFocus(dialogRef, onDismiss, { initialFocusRef: headingRef });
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
          <section key={step} className="startup-guide-step">
            <h2 ref={headingRef} tabIndex={-1}>
              {titles[step - 1]}
            </h2>
            {step === 1 && (
              <>
                <p>把课程、作业、资料和复习安排放在一起，按自己的节奏开始。</p>
                <p>
                  课程、作业和资料浏览可以先使用，无需 AI 密钥；课程数据仍需连接
                  Canvas 或已有本地同步数据。
                </p>
                <ul>
                  <li>连接课程，查看作业与截止时间。</li>
                  <li>整理资料，阅读课件与笔记。</li>
                  <li>按需连接 AI，再尝试复习与学习规划。</li>
                </ul>
                <p className="startup-guide-note">
                  任何一步都可以稍后配置。打开设置或页面后，可返回接着完成引导。
                </p>
              </>
            )}
            {step === 2 && (
              <>
                <p>
                  Canvas
                  是课程与作业平台。已有个人测试令牌时，可以到设置连接课程；尚未准备好时，可以跳过，先浏览已有本地数据。
                </p>
                <p className="startup-guide-status">
                  {canvasKeySaved === true
                    ? "Canvas 凭据已保存。连接是否有效请在课程连接设置中验证。"
                    : canvasKeySaved === false
                      ? "尚未保存 Canvas 凭据。可以现在连接，也可以稍后配置。"
                      : "Canvas 凭据状态暂时未知。请在课程连接设置中查看。"}
                </p>
                <div className="startup-guide-actions">
                  <Button type="button" onClick={onConfigureCanvas}>
                    连接 Canvas
                  </Button>
                </div>
                <p className="startup-guide-note">
                  正式多人使用需要 Canvas OAuth
                  授权，当前应用尚未接入。个人测试令牌的连接结果请在设置中验证。
                </p>
              </>
            )}
            {step === 3 && (
              <>
                <p>
                  在课程页面查看当前学期，在资料页面浏览已同步的课件、文件和笔记。可按需同步后，再回到这里。
                </p>
                {syncStatus ? (
                  <div className="startup-guide-status">
                    <span>当前同步状态</span>
                    <p>{syncStatus}</p>
                  </div>
                ) : (
                  <p className="startup-guide-status">
                    同步状态尚未读取。可进入课程与资料查看。
                  </p>
                )}
                <div className="startup-guide-actions">
                  <Button type="button" onClick={() => onNavigate("overview")}>
                    查看课程
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => onNavigate("materials")}
                  >
                    查看资料
                  </Button>
                </div>
                <p className="startup-guide-note">
                  同步进度以课程页面的反馈为准。
                </p>
              </>
            )}
            {step === 4 && (
              <>
                <p>
                  选择一个本地资料目录，方便找到课程文件和自己的学习笔记。目录与下载偏好可在设置中查看和调整。
                </p>
                <div className="startup-guide-actions">
                  <Button type="button" onClick={() => onNavigate("settings")}>
                    选择资料目录
                  </Button>
                </div>
                <p className="startup-guide-note">
                  打开设置后选择目录，并按需要调整下载偏好。
                </p>
              </>
            )}
            {step === 5 && (
              <>
                <p>
                  想让 AI
                  帮忙整理复习线索时，可申请并连接学校模型，也可以在原有模型设置中连接自己的服务。
                </p>
                <p className="startup-guide-status">
                  {aiKeySaved === true
                    ? "AI 凭据已保存。模型是否可用请在模型设置中验证。"
                    : aiKeySaved === false
                      ? "尚未保存 AI 凭据。可以现在申请连接，也可以稍后配置。"
                      : "AI 凭据状态暂时未知。请在模型设置中查看。"}
                </p>
                <div className="startup-guide-actions">
                  <Button type="button" onClick={onConfigureAI}>
                    申请并连接学校模型
                  </Button>
                </div>
                <p className="startup-guide-note">
                  申请和验证结果以模型设置中的反馈为准。
                </p>
              </>
            )}
            {step === 6 && (
              <>
                <p>
                  从一个具体问题开始，查看 AI 如何结合课程与资料帮助你安排学习。
                </p>
                <blockquote>{trialPrompt}</blockquote>
                <p className="startup-guide-status">
                  {aiKeySaved === true
                    ? "AI 凭据已保存。点击后只预填问题，进入对话后由你决定何时发送。"
                    : aiKeySaved === false
                      ? "尚未保存 AI 凭据。请先连接模型，再试用。"
                      : "AI 凭据状态暂时未知。请先连接模型，再试用。"}
                </p>
                <div className="startup-guide-actions">
                  <Button
                    type="button"
                    disabled={aiKeySaved !== true}
                    onClick={() => onTryAI(trialPrompt)}
                  >
                    带着这个问题试用 AI
                  </Button>
                  {aiKeySaved !== true && (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={onConfigureAI}
                    >
                      连接 AI 模型
                    </Button>
                  )}
                </div>
                <p className="startup-guide-note">
                  点击试用后会预填为草稿；也可以进入下一步，稍后再试用。
                </p>
              </>
            )}
            {step === 7 && (
              <>
                <p>
                  引导已走完，可以从自己最需要的一件事开始。跳过的连接和目录设置，之后仍可在设置中继续。
                </p>
                <ul>
                  <li>查看课程与作业，确认下一项截止事项。</li>
                  <li>打开资料，阅读一份课件或笔记。</li>
                  <li>连接 AI 后，带着具体问题开始对话。</li>
                </ul>
                <p className="startup-guide-note">
                  连接、同步与模型验证结果可在对应页面查看。
                </p>
              </>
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
                完成并开始使用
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

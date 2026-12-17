import { useState } from "react";
import { CampusBrowserScreen } from "@/components/CampusBrowserScreen";
import { SettingsView } from "@/components/SettingsView";
import { Button } from "@/components/ui/Button";
import type { OnboardingTarget } from "@/lib/onboarding";
import type { ThemeMode } from "@/lib/types";
import "./OnboardingWorkspace.css";

export function OnboardingWorkspace({
  step,
  verified = false,
  error,
  onVerify,
  onRefresh,
  onConfigured,
  onThemeModeChange,
  onBusyChange,
}: {
  step: number;
  verified?: boolean;
  error: string | null;
  onVerify: (target: OnboardingTarget) => void;
  onRefresh: () => void;
  onConfigured: (target: "canvas" | "ai") => void;
  onThemeModeChange: (mode: ThemeMode) => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const [loginOpen, setLoginOpen] = useState(false);
  if (step === 2 || step === 3)
    return (
      <SettingsView
        key={step}
        guidedConfiguration={step === 2 ? "canvas" : "ai"}
        guideStep={step}
        configurationVerified={verified}
        onConfigurationClosed={onRefresh}
        onConfigured={onConfigured}
        onThemeModeChange={onThemeModeChange}
        onBusyChange={onBusyChange}
      />
    );
  if (step === 4)
    return (
      <section className="onboarding-workspace" aria-label="首次连接结果">
        <h3>核对基础配置</h3>
        <p>
          上方列出实际登录、Canvas 首批课程读取权限、AI 文本回复的检查结果。
          完整课程和资料会在同步时读取；真实返回空课程列表也可以完成连接。
        </p>
        <p>
          完成后进入学习工作区。学校 API
          尚未获批时可以暂存进度，收到批准通知后从 AI 配置步骤继续。
        </p>
        {error && <p role="alert">{error}</p>}
      </section>
    );
  if (loginOpen)
    return (
      <section
        className="onboarding-workspace is-browser"
        aria-label="校园登录配置"
      >
        <CampusBrowserScreen
          inline
          login
          connectServices={false}
          title="jAccount 官方登录"
          headerContent={
            <section className="campus-browser-guide">
              <h3>完成校园登录</h3>
              <ol>
                <li>确认已接入校园网，校外先连接校园 VPN。</li>
                <li>在右侧官方页面输入本人账号，或使用官方二维码登录。</li>
                <li>按提示完成验证码。返回后检查登录与网络，再进入下一步。</li>
              </ol>
              <p>已有登录可以直接返回说明，检查当前会话。</p>
            </section>
          }
          backLabel="返回登录说明"
          onClose={() => {
            setLoginOpen(false);
            onBusyChange(false);
            onRefresh();
          }}
          onComplete={() => {
            setLoginOpen(false);
            onBusyChange(false);
            onVerify("browser");
          }}
        />
      </section>
    );
  return (
    <section className="onboarding-workspace" aria-label="校园登录配置">
      <h3>先登录你的校园账号</h3>
      <ol className="onboarding-instructions">
        <li>接入校园网络；在校外使用已配置的校园 VPN。</li>
        <li>
          点击“打开校园登录”，在右侧官方页面完成 jAccount
          登录。已有登录时可直接点击上方“检查登录与网络”。
        </li>
        <li>
          如出现二维码、密码或验证码，在官方页面由你完成。返回后仍在这一步，点击“检查登录与网络”，看到登录有效后再继续。
        </li>
      </ol>
      <p>这里验证校园身份。邮箱、云盘和其他服务可以完成基础配置后再连接。</p>
      {error && <p role="alert">{error}</p>}
      <Button
        type="button"
        variant="outline"
        onClick={() => {
          setLoginOpen(true);
          onBusyChange(true);
        }}
      >
        打开校园登录
      </Button>
    </section>
  );
}

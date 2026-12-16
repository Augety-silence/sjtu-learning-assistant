import { useCallback, useEffect, useRef, useState } from "react";
import { invoke } from "@/lib/api";
import { SETTINGS_CHANGED_EVENT } from "@/lib/chatDisplay";

export type OnboardingTarget = "browser" | "canvas" | "ai";
export type OnboardingCheck = {
  verified: boolean;
  status: string;
  message: string;
  checked_at?: string | null;
  details?: Record<string, unknown>;
};
export type OnboardingStatus = {
  checks: Record<OnboardingTarget, OnboardingCheck>;
  all_required_verified: boolean;
};
export const onboardingTargets: OnboardingTarget[] = [
  "browser",
  "canvas",
  "ai",
];
export function emptyOnboardingStatus(
  message = "尚未验证连接。 ",
): OnboardingStatus {
  return {
    checks: {
      browser: { verified: false, status: "pending", message },
      canvas: { verified: false, status: "pending", message },
      ai: { verified: false, status: "pending", message },
    },
    all_required_verified: false,
  };
}
export function validatedOnboardingStatus(value: unknown): OnboardingStatus {
  if (!value || typeof value !== "object")
    throw new Error("连接检查未返回有效结果。");
  const status = value as OnboardingStatus;
  if (
    !status.checks ||
    !onboardingTargets.every((target) => {
      const check = status.checks[target];
      return (
        check &&
        typeof check.verified === "boolean" &&
        typeof check.status === "string" &&
        typeof check.message === "string"
      );
    })
  )
    throw new Error("连接检查未返回完整结果。");
  return {
    ...status,
    all_required_verified: onboardingTargets.every(
      (target) => status.checks[target].verified,
    ),
  };
}
export const getOnboardingStatus = async () =>
  validatedOnboardingStatus(await invoke<unknown>("onboarding_status"));
export const verifyOnboarding = async (target: OnboardingTarget) =>
  validatedOnboardingStatus(
    await invoke<unknown>("onboarding_verify", { target }),
  );

export function useOnboarding() {
  const [verification, setVerification] = useState<OnboardingStatus>(
    emptyOnboardingStatus,
  );
  const [checking, setChecking] = useState<OnboardingTarget | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const generation = useRef(0);
  const mounted = useRef(false);
  const verifying = useRef(false);
  const refresh = useCallback(async () => {
    const request = ++generation.current;
    setLoading(true);
    setError(null);
    setVerification(emptyOnboardingStatus("正在确认已保存的验证结果。"));
    try {
      const result = await getOnboardingStatus();
      if (mounted.current && request === generation.current)
        setVerification(result);
    } catch {
      if (mounted.current && request === generation.current) {
        setVerification(
          emptyOnboardingStatus("无法读取连接状态，请重新检查。"),
        );
        setError("无法读取连接状态，请重新检查。已保存的配置会保留。");
      }
    } finally {
      if (mounted.current && request === generation.current) setLoading(false);
    }
  }, []);
  const verify = useCallback(async (target: OnboardingTarget) => {
    if (verifying.current) return;
    verifying.current = true;
    const request = ++generation.current;
    setChecking(target);
    setLoading(false);
    setError(null);
    setVerification((previous) => ({
      ...previous,
      all_required_verified: false,
      checks: {
        ...previous.checks,
        [target]: {
          verified: false,
          status: "checking",
          message: "正在实际检查连接…",
        },
      },
    }));
    try {
      const result = await verifyOnboarding(target);
      if (mounted.current && request === generation.current)
        setVerification(result);
    } catch {
      if (mounted.current && request === generation.current) {
        setVerification((previous) => ({
          ...previous,
          all_required_verified: false,
          checks: {
            ...previous.checks,
            [target]: {
              verified: false,
              status: "error",
              message: "连接验证未完成，请检查网络和配置后重试。",
            },
          },
        }));
        setError("连接验证未完成。请检查校园网络、登录或凭据，再重试本步骤。");
      }
    } finally {
      verifying.current = false;
      if (mounted.current) setChecking(null);
    }
  }, []);
  useEffect(() => {
    mounted.current = true;
    void refresh();
    const changed = () => void refresh();
    window.addEventListener(SETTINGS_CHANGED_EVENT, changed);
    return () => {
      mounted.current = false;
      generation.current += 1;
      window.removeEventListener(SETTINGS_CHANGED_EVENT, changed);
    };
  }, [refresh]);
  return { verification, checking, loading, error, refresh, verify };
}

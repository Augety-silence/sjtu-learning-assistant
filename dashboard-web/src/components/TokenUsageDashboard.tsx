import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/Button";
import { InfoTooltip } from "@/components/ui/InfoTooltip";
import {
  getProviderUsage,
  type ProviderUsageCategoryBucket,
  type ProviderUsageMetrics,
  type ProviderUsageSummary,
} from "@/lib/api";
import { uiClock } from "@/lib/uiClock";
import "./token-usage.css";

function formatTokenCount(
  calls: number,
  metric: ProviderUsageMetrics["total"] | undefined,
): string {
  if (calls === 0) return "0";
  if (metric?.tokens == null) return "未报告";
  return metric.tokens.toLocaleString("zh-CN");
}

function formatCompactTokens(
  tokens: number | null | undefined,
  calls: number,
): string {
  if (calls === 0) return "0";
  if (tokens == null) return "未报告";
  return tokens.toLocaleString("zh-CN");
}

export function TokenUsageDashboard() {
  const [data, setData] = useState<ProviderUsageSummary | null>(null);
  const [period, setPeriod] = useState<"today" | "week" | "all">("today");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    let pending = false;
    const refresh = async () => {
      if (pending || document.visibilityState === "hidden") return;
      pending = true;
      try {
        const next = await getProviderUsage();
        if (active) {
          setData(next);
          setError("");
        }
      } catch {
        if (active) setError("用量读取失败");
      } finally {
        pending = false;
      }
    };
    void refresh();
    const timer = uiClock.setInterval(() => void refresh(), 30_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active = false;
      uiClock.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [attempt]);

  const periodValue = data?.periods[period];
  const categories = periodValue?.by_category ?? [];
  const models = periodValue?.by_model ?? [];

  // 仅保留核心 3 类常驻；"其他" 仅在确实有消耗时展示，避免界面杂乱。
  const visibleTabs = useMemo(
    () => categories.filter((item) => item.id !== "other" || item.calls > 0),
    [categories],
  );

  const activeCategoryBucket: ProviderUsageCategoryBucket | null =
    useMemo(() => {
      if (selectedCategory === "all") return null;
      return categories.find((item) => item.id === selectedCategory) ?? null;
    }, [categories, selectedCategory]);

  const activeCalls = activeCategoryBucket
    ? activeCategoryBucket.calls
    : (periodValue?.calls ?? null);
  const activeMetrics = activeCategoryBucket
    ? activeCategoryBucket.metrics
    : periodValue?.metrics;

  const activeCategories = useMemo(
    () => categories.filter((item) => item.calls > 0),
    [categories],
  );

  const shareDenominator = useMemo(() => {
    const knownTotal = activeCategories.reduce(
      (sum, item) => sum + (item.metrics.total.tokens ?? 0),
      0,
    );
    if (knownTotal > 0) return { mode: "tokens" as const, total: knownTotal };
    const totalCalls = activeCategories.reduce(
      (sum, item) => sum + item.calls,
      0,
    );
    return { mode: "calls" as const, total: totalCalls };
  }, [activeCategories]);

  return (
    <section
      className="settings-panel token-usage-panel"
      aria-labelledby="token-usage-title"
    >
      <div className="section-header">
        <div className="heading-with-info">
          <h3 id="token-usage-title">Token 用量</h3>
          <InfoTooltip label="用量统计说明">
            {activeCalls !== null ? `${activeCalls} 次请求。` : ""}
            仅本机接口计数，按 AI 对话、后台文件处理与课程 Wiki
            分类并同步记入系统日志；缓存属于输入，不重复相加。不设每日调用上限。
          </InfoTooltip>
        </div>
        <label className="token-usage-period">
          <span className="sr-only">统计范围</span>
          <select
            value={period}
            onChange={(e) => setPeriod(e.target.value as typeof period)}
          >
            <option value="today">今日</option>
            <option value="week">近 7 天</option>
            <option value="all">升级以来</option>
          </select>
        </label>
      </div>

      {visibleTabs.length > 0 && (
        <div
          className="token-usage-segmented"
          role="tablist"
          aria-label="按用途筛选 Token 用量"
        >
          <button
            type="button"
            role="tab"
            aria-selected={selectedCategory === "all"}
            className={
              selectedCategory === "all"
                ? "token-usage-seg-btn is-active"
                : "token-usage-seg-btn"
            }
            onClick={() => setSelectedCategory("all")}
          >
            全部
          </button>
          {visibleTabs.map((item) => {
            const selected = selectedCategory === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={selected}
                className={
                  selected
                    ? "token-usage-seg-btn is-active"
                    : "token-usage-seg-btn"
                }
                title={item.description}
                onClick={() => setSelectedCategory(item.id)}
              >
                {item.label}
              </button>
            );
          })}
        </div>
      )}

      <dl className="token-usage-metrics">
        {(
          [
            ["input", "输入"],
            ["output", "输出"],
            ["cache", "缓存命中"],
            ["total", "总量"],
          ] as const
        ).map(([key, label]) => {
          const metric = activeMetrics?.[key];
          return (
            <div key={key} className="token-usage-metric-card">
              <dt>{label}</dt>
              <dd>
                {activeCalls === null
                  ? "—"
                  : formatTokenCount(activeCalls, metric)}
              </dd>
              {metric && metric.missing_calls > 0 && (
                <small>{metric.missing_calls} 次未报告</small>
              )}
            </div>
          );
        })}
      </dl>

      {selectedCategory === "all" && activeCategories.length > 0 && (
        <div className="token-usage-summary" aria-label="按用途分布">
          <div className="token-usage-subhead">
            <h4>按用途分布</h4>
            <span>共 {periodValue?.calls ?? 0} 次请求</span>
          </div>
          <ul className="token-usage-compact-list">
            {activeCategories.map((item) => {
              const numerator =
                shareDenominator.mode === "tokens"
                  ? (item.metrics.total.tokens ?? 0)
                  : item.calls;
              const share =
                shareDenominator.total > 0
                  ? Math.round((numerator / shareDenominator.total) * 1000) / 10
                  : 0;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    className="token-usage-compact-row"
                    onClick={() => setSelectedCategory(item.id)}
                  >
                    <span className="token-usage-compact-label">
                      {item.label}
                    </span>
                    <span
                      className="token-usage-compact-bar"
                      aria-hidden="true"
                    >
                      <span style={{ width: `${Math.max(share, 3)}%` }} />
                    </span>
                    <span className="token-usage-compact-val">
                      <strong>
                        {formatCompactTokens(
                          item.metrics.total.tokens,
                          item.calls,
                        )}
                      </strong>
                      <small>
                        {item.calls} 次{share > 0 ? ` · ${share}%` : ""}
                      </small>
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {models.length > 0 && (
        <details className="token-usage-models-details">
          <summary>按模型明细（{models.length}）</summary>
          <ul className="token-usage-model-list">
            {models.map((item) => (
              <li key={item.model} className="token-usage-model-row">
                <code className="token-usage-model-name">{item.model}</code>
                <span className="token-usage-model-stats">
                  <strong>
                    {formatCompactTokens(item.metrics.total.tokens, item.calls)}
                  </strong>
                  <small>{item.calls} 次请求</small>
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}

      {error && (
        <div className="token-usage-error" role="status">
          {error}
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setAttempt((v) => v + 1)}
          >
            重试
          </Button>
        </div>
      )}
    </section>
  );
}

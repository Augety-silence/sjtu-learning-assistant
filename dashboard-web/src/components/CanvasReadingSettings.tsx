import { useState } from "react";
import { Button } from "@/components/ui/Button";
import { invoke } from "@/lib/api";

type Catalog = {
  terms: {
    id: string;
    name: string;
    courses: { id: string; name: string }[];
  }[];
};
export function CanvasReadingSettings({
  skipped,
  busy,
  onChange,
}: {
  skipped: string[];
  busy: boolean;
  onChange: (ids: string[]) => void;
}) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const load = async () => {
    setLoading(true);
    setError("");
    try {
      setCatalog(await invoke<Catalog>("course_catalog", { refresh: true }));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "课程目录读取失败");
    } finally {
      setLoading(false);
    }
  };
  return (
    <details className="settings-list">
      <summary>
        Canvas 读取范围
        {skipped.length ? ` · 已跳过 ${skipped.length} 门课程` : ""}
      </summary>
      <p>
        勾选后，同步时跳过该课程的公告、作业、文件和模块读取，保留已有数据。取消勾选后，下次同步恢复读取。
      </p>
      <div className="settings-actions">
        <Button
          variant="outline"
          disabled={busy || loading}
          onClick={() => void load()}
        >
          {loading ? "读取中…" : "读取可见课程"}
        </Button>
        {skipped.length > 0 && (
          <Button variant="ghost" disabled={busy} onClick={() => onChange([])}>
            恢复全部课程读取
          </Button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {!catalog && skipped.length > 0 && (
        <p>当前跳过的课程 ID：{skipped.join("、")}</p>
      )}
      {catalog?.terms.map((term) => (
        <fieldset key={term.id} disabled={busy}>
          <legend>{term.name}</legend>
          {term.courses.map((course) => (
            <label key={course.id} className="settings-row">
              <span>
                {course.name} · {course.id}
              </span>
              <input
                type="checkbox"
                aria-label={`跳过读取 ${course.name} ${course.id}`}
                checked={skipped.includes(course.id)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...skipped, course.id]
                      : skipped.filter((id) => id !== course.id),
                  )
                }
              />
            </label>
          ))}
        </fieldset>
      ))}
    </details>
  );
}

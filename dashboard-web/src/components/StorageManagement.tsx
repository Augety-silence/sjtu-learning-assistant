import { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { cleanStorage, getStorage } from "@/lib/api";
import { useSettingsSectionActive } from "@/v2/Settings";

const categories = [
  ["recording-asr", "录播转写"],
  ["updates", "更新安装包"],
  ["video-slides", "幻灯片缓存"],
  ["data", "数据库与备份"],
  ["Knowledge Markdown", "知识库 Markdown"],
] as const;

function format(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  const index = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), 4);
  return `${(bytes / 1024 ** index).toFixed(1)} ${["B", "KiB", "MiB", "GiB", "TiB"][index]}`;
}

export function StorageManagement() {
  const active = useSettingsSectionActive();
  const [data, setData] = useState<Awaited<ReturnType<typeof getStorage>>>();
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (!active) return;
    let cancelled = false;
    void getStorage()
      .then((result) => {
        if (!cancelled && result?.sizes) setData(result);
      })
      .catch(() => {
        if (!cancelled) setNotice("暂时无法统计用量，请刷新重试。");
      });
    return () => {
      cancelled = true;
    };
  }, [active]);

  const refresh = async (clean: boolean) => {
    setLoading(true);
    setNotice(clean ? "正在校验并清理缓存…" : "正在统计用量…");
    try {
      const result = await (clean ? cleanStorage() : getStorage());
      setData(result);
      setNotice(
        clean
          ? `已释放 ${format(result.released)}，已保留仍需使用或无法核验的文件。`
          : "用量已刷新。",
      );
    } catch {
      setNotice("未能完成操作，请刷新后重试。");
    } finally {
      setLoading(false);
    }
  };
  const total = categories.reduce(
    (sum, [key]) => sum + (data?.sizes[key] ?? 0),
    0,
  );
  return (
    <section className="storage-usage" aria-labelledby="storage-title">
      <div className="section-header">
        <h3 id="storage-title">存储空间管理</h3>
        <Button
          size="sm"
          variant="outline"
          disabled={loading}
          onClick={() => void refresh(false)}
        >
          刷新用量
        </Button>
      </div>
      <div className="storage-breakdown">
        {categories.map(([key, label]) => (
          <div key={key}>
            <span>{label}</span>
            <progress
              aria-label={label}
              value={data?.sizes[key] ?? 0}
              max={total || 1}
            />
            <span>{data ? format(data.sizes[key]) : "—"}</span>
          </div>
        ))}
      </div>
      <div className="settings-row">
        <div>
          <strong>清理可回收缓存</strong>
          <span>
            清理已核验的转录中间音视频、旧安装包和超过 30 天的幻灯片缩略图。
          </span>
          <span>
            不影响已生成的知识库 Markdown、字幕文本和用户手动下载原件。
          </span>
        </div>
        <Button disabled={loading || !data} onClick={() => void refresh(true)}>
          一键清理
        </Button>
      </div>
      <p aria-live="polite">{notice}</p>
      {data?.queue?.enabled && (
        <p>
          资料处理进度 · 已完成 {data.queue.completed} / {data.queue.total} ·
          失败 {data.queue.failed} · 待处理 {data.queue.pending}{" "}
          {data.queue.issues?.[0]}
        </p>
      )}
    </section>
  );
}

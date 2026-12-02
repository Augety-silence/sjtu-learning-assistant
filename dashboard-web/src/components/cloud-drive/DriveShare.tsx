import { Copy, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useId, useState } from "react";
import { Button } from "@/components/ui/Button";
import { createDriveShare, deleteDriveShare, listDriveShares } from "@/lib/api";
import type { DriveItem, DriveShare, DriveSharePage } from "@/lib/types";
import { DialogFrame } from "./DriveDialogs";
import { errorCode, errorMessage } from "./driveUtils";
import "./DriveShare.css";

async function copyShare(share: DriveShare) {
  const text =
    share.url +
    (share.extraction_code ? `\n提取码：${share.extraction_code}` : "");
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch {
      /* WKWebView fallback */
    }
  }
  const input = document.createElement("textarea");
  input.value = text;
  input.style.position = "fixed";
  input.style.opacity = "0";
  const focused = document.activeElement as HTMLElement | null;
  document.body.append(input);
  input.select();
  const copied = document.execCommand("copy");
  input.remove();
  focused?.focus();
  if (!copied) throw new Error("复制失败，请选择链接手动复制。");
}

export function ShareDialog({
  items,
  onClose,
  onManage,
}: {
  items: DriveItem[];
  onClose: () => void;
  onManage: () => void;
}) {
  const [expiry, setExpiry] = useState(7);
  const [code, setCode] = useState("");
  const [preview, setPreview] = useState(true);
  const [download, setDownload] = useState(true);
  const [save, setSave] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uncertain, setUncertain] = useState(false);
  const [copied, setCopied] = useState(false);
  const [result, setResult] = useState<DriveShare | null>(null);
  const formId = useId();
  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || result || uncertain) return;
    if (code && !/^[A-Za-z0-9]{4,16}$/.test(code)) {
      setError("提取码须为 4 到 16 位字母或数字。");
      return;
    }
    if (!preview && !download && !save) {
      setError("至少选择一项分享权限。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      setResult(
        await createDriveShare(
          items.map((item) => ({
            path: item.path,
            is_directory: item.is_directory,
          })),
          {
            expiry_days: expiry,
            extraction_code: code,
            can_preview: preview,
            can_download: download,
            can_save: save,
          },
        ),
      );
    } catch (reason) {
      const unknown = errorCode(reason) === "network_error";
      setUncertain(unknown);
      setError(
        unknown
          ? "请求结果暂无法确认，请先查看“我的分享”。"
          : errorMessage(reason, "分享创建失败。"),
      );
    } finally {
      setBusy(false);
    }
  };
  return (
    <DialogFrame
      title={
        items.length > 1
          ? `分享 ${items.length} 项`
          : items[0].is_directory
            ? "分享文件夹"
            : "分享文件"
      }
      busy={busy}
      onClose={onClose}
      footer={
        <>
          <Button variant="outline" disabled={busy} onClick={onClose}>
            {result ? "完成" : "取消"}
          </Button>
          {result ? (
            <Button
              onClick={async () => {
                try {
                  await copyShare(result);
                  setCopied(true);
                  setError("");
                } catch (reason) {
                  setError(errorMessage(reason, "复制失败。"));
                }
              }}
            >
              <Copy />
              {copied ? "已复制" : "复制链接"}
            </Button>
          ) : uncertain ? (
            <Button onClick={onManage}>查看我的分享</Button>
          ) : (
            <Button
              type="submit"
              form={formId}
              loading={busy}
              loadingLabel="正在创建…"
            >
              创建分享
            </Button>
          )}
        </>
      }
    >
      {result ? (
        <div className="drive-share-body">
          <p role="status">
            {result.verified
              ? "分享已创建并核验"
              : "链接已生成，列表核验待完成"}
          </p>
          <label className="drive-field">
            <span>分享链接</span>
            <input
              readOnly
              value={result.url}
              onFocus={(event) => event.target.select()}
            />
          </label>
          {result.extraction_code && (
            <label className="drive-field">
              <span>提取码</span>
              <input readOnly value={result.extraction_code} />
            </label>
          )}
          <p>
            {result.permanent
              ? "长期有效"
              : `有效期至 ${result.expires_at.slice(0, 10)}`}
          </p>
          <Button variant="ghost" onClick={onManage}>
            管理分享
          </Button>
        </div>
      ) : (
        <form id={formId} className="drive-share-body" onSubmit={create}>
          <p
            className="drive-share-target"
            title={items.map((item) => item.name).join("、")}
          >
            {items.map((item) => item.name).join("、")}
          </p>
          <div className="drive-share-fields">
            <label className="drive-field">
              <span>有效期</span>
              <select
                value={expiry}
                disabled={busy || uncertain}
                onChange={(event) => setExpiry(Number(event.target.value))}
              >
                <option value={1}>1 天</option>
                <option value={7}>7 天</option>
                <option value={30}>30 天</option>
                <option value={0}>长期有效</option>
              </select>
            </label>
            <label className="drive-field">
              <span>提取码</span>
              <input
                value={code}
                maxLength={16}
                placeholder="可留空"
                autoComplete="off"
                disabled={busy || uncertain}
                onChange={(event) => setCode(event.target.value.trim())}
              />
            </label>
          </div>
          <fieldset
            className="drive-share-permissions"
            disabled={busy || uncertain}
          >
            <legend>允许接收者</legend>
            <label>
              <input
                type="checkbox"
                checked={preview}
                onChange={(event) => setPreview(event.target.checked)}
              />
              预览
            </label>
            <label>
              <input
                type="checkbox"
                checked={download}
                onChange={(event) => setDownload(event.target.checked)}
              />
              下载
            </label>
            <label>
              <input
                type="checkbox"
                checked={save}
                onChange={(event) => setSave(event.target.checked)}
              />
              保存到云盘
            </label>
          </fieldset>
        </form>
      )}
      {error && (
        <p className="drive-field-error" role="alert">
          {error}
        </p>
      )}
    </DialogFrame>
  );
}

export function SharesDialog({ onClose }: { onClose: () => void }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<DriveSharePage | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    listDriveShares(page)
      .then((result) => {
        if (active) setData(result);
      })
      .catch((reason) => {
        if (active) setError(errorMessage(reason, "分享列表读取失败。"));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [page, revision]);
  const revoke = async (share: DriveShare) => {
    if (
      busy ||
      !window.confirm(`取消“${share.name || "此项目"}”的分享？链接将失效。`)
    )
      return;
    setBusy(share.id);
    setError("");
    try {
      await deleteDriveShare(share.id);
      setData((previous) =>
        previous
          ? {
              ...previous,
              items: previous.items.filter((item) => item.id !== share.id),
              total: Math.max(0, previous.total - 1),
            }
          : previous,
      );
      refresh();
    } catch (reason) {
      setError(errorMessage(reason, "取消分享失败。"));
    } finally {
      setBusy("");
    }
  };
  return (
    <DialogFrame
      title="我的分享"
      busy={Boolean(busy)}
      onClose={onClose}
      size="wide"
      footer={
        <>
          <Button
            variant="outline"
            disabled={loading || !!busy || page <= 1}
            onClick={() => setPage(page - 1)}
          >
            上一页
          </Button>
          <span>
            {page} / {Math.max(1, Math.ceil((data?.total ?? 0) / 20))}
          </span>
          <Button
            variant="outline"
            disabled={loading || !!busy || page * 20 >= (data?.total ?? 0)}
            onClick={() => setPage(page + 1)}
          >
            下一页
          </Button>
          <Button onClick={onClose} disabled={!!busy}>
            完成
          </Button>
        </>
      }
    >
      <div className="drive-share-list-header">
        <Button
          variant="ghost"
          loading={loading}
          loadingLabel="正在读取…"
          disabled={!!busy}
          onClick={refresh}
        >
          <RefreshCw />
          刷新
        </Button>
      </div>
      {error && (
        <p className="drive-field-error" role="alert">
          {error}
        </p>
      )}
      {!loading && !error && !data?.items.length && <p>暂无分享</p>}
      <div className="drive-share-list">
        {data?.items.map((share) => (
          <article key={share.id} className="drive-share-row">
            <div className="drive-share-summary">
              <strong title={share.name}>{share.name || "未命名分享"}</strong>
              <span>
                {share.disabled
                  ? "已停用"
                  : share.permanent
                    ? "长期有效"
                    : `有效期至 ${share.expires_at.slice(0, 10)}`}
              </span>
            </div>
            <input
              aria-label={`${share.name}的分享链接`}
              readOnly
              value={share.url}
              onFocus={(event) => event.target.select()}
            />
            <div className="drive-share-actions">
              <Button
                size="sm"
                variant="outline"
                onClick={async () => {
                  try {
                    await copyShare(share);
                    setCopied(share.id);
                  } catch (reason) {
                    setError(errorMessage(reason, "复制失败。"));
                  }
                }}
                disabled={share.disabled || !!busy}
              >
                <Copy />
                {copied === share.id ? "已复制" : "复制链接"}
              </Button>
              <Button
                size="sm"
                variant="ghost"
                disabled={!!busy}
                loading={busy === share.id}
                loadingLabel="正在取消…"
                onClick={() => void revoke(share)}
              >
                取消分享
              </Button>
            </div>
          </article>
        ))}
      </div>
    </DialogFrame>
  );
}

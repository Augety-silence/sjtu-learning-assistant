// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { AIFileChangeCard, fileChangeIds } from "@/components/AIFileChangeCard";
import { VideosView } from "@/components/VideosView";
import {
  applyAiFileChange,
  authorizeUnifiedKeychain,
  exportAiFileChange,
  getAiFileChange,
  openAiFileChange,
  previewAiFileChange,
} from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

const pending = {
  change_id: "b".repeat(32),
  path: "复习.docx",
  mode: "create" as const,
  status: "pending" as const,
  summary: "课程复习",
  added: 4,
  removed: 0,
  diff: "+正文",
  diff_truncated: false,
  artifact: {
    artifact_id: "b".repeat(32),
    name: "复习.docx",
    format: "docx" as const,
    size: 40000,
    sha256: "x",
    unit_count: 2,
    validation: "package_and_readback",
  },
};
vi.mock("@/components/FilePreviewDialog", () => ({
  FilePreviewDialog: ({ onClose }: { onClose: () => void }) => (
    <div role="dialog" aria-label="Office预览">
      <button type="button" onClick={onClose}>
        关闭预览
      </button>
    </div>
  ),
}));
vi.mock("@/lib/api", () => ({
  getAiFileChange: vi.fn(),
  applyAiFileChange: vi.fn(),
  exportAiFileChange: vi.fn(),
  rejectAiFileChange: vi.fn(),
  previewAiFileChange: vi.fn(),
  openAiFileChange: vi.fn(),
  authorizeUnifiedKeychain: vi.fn(),
}));
afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

it("Office先预览，不写入；确认后可打开和定位文件", async () => {
  vi.mocked(getAiFileChange).mockResolvedValue(pending);
  vi.mocked(previewAiFileChange).mockResolvedValue({
    kind: "office",
    name: "复习.docx",
    format: "docx",
    data_url: "data:placeholder",
  });
  vi.mocked(applyAiFileChange).mockResolvedValue({
    ...pending,
    status: "applied",
  });
  vi.mocked(openAiFileChange).mockResolvedValue({ status: "opened" });
  render(<AIFileChangeCard changeId={pending.change_id} />);
  fireEvent.click(await screen.findByRole("button", { name: "预览文件" }));
  await screen.findByRole("dialog", { name: "Office预览" });
  expect(applyAiFileChange).not.toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "打开文件" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "关闭预览" }));
  fireEvent.click(screen.getByRole("button", { name: "确认写入" }));
  fireEvent.click(await screen.findByRole("button", { name: "打开文件" }));
  await waitFor(() =>
    expect(openAiFileChange).toHaveBeenCalledWith(pending.change_id, false),
  );
  fireEvent.click(screen.getByRole("button", { name: "定位文件" }));
  await waitFor(() =>
    expect(openAiFileChange).toHaveBeenCalledWith(pending.change_id, true),
  );
});

it("Office提议识别、去重，并忽略未成功工具", () => {
  expect(
    fileChangeIds([
      {
        tool_name: "propose_office_document",
        status: "ok",
        result_summary: { change_id: pending.change_id },
      },
      {
        tool_name: "propose_office_document",
        status: "ok",
        result_summary: { change_id: pending.change_id },
      },
      {
        tool_name: "propose_office_document",
        status: "failed",
        result_summary: { change_id: "c".repeat(32) },
      },
    ] as never),
  ).toEqual([pending.change_id]);
});

it("录像凭据失败后就地授权成功再重试，取消不会重复加载", async () => {
  const retry = vi.fn();
  vi.mocked(authorizeUnifiedKeychain).mockResolvedValue({
    unified_keychain: {
      supported: true,
      state: "locked",
      message: "授权已取消",
      pending: 1,
    },
  } as never);
  render(
    <VideosView
      videos={[]}
      error="无法从 macOS Keychain 读取 Canvas Access Token。"
      onRetry={retry}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "迁移凭据并重新加载" }));
  await screen.findByRole("alert");
  expect(retry).not.toHaveBeenCalled();
  vi.mocked(authorizeUnifiedKeychain).mockResolvedValue({
    unified_keychain: {
      supported: true,
      state: "ready",
      message: "已授权",
      pending: 0,
    },
  } as never);
  fireEvent.click(screen.getByRole("button", { name: "迁移凭据并重新加载" }));
  await waitFor(() => expect(retry).toHaveBeenCalledTimes(1));
});

it("已生成的 XLSX 可另存为，无需先覆盖工作区文件", async () => {
  vi.mocked(getAiFileChange).mockResolvedValue({
    ...pending,
    path: "统计.xlsx",
    artifact: { ...pending.artifact, name: "统计.xlsx", format: "xlsx" },
  });
  vi.mocked(exportAiFileChange).mockResolvedValue({
    status: "exported",
    name: "统计.xlsx",
  });
  render(<AIFileChangeCard changeId={pending.change_id} />);
  fireEvent.click(await screen.findByRole("button", { name: "另存为" }));
  await screen.findByText("已另存为 统计.xlsx");
  expect(exportAiFileChange).toHaveBeenCalledWith(pending.change_id);
  expect(applyAiFileChange).not.toHaveBeenCalled();
});

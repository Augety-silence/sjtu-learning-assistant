// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ShareDialog, SharesDialog } from "@/components/cloud-drive/DriveShare";
import {
  BridgeInvocationError,
  createDriveShare,
  deleteDriveShare,
  listDriveShares,
} from "@/lib/api";
import type { DriveItem, DriveShare } from "@/lib/types";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  createDriveShare: vi.fn(),
  listDriveShares: vi.fn(),
  deleteDriveShare: vi.fn(),
}));
const file: DriveItem = {
  path: ["讲义.pdf"],
  name: "讲义.pdf",
  is_directory: false,
  size: 1,
  content_type: null,
  created_at: null,
  modified_at: null,
};
const share: DriveShare = {
  id: "123",
  name: "讲义.pdf",
  url: "https://pan.sjtu.edu.cn/web/share/public-code",
  expires_at: "2026-12-09",
  created_at: "",
  permanent: false,
  disabled: false,
  extraction_code: "AB12",
  verified: true,
};
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(createDriveShare).mockResolvedValue(share);
  vi.mocked(listDriveShares).mockResolvedValue({
    items: [share],
    total: 1,
    page: 1,
    page_size: 20,
  });
});
afterEach(cleanup);
it("文件与文件夹一起分享，明确权限和有效期，并保留真实返回链接", async () => {
  render(
    <ShareDialog
      items={[
        file,
        { ...file, name: "资料", path: ["资料"], is_directory: true },
      ]}
      onClose={vi.fn()}
      onManage={vi.fn()}
    />,
  );
  fireEvent.change(screen.getByLabelText("有效期"), {
    target: { value: "30" },
  });
  fireEvent.change(screen.getByLabelText("提取码"), {
    target: { value: "AB12" },
  });
  fireEvent.click(screen.getByLabelText("保存到云盘"));
  fireEvent.click(screen.getByRole("button", { name: "创建分享" }));
  await screen.findByText("分享已创建并核验");
  expect(createDriveShare).toHaveBeenCalledWith(
    [
      { path: ["讲义.pdf"], is_directory: false },
      { path: ["资料"], is_directory: true },
    ],
    {
      expiry_days: 30,
      extraction_code: "AB12",
      can_preview: true,
      can_download: true,
      can_save: true,
    },
  );
  expect(screen.getByLabelText("分享链接")).toHaveProperty("value", share.url);
  expect(createDriveShare).toHaveBeenCalledTimes(1);
});
it("打开及取消弹窗不创建分享", () => {
  const close = vi.fn();
  render(<ShareDialog items={[file]} onClose={close} onManage={vi.fn()} />);
  expect(createDriveShare).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(close).toHaveBeenCalledOnce();
});
it("提取码不合法时不提交", async () => {
  render(<ShareDialog items={[file]} onClose={vi.fn()} onManage={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("提取码"), { target: { value: "x" } });
  fireEvent.click(screen.getByRole("button", { name: "创建分享" }));
  expect((await screen.findByRole("alert")).textContent).toContain("4 到 16");
  expect(createDriveShare).not.toHaveBeenCalled();
});
it("结果不确定时保留状态，先查看已有分享，不重复 POST", async () => {
  vi.mocked(createDriveShare).mockRejectedValue(
    new BridgeInvocationError("drive_share_create", {
      code: "network_error",
      message: "timeout",
    }),
  );
  const manage = vi.fn();
  render(<ShareDialog items={[file]} onClose={vi.fn()} onManage={manage} />);
  fireEvent.click(screen.getByRole("button", { name: "创建分享" }));
  await screen.findByRole("button", { name: "查看我的分享" });
  expect(screen.queryByRole("button", { name: "创建分享" })).toBeNull();
  expect(createDriveShare).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "查看我的分享" }));
  expect(manage).toHaveBeenCalledOnce();
});
it("取消指定分享须经过当前用户确认", async () => {
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  render(<SharesDialog onClose={vi.fn()} />);
  const button = await screen.findByRole("button", { name: "取消分享" });
  fireEvent.click(button);
  expect(deleteDriveShare).not.toHaveBeenCalled();
  confirm.mockReturnValue(true);
  vi.mocked(deleteDriveShare).mockResolvedValue({ id: "123", revoked: true });
  fireEvent.click(button);
  await waitFor(() => expect(deleteDriveShare).toHaveBeenCalledWith("123"));
  confirm.mockRestore();
});

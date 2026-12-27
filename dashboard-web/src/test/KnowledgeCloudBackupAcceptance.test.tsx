// @vitest-environment jsdom

import { MotionConfig } from "motion/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CloudDriveView } from "@/components/CloudDriveView";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import {
  getKnowledgeCloudBackupStatus,
  startKnowledgeCloudBackup,
  startKnowledgeCloudRestore,
} from "@/lib/api";
import type { DrivePage, KnowledgeCloudBackupStatus } from "@/lib/types";
import { act, cleanup, fireEvent, render, screen, within } from "@/test/render";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getKnowledgeCloudBackupStatus: vi.fn(),
    startKnowledgeCloudBackup: vi.fn(),
    startKnowledgeCloudRestore: vi.fn(),
    getDriveSpace: vi.fn(async () => ({
      capacity: 1024 ** 4,
      used: 64 * 1024 ** 3,
      available: 960 * 1024 ** 3,
      has_personal_space: true,
    })),
    listDrive: vi.fn(
      async (): Promise<DrivePage> => ({
        path: [],
        page: 1,
        page_size: 20,
        total: 0,
        pages: 1,
        folder_count: 0,
        file_count: 0,
        truncated: false,
        query: "",
        sort: { by: "name", order: "asc" },
        items: [],
      }),
    ),
    getDriveTransfers: vi.fn(async () => ({ items: [] })),
    getBackupStatus: vi.fn(async () => ({
      status: "idle",
      available: true,
      availability_message: null,
      counts: {
        canvas: 0,
        mail: 0,
        ready: 0,
        cloud_only: 0,
        missing_local: 0,
        total: 0,
      },
      progress: null,
      last_result: null,
    })),
  };
});

vi.mock("@/components/CompiledKnowledgeBrowser", () => ({
  CompiledKnowledgeBrowser: ({
    toolbarActions,
  }: {
    toolbarActions: React.ReactNode;
  }) => <section aria-label="课程资料">{toolbarActions}课程文件</section>,
}));

vi.mock("@/components/CourseWikiBrowser", () => ({
  CourseWikiBrowser: () => <section>课程 Wiki</section>,
}));

vi.mock("@/components/CourseMarkdownSyncPanel", () => ({
  CourseMarkdownSyncPanel: () => <section>自动编译开关</section>,
}));

function makeStatus(
  overrides: Partial<KnowledgeCloudBackupStatus> = {},
): KnowledgeCloudBackupStatus {
  return {
    available: true,
    availability_message: null,
    remote_folder: "交大学习助手",
    local_root_name: "Knowledge Markdown",
    local_exists: true,
    local_summary: {
      total_files: 1200,
      markdown_files: 980,
      wiki_files: 420,
      system_files: 80,
      estimated_bytes: 24 * 1024 * 1024,
    },
    remote_backups: [
      {
        name: "sjtu-knowledge-backup-20261226T130500Z-a1b2c3d4.zip",
        path: [
          "交大学习助手",
          "sjtu-knowledge-backup-20261226T130500Z-a1b2c3d4.zip",
        ],
        size: 6 * 1024 * 1024,
        created_at: "2026-12-26T13:05:00Z",
        modified_at: "2026-12-26T13:05:04Z",
      },
    ],
    backup_job: {
      status: "idle",
      phase: "idle",
      message: null,
      done: 0,
      total: 0,
      current_file: null,
      started_at: null,
      finished_at: null,
      result: null,
      error: null,
    },
    restore_job: {
      status: "idle",
      phase: "idle",
      message: null,
      done: 0,
      total: 0,
      current_file: null,
      started_at: null,
      finished_at: null,
      result: null,
      error: null,
    },
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  window.location.hash = "/knowledge";
  vi.mocked(getKnowledgeCloudBackupStatus).mockResolvedValue(makeStatus());
  vi.mocked(startKnowledgeCloudBackup).mockResolvedValue({ status: "started" });
  vi.mocked(startKnowledgeCloudRestore).mockResolvedValue({
    status: "started",
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("KnowledgeCloudBackupAcceptance", () => {
  it("从交大云盘打开“知识库备份”弹窗完成一键备份与冲突安全恢复", async () => {
    vi.useFakeTimers();

    const backupRunning = makeStatus({
      backup_job: {
        status: "running",
        phase: "uploading",
        message: "正在上传备份包",
        done: 3 * 1024 * 1024,
        total: 6 * 1024 * 1024,
        current_file: "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
        started_at: "2026-12-26T13:10:00Z",
        finished_at: null,
        result: null,
        error: null,
      },
    });
    const backupDone = makeStatus({
      remote_backups: [
        {
          name: "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
          path: [
            "交大学习助手",
            "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
          ],
          size: 6 * 1024 * 1024,
          created_at: "2026-12-26T13:10:00Z",
          modified_at: "2026-12-26T13:10:05Z",
        },
        ...makeStatus().remote_backups,
      ],
      backup_job: {
        status: "completed",
        phase: "finished",
        message: "备份完成",
        done: 6 * 1024 * 1024,
        total: 6 * 1024 * 1024,
        current_file: null,
        started_at: "2026-12-26T13:10:00Z",
        finished_at: "2026-12-26T13:10:05Z",
        result: {
          remote_path: [
            "交大学习助手",
            "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
          ],
          file_name: "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
          size: 6 * 1024 * 1024,
          raw_bytes: 24 * 1024 * 1024,
          file_count: 1200,
          sha256: "0123456789abcdef",
          finished_at: "2026-12-26T13:10:05Z",
        },
        error: null,
      },
    });
    const restoreRunning = makeStatus({
      remote_backups: backupDone.remote_backups,
      backup_job: backupDone.backup_job,
      restore_job: {
        status: "running",
        phase: "restoring",
        message: "正在写入并备份冲突文件",
        done: 45,
        total: 100,
        current_file: "Courses/2026-2027 Fall/数据库原理/第3章.pdf.md",
        started_at: "2026-12-26T13:11:00Z",
        finished_at: null,
        result: null,
        error: null,
      },
    });
    const restoreDone = makeStatus({
      remote_backups: backupDone.remote_backups,
      backup_job: backupDone.backup_job,
      restore_job: {
        status: "completed",
        phase: "finished",
        message: "恢复完成",
        done: 100,
        total: 100,
        current_file: null,
        started_at: "2026-12-26T13:11:00Z",
        finished_at: "2026-12-26T13:11:08Z",
        result: {
          backup_name: "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
          restored_files: 90,
          unchanged_files: 8,
          conflicted_files: 2,
          preserved_local_files: 4,
          conflict_backup_relpath:
            ".restore-conflicts/20261226T131105Z-aa11bb22",
          finished_at: "2026-12-26T13:11:08Z",
        },
        error: null,
      },
    });

    vi.mocked(getKnowledgeCloudBackupStatus)
      .mockResolvedValueOnce(makeStatus())
      .mockResolvedValueOnce(backupRunning)
      .mockResolvedValueOnce(backupDone)
      .mockResolvedValueOnce(backupDone)
      .mockResolvedValueOnce(restoreRunning)
      .mockResolvedValueOnce(restoreDone)
      .mockResolvedValueOnce(restoreDone);

    render(
      <MotionConfig isStatic>
        <CloudDriveView />
      </MotionConfig>,
    );

    const tabs = screen.getByRole("tablist", { name: "交大云盘视图" });
    expect(
      within(tabs)
        .getAllByRole("tab")
        .map((tab) => tab.textContent),
    ).toEqual(["我的文件", "本地同步"]);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "知识库备份" }));
      await Promise.resolve();
    });

    const dialog = screen.getByRole("dialog", { name: "知识库云盘备份与恢复" });
    expect(
      within(dialog).getByRole("heading", { name: "交大云盘已连接" }),
    ).toBeTruthy();

    // 1. One-click backup
    await act(async () => {
      fireEvent.click(
        within(dialog).getByRole("button", { name: "一键备份知识库" }),
      );
      await Promise.resolve();
    });
    expect(startKnowledgeCloudBackup).toHaveBeenCalledTimes(1);
    expect(
      within(dialog).getByRole("progressbar", { name: "知识库备份进度" }),
    ).toBeTruthy();

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });
    expect(within(dialog).getByText("知识库已备份至交大云盘")).toBeTruthy();
    expect(
      within(dialog).getAllByText(
        /sjtu-knowledge-backup-20261226T131000Z-feedbeef\.zip/,
      ).length,
    ).toBeGreaterThan(0);

    // 2. One-click restore
    await act(async () => {
      fireEvent.click(
        within(dialog).getByRole("button", { name: "一键下载恢复" }),
      );
      await Promise.resolve();
    });
    expect(startKnowledgeCloudRestore).toHaveBeenCalledWith(
      "sjtu-knowledge-backup-20261226T131000Z-feedbeef.zip",
    );
    expect(
      within(dialog).getByRole("progressbar", { name: "知识库恢复进度" }),
    ).toBeTruthy();

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });
    expect(within(dialog).getByText("知识库已安全恢复到本地")).toBeTruthy();
    expect(
      within(dialog).getByText(".restore-conflicts/20261226T131105Z-aa11bb22"),
    ).toBeTruthy();

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("从课程知识库打开“云盘备份”弹窗验证错误提示、未连接状态与跨设备空库恢复", async () => {
    vi.mocked(startKnowledgeCloudBackup).mockRejectedValueOnce(
      new Error("上传失败 /Users/student/token=secret"),
    );

    const first = render(<KnowledgeCompilerView />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "云盘备份" }));
      await Promise.resolve();
    });

    const dialog = screen.getByRole("dialog", { name: "知识库云盘备份与恢复" });
    await act(async () => {
      fireEvent.click(
        within(dialog).getByRole("button", { name: "一键备份知识库" }),
      );
      await Promise.resolve();
    });

    const alert = within(dialog).getByRole("alert");
    expect(alert.textContent).not.toContain("/Users/student");
    expect(alert.textContent).not.toContain("secret");
    first.unmount();

    // Unavailable state disables actions and offers settings navigation
    vi.mocked(getKnowledgeCloudBackupStatus).mockResolvedValueOnce(
      makeStatus({
        available: false,
        availability_message:
          "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。",
        local_exists: false,
        remote_backups: [],
      }),
    );

    const second = render(<KnowledgeCompilerView />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "云盘备份" }));
      await Promise.resolve();
    });
    const dialog2 = screen.getByRole("dialog", {
      name: "知识库云盘备份与恢复",
    });
    expect(
      within(dialog2).getByRole("heading", { name: "尚未连接交大云盘" }),
    ).toBeTruthy();
    expect(
      (
        within(dialog2).getByRole("button", {
          name: "一键备份知识库",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(
      (
        within(dialog2).getByRole("button", {
          name: "一键下载恢复",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    second.unmount();

    // Empty local Knowledge Markdown device one-click restore completion
    vi.mocked(getKnowledgeCloudBackupStatus).mockResolvedValue(
      makeStatus({
        local_exists: false,
        restore_job: {
          status: "completed",
          phase: "finished",
          message: "恢复完成",
          done: 1200,
          total: 1200,
          current_file: null,
          started_at: "2026-12-26T13:12:00Z",
          finished_at: "2026-12-26T13:12:04Z",
          result: {
            backup_name: "sjtu-knowledge-backup-20261226T130500Z-a1b2c3d4.zip",
            restored_files: 1200,
            unchanged_files: 0,
            conflicted_files: 0,
            preserved_local_files: 0,
            conflict_backup_relpath: null,
            finished_at: "2026-12-26T13:12:04Z",
          },
          error: null,
        },
      }),
    );

    render(<KnowledgeCompilerView />);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "云盘备份" }));
      await Promise.resolve();
    });
    const dialog3 = screen.getByRole("dialog", {
      name: "知识库云盘备份与恢复",
    });
    expect(
      within(dialog3).getByText(/当前设备尚未生成本地 Knowledge Markdown/),
    ).toBeTruthy();
    expect(within(dialog3).getByText("知识库已安全恢复到本地")).toBeTruthy();
    expect(
      within(dialog3).getByText("已恢复 / 更新").nextSibling?.textContent,
    ).toBe("1,200");
  });
});

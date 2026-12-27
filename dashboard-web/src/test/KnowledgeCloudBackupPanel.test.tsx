// @vitest-environment jsdom

import { MotionConfig } from "motion/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CloudDriveView } from "@/components/CloudDriveView";
import { KnowledgeCloudBackupPanel } from "@/components/KnowledgeCloudBackupPanel";
import { KnowledgeCompilerView } from "@/components/KnowledgeCompilerView";
import {
  getKnowledgeCloudBackupStatus,
  startKnowledgeCloudBackup,
  startKnowledgeCloudRestore,
} from "@/lib/api";
import type { DrivePage, KnowledgeCloudBackupStatus } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api")>();
  return {
    ...actual,
    getKnowledgeCloudBackupStatus: vi.fn(),
    startKnowledgeCloudBackup: vi.fn(),
    startKnowledgeCloudRestore: vi.fn(),
    getDriveSpace: vi.fn(async () => ({
      capacity: 1024 ** 4,
      used: 100 * 1024 ** 3,
      available: 900 * 1024 ** 3,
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
      total_files: 25400,
      markdown_files: 22292,
      wiki_files: 14394,
      system_files: 3812,
      estimated_bytes: 98 * 1024 * 1024,
    },
    remote_backups: [
      {
        name: "sjtu-knowledge-backup-20261226T130000Z-a1b2c3d4.zip",
        path: [
          "交大学习助手",
          "sjtu-knowledge-backup-20261226T130000Z-a1b2c3d4.zip",
        ],
        size: 18 * 1024 * 1024,
        created_at: "2026-12-26T13:00:00Z",
        modified_at: "2026-12-26T13:00:05Z",
      },
      {
        name: "sjtu-knowledge-backup-20261225T100000Z-11223344.zip",
        path: [
          "交大学习助手",
          "sjtu-knowledge-backup-20261225T100000Z-11223344.zip",
        ],
        size: 16 * 1024 * 1024,
        created_at: "2026-12-25T10:00:00Z",
        modified_at: "2026-12-25T10:00:05Z",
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
  vi.mocked(startKnowledgeCloudBackup).mockResolvedValue({
    status: "started",
  });
  vi.mocked(startKnowledgeCloudRestore).mockResolvedValue({
    status: "started",
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("KnowledgeCloudBackupPanel", () => {
  it("挂载时调用 refresh=true 并展示云盘就绪状态、本地概览与备份列表", async () => {
    render(<KnowledgeCloudBackupPanel />);

    expect(
      await screen.findByRole("heading", { name: "交大云盘已连接" }),
    ).toBeTruthy();
    expect(getKnowledgeCloudBackupStatus).toHaveBeenCalledTimes(1);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenCalledWith(true);

    expect(screen.getByText(/云端目录：交大学习助手/)).toBeTruthy();
    const summary = screen.getByLabelText("本地知识库统计");
    expect(summary.textContent).toContain("25,400");
    expect(summary.textContent).toContain("22,292");
    expect(summary.textContent).toContain("14,394");
    expect(summary.textContent).toContain("3,812");
    expect(summary.textContent).toContain("98.0 MB");

    const select = screen.getByRole("combobox", {
      name: "选择云端备份",
    }) as HTMLSelectElement;
    expect(select.value).toBe(
      "sjtu-knowledge-backup-20261226T130000Z-a1b2c3d4.zip",
    );
    expect(screen.getByText(/\.restore-conflicts\//)).toBeTruthy();
  });

  it("点击刷新按钮时调用 getKnowledgeCloudBackupStatus(true)", async () => {
    render(<KnowledgeCloudBackupPanel />);
    await screen.findByRole("heading", { name: "交大云盘已连接" });

    fireEvent.click(screen.getByRole("button", { name: "刷新" }));

    await waitFor(() =>
      expect(getKnowledgeCloudBackupStatus).toHaveBeenCalledTimes(2),
    );
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(2, true);
  });

  it("一键备份触发轮询(refresh=false)并在完成后刷新(refresh=true)展示结果摘要", async () => {
    vi.useFakeTimers();
    const running = makeStatus({
      backup_job: {
        status: "running",
        phase: "uploading",
        message: "正在分片上传",
        done: 9 * 1024 * 1024,
        total: 18 * 1024 * 1024,
        current_file: "/Users/alice/Documents/sjtu-kb.zip",
        started_at: "2026-12-26T13:01:00Z",
        finished_at: null,
        result: null,
        error: null,
      },
    });
    const completed = makeStatus({
      backup_job: {
        status: "completed",
        phase: "finished",
        message: "备份完成",
        done: 18 * 1024 * 1024,
        total: 18 * 1024 * 1024,
        current_file: null,
        started_at: "2026-12-26T13:01:00Z",
        finished_at: "2026-12-26T13:01:20Z",
        result: {
          remote_path: [
            "交大学习助手",
            "sjtu-knowledge-backup-20261226T130120Z-deadbeef.zip",
          ],
          file_name: "sjtu-knowledge-backup-20261226T130120Z-deadbeef.zip",
          size: 18 * 1024 * 1024,
          raw_bytes: 98 * 1024 * 1024,
          file_count: 25400,
          sha256: "abc123",
          finished_at: "2026-12-26T13:01:20Z",
        },
        error: null,
      },
    });

    vi.mocked(getKnowledgeCloudBackupStatus)
      .mockResolvedValueOnce(makeStatus())
      .mockResolvedValueOnce(running)
      .mockResolvedValueOnce(completed)
      .mockResolvedValueOnce(completed);

    render(<KnowledgeCloudBackupPanel />);
    await act(async () => Promise.resolve());

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "一键备份知识库" }));
      await Promise.resolve();
    });

    expect(startKnowledgeCloudBackup).toHaveBeenCalledTimes(1);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(2, false);

    const progress = screen.getByRole("progressbar", {
      name: "知识库备份进度",
    });
    expect(progress.getAttribute("aria-valuenow")).toBe(
      String(9 * 1024 * 1024),
    );
    expect(screen.getByText(/正在上传至交大云盘/)).toBeTruthy();
    expect(screen.getByText(/~\/Documents\/sjtu-kb\.zip/)).toBeTruthy();
    expect(document.body.textContent).not.toContain("/Users/alice");

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });

    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(3, false);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(4, true);
    expect(screen.getByText("知识库已备份至交大云盘")).toBeTruthy();
    expect(
      screen.getByText("sjtu-knowledge-backup-20261226T130120Z-deadbeef.zip"),
    ).toBeTruthy();
  });

  it("一键下载恢复支持选择备份、轮询并在完成后展示冲突备份目录与统计", async () => {
    vi.useFakeTimers();
    const olderName = "sjtu-knowledge-backup-20261225T100000Z-11223344.zip";
    const runningRestore = makeStatus({
      restore_job: {
        status: "running",
        phase: "restoring",
        message: "正在写入本地目录",
        done: 50,
        total: 100,
        current_file: "Wiki/course/index.md",
        started_at: "2026-12-26T13:02:00Z",
        finished_at: null,
        result: null,
        error: null,
      },
    });
    const completedRestore = makeStatus({
      restore_job: {
        status: "completed",
        phase: "finished",
        message: "恢复完成",
        done: 100,
        total: 100,
        current_file: null,
        started_at: "2026-12-26T13:02:00Z",
        finished_at: "2026-12-26T13:02:10Z",
        result: {
          backup_name: olderName,
          restored_files: 85,
          unchanged_files: 12,
          conflicted_files: 3,
          preserved_local_files: 7,
          conflict_backup_relpath:
            ".restore-conflicts/20261226T130205Z-cafe1234",
          finished_at: "2026-12-26T13:02:10Z",
        },
        error: null,
      },
    });

    vi.mocked(getKnowledgeCloudBackupStatus)
      .mockResolvedValueOnce(makeStatus())
      .mockResolvedValueOnce(runningRestore)
      .mockResolvedValueOnce(completedRestore)
      .mockResolvedValueOnce(completedRestore);

    render(<KnowledgeCloudBackupPanel />);
    await act(async () => Promise.resolve());

    const select = screen.getByRole("combobox", { name: "选择云端备份" });
    fireEvent.change(select, { target: { value: olderName } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "一键下载恢复" }));
      await Promise.resolve();
    });

    expect(startKnowledgeCloudRestore).toHaveBeenCalledWith(olderName);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(2, false);
    expect(
      screen.getByRole("progressbar", { name: "知识库恢复进度" }),
    ).toBeTruthy();

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });

    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(3, false);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(4, true);
    expect(screen.getByText("知识库已安全恢复到本地")).toBeTruthy();
    expect(screen.getByText("已恢复 / 更新").nextSibling?.textContent).toBe(
      "85",
    );
    expect(screen.getByText("内容一致跳过").nextSibling?.textContent).toBe(
      "12",
    );
    expect(screen.getByText("冲突已备份").nextSibling?.textContent).toBe("3");
    expect(screen.getByText("保留本地文件").nextSibling?.textContent).toBe("7");
    expect(
      screen.getByText(".restore-conflicts/20261226T130205Z-cafe1234"),
    ).toBeTruthy();
  });

  it("任务失败时在过渡到 failed 后刷新并展示脱敏错误提示", async () => {
    vi.useFakeTimers();
    const running = makeStatus({
      backup_job: {
        status: "running",
        phase: "packaging",
        message: null,
        done: 1,
        total: 10,
        current_file: null,
        started_at: "2026-12-26T13:03:00Z",
        finished_at: null,
        result: null,
        error: null,
      },
    });
    const failed = makeStatus({
      backup_job: {
        status: "failed",
        phase: "uploading",
        message: null,
        done: 0,
        total: 10,
        current_file: null,
        started_at: "2026-12-26T13:03:00Z",
        finished_at: "2026-12-26T13:03:05Z",
        result: null,
        error: "上传 /Users/alice/Documents/a.zip 失败 token=secret123",
      },
    });

    vi.mocked(getKnowledgeCloudBackupStatus)
      .mockResolvedValueOnce(running)
      .mockResolvedValueOnce(failed)
      .mockResolvedValueOnce(failed);

    render(<KnowledgeCloudBackupPanel />);
    await act(async () => Promise.resolve());

    await act(async () => {
      vi.advanceTimersByTime(800);
      await Promise.resolve();
    });

    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(2, false);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(3, true);
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toContain("~/Documents/a.zip");
    expect(alert.textContent).not.toContain("/Users/alice");
    expect(alert.textContent).not.toContain("secret123");
  });

  it("未连接交大云盘时禁用操作并引导前往系统设置，接口异常显示重试", async () => {
    vi.mocked(getKnowledgeCloudBackupStatus).mockRejectedValueOnce(
      new Error("读取状态失败 /Users/alice/tmp"),
    );

    render(<KnowledgeCloudBackupPanel />);
    const errorAlert = await screen.findByRole("alert");
    expect(errorAlert.textContent).toContain("~/tmp");
    expect(errorAlert.textContent).not.toContain("/Users/alice");

    vi.mocked(getKnowledgeCloudBackupStatus).mockResolvedValueOnce(
      makeStatus({
        available: false,
        availability_message:
          "尚未连接交大云盘；请先登录校园账号或在“系统设置 → 交大云盘”配置 UserToken。",
        local_exists: false,
        remote_backups: [],
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    expect(
      await screen.findByRole("heading", { name: "尚未连接交大云盘" }),
    ).toBeTruthy();
    expect(
      (
        screen.getByRole("button", {
          name: "一键备份知识库",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(
      (
        screen.getByRole("button", {
          name: "一键下载恢复",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "前往系统设置" }));
    expect(window.location.hash).toBe("#/settings");
  });

  it("课程知识库与交大云盘均可打开知识库云盘备份与恢复弹窗且保持原有标签结构", async () => {
    const first = render(<KnowledgeCompilerView />);
    fireEvent.click(screen.getByRole("button", { name: "云盘备份" }));
    const dialog1 = await screen.findByRole("dialog", {
      name: "知识库云盘备份与恢复",
    });
    expect(
      await within(dialog1).findByRole("heading", { name: "交大云盘已连接" }),
    ).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    first.unmount();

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

    fireEvent.click(screen.getByRole("button", { name: "知识库备份" }));
    const dialog2 = await screen.findByRole("dialog", {
      name: "知识库云盘备份与恢复",
    });
    expect(
      await within(dialog2).findByRole("heading", { name: "交大云盘已连接" }),
    ).toBeTruthy();
  });

  it("备份或恢复在首次即时查询前即已完成时仍触发 refresh=true 刷新列表", async () => {
    const newBackupName = "sjtu-knowledge-backup-20261226T133500Z-feedface.zip";
    const completedBackupImmediate = makeStatus({
      backup_job: {
        status: "completed",
        phase: "finished",
        message: "备份完成",
        done: 1024,
        total: 1024,
        current_file: null,
        started_at: "2026-12-26T13:34:59Z",
        finished_at: "2026-12-26T13:35:00Z",
        result: {
          remote_path: ["交大学习助手", newBackupName],
          file_name: newBackupName,
          size: 1024,
          raw_bytes: 2048,
          file_count: 5,
          sha256: "deadbeef",
          finished_at: "2026-12-26T13:35:00Z",
        },
        error: null,
      },
    });
    const refreshedAfterBackup = makeStatus({
      remote_backups: [
        {
          name: newBackupName,
          path: ["交大学习助手", newBackupName],
          size: 1024,
          created_at: "2026-12-26T13:35:00Z",
          modified_at: "2026-12-26T13:35:00Z",
        },
        ...makeStatus().remote_backups,
      ],
      backup_job: completedBackupImmediate.backup_job,
    });
    const completedRestoreImmediate = makeStatus({
      remote_backups: refreshedAfterBackup.remote_backups,
      backup_job: completedBackupImmediate.backup_job,
      restore_job: {
        status: "completed",
        phase: "finished",
        message: "恢复完成",
        done: 5,
        total: 5,
        current_file: null,
        started_at: "2026-12-26T13:35:10Z",
        finished_at: "2026-12-26T13:35:11Z",
        result: {
          backup_name: newBackupName,
          restored_files: 5,
          unchanged_files: 0,
          conflicted_files: 0,
          preserved_local_files: 0,
          conflict_backup_relpath: null,
          finished_at: "2026-12-26T13:35:11Z",
        },
        error: null,
      },
    });

    vi.mocked(getKnowledgeCloudBackupStatus)
      .mockResolvedValueOnce(makeStatus())
      .mockResolvedValueOnce(completedBackupImmediate)
      .mockResolvedValueOnce(refreshedAfterBackup)
      .mockResolvedValueOnce(completedRestoreImmediate)
      .mockResolvedValueOnce(completedRestoreImmediate);

    render(<KnowledgeCloudBackupPanel />);
    await screen.findByRole("heading", { name: "交大云盘已连接" });

    fireEvent.click(screen.getByRole("button", { name: "一键备份知识库" }));
    await waitFor(() =>
      expect(getKnowledgeCloudBackupStatus).toHaveBeenCalledTimes(3),
    );
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(2, false);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(3, true);
    const select = (await screen.findByRole("combobox", {
      name: "选择云端备份",
    })) as HTMLSelectElement;
    expect(select.value).toBe(newBackupName);

    fireEvent.click(screen.getByRole("button", { name: "一键下载恢复" }));
    await waitFor(() =>
      expect(getKnowledgeCloudBackupStatus).toHaveBeenCalledTimes(5),
    );
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(4, false);
    expect(getKnowledgeCloudBackupStatus).toHaveBeenNthCalledWith(5, true);
    expect(screen.getByText("知识库已安全恢复到本地")).toBeTruthy();
  });
});

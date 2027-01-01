// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AssignmentsView } from "@/components/AssignmentsView";
import { PanFilePicker } from "@/components/PanFilePicker";
import * as api from "@/lib/api";
import type { AssignmentItem, SubmissionResult } from "@/lib/types";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@/test/render";

vi.mock("@/lib/api", () => ({
  getAssignments: vi.fn(),
  getAssignmentDetail: vi.fn(),
  openExternalAssignment: vi.fn(),
  pickAssignmentLocalFile: vi.fn(),
  registerAssignmentLocalFile: vi.fn(),
  submitAssignmentCloudFile: vi.fn(),
  submitAssignmentLocalFile: vi.fn(),
  submitAssignmentText: vi.fn(),
  submitAssignmentUrl: vi.fn(),
  getPanFiles: vi.fn(),
}));

const assignment: AssignmentItem = {
  course_id: "1",
  course_name: "人机交互",
  id: "2",
  name: "项目报告",
  description: "完成报告",
  due_at: "2026-09-23T12:00:00+08:00",
  unlock_at: null,
  lock_at: null,
  points_possible: 100,
  html_url: "https://oc.sjtu.edu.cn/courses/1/assignments/2",
  submission_types: ["online_text_entry"],
  submission: {
    id: null,
    workflow_state: "unsubmitted",
    submission_type: null,
    submitted_at: null,
    attempt: null,
    missing: false,
    late: false,
    score: null,
    grade: null,
    attachments: [],
  },
  can_submit: true,
  requires_external_submission: false,
  categories: ["today", "unsubmitted"],
};

const submittedAssignment: AssignmentItem = {
  ...assignment,
  submission: {
    ...assignment.submission!,
    id: 99,
    workflow_state: "submitted",
    submission_type: "online_text_entry",
    submitted_at: "2026-09-23T03:00:00Z",
    attempt: 1,
  },
  can_submit: false,
  categories: ["today", "submitted"],
};

afterEach(cleanup);

it("点击列表立即打开详情并等待接口，展示正文与已提交附件", async () => {
  let finish!: (value: AssignmentItem) => void;
  vi.mocked(api.getAssignmentDetail).mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  render(<AssignmentsView />);
  fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
  const detail = screen.getByRole("region", { name: "作业详情" });
  expect(detail.getAttribute("aria-busy")).toBe("true");
  expect(screen.getByText("正在读取作业详情…")).toBeTruthy();
  expect(document.activeElement).toBe(detail);
  await act(async () =>
    finish({
      ...submittedAssignment,
      description: "<p>请阅读要求后完成报告</p>",
      submission: {
        ...submittedAssignment.submission!,
        attachments: [{ id: 123, name: "报告附件.pdf" }],
      },
    }),
  );
  expect(screen.getByText("请阅读要求后完成报告")).toBeTruthy();
  expect(screen.getByText("报告附件.pdf")).toBeTruthy();
  expect(detail.textContent).toContain("截止时间");
  expect(detail.textContent).toContain("已提交");
  expect(api.getAssignmentDetail).toHaveBeenCalledWith(1, 2);
});

it("详情读取失败保留列表和选中项，可原位重试", async () => {
  vi.mocked(api.getAssignmentDetail).mockRejectedValueOnce(
    new Error("详情暂时离线"),
  );
  render(<AssignmentsView />);
  fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
  await screen.findByText("详情暂时离线");
  expect(
    screen
      .getByRole("button", { name: /项目报告/ })
      .getAttribute("aria-current"),
  ).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await screen.findByText("完成报告");
  expect(screen.queryByText("详情暂时离线")).toBeNull();
});

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(api.getAssignments).mockResolvedValue({
    category: "all",
    items: [assignment],
  });
  vi.mocked(api.getAssignmentDetail).mockResolvedValue(assignment);
});

describe("AssignmentsView", () => {
  it("等待后显现作业正文，同时保持分类按钮和原根节点", async () => {
    let finish:
      | ((value: { category: "all"; items: AssignmentItem[] }) => void)
      | undefined;
    vi.mocked(api.getAssignments).mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    const { container } = render(<AssignmentsView />);
    const root = container.querySelector(".v2-assignments-page") as HTMLElement;
    expect(root.getAttribute("data-content-reveal")).toBe("loading");
    await waitFor(() => expect(api.getAssignments).toHaveBeenCalledWith("all"));
    expect(
      screen.getByRole("tab", { name: "全部" }).getAttribute("aria-selected"),
    ).toBe("true");
    expect(screen.getByRole("tab", { name: "今天" })).toBeTruthy();
    finish?.({ category: "all", items: [assignment] });
    await screen.findByText("项目报告");
    expect(container.querySelector(".v2-assignments-page")).toBe(root);
    expect(root.getAttribute("data-content-reveal")).toBe("ready");
    expect(root.style.getPropertyValue("--content-reveal-duration")).toBe(
      "240ms",
    );
  });

  it("offers all nine classifications and reloads the selected category", async () => {
    render(<AssignmentsView />);
    for (const label of [
      "全部",
      "今天",
      "即将截止",
      "已逾期",
      "缺交",
      "未提交",
      "已提交",
      "待批改",
      "已评分",
    ]) {
      expect(screen.getByRole("tab", { name: label })).toBeTruthy();
    }
    fireEvent.click(screen.getByRole("tab", { name: "已评分" }));
    await waitFor(() =>
      expect(api.getAssignments).toHaveBeenLastCalledWith("graded"),
    );
  });

  it("shows localized deadline and submission status badges", async () => {
    const variants: AssignmentItem[] = [
      {
        ...assignment,
        id: "missing",
        name: "缺交作业",
        categories: ["missing"],
        submission: { ...assignment.submission!, missing: true },
      },
      {
        ...assignment,
        id: "late",
        name: "逾期作业",
        categories: ["overdue"],
        submission: { ...assignment.submission!, late: true },
      },
      { ...assignment, id: "today", name: "今日作业" },
      {
        ...submittedAssignment,
        id: "submitted",
        name: "已交作业",
        categories: ["submitted"],
      },
      {
        ...submittedAssignment,
        id: "graded",
        name: "已评分作业",
        categories: ["graded"],
        submission: {
          ...submittedAssignment.submission!,
          workflow_state: "graded",
        },
      },
    ];
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: variants,
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(variants[4]);

    render(<AssignmentsView />);

    const expected = [
      ["缺交作业", "danger", "缺交"],
      ["逾期作业", "danger", "已逾期"],
      ["今日作业", "warning", "今天截止"],
      ["已交作业", "success", "已提交"],
      ["已评分作业", "info", "已评分"],
    ];
    for (const [name, tone, label] of expected) {
      const card = await screen.findByRole("button", {
        name: new RegExp(name),
      });
      expect(card.getAttribute("data-tone")).toBe(tone);
      expect(card.textContent).toContain(label);
    }

    fireEvent.click(screen.getByRole("button", { name: /已评分作业/ }));
    await waitFor(() =>
      expect(screen.getByText("提交状态").parentElement?.textContent).toContain(
        "已评分",
      ),
    );
  });

  it("only offers an external fallback when Canvas marks the task as LTI", async () => {
    const external = {
      ...assignment,
      submission_types: ["external_tool"],
      can_submit: false,
      requires_external_submission: true,
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [external],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(external);
    vi.mocked(api.openExternalAssignment).mockResolvedValue({
      verified: false,
      status: "requires_external_submission",
      message: "已打开",
      submission_type: "external_tool",
      submission_id: null,
      submitted_at: null,
      attempt: null,
      attachments: [],
      workflow_state: null,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    expect(await screen.findByText("此作业由外部工具接管")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /打开外部工具/ }));
    await waitFor(() =>
      expect(api.openExternalAssignment).toHaveBeenCalledWith(1, 2),
    );
  });

  it("opens a calendar assignment directly in the in-app submission workspace", async () => {
    const handled = vi.fn();
    render(
      <AssignmentsView
        initialTarget={{ courseId: 1, assignmentId: 2 }}
        onInitialTargetHandled={handled}
      />,
    );

    expect(
      await screen.findByRole("heading", { name: "在 App 内提交" }),
    ).toBeTruthy();
    expect(screen.getByLabelText("文本内容")).toBeTruthy();
    expect(api.getAssignmentDetail).toHaveBeenCalledWith(1, 2);
    expect(handled).toHaveBeenCalledOnce();
    expect(screen.queryByRole("button", { name: /在 Canvas 打开/ })).toBeNull();
  });

  it("requires confirmation and closes submission state after verified success", async () => {
    vi.mocked(api.getAssignments)
      .mockResolvedValueOnce({ category: "today", items: [assignment] })
      .mockResolvedValueOnce({
        category: "today",
        items: [submittedAssignment],
      });
    vi.mocked(api.getAssignmentDetail)
      .mockResolvedValueOnce(assignment)
      .mockResolvedValueOnce(submittedAssignment);
    vi.mocked(api.submitAssignmentText).mockResolvedValue({
      verified: true,
      status: "verified",
      message: null,
      submission_type: "online_text_entry",
      submission_id: 99,
      submitted_at: "2026-09-23T03:00:00Z",
      attempt: 1,
      attachments: [],
      workflow_state: "submitted",
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    fireEvent.change(await screen.findByLabelText("文本内容"), {
      target: { value: "我的答案" },
    });
    fireEvent.click(screen.getByRole("button", { name: "准备提交文本" }));
    expect(
      screen.getByRole("alertdialog").closest("[data-modal-layer]")
        ?.parentElement,
    ).toBe(document.body);
    expect(api.submitAssignmentText).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog").textContent).toContain("人机交互");
    expect(screen.getByRole("alertdialog").textContent).toContain("文本提交");
    fireEvent.click(screen.getByRole("button", { name: "确认提交" }));
    expect(await screen.findByText("提交已由 Canvas 验证")).toBeTruthy();
    expect(screen.getByText("提交 ID：99")).toBeTruthy();
    await waitFor(() => {
      expect(screen.getAllByText("已提交").length).toBeGreaterThan(0);
      expect(api.getAssignmentDetail).toHaveBeenCalledTimes(2);
      expect(api.getAssignments).toHaveBeenCalledTimes(2);
    });
    expect(screen.queryByLabelText("文本内容")).toBeNull();
  });

  it("提交请求进行中时 Escape 不会关闭确认弹窗", async () => {
    let resolveSubmission!: (value: SubmissionResult) => void;
    vi.mocked(api.submitAssignmentText).mockReturnValue(
      new Promise((resolve) => {
        resolveSubmission = resolve;
      }),
    );
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    fireEvent.change(await screen.findByLabelText("文本内容"), {
      target: { value: "我的答案" },
    });
    fireEvent.click(screen.getByRole("button", { name: "准备提交文本" }));
    fireEvent.click(screen.getByRole("button", { name: "确认提交" }));

    expect(
      await screen.findByRole("button", { name: "提交并验证中…" }),
    ).toBeTruthy();
    expect(screen.getByRole("alertdialog").getAttribute("aria-busy")).toBe(
      "true",
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.getByRole("alertdialog")).toBeTruthy();

    resolveSubmission({
      verified: true,
      status: "verified",
      message: null,
      submission_type: "online_text_entry",
      submission_id: 99,
      submitted_at: "2026-09-23T03:00:00Z",
      attempt: 1,
      attachments: [],
      workflow_state: "submitted",
    });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("requires confirmation for URL, local file, and Pan file", async () => {
    const allTypes = {
      ...assignment,
      submission_types: ["online_url", "online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [allTypes],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(allTypes);
    vi.mocked(api.pickAssignmentLocalFile).mockResolvedValue({
      cancelled: false,
      path: "/safe/report.pdf",
      name: "report.pdf",
      size: 12,
    });
    vi.mocked(api.getPanFiles).mockResolvedValue({
      remote_path: "",
      page: 1,
      page_size: 50,
      total: 1,
      has_more: false,
      items: [
        {
          remote_path: "cloud.pdf",
          name: "cloud.pdf",
          is_directory: false,
          size: 12,
          modified_at: null,
        },
      ],
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));

    fireEvent.change(await screen.findByLabelText("作业网址"), {
      target: { value: "https://example.edu/work" },
    });
    fireEvent.click(screen.getByRole("button", { name: "准备提交网址" }));
    expect(api.submitAssignmentUrl).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog").textContent).toContain("网址提交");
    fireEvent.click(screen.getByRole("button", { name: "取消" }));

    fireEvent.click(screen.getByRole("button", { name: "选择本地文件" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "准备提交本地文件" }),
    );
    expect(api.submitAssignmentLocalFile).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog").textContent).toContain("report.pdf");
    fireEvent.click(screen.getByRole("button", { name: "取消" }));

    fireEvent.click(screen.getByRole("button", { name: "从交大云盘选择" }));
    fireEvent.click(
      (await screen.findByText("cloud.pdf")).closest(
        "button",
      ) as HTMLButtonElement,
    );
    expect(api.submitAssignmentCloudFile).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog").textContent).toContain("cloud.pdf");
  });

  it("registers a dropped assignment file and keeps the confirmation step", async () => {
    const uploadAssignment = {
      ...assignment,
      submission_types: ["online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [uploadAssignment],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(uploadAssignment);
    vi.mocked(api.registerAssignmentLocalFile).mockResolvedValue({
      cancelled: false,
      path: "/safe/HW1 中宏.docx",
      name: "HW1 中宏.docx",
      size: 12,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    const dropzone = (await screen.findByText("文件作答")).closest(
      ".assignment-file-dropzone",
    ) as HTMLDivElement;
    const file = new File(["answer"], "HW1 中宏.docx");
    Object.defineProperty(file, "path", { value: "/safe/HW1 中宏.docx" });
    const dataTransfer = {
      types: ["Files"],
      files: [file],
      dropEffect: "none",
    };

    fireEvent.dragEnter(dropzone, { dataTransfer });
    expect(dropzone.className).toContain("assignment-file-dropzone-active");
    expect(screen.getByText("松开即可添加文件")).toBeTruthy();
    const documentDrop = vi.fn();
    document.addEventListener("drop", documentDrop);
    fireEvent.drop(dropzone, { dataTransfer });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          files: [
            { path: "/safe/HW1 中宏.docx", drop_token: "drop-token-hw1" },
          ],
        },
      }),
    );
    document.removeEventListener("drop", documentDrop);
    expect(documentDrop).toHaveBeenCalledTimes(1);

    await waitFor(() =>
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledWith(
        "/safe/HW1 中宏.docx",
        "drop-token-hw1",
      ),
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "准备提交本地文件" }),
    );
    expect(api.submitAssignmentLocalFile).not.toHaveBeenCalled();
    expect(screen.getByRole("alertdialog").textContent).toContain(
      "HW1 中宏.docx",
    );
  });

  it("uses native paths only for a drop on the file answer area", async () => {
    const uploadAssignment = {
      ...assignment,
      submission_types: ["online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [uploadAssignment],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(uploadAssignment);
    vi.mocked(api.registerAssignmentLocalFile).mockResolvedValue({
      cancelled: false,
      path: "/safe/first.pdf",
      name: "first.pdf",
      size: 12,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));

    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          files: [{ path: "/safe/outside.pdf", drop_token: "outside" }],
        },
      }),
    );
    expect(api.registerAssignmentLocalFile).not.toHaveBeenCalled();

    const dropzone = (await screen.findByText("文件作答")).closest(
      ".assignment-file-dropzone",
    ) as HTMLDivElement;
    const file = new File(["answer"], "first.pdf");
    fireEvent.drop(dropzone, {
      dataTransfer: { types: ["Files"], files: [file], dropEffect: "none" },
    });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          files: [
            { path: "/safe/first.pdf", drop_token: "first-token" },
            { path: "/safe/second.pdf", drop_token: "second-token" },
          ],
        },
      }),
    );
    await waitFor(() =>
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledWith(
        "/safe/first.pdf",
        "first-token",
      ),
    );
    expect(await screen.findByText(/已使用拖入的第一个文件/)).toBeTruthy();
  });

  it("uses a native path that arrives before the WebKit drop event", async () => {
    const uploadAssignment = {
      ...assignment,
      submission_types: ["online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [uploadAssignment],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(uploadAssignment);
    vi.mocked(api.registerAssignmentLocalFile).mockResolvedValue({
      cancelled: false,
      path: "/safe/early.pdf",
      name: "early.pdf",
      size: 12,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));

    const dropzone = (await screen.findByText("文件作答")).closest(
      ".assignment-file-dropzone",
    ) as HTMLDivElement;
    const dataTransfer = {
      types: ["Files"],
      files: [new File(["answer"], "early.pdf")],
      dropEffect: "none",
    };
    fireEvent.dragEnter(dropzone, { dataTransfer });
    window.dispatchEvent(
      new CustomEvent("sjtu-native-file-drop", {
        detail: {
          files: [{ path: "/safe/early.pdf", drop_token: "early-token" }],
        },
      }),
    );
    fireEvent.drop(dropzone, { dataTransfer });

    await waitFor(() =>
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledWith(
        "/safe/early.pdf",
        "early-token",
      ),
    );
    expect(screen.queryByText(/无法读取拖入文件的本地路径/)).toBeNull();
  });

  it("ignores a stale dropped-file registration result", async () => {
    const uploadAssignment = {
      ...assignment,
      submission_types: ["online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [uploadAssignment],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(uploadAssignment);
    type Registration = Awaited<
      ReturnType<typeof api.registerAssignmentLocalFile>
    >;
    let resolveFirst: (value: Registration) => void = () => undefined;
    let resolveSecond: (value: Registration) => void = () => undefined;
    vi.mocked(api.registerAssignmentLocalFile)
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveSecond = resolve;
          }),
      );
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    const dropzone = (await screen.findByText("文件作答")).closest(
      ".assignment-file-dropzone",
    ) as HTMLDivElement;
    const drop = (path: string, dropToken: string) => {
      const file = new File(["answer"], path.split("/").at(-1) || "file");
      fireEvent.drop(dropzone, {
        dataTransfer: { types: ["Files"], files: [file], dropEffect: "none" },
      });
      window.dispatchEvent(
        new CustomEvent("sjtu-native-file-drop", {
          detail: { files: [{ path, drop_token: dropToken }] },
        }),
      );
    };

    drop("/safe/first.pdf", "first-token");
    drop("/safe/second.pdf", "second-token");
    await waitFor(() =>
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledTimes(2),
    );
    await act(async () => {
      resolveSecond({
        cancelled: false,
        path: "/safe/second.pdf",
        name: "second.pdf",
        size: 12,
      });
    });
    expect(await screen.findByText("second.pdf")).toBeTruthy();

    await act(async () => {
      resolveFirst({
        cancelled: false,
        path: "/safe/first.pdf",
        name: "first.pdf",
        size: 12,
      });
    });
    expect(screen.queryByText("first.pdf")).toBeNull();
    expect(screen.getByText("second.pdf")).toBeTruthy();
  });

  it("clears an older native fallback when a later native drop succeeds", async () => {
    const uploadAssignment = {
      ...assignment,
      submission_types: ["online_upload"],
    };
    vi.mocked(api.getAssignments).mockResolvedValue({
      category: "today",
      items: [uploadAssignment],
    });
    vi.mocked(api.getAssignmentDetail).mockResolvedValue(uploadAssignment);
    vi.mocked(api.registerAssignmentLocalFile).mockResolvedValue({
      cancelled: false,
      path: "/safe/retry.pdf",
      name: "retry.pdf",
      size: 12,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    const dropzone = (await screen.findByText("文件作答")).closest(
      ".assignment-file-dropzone",
    ) as HTMLDivElement;
    vi.useFakeTimers();
    try {
      fireEvent.drop(dropzone, {
        dataTransfer: {
          types: ["Files"],
          files: [new File(["answer"], "missing-path.pdf")],
          dropEffect: "none",
        },
      });
      const retry = new File(["answer"], "retry.pdf");
      fireEvent.drop(dropzone, {
        dataTransfer: {
          types: ["Files"],
          files: [retry],
          dropEffect: "none",
        },
      });
      window.dispatchEvent(
        new CustomEvent("sjtu-native-file-drop", {
          detail: {
            files: [{ path: "/safe/retry.pdf", drop_token: "retry-token" }],
          },
        }),
      );
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1_000);
      });
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledTimes(1);
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledWith(
        "/safe/retry.pdf",
        "retry-token",
      );
      expect(screen.queryByText(/无法读取拖入文件的本地路径/)).toBeNull();
      window.dispatchEvent(
        new CustomEvent("sjtu-native-file-drop", {
          detail: {
            files: [{ path: "/safe/stale.pdf", drop_token: "stale-token" }],
          },
        }),
      );
      expect(api.registerAssignmentLocalFile).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("does not show success when verification is false", async () => {
    vi.mocked(api.submitAssignmentText).mockResolvedValue({
      verified: false,
      status: "unverified",
      message: "验证失败",
      submission_type: "online_text_entry",
      submission_id: null,
      submitted_at: null,
      attempt: null,
      attachments: [],
      workflow_state: null,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    fireEvent.change(await screen.findByLabelText("文本内容"), {
      target: { value: "我的答案" },
    });
    fireEvent.click(screen.getByRole("button", { name: "准备提交文本" }));
    fireEvent.click(screen.getByRole("button", { name: "确认提交" }));
    await waitFor(() => expect(api.submitAssignmentText).toHaveBeenCalled());
    const dialog = screen.getByRole("alertdialog");
    expect(dialog.getAttribute("aria-busy")).toBe("false");
    expect((await screen.findByRole("alert")).textContent).toContain(
      "验证失败",
    );
    expect(screen.getByRole("button", { name: "重新提交" })).toBeTruthy();
    expect(screen.queryByText("提交已由 Canvas 验证")).toBeNull();
  });

  it("hides document search bar for brief assignment descriptions and keeps it for long ones", async () => {
    vi.mocked(api.getAssignmentDetail).mockResolvedValueOnce({
      ...assignment,
      description: "<p>hw1.zip</p>",
    });
    const { unmount } = render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    await screen.findByText("hw1.zip");
    expect(screen.queryByRole("searchbox", { name: "搜索文档" })).toBeNull();
    unmount();

    const longDesc = `<p>${"请按要求完成完整实验报告并附测试数据与分析结论。".repeat(20)}</p>`;
    vi.mocked(api.getAssignmentDetail).mockResolvedValueOnce({
      ...assignment,
      description: longDesc,
    });
    render(<AssignmentsView />);
    fireEvent.click(await screen.findByRole("button", { name: /项目报告/ }));
    expect(
      await screen.findByRole("searchbox", { name: "搜索文档" }),
    ).toBeTruthy();
  });
});

describe("PanFilePicker", () => {
  it("navigates directories and selects a cloud file", async () => {
    vi.mocked(api.getPanFiles)
      .mockResolvedValueOnce({
        remote_path: "",
        page: 1,
        page_size: 50,
        total: 1,
        has_more: false,
        items: [
          {
            remote_path: "课程",
            name: "课程",
            is_directory: true,
            size: null,
            modified_at: null,
          },
        ],
      })
      .mockResolvedValueOnce({
        remote_path: "课程",
        page: 1,
        page_size: 50,
        total: 1,
        has_more: false,
        items: [
          {
            remote_path: "课程/report.pdf",
            name: "report.pdf",
            is_directory: false,
            size: 12,
            modified_at: "2026-09-23",
          },
        ],
      });
    const selected = vi.fn();
    render(<PanFilePicker onSelect={selected} />);
    fireEvent.click(
      (await screen.findByText("课程")).closest("button") as HTMLButtonElement,
    );
    fireEvent.click(
      (await screen.findByText("report.pdf")).closest(
        "button",
      ) as HTMLButtonElement,
    );
    expect(selected).toHaveBeenCalledWith(
      expect.objectContaining({ remote_path: "课程/report.pdf" }),
    );
  });
});

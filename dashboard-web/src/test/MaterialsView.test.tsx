// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MaterialsView } from "@/components/MaterialsView";
import {
  getMediaPreview,
  invoke,
  moveMaterial,
  previewMaterial,
  restoreMaterialAuto,
} from "@/lib/api";
import type { MaterialTree } from "@/lib/types";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@/test/render";

vi.mock("@/lib/api", () => ({
  getMediaPreview: vi.fn(),
  invoke: vi.fn(),
  moveMaterial: vi.fn(),
  previewMaterial: vi.fn(),
  restoreMaterialAuto: vi.fn(),
}));

const categories = [
  { id: "assignments", label: "课程作业" },
  { id: "courseware", label: "课件" },
  { id: "other", label: "其他" },
];

const tree: MaterialTree = {
  categories,
  download_statuses: ["all", "downloaded", "cloud_only", "pending", "failed"],
  root: {
    id: "root",
    kind: "root",
    name: "全部资料",
    children: [
      {
        id: "term:0",
        kind: "term",
        name: "2026 Fall",
        children: [
          {
            id: "course:course-1",
            kind: "course",
            name: "自然语言处理",
            course_id: "course-1",
            children: [
              {
                id: "category:course-1:assignments",
                kind: "category",
                name: "课程作业",
                course_id: "course-1",
                category: "assignments",
                children: [],
              },
              {
                id: "category:course-1:courseware",
                kind: "category",
                name: "课件",
                course_id: "course-1",
                category: "courseware",
                children: [
                  {
                    id: "folder:1:courseware:10",
                    kind: "folder",
                    name: "Week 1",
                    course_id: "course-1",
                    category: "courseware",
                    children: [
                      {
                        id: "file:file-1",
                        kind: "file",
                        name: "讲义.pdf",
                        source_id: "file-1",
                        course_id: "course-1",
                        category: "courseware",
                        manual_override: true,
                        download_status: "pending",
                      },
                    ],
                  },
                  {
                    id: "file:file-3",
                    kind: "file",
                    name: "概览.pdf",
                    source_id: "file-3",
                    course_id: "course-1",
                    category: "courseware",
                    download_status: "pending",
                  },
                ],
              },
              {
                id: "category:course-1:other",
                kind: "category",
                name: "其他",
                course_id: "course-1",
                category: "other",
                children: [],
              },
            ],
          },
          {
            id: "course:course-2",
            kind: "course",
            name: "数据库",
            course_id: "course-2",
            children: [
              {
                id: "category:course-2:assignments",
                kind: "category",
                name: "课程作业",
                course_id: "course-2",
                category: "assignments",
                children: [],
              },
            ],
          },
        ],
      },
    ],
  },
};

function dataTransfer() {
  return {
    effectAllowed: "none",
    dropEffect: "none",
    setData: vi.fn(),
    getData: vi.fn(),
  };
}

function findMaterial(
  node: import("@/lib/types").MaterialNode,
  sourceId: string,
): import("@/lib/types").MaterialNode | undefined {
  if (node.source_id === sourceId) return node;
  for (const child of node.children ?? []) {
    const found = findMaterial(child, sourceId);
    if (found) return found;
  }
  return undefined;
}

async function renderFile() {
  render(<MaterialsView />);
  const course = await screen.findByRole("treeitem", {
    name: "自然语言处理",
  });
  fireEvent.click(course);
  const coursewareTarget = document.querySelector<HTMLElement>(
    '[data-material-target-id="category:course-1:courseware"]',
  );
  expect(coursewareTarget).toBeTruthy();
  fireEvent.click(coursewareTarget as HTMLElement);
  const folderTarget = document.querySelector<HTMLElement>(
    '[data-material-target-id="folder:1:courseware:10"]',
  );
  expect(folderTarget).toBeTruthy();
  fireEvent.click(folderTarget as HTMLElement);
  return await screen.findByRole("listitem", { name: "讲义.pdf" });
}

beforeEach(() => {
  vi.clearAllMocks();
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    value: undefined,
  });
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    value: 1024,
  });
  const base = structuredClone(tree);
  Object.assign(findMaterial(base.root, "file-1")!, {
    can_preview: true,
    markdown_ready: true,
  });
  vi.mocked(invoke).mockResolvedValue(base);
  vi.mocked(moveMaterial).mockResolvedValue({
    source_id: "file-1",
    status: "saved",
    local_path: null,
  });
  vi.mocked(previewMaterial).mockResolvedValue({
    kind: "pdf",
    name: "讲义.pdf",
    data_url: "data:application/pdf;base64,cGRm",
  });
  vi.mocked(restoreMaterialAuto).mockResolvedValue({
    source_id: "file-1",
    status: "saved",
    local_path: null,
  });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    value: 1024,
  });
});

async function previewRow(row: HTMLElement) {
  fireEvent.click(within(row).getByRole("button"));
  return await screen.findByRole("dialog");
}
describe("当前资料目录与文件预览", () => {
  it("无 Markdown 的课程 XLSX 复用工作表预览并可切换单元格", async () => {
    const base = structuredClone(tree);
    Object.assign(findMaterial(base.root, "file-1")!, {
      name: "成绩.xlsx",
      can_preview: true,
      markdown_ready: false,
    });
    vi.mocked(invoke).mockResolvedValue(base);
    vi.mocked(getMediaPreview).mockResolvedValue({
      kind: "xlsx",
      name: "成绩.xlsx",
      sheets: [{ name: "表一", rows: [["旧文本"]] }],
    });
    vi.mocked(previewMaterial).mockResolvedValue({
      kind: "spreadsheet",
      name: "成绩.xlsx",
      format: "xlsx",
      sheets: [
        {
          name: "表一",
          rows: [
            ["学生", "成绩"],
            ["同学", "95"],
          ],
          row_count: 2,
          column_count: 2,
          truncated: false,
        },
        {
          name: "表二",
          rows: [["第二张表"]],
          row_count: 1,
          column_count: 1,
          truncated: false,
        },
      ],
    });
    render(<MaterialsView />);
    fireEvent.click(
      await screen.findByRole("treeitem", { name: "自然语言处理" }),
    );
    fireEvent.click(
      document.querySelector<HTMLElement>(
        '[data-material-target-id="category:course-1:courseware"]',
      )!,
    );
    fireEvent.click(
      document.querySelector<HTMLElement>(
        '[data-material-target-id="folder:1:courseware:10"]',
      )!,
    );
    const row = await screen.findByRole("listitem", { name: "成绩.xlsx" });
    await previewRow(row);
    expect(await screen.findByRole("table", { name: "表一" })).toBeTruthy();
    expect(previewMaterial).toHaveBeenCalledWith("file-1");
    expect(getMediaPreview).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "表二" }));
    expect(screen.getByRole("table", { name: "表二" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "A1 第二张表" }));
    expect(screen.getByLabelText("单元格内容").textContent).toContain(
      "第二张表",
    );
  });
  it("单击文件在浮层预览，关闭后仍保留目录", async () => {
    vi.mocked(previewMaterial).mockResolvedValue({
      kind: "text",
      name: "讲义.pdf · MD",
      text: "可阅读讲义",
    });
    const row = await renderFile();
    const dialog = await previewRow(row);
    expect(await screen.findByText("可阅读讲义")).toBeTruthy();
    expect(previewMaterial).toHaveBeenCalledWith("file-1");
    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭文件预览" }),
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("listitem", { name: "讲义.pdf" })).toBeTruthy();
  });
  it("空格使用相同预览入口", async () => {
    vi.mocked(previewMaterial).mockResolvedValue({
      kind: "text",
      name: "讲义.pdf · MD",
      text: "快捷预览正文",
    });
    const row = await renderFile();
    fireEvent.keyDown(within(row).getByRole("button"), { key: " " });
    await screen.findByText("快捷预览正文");
    expect(previewMaterial).toHaveBeenCalledOnce();
  });
  it("路径标记当前目录，返回上级保留同级文件", async () => {
    await renderFile();
    const crumbs = screen.getByRole("navigation", { name: "资料路径" });
    expect(crumbs.querySelector('[aria-current="location"]')?.textContent).toBe(
      "Week 1",
    );
    expect(crumbs.querySelector("i")?.getAttribute("aria-hidden")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "返回上级资料目录" }));
    expect(
      await screen.findByRole("listitem", { name: "概览.pdf" }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Week 1" })).toBeTruthy();
  });
  it("文件分类与恢复自动分类在预览内可操作", async () => {
    vi.mocked(previewMaterial).mockResolvedValue({
      kind: "text",
      name: "讲义.pdf · MD",
      text: "分类操作预览正文",
    });
    await previewRow(await renderFile());
    fireEvent.click(screen.getByRole("button", { name: "恢复自动分类" }));
    await waitFor(() =>
      expect(restoreMaterialAuto).toHaveBeenCalledWith("file-1"),
    );
    fireEvent.change(
      screen.getByRole("combobox", { name: "归档“讲义.pdf”到分类" }),
      { target: { value: "other" } },
    );
    await waitFor(() =>
      expect(moveMaterial).toHaveBeenCalledWith(
        "file-1",
        "category:course-1:other",
      ),
    );
  });
  it("同课程拖放成功，跨课程仍被拒绝", async () => {
    await renderFile();
    const row = screen.getByRole("listitem", { name: "讲义.pdf" });
    const transfer = dataTransfer();
    fireEvent.dragStart(row, { dataTransfer: transfer });
    const target = screen.getByRole("treeitem", {
      name: "其他，可接收同课程资料拖放",
    });
    fireEvent.drop(target, { dataTransfer: transfer });
    await waitFor(() =>
      expect(moveMaterial).toHaveBeenCalledWith(
        "file-1",
        "category:course-1:other",
      ),
    );
    vi.mocked(moveMaterial).mockClear();
    fireEvent.dragStart(row, { dataTransfer: transfer });
    fireEvent.click(screen.getByRole("treeitem", { name: "数据库" }));
    const cross = document.querySelector(
      '[data-material-target-id="category:course-2:assignments"]',
    )!;
    fireEvent.drop(cross, { dataTransfer: transfer });
    expect(moveMaterial).not.toHaveBeenCalled();
  });
  it("搜索覆盖全部资料并可清除", async () => {
    render(<MaterialsView />);
    const input = await screen.findByRole("textbox", { name: "搜索文件名" });
    fireEvent.change(input, { target: { value: "讲义" } });
    expect(
      await screen.findByRole("listitem", { name: "讲义.pdf" }),
    ).toBeTruthy();
    fireEvent.change(input, { target: { value: "不存在" } });
    expect(screen.getByText("没有匹配资料")).toBeTruthy();
    fireEvent.change(input, { target: { value: "" } });
    expect(screen.queryByText("没有匹配资料")).toBeNull();
  });
  it("根目录展示下一层文件夹，打开后才展示内容", async () => {
    render(<MaterialsView />);
    await screen.findByRole("button", { name: "2026 Fall" });
    expect(screen.queryByRole("listitem", { name: "讲义.pdf" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "2026 Fall" }));
    expect(screen.getByRole("button", { name: "自然语言处理" })).toBeTruthy();
  });
  it("没有子目录时使用当前空态", async () => {
    vi.mocked(invoke).mockResolvedValue({
      ...tree,
      root: { ...tree.root, children: undefined },
    });
    render(<MaterialsView />);
    await screen.findByText("暂无课程资料");
    expect(document.querySelector(".finder")).toBeNull();
  });
  it("选择空分类显示真实目录空态，搜索不会保留上一文件的选中", async () => {
    render(<MaterialsView />);
    const course = await screen.findByRole("treeitem", {
      name: "自然语言处理",
    });
    fireEvent.click(course);
    const target = document.querySelector<HTMLElement>(
      '[data-material-target-id="category:course-1:assignments"]',
    );
    fireEvent.click(target!);
    expect(screen.getByText("当前目录为空")).toBeTruthy();
    expect(
      target?.closest('[role="treeitem"]')?.getAttribute("aria-selected"),
    ).toBe("true");
    expect(screen.queryByText("加载失败")).toBeNull();
  });
  it("加载错误可重试且不回退旧界面", async () => {
    vi.mocked(invoke).mockRejectedValueOnce(new Error("暂时离线"));
    render(<MaterialsView />);
    await screen.findByText("暂时离线");
    fireEvent.click(screen.getByRole("button", { name: "重试" }));
    await screen.findByRole("button", { name: "2026 Fall" });
    expect(document.querySelector(".finder")).toBeNull();
  });
  it("云端文件在预览显示真实路径，不提供本地定位", async () => {
    const t = structuredClone(tree);
    Object.assign(findMaterial(t.root, "file-1")!, {
      cloud_ready: true,
      markdown_ready: true,
      cloud_path: "云盘/讲义.pdf",
      local_path: null,
      can_preview: true,
    });
    vi.mocked(invoke).mockResolvedValue(t);
    vi.mocked(previewMaterial).mockResolvedValue({
      kind: "text",
      name: "讲义.pdf · MD",
      text: "云端内容",
    });
    await previewRow(await renderFile());
    await screen.findByText("云端内容");
    expect(screen.getByText("云盘/讲义.pdf")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "在文件夹中显示" })).toBeNull();
  });
  it("复选框批量下载只调用一次压缩包接口", async () => {
    vi.mocked(invoke).mockImplementation(async (action) =>
      action === "material_download_bundle"
        ? { status: "saved", file_count: 1 }
        : tree,
    );
    await renderFile();
    fireEvent.click(
      screen.getByRole("checkbox", { name: "选择资料 讲义.pdf" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "打包下载 (1)" }));
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("material_download_bundle", {
        source_ids: ["file-1"],
      }),
    );
    expect(
      vi
        .mocked(invoke)
        .mock.calls.filter(([action]) => action === "material_download_bundle"),
    ).toHaveLength(1);
  });
});

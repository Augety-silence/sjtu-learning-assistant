// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MaterialsView } from "@/components/MaterialsView";
import { invoke } from "@/lib/api";
import type { MaterialNode, MaterialTree } from "@/lib/types";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({
  invoke: vi.fn(),
  getMediaPreview: vi.fn(),
  previewMaterial: vi.fn(),
  moveMaterial: vi.fn(),
  restoreMaterialAuto: vi.fn(),
}));

const file = (id: string, name: string, sourceId = id): MaterialNode => ({
  id,
  kind: "file",
  name,
  source_id: sourceId,
  download_status: "downloaded",
});
const tree: MaterialTree = {
  categories: [],
  download_statuses: [],
  root: {
    id: "root",
    kind: "root",
    name: "全部资料",
    children: [
      {
        id: "course-a",
        kind: "course",
        name: "课程甲",
        children: [
          file("a", "课件甲.pdf", "source-a"),
          {
            id: "folder-a",
            kind: "folder",
            name: "嵌套资料",
            children: [
              {
                id: "folder-deep",
                kind: "folder",
                name: "深层目录",
                children: [file("n", "深层课件.pdf", "source-n")],
              },
            ],
          },
          file("alias-n", "深层课件副本.pdf", "source-n"),
          { id: "empty", kind: "folder", name: "空文件夹", children: [] },
        ],
      },
      {
        id: "course-b",
        kind: "course",
        name: "课程乙",
        children: [file("b", "课件乙.pdf", "source-b")],
      },
    ],
  },
};

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(invoke).mockImplementation(async (action) =>
    action === "material_tree"
      ? tree
      : { status: "saved", message: "资料压缩包已保存" },
  );
});
afterEach(cleanup);

async function openCourse(name = "课程甲") {
  render(<MaterialsView />);
  fireEvent.click(await screen.findByRole("button", { name }));
  await screen.findByRole("checkbox", { name: "全选资料" });
}
function goRoot() {
  fireEvent.click(screen.getByRole("button", { name: "全部资料" }));
}
function selectedCount(count: number) {
  return screen.getByRole<HTMLButtonElement>("button", {
    name: `打包下载 (${count})`,
  });
}
function selectFile(name: string) {
  fireEvent.click(screen.getByRole("checkbox", { name: `选择资料 ${name}` }));
}

describe("课件资料跨层级选择与 ZIP 下载", () => {
  it("搜索时全选全部文件夹仍覆盖整棵资料树", async () => {
    await openCourse("课程乙");
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "课件乙" },
    });
    fireEvent.click(screen.getByRole("button", { name: "全选全部文件夹" }));
    expect(selectedCount(3)).toBeTruthy();
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: "全选资料" })
        .checked,
    ).toBe(true);
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "" },
    });
    goRoot();
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 课程甲",
      }).checked,
    ).toBe(true);
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 课程乙",
      }).checked,
    ).toBe(true);
  });
  it("跨课程、返回目录、搜索与清空搜索都保留全局选择", async () => {
    await openCourse();
    selectFile("课件甲.pdf");
    fireEvent.click(
      screen.getByRole("checkbox", { name: "选择文件夹 嵌套资料" }),
    );
    expect(selectedCount(2)).toBeTruthy();
    goRoot();
    fireEvent.click(screen.getByRole("button", { name: "课程乙" }));
    selectFile("课件乙.pdf");
    expect(selectedCount(3)).toBeTruthy();
    goRoot();
    fireEvent.click(screen.getByRole("button", { name: "课程甲" }));
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择资料 课件甲.pdf",
      }).checked,
    ).toBe(true);
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 嵌套资料",
      }).checked,
    ).toBe(true);
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "课件乙" },
    });
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择资料 课件乙.pdf",
      }).checked,
    ).toBe(true);
    expect(selectedCount(3)).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "" },
    });
    expect(selectedCount(3)).toBeTruthy();
  });

  it("文件夹与全选递归去重，取消当前文件夹保留其它课程的选择", async () => {
    await openCourse();
    selectFile("课件甲.pdf");
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: "全选资料" })
        .indeterminate,
    ).toBe(true);
    goRoot();
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 课程甲",
      }).indeterminate,
    ).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "全选资料" }));
    expect(selectedCount(3)).toBeTruthy();
    fireEvent.click(
      screen.getByRole("checkbox", { name: "选择文件夹 课程甲" }),
    );
    expect(selectedCount(1)).toBeTruthy();
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 课程乙",
      }).checked,
    ).toBe(true);
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: "全选资料" })
        .indeterminate,
    ).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "课程甲" }));
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择文件夹 空文件夹",
      }).disabled,
    ).toBe(true);
  });

  it("搜索全选与取消仅修改搜索结果，保留不可见的选项", async () => {
    await openCourse("课程乙");
    selectFile("课件乙.pdf");
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "课件甲" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "全选资料" }));
    expect(selectedCount(2)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "全选资料" }));
    expect(selectedCount(1)).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox", { name: "搜索文件名" }), {
      target: { value: "" },
    });
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择资料 课件乙.pdf",
      }).checked,
    ).toBe(true);
  });

  it("一次调用压缩包接口，按稳定 source_id 去重并在刷新后保留选择", async () => {
    let treeReads = 0;
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action !== "material_tree")
        return { status: "saved", message: "资料压缩包已保存" };
      treeReads += 1;
      if (treeReads === 1) return tree;
      const refreshed: MaterialTree = JSON.parse(JSON.stringify(tree));
      const renameFileIds = (node: MaterialNode) => {
        if (node.kind === "file") node.id += "-refreshed";
        node.children?.forEach(renameFileIds);
      };
      renameFileIds(refreshed.root);
      return refreshed;
    });
    await openCourse();
    goRoot();
    fireEvent.click(screen.getByRole("checkbox", { name: "全选资料" }));
    fireEvent.click(selectedCount(3));
    await screen.findByText("资料压缩包已保存");
    await waitFor(() => expect(selectedCount(3).disabled).toBe(false));
    const bundleCalls = vi
      .mocked(invoke)
      .mock.calls.filter(([action]) => action === "material_download_bundle");
    expect(bundleCalls).toEqual([
      [
        "material_download_bundle",
        { source_ids: ["source-a", "source-n", "source-b"] },
      ],
    ]);
    expect(
      vi
        .mocked(invoke)
        .mock.calls.some(([action]) => action === "material_download"),
    ).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "课程甲" }));
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择资料 深层课件副本.pdf",
      }).checked,
    ).toBe(true);
  });

  it.each(["cancel", "error"])("%s 后保留选择并可重试", async (outcome) => {
    vi.mocked(invoke).mockImplementation(async (action) => {
      if (action === "material_tree") return tree;
      if (outcome === "error") throw new Error("压缩包保存失败");
      return { status: "cancelled" };
    });
    await openCourse();
    selectFile("课件甲.pdf");
    fireEvent.click(selectedCount(1));
    await screen.findByText(
      outcome === "error" ? "压缩包保存失败" : "已取消打包下载，所选资料已保留",
    );
    await waitFor(() => expect(selectedCount(1).disabled).toBe(false));
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", {
        name: "选择资料 课件甲.pdf",
      }).checked,
    ).toBe(true);
    fireEvent.click(selectedCount(1));
    await waitFor(() =>
      expect(
        vi
          .mocked(invoke)
          .mock.calls.filter(
            ([action]) => action === "material_download_bundle",
          ),
      ).toHaveLength(2),
    );
  });
});

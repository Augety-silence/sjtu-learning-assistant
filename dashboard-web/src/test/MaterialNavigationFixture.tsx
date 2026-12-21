// 原生几何验收夹具：只使用合成目录，不访问生产数据库。
import { useRef, useState } from "react";
import { MaterialTreeBranch } from "@/components/MaterialTreeBranch";
import {
  containerChildren,
  directFiles,
  filesBelow,
  findNodePath,
} from "@/lib/materialTree";
import type { MaterialNode, MaterialTree } from "@/lib/types";
import { V2Materials } from "@/v2/Materials";

const noop = () => {};
const material = (id: string, name: string): MaterialNode => ({
  id,
  source_id: `synthetic-${id}`,
  name,
  kind: "file",
  download_status: "downloaded",
});
const nested: MaterialNode = {
  id: "deep-1",
  kind: "folder",
  name: "课件资料与补充阅读".repeat(8),
  children: [
    {
      id: "deep-2",
      kind: "folder",
      name: "第二级学习目录".repeat(8),
      children: [
        {
          id: "deep-3",
          kind: "folder",
          name: "第三级学习目录".repeat(8),
          children: [material("nested", "深层合成课件.pdf")],
        },
      ],
    },
  ],
};
const courses: MaterialNode[] = [
  "中级宏观经济学",
  "市场调研分析",
  "建模与优化",
  "数据库原理与系统",
  "数据结构",
  "文本分析",
  "管理会计",
  "马克思主义基本原理",
].map((name, index) => ({
  id: `course-${index}`,
  kind: "course",
  name,
  children:
    index === 0
      ? [nested, material("a", "合成课件甲.pdf")]
      : index === 1
        ? [material("b", "合成课件乙.pdf")]
        : [],
}));
const tree: MaterialTree = {
  categories: [],
  download_statuses: [],
  root: {
    id: "root",
    kind: "root",
    name: "全部资料",
    children: [
      { id: "term", kind: "term", name: "2026-2027 Fall", children: courses },
    ],
  },
};

export function MaterialNavigationFixture() {
  const [selected, setSelected] = useState("root");
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState(new Set(["root", "term"]));
  const search = useRef<HTMLInputElement>(null);
  const path = findNodePath(tree.root, selected)!;
  const directory = path[path.length - 1];
  const searching = Boolean(query.trim());
  const visibleFiles = (
    searching ? filesBelow(tree.root) : directFiles(directory)
  ).filter(({ file }) => !searching || file.name.includes(query.trim()));
  const select = (id: string) => {
    setSelected(id);
    setExpanded(
      (value) =>
        new Set([
          ...value,
          ...findNodePath(tree.root, id)!.map((node) => node.id),
        ]),
    );
  };
  return (
    <main style={{ padding: 24 }}>
      <V2Materials
        tree={tree}
        directory={directory}
        path={path}
        folders={searching ? [] : containerChildren(directory)}
        files={visibleFiles.map(({ file }) => file)}
        query={query}
        onQuery={setQuery}
        onSelect={select}
        preview={null}
        onPreview={async () => {}}
        onClosePreview={noop}
        onAct={async () => {}}
        onDownloadBundle={async () => {}}
        onMove={noop}
        onRestore={async () => {}}
        busy={{}}
        searchRef={search}
        onFileDrag={noop}
        onDragEnd={noop}
        treeContent={
          <MaterialTreeBranch
            node={tree.root}
            level={1}
            selectedId={selected}
            activeId={selected}
            expandedIds={expanded}
            select={(node) => select(node.id)}
            focusItem={noop}
            toggle={(id, open) =>
              setExpanded((value) => {
                const next = new Set(value);
                if (open) next.add(id);
                else next.delete(id);
                return next;
              })
            }
            onKeyDown={noop}
            registerItem={() => noop}
            dragSource={null}
            dropTargetId={null}
            hoverTarget={noop}
            drop={noop}
          />
        }
      />
    </main>
  );
}

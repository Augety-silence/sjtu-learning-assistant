// 原生几何验收夹具：只使用合成目录，不访问生产数据库。
import { useRef, useState } from "react";
import { MaterialTreeBranch } from "@/components/MaterialTreeBranch";
import { containerChildren, findNodePath } from "@/lib/materialTree";
import type { MaterialNode, MaterialTree } from "@/lib/types";
import { V2Materials } from "@/v2/Materials";

const noop = () => {};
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
          children: [],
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
  children: index === 0 ? [nested] : [],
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
  const [expanded, setExpanded] = useState(new Set(["root", "term"]));
  const search = useRef<HTMLInputElement>(null);
  const path = findNodePath(tree.root, selected)!;
  const directory = path[path.length - 1];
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
        folders={containerChildren(directory)}
        files={[]}
        query=""
        onQuery={noop}
        onSelect={select}
        preview={null}
        onPreview={async () => {}}
        onClosePreview={noop}
        onAct={async () => {}}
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

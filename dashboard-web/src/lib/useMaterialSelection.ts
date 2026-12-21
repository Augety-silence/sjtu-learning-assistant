import { useState } from "react";
import type { MaterialNode } from "@/lib/types";

export function materialSourceIds(nodes: MaterialNode[]): string[] {
  const ids = new Set<string>();
  const visit = (node: MaterialNode) => {
    if (node.kind === "file") {
      if (node.source_id) ids.add(node.source_id);
    } else {
      node.children?.forEach(visit);
    }
  };
  nodes.forEach(visit);
  return [...ids];
}

export function useMaterialSelection() {
  const [checked, setChecked] = useState<Set<string>>(() => new Set());
  const select = (ids: string[], value: boolean) => {
    setChecked((previous) => {
      const next = new Set(previous);
      for (const id of ids) {
        if (value) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  };
  const state = (ids: string[]) => {
    const count = ids.filter((id) => checked.has(id)).length;
    return {
      all: ids.length > 0 && count === ids.length,
      partial: count > 0 && count < ids.length,
    };
  };
  return { checked, select, state };
}

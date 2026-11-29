import { findTextMatches } from "./contentSearch";

/** 只改写文字节点，保留渲染器的坐标、图片、表格和样式。 */
export function clearPreviewMarks(root: HTMLElement) {
  root.querySelectorAll("mark[data-preview-hit]").forEach((mark) => {
    mark.replaceWith(...Array.from(mark.childNodes));
  });
  root.normalize();
}

export function previewText(root: HTMLElement) {
  const walker = root.ownerDocument.createTreeWalker(root, 4, {
    acceptNode(node) {
      return node.parentElement?.closest("script,style,noscript") ? 2 : 1;
    },
  });
  const nodes: { node: Text; start: number; end: number }[] = [];
  let text = "";
  while (walker.nextNode()) {
    const node = walker.currentNode as Text;
    nodes.push({ node, start: text.length, end: text.length + node.length });
    text += node.data;
  }
  return { text, nodes };
}

export function markPreviewText(root: HTMLElement, query: string, prefix = "") {
  clearPreviewMarks(root);
  const { text, nodes } = previewText(root);
  const matches = findTextMatches(text, query).slice(0, 10_000);
  let matchIndex = 0;
  for (const { node, start, end } of nodes) {
    while (matchIndex < matches.length && matches[matchIndex].end <= start)
      matchIndex++;
    const parts: { start: number; end: number; index: number }[] = [];
    for (
      let index = matchIndex;
      index < matches.length && matches[index].start < end;
      index++
    ) {
      const match = matches[index];
      parts.push({
        start: Math.max(start, match.start) - start,
        end: Math.min(end, match.end) - start,
        index,
      });
    }
    if (!parts.length) continue;
    const fragment = root.ownerDocument.createDocumentFragment();
    let offset = 0;
    for (const part of parts) {
      fragment.append(node.data.slice(offset, part.start));
      const mark = root.ownerDocument.createElement("mark");
      mark.className = "content-search-hit";
      mark.dataset.previewHit = `${prefix}${part.index}`;
      mark.textContent = node.data.slice(part.start, part.end);
      fragment.append(mark);
      offset = part.end;
    }
    fragment.append(node.data.slice(offset));
    node.replaceWith(fragment);
  }
  return matches.length;
}

export function selectPreviewHit(root: HTMLElement, id: string, scroll = true) {
  let first: HTMLElement | null = null;
  root
    .querySelectorAll<HTMLElement>("mark[data-preview-hit]")
    .forEach((mark) => {
      const selected = mark.dataset.previewHit === id;
      mark.dataset.searchCurrent = String(selected);
      if (selected && !first) first = mark;
    });
  if (scroll)
    (first as HTMLElement | null)?.scrollIntoView({
      block: "center",
      inline: "nearest",
    });
}

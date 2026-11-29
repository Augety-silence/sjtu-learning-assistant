// @vitest-environment jsdom

import { CodeXml, FileArchive, GraduationCap } from "lucide-react";
import { expect, it } from "vitest";
import { skillIcon } from "@/components/SkillIcon";
import {
  clearPreviewMarks,
  markPreviewText,
  selectPreviewHit,
} from "@/lib/previewDomSearch";

it("正文跨文字节点匹配，不改版式、图片和标签，清除恢复原文", () => {
  const root = document.createElement("div");
  root.innerHTML =
    '<p>Mar<span style="position:absolute">ket</span> market</p><img alt="chart"><style>market</style>';
  const original = root.textContent;
  expect(markPreviewText(root, "market")).toBe(2);
  expect(root.querySelectorAll("mark")).toHaveLength(3);
  expect(root.querySelector("span")?.getAttribute("style")).toBe(
    "position:absolute",
  );
  selectPreviewHit(root, "0", false);
  expect(root.querySelectorAll("[data-search-current=true]")).toHaveLength(2);
  clearPreviewMarks(root);
  expect(root.textContent).toBe(original);
  expect(root.querySelector("img")).toBeTruthy();
});
it("技能图标来自功能身份，未知包用归档图标", () => {
  expect(skillIcon("course-navigator", "课程导航")).toBe(GraduationCap);
  expect(skillIcon("custom", "代码开发")).toBe(CodeXml);
  expect(skillIcon("custom", "自定义技能")).toBe(FileArchive);
});

import JSZip from "jszip";

const relationshipNS =
  "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
function xml(text: string) {
  const doc = new DOMParser().parseFromString(text, "application/xml");
  if (doc.getElementsByTagName("parsererror").length)
    throw new Error("PPT页面结构无法读取");
  return doc;
}
/** 只读取原始OOXML，按演示文稿引用顺序提供全文；不执行链接或文档指令。 */
export async function readPptxTextPages(data: ArrayBuffer) {
  const zip = await JSZip.loadAsync(data);
  const read = async (name: string) => {
    const part = zip.file(name);
    if (!part) throw new Error("PPT页面部件缺失");
    return xml(await part.async("string"));
  };
  const presentation = await read("ppt/presentation.xml");
  const relationships = await read("ppt/_rels/presentation.xml.rels");
  const targets = new Map<string, string>();
  for (const relation of relationships.getElementsByTagNameNS(
    "*",
    "Relationship",
  )) {
    if (
      relation.getAttribute("TargetMode") === "External" ||
      !relation.getAttribute("Type")?.endsWith("/slide")
    )
      continue;
    const raw = relation.getAttribute("Target") || "";
    const parts = (raw.startsWith("/") ? raw.slice(1) : `ppt/${raw}`).split(
      "/",
    );
    const normalized: string[] = [];
    for (const part of parts) {
      if (part === "..") {
        if (!normalized.length) throw new Error("PPT页面路径无效");
        normalized.pop();
      } else if (part && part !== ".") normalized.push(part);
    }
    const path = normalized.join("/");
    if (!path.startsWith("ppt/slides/") || !path.endsWith(".xml"))
      throw new Error("PPT页面路径无效");
    targets.set(relation.getAttribute("Id") || "", path);
  }
  const slides = Array.from(presentation.getElementsByTagNameNS("*", "sldId"));
  if (!slides.length || slides.length > 1000)
    throw new Error("PPT页面数量无效");
  const pages: string[][] = [];
  for (const slide of slides) {
    const target = targets.get(
      slide.getAttributeNS(relationshipNS, "id") || "",
    );
    if (!target) throw new Error("PPT页面引用缺失");
    const doc = await read(target);
    pages.push(
      Array.from(doc.getElementsByTagNameNS("*", "p"))
        .map((paragraph) =>
          Array.from(paragraph.getElementsByTagNameNS("*", "t"))
            .map((t) => t.textContent || "")
            .join(""),
        )
        .filter(Boolean),
    );
  }
  return pages;
}

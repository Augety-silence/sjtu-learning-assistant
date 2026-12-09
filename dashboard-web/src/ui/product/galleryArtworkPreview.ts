import type { AIFileChange, AIToolRun, MaterialPreview } from "@/lib/types";
import type { ProductData } from "./fixtures";
import { getGalleryLocalResources } from "./galleryLocalResources";
import { getLocalExcerpts } from "./localExcerptPreview";

type Artwork = {
  change: AIFileChange;
  text: string;
  preview: MaterialPreview;
  run: AIToolRun;
};

const xml = (value: string) =>
  value.replace(
    /[<>&"']/g,
    (char) =>
      ({
        "<": "&lt;",
        ">": "&gt;",
        "&": "&amp;",
        '"': "&quot;",
        "'": "&apos;",
      })[char]!,
  );

/** 标准ZIP存储包；不安装生成器，所有正文直接来自本次隔离作品。 */
function wordPackage(text: string): Uint8Array {
  const entries = [
    [
      "[Content_Types].xml",
      '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
    ],
    [
      "_rels/.rels",
      '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
    ],
    [
      "word/document.xml",
      '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' +
        text
          .split("\n")
          .map(
            (line) =>
              '<w:p><w:r><w:t xml:space="preserve">' +
              xml(line) +
              "</w:t></w:r></w:p>",
          )
          .join("") +
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>',
    ],
  ];
  const encoder = new TextEncoder();
  const chunks: Uint8Array[] = [],
    central: Uint8Array[] = [];
  let offset = 0;
  for (const [name, body] of entries) {
    const filename = encoder.encode(name),
      content = encoder.encode(body);
    let crc = 0xffffffff;
    for (const byte of content) {
      crc ^= byte;
      for (let bit = 0; bit < 8; bit++)
        crc = (crc >>> 1) ^ (crc & 1 ? 0xedb88320 : 0);
    }
    crc = (crc ^ 0xffffffff) >>> 0;
    const header = new Uint8Array(30 + filename.length),
      h = new DataView(header.buffer);
    h.setUint32(0, 0x04034b50, true);
    h.setUint16(4, 20, true);
    h.setUint16(6, 0x0800, true);
    h.setUint32(14, crc, true);
    h.setUint32(18, content.length, true);
    h.setUint32(22, content.length, true);
    h.setUint16(26, filename.length, true);
    header.set(filename, 30);
    const directory = new Uint8Array(46 + filename.length),
      d = new DataView(directory.buffer);
    d.setUint32(0, 0x02014b50, true);
    d.setUint16(4, 20, true);
    d.setUint16(6, 20, true);
    d.setUint16(8, 0x0800, true);
    d.setUint32(16, crc, true);
    d.setUint32(20, content.length, true);
    d.setUint32(24, content.length, true);
    d.setUint16(28, filename.length, true);
    d.setUint32(42, offset, true);
    directory.set(filename, 46);
    chunks.push(header, content);
    central.push(directory);
    offset += header.length + content.length;
  }
  const centralSize = central.reduce((total, chunk) => total + chunk.length, 0);
  const end = new Uint8Array(22),
    e = new DataView(end.buffer);
  e.setUint32(0, 0x06054b50, true);
  e.setUint16(8, entries.length, true);
  e.setUint16(10, entries.length, true);
  e.setUint32(12, centralSize, true);
  e.setUint32(16, offset, true);
  const output = new Uint8Array(offset + centralSize + end.length);
  let cursor = 0;
  for (const chunk of [...chunks, ...central, end]) {
    output.set(chunk, cursor);
    cursor += chunk.length;
  }
  return output;
}

/** SHA-256按标准素数常数推导，摘要对应实际输出的Office字节。 */
function sha256(input: Uint8Array): string {
  const primes: number[] = [];
  for (let value = 2; primes.length < 64; value++)
    if (!primes.some((prime) => prime * prime <= value && value % prime === 0))
      primes.push(value);
  const fractional = (value: number) =>
    ((value - Math.floor(value)) * 0x100000000) >>> 0;
  const state = primes.slice(0, 8).map((prime) => fractional(Math.sqrt(prime)));
  const constants = primes.map((prime) => fractional(Math.cbrt(prime)));
  const bytes = new Uint8Array(Math.ceil((input.length + 9) / 64) * 64);
  bytes.set(input);
  bytes[input.length] = 0x80;
  const view = new DataView(bytes.buffer);
  view.setUint32(bytes.length - 4, input.length * 8);
  const rotate = (value: number, bits: number) =>
    (value >>> bits) | (value << (32 - bits));
  for (let offset = 0; offset < bytes.length; offset += 64) {
    const words = Array<number>(64);
    for (let i = 0; i < 16; i++) words[i] = view.getUint32(offset + i * 4);
    for (let i = 16; i < 64; i++) {
      const x = words[i - 15],
        y = words[i - 2];
      words[i] =
        (words[i - 16] +
          (rotate(x, 7) ^ rotate(x, 18) ^ (x >>> 3)) +
          words[i - 7] +
          (rotate(y, 17) ^ rotate(y, 19) ^ (y >>> 10))) >>>
        0;
    }
    let [a, b, c, d, e, f, g, h] = state;
    for (let i = 0; i < 64; i++) {
      const t1 =
        (h +
          (rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)) +
          ((e & f) ^ (~e & g)) +
          constants[i] +
          words[i]) >>>
        0;
      const t2 =
        ((rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)) +
          ((a & b) ^ (a & c) ^ (b & c))) >>>
        0;
      h = g;
      g = f;
      f = e;
      e = (d + t1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (t1 + t2) >>> 0;
    }
    for (const [i, value] of [a, b, c, d, e, f, g, h].entries())
      state[i] = (state[i] + value) >>> 0;
  }
  return state.map((word) => word.toString(16).padStart(8, "0")).join("");
}

export function getGalleryAIContext(
  prompt: string,
  attachmentIds: number[] = [],
) {
  const resources = getGalleryLocalResources()?.resources;
  const attached = resources?.find(
    (item, index) => item.text && attachmentIds.includes(810001 + index),
  );
  if (attached) return attached;
  const keyword = ["对偶", "宏观", "数据库", "建模", "优化"].find((word) =>
    prompt.includes(word),
  );
  return (
    resources?.find(
      (item) =>
        item.text &&
        keyword &&
        (item.name + item.course + item.text).includes(keyword),
    ) ||
    resources?.find((item) => item.text && item.kind === "office") ||
    resources?.find((item) => item.text)
  );
}

export function createGalleryArtworks(data: ProductData) {
  const works = new Map<string, Artwork>();
  const prepare = (
    prompt: string,
    createdAt: string,
    attachmentIds: number[] = [],
  ): Artwork | null => {
    if (!/生成|写一|撰写|整理|计划|总结|报告|作品|word|docx/i.test(prompt))
      return null;
    const excerpts = getLocalExcerpts();
    const resource = getGalleryAIContext(prompt, attachmentIds);
    const sourceLines = resource
      ? [
          "",
          "## 真实本机资料节选",
          "来源：" + resource.course + " / " + resource.name,
          "以下正文直接来自本机导出的资料，保持来源文字；本作品的学习安排仍为仿真规则生成。",
          resource.text!.slice(0, 1400),
          "节选范围：最多1400字；未包含全文。",
        ]
      : ["", "真实资料正文尚未注入，当前作品只引用课程元数据，不补写原文。"];

    const course =
      resource?.course ||
      excerpts?.courses[0]?.name ||
      data.assignment.course_name;
    const assignment =
      excerpts?.assignments.find((item) => item.course === course) ||
      (!resource ? excerpts?.assignments[0] : undefined);
    const title = /总结|报告/.test(prompt) ? "课程学习总结" : "课程复习计划";
    const text = [
      "# " + title,
      "",
      "AI 仿真作品 · 隔离演示工作区",
      "本作品由确定性演示规则生成，没有调用真实模型；确认只保存到演示内存。",
      "",
      "## 学习环境",
      "课程：" + course,
      excerpts
        ? "依据：本机缓存元数据节选，采集时间 " + excerpts.capturedAt
        : "依据：自编合成课程夹具。",
      assignment
        ? "作业：" +
          assignment.name +
          "；原截止时间：" +
          (assignment.due_at || "缓存未提供")
        : resource
          ? "作业：此资料节选未提供作业要求。"
          : "作业：" + data.assignment.name,
      "未读取的资料正文和作业要求不作为本作品的事实依据。",
      "",
      ...sourceLines,
      "",
      "## 三个阶段",
      "1. 知识整理：列出核心概念，按资料标题建立阅读清单。",
      "2. 练习复盘：逐题记录错误原因，完成一次限时练习。",
      "3. 成果检查：整理关键结论、未解决问题与下一次学习安排。",
      "",
      "## 可交付成果",
      "- 一页概念清单",
      "- 三条错题复盘记录",
      "- 一份课程总结草稿",
      "",
      "## 本次请求",
      prompt.slice(0, 600),
      "",
      "可继续提问调整作品；每次生成保留独立作品，不覆盖先前结果。",
    ].join("\n");
    const changeId = crypto.randomUUID().replaceAll("-", "");
    const office = /word|docx|文档/i.test(prompt);
    const path = title + (office ? ".docx" : ".md");
    const bytes = office ? wordPackage(text) : null;
    const change: AIFileChange = {
      change_id: changeId,
      path,
      workspace: "隔离演示内存",
      mode: "create",
      summary: "AI 仿真作品：可阅读正文、确认或放弃；不写入本机文件。",
      added: text.split("\n").length,
      removed: 0,
      diff:
        "--- /dev/null\n+++ " +
        path +
        "\n" +
        text
          .split("\n")
          .map((line) => "+" + line)
          .join("\n"),
      diff_truncated: false,
      status: "pending",
      created_at: createdAt,
      ...(bytes
        ? {
            artifact: {
              artifact_id: changeId,
              name: path,
              format: "docx" as const,
              size: bytes.length,
              sha256: sha256(bytes),
              unit_count: 1,
              validation: "zip_xml_package",
            },
          }
        : {}),
    };
    const preview: MaterialPreview = bytes
      ? {
          kind: "office",
          name: path,
          format: "docx",
          data_url:
            "data:application/vnd.openxmlformats-officedocument.wordprocessingml.document;base64," +
            btoa(
              Array.from(bytes, (byte) => String.fromCharCode(byte)).join(""),
            ),
        }
      : { kind: "text", name: path, text };
    const run: AIToolRun = {
      tool_name: office ? "propose_office_document" : "propose_file_change",
      phase: "model",
      status: "ok",
      arguments_summary: { mode: "create", path, simulation: true },
      result_summary: { change_id: changeId, path, simulation: true },
      duration_ms: 0,
      progress_text: "隔离演示作品已生成",
    };
    return { change, text, preview, run };
  };
  const publish = (work: Artwork | null) => {
    if (work) works.set(work.change.change_id, work);
  };
  const dispatch = (
    action: string,
    payload: Record<string, unknown>,
  ): unknown => {
    if (!action.startsWith("ai_file_change_")) return undefined;
    const work = works.get(String(payload.change_id));
    if (!work) return undefined;
    if (action === "ai_file_change_get") return { ...work.change };
    if (action === "ai_file_change_preview") return { ...work.preview };
    if (
      action === "ai_file_change_apply" ||
      action === "ai_file_change_reject"
    ) {
      const target = action.endsWith("apply") ? "applied" : "rejected";
      if (work.change.status !== "pending" && work.change.status !== target)
        throw new Error(
          work.change.status === "applied"
            ? "作品已确认，不能再放弃"
            : "作品已放弃，请重新生成",
        );
      if (work.change.status !== target) {
        work.change.status = target;
        work.change.resolved_at = new Date().toISOString();
      }
      return { ...work.change };
    }
    if (
      action === "ai_file_change_open" ||
      action === "ai_file_change_reveal"
    ) {
      if (work.change.status !== "applied") throw new Error("请先确认演示作品");
      if (typeof window !== "undefined")
        window.dispatchEvent(
          new CustomEvent("sjtu-gallery-artwork-open", {
            detail: {
              change_id: work.change.change_id,
              preview: work.preview,
              simulation: true,
              reveal: action.endsWith("reveal"),
            },
          }),
        );
      return {
        status: "opened",
        simulation: true,
        preview: { ...work.preview },
      };
    }
    if (action === "ai_file_change_export") {
      if (work.change.status === "rejected")
        throw new Error("作品已放弃，请重新生成后导出");
      const mime =
        work.preview.kind === "office"
          ? "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          : "text/markdown;charset=utf-8";
      const dataUrl =
        work.preview.kind === "office"
          ? work.preview.data_url
          : "data:" +
            mime +
            ";base64," +
            btoa(
              Array.from(new TextEncoder().encode(work.text), (byte) =>
                String.fromCharCode(byte),
              ).join(""),
            );
      if (typeof window !== "undefined")
        window.dispatchEvent(
          new CustomEvent("sjtu-gallery-artwork-export", {
            detail: {
              change_id: work.change.change_id,
              name: work.change.path,
              data_url: dataUrl,
              mime,
              simulation: true,
            },
          }),
        );
      return { status: "exported", name: work.change.path, simulation: true };
    }
    return undefined;
  };
  return { prepare, publish, dispatch };
}

import { mayContainCredential } from "@/lib/sensitiveConfig";

const MAX_SUMMARY_CHARS = 40;

// 通知只保留一句有界纯文本，完整回复仍由对应对话展示。
export function aiTaskSummary(value: unknown): string {
  if (typeof value !== "string" || mayContainCredential(value)) return "";
  const body = value
    .replace(/```[\s\S]*?(?:```|$)/g, " ")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/<[^>]*>/g, " ")
    .replace(/https?:\/\/[^\s<>]+/g, " ");
  // 有结构化结果时采用第一项，避免通知只剩“我找到了答案”等开场白。
  const firstItem = body
    .split(/\r?\n/)
    .find((line) => /^\s*(?:[-+•]|\d+[.)、])\s+\S/.test(line));
  const text = (firstItem ?? body)
    .replace(/[#*_`]/g, "")
    .replace(/^\s*(?:[-+•]|\d+[.)、])\s+/gm, "")
    .replace(/\p{Cc}/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  const sentence = text.match(/^.*?[。！？]|^.*?\.(?=\s|$)/)?.[0] ?? text;
  const chars = Array.from(sentence);
  return chars.length > MAX_SUMMARY_CHARS
    ? `${chars.slice(0, MAX_SUMMARY_CHARS - 1).join("")}…`
    : sentence;
}

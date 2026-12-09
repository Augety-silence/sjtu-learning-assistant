import type { GalleryScene } from "./productGalleryScenes";

export function normalizeGalleryQuery(query: string) {
  return query.trim().toLocaleLowerCase();
}

export function filterGalleryScenes(
  scenes: readonly GalleryScene[],
  query: string,
): GalleryScene[] {
  const keyword = normalizeGalleryQuery(query);
  if (!keyword) return [...scenes];
  return scenes.filter((scene) =>
    [
      scene.name,
      scene.description,
      scene.path,
      scene.category,
      scene.content ?? "",
      ...scene.steps.flatMap((step) => [
        step.label,
        step.text ?? "",
        step.value ?? "",
      ]),
    ]
      .join(" ")
      .toLocaleLowerCase()
      .includes(keyword),
  );
}

export function galleryMatchParts(text: string, query: string) {
  const keyword = normalizeGalleryQuery(query);
  if (!keyword) return [{ text, matched: false }];
  const lower = text.toLocaleLowerCase();
  const parts: { text: string; matched: boolean }[] = [];
  let cursor = 0;
  while (cursor < text.length) {
    const next = lower.indexOf(keyword, cursor);
    if (next < 0) {
      parts.push({ text: text.slice(cursor), matched: false });
      break;
    }
    if (next > cursor)
      parts.push({ text: text.slice(cursor, next), matched: false });
    parts.push({
      text: text.slice(next, next + keyword.length),
      matched: true,
    });
    cursor = next + keyword.length;
  }
  return parts;
}

import type { DriveItem, DriveShare } from "@/lib/types";

const samePath = (a: string[], b: string[]) => a.join("/") === b.join("/");
export function createDrivePreview() {
  const now = new Date().toISOString();
  let files: DriveItem[] = [
    { name: "课程笔记", is_directory: true, size: null },
    { name: "文本分类学习计划.md", is_directory: false, size: 3480 },
    { name: "第3讲课件.pdf", is_directory: false, size: 4820400 },
    { name: "实验代码.zip", is_directory: false, size: 98720 },
  ].map((item) => ({
    ...item,
    content_type: null,
    created_at: now,
    path: [item.name],
    modified_at: now,
  }));
  files.push({
    content_type: "text/markdown",
    created_at: now,
    name: "实验笔记.md",
    path: ["课程笔记", "实验笔记.md"],
    is_directory: false,
    size: 2000,
    modified_at: now,
  });
  let shares: DriveShare[] = [];
  return (action: string, payload: Record<string, unknown>): unknown => {
    if (action === "drive_space")
      return {
        capacity: 10 * 1024 ** 3,
        used: 1.4 * 1024 ** 3,
        available: 8.6 * 1024 ** 3,
        has_personal_space: true,
      };
    if (action === "drive_transfers") return { items: [] };
    if (action === "drive_list") {
      const path = (payload.path ?? []) as string[],
        query = String(payload.query ?? "");
      const items = files.filter(
        (file) =>
          samePath(file.path.slice(0, -1), path) && file.name.includes(query),
      );
      const by = String(payload.sort_by || "name"),
        order = payload.order === "desc" ? -1 : 1;
      items.sort((a, b) =>
        a.is_directory !== b.is_directory
          ? Number(b.is_directory) - Number(a.is_directory)
          : order *
            (by === "size"
              ? (a.size || 0) - (b.size || 0)
              : String(
                  by === "modified_at" ? a.modified_at : a.name,
                ).localeCompare(
                  String(by === "modified_at" ? b.modified_at : b.name),
                  "zh-CN",
                )),
      );
      const page = Number(payload.page || 1),
        pageSize = Number(payload.page_size || 20);
      return {
        path,
        page,
        page_size: pageSize,
        total: items.length,
        pages: Math.max(1, Math.ceil(items.length / pageSize)),
        folder_count: items.filter((f) => f.is_directory).length,
        file_count: items.filter((f) => !f.is_directory).length,
        truncated: false,
        query,
        sort: { by, order: payload.order || "asc" },
        items: items.slice((page - 1) * pageSize, page * pageSize),
      };
    }
    if (action === "drive_mkdir") {
      const parent = (payload.parent ?? []) as string[],
        name = String(payload.name ?? "").trim();
      if (!name || name.includes("/") || name.includes("\\"))
        throw new Error("请输入有效文件夹名称");
      if (files.some((file) => samePath(file.path, [...parent, name])))
        throw new Error("同名项目已存在");
      const item = {
        content_type: null,
        created_at: now,
        path: [...parent, name],
        name,
        is_directory: true,
        size: null,
        modified_at: now,
      };
      files.push(item);
      return item;
    }
    if (action === "drive_rename") {
      const path = payload.path as string[],
        name = String(payload.name || "").trim();
      const item = files.find((file) => samePath(file.path, path));
      if (!item || !name || /[/\\]/.test(name))
        throw new Error("无法重命名演示项目");
      const next = [...path.slice(0, -1), name];
      if (files.some((file) => file !== item && samePath(file.path, next)))
        throw new Error("同名项目已存在");
      for (const file of files)
        if (file.path.join("/").startsWith(`${path.join("/")}/`))
          file.path = [...next, ...file.path.slice(path.length)];
      item.name = name;
      item.path = next;
      return item;
    }
    if (action === "drive_delete") {
      const refs = payload.items as { path: string[] }[];
      files = files.filter(
        (file) =>
          !refs.some(
            (ref) =>
              samePath(file.path, ref.path) ||
              file.path.join("/").startsWith(`${ref.path.join("/")}/`),
          ),
      );
      return { done: refs.map((ref) => ref.path), failed: [] };
    }
    if (action === "drive_shares")
      return {
        items: shares,
        page: 1,
        page_size: 20,
        total: shares.length,
        pages: 1,
      };
    if (action === "drive_share_create") {
      const id = crypto.randomUUID();
      const share = {
        id,
        name: String(payload.title || "演示分享"),
        url: `https://example.invalid/share/${id}`,
        extraction_code: String(payload.extraction_code || ""),
        expires_at: "",
        created_at: now,
        permanent: true,
        disabled: false,
        verified: true,
      } satisfies DriveShare;
      shares.push(share);
      return share;
    }
    if (action === "drive_share_delete") {
      shares = shares.filter((s) => s.id !== payload.id);
      return { id: payload.id, revoked: true };
    }
    return undefined;
  };
}

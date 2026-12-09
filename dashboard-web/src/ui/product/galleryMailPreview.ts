import type { MailAttachment, MailDelivery, PreparedMail } from "@/lib/api";
import type { ProductData } from "./fixtures";
import {
  getGalleryLocalResources,
  getGalleryResource,
} from "./galleryLocalResources";
/** 草稿和发送回执只存在当前演示；不连接SMTP或真实邮箱。 */
export function createGalleryMailPreview(data: ProductData) {
  const attachments = new Map<string, MailAttachment>();
  const drafts = new Map<string, PreparedMail>();
  const deliveries = new Map<string, MailDelivery>();
  const requests = new Map<
    string,
    { signature: string; draft: PreparedMail }
  >();
  const addresses = (value: unknown) =>
    String(value || "")
      .split(/[,;；，]/)
      .map((s) => s.trim())
      .filter(Boolean);
  return async (
    action: string,
    p: Record<string, unknown> = {},
  ): Promise<unknown> => {
    if (action === "mail_send_status" && !p.draft_id)
      return {
        configured: true,
        account: "simulation@example.invalid",
        preview: true,
      };
    if (action === "mail_attachment_pick") {
      const bundle = getGalleryLocalResources();
      if (!bundle?.resources.length)
        throw new Error("没有已嵌入本机文件，请先重新导出资源。");
      const id = window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__
        ? await window.__SJTU_GALLERY_PICK_LOCAL_RESOURCE__()
        : bundle.resources[0].id;
      if (!id) return { cancelled: true, attachments: [] };
      const resource = getGalleryResource(id);
      if (!resource) throw new Error("所选文件不存在。");
      const a = {
        id: resource.id,
        name: resource.name,
        size: resource.bytes,
        mime: resource.mime,
        sha256: resource.sha256,
      };
      attachments.set(a.id, a);
      return { cancelled: false, attachments: [a] };
    }
    if (action === "mail_attachment_upload") {
      const name = String(p.name || "").trim();
      if (!name) throw new Error("附件名称不能为空。");
      const content = atob(String(p.content_base64 || ""));
      if (!content.length || content.length > 20 * 1024 * 1024)
        throw new Error("附件应有内容且不超过20MB。");
      const bytes = Uint8Array.from(content, (c) => c.charCodeAt(0));
      const hash = await crypto.subtle.digest("SHA-256", bytes);
      const sha256 = Array.from(new Uint8Array(hash), (v) =>
        v.toString(16).padStart(2, "0"),
      ).join("");
      const a = {
        id: `upload-${sha256}`,
        name,
        size: bytes.length,
        mime: "application/octet-stream",
        sha256,
      };
      attachments.set(a.id, a);
      return a;
    }
    if (action === "mail_attachment_remove")
      return { removed: attachments.delete(String(p.attachment_id)) };
    if (
      action === "mail_attachment_open" ||
      action === "mail_attachment_reveal"
    ) {
      const id = String(p.attachment_id || "");
      if (!getGalleryResource(id))
        throw new Error("邮件附件未读取，请返回选择已嵌入资源。");
      window.dispatchEvent(
        new CustomEvent("sjtu-gallery-resource-preview", { detail: { id } }),
      );
      return {
        source_id: p.source_id,
        attachment_id: id,
        status: "opened",
        preview: true,
      };
    }
    if (action === "mail_prepare") {
      const to = addresses(p.to),
        cc = addresses(p.cc),
        bcc = addresses(p.bcc);
      if (
        !to.length ||
        [...to, ...cc, ...bcc].some((s) => !/^\S+@\S+\.\S+$/.test(s))
      )
        throw new Error("请输入有效收件人邮箱。");
      const subject = String(p.subject || "").trim(),
        body = String(p.body || "");
      if (!subject || !body.trim()) throw new Error("请填写主题和正文后重试。");
      const selected = ((p.attachment_ids as string[]) || []).map((id) => {
        const a = attachments.get(id);
        if (!a) throw new Error("附件已失效，请重新选择。");
        return a;
      });
      if (
        selected.length > 20 ||
        selected.reduce((n, a) => n + a.size, 0) > 20 * 1024 * 1024
      )
        throw new Error("最多20个附件，总大小不能超过20MB。");
      const key = String(p.request_id || "");
      if (!key) throw new Error("缺少草稿请求编号。");
      const signature = JSON.stringify([to, cc, bcc, subject, body, selected]);
      const existing = requests.get(key);
      if (existing) {
        if (existing.signature !== signature)
          throw new Error("同一草稿请求内容已变，请重新确认。");
        return existing.draft;
      }
      const id = `gallery-mail-${drafts.size + 1}`;
      const draft = {
        draft_id: id,
        confirmation_token: `simulation-confirm-${id}`,
        from: "simulation@example.invalid",
        to,
        cc,
        bcc,
        subject,
        body,
        attachments: selected,
      };
      drafts.set(id, draft);
      requests.set(key, { signature, draft });
      deliveries.set(id, {
        draft_id: id,
        status: "draft",
        message: "仿真草稿，确认后仅更新当前HTML内存。",
        preview: true,
      });
      return draft;
    }
    if (action === "mail_send" || action === "mail_send_status") {
      const id = String(p.draft_id),
        draft = drafts.get(id);
      if (!draft || draft.confirmation_token !== p.confirmation_token)
        throw new Error("草稿确认已失效，请返回重新准备。");
      if (action === "mail_send")
        deliveries.set(id, {
          draft_id: id,
          status: "submitted",
          message: "仿真发送已完成，未连接邮件服务器，未发送真实邮件。",
          preview: true,
          message_id: id,
        });
      return deliveries.get(id);
    }
    if (
      action === "message_resource" &&
      String(p.resource_id).startsWith("local-")
    ) {
      const resource = getGalleryResource(String(p.resource_id));
      if (!resource) throw new Error("此资源未读取。");
      return { data_url: resource.dataUrl };
    }
    return undefined;
  };
}

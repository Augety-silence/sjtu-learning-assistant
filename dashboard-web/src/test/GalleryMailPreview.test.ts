// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { MailDelivery, PreparedMail } from "@/lib/api";
import { createProductData } from "@/ui/product/fixtures";
import { createGalleryMailPreview } from "@/ui/product/galleryMailPreview";

describe("隔离邮件完整反馈", () => {
  it("准备/取消不发送，确认幂等回读且带明确仿真标记", async () => {
    const read = createGalleryMailPreview(createProductData());
    const p = {
      request_id: "r1",
      to: "student@example.invalid",
      subject: "阅读问题清单",
      body: "请查看本周整理的三个问题。",
      attachment_ids: [],
    };
    const draft = (await read("mail_prepare", p)) as PreparedMail;
    expect(((await read("mail_prepare", p)) as PreparedMail).draft_id).toBe(
      draft.draft_id,
    );
    expect(
      ((await read("mail_send_status", draft)) as MailDelivery).status,
    ).toBe("draft");
    await expect(
      read("mail_send", { ...draft, confirmation_token: "wrong" }),
    ).rejects.toThrow(/确认/);
    const sent = (await read("mail_send", draft)) as MailDelivery;
    expect(sent.preview).toBe(true);
    expect(sent.message).toContain("未发送真实邮件");
    expect(await read("mail_send_status", draft)).toEqual(sent);
    expect(await read("mail_send", draft)).toEqual(sent);
  });
  it("无效地址与缺失附件失败后能修正；同请求异内容不覆盖", async () => {
    const read = createGalleryMailPreview(createProductData());
    const p = { request_id: "r2", to: "bad", subject: "主题", body: "正文" };
    await expect(read("mail_prepare", p)).rejects.toThrow(/邮箱/);
    await expect(
      read("mail_prepare", {
        ...p,
        to: "a@example.invalid",
        attachment_ids: ["missing"],
      }),
    ).rejects.toThrow(/附件/);
    const d = (await read("mail_prepare", {
      ...p,
      to: "a@example.invalid",
    })) as PreparedMail;
    await expect(
      read("mail_prepare", { ...p, to: "a@example.invalid", body: "新内容" }),
    ).rejects.toThrow(/内容/);
    expect(((await read("mail_send_status", d)) as MailDelivery).status).toBe(
      "draft",
    );
  });
});

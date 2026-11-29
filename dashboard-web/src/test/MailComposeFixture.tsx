import { useEffect, useState } from "react";
import { emptyMailDraft, MailComposer } from "@/components/MailComposer";
import type { MessageItem } from "@/lib/types";
import { V2MessageList } from "@/v2/MessageList";

let submissions = 0;
const fakeBridge: NonNullable<Window["pywebview"]> = {
  api: {
    invoke: async <T,>(
      action: string,
      payload: Record<string, unknown> = {},
    ) => {
      let data: unknown;
      if (action === "mail_send_status")
        data = { account: "fixture@sjtu.edu.cn", configured: true };
      else if (action === "mail_attachment_pick")
        data = {
          cancelled: false,
          attachments: [
            {
              id: "synthetic-file",
              name: "课程讲义.pdf",
              size: 8192,
              mime: "application/pdf",
              sha256: "synthetic-hash",
            },
          ],
        };
      else if (action === "mail_attachment_remove") data = { removed: true };
      else if (action === "mail_prepare")
        data = {
          ...payload,
          draft_id: "synthetic-draft",
          confirmation_token: "synthetic-confirmation",
          from: "fixture@sjtu.edu.cn",
          to: String(payload.to).split(","),
          cc: [],
          bcc: [],
          attachments: payload.attachment_ids
            ? [
                {
                  id: "synthetic-file",
                  name: "课程讲义.pdf",
                  size: 8192,
                  mime: "application/pdf",
                  sha256: "synthetic-hash",
                },
              ]
            : [],
        };
      else if (action === "mail_send") {
        submissions++;
        document.body.dataset.syntheticSubmissions = String(submissions);
        data = {
          status: "submitted",
          message: "合成验收：邮件已提交发件服务器。",
          draft_id: "synthetic-draft",
        };
      } else
        return {
          ok: false,
          error: {
            code: "synthetic_only",
            message: "合成界面不访问生产服务。",
          },
        };
      return { ok: true, data: data as T };
    },
  },
};
const items: MessageItem[] = Array.from({ length: 8 }, (_, index) => ({
  source_id: `fixture-${index}`,
  kind: "email",
  title:
    index === 0
      ? "关于本学期学习安排与课程资料核对的通知".repeat(7)
      : `第 ${index + 1} 条合成消息`,
  source_label: "合成发件人",
  occurred_at: null,
  is_unread: index < 2,
  url: null,
  preview: "这是用于验证列表密度与长标题截断的合成正文。",
}));

export function MailComposeFixture() {
  useEffect(() => {
    window.pywebview ??= {};
    if (window.pywebview.api)
      window.pywebview.api.invoke = fakeBridge.api!.invoke;
    else window.pywebview.api = fakeBridge.api;
  }, []);
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [draft, setDraft] = useState(emptyMailDraft);
  return (
    <div>
      <button
        type="button"
        onClick={() => {
          setMounted(true);
          setOpen(true);
        }}
      >
        写邮件验收
      </button>
      <div
        className="v2-message-workspace"
        style={{ height: 560, marginTop: 12 }}
      >
        <V2MessageList
          items={items}
          total={8}
          unreadCount={2}
          selectedKey="email:fixture-0"
          rowRefs={new Map()}
          onSelect={() => {}}
          onOpen={() => {}}
          nextOffset={null}
          loadingMore={false}
          loadMore={async () => {}}
        />
        <div className="v2-message-reader-empty">合成消息阅读区</div>
      </div>
      {mounted && (
        <MailComposer
          open={open}
          draft={draft}
          onChange={setDraft}
          onClose={() => setOpen(false)}
        />
      )}
    </div>
  );
}

// @vitest-environment jsdom

import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { emptyMailDraft, MailComposer } from "@/components/MailComposer";
import { VideoCourseware } from "@/components/VideoCourseware";
import { VideoSynchronizedLearning } from "@/components/VideoSynchronizedLearning";
import {
  getMailDeliveryStatus,
  getMailSendConfig,
  pickMailAttachments,
  prepareMail,
  removeMailAttachment,
  sendMail,
  uploadMailAttachment,
} from "@/lib/api";
import { cleanup, fireEvent, render, screen, waitFor } from "@/test/render";

vi.mock("@/lib/api", () => ({
  getMailSendConfig: vi.fn(),
  prepareMail: vi.fn(),
  sendMail: vi.fn(),
  getMailDeliveryStatus: vi.fn(),
  pickMailAttachments: vi.fn(),
  removeMailAttachment: vi.fn(),
  uploadMailAttachment: vi.fn(),
}));
const envelope = {
  draft_id: "id",
  confirmation_token: "token",
  from: "fixture@sjtu.edu.cn",
  to: ["recipient@example.com"],
  cc: [],
  bcc: [],
  subject: "学习安排",
  body: "请核对学习安排。",
};
const video = {
  id: "fixture",
  title: "测试录像",
  courseName: "合成课程",
  source: "video_space" as const,
};
function Harness() {
  const [draft, setDraft] = useState(emptyMailDraft);
  return <MailComposer draft={draft} onChange={setDraft} onClose={vi.fn()} />;
}
async function fill() {
  await waitFor(() =>
    expect(
      (screen.getByRole("button", { name: "确认邮件" }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  for (const [label, value] of [
    ["收件人", "recipient@example.com"],
    ["主题", envelope.subject],
    ["正文", envelope.body],
  ])
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "确认邮件" }));
  await screen.findByRole("button", { name: "确认发送" });
}
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getMailSendConfig).mockResolvedValue({
    account: envelope.from,
    configured: true,
  });
  vi.mocked(prepareMail).mockResolvedValue(envelope);
  vi.mocked(sendMail).mockResolvedValue({
    draft_id: "id",
    status: "submitted",
    message: "邮件已提交发件服务器。",
  });
});
afterEach(cleanup);
describe("手动邮件发送", () => {
  it("多文件添加、移除并在确认页显示附件", async () => {
    const attachment = {
      id: "file-id",
      name: "课程讲义.pdf",
      size: 4096,
      mime: "application/pdf",
      sha256: "hash",
    };
    vi.mocked(pickMailAttachments).mockResolvedValue({
      cancelled: false,
      attachments: [attachment],
    });
    vi.mocked(removeMailAttachment).mockResolvedValue({ removed: true });
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "添加附件" }));
    await screen.findByText(attachment.name);
    fireEvent.click(
      screen.getByRole("button", { name: `移除附件 ${attachment.name}` }),
    );
    await waitFor(() => expect(screen.queryByText(attachment.name)).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "添加附件" }));
    await screen.findByText(attachment.name);
    vi.mocked(prepareMail).mockResolvedValue({
      ...envelope,
      attachments: [attachment],
    });
    await fill();
    expect(screen.getByRole("region", { name: "确认邮件附件" })).not.toBeNull();
    expect(vi.mocked(prepareMail).mock.calls[0][0].attachments).toEqual([
      attachment,
    ]);
  });
  it("确认页可检查正文且发送前不联网提交", async () => {
    render(<Harness />);
    await fill();
    expect(sendMail).not.toHaveBeenCalled();
    expect(screen.getByText(envelope.body)).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "确认发送" }));
    await screen.findByText("邮件已提交发件服务器。");
    expect(sendMail).toHaveBeenCalledTimes(1);
  });
  it("失败保留草稿，返回修改后重新确认", async () => {
    vi.mocked(sendMail).mockResolvedValue({
      draft_id: "id",
      status: "failed",
      message: "邮箱认证失败。",
    });
    render(<Harness />);
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "确认发送" }));
    await screen.findByText("邮箱认证失败。");
    fireEvent.click(screen.getByRole("button", { name: "返回修改" }));
    expect((screen.getByLabelText("正文") as HTMLTextAreaElement).value).toBe(
      envelope.body,
    );
  });
  it("丢失响应只允许查状态且不再次发送", async () => {
    vi.mocked(sendMail).mockRejectedValue(new Error("连接中断"));
    vi.mocked(getMailDeliveryStatus).mockResolvedValue({
      draft_id: "id",
      status: "submitted",
      message: "邮件已提交发件服务器。",
    });
    render(<Harness />);
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "确认发送" }));
    await screen.findByRole("button", { name: "检查发送状态" });
    expect(screen.queryByRole("button", { name: "确认发送" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "检查发送状态" }));
    await screen.findByText("邮件已提交发件服务器。");
    expect(sendMail).toHaveBeenCalledTimes(1);
  });
  it("未配置凭据提示入口并禁用发送", async () => {
    vi.mocked(getMailSendConfig).mockResolvedValue({
      account: "",
      configured: false,
    });
    render(<Harness />);
    await screen.findByText(/请先在总设置/);
    expect(
      (screen.getByRole("button", { name: "确认邮件" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
  });
  it("发送中连点只提交一次", async () => {
    let finish: (result: Awaited<ReturnType<typeof sendMail>>) => void =
      () => {};
    vi.mocked(sendMail).mockImplementation(
      () =>
        new Promise((resolve) => {
          finish = resolve;
        }),
    );
    render(<Harness />);
    await fill();
    const button = screen.getByRole("button", { name: "确认发送" });
    fireEvent.click(button);
    fireEvent.click(button);
    expect(sendMail).toHaveBeenCalledTimes(1);
    finish({
      draft_id: "id",
      status: "submitted",
      message: "邮件已提交发件服务器。",
    });
    await screen.findByText("邮件已提交发件服务器。");
  });
});
describe("已有课堂资料", () => {
  it("没有时间段仍渲染已有Markdown讲义", async () => {
    render(
      <VideoSynchronizedLearning
        video={video}
        playbackTime={0}
        refreshing={false}
        quiet
        onSeek={vi.fn()}
        onLoad={async () => ({
          status: "empty",
          segments: [],
          document: { status: "ready", content: "# 课堂总结\n\n**对偶理论**" },
        })}
      />,
    );
    await screen.findByRole("heading", { name: "课堂总结" });
    expect(screen.getByText("对偶理论").tagName).toBe("STRONG");
  });
  it("空讲义有明确状态", async () => {
    render(
      <VideoSynchronizedLearning
        video={video}
        playbackTime={0}
        refreshing={false}
        quiet
        onSeek={vi.fn()}
        onLoad={async () => ({
          status: "empty",
          segments: [],
          document: { status: "empty", message: "这节录像尚未生成讲义。" },
        })}
      />,
    );
    await screen.findByText("这节录像尚未生成讲义。");
  });
  it("直接显示课件并随播放切页，翻页定位秒", async () => {
    const seek = vi.fn();
    const props = {
      video,
      time: 1,
      onSeek: seek,
      onLoad: async () => ({
        status: "ready",
        message: "",
        pages: [
          { index: 0, timeMs: 1000 },
          { index: 1, timeMs: 4000 },
        ],
      }),
      onLoadImage: async (_video: unknown, index: number) =>
        `data:image/png;base64,${index}`,
    };
    const { rerender } = render(<VideoCourseware {...props} />);
    await screen.findByRole("img", { name: "录像课件第 1 页" });
    fireEvent.click(screen.getByRole("button", { name: "下一页课件" }));
    await screen.findByRole("img", { name: "录像课件第 2 页" });
    expect(seek).toHaveBeenCalledWith(4);
    rerender(<VideoCourseware {...props} time={1.1} />);
    rerender(<VideoCourseware {...props} time={5} />);
    await screen.findByRole("img", { name: "录像课件第 2 页" });
  });
});

// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import {
  GeneralPreferences,
  type SettingsPreferenceChanges,
} from "@/components/SettingsPreferences";
import type { SettingsStatus } from "@/lib/types";
import { createProductData } from "@/ui/product/fixtures";
import { createGallerySettingsPreview } from "@/ui/product/gallerySettingsPreview";

function setup() {
  const bridge = createGallerySettingsPreview(createProductData());
  const read = async <T,>(
    action: string,
    payload: Record<string, unknown> = {},
  ): Promise<T> => {
    return bridge(action, payload) as T;
  };
  return { read };
}
afterEach(cleanup);

describe("HTML 内存配置闭环", () => {
  it("通用字号与邮件资源策略保存后读取新值", async () => {
    const { read } = setup();
    await read("settings_update", {
      ai_chat_font_size: "large",
      mail_block_external_resources: false,
    });
    expect(await read<SettingsStatus>("settings_status")).toMatchObject({
      ai_chat_font_size: "large",
      mail_block_external_resources: false,
    });
  });
  it("API 支持的所有配置字段都能验证、保存和回读", async () => {
    const { read } = setup();
    const changes = {
      auto_download_current_term: false,
      canvas_skipped_course_ids: ["1001"],
      course_markdown_enabled: true,
      course_markdown_daily_calls: 240,
      organize_by_category: false,
      mail_account: "demo@example.invalid",
      ai_enabled: true,
      ai_base_url: "https://models.example.invalid/v1",
      ai_model: "qwen",
      asr_endpoint: "https://speech.example.invalid/v1/audio/transcriptions",
      asr_model: "demo-asr",
      asr_provider: "siliconflow",
      ai_chat_send_shortcut: "cmd_enter",
      ai_chat_font_size: "small",
      ai_reply_language: "zh",
      ai_attachment_context_budget: "deep",
      ai_auto_open_activity: false,
      ai_code_line_numbers: true,
      mail_block_external_resources: true,
      theme_mode: "dark",
    };
    expect(await read("settings_update", changes)).toMatchObject(changes);
    expect(await read("settings_status")).toMatchObject(changes);
  });
  it("非法字段与类型使整次更新失败，修正后可重试且无部分写入", async () => {
    const { read } = setup();
    const before = await read<SettingsStatus>("settings_status");
    for (const invalid of [
      { ai_chat_font_size: "huge" },
      { ai_enabled: "yes" },
      { ai_model: " " },
      { course_markdown_daily_calls: -1 },
      { canvas_skipped_course_ids: [1] },
      { ai_base_url: "file:///private/config" },
      { unknown: true },
    ])
      await expect(
        read("settings_update", { theme_mode: "dark", ...invalid }),
      ).rejects.toThrow();
    expect((await read<SettingsStatus>("settings_status")).theme_mode).toBe(
      before.theme_mode,
    );
    expect(
      await read("settings_update", { ai_chat_font_size: "large" }),
    ).toMatchObject({ ai_chat_font_size: "large" });
  });
  it("凭据只留下保存标志，删除后连接测试失败，重新保存可恢复", async () => {
    const { read } = setup();
    const secret = "gallery-only-" + "secret-never-store";
    await read("settings_credential_save", {
      kind: "ai",
      value: secret,
      account: "",
    });
    const status = await read<SettingsStatus>("settings_status");
    expect(status.ai_key_saved).toBe(true);
    expect(JSON.stringify(status)).not.toContain(secret);
    expect(status.credential_storage_name).toMatch(/演示|内存/);
    expect(await read("settings_ai_test")).toMatchObject({
      ok: true,
      preview: true,
    });
    await read("settings_credential_delete", { kind: "ai", account: "" });
    expect((await read<SettingsStatus>("settings_status")).ai_key_saved).toBe(
      false,
    );
    await expect(read("settings_ai_test")).rejects.toThrow(/密钥/);
    await expect(
      read("settings_credential_save", { kind: "ai", value: " " }),
    ).rejects.toThrow();
    await read("settings_credential_save", { kind: "ai", value: secret });
    expect(await read("settings_ai_test")).toMatchObject({ ok: true });
  });
  it("语音配置保存和测试显示仿真文字，取消不产生文字", async () => {
    const { read } = setup();
    await read("settings_update", {
      asr_provider: "siliconflow",
      asr_endpoint: "https://speech.example.invalid/v1/audio/transcriptions",
      asr_model: "demo-asr",
    });
    await read("settings_credential_save", {
      kind: "asr",
      value: "gallery-speech-only",
    });
    const output = await read<{ ok: boolean; preview: boolean; text: string }>(
      "settings_asr_transcribe",
    );
    expect(output.ok).toBe(true);
    expect(output.preview).toBe(true);
    expect(output.text).toMatch(/仿真/);
    expect(
      await read("settings_asr_transcribe", { cancelled: true }),
    ).toMatchObject({ cancelled: true });
    await read("settings_credential_delete", { kind: "asr" });
    await expect(read("settings_asr_transcribe")).rejects.toThrow(/密钥/);
    await read("settings_update", { asr_provider: "sjtu" });
    expect(await read("speech_provider_status")).toMatchObject({
      provider: "sjtu",
      preview: true,
    });
  });
  it("归档选择可取消并保留旧值，工作区选择清除和重新选择可回读", async () => {
    const { read } = setup();
    const before = (await read<SettingsStatus>("settings_status")).archive_root;
    expect(
      await read("settings_pick_archive_root", { cancelled: true }),
    ).toMatchObject({ cancelled: true, settings: { archive_root: before } });
    const picked = await read<{ settings: SettingsStatus }>(
      "settings_pick_archive_root",
    );
    expect(picked.settings.archive_root).toMatch(/演示/);
    expect((await read<SettingsStatus>("settings_status")).archive_root).toBe(
      picked.settings.archive_root,
    );
    expect(await read("ai_workspace_pick")).toMatchObject({
      configured: true,
      available: true,
      preview: true,
    });
    expect(await read("ai_workspace_clear")).toMatchObject({
      configured: false,
      available: false,
      path: null,
    });
    expect(await read("ai_workspace_status")).toMatchObject({
      configured: false,
    });
    await read("ai_workspace_pick");
    expect(await read("ai_workspace_status")).toMatchObject({
      configured: true,
    });
  });
  it("返回对象不能改写设置，独立 HTML 会话不会继承另一个的修改", async () => {
    const first = setup(),
      second = setup();
    const response = await first.read<SettingsStatus>("settings_update", {
      canvas_skipped_course_ids: ["1001"],
      theme_mode: "dark",
    });
    response.theme_mode = "light";
    response.canvas_skipped_course_ids?.push("1002");
    expect(await first.read("settings_status")).toMatchObject({
      theme_mode: "dark",
      canvas_skipped_course_ids: ["1001"],
    });
    expect(
      (await second.read<SettingsStatus>("settings_status")).theme_mode,
    ).toBe("light");
  });
  it("钥匙串授权与更新检查明确为仿真，不安装更新", async () => {
    const { read } = setup();
    expect(await read("settings_keychain_authorize")).toMatchObject({
      unified_keychain: {
        state: "ready",
        message: expect.stringMatching(/演示|仿真/),
      },
    });
    expect(await read("update")).toMatchObject({
      update_available: false,
      automatic_install: false,
      preview: true,
      installation: { phase: "idle" },
    });
  });
});

function PreferenceHarness({
  read,
}: {
  read: ReturnType<typeof setup>["read"];
}) {
  const [status, setStatus] = useState<SettingsStatus | null>(null),
    [error, setError] = useState("");
  if (!status)
    return (
      <button
        type="button"
        onClick={() =>
          void read<SettingsStatus>("settings_status").then(setStatus)
        }
      >
        加载真实偏好组件
      </button>
    );
  const change = (changes: SettingsPreferenceChanges) =>
    void read<SettingsStatus>("settings_update", changes)
      .then(setStatus)
      .catch((reason) => setError(reason.message));
  return (
    <>
      <GeneralPreferences status={status} busy={false} onChange={change} />
      <button
        type="button"
        onClick={() =>
          void read<SettingsStatus>("settings_status").then(setStatus)
        }
      >
        重新读取设置
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
describe("生产通用设置组件", () => {
  it("点击大字号与关闭邮件资源阻止后保持结果，重新读取仍生效", async () => {
    const { read } = setup();
    render(<PreferenceHarness read={read} />);
    fireEvent.click(screen.getByRole("button", { name: "加载真实偏好组件" }));
    fireEvent.click(await screen.findByRole("radio", { name: "大" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("radio", { name: "大" }) as HTMLInputElement).checked,
      ).toBe(true),
    );
    fireEvent.click(screen.getByRole("switch", { name: "阻止邮件外部资源" }));
    await waitFor(() =>
      expect(
        (
          screen.getByRole("switch", {
            name: "阻止邮件外部资源",
          }) as HTMLInputElement
        ).checked,
      ).toBe(false),
    );
    fireEvent.click(screen.getByRole("button", { name: "重新读取设置" }));
    await waitFor(() =>
      expect(
        (screen.getByRole("radio", { name: "大" }) as HTMLInputElement).checked,
      ).toBe(true),
    );
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

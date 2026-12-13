// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { createPreviewBridge } from "@/ui/product/PreviewBridge";

afterEach(() => {
  document.body.innerHTML = "";
});
const apply = "https://form.sjtu.edu.cn/infoplus/form/net_ai_api_apply/start";

describe("学校模型申请的离线边界", () => {
  it("从交我办直达申请表并使用实际网页页签，保持账户与原配置", async () => {
    document.body.innerHTML = '<div class="ai-browser-viewport"></div>';
    const bridge = createPreviewBridge();
    const before = structuredClone(bridge.data.settings);
    const result = await bridge.invoke<{
      site: string;
      profile: string;
      url: string;
    }>("campus_web_navigate", {
      site: "portal",
      profile: "default",
      action: "url",
      url: apply,
    });
    expect(result.ok).toBe(true);
    expect(result.data).toMatchObject({
      site: "web",
      profile: "default",
      url: apply,
    });
    expect(
      document.querySelector(".preview-campus-document")?.textContent,
    ).toContain("仿真");
    expect(bridge.data.settings).toEqual(before);
    expect(bridge.calls).not.toContain("school_model_import");
  });
  it("审批未核实的演示不能签发密钥或冒充连接通过", async () => {
    const bridge = createPreviewBridge();
    const before = structuredClone(bridge.data.settings);
    const result = await bridge.invoke<{
      phase: string;
      saved: boolean;
      text_verified: boolean;
      message: string;
    }>("school_model_check");
    expect(result.ok).toBe(true);
    expect(result.data).toMatchObject({
      phase: "not_applied",
      saved: false,
      text_verified: false,
    });
    expect(result.data?.message).toContain("仿真");
    const imported = await bridge.invoke("school_model_import", {
      connect_current: true,
    });
    expect(imported.ok).toBe(false);
    expect(bridge.data.settings).toEqual(before);
  });
  it("申请跳转拒绝伪造学校域名且保留本人上一页面", async () => {
    const bridge = createPreviewBridge();
    await bridge.invoke("campus_web_navigate", {
      site: "portal",
      profile: "default",
      action: "url",
      url: apply,
    });
    const result = await bridge.invoke("campus_web_navigate", {
      site: "portal",
      profile: "default",
      action: "url",
      url: "https://form.sjtu.edu.cn.evil.invalid/",
    });
    expect(result.ok).toBe(false);
    const status = await bridge.invoke<{ states: { url: string }[] }>(
      "campus_web_status",
    );
    expect(status.data?.states[0].url).toBe(apply);
  });
});

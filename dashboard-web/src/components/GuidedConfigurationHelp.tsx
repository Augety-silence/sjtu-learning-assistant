import { Button } from "@/components/ui/Button";

export function GuidedConfigurationBrowserHelp({
  kind,
  url,
  preserveSession,
  signedIn = false,
  onOpenSettings,
}: {
  kind: "canvas" | "ai";
  url?: string;
  preserveSession?: boolean;
  signedIn?: boolean;
  onOpenSettings?: () => void;
}) {
  if (kind === "canvas")
    return (
      <section className="campus-browser-guide">
        <h3>创建 Canvas 访问许可证</h3>
        <ol>
          <li>
            <p>
              {signedIn
                ? "登录成功。点击“定位访问许可证”，进入账户设置。"
                : preserveSession
                  ? "完成本人登录后，点击“定位访问许可证”进入账户设置。"
                  : "若尚未登录，请先完成本人登录，再点击“定位访问许可证”进入账户设置。"}
            </p>
            {onOpenSettings && (
              <Button
                className="campus-browser-guide-step-action"
                type="button"
                variant="outline"
                onClick={onOpenSettings}
              >
                定位访问许可证
              </Button>
            )}
            <details className="campus-browser-guide-manual-path">
              <summary>手动查找设置</summary>
              <p>在网页左侧点击“账户”→“设置”，找到“允许融入使用的外部软件”。</p>
            </details>
          </li>
          <li>在“允许融入使用的外部软件”中点击“创建新访问许可证”。</li>
          <li>填写用途和到期日期，再点击“生成令牌”。</li>
          <li>复制令牌，再点“返回配置”粘贴并保存。</li>
        </ol>
        <p>令牌通常只显示一次。保存后再读取课程，确认连接有效。</p>
      </section>
    );
  if (url === "https://claw.sjtu.edu.cn/guide/sjtu-api/")
    return (
      <section className="campus-browser-guide">
        <h3>领取本人 API Key</h3>
        <ol>
          <li>根据官方说明找到本人获批的接口地址与 API Key。</li>
          <li>点击“返回配置”，填写 Base URL、模型和 API Key。</li>
          <li>保存后验证 AI 连接，看到通过再继续。</li>
        </ol>
      </section>
    );
  return (
    <section className="campus-browser-guide">
      <h3>{url ? "申请致远一号 API" : "查看申请进度"}</h3>
      {url ? (
        <ol>
          <li>先阅读申请须知与责任承诺，由本人确认符合后勾选。</li>
          <li>点击“Start（开始）”进入正式表单。</li>
          <li>填写联系邮箱和真实用途，核对后提交并等待审批。</li>
          <li>点击“返回配置”后查看进度，获批后自动连接。</li>
        </ol>
      ) : (
        <ol>
          <li>查看本人的申请状态，已提交的申请等待审批。</li>
          <li>获批后点击“返回配置”，再自动连接导入密钥。</li>
        </ol>
      )}
      <p>申请和审批期间可以暂存进度，稍后从这一步继续。</p>
    </section>
  );
}

export function GuidedConfigurationHelp({
  kind,
  onOpenBrowser,
}: {
  kind: "canvas" | "ai";
  onOpenBrowser?: (site: string, url?: string) => void;
}) {
  if (kind === "canvas")
    return (
      <details className="canvas-token-guide" open>
        <summary>一步步获取 Canvas 令牌</summary>
        <ol>
          <li>
            点击“打开账户设置”，在引导内登录本人账户并定位到访问许可证区域。
          </li>
          <li>
            在“允许融入使用的外部软件”（Approved
            Integrations）中点击“创建新访问许可证”（New Access Token）。
          </li>
          <li>
            在“生成访问许可证”对话框填写用途和到期日期，再点“生成令牌”（Generate
            Token）。
          </li>
          <li>
            复制完整令牌，再点“返回配置”，粘贴到 Canvas
            令牌字段并保存。令牌通常只显示一次。
          </li>
        </ol>
        <p>
          这里需要 API 访问令牌，不是 jAccount 或 Canvas
          的网页登录密码。保存后还要验证连接；跳过这一步不算配置完成。
        </p>
        <details>
          <summary>没有入口或连接失败怎么办</summary>{" "}
          <p>
            未看到新建入口时，确认进入的是本人账户设置且有个人访问令牌权限；不要填写别人的令牌。
          </p>
          <p>
            401：重新生成并复制有效令牌；403：检查本人课程和 API
            访问权限；网络错误：检查网络并重试。网页登录成功不代表令牌已可用。
          </p>
        </details>
      </details>
    );
  return (
    <details className="school-model-guide" open>
      <summary>已有 API Key 怎么填写</summary>
      <ol>
        <li>从本人获批邮件、交我办或模型供应商领取接口地址与 API Key。</li>
        <li>
          Base URL 填接口根地址。学校示例：https://models.sjtu.edu.cn/api/v1。
        </li>
        <li>
          默认模型选择此应用支持、且你的接口可用的模型。学校选择
          deepseek-chat；当前不支持任意供应商模型 ID。
        </li>
        <li>
          把本人 api-key 粘贴到 API Key
          字段。它不是网页登录密码，不要把整封邮件或 Bearer 前缀一起粘贴。
        </li>
        <li>
          点击“保存配置”，留在这一步等待连接验证。使用学校模型时连接校园网或学校
          VPN。
        </li>
      </ol>
      <p>
        401：重新复制 API
        Key，检查是否过期或带有空格；403：检查本人申请是否获批及账号权限；网络错误：检查校园网、学校
        VPN
        与接口地址；模型不存在：选择接口和应用均支持的模型，若没有匹配模型请使用兼容接口。
      </p>
      {onOpenBrowser && (
        <Button
          type="button"
          variant="outline"
          onClick={() =>
            onOpenBrowser("portal", "https://claw.sjtu.edu.cn/guide/sjtu-api/")
          }
        >
          查看学校官方说明
        </Button>
      )}
    </details>
  );
}

/** 专用配置入口覆盖任意格式；普通消息先识别带标签的凭据和常见 Token。 */
export function mayContainCredential(value: string): boolean {
  return /(?:api[_ -]?key|key|token|password|passwd|secret|credential|authorization|密钥|密码|口令)["']?\s*(?:[:：=]|是|为)\s*\S|\b(?:sk-|tvly-|github_pat_|gh[pousr]_)[A-Za-z0-9_-]{8,}|\bBearer\s+\S{8,}|https?:\/\/[^\s/]+@|\bAIza[A-Za-z0-9_-]{30,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+/i.test(
    value,
  );
}

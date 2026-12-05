/** 自然对话在创建前端重试记录前先交给本地脱敏。 */
export function mayContainCredential(value: string): boolean {
  return /(?:(?:[a-z0-9_]+_)?api[_ -]?key|(?:[a-z0-9_]+_)?token|(?:[a-z0-9_]+_)?secret|key|password|passwd|credential|authorization|密钥|密码|口令)["']?\s*(?:[:：=]|是|为|改成|改为|换成|换为|\s)\s*\S|\b(?:sk-|tvly-|github_pat_|gh[pousr]_)[A-Za-z0-9_-]{8,}|\bBearer\s+\S{8,}|https?:\/\/[^\s/]+@|\bAIza[A-Za-z0-9_-]{30,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+/i.test(
    value,
  );
}

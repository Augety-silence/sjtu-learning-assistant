// 固定只读转录查询：凭据留在当前官方页面，只返回请求 UUID 的原始记录。
const validTaskId = typeof request?.task_id === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(request.task_id);
const fail = (category, status = 'error') => JSON.stringify({
  status, error: category === 'too_large' ? '转录原文超过本机传输上限，未截断或保存。' : '交大转录查询未完成。',
  category, auth_verified: false, verified: false, read_only: true,
  ...(validTaskId ? { task_id: request.task_id.toLowerCase() } : {}),
});
if (location.origin !== 'https://translate.sjtu.edu.cn') return fail('authentication', 'needs_login');
if (!request || typeof request !== 'object' || Array.isArray(request) || request.action !== 'task' ||
    !validTaskId ||
    Object.keys(request).some(key => !['operation', 'action', 'task_id', 'request_id'].includes(key)) ||
    (request.operation !== undefined && request.operation !== 'transcription_request')) return fail('invalid_params');
const taskId = request.task_id.toLowerCase();
const initialUrl = location.href;
const controller = new AbortController();
let timedOut = false;
const timer = setTimeout(() => { timedOut = true; controller.abort(); }, 18000);
const leave = () => controller.abort();
addEventListener('pagehide', leave, { once: true });
try {
  const response = await fetch('/ai/file/audioVideo/list', {
    method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { Accept: 'application/json' }, signal: controller.signal,
  });
  if ([401, 403].includes(response.status)) return fail('authentication', 'needs_login');
  if (!response.ok) return fail('http_error');
  if (!response.headers.get('content-type')?.includes('json') || !response.body) return fail('invalid_response');
  const reader = response.body.getReader(), pieces = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 32 * 1024 * 1024) { await reader.cancel(); return fail('too_large', 'too_large'); }
      pieces.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const piece of pieces) { bytes.set(piece, offset); offset += piece.byteLength; }
  let data;
  try { data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch { return fail('invalid_response'); }
  if (!data || typeof data !== 'object' || Array.isArray(data) || String(data.errno) !== '0' || !Array.isArray(data.data))
    return fail('invalid_response');
  const rows = [];
  for (const row of data.data) {
    if (!row || typeof row !== 'object' || Array.isArray(row) || typeof row.id !== 'string' || row.id.toLowerCase() !== taskId) continue;
    if (typeof row.originalText === 'string' && row.originalText.length > 1_000_000) return fail('too_large', 'too_large');
    if (row.originalText !== undefined && row.originalText !== null && typeof row.originalText !== 'string') return fail('invalid_response');
    if (row.dealMark !== undefined && row.dealMark !== null && !['string', 'number'].includes(typeof row.dealMark)) return fail('invalid_response');
    rows.push({ id: taskId, dealMark: row.dealMark, originalText: row.originalText });
    if (rows.length === 2) break;
  }
  if (controller.signal.aborted || location.href !== initialUrl) return fail('cancelled');
  const result = JSON.stringify({ status: 'ready', task_id: taskId, rows,
    auth_verified: true, verified: rows.length === 1, read_only: true });
  // UTF-8 JSON 字节（包括转义）受限；不裁剪正文，预留原生协议封装空间。
  if (new TextEncoder().encode(result).byteLength > 120000) return fail('too_large', 'too_large');
  return result;
} catch (error) {
  return fail(error?.name === 'AbortError' ? timedOut ? 'timeout' : 'cancelled' : 'network_error');
} finally {
  clearTimeout(timer);
  removeEventListener('pagehide', leave);
}

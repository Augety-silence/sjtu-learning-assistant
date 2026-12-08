// 水源同源只读传输；独立实现，凭据仅由既有WebKit会话自动发送。
const BASE = 'https://shuiyuan.sjtu.edu.cn';
const error = (category, retryable = false) => JSON.stringify({
  error: {authentication: '请在水源官方页面完成登录。', forbidden: '水源没有授予此内容读取权限。',
    timeout: '水源读取超时。', cancelled: '水源读取已取消。', rate_limited: '水源请求受限，请稍后重试。',
    not_found: '水源主题不存在或当前账号无法读取。'}[category] || '水源接口未返回有效结果。',
  category, retryable
});
if (location.origin !== BASE) return error('authentication');
const integer = (x, min, max) => Number.isInteger(x) && x >= min && x <= max;
if (!request || !['status', 'list', 'search', 'read'].includes(request.action)) return error('invalid_params');
if (request.action === 'list' && (!integer(request.page, 0, 100) || !integer(request.limit, 1, 30) || !integer(request.offset, 0, 100))) return error('invalid_params');
if (request.action === 'search' && (typeof request.query !== 'string' || !request.query.trim() ||
  request.query.length > 200 || !integer(request.page, 1, 100) || !integer(request.limit, 1, 30) || !integer(request.offset, 0, 100))) return error('invalid_params');
if (request.action === 'read' && (!integer(request.topic_id, 1, 2147483647) ||
  !integer(request.offset, 0, 10000) || !integer(request.limit, 1, 50))) return error('invalid_params');

const controller = new AbortController();
const requests = globalThis.__sjtuShuiyuanReads || (globalThis.__sjtuShuiyuanReads = new Map());
if (requests.size >= 1) return error('conflict', true);
requests.set(request.request_id, controller);
let timedOut = false;
const timer = setTimeout(() => { timedOut = true; controller.abort(); }, 18000);
const leave = () => controller.abort();
addEventListener('pagehide', leave, { once: true });
let textTruncated = false;
let textRemaining = 60000;
const text = (value, limit = 1000) => {
  if (typeof value !== 'string') return '';
  const doc = new DOMParser().parseFromString(value, 'text/html');
  doc.querySelectorAll('script,style,template,noscript').forEach(n => n.remove());
  doc.querySelectorAll('br').forEach(n => n.replaceWith(doc.createTextNode('\n')));
  doc.querySelectorAll('p,div,li,h1,h2,h3,blockquote').forEach(n => n.appendChild(doc.createTextNode('\n')));
  const raw = (doc.body.textContent || '').trim();
  const count = Math.min(limit, textRemaining);
  const result = raw.slice(0, count);
  if (result.length < raw.length) textTruncated = true;
  textRemaining -= result.length;
  return result;
};
const short = (value, limit = 100) => typeof value === 'string' ? value.slice(0, limit) : '';
const records = rows => Array.isArray(rows)
  ? rows.filter(row => row && typeof row === 'object' && !Array.isArray(row)) : [];
const unique = rows => {
  const seen = new Set();
  return records(rows).filter(row => integer(row.id, 1, 2147483647) && !seen.has(row.id) && seen.add(row.id));
};
const get = async path => {
  const response = await fetch(path, { method: 'GET', credentials: 'same-origin',
    redirect: 'error', signal: controller.signal, headers: { Accept: 'application/json' }, cache: 'no-store' });
  if (!response.ok) {
    // 当前水源匿名session/current返回404；这是会话状态，不是主题不存在。
    const anonymousSession = path === '/session/current.json' && [401, 403, 404].includes(response.status);
    const category = anonymousSession || response.status === 401 ? 'authentication' : response.status === 403 ? 'forbidden' :
      response.status === 429 ? 'rate_limited' : response.status === 404 ? 'not_found' : 'network_error';
    throw { category, retryable: response.status === 429 || response.status >= 500 };
  }
  // 有界流读取，不把任意巨型响应加载进本机RPC或模型。
  if (!response.headers.get('content-type')?.includes('json')) throw { category: 'invalid_response' };
  const reader = response.body.getReader();
  const chunks = [];
  let size = 0;
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > 4000000) { await reader.cancel(); throw { category: 'invalid_response' }; }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  const bytes = new Uint8Array(size);
  let cursor = 0;
  for (const chunk of chunks) { bytes.set(chunk, cursor); cursor += chunk.byteLength; }
  let data;
  try { data = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
  catch (_) { throw { category: 'invalid_response' }; }
  if (!data || typeof data !== 'object' || data.error_type || data.errors) throw { category: 'invalid_response' };
  return data;
};
const continuation = (rows, more) => {
  const end = Math.min(rows.length, request.offset + request.limit);
  const inPage = end < rows.length;
  return { has_more: inPage || more,
    next_page: inPage ? request.page : more && request.page < 100 ? request.page + 1 : null,
    next_offset: inPage ? end : more && request.page < 100 ? 0 : null };
};
// 列表与搜索共享页内切片、跨页游标和读取上限，来源投影各自保留。
const topicPage = (rows, more, project) => {
  const topics = rows.slice(request.offset, request.offset + request.limit).map(project);
  return JSON.stringify({ status: 'ok', authorized: true, topics, ...continuation(rows, more),
    truncated: textTruncated || more || rows.length > topics.length });
};
const topic = (row, author, excerpt = '', role = 'forum_list_item') => ({
  topic_id: row.id, title: text(row.title, 500), url: BASE + '/t/' + row.id,
  author: short(author), author_role: role, created_at: short(row.created_at, 60),
  last_posted_at: short(row.last_posted_at, 60),
  posts_count: Number.isInteger(row.posts_count) ? row.posts_count : null,
  excerpt: text(excerpt, 1000)
});
try {
  const session = await get('/session/current.json');
  if (!session.current_user || !integer(session.current_user.id, 1, 2147483647)) return error('authentication');
  if (request.action === 'status') return JSON.stringify({ status: 'ok', authorized: true });
  if (request.action === 'list') {
    const data = await get('/latest.json?page=' + request.page);
    if (!data.topic_list || !Array.isArray(data.topic_list.topics)) return error('invalid_response');
    const rows = unique(data.topic_list.topics);
    const users = new Map(records(data.users).filter(u => integer(u.id, 1, 2147483647)).map(u => [u.id, u.username]));
    const more = typeof data.topic_list.more_topics_url === 'string' && !!data.topic_list.more_topics_url;
    return topicPage(rows, more, row => topic(row, users.get(row.posters?.[0]?.user_id)));
  }
  if (request.action === 'search') {
    const data = await get('/search.json?q=' + encodeURIComponent(request.query) + '&page=' + request.page);
    if (!Array.isArray(data.topics) || !Array.isArray(data.posts) || !data.grouped_search_result) return error('invalid_response');
    const rows = unique(data.topics);
    const posts = new Map();
    for (const post of records(data.posts)) {
      if (integer(post.topic_id, 1, 2147483647) && !posts.has(post.topic_id)) posts.set(post.topic_id, post);
    }
    const more = data.grouped_search_result.more_full_page_results === true;
    return topicPage(rows, more, row => {
      const post = posts.get(row.id);
      return { ...topic(row, post?.username, post?.blurb, 'matched_post'),
        excerpt_author: short(post?.username), excerpt_created_at: short(post?.created_at, 60),
        excerpt_post_number: integer(post?.post_number, 1, 2147483647) ? post.post_number : null,
        excerpt_url: integer(post?.post_number, 1, 2147483647) ? BASE + '/t/' + row.id + '/' + post.post_number : '' };
    });
  }
  const data = await get('/t/' + request.topic_id + '.json');
  if (data.id !== request.topic_id || !Array.isArray(data.post_stream?.posts) ||
      !Array.isArray(data.post_stream?.stream)) return error('invalid_response');
  // offset是去重后的流位置；隐藏/删除帖子缺失也消费其位置，避免反复读取。
  const stream = [...new Set(data.post_stream.stream.filter(id => integer(id, 1, 2147483647)))];
  const end = Math.min(stream.length, 10000, request.offset + request.limit);
  const ids = stream.slice(request.offset, end);
  const known = new Map(unique(data.post_stream.posts).map(p => [p.id, p]));
  const missing = ids.filter(id => !known.has(id));
  if (missing.length) {
    const query = missing.map(id => 'post_ids%5B%5D=' + id).join('&');
    const page = await get('/t/' + request.topic_id + '/posts.json?' + query);
    if (!Array.isArray(page.post_stream?.posts)) return error('invalid_response');
    for (const post of unique(page.post_stream.posts)) known.set(post.id, post);
  }
  const first = records(data.post_stream.posts).find(p => p.post_number === 1);
  const summary = topic(data, data.details?.created_by?.username || first?.username, '', 'topic_creator');
  const posts = ids.map(id => known.get(id)).filter(p => p && !p.deleted_at && p.hidden !== true && p.user_deleted !== true &&
      integer(p.post_number, 1, 2147483647) && (p.topic_id === undefined || p.topic_id === request.topic_id))
    .map(p => ({ post_id: p.id, post_number: p.post_number, author: short(p.username),
      created_at: short(p.created_at, 60), updated_at: short(p.updated_at, 60),
      text: text(p.cooked, 4000), url: BASE + '/t/' + request.topic_id + '/' + p.post_number }));
  const more = end < stream.length;
  return JSON.stringify({ status: 'ok', authorized: true, topic: summary, posts,
    next_offset: more && end > request.offset && end < 10000 ? end : null, has_more: more,
    missing_posts: ids.length - posts.length,
    truncated: textTruncated || more || stream.length > 10000 });
} catch (failure) {
  return error(controller.signal.aborted ? timedOut ? 'timeout' : 'cancelled' :
    failure?.category || 'network_error', failure?.retryable === true);
} finally {
  clearTimeout(timer);
  removeEventListener('pagehide', leave);
  requests.delete(request.request_id);
}

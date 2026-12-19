'use strict';
(() => {
  const escape = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
  const external = value => { try { const url = new URL(value); return url.protocol === 'https:' ? url.href : ''; } catch { return ''; } };
  function resourceUrl(item) {
    if (!item || !/^(?:skills|mcp)\/[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(item.id)) return '';
    const url = new URL('sjtu-assistant://market/install');
    url.searchParams.set('kind', item.type === 'MCP' ? 'mcp' : 'skill'); url.searchParams.set('id', item.id);
    return url.href;
  }
  function mcpDetail(item) {
    const auth = item.auth || {}, connection = item.connection || {}, docs = external(item.documentation);
    const method = {oauth:'登录授权', 'api-key':'填写 API Key', local:'配置本地服务', none:'无需登录'}[auth.method] || '按说明配置';
    const fields = auth.credentialFields || [];
    const endpoint = connection.url || [connection.command, ...(connection.args || [])].join(' ');
    const guidance = auth.method === 'oauth' ? '在应用中确认配置后打开服务方授权页面，授权完成后返回应用验证连接。' : auth.method === 'api-key' ? '在应用中填写自己的 API Key，再验证连接。' : auth.method === 'local' ? '在应用中填写目录或服务参数，确认后启动连接。' : connection.transport === 'stdio' ? '在应用中确认启动命令，再验证连接。' : '在应用中确认服务地址，再验证连接。';
    return `<section class="detail-section"><h3>连接方式</h3><p>${escape(guidance)}</p><dl class="mcp-connection-meta"><div><dt>授权</dt><dd>${escape(method)}</dd></div><div><dt>传输</dt><dd>${escape(connection.transport)}</dd></div></dl><code class="mcp-command">${escape(endpoint)}</code>${fields.length ? `<p>需配置：${fields.map(field => escape(field.label || field.name)).join('、')}</p>` : ''}</section><section class="detail-section"><h3>使用条件</h3><p>${escape(item.setupNotes || auth.notes || '按服务方说明配置。')}</p></section><section class="detail-section"><h3>核验记录</h3><p>${escape(item.verification?.scope)}。${escape(item.verification?.notes)}</p></section><div class="detail-actions"><a class="primary-button app-configure" href="${escape(resourceUrl(item))}" data-app-resource="${escape(item.id)}">配置到应用</a><a class="secondary-button download-anchor" href="${escape(item.download)}" download="${escape(item.downloadInfo?.filename)}">下载配置</a>${docs ? `<a class="secondary-button" href="${escape(docs)}" target="_blank" rel="noopener noreferrer">服务方说明 ↗</a>` : ''}</div><p class="detail-footnote">需要支持市场联动的应用版本。<a href="https://github.com/Augety-silence/sjtu-learning-assistant/releases/tag/market-preview-20261219" target="_blank" rel="noopener noreferrer">下载 Mac 支持版 ↗</a>。账号授权和凭据填写在应用及服务方页面完成。</p>`;
  }
  window.SJTUMarketLink = Object.freeze({ resourceUrl, mcpDetail });
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-resource-type]');
    if (button) { document.getElementById('reset-filters').click(); document.querySelector('[data-scope=all]').click(); const filter = document.getElementById('type-filter'); filter.value = button.dataset.resourceType; filter.dispatchEvent(new Event('change', {bubbles:true})); }
    const link = event.target.closest('[data-app-resource]');
    if (link) { const toast = document.getElementById('toast'); toast.textContent = '正在请求打开 SJTU 学习助手；若未打开，可下载配置并在应用中导入。'; toast.hidden = false; setTimeout(() => { toast.hidden = true; }, 5500); }
  });
  document.addEventListener('market:controls', () => {
    const type = document.getElementById('type-filter').value;
    document.querySelectorAll('[data-resource-type]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.resourceType === type)));
  });
})();

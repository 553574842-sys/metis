const $ = id => document.getElementById(id);
let token = '';
try { token = localStorage.getItem('atlas_mobile_token') || ''; } catch {}
function notice(text, error = false) { $('notice').textContent = text; $('notice').className = error ? 'error' : ''; $('notice').hidden = !text; }
function screen() {
  $('pairing').hidden = !!token; $('workspace').hidden = !token;
  $('endpoint').value = location.origin + '/learn/api/submissions';
  $('authorization').value = token ? 'Bearer ' + token : '';
}
async function api(path, body) {
  const response = await fetch('/learn/api/' + path, {method: body ? 'POST' : 'GET',
    headers: {'Content-Type': 'application/json', ...(token ? {'Authorization': 'Bearer ' + token} : {})},
    ...(body ? {body: JSON.stringify(body)} : {})});
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401) { token = ''; localStorage.removeItem('atlas_mobile_token'); screen(); }
    throw new Error(result.error || '尚未确认收到，请稍后重试。');
  }
  return result;
}
function el(tag, text, className) { const node = document.createElement(tag); if (text != null) node.textContent = text; if (className) node.className = className; return node; }
function sourceLink(value) {
  try { const url = new URL(value); return url.protocol === 'https:' && /^(v\.|www\.)?douyin\.com$/.test(url.hostname) && !url.username && !url.password ? url.href : null; }
  catch { return null; }
}
const dateFormat = new Intl.DateTimeFormat('zh-HK', { timeZone: 'Asia/Hong_Kong', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false });
function dateText(value) {
  if (!value) return '';
  const date = new Date(typeof value === 'number' ? value * 1000 : value);
  return Number.isFinite(date.getTime()) ? dateFormat.format(date) : '';
}
let offset = 0, pageSize = 10, refreshId = 0;
async function refresh() {
  if (!token) return;
  const request = ++refreshId, view = $('view').value;
  const data = await api('status?' + new URLSearchParams({view, offset: String(offset)}));
  if (request !== refreshId || !token) return;
  $('worker').textContent = data.learning_service_ready ? '电脑学习服务在线' : data.desktop_online ? '电脑在线，学习服务未就绪' : '电脑离线，已收到的作品保存在云端';
  $('collections').replaceChildren();
  for (const folder of data.collections || []) {
    const line = el('div', null, 'collection');
    line.append(el('p', folder.name + ' · ' + folder.label, ['paused', 'waiting_retry', 'stale'].includes(folder.state) ? 'problem' : ''));
    if (folder.error) line.append(el('p', folder.error, 'muted'));
    const checked = dateText(folder.last_check_at), retry = dateText(folder.next_retry_at);
    if (checked || retry) line.append(el('p', [checked && '上次实际检查 ' + checked, retry && '预计重试 ' + retry].filter(Boolean).join(' · '), 'muted'));
    $('collections').append(line);
  }
  for (const [value, label] of [['recent', '全部'], ['pending', '待处理'], ['learned', '已学完'], ['attention', '有异常']]) {
    const count = value === 'recent' ? Object.values(data.counts || {}).reduce((a, b) => a + b, 0) : data.counts?.[value] || 0;
    $('view').querySelector('option[value="' + value + '"]').textContent = label + ' (' + count + ')';
  }
  $('items').replaceChildren();
  if (!data.items.length) $('items').append(el('p', '这个范围暂无记录。', 'muted'));
  for (const item of data.items) {
    const progress = item.progress || {}, row = el('article', null, 'item');
    row.append(el('h3', progress.title || progress.creator_name || '已收到的作品 · ' + item.id.slice(0, 8)));
    const status = progress.knowledge_done ? '已学完 · ' + (progress.knowledge_count || 0) + ' 条知识' : progress.stage || '已收到，等待后台领取';
    row.append(el('p', item.status === 'attention' ? '有异常 · ' + status : status, item.status === 'attention' ? 'problem' : 'muted'));
    const received = dateText(item.created_at), retry = dateText(progress.next_retry_at || item.retry_at);
    if (received || retry) row.append(el('p', [received && '收到 ' + received, retry && '预计重试 ' + retry].filter(Boolean).join(' · '), 'muted'));
    if (progress.error) row.append(el('p', progress.error));
    else if (progress.error_code) row.append(el('p', progress.error_code, 'muted'));
    const url = sourceLink(item.source_url);
    if (url) { const link = el('a', '查看原作品'); link.href = url; link.rel = 'noopener noreferrer'; link.target = '_blank'; row.append(link); }
    if (Array.isArray(progress.knowledge) && progress.knowledge.length) {
      const details = el('details'); details.append(el('summary', '查看已学知识'));
      for (const k of progress.knowledge) { details.append(el('h3', k.title), el('p', k.summary, 'knowledge')); }
      if (progress.knowledge_truncated) details.append(el('p', '这里只显示部分摘要，完整知识在电脑知识库。', 'muted'));
      row.append(details);
    }
    $('items').append(row);
  }
  pageSize = data.page_size || 10;
  $('pagination').hidden = data.total <= pageSize && offset === 0;
  $('previous').disabled = offset === 0;
  $('next').disabled = offset + pageSize >= data.total;
  $('position').textContent = data.items.length ? (offset + 1) + '–' + (offset + data.items.length) + ' / ' + data.total : '';
}
async function busy(button, action) { button.disabled = true; try { await action(); } catch (error) { notice(error.message || '连接失败，尚未确认收到。', true); } finally { button.disabled = false; } }
$('pair-form').addEventListener('submit', event => { event.preventDefault(); busy(event.submitter, async () => {
  const result = await api('pair', {code: $('code').value}); token = result.token;
  localStorage.setItem('atlas_mobile_token', token); $('code').value = ''; screen(); notice('手机已连接。'); await refresh();
}); });
$('submit-form').addEventListener('submit', event => { event.preventDefault(); busy(event.submitter, async () => {
  const result = await api('submissions', {share_text: $('share').value}); notice(result.message); $('share').value = ''; await refresh();
}); });
$('refresh').addEventListener('click', event => busy(event.currentTarget, refresh));
$('view').addEventListener('change', event => busy(event.currentTarget, async () => { offset = 0; await refresh(); }));
$('previous').addEventListener('click', () => { offset = Math.max(0, offset - pageSize); refresh().catch(error => notice(error.message, true)); });
$('next').addEventListener('click', () => { offset += pageSize; refresh().catch(error => notice(error.message, true)); });
for (const [button, field] of [['copy-url', 'endpoint'], ['copy-auth', 'authorization']]) $(button).addEventListener('click', event => busy(event.currentTarget, async () => { await navigator.clipboard.writeText($(field).value); notice('已复制。'); }));
$('disconnect').addEventListener('click', () => { token = ''; localStorage.removeItem('atlas_mobile_token'); screen(); notice('已退出此浏览器。快捷指令授权仍有效，需要撤销时请在电脑端操作。'); });
screen(); if (token) refresh().catch(error => notice(error.message, true));
setInterval(() => { if (!document.hidden && token) refresh().catch(() => { $('worker').textContent = '暂时无法刷新，显示的是上次收到的状态。'; }); }, 30000);

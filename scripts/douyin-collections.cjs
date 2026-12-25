// Read only the explicitly named learning folder through normal website navigation.
// Endpoint/field references: Johnserf-Seed/f2, f2/apps/douyin/{api,filter,model}.py.
// No upstream signing, fingerprint or private request replay code is used.
const {createRequire} = require('node:module');
const {existsSync, writeFileSync, renameSync} = require('node:fs');
const {createHash} = require('node:crypto');
const {resolve} = require('node:path');
const {CollectorError, platformHost, statusGuard} = require('./douyin-browser.cjs');
const fail = code => { throw new CollectorError(code); };
const numberId = value => typeof value === 'string' && /^\d{1,25}$/.test(value);
const navigation = page => Object.fromEntries([...new URL(page.url()).searchParams].filter(([key]) => ['showTab', 'showSubTab'].includes(key)));
const loginRequired = (account, visibleSince, now = Date.now()) =>
  !account.verified && visibleSince !== null && now - visibleSince >= 5000;

function errorDiagnostic(error, elapsed) {
  // Only fixed-format metadata leaves the browser; messages can contain signed URLs.
  const message = String(error.message || '');
  return {
    error_type: ['TimeoutError', 'TargetClosedError', 'Error', 'SyntaxError'].includes(error.name) ? error.name : 'OtherError',
    operation: message.match(/^(?:page|locator|browserType|browser|browserContext)\.[A-Za-z]+/)?.[0] || null,
    network_error: message.match(/net::ERR_[A-Z_]+/)?.[0] || null,
    timeout_ms: Number(message.match(/Timeout (\d+)ms/)?.[1]) || null,
    elapsed_ms: Math.max(0, elapsed),
  };
}

async function scrollFolder(page, id) {
  // Resolve and scroll atomically: virtual lists can remove an item between
  // separate locator checks. Missing items are retried by the bounded scan loop.
  return page.evaluate(identity => {
      const nodes = document.querySelectorAll('a[href*="/video/' + identity + '"], a[href*="/note/' + identity + '"]');
      const node = nodes[nodes.length - 1];
      if (!node || !node.getClientRects().length) return false;
      node.scrollIntoView({block: 'end', behavior: 'instant'});
      for (let p = node.parentElement; p; p = p.parentElement) {
        if (/auto|scroll/.test(getComputedStyle(p).overflowY) && p.scrollHeight - p.clientHeight > 32) {
          p.scrollBy(0, Math.max(800, p.clientHeight)); return;
        }
      }
      window.scrollBy(0, 1200);
  }, id);
}

function folders(payload, name) {
  const explicitEmpty = payload?.collects_list === null && payload?.total_number === 0 && [0, false].includes(payload?.has_more);
  if (!payload || typeof payload !== 'object' || payload.status_code !== 0 || (!Array.isArray(payload.collects_list) && !explicitEmpty)
      || ![0, 1, false, true].includes(payload.has_more)) fail('COLLECTION_SCHEMA_CHANGED');
  const matches = [];
  for (const folder of payload.collects_list || []) {
    const id = folder?.collects_id_str ?? folder?.collects_id;
    if (!folder || typeof folder.collects_name !== 'string' || !numberId(id)) fail('COLLECTION_SCHEMA_CHANGED');
    if (folder.collects_name === name) matches.push({id, name});
  }
  return {matches, has_more: !!payload.has_more};
}

function works(payload, includeAuthor = false) {
  if (!payload || payload.status_code !== 0 || !Array.isArray(payload.aweme_list)
      || ![0, 1, false, true].includes(payload.has_more)) fail('COLLECTION_SCHEMA_CHANGED');
  const next = payload.has_more ? payload.cursor : null;
  if (payload.has_more && !(typeof next === 'string' && /^\d{1,20}$/.test(next)
    || Number.isSafeInteger(next) && next >= 0)) fail('COLLECTION_CURSOR_INVALID');
  return {items: payload.aweme_list.map(item => {
    if (!item || !numberId(item.aweme_id)) fail('COLLECTION_SCHEMA_CHANGED');
    const author = includeAuthor ? item.author : null;
    if (includeAuthor && (!author || typeof author.sec_uid !== 'string'
      || !/^[A-Za-z0-9_-]{8,200}$/.test(author.sec_uid))) fail('COLLECTION_AUTHOR_INVALID');
    return {id: item.aweme_id, title: typeof item.desc === 'string' ? item.desc.slice(0, 500) : '',
      ...(includeAuthor ? {creator_ref: author.sec_uid,
        creator_name: typeof author.nickname === 'string' ? author.nickname.replace(/[\r\n]/g, ' ').slice(0, 80) : ''} : {}),
      source_url: 'https://www.douyin.com/' + (item.images?.length ? 'note/' : 'video/') + item.aweme_id};
  }), has_more: !!payload.has_more, next_cursor: next == null ? null : String(next)};
}

async function readFolder(input) {
  if (!input || !['probe', 'scan'].includes(input.action) || typeof input.name !== 'string'
      || !input.name.trim() || input.name.length > 80 || /[\r\n]/.test(input.name)) fail('COLLECTION_INPUT_INVALID');
  if (input.action === 'scan' && (!numberId(input.expected_folder) || !/^[a-f0-9]{64}$/.test(input.expected_account || ''))) fail('COLLECTION_INPUT_INVALID');
  const root = resolve(__dirname, '..');
  const runtimeRoot = process.env.METIS_HOME ? resolve(process.env.METIS_HOME, 'runtime') : resolve(root, 'runtime');
  const session = resolve(input.session || resolve(runtimeRoot, 'douyin-session.json'));
  if (!existsSync(session)) fail('PLATFORM_LOGIN_REQUIRED');
  const {chromium} = process.env.ATLAS_PLAYWRIGHT_MODULE ? require(process.env.ATLAS_PLAYWRIGHT_MODULE)
    : createRequire(resolve(root, 'frontend/package.json'))('playwright');
  const browser = await chromium.launch({headless: true, ...(process.env.ATLAS_COLLECTION_BROWSER
    ? {executablePath: process.env.ATLAS_COLLECTION_BROWSER} : {channel: 'msedge'})});
  const context = await browser.newContext({storageState: session, locale: 'zh-CN', timezoneId: 'Asia/Hong_Kong'});
  let page = await context.newPage();
  context.on('page', opened => {
    opened.waitForLoadState('domcontentloaded').then(() => {
      const url = new URL(opened.url());
      if (platformHost(url.hostname) && url.pathname.startsWith('/user/')) page = opened;
    }).catch(() => {});
  });
  const folderPages = [], itemPages = new Map(), observed = new Set(), webPaths = new Set(), pending = new Set();
  let targetId, blocked, account = {verified: false};
  const deadline = Date.now() + 60000;
  const timer = setTimeout(() => browser.close().catch(() => {}), 65000);
  try {
    await page.route('**/*', route => {
      const request = route.request(), url = new URL(request.url());
      if (request.resourceType() === 'media' || (platformHost(url.hostname) && /\/comment\/|\/danmaku\//.test(url.pathname))) return route.abort();
      return route.continue();
    });
    context.on('response', response => {
      const url = new URL(response.url());
      if (platformHost(url.hostname) && url.pathname.startsWith('/aweme/') && webPaths.size < 40) webPaths.add(url.pathname);
      if (platformHost(url.hostname) && /collect/.test(url.pathname)) observed.add(url.pathname);
      if (!platformHost(url.hostname) || !['/aweme/v1/web/collects/list/', '/aweme/v1/web/collects/video/list/', '/aweme/v1/web/user/profile/self/'].includes(url.pathname)) return;
      if (/collects/.test(url.pathname)) observed.add(url.pathname);
      if (url.pathname === '/aweme/v1/web/collects/video/list/' &&
          (input.action === 'probe' || url.searchParams.get('collects_id') !== input.expected_folder)) return;
      const task = (async () => {
        statusGuard(response.status(), response.headers()['retry-after']);
        const text = await response.text();
        if (!text.trim() || text.length > 8 * 1024 * 1024) fail('COLLECTION_RESPONSE_INVALID');
        const payload = JSON.parse(text);
        if (payload.captcha || payload.verify_page || [8, 2154, 2156, 10000, 10001].includes(payload.status_code)) fail('PLATFORM_ACCESS_RESTRICTED');
        if (url.pathname === '/aweme/v1/web/user/profile/self/') {
          const user = payload.user;
          account.status_code = payload.status_code;
          if (payload.status_code === 0 && user && typeof user.nickname === 'string' && (user.sec_uid || user.uid)) {
            account = {verified: true, nickname: user.nickname.slice(0, 80),
              identity_hash: createHash('sha256').update(String(user.sec_uid || user.uid)).digest('hex')};
          }
        } else if (url.pathname === '/aweme/v1/web/collects/list/') {
          try { folderPages.push(folders(payload, input.name)); }
          catch (error) {
            error.schema = {keys: Object.keys(payload), status_code: payload.status_code,
              folder_field_types: payload.collects_list?.[0] ? Object.fromEntries(Object.entries(payload.collects_list[0]).map(([key, value]) => [key, typeof value])) : null};
            throw error;
          }
        }
        else if (url.searchParams.get('collects_id') === input.expected_folder) {
          const cursor = url.searchParams.get('cursor') || '0', result = works(payload, input.include_author === true);
          if (result.has_more && result.next_cursor === cursor) fail('COLLECTION_CURSOR_STALLED');
          itemPages.set(cursor, result);
        }
      })().catch(error => { blocked = error instanceof CollectorError ? error : new CollectorError('COLLECTION_RESPONSE_INVALID'); });
      pending.add(task); task.finally(() => pending.delete(task));
    });
    // This URL was observed after selecting 收藏夹 in the real signed-in website.
    const response = await page.goto('https://www.douyin.com/user/self?showTab=favorite_collection&showSubTab=favorite_folder', {waitUntil: 'domcontentloaded', timeout: 30000});
    if (response) statusGuard(response.status(), response.headers()['retry-after']);
    let clickedFolder = false, clickedFolderList = false, folderAttempts = 0, folderAt = 0, scrolledAt = 0, loginVisibleAt = null;
    while (Date.now() < deadline) {
      if (blocked) throw blocked;
      if (await page.getByText(/请完成.*验证|拖动滑块|安全验证/).first().isVisible()) fail('PLATFORM_VERIFICATION_REQUIRED');
      const loginVisible = await page.getByText(/登录后.*收藏|登录.*查看.*收藏/).first().isVisible()
        || await page.getByText('验证码登录', {exact: true}).first().isVisible()
        || await page.getByText('扫码登录', {exact: true}).first().isVisible();
      // The page can show login controls before its own authenticated identity response finishes.
      if (loginVisible && !account.verified) {
        loginVisibleAt ??= Date.now();
        if (loginRequired(account, loginVisibleAt)) fail('PLATFORM_LOGIN_REQUIRED');
        await page.waitForTimeout(300); continue;
      }
      loginVisibleAt = null;
      const matches = [...new Map(folderPages.flatMap(p => p.matches).map(f => [f.id, f])).values()];
      if (matches.length > 1) fail('COLLECTION_NAME_AMBIGUOUS');
      if (matches.length === 1) {
        targetId = matches[0].id;
        if (input.expected_folder && input.expected_folder !== targetId) fail('COLLECTION_IDENTITY_CHANGED');
        if (input.expected_account && account.verified && input.expected_account !== account.identity_hash) fail('COLLECTION_ACCOUNT_CHANGED');
        if (input.expected_account && !account.verified) { await page.waitForTimeout(300); continue; }
        if (input.action === 'probe') return {state: 'folder_found', account, folder: matches[0], navigation: navigation(page), queued: false};
        if (!clickedFolder) {
          const target = page.getByText(input.name, {exact: true});
          if (await target.count() === 1 && await target.isVisible()) { await target.click(); clickedFolder = true; }
        }
        if (itemPages.size) {
          const pages = [...itemPages.values()], last = pages.at(-1);
          if (!last.has_more) {
            if (process.env.ATLAS_COLLECTION_SAVE_SESSION === '1' && input.expected_account === account.identity_hash) {
              const temporary = session + '.' + process.pid + '.tmp';
              writeFileSync(temporary, JSON.stringify({cookies: await context.cookies(), origins: []}), {mode: 0o600});
              renameSync(temporary, session);
            }
            return {state: 'folder_read', account, folder: matches[0], items: [...new Map(pages.flatMap(p => p.items).map(w => [w.id, w])).values()],
              has_more: false, coverage: 'observed_folder_end', pages: pages.length, navigation: navigation(page), queued: false};
          }
          // ponytail: ten normal UI pages per check; stop explicitly if a larger folder needs a longer scan.
          if (itemPages.size >= 10) fail('COLLECTION_PAGE_LIMIT');
          if (Date.now() - scrolledAt > 2500 && last.items.length) {
            const id = last.items.at(-1).id;
            await scrollFolder(page, id);
            scrolledAt = Date.now();
          }
        }
      } else if (folderPages.length && folderPages.at(-1).has_more === false) {
        if (input.expected_account && !account.verified) { await page.waitForTimeout(300); continue; }
        if (input.expected_account && input.expected_account !== account.identity_hash) fail('COLLECTION_ACCOUNT_CHANGED');
        return {state: 'folder_missing', account, target_name: input.name, folder_list_read: true, queued: false};
      }
      if (!folderPages.length && !clickedFolderList && folderAttempts < 3 && Date.now() - folderAt > 4000) {
        const entry = page.getByRole('tab', {name: '收藏夹', exact: true});
        if (await entry.count() === 1 && await entry.isVisible()) {
          clickedFolderList = await entry.getAttribute('aria-selected') === 'true';
          if (!clickedFolderList) {
            const label = entry.getByText('收藏夹', {exact: true});
            await (await label.count() === 1 ? label : entry).click();
            folderAttempts++; folderAt = Date.now();
          }
        }
      }
      await page.waitForTimeout(300);
    }
    const controls = await page.locator('[role="tab"], [data-e2e*="tab"], a[href^="/user/self"]').evaluateAll(nodes => nodes
      .filter(n => n.getBoundingClientRect().width && /收藏/.test(n.textContent || ''))
      .map(n => ({text: (n.textContent || '').trim().slice(0, 30), role: n.getAttribute('role'), e2e: n.getAttribute('data-e2e'),
        selected: n.getAttribute('aria-selected'), href: n.tagName === 'A' ? new URL(n.href).pathname : null})).slice(0, 10));
    return {state: 'folder_read_not_verified', account, target_name: input.name, observed_paths: [...observed],
      observed_web_paths: [...webPaths], collection_controls: controls,
      clicked_folder_list: clickedFolderList, folder_click_attempts: folderAttempts,
      page_path: new URL(page.url()).pathname,
      owned_page_paths: context.pages().map(p => { try { return new URL(p.url()).pathname; } catch { return ''; } }), queued: false};
  } finally {
    clearTimeout(timer); await context.close().catch(() => {}); await browser.close().catch(() => {});
  }
}

module.exports = {folders, works, readFolder, loginRequired, errorDiagnostic, scrollFolder};
if (require.main === module) {
  let input = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', chunk => { input += chunk; if (input.length > 8192) process.exit(2); });
  process.stdin.on('end', async () => {
    const started = Date.now();
    try { process.stdout.write(JSON.stringify({ok: true, result: await readFolder(JSON.parse(input))})); }
    catch (error) { process.stdout.write(JSON.stringify({ok: false, code: error.code || 'COLLECTION_BROWSER_FAILED',
      ...(error.schema ? {schema: error.schema} : {}), diagnostic: errorDiagnostic(error, Date.now() - started), queued: false})); process.exitCode = 1; }
  });
}

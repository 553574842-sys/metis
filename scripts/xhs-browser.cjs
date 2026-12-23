// Locally implemented collector using the website's ordinary browser session.
// Mirrors douyin-browser.cjs: no signing, identity-pool or fingerprint-modification code.
// Note detail pages require an xsec_token issued by the site; tokens are only reused
// from the site's own list responses or from a user-supplied share link.
const {createRequire} = require('node:module');
const {existsSync, mkdirSync, readFileSync, writeFileSync, renameSync} = require('node:fs');
const {resolve, dirname} = require('node:path');

class CollectorError extends Error {
  constructor(code, retryable = false, retryAfter = 0) {super(code); Object.assign(this, {code, retryable, retryAfter});}
}
const fail = (code, retryable = false, delay = 0) => {throw new CollectorError(code, retryable, delay);};
const idPattern = /^[0-9a-f]{24}$/;
const cursorPattern = /^[\w=-]{1,200}$/;
const tokenPattern = /^[\w=-]{1,200}$/;
const platformHost = host => host === 'xiaohongshu.com' || host.endsWith('.xiaohongshu.com');
const actions = ['detail', 'list', 'collect', 'board', 'boards', 'status'];
function validateInput(input) {
  if (!input || !actions.includes(input.action)) fail('COLLECTOR_INPUT_INVALID');
  if (!['collect', 'boards', 'status'].includes(input.action) && !idPattern.test(input.id || '')) fail('COLLECTOR_INPUT_INVALID');
  if (input.cursor != null && input.cursor !== '' && !cursorPattern.test(input.cursor)) fail('COLLECTOR_CURSOR_INVALID');
  if (input.token != null && !tokenPattern.test(input.token)) fail('COLLECTOR_INPUT_INVALID');
  if (input.xsec_source != null && !/^\w{1,30}$/.test(input.xsec_source)) fail('COLLECTOR_INPUT_INVALID');
  if (!['msedge', 'chrome', 'chromium'].includes(input.channel)) fail('COLLECTOR_INPUT_INVALID');
  if (input.headless != null && typeof input.headless !== 'boolean') fail('COLLECTOR_INPUT_INVALID');
  if (!Number.isInteger(input.timeout) || input.timeout < 5 || input.timeout > 120) fail('COLLECTOR_INPUT_INVALID');
}
function httpsUrls(values) {
  // The hydration state carries http:// CDN URLs; upgrade the scheme for platform hosts only.
  const upgraded = values.filter(url => typeof url === 'string').map(url => {
    if (url.startsWith('https://')) return url;
    if (url.startsWith('http://')) {
      try {
        const host = new URL(url).hostname;
        if (host === 'xhscdn.com' || host.endsWith('.xhscdn.com') || host === 'xiaohongshu.com' || host.endsWith('.xiaohongshu.com')) return 'https://' + url.slice(7);
      } catch {}
    }
    return null;
  }).filter(Boolean);
  return [...new Set(upgraded)];
}
function imageUrls(image) {
  const infos = Array.isArray(image?.info_list) ? image.info_list : [];
  const ordered = [...infos.filter(info => info?.image_scene === 'WB_DFT'), ...infos.filter(info => info?.image_scene !== 'WB_DFT')];
  const candidates = ordered.map(info => info?.url);
  if (typeof image?.url_default === 'string') candidates.push(image.url_default);
  return httpsUrls(candidates);
}
function videoUrls(video) {
  const stream = video?.media?.stream || {};
  // Feed XHRs group streams as h264/h265/av1; hydration state uses EF4/EF5/EF6/EF7
  // codec-family keys. Prefer the H.264 family for downstream ffmpeg compatibility.
  const priority = ['h264', 'EF4', 'h265', 'EF5', 'av1', 'EF6', 'EF7'];
  const keys = [...priority.filter(key => Array.isArray(stream[key])),
    ...Object.keys(stream).filter(key => !priority.includes(key) && Array.isArray(stream[key]))];
  const entries = keys.flatMap(key => stream[key]);
  return httpsUrls(entries.flatMap(entry => [entry?.master_url, ...(Array.isArray(entry?.backup_urls) ? entry.backup_urls : [])]));
}
function normalizeDetail(payload, expectedId) {
  inspectEnvelope(payload);
  const items = payload.data?.items;
  if (!Array.isArray(items) || !items.length) fail('PLATFORM_SCHEMA_CHANGED');
  const item = items.find(entry => entry?.id === expectedId);
  if (!item) fail('PLATFORM_CONTENT_UNAVAILABLE');
  const card = item.note_card;
  if (!card || !['normal', 'video'].includes(card.type)) fail('PLATFORM_SCHEMA_CHANGED');
  const body = typeof card.desc === 'string' ? card.desc : '';
  const title = (typeof card.title === 'string' && card.title.trim()) || body.split('\n').find(line => line.trim()) || '小红书笔记 ' + expectedId;
  const images = (Array.isArray(card.image_list) ? card.image_list : []).map(imageUrls);
  if (images.length > 100) fail('PLATFORM_MEDIA_LIMIT');
  const isVideo = card.type === 'video';
  const media = isVideo ? [{asset_type: 'video', order: 0, urls: videoUrls(card.video)}]
    : images.map((candidates, order) => ({asset_type: 'image', order, urls: candidates}));
  const time = Number.isInteger(card.time) && card.time > 0 ? Math.floor(card.time / 1000) : null;
  return {
    platform_work_id: expectedId, title, body_text: body,
    hashtags: (Array.isArray(card.tag_list) ? card.tag_list : []).filter(tag => typeof tag?.name === 'string').map(tag => tag.name),
    published_at: time,
    author: {id: card.user?.user_id || '', name: card.user?.nickname || card.user?.nick_name || ''},
    content_type: isVideo ? 'video' : 'image', media,
  };
}
function inspectEnvelope(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) fail('PLATFORM_SCHEMA_CHANGED');
  if (payload.code === -100 || /登录已过期|未登录/.test(String(payload.msg || ''))) fail('PLATFORM_LOGIN_REQUIRED');
  if (payload.captcha || payload.verify_type || (payload.success === false && /验证|风控/.test(String(payload.msg || '')))) fail('PLATFORM_VERIFICATION_REQUIRED');
  if (payload.success === false || (payload.code != null && payload.code !== 0)) fail('PLATFORM_CONTENT_UNAVAILABLE');
}
// user_posted, note/collect/page and board/note all share this page shape.
function normalizeNotePage(payload, inputCursor, expectedCreator=null) {
  inspectEnvelope(payload);
  const data = payload.data;
  if (!data || !Array.isArray(data.notes) || typeof data.has_more !== 'boolean') fail('PLATFORM_SCHEMA_CHANGED');
  const cursor = data.has_more ? String(data.cursor ?? '') : null;
  if (data.has_more && (!cursor || !cursorPattern.test(cursor) || cursor === String(inputCursor))) fail('PLATFORM_CURSOR_STALLED');
  const works = data.notes.map(note => {
    if (!note || !idPattern.test(note.note_id || '')) fail('PLATFORM_SCHEMA_CHANGED');
    if (expectedCreator && note.user?.user_id && note.user.user_id !== expectedCreator) fail('ADAPTER_IDENTITY_INVALID');
    return {platform_work_id: note.note_id, content_type: note.type === 'video' ? 'video' : 'image',
      xsec_token: typeof note.xsec_token === 'string' && tokenPattern.test(note.xsec_token) ? note.xsec_token : null};
  });
  return {works, next_cursor: cursor,
    coverage_state: data.has_more ? 'more_available' : 'platform_returned_end_not_completeness_proof'};
}
function normalizePage(payload, inputCursor, expectedCreator) {
  return normalizeNotePage(payload, inputCursor, expectedCreator);
}
function normalizeBoards(payload) {
  inspectEnvelope(payload);
  const boards = payload.data?.boards;
  if (!Array.isArray(boards)) fail('PLATFORM_SCHEMA_CHANGED');
  return {boards: boards.map(board => {
    if (!board || !idPattern.test(board.id || '')) fail('PLATFORM_SCHEMA_CHANGED');
    return {board_id: board.id, name: typeof board.name === 'string' ? board.name : '',
      note_count: Number.isInteger(board.total) ? board.total : null};
  })};
}
function statusGuard(status, retryAfter) {
  const seconds = Number(retryAfter);
  const delay = Number.isFinite(seconds) ? seconds : Math.ceil((Date.parse(retryAfter) - Date.now()) / 1000);
  if (status === 429) fail('PLATFORM_RATE_LIMITED', true, Math.max(600, Number.isFinite(delay) ? delay : 0));
  if ([461, 471].includes(status)) fail('PLATFORM_VERIFICATION_REQUIRED');
  if ([401, 403].includes(status)) fail('PLATFORM_ACCESS_RESTRICTED');
  if (status === 404) fail('PLATFORM_CONTENT_UNAVAILABLE');
  if (status >= 500) fail('PLATFORM_TEMPORARY_ERROR', true);
  if (status >= 400) fail('PLATFORM_REQUEST_REJECTED');
}
function readTokens(path) {
  try {
    const value = JSON.parse(readFileSync(path, 'utf8'));
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch {return {};}
}
// The note detail page is server-side rendered; its data lives in the page's own
// hydration state rather than a feed XHR. Convert that state to the feed shape.
function extractDetailState(id) {
  const unwrap = value => value && typeof value === 'object' && ('_value' in value || '_rawValue' in value)
    ? unwrap(value._value ?? value._rawValue) : value;
  const state = window.__INITIAL_STATE__;
  const map = unwrap(state?.note?.noteDetailMap);
  const note = unwrap(unwrap(map?.[id])?.note);
  if (!note) return null;
  const field = key => unwrap(note[key]);
  const user = unwrap(note.user) || {};
  const imageList = (field('imageList') || []).map(image => {
    image = unwrap(image);
    return {url_default: unwrap(image?.urlDefault),
      info_list: (unwrap(image?.infoList) || []).map(info => ({url: unwrap(unwrap(info)?.url), image_scene: unwrap(unwrap(info)?.imageScene)}))};
  });
  const stream = unwrap(unwrap(unwrap(note.video)?.media)?.stream) || {};
  const mappedStream = {};
  for (const key of Object.keys(stream)) {
    mappedStream[key] = (unwrap(stream[key]) || []).map(entry => {
      entry = unwrap(entry);
      return {master_url: unwrap(entry?.masterUrl), backup_urls: (unwrap(entry?.backupUrls) || []).map(unwrap)};
    });
  }
  return {type: field('type'), title: field('title'), desc: field('desc'), time: field('time'),
    note_id: field('noteId'),
    user: {user_id: unwrap(user.userId), nickname: unwrap(user.nickname)},
    tag_list: (field('tagList') || []).map(tag => ({name: unwrap(unwrap(tag)?.name)})),
    image_list: imageList,
    video: {media: {stream: mappedStream}}};
}
// The board (专辑) page is server-side rendered too; its first notes page lives in boardFeedsMap.
function extractBoardState(boardId) {
  const unwrap = value => value && typeof value === 'object' && ('_value' in value || '_rawValue' in value)
    ? unwrap(value._value ?? value._rawValue) : value;
  const map = unwrap(window.__INITIAL_STATE__?.board?.boardFeedsMap);
  const entry = unwrap(map?.[boardId]);
  if (!entry) return null;
  const notes = unwrap(entry.notes);
  if (!Array.isArray(notes) || !notes.length) return null;
  const hasMore = unwrap(entry.hasMore);
  return {cursor: unwrap(entry.cursor) || '', has_more: hasMore === true || hasMore === 1,
    notes: notes.map(note => {
      note = unwrap(note);
      const user = unwrap(note?.user) || {};
      return {note_id: unwrap(note?.noteId) || unwrap(note?.id), type: unwrap(note?.type),
        xsec_token: unwrap(note?.xsecToken),
        user: {user_id: unwrap(user.userId) || unwrap(user.user_id) || ''}};
    })};
}
// The profile's first note page is server-side rendered into the hydration state;
// later pages arrive as user_posted XHRs triggered by ordinary scrolling.
function extractListState(creator) {
  const unwrap = value => value && typeof value === 'object' && ('_value' in value || '_rawValue' in value)
    ? unwrap(value._value ?? value._rawValue) : value;
  const user = unwrap(window.__INITIAL_STATE__?.user);
  if (!user) return null;
  const notes = unwrap(user.notes);
  const queries = unwrap(user.noteQueries);
  const page = Array.isArray(notes) ? unwrap(notes[0]) : null;
  const query = Array.isArray(queries) ? unwrap(queries[0]) : null;
  if (!Array.isArray(page) || !page.length || !query || typeof query.hasMore !== 'boolean') return null;
  if (query.userId && query.userId !== creator) return null;
  // The state array keeps growing as later pages load; keep only the first page.
  const size = Number.isInteger(query.num) && query.num > 0 && query.num <= 100 ? query.num : 30;
  const works = page.slice(0, size).map(item => {
    item = unwrap(item);
    const card = unwrap(item?.noteCard) || {};
    const author = unwrap(card.user) || {};
    return {platform_work_id: unwrap(item?.id) || unwrap(card.noteId),
      xsec_token: unwrap(item?.xsecToken) || unwrap(card.xsecToken),
      content_type: unwrap(card.type) === 'video' ? 'video' : 'image',
      author_id: unwrap(author.userId) || ''};
  });
  return {works, has_more: query.hasMore};
}
function writeTokens(path, tokens) {
  const entries = Object.entries(tokens).sort((a, b) => (b[1]?.ts || 0) - (a[1]?.ts || 0)).slice(0, 2000);
  mkdirSync(dirname(path), {recursive: true});
  const temporary = path + '.' + process.pid + '.tmp';
  writeFileSync(temporary, JSON.stringify(Object.fromEntries(entries)), {mode: 0o600});
  renameSync(temporary, path);
}

async function collect(input) {
  validateInput(input);
  let token = input.token || null;
  let source = input.xsec_source || null;
  if (input.action === 'detail' && input.token_file) {
    const cached = readTokens(input.token_file)[input.id];
    if (!token) token = cached?.token || null;
    if (!source) source = cached?.source || null;
  }
  if (input.action === 'detail' && !token) fail('XHS_NOTE_TOKEN_MISSING');
  source = source || 'pc_user';
  const root = resolve(__dirname, '..');
  const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
  // XHS risk-control rejects headless sessions (error 300012); headed is the default.
  const browser = await chromium.launch({headless: input.headless === true, ...(input.channel === 'chromium' ? {} : {channel: input.channel})});
  const startedAt = Date.now();
  const deadline = startedAt + input.timeout * 1000;
  const timer = setTimeout(() => browser.close().catch(() => {}), input.timeout * 1000 + 5000);
  let context;
  try {
    context = await browser.newContext({locale: 'zh-CN', timezoneId: 'Asia/Hong_Kong',
      ...(input.session && existsSync(input.session) ? {storageState: input.session} : {})});
    const page = await context.newPage();
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (platformHost(url.hostname) && /\/comment\/|\/danmaku\//.test(url.pathname)) return route.abort();
      return route.continue();
    });
    const records = new Map();
    const paths = {detail: '/api/sns/web/v1/feed', list: '/api/sns/web/v1/user_posted',
      collect: '/api/sns/web/v2/note/collect/page', board: '/api/sns/web/v1/board/note', boards: '/api/sns/web/v1/board/user'};
    let selfId = null;
    let userMe = null;
    let stopped;
    const tasks = new Set();
    page.on('response', response => {
      const url = new URL(response.url());
      if (!platformHost(url.hostname)) return;
      if (url.pathname === '/api/sns/web/v2/user/me') {
        const task = (async () => {
          try {
            const payload = JSON.parse(await response.text());
            const data = payload?.data;
            if (data && typeof data === 'object') {
              userMe = {guest: data.guest, user_id: typeof data.user_id === 'string' ? data.user_id : '',
                nickname: typeof data.nickname === 'string' ? data.nickname : (typeof data.name === 'string' ? data.name : '')};
            }
            if (data?.guest === false && idPattern.test(data.user_id || '')) selfId = data.user_id;
          } catch {}
        })();
        tasks.add(task);
        task.finally(() => tasks.delete(task));
        return;
      }
      if (url.pathname !== paths[input.action]) return;
      if (input.action === 'list' && url.searchParams.get('user_id') !== input.id) return;
      if (input.action === 'collect' && selfId && url.searchParams.get('user_id') !== selfId) return;
      if (input.action === 'board' && url.searchParams.get('board_id') !== input.id) return;
      const task = (async () => {
        statusGuard(response.status(), response.headers()['retry-after']);
        const text = await response.text();
        if (!text.trim()) fail('PLATFORM_EMPTY_RESPONSE');
        if (text.length > 8 * 1024 * 1024) fail('PLATFORM_RESPONSE_TOO_LARGE');
        let payload;
        try {payload = JSON.parse(text);} catch {fail('PLATFORM_RESPONSE_INVALID');}
        if (input.action === 'detail') {
          // The feed endpoint also serves unrelated notes; only keep ours.
          if (!payload?.data?.items?.some(entry => entry?.id === input.id)) return;
          records.set(input.id, normalizeDetail(payload, input.id));
        } else if (input.action === 'boards') {
          records.set('', normalizeBoards(payload));
        } else {
          const cursor = url.searchParams.get('cursor') || '';
          const expected = input.action === 'list' ? input.id : null;
          records.set(cursor, normalizeNotePage(payload, cursor, expected));
        }
      })().catch(error => {stopped = error instanceof CollectorError ? error : new CollectorError('PLATFORM_RESPONSE_INVALID');});
      tasks.add(task);
      task.finally(() => tasks.delete(task));
    });
    let response;
    const wait = {waitUntil: 'domcontentloaded', timeout: Math.min(30000, input.timeout * 1000)};
    if (input.action === 'status') {
      // Session check: only reads the site's own user/me response; never writes the session file.
      const res = await page.goto('https://www.xiaohongshu.com/explore', wait);
      if (res) statusGuard(res.status(), res.headers()['retry-after']);
      const until = Math.min(deadline, startedAt + 20000);
      let wall = false;
      let blocked = false;
      while (Date.now() < until) {
        if (userMe) break;
        blocked = page.url().includes('/website-login/error');
        if (blocked) break;
        if (Date.now() - startedAt > 2500 && await page.getByText(/扫码登录|手机号登录|新用户可直接登录/).first().isVisible().catch(() => false)) {
          wall = true;
          break;
        }
        await page.waitForTimeout(250);
      }
      if (userMe?.guest === false && idPattern.test(userMe.user_id)) {
        return {logged_in: true, checked: 'user_me', user_id: userMe.user_id, nickname: userMe.nickname.slice(0, 80)};
      }
      return {logged_in: false, checked: userMe ? 'guest' : blocked ? 'risk_control' : wall ? 'login_wall' : 'timeout',
        user_id: '', nickname: ''};
    }
    if (input.action === 'detail' || input.action === 'list') {
      const url = input.action === 'detail'
        ? 'https://www.xiaohongshu.com/explore/' + input.id + '?xsec_token=' + encodeURIComponent(token) + '&xsec_source=' + source
        : 'https://www.xiaohongshu.com/user/profile/' + input.id;
      response = await page.goto(url, wait);
    } else {
      // Favorites sources read the signed-in account's own data; its user id comes from the site's user/me response.
      await page.goto('https://www.xiaohongshu.com/explore', wait);
      while (!selfId && Date.now() < Math.min(deadline, startedAt + 20000)) {
        if (stopped) throw stopped;
        if (Date.now() - startedAt > 2500 && await page.getByText(/扫码登录|手机号登录|新用户可直接登录/).first().isVisible()) fail('PLATFORM_LOGIN_REQUIRED');
        await page.waitForTimeout(200);
      }
      if (!selfId) fail('PLATFORM_LOGIN_REQUIRED');
      const target = input.action === 'board'
        ? 'https://www.xiaohongshu.com/board/' + input.id + '?source=web_user_page'
        : 'https://www.xiaohongshu.com/user/profile/' + selfId + (input.action === 'boards' ? '?tab=fav' : '?tab=fav&subTab=note');
      response = await page.goto(target, wait);
    }
    if (response) statusGuard(response.status(), response.headers()['retry-after']);
    const desired = input.action === 'detail' ? input.id : String(input.cursor || '');
    let lastScroll = 0;
    let firstPageAt = 0;
    let lastStateCheck = 0;
    let lastBoardsClick = 0;
    let ssrPending = false;
    while (Date.now() < deadline) {
      if (input.action === 'detail' && !records.has(input.id) && Date.now() - lastStateCheck > 400) {
        lastStateCheck = Date.now();
        const card = await page.evaluate(extractDetailState, input.id).catch(() => null);
        if (card && (!card.note_id || card.note_id === input.id)) {
          records.set(input.id, normalizeDetail({success: true, code: 0, data: {items: [{id: input.id, note_card: card}]}}, input.id));
        }
      }
      if (input.action === 'list' && !records.has('') && Date.now() - lastStateCheck > 400) {
        lastStateCheck = Date.now();
        const statePage = await page.evaluate(extractListState, input.id).catch(() => null);
        if (statePage) {
          const works = statePage.works.map(work => {
            if (!idPattern.test(work.platform_work_id || '')) fail('PLATFORM_SCHEMA_CHANGED');
            if (work.author_id && work.author_id !== input.id) fail('ADAPTER_IDENTITY_INVALID');
            return {platform_work_id: work.platform_work_id, content_type: work.content_type,
              xsec_token: typeof work.xsec_token === 'string' && tokenPattern.test(work.xsec_token) ? work.xsec_token : null};
          });
          if (!statePage.has_more) {
            ssrPending = false;
            records.set('', {works, next_cursor: null, coverage_state: 'platform_returned_end_not_completeness_proof'});
          } else {
            // The next-page cursor is only knowable from the site's own next request.
            const xhrCursors = [...records.keys()].filter(key => key !== '');
            if (xhrCursors.length) {
              ssrPending = false;
              records.set('', {works, next_cursor: xhrCursors[0], coverage_state: 'more_available'});
            } else {
              ssrPending = true;
            }
          }
        }
      }
      if (input.action === 'board' && !records.has('') && Date.now() - lastStateCheck > 400) {
        lastStateCheck = Date.now();
        const statePage = await page.evaluate(extractBoardState, input.id).catch(() => null);
        if (statePage) {
          const works = statePage.notes.map(note => {
            if (!idPattern.test(note.note_id || '')) fail('PLATFORM_SCHEMA_CHANGED');
            return {platform_work_id: note.note_id, content_type: note.type === 'video' ? 'video' : 'image',
              xsec_token: typeof note.xsec_token === 'string' && tokenPattern.test(note.xsec_token) ? note.xsec_token : null};
          });
          if (!statePage.has_more) {
            records.set('', {works, next_cursor: null, coverage_state: 'platform_returned_end_not_completeness_proof'});
          } else {
            const xhrCursors = [...records.keys()].filter(key => key !== '');
            const cursor = cursorPattern.test(statePage.cursor) ? statePage.cursor : xhrCursors[0] || null;
            if (cursor) records.set('', {works, next_cursor: cursor, coverage_state: 'more_available'});
            else ssrPending = true;
          }
        }
      }
      // The albums tab is only fetched once the site's own tab is clicked.
      if (input.action === 'boards' && !records.has('') && Date.now() - lastBoardsClick > 1500) {
        lastBoardsClick = Date.now();
        const tab = page.getByText(/^专辑/).first();
        if (await tab.count().catch(() => 0)) await tab.click({force: true, timeout: 2000}).catch(() => {});
      }
      let matchKey = records.has(desired) ? desired : null;
      // The first favorites page arrives under whatever cursor the site chose; its own next_cursor carries on from there.
      if (matchKey === null && input.action === 'collect' && !input.cursor && records.size) matchKey = records.keys().next().value;
      if (matchKey !== null) {
        if (input.session) {
          mkdirSync(dirname(input.session), {recursive: true});
          const temporary = input.session + '.' + process.pid + '.tmp';
          writeFileSync(temporary, JSON.stringify({cookies: await context.cookies(), origins: []}), {mode: 0o600});
          renameSync(temporary, input.session);
        }
        const value = records.get(matchKey);
        if (['list', 'collect', 'board'].includes(input.action) && input.token_file) {
          const tokens = readTokens(input.token_file);
          for (const work of value.works) {
            if (work.xsec_token) tokens[work.platform_work_id] = {token: work.xsec_token, ts: Date.now(), source: 'pc_user'};
          }
          writeTokens(input.token_file, tokens);
        }
        if (input.action === 'boards') return value;
        return input.action === 'detail' ? {...value, original_url: page.url()} : value;
      }
      if (stopped) throw stopped;
      if (await page.getByText(/安全验证|拖动滑块|请完成.*验证/).first().isVisible()) fail('PLATFORM_VERIFICATION_REQUIRED');
      if (!records.size && Date.now() - startedAt > 2500
        && await page.getByText(/扫码登录|手机号登录|新用户可直接登录/).first().isVisible()) fail('PLATFORM_LOGIN_REQUIRED');
      if (['list', 'collect', 'board'].includes(input.action) && (records.size || ssrPending)) {
        if (!firstPageAt) firstPageAt = Date.now();
        if (records.has(desired)) continue;
        if (records.size) {
          const pages = [...records.values()];
          if (!pages.at(-1).next_cursor && !ssrPending) fail('PLATFORM_CURSOR_UNAVAILABLE');
          if (records.size > 100) fail('PLATFORM_PAGE_LIMIT');
        }
        if (Date.now() - firstPageAt > 3500 && Date.now() - lastScroll > 1800) {
          // Let the site's own normal scrolling issue the next page request.
          // Never replay signatures, invent a cursor, or call hidden RPC hooks.
          await page.evaluate(() => {
            const feed = document.querySelector('.feeds-page') || document.querySelector('#userPostedFeeds') || document.querySelector('.user-posted');
            (feed?.lastElementChild || document.body)?.scrollIntoView?.({block: 'end'});
          });
          await page.mouse.move(500, 500);
          await page.mouse.wheel(0, 2000);
          lastScroll = Date.now();
        }
      }
      await page.waitForTimeout(200);
    }
    fail('PLATFORM_BROWSER_TIMEOUT', true);
  } catch (error) {
    if (error instanceof CollectorError) throw error;
    process.stderr.write(String(error && error.message || error).slice(0, 500) + '\n');
    if (error.name === 'TimeoutError') fail('PLATFORM_BROWSER_TIMEOUT', true);
    fail('PLATFORM_BROWSER_FAILED', true);
  } finally {
    clearTimeout(timer);
    if (context) await context.close().catch(() => {});
    await browser.close().catch(() => {});
  }
}

module.exports = {CollectorError, normalizeDetail, normalizeNotePage, normalizePage, normalizeBoards, inspectEnvelope, statusGuard, validateInput, platformHost, readTokens, writeTokens, extractDetailState, extractListState, extractBoardState, collect};
if (require.main === module) {
  let text = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', chunk => {text += chunk; if (text.length > 8192) process.exit(2);});
  process.stdin.on('end', async () => {
    try {const result = await collect(JSON.parse(text)); process.stdout.write(JSON.stringify({ok: true, result}));}
    catch (error) {process.stdout.write(JSON.stringify({ok: false, error: {code: error.code || 'BROWSER_RUNTIME_MISSING', retryable: !!error.retryable, retry_after: error.retryAfter || 0}})); process.exitCode = 1;}
  });
}
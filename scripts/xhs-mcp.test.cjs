const {test} = require('node:test');
const assert = require('node:assert');
const {spawn} = require('node:child_process');
const {join} = require('node:path');
const {
  VERSION, PROTOCOL_VERSIONS, TOOL_DEFINITIONS, ToolError, toolError, apiError, extractSessionCookie,
  createMetisClient, createTools, createMessageHandler, summarizeWork, clampInteger, buildFilters,
} = require('./xhs-mcp.cjs');

const NOTE = 'a1b2c3d4e5f6a7b8c9d0e1f2';
const CREATOR = 'f1e2d3c4b5a6978879685746';
const WORK = '4f6a2c1e-1111-4222-8333-944455556666';
const FAV_URL = `https://www.xiaohongshu.com/user/profile/${CREATOR}?tab=fav`;

function fakeClient(resolver) {
  const calls = [];
  return {
    baseUrl: 'http://127.0.0.1:8000', calls,
    async api(path, options = {}) {calls.push({path, ...options}); return resolver(path, options);},
  };
}

function makeHandler(client) {
  return createMessageHandler({client, tools: createTools(client)});
}

async function callTool(handler, name, args = {}) {
  return handler({jsonrpc: '2.0', id: 7, method: 'tools/call', params: {name, arguments: args}});
}

function payloadOf(response) {
  assert.equal(response.result.isError, false);
  return JSON.parse(response.result.content[0].text);
}

function errorOf(response) {
  assert.equal(response.result.isError, true);
  return JSON.parse(response.result.content[0].text).error;
}

test('initialize negotiates protocol version and advertises tools', async () => {
  const handler = makeHandler(fakeClient(() => ({})));
  const reply = await handler({jsonrpc: '2.0', id: 1, method: 'initialize', params: {protocolVersion: '2025-06-18', capabilities: {}, clientInfo: {name: 'test'}}});
  assert.equal(reply.result.protocolVersion, '2025-06-18');
  assert.equal(reply.result.serverInfo.name, 'metis-xhs');
  assert.equal(reply.result.serverInfo.version, VERSION);
  assert.deepEqual(reply.result.capabilities.tools, {listChanged: false});
  assert.ok(PROTOCOL_VERSIONS.includes(reply.result.protocolVersion));
  const unknown = await handler({jsonrpc: '2.0', id: 2, method: 'initialize', params: {protocolVersion: '1999-01-01'}});
  assert.ok(PROTOCOL_VERSIONS.includes(unknown.result.protocolVersion));
  assert.notEqual(unknown.result.protocolVersion, '1999-01-01');
});

test('notifications get no response; ping and unknown methods behave per JSON-RPC', async () => {
  const handler = makeHandler(fakeClient(() => ({})));
  assert.equal(await handler({jsonrpc: '2.0', method: 'notifications/initialized'}), null);
  assert.equal(await handler({jsonrpc: '2.0', method: 'notifications/cancelled', params: {requestId: 1}}), null);
  assert.equal(await handler({jsonrpc: '1.0', id: 1, method: 'ping'}), null);
  assert.deepEqual((await handler({jsonrpc: '2.0', id: 3, method: 'ping'})).result, {});
  assert.equal((await handler({jsonrpc: '2.0', id: 4, method: 'nope'})).error.code, -32601);
});

test('tools/list exposes the seven documented tools with object schemas', async () => {
  const handler = makeHandler(fakeClient(() => ({})));
  const reply = await handler({jsonrpc: '2.0', id: 1, method: 'tools/list'});
  const names = reply.result.tools.map(tool => tool.name);
  assert.deepEqual(names, ['xhs_login_status', 'xhs_list_boards', 'xhs_scan_creator', 'xhs_capture_link',
    'xhs_get_detail', 'xhs_search_knowledge', 'xhs_ask']);
  for (const tool of reply.result.tools) {
    assert.equal(tool.inputSchema.type, 'object');
    assert.equal(typeof tool.description, 'string');
    assert.ok(tool.description.length > 10);
  }
  const byName = Object.fromEntries(reply.result.tools.map(tool => [tool.name, tool]));
  assert.deepEqual(byName.xhs_scan_creator.inputSchema.required, ['url']);
  assert.deepEqual(byName.xhs_capture_link.inputSchema.required, ['link']);
  assert.deepEqual(byName.xhs_get_detail.inputSchema.required, ['ref']);
  assert.deepEqual(byName.xhs_search_knowledge.inputSchema.required, ['query']);
  assert.deepEqual(byName.xhs_ask.inputSchema.required, ['question']);
  assert.equal(TOOL_DEFINITIONS.length, 7);
});

test('unknown tool returns JSON-RPC error', async () => {
  const handler = makeHandler(fakeClient(() => ({})));
  const reply = await callTool(handler, 'xhs_missing');
  assert.equal(reply.error.code, -32602);
});

test('xhs_login_status maps verified, unverified and missing session states', async () => {
  const loggedIn = fakeClient(() => ({logged_in: true, verified: true, session_exists: true,
    session_saved_at: '2026-12-23T10:00:00+00:00', checked: 'user_me', user_id: CREATOR, nickname: '学不完了'}));
  const output = payloadOf(await callTool(makeHandler(loggedIn), 'xhs_login_status', {}));
  assert.deepEqual(output, {logged_in: true, verified: true, session_exists: true, session_saved_at: '2026-12-23T10:00:00+00:00',
    checked: 'user_me', user_id: CREATOR, nickname: '学不完了'});
  assert.equal(loggedIn.calls[0].path, '/xhs/session');
  assert.deepEqual(loggedIn.calls[0].query, {verify: 'true'});

  const unverified = fakeClient(() => ({logged_in: false, verified: true, session_exists: true, session_saved_at: null, checked: 'login_wall'}));
  const expired = payloadOf(await callTool(makeHandler(unverified), 'xhs_login_status', {}));
  assert.equal(expired.logged_in, false);
  assert.match(expired.hint, /xhs-login\.cjs/);

  const missing = fakeClient(() => ({logged_in: false, verified: false, session_exists: false, session_saved_at: null, checked: 'session_file_missing'}));
  const none = payloadOf(await callTool(makeHandler(missing), 'xhs_login_status', {verify: false}));
  assert.equal(none.logged_in, false);
  assert.equal(none.verified, false);
  assert.match(none.hint, /xhs-login\.cjs/);
  assert.deepEqual(missing.calls[0].query, {verify: 'false'});

  const quick = fakeClient(() => ({logged_in: false, verified: false, session_exists: true, session_saved_at: 'x', checked: 'session_file_present'}));
  const present = payloadOf(await callTool(makeHandler(quick), 'xhs_login_status', {verify: false}));
  assert.equal(present.logged_in, null);
  assert.equal(present.verified, false);
  assert.match(present.hint, /verify=true/);
});

test('xhs_list_boards adds ready-to-use album links', async () => {
  const client = fakeClient(() => ({items: [{board_id: NOTE, name: '巴黎机位', note_count: 5}]}));
  const output = payloadOf(await callTool(makeHandler(client), 'xhs_list_boards', {}));
  assert.deepEqual(output.boards, [{board_id: NOTE, name: '巴黎机位', note_count: 5, url: `https://www.xiaohongshu.com/board/${NOTE}`}]);
  assert.equal(client.calls[0].path, '/xhs/boards');
  const empty = payloadOf(await callTool(makeHandler(fakeClient(() => ({items: []}))), 'xhs_list_boards', {}));
  assert.deepEqual(empty.boards, []);
  assert.match(empty.hint, /tab=fav/);
});

test('xhs_scan_creator adds a new favorites source and waits for its scan', async () => {
  const scans = [];
  const client = fakeClient((path, options) => {
    if (path === '/creators' && options.method === 'POST') return {added: true, creator: {id: 'c1', display_name: '我的小红书收藏', platform: 'xiaohongshu', platform_creator_id: 'favorites', tracking_state: 'tracking', history_scan_state: 'pending', access_state: 'not_tested', profile_url: FAV_URL}};
    if (path === '/creators/c1/scans') return {items: [scans[0] || {id: 's1', scan_type: 'history', status: 'running', discovered_count: 0, known_count: 0, coverage_state: 'not_proven', error: null, started_at: 't0', finished_at: null}]};
    if (path === '/creators/c1') return {id: 'c1', display_name: '我的小红书收藏', platform: 'xiaohongshu', platform_creator_id: 'favorites', tracking_state: 'tracking', history_scan_state: 'completed', access_state: 'available', profile_url: FAV_URL};
    throw new Error('unexpected ' + path);
  });
  const output = payloadOf(await callTool(makeHandler(client), 'xhs_scan_creator', {url: FAV_URL, wait_seconds: 0}));
  assert.equal(output.added, true);
  assert.equal(output.action, 'added');
  assert.equal(output.creator.id, 'c1');
  assert.equal(output.creator.source, 'favorites');
  assert.equal(output.scan.status, 'running');
  assert.equal(output.scan_completed, false);
  assert.match(output.note, /后台进行/);
  const first = client.calls[0];
  assert.equal(first.path, '/creators');
  assert.deepEqual(first.body, {profile_url: FAV_URL, display_name: ''});
  assert.ok(!client.calls.some(call => call.path.endsWith('/scan')));

  const completed = fakeClient((path) => {
    if (path === '/creators') return {added: true, creator: {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'pending'}};
    if (path === '/creators/c1/scans') return {items: [{id: 's1', scan_type: 'history', status: 'completed', discovered_count: 2, known_count: 0, coverage_state: 'platform_returned_end_not_completeness_proof', error: null}]};
    return {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'completed', access_state: 'available'};
  });
  const done = payloadOf(await callTool(makeHandler(completed), 'xhs_scan_creator', {url: FAV_URL, wait_seconds: 0}));
  assert.equal(done.scan_completed, true);
  assert.match(done.note, /新发现 2 条/);
});

test('xhs_scan_creator resumes stopped creators and rescans tracking ones', async () => {
  const resumed = fakeClient((path, options) => {
    if (path === '/creators' && options.method === 'POST') return {added: false, creator: {id: 'c1', display_name: 'x', tracking_state: 'stopped', history_scan_state: 'completed'}};
    if (path === '/creators/c1/resume') return {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'completed'};
    if (path === '/creators/c1/scans') return {items: [{id: 's2', scan_type: 'incremental', status: 'queued', discovered_count: 0, known_count: 1, coverage_state: 'not_proven', error: null}]};
    if (path === '/creators/c1') return {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'completed', access_state: 'available'};
    throw new Error('unexpected ' + path);
  });
  const first = payloadOf(await callTool(makeHandler(resumed), 'xhs_scan_creator', {url: FAV_URL, wait_seconds: 0}));
  assert.equal(first.action, 'resumed');
  assert.equal(first.added, false);
  assert.ok(resumed.calls.some(call => call.path === '/creators/c1/resume' && call.method === 'POST'));
  assert.ok(!resumed.calls.some(call => call.path.endsWith('/scan')));

  let rescanScans = 0;
  const rescanned = fakeClient((path, options) => {
    if (path === '/creators' && options.method === 'POST') return {added: false, creator: {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'completed'}};
    if (path === '/creators/c1/scans') {
      rescanScans += 1;
      return {items: [rescanScans === 1
        ? {id: 'sOld', scan_type: 'history', status: 'completed', discovered_count: 1, known_count: 1, coverage_state: 'end', error: null}
        : {id: 's3', scan_type: 'incremental', status: 'running', discovered_count: 0, known_count: 3, coverage_state: 'not_proven', error: null}]};
    }
    if (path === '/creators/c1/scan') return {id: 's3'};
    if (path === '/creators/c1') return {id: 'c1', display_name: 'x', tracking_state: 'tracking', history_scan_state: 'completed', access_state: 'available'};
    throw new Error('unexpected ' + path);
  });
  const second = payloadOf(await callTool(makeHandler(rescanned), 'xhs_scan_creator', {url: `https://www.xiaohongshu.com/board/${NOTE}`, display_name: '巴黎机位', wait_seconds: 0}));
  assert.equal(second.action, 'rescan');
  assert.ok(rescanned.calls.some(call => call.path === '/creators/c1/scan' && call.method === 'POST' && call.query.scan_type === 'incremental'));
  assert.deepEqual(rescanned.calls[0].body, {profile_url: `https://www.xiaohongshu.com/board/${NOTE}`, display_name: '巴黎机位'});
});

test('xhs_scan_creator requires a url', async () => {
  const reply = await callTool(makeHandler(fakeClient(() => ({}))), 'xhs_scan_creator', {});
  assert.equal(errorOf(reply).code, 'INVALID_INPUT');
});

test('xhs_capture_link summarizes completed work and surfaces job failures', async () => {
  const detail = {
    id: WORK, title: '巴黎机位分享', content_type: 'image', processing_state: 'completed', platform: 'xiaohongshu',
    creator: '链接采集 · 小红书', original_url: 'https://www.xiaohongshu.com/explore/' + NOTE, published_at: '2026-12-01T00:00:00',
    body_text: '正文内容', hashtags: ['巴黎', '机位'],
    analysis: {provider: 'mock', output: {summary_zh: '总结了机位', creator_thoughts: ['观点A'], expression_style: [], action_steps: ['步骤1'], limitations: []}},
    knowledge_items: [{id: 'k1', work_id: WORK, title: '机位要点', content_zh: '中文', content_original: '原文', claim_kind: 'source_claim', item_type: 'opinion', tokens: 'secret'}],
    assets: [{id: 'a1', asset_type: 'image', source_order: 0, url: '/api/v1/assets/a1'}],
    jobs: [{job_type: 'capture', state: 'completed', last_error_code: null, last_error_message: null}],
  };
  const client = fakeClient((path, options) => {
    if (path === '/works/capture-link' && options.method === 'POST') return {work_id: WORK, job_id: 'j1', existing: false, processing_state: 'pending_capture'};
    if (path === `/works/${WORK}`) return detail;
    throw new Error('unexpected ' + path);
  });
  const output = payloadOf(await callTool(makeHandler(client), 'xhs_capture_link', {link: 'https://www.xiaohongshu.com/explore/' + NOTE + '?xsec_token=AB', wait_seconds: 0}));
  assert.equal(output.existing, false);
  assert.equal(output.work_id, WORK);
  assert.equal(output.title, '巴黎机位分享');
  assert.equal(output.analysis.summary_zh, '总结了机位');
  assert.deepEqual(output.knowledge_items, [{knowledge_item_id: 'k1', title: '机位要点', content_zh: '中文', content_original: '原文', claim_kind: 'source_claim', item_type: 'opinion'}]);
  assert.deepEqual(output.assets, [{asset_type: 'image', order: 0, url: 'http://127.0.0.1:8000/api/v1/assets/a1'}]);
  assert.equal(output.errors, undefined);
  assert.equal(output.note, undefined);
  assert.deepEqual(client.calls[0].body, {share_text: 'https://www.xiaohongshu.com/explore/' + NOTE + '?xsec_token=AB'});

  const failed = fakeClient((path, options) => {
    if (path === '/works/capture-link') return {work_id: WORK, existing: false};
    return {...detail, processing_state: 'failed_retryable', analysis: null, knowledge_items: [], assets: [],
      jobs: [{job_type: 'capture', state: 'blocked', last_error_code: 'PLATFORM_LOGIN_REQUIRED', last_error_message: '需要登录'}]};
  });
  const failure = payloadOf(await callTool(makeHandler(failed), 'xhs_capture_link', {link: 'xhslink.com/a/b', wait_seconds: 0}));
  assert.equal(failure.processing_state, 'failed_retryable');
  assert.deepEqual(failure.errors, [{job_type: 'capture', state: 'blocked', error_code: 'PLATFORM_LOGIN_REQUIRED', error_message: '需要登录'}]);
  assert.equal(failed.calls[0].body.share_text, 'https://xhslink.com/a/b');
});

test('xhs_get_detail handles Metis work ids and live Xiaohongshu references', async () => {
  const work = {
    id: WORK, title: '已入库作品', content_type: 'video', processing_state: 'completed', platform: 'xiaohongshu', creator: '收藏专辑',
    original_url: 'u', published_at: null, body_text: '', hashtags: [], analysis: null, knowledge_items: [], assets: [], jobs: [],
  };
  const client = fakeClient((path, options) => {
    if (path === `/works/${WORK}`) return work;
    if (path === '/xhs/note') return {platform: 'xiaohongshu', platform_work_id: NOTE, title: '实时标题', body_text: '实时正文',
      hashtags: ['话题'], content_type: 'image', published_at: '2026-12-01T00:00:00', original_url: 'https://www.xiaohongshu.com/explore/' + NOTE,
      author: {id: CREATOR, name: '作者'}, media: [{asset_type: 'image', order: 0, urls: ['https://sns-img.xhscdn.com/1.jpg']}]};
    throw new Error('unexpected ' + path);
  });
  const handler = makeHandler(client);
  const stored = payloadOf(await callTool(handler, 'xhs_get_detail', {ref: WORK}));
  assert.equal(stored.source, 'metis');
  assert.equal(stored.work_id, WORK);
  assert.equal(stored.title, '已入库作品');

  const live = payloadOf(await callTool(handler, 'xhs_get_detail', {ref: NOTE}));
  assert.equal(live.source, 'xiaohongshu');
  assert.equal(live.title, '实时标题');
  assert.equal(live.author.name, '作者');
  assert.deepEqual(live.media, [{asset_type: 'image', order: 0, urls: ['https://sns-img.xhscdn.com/1.jpg']}]);
  assert.deepEqual(client.calls.at(-1).query, {ref: NOTE});

  await callTool(handler, 'xhs_get_detail', {ref: 'https://www.xiaohongshu.com/explore/' + NOTE + '?xsec_token=AB'});
  assert.deepEqual(client.calls.at(-1).query, {ref: 'https://www.xiaohongshu.com/explore/' + NOTE + '?xsec_token=AB'});
  await callTool(handler, 'xhs_get_detail', {ref: 'xhslink.com/a/xyz'});
  assert.deepEqual(client.calls.at(-1).query, {ref: 'https://xhslink.com/a/xyz'});

  const invalid = await callTool(handler, 'xhs_get_detail', {ref: 'not-a-note'});
  assert.equal(errorOf(invalid).code, 'INVALID_INPUT');
});

test('xhs_search_knowledge passes filters and trims evidence fields', async () => {
  const client = fakeClient(() => ({total: 1, mode: 'hybrid', items: [{
    knowledge_item_id: 'k1', work_id: WORK, creator_id: 'c1', title: '标题', summary: '摘要', evidence_excerpt: '原文',
    creator: '收藏专辑', platform: 'xiaohongshu', source_url: 'u', claim_kind: 'source_claim', item_type: 'opinion',
    tags: [{id: 'ai', label: 'AI知识'}], relevance: 0.9, learned_at: 't', image_asset_id: 'a1', tokens: 'secret', analysis_id: 'x',
  }]}));
  const output = payloadOf(await callTool(makeHandler(client), 'xhs_search_knowledge', {
    query: '机位', limit: 5, platform: 'xiaohongshu', creator_id: 'c1', tag: 'ai', sort: 'newest',
  }));
  assert.equal(output.total, 1);
  assert.equal(output.mode, 'hybrid');
  assert.equal(output.items.length, 1);
  assert.equal(output.items[0].tokens, undefined);
  assert.equal(output.items[0].analysis_id, undefined);
  assert.equal(output.items[0].creator_id, undefined);
  assert.equal(output.items[0].image_asset_id, 'a1');
  assert.deepEqual(client.calls[0].query, {q: '机位', limit: '5', sort: 'newest', platform: 'xiaohongshu', creator_id: 'c1', tag: 'ai'});
  const reply = await callTool(makeHandler(client), 'xhs_search_knowledge', {});
  assert.equal(errorOf(reply).code, 'INVALID_INPUT');
});

test('xhs_ask posts a question with filters and returns citations', async () => {
  const client = fakeClient(() => ({answer_zh: '回答', status: 'mock', limitations: ['限制'], citations: [{
    knowledge_item_id: 'k1', work_id: WORK, title: '标题', summary: '摘要', evidence_excerpt: '原文', creator: '收藏专辑',
    platform: 'xiaohongshu', source_url: 'u', claim_kind: 'source_claim', item_type: 'opinion', tags: [], relevance: 1, learned_at: 't',
    tokens: 'secret',
  }]}));
  const output = payloadOf(await callTool(makeHandler(client), 'xhs_ask', {question: '怎么拍？', platform: 'xiaohongshu', creator_id: 'c1', tag: 'AI知识'}));
  assert.equal(output.answer_zh, '回答');
  assert.equal(output.citations.length, 1);
  assert.equal(output.citations[0].tokens, undefined);
  assert.equal(client.calls[0].path, '/knowledge/ask');
  assert.equal(client.calls[0].method, 'POST');
  assert.deepEqual(client.calls[0].body, {question: '怎么拍？', filters: {platforms: ['xiaohongshu'], creator_ids: ['c1'], tags: ['AI知识']}});
  assert.deepEqual(buildFilters({}), {});
});

test('tool execution errors become isError results with code and hint', async () => {
  const client = {baseUrl: 'http://127.0.0.1:8000', async api() {
    throw toolError('PLATFORM_LOGIN_REQUIRED', '需要登录', '请运行 node scripts/xhs-login.cjs chrome');
  }};
  const reply = await callTool(makeHandler(client), 'xhs_list_boards', {});
  assert.equal(reply.result.isError, true);
  assert.deepEqual(JSON.parse(reply.result.content[0].text), {error: {code: 'PLATFORM_LOGIN_REQUIRED', message: '需要登录', retryable: false, hint: '请运行 node scripts/xhs-login.cjs chrome'}});

  const crashing = {baseUrl: '', async api() {throw new TypeError('boom');}};
  const crashed = await callTool(makeHandler(crashing), 'xhs_list_boards', {});
  assert.equal(crashed.result.isError, true);
  assert.equal(JSON.parse(crashed.result.content[0].text).error.code, 'TOOL_ERROR');
});

test('apiError maps backend error codes to hints', () => {
  const error = apiError(409, {error: {code: 'ACCESS_NOT_CONFIGURED', message: '小红书本机采集尚未启用。', retryable: false}});
  assert.ok(error instanceof ToolError);
  assert.equal(error.code, 'ACCESS_NOT_CONFIGURED');
  assert.match(error.hint, /ADAPTER_XHS_MODE=browser/);
  assert.equal(apiError(500, {}).code, 'HTTP_500');
  assert.equal(apiError(429, {error: {code: 'PLATFORM_RATE_LIMITED', message: '限流', retryable: true}}).retryable, true);
});

test('extractSessionCookie supports header arrays and joined strings', () => {
  const headers = new Headers();
  headers.append('set-cookie', 'atlas_session=sess123; HttpOnly; Max-Age=43200; Path=/; SameSite=strict');
  headers.append('set-cookie', 'atlas_csrf=csrf456; Path=/; SameSite=strict');
  assert.equal(extractSessionCookie({headers}), 'atlas_session=sess123');
  const joined = {headers: {get: name => name === 'set-cookie' ? 'atlas_session=abc; Path=/, atlas_csrf=def; Path=/' : null}};
  assert.equal(extractSessionCookie(joined), 'atlas_session=abc');
  assert.equal(extractSessionCookie({headers: {get: () => 'other=1'}}), null);
});

test('createMetisClient logs in locally, sends cookies and CSRF only on writes', async () => {
  const requests = [];
  let logins = 0;
  const fetchImpl = async (url, init) => {
    requests.push({url, init});
    if (url.endsWith('/api/v1/auth/local')) {
      logins += 1;
      const headers = new Headers();
      headers.append('set-cookie', `atlas_session=sess${logins}; Path=/; HttpOnly`);
      headers.append('set-cookie', 'atlas_csrf=csrf; Path=/');
      return new Response(JSON.stringify({name: 'local', csrf_token: `csrf${logins}`}), {status: 200, headers});
    }
    if (url.endsWith('/api/v1/xhs/boards')) return new Response(JSON.stringify({items: []}), {status: 200, headers: {'content-type': 'application/json'}});
    if (url.endsWith('/api/v1/creators')) return new Response(JSON.stringify({creator: {}, added: true}), {status: 200});
    throw new Error('unexpected ' + url);
  };
  const client = createMetisClient({baseUrl: 'http://127.0.0.1:8000/', fetchImpl});
  assert.deepEqual(await client.api('/xhs/boards'), {items: []});
  assert.equal(requests[0].url, 'http://127.0.0.1:8000/api/v1/auth/local');
  assert.equal(requests[0].init.method, 'POST');
  const getRequest = requests[1];
  assert.equal(getRequest.init.headers.Cookie, 'atlas_session=sess1');
  assert.equal(getRequest.init.headers.Authorization, undefined);
  assert.equal(getRequest.init.headers['X-CSRF-Token'], undefined);
  await client.api('/creators', {method: 'POST', body: {profile_url: 'u', display_name: ''}});
  const postRequest = requests[2];
  assert.equal(postRequest.init.headers.Cookie, 'atlas_session=sess1');
  assert.equal(postRequest.init.headers['X-CSRF-Token'], 'csrf1');
  assert.equal(postRequest.init.headers['Content-Type'], 'application/json');
  assert.equal(postRequest.init.headers.Origin, undefined);
  assert.equal(postRequest.init.body, JSON.stringify({profile_url: 'u', display_name: ''}));
});

test('createMetisClient re-authenticates once on 401 and falls back to password login', async () => {
  const requests = [];
  let boardsCalls = 0;
  const fetchImpl = async (url, init) => {
    requests.push({url, init});
    if (url.endsWith('/auth/local')) {
      const headers = new Headers();
      headers.append('set-cookie', 'atlas_session=local1; Path=/');
      return new Response(JSON.stringify({name: 'local', csrf_token: 'c1'}), {status: 200, headers});
    }
    if (url.endsWith('/auth/login')) {
      assert.equal(JSON.parse(init.body).password, 'pw');
      const headers = new Headers();
      headers.append('set-cookie', 'atlas_session=admin1; Path=/');
      return new Response(JSON.stringify({name: 'admin', csrf_token: 'c2'}), {status: 200, headers});
    }
    if (url.endsWith('/xhs/boards')) {
      boardsCalls += 1;
      if (boardsCalls === 1) return new Response(JSON.stringify({error: {code: 'HTTP_401', message: '请登录'}}), {status: 401});
      return new Response(JSON.stringify({items: []}), {status: 200});
    }
    throw new Error('unexpected ' + url);
  };
  const client = createMetisClient({fetchImpl});
  assert.deepEqual(await client.api('/xhs/boards'), {items: []});
  assert.equal(requests.filter(request => request.url.endsWith('/auth/local')).length, 2);
  assert.equal(requests.at(-1).init.headers.Cookie, 'atlas_session=local1');

  const passwordRequests = [];
  const passwordFetch = async (url, init) => {
    passwordRequests.push({url, init});
    if (url.endsWith('/auth/local')) return new Response(JSON.stringify({error: {code: 'HTTP_403', message: '本机免密入口仅限直接在本机访问'}}), {status: 403});
    if (url.endsWith('/auth/login')) {
      const headers = new Headers();
      headers.append('set-cookie', 'atlas_session=admin9; Path=/');
      return new Response(JSON.stringify({csrf_token: 'c9'}), {status: 200, headers});
    }
    if (url.endsWith('/xhs/boards')) return new Response(JSON.stringify({items: []}), {status: 200});
    throw new Error('unexpected ' + url);
  };
  const withPassword = createMetisClient({password: 'pw', fetchImpl: passwordFetch});
  assert.deepEqual(await withPassword.api('/xhs/boards'), {items: []});
  assert.deepEqual(passwordRequests.map(request => new URL(request.url).pathname), ['/api/v1/auth/local', '/api/v1/auth/login', '/api/v1/xhs/boards']);

  const rejected = createMetisClient({password: '', fetchImpl: async () => new Response(JSON.stringify({error: {code: 'HTTP_403', message: '本机免密入口仅限直接在本机访问'}}), {status: 403})});
  await assert.rejects(() => rejected.api('/xhs/boards'), error => error instanceof ToolError && error.code === 'METIS_AUTH_FAILED' && /METIS_PASSWORD/.test(error.hint));
});

test('createMetisClient maps network failures and request errors', async () => {
  const offline = createMetisClient({fetchImpl: async () => {throw new TypeError('fetch failed');}});
  await assert.rejects(() => offline.api('/xhs/boards'), error => error.code === 'METIS_UNREACHABLE' && /scripts\/start\.ps1/.test(error.hint));
  const fetchImpl = async url => {
    if (url.endsWith('/auth/local')) {
      const headers = new Headers();
      headers.append('set-cookie', 'atlas_session=s; Path=/');
      return new Response(JSON.stringify({csrf_token: 'c'}), {status: 200, headers});
    }
    return new Response(JSON.stringify({error: {code: 'PLATFORM_LOGIN_REQUIRED', message: '读取小红书作品需要登录项目独立的小红书会话，请运行 scripts/xhs-login.cjs。', retryable: true}}), {status: 409});
  };
  const client = createMetisClient({fetchImpl});
  await assert.rejects(() => client.api('/xhs/session'), error => error.code === 'PLATFORM_LOGIN_REQUIRED' && /xhs-login\.cjs/.test(error.hint) && error.retryable === true);
});

test('clampInteger and summarizeWork tolerate loose input', () => {
  assert.equal(clampInteger(undefined, 20, 0, 120), 20);
  assert.equal(clampInteger('30', 20, 0, 120), 30);
  assert.equal(clampInteger(999, 20, 0, 120), 120);
  assert.equal(clampInteger(-5, 20, 0, 120), 0);
  assert.equal(clampInteger('abc', 20, 0, 120), 20);
  const summary = summarizeWork({id: WORK, title: 't', content_type: 'image', processing_state: 'pending_capture', platform: 'xiaohongshu',
    original_url: '', body_text: 'x'.repeat(5000), hashtags: null, jobs: null, assets: null, knowledge_items: null, analysis: null}, 'http://127.0.0.1:8000');
  assert.equal(summary.body_text.length, 4001);
  assert.deepEqual(summary.hashtags, []);
  assert.deepEqual(summary.knowledge_items, []);
  assert.equal(summary.analysis, null);
});

test('stdio server answers initialize and tools/list without touching the network', async () => {
  const child = spawn(process.execPath, [join(__dirname, 'xhs-mcp.cjs')], {stdio: ['pipe', 'pipe', 'pipe'], env: {...process.env, METIS_URL: 'http://127.0.0.1:1'}});
  let stdout = '';
  let stderr = '';
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', chunk => {stdout += chunk;});
  child.stderr.on('data', chunk => {stderr += chunk;});
  const lines = () => stdout.split('\n').filter(Boolean).map(line => JSON.parse(line));
  const waitFor = async predicate => {
    for (let i = 0; i < 100; i += 1) {
      if (predicate()) return;
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    throw new Error('timeout waiting for stdio response; stderr=' + stderr);
  };
  child.stdin.write(JSON.stringify({jsonrpc: '2.0', id: 1, method: 'initialize', params: {protocolVersion: '2025-06-18', capabilities: {}, clientInfo: {name: 'test', version: '1'}}}) + '\n');
  child.stdin.write(JSON.stringify({jsonrpc: '2.0', method: 'notifications/initialized'}) + '\n');
  child.stdin.write(JSON.stringify({jsonrpc: '2.0', id: 2, method: 'tools/list'}) + '\n');
  await waitFor(() => lines().length >= 2);
  const messages = lines();
  assert.equal(messages[0].id, 1);
  assert.equal(messages[0].result.protocolVersion, '2025-06-18');
  assert.equal(messages[1].id, 2);
  assert.equal(messages[1].result.tools.length, 7);
  assert.equal(messages[1].result.tools[0].name, 'xhs_login_status');
  child.stdin.end();
  const code = await new Promise(resolve => child.on('exit', resolve));
  assert.equal(code, 0);
});
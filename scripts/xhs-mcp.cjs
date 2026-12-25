#!/usr/bin/env node
'use strict';
// Metis Xiaohongshu MCP server (stdio, JSON-RPC 2.0, zero npm dependencies).
// Bridges AI agents (Claude Code / Codex / Cursor / ...) to a locally running
// Metis service: collectors, favorites capture and knowledge retrieval are
// exposed as MCP tools. Browser work still runs inside Metis (headed browser
// with the project-owned login session); this process only talks to the
// local HTTP API and never prints credentials.
const path = require('node:path');

const VERSION = '1.0.0';
const ROOT = path.resolve(__dirname, '..');
const PROTOCOL_VERSIONS = ['2025-06-18', '2025-03-26', '2024-11-05'];
const DEFAULT_PROTOCOL_VERSION = '2025-03-26';
const REQUEST_TIMEOUT_MS = 200000;
const ACTIVE_SCAN_STATES = new Set(['queued', 'running', 'waiting']);
const ACTIVE_WORK_STATES = new Set(['pending_capture', 'capturing', 'pending_analysis', 'analyzing']);
const WORK_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const NOTE_ID = /^[0-9a-f]{24}$/;
const NOTE_URL = /https?:\/\/(?:www\.)?(?:xiaohongshu\.com|xhslink\.com)\//;
const BARE_HOST = /^(?:www\.)?(?:xiaohongshu\.com|xhslink\.com)\//;

const HINTS = {
  ACCESS_NOT_CONFIGURED: '请在项目 .env.local 设置 ADAPTER_XHS_MODE=browser 与 PLATFORM_REQUESTS_ENABLED=true 后重启 Metis。',
  PLATFORM_LOGIN_REQUIRED: '请在本机运行 node scripts/xhs-login.cjs chrome（或 msedge）完成小红书登录（会打开浏览器窗口）；登录后再重试。',
  XHS_NOTE_TOKEN_MISSING: '请粘贴完整的小红书分享链接（含 xsec_token），或先采集对应创作者/收藏夹后再用笔记 ID。',
  BROWSER_RUNTIME_MISSING: '请确认已安装 Node.js 与 Chrome/Edge，并在 frontend 目录执行过 npm install（提供 Playwright 依赖）。',
  PLATFORM_VERIFICATION_REQUIRED: '平台要求人工安全验证：请在弹出的浏览器窗口中完成验证后重试。',
  PLATFORM_BROWSER_BUSY: '本机采集浏览器正忙，请等待几秒后重试。',
  PLATFORM_BROWSER_TIMEOUT: '浏览器采集超时，可稍后重试。',
  PLATFORM_RATE_LIMITED: '平台限流，请稍后再试。',
  PLATFORM_ACCESS_RESTRICTED: '平台限制了当前会话，请稍后重试或重新运行登录脚本。',
  PLATFORM_MEDIA_UNAVAILABLE: '该笔记未返回可用媒体地址。',
};

class ToolError extends Error {
  constructor(code, message, options = {}) {
    super(message);
    this.name = 'ToolError';
    this.code = code;
    this.hint = typeof options.hint === 'string' && options.hint ? options.hint : undefined;
    this.retryable = options.retryable === true;
  }
}

const toolError = (code, message, hint, retryable = false) => new ToolError(code, message, {hint, retryable});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function apiError(status, payload) {
  const detail = payload && typeof payload === 'object' && payload.error && typeof payload.error === 'object' ? payload.error : {};
  const code = typeof detail.code === 'string' && /^[A-Z_]{3,80}$/.test(detail.code) ? detail.code : `HTTP_${status}`;
  const message = typeof detail.message === 'string' && detail.message ? detail.message : `Metis 接口返回 HTTP ${status}。`;
  return new ToolError(code, message, {hint: HINTS[code], retryable: detail.retryable === true});
}

function extractSessionCookie(response) {
  const headers = response && response.headers;
  if (!headers) return null;
  const values = typeof headers.getSetCookie === 'function' ? headers.getSetCookie() : [headers.get('set-cookie') || ''];
  for (const value of values) {
    const match = /(?:^|,\s*)atlas_session=([^;,\s]+)/.exec(value || '');
    if (match) return 'atlas_session=' + match[1];
  }
  return null;
}

function createMetisClient(options = {}) {
  const baseUrl = String(options.baseUrl || process.env.METIS_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');
  const password = options.password !== undefined ? options.password : (process.env.METIS_PASSWORD || '');
  const fetchImpl = options.fetchImpl || fetch;
  const timeoutMs = options.timeoutMs || REQUEST_TIMEOUT_MS;
  let cookie = null;
  let csrf = '';

  async function request(pathname, {method = 'GET', body, headers = {}} = {}) {
    const init = {method, headers, redirect: 'manual'};
    if (body !== undefined) init.body = JSON.stringify(body);
    if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function') init.signal = AbortSignal.timeout(timeoutMs);
    try {
      return await fetchImpl(baseUrl + pathname, init);
    } catch (error) {
      if (error && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
        throw toolError('METIS_TIMEOUT', 'Metis 服务响应超时。', '服务可能正在执行浏览器采集，请稍后重试或查看 Metis 窗口。', true);
      }
      throw toolError('METIS_UNREACHABLE', `无法连接 Metis 服务（${baseUrl}）。`,
        '请先在本机启动 Metis：在仓库根目录运行 scripts/start.ps1；如端口不同请设置环境变量 METIS_URL。');
    }
  }

  async function login() {
    let response = await request('/api/v1/auth/local', {method: 'POST'});
    let data = await response.json().catch(() => ({}));
    if (!response.ok && password) {
      response = await request('/api/v1/auth/login', {method: 'POST', body: {password}, headers: {'Content-Type': 'application/json'}});
      data = await response.json().catch(() => ({}));
    }
    if (!response.ok) {
      const message = data && data.error && typeof data.error.message === 'string' ? data.error.message : `Metis 登录失败（HTTP ${response.status}）。`;
      throw toolError('METIS_AUTH_FAILED', message,
        '请确认 .env.local 中 LOCAL_PASSWORDLESS=true 且 Metis 通过 127.0.0.1/localhost 访问；也可设置环境变量 METIS_PASSWORD 为管理员密码（见项目 .env）。');
    }
    cookie = extractSessionCookie(response);
    csrf = data && typeof data.csrf_token === 'string' ? data.csrf_token : '';
    if (!cookie) throw toolError('METIS_AUTH_FAILED', 'Metis 未返回会话 Cookie。', '请确认 Metis 服务版本已包含本机免密登录接口。');
  }

  async function api(pathname, {method = 'GET', body, query} = {}) {
    const search = query
      ? new URLSearchParams(Object.entries(query).filter(([, value]) => value !== undefined && value !== null && value !== '')).toString()
      : '';
    const target = '/api/v1' + pathname + (search ? '?' + search : '');
    for (let attempt = 0; attempt < 2; attempt += 1) {
      if (!cookie) await login();
      const headers = {Accept: 'application/json'};
      if (cookie) headers.Cookie = cookie;
      if (method !== 'GET') {
        headers['Content-Type'] = 'application/json';
        headers['X-CSRF-Token'] = csrf;
      }
      const response = await request(target, {method, body, headers});
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 && attempt === 0) {cookie = null; csrf = ''; continue;}
      if (!response.ok) throw apiError(response.status, data);
      return data;
    }
    throw toolError('METIS_AUTH_FAILED', 'Metis 鉴权失败。', '请确认 Metis 本机免密已启用，或设置 METIS_PASSWORD 后重试。');
  }

  return {baseUrl, api, login};
}

function requireString(args, key, maxLength = 8000) {
  const value = args[key];
  if (typeof value !== 'string' || !value.trim()) throw toolError('INVALID_INPUT', `参数 ${key} 必须是非空字符串。`);
  return value.trim().slice(0, maxLength);
}

function clampInteger(value, fallback, min, max) {
  const number = typeof value === 'string' && value.trim() !== '' ? Number(value) : value;
  if (typeof number !== 'number' || !Number.isFinite(number)) return fallback;
  return Math.min(max, Math.max(min, Math.round(number)));
}

function truncate(text, limit) {
  return text.length > limit ? text.slice(0, limit) + '…' : text;
}

function summarizeWork(detail, baseUrl) {
  const output = detail.analysis && detail.analysis.output && typeof detail.analysis.output === 'object' ? detail.analysis.output : null;
  const failures = (Array.isArray(detail.jobs) ? detail.jobs : [])
    .filter(job => job.last_error_code || job.last_error_message)
    .map(job => ({job_type: job.job_type, state: job.state, error_code: job.last_error_code || null, error_message: job.last_error_message || null}));
  const summary = {
    work_id: detail.id,
    title: detail.title,
    content_type: detail.content_type,
    processing_state: detail.processing_state,
    platform: detail.platform,
    author: typeof detail.creator === 'string' ? detail.creator : '',
    original_url: detail.original_url || '',
    published_at: detail.published_at || null,
    body_text: truncate(typeof detail.body_text === 'string' ? detail.body_text : '', 4000),
    hashtags: Array.isArray(detail.hashtags) ? detail.hashtags : [],
    analysis: output ? {
      provider: detail.analysis.provider || null,
      summary_zh: output.summary_zh || '',
      creator_thoughts: Array.isArray(output.creator_thoughts) ? output.creator_thoughts : [],
      expression_style: Array.isArray(output.expression_style) ? output.expression_style : [],
      action_steps: Array.isArray(output.action_steps) ? output.action_steps : [],
      limitations: Array.isArray(output.limitations) ? output.limitations : [],
    } : null,
    knowledge_items: (Array.isArray(detail.knowledge_items) ? detail.knowledge_items : []).map(item => ({
      knowledge_item_id: item.id, title: item.title, content_zh: item.content_zh,
      content_original: item.content_original, claim_kind: item.claim_kind, item_type: item.item_type,
    })),
    assets: (Array.isArray(detail.assets) ? detail.assets : []).map(asset => ({
      asset_type: asset.asset_type, order: asset.source_order,
      url: baseUrl + (asset.url || `/api/v1/assets/${asset.id}`),
    })),
  };
  if (failures.length) summary.errors = failures;
  return summary;
}

function scanSummary(scan) {
  if (!scan) return null;
  return {
    id: scan.id, scan_type: scan.scan_type, status: scan.status,
    discovered_count: scan.discovered_count, known_count: scan.known_count,
    coverage_state: scan.coverage_state, error: scan.error || null,
    started_at: scan.started_at || null, finished_at: scan.finished_at || null,
  };
}

async function loginStatus(client, args) {
  const verify = args.verify !== false;
  const result = await client.api('/xhs/session', {query: {verify: verify ? 'true' : 'false'}});
  const output = {
    logged_in: result.verified === true ? result.logged_in === true : (result.session_exists === true ? null : false),
    verified: result.verified === true,
    session_exists: result.session_exists === true,
    session_saved_at: result.session_saved_at || null,
    checked: result.checked || null,
  };
  if (result.user_id) output.user_id = result.user_id;
  if (result.nickname) output.nickname = result.nickname;
  if (!result.session_exists) {
    output.hint = '还没有登录会话：请在本机运行 node scripts/xhs-login.cjs chrome（或 msedge），在弹出的浏览器窗口中完成小红书登录。';
  } else if (result.verified && !result.logged_in) {
    output.hint = '登录会话未登录或已失效：请重新运行 node scripts/xhs-login.cjs chrome（或 msedge）登录。';
  } else if (!result.verified) {
    output.hint = '会话文件存在但未做真实校验；可带 verify=true 再检查。';
  }
  return output;
}

async function listBoards(client) {
  const data = await client.api('/xhs/boards');
  const boards = (Array.isArray(data.items) ? data.items : []).map(board => ({
    board_id: board.board_id, name: board.name || '', note_count: board.note_count ?? null,
    url: `https://www.xiaohongshu.com/board/${board.board_id}`,
  }));
  const output = {boards};
  if (!boards.length) output.hint = '没有找到收藏专辑（收藏夹）。可在小红书 App 中把收藏加入专辑，或直接粘贴自己的收藏页链接（…/user/profile/<ID>?tab=fav）采集全部收藏。';
  return output;
}

async function scanCreator(client, args) {
  let url = requireString(args, 'url', 2000);
  if (BARE_HOST.test(url)) url = 'https://' + url;
  const displayName = typeof args.display_name === 'string' ? args.display_name.trim().slice(0, 200) : '';
  const waitSeconds = clampInteger(args.wait_seconds, 20, 0, 120);
  const added = await client.api('/creators', {method: 'POST', body: {profile_url: url, display_name: displayName}});
  let creator = added.creator || {};
  const isNew = added.added === true;
  let action = isNew ? 'added' : 'existing';
  if (!isNew) {
    if (creator.tracking_state !== 'tracking') {
      creator = await client.api(`/creators/${encodeURIComponent(creator.id)}/resume`, {method: 'POST'});
      action = 'resumed';
    } else {
      const scans = await client.api(`/creators/${encodeURIComponent(creator.id)}/scans`);
      const active = (scans.items || []).find(item => ACTIVE_SCAN_STATES.has(item.status));
      if (!active) {
        const scanType = creator.history_scan_state === 'pending' ? 'history' : 'incremental';
        await client.api(`/creators/${encodeURIComponent(creator.id)}/scan`, {method: 'POST', query: {scan_type: scanType}});
        action = 'rescan';
      } else {
        action = 'scanning';
      }
    }
  }
  let scan = null;
  let detail = creator;
  const deadline = Date.now() + waitSeconds * 1000;
  while (true) {
    const [scans, current] = await Promise.all([
      client.api(`/creators/${encodeURIComponent(creator.id)}/scans`),
      client.api(`/creators/${encodeURIComponent(creator.id)}`),
    ]);
    detail = current;
    scan = (scans.items || [])[0] || null;
    if (waitSeconds <= 0 || !scan || !ACTIVE_SCAN_STATES.has(scan.status) || Date.now() >= deadline) break;
    await sleep(1500);
  }
  const output = {
    creator: {
      id: detail.id || creator.id,
      display_name: detail.display_name || creator.display_name || '',
      platform: detail.platform || 'xiaohongshu',
      source: detail.platform_creator_id || creator.platform_creator_id || null,
      profile_url: detail.profile_url || url,
      tracking_state: detail.tracking_state || creator.tracking_state || null,
      history_scan_state: detail.history_scan_state || creator.history_scan_state || null,
      access_state: detail.access_state || creator.access_state || null,
    },
    added: isNew,
    action,
    scan: scanSummary(scan),
    scan_completed: Boolean(scan && scan.status === 'completed'),
  };
  if (scan && scan.status === 'completed') {
    output.note = scan.discovered_count > 0
      ? `扫描完成：新发现 ${scan.discovered_count} 条作品，采集与分析会自动在后台继续；完成后可用 xhs_search_knowledge 检索，或用 xhs_get_detail 查看单个作品。`
      : `扫描完成：没有新作品（已确认 ${scan.known_count} 条）。`;
  } else if (scan && ACTIVE_SCAN_STATES.has(scan.status)) {
    output.note = '扫描仍在后台进行（分页需要浏览器真实滚动加载）。稍后可再次调用 xhs_scan_creator（同一链接）查看进度。';
  } else if (scan && (scan.status === 'failed' || scan.status === 'canceled')) {
    output.note = '扫描未完成，请查看 scan.error。';
  }
  return output;
}

async function captureLink(client, args) {
  let link = requireString(args, 'link', 8000);
  if (!/https?:\/\//.test(link) && BARE_HOST.test(link)) link = 'https://' + link;
  const waitSeconds = clampInteger(args.wait_seconds, 30, 0, 120);
  const result = await client.api('/works/capture-link', {method: 'POST', body: {share_text: link}});
  const workId = result.work_id;
  const existing = result.existing === true;
  const base = `/works/${encodeURIComponent(workId)}`;
  let detail = await client.api(base);
  if (!existing && waitSeconds > 0) {
    const deadline = Date.now() + waitSeconds * 1000;
    while (ACTIVE_WORK_STATES.has(detail.processing_state) && Date.now() < deadline) {
      await sleep(1500);
      detail = await client.api(base);
    }
  }
  const output = {existing, ...summarizeWork(detail, client.baseUrl)};
  if (!existing && ACTIVE_WORK_STATES.has(detail.processing_state)) {
    output.note = '采集与分析仍在后台进行；稍后可用 xhs_get_detail 传入 work_id 查看结果。';
  }
  return output;
}

async function getDetail(client, args) {
  const ref = requireString(args, 'ref', 8000);
  if (WORK_ID.test(ref)) {
    const detail = await client.api(`/works/${encodeURIComponent(ref)}`);
    return {source: 'metis', ...summarizeWork(detail, client.baseUrl)};
  }
  const link = BARE_HOST.test(ref) ? 'https://' + ref : ref;
  if (NOTE_ID.test(link) || NOTE_URL.test(link)) {
    const data = await client.api('/xhs/note', {query: {ref: link}});
    return {
      source: 'xiaohongshu',
      platform_work_id: data.platform_work_id,
      title: data.title || '',
      body_text: data.body_text || '',
      hashtags: Array.isArray(data.hashtags) ? data.hashtags : [],
      content_type: data.content_type,
      published_at: data.published_at || null,
      author: data.author || null,
      original_url: data.original_url,
      media: (Array.isArray(data.media) ? data.media : []).map(item => ({asset_type: item.asset_type, order: item.order, urls: item.urls})),
    };
  }
  throw toolError('INVALID_INPUT', 'ref 需为小红书笔记链接、24 位笔记 ID 或 Metis 作品 ID。');
}

function pickEvidence(item) {
  const picked = {
    knowledge_item_id: item.knowledge_item_id, work_id: item.work_id, title: item.title,
    summary: item.summary, evidence_excerpt: item.evidence_excerpt, creator: item.creator,
    platform: item.platform, source_url: item.source_url, claim_kind: item.claim_kind,
    item_type: item.item_type, tags: item.tags || [], relevance: item.relevance, learned_at: item.learned_at,
  };
  if (item.image_asset_id) picked.image_asset_id = item.image_asset_id;
  return picked;
}

function buildFilters(args) {
  const filters = {};
  if (typeof args.platform === 'string' && args.platform) filters.platforms = [args.platform];
  if (typeof args.creator_id === 'string' && args.creator_id.trim()) filters.creator_ids = [args.creator_id.trim()];
  if (typeof args.tag === 'string' && args.tag.trim()) filters.tags = [args.tag.trim()];
  return filters;
}

async function searchKnowledge(client, args) {
  const query = requireString(args, 'query', 4000);
  const limit = clampInteger(args.limit, 10, 1, 50);
  const sort = ['relevance', 'newest', 'oldest'].includes(args.sort) ? args.sort : 'relevance';
  const data = await client.api('/knowledge/search', {query: {
    q: query, limit: String(limit), sort,
    platform: typeof args.platform === 'string' ? args.platform : undefined,
    creator_id: typeof args.creator_id === 'string' ? args.creator_id.trim() : undefined,
    tag: typeof args.tag === 'string' ? args.tag.trim() : undefined,
  }});
  return {total: data.total ?? 0, mode: data.mode || null, items: (Array.isArray(data.items) ? data.items : []).map(pickEvidence)};
}

async function askKnowledge(client, args) {
  const question = requireString(args, 'question', 4000);
  const data = await client.api('/knowledge/ask', {method: 'POST', body: {question, filters: buildFilters(args)}});
  return {
    answer_zh: data.answer_zh || '',
    status: data.status || null,
    citations: (Array.isArray(data.citations) ? data.citations : []).map(pickEvidence),
    limitations: Array.isArray(data.limitations) ? data.limitations : [],
  };
}

const TOOL_DEFINITIONS = [
  {
    name: 'xhs_login_status',
    description: '检查 Metis 项目独立的小红书登录会话是否有效。verify=true（默认）会短暂打开浏览器窗口，通过平台自身响应确认是否已登录；返回 logged_in、会话时间与用户信息，未登录时给出登录命令。',
    inputSchema: {type: 'object', properties: {
      verify: {type: 'boolean', description: '是否打开浏览器做真实登录确认（默认 true）；false 只检查会话文件是否存在。'},
    }, additionalProperties: false},
  },
  {
    name: 'xhs_list_boards',
    description: '列出当前已登录小红书账号的收藏专辑（收藏夹）及笔记数量；每项含可直接传给 xhs_scan_creator 的专辑链接（https://www.xiaohongshu.com/board/<id>）。',
    inputSchema: {type: 'object', properties: {}, additionalProperties: false},
  },
  {
    name: 'xhs_scan_creator',
    description: '把一个小红书创作者主页、自己的收藏页（…/user/profile/<ID>?tab=fav）或收藏专辑（…/board/<ID>）加入 Metis 并开始扫描全部笔记；扫描发现的作品会自动采集、分析并进入知识库。收藏类链接只读取当前登录账号自己的数据；采集使用有头浏览器窗口，会在 wait_seconds 内等待扫描（分页发现作品清单）完成，之后可再次调用同一链接查看进度。',
    inputSchema: {type: 'object', properties: {
      url: {type: 'string', description: '小红书创作者主页链接（https://www.xiaohongshu.com/user/profile/<ID>）、自己的收藏页链接（…/user/profile/<ID>?tab=fav）或收藏专辑链接（https://www.xiaohongshu.com/board/<ID>）。'},
      display_name: {type: 'string', description: '可选：给这个账号或收藏夹起的名字。'},
      wait_seconds: {type: 'integer', minimum: 0, maximum: 120, default: 20, description: '等待扫描完成的最长秒数；0 表示立即返回，扫描在后台继续。'},
    }, required: ['url'], additionalProperties: false},
  },
  {
    name: 'xhs_capture_link',
    description: '采集单条小红书笔记链接（或含链接的分享文案）：Metis 会下载图文/视频、提取文字并分析入库。返回 Metis 作品 ID、处理状态、分析摘要与知识条目；会等待最多 wait_seconds 秒直到处理完成或超时。',
    inputSchema: {type: 'object', properties: {
      link: {type: 'string', description: '小红书笔记链接（https://www.xiaohongshu.com/explore/<id>?xsec_token=…、/discovery/item/<id> 或 https://xhslink.com/…）或含链接的分享文案。'},
      wait_seconds: {type: 'integer', minimum: 0, maximum: 120, default: 30, description: '等待采集与分析完成的最长秒数；0 表示立即返回。'},
    }, required: ['link'], additionalProperties: false},
  },
  {
    name: 'xhs_get_detail',
    description: '读取一条内容的详情：传入 Metis 作品 ID 返回已保存的采集结果、分析摘要与知识条目；传入小红书笔记链接或 24 位笔记 ID 则实时打开页面读取标题、正文、话题、作者与媒体地址。',
    inputSchema: {type: 'object', properties: {
      ref: {type: 'string', description: '小红书笔记链接（完整 /explore/<id>?xsec_token=… 或 xhslink 短链）、24 位笔记 ID，或 Metis 作品 ID（来自 xhs_capture_link / xhs_scan_creator 的结果）。'},
    }, required: ['ref'], additionalProperties: false},
  },
  {
    name: 'xhs_search_knowledge',
    description: '在 Metis 知识库中检索已分析出的知识条目（支持小红书与抖音），返回摘要、原文依据、出处链接与相关性；可按平台、创作者或标签过滤。',
    inputSchema: {type: 'object', properties: {
      query: {type: 'string', description: '关键词或问题。'},
      limit: {type: 'integer', minimum: 1, maximum: 50, default: 10},
      platform: {type: 'string', enum: ['xiaohongshu', 'douyin'], description: '可选：只检索某个平台。'},
      creator_id: {type: 'string', description: '可选：只检索某个 Metis 创作者/收藏夹 ID。'},
      tag: {type: 'string', description: '可选：知识标签过滤。'},
      sort: {type: 'string', enum: ['relevance', 'newest', 'oldest'], default: 'relevance'},
    }, required: ['query'], additionalProperties: false},
  },
  {
    name: 'xhs_ask',
    description: '向 Metis 知识库自然语言提问，返回基于已收集知识的回答和引用（每条引用含原作品链接与原文依据）；可限定平台、创作者或标签。',
    inputSchema: {type: 'object', properties: {
      question: {type: 'string', description: '要问知识库的问题。'},
      platform: {type: 'string', enum: ['xiaohongshu', 'douyin'], description: '可选：只使用某个平台的资料。'},
      creator_id: {type: 'string', description: '可选：只使用某个 Metis 创作者/收藏夹 ID 的资料。'},
      tag: {type: 'string', description: '可选：只使用某个知识标签的资料。'},
    }, required: ['question'], additionalProperties: false},
  },
];

const TOOL_HANDLERS = {
  xhs_login_status: loginStatus,
  xhs_list_boards: listBoards,
  xhs_scan_creator: scanCreator,
  xhs_capture_link: captureLink,
  xhs_get_detail: getDetail,
  xhs_search_knowledge: searchKnowledge,
  xhs_ask: askKnowledge,
};

function createTools(client) {
  return TOOL_DEFINITIONS.map(definition => ({...definition, handler: args => TOOL_HANDLERS[definition.name](client, args)}));
}

const INSTRUCTIONS = 'Metis 小红书采集与知识库工具（需要本机 Metis 服务已启动：源码版 scripts/start.ps1）。'
  + '典型流程：xhs_login_status 确认登录（首次需在本机运行 node scripts/xhs-login.cjs chrome 完成有头登录）→ '
  + 'xhs_list_boards 查看收藏专辑 → xhs_scan_creator 采集创作者主页、我的收藏或收藏专辑 → '
  + 'xhs_capture_link 采集单条笔记 → xhs_search_knowledge / xhs_ask 检索与提问。';

function createMessageHandler({client, tools}) {
  const byName = new Map((tools || createTools(client)).map(tool => [tool.name, tool]));
  return async function handleMessage(message) {
    if (!message || typeof message !== 'object' || message.jsonrpc !== '2.0' || typeof message.method !== 'string') return null;
    const {id, method, params} = message;
    if (id === undefined || id === null) return null; // notifications (initialized, cancelled, ...)
    const reply = result => ({jsonrpc: '2.0', id, result});
    const failure = (code, text) => ({jsonrpc: '2.0', id, error: {code, message: text}});
    if (method === 'initialize') {
      const requested = params && typeof params.protocolVersion === 'string' ? params.protocolVersion : '';
      const protocolVersion = PROTOCOL_VERSIONS.includes(requested) ? requested : DEFAULT_PROTOCOL_VERSION;
      return reply({protocolVersion, capabilities: {tools: {listChanged: false}},
        serverInfo: {name: 'metis-xhs', version: VERSION}, instructions: INSTRUCTIONS});
    }
    if (method === 'ping') return reply({});
    if (method === 'tools/list') {
      return reply({tools: [...byName.values()].map(({name, description, inputSchema}) => ({name, description, inputSchema}))});
    }
    if (method === 'tools/call') {
      const name = params && params.name;
      const tool = typeof name === 'string' ? byName.get(name) : undefined;
      if (!tool) return failure(-32602, `未知工具：${String(name || '')}`);
      const args = params && params.arguments && typeof params.arguments === 'object' && !Array.isArray(params.arguments) ? params.arguments : {};
      try {
        const value = await tool.handler(args);
        return reply({content: [{type: 'text', text: JSON.stringify(value, null, 2)}], isError: false});
      } catch (error) {
        if (!(error instanceof ToolError)) {
          process.stderr.write(`[metis-xhs-mcp] ${error && error.stack ? error.stack : error}\n`);
          return reply({content: [{type: 'text', text: JSON.stringify({error: {code: 'TOOL_ERROR', message: '工具执行失败（内部错误）。', retryable: false}}, null, 2)}], isError: true});
        }
        const payload = {error: {code: error.code, message: error.message, retryable: error.retryable}};
        if (error.hint) payload.error.hint = error.hint;
        return reply({content: [{type: 'text', text: JSON.stringify(payload, null, 2)}], isError: true});
      }
    }
    return failure(-32601, `不支持的方法：${method}`);
  };
}

async function main() {
  const client = createMetisClient();
  const handler = createMessageHandler({client, tools: createTools(client)});
  let queue = Promise.resolve();
  const enqueue = line => {
    queue = queue.then(async () => {
      let message;
      try {message = JSON.parse(line);} catch {process.stderr.write('[metis-xhs-mcp] 忽略无法解析的消息\n'); return;}
      const response = await handler(message);
      if (response) process.stdout.write(JSON.stringify(response) + '\n');
    }).catch(error => {process.stderr.write(`[metis-xhs-mcp] ${error && error.message ? error.message : error}\n`);});
  };
  let buffer = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', chunk => {
    buffer += chunk;
    let index;
    while ((index = buffer.indexOf('\n')) !== -1) {
      const line = buffer.slice(0, index).trim();
      buffer = buffer.slice(index + 1);
      if (line) enqueue(line);
    }
    if (buffer.length > 4 * 1024 * 1024) buffer = '';
  });
  process.stdin.on('end', () => {
    const rest = buffer.trim();
    if (rest) enqueue(rest);
  });
}

if (require.main === module) {
  main().catch(error => {
    process.stderr.write(`[metis-xhs-mcp] ${error && error.stack ? error.stack : error}\n`);
    process.exitCode = 1;
  });
}

module.exports = {
  VERSION, PROTOCOL_VERSIONS, HINTS, ROOT, TOOL_DEFINITIONS, ToolError, toolError, apiError, extractSessionCookie,
  createMetisClient, createTools, createMessageHandler, summarizeWork, clampInteger, pickEvidence, buildFilters, sleep,
};

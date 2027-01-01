// Opens a page in the project browser session and returns visible links and text.
// Does not sign requests, spoof fingerprints, solve captchas, or collect comments.
const {createRequire} = require('node:module');
const {existsSync} = require('node:fs');
const {resolve} = require('node:path');

class CollectorError extends Error {
  constructor(code, retryable = false) { super(code); this.code = code; this.retryable = retryable; }
}
const fail = (code, retryable = false) => { throw new CollectorError(code, retryable); };

const hosts = {
  bilibili: host => host === 'bilibili.com' || host.endsWith('.bilibili.com'),
  tiktok: host => host === 'tiktok.com' || host.endsWith('.tiktok.com'),
  instagram: host => host === 'instagram.com' || host.endsWith('.instagram.com'),
};

function blocked(url) {
  return /comment|reply|danmaku|danmu|\/x\/v2\/reply|feedback/i.test(url);
}

function verification(text, url, status) {
  const blob = `${text}\n${url}`;
  if (status === 412 || /-352|风控|验证码|captcha|challenge|checkpoint|confirm you.re human|请完成验证/i.test(blob)) {
    fail(status === 412 || /-352|风控/.test(blob) ? 'PLATFORM_RISK_CONTROL' : 'PLATFORM_VERIFICATION_REQUIRED');
  }
  if (status === 429 || /too many requests|访问过于频繁|rate limit/i.test(blob)) fail('PLATFORM_RATE_LIMITED', true);
  if (status === 401 || /请先登录|log in to continue|login required/i.test(blob)) fail('PLATFORM_LOGIN_REQUIRED');
}

function linksFrom(platform, hrefs) {
  const works = [];
  const seen = new Set();
  for (const href of hrefs) {
    let id = '';
    if (platform === 'bilibili') {
      const match = href.match(/\/video\/(BV[\w]{10})/i);
      id = match ? match[1] : '';
    } else if (platform === 'tiktok') {
      const match = href.match(/\/video\/(\d{5,25})/);
      id = match ? match[1] : '';
    } else {
      const match = href.match(/\/(?:p|reel)\/([\w-]{5,20})/);
      id = match ? match[1] : '';
    }
    if (!id || seen.has(id)) continue;
    seen.add(id);
    works.push({platform_work_id: id, original_url: href.split('?')[0]});
  }
  return works;
}

async function collect(input) {
  if (!input || !hosts[input.platform] || !['list', 'detail'].includes(input.action) || typeof input.url !== 'string') fail('COLLECTOR_INPUT_INVALID');
  if (!input.url.startsWith('https://')) fail('COLLECTOR_INPUT_INVALID');
  const root = resolve(__dirname, '..');
  const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
  const browser = await chromium.launch({headless: false, ...(input.channel === 'chromium' ? {} : {channel: input.channel || 'msedge'})});
  try {
    const context = await browser.newContext({
      locale: input.platform === 'bilibili' ? 'zh-CN' : 'en-US',
      ...(input.session && existsSync(input.session) ? {storageState: input.session} : {}),
    });
    const page = await context.newPage();
    await page.route('**/*', route => blocked(route.request().url()) ? route.abort() : route.continue());
    const response = await page.goto(input.url, {waitUntil: 'domcontentloaded', timeout: (input.timeout || 60) * 1000});
    await page.waitForTimeout(1200);
    const status = response ? response.status() : 0;
    const text = await page.locator('body').innerText().catch(() => '');
    verification(text, page.url(), status);
    if (input.action === 'list') {
      const hrefs = await page.$$eval('a[href]', nodes => nodes.map(node => node.href));
      const works = linksFrom(input.platform, hrefs);
      return {works, hrefs, next_cursor: null, coverage_state: 'platform_returned_end_not_completeness_proof', title: await page.title()};
    }
    const description = await page.locator('meta[name="description"]').getAttribute('content').catch(() => '') || '';
    return {
      title: (await page.title()).slice(0, 500),
      body_text: (description || text).slice(0, 8000),
      original_url: page.url().split('?')[0],
      author: '',
    };
  } finally { await browser.close(); }
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  try {
    const result = await collect(JSON.parse(Buffer.concat(chunks).toString('utf8')));
    process.stdout.write(JSON.stringify({ok: true, result}));
  } catch (error) {
    process.stdout.write(JSON.stringify({ok: false, error: {code: error.code || 'PLATFORM_BROWSER_FAILED', retryable: error.retryable === true}}));
  }
}
if (require.main === module) main();
module.exports = {linksFrom, verification};

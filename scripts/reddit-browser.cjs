// Reads public Reddit listing JSON or RSS inside the project browser session. Comment requests are blocked.
const {createRequire} = require('node:module');
const {existsSync} = require('node:fs');
const {resolve} = require('node:path');

class CollectorError extends Error {
  constructor(code, retryable = false) { super(code); this.code = code; this.retryable = retryable; }
}
const fail = (code, retryable = false) => { throw new CollectorError(code, retryable); };
const hostOk = host => host === 'reddit.com' || host.endsWith('.reddit.com') || host === 'redd.it';

function postFrom(child) {
  const data = child && child.data ? child.data : child;
  if (!data || data.stickied && false) return null;
  const id = String(data.id || '');
  if (!/^[\w]{3,12}$/.test(id)) return null;
  const video = data.secure_media && data.secure_media.reddit_video && data.secure_media.reddit_video.fallback_url;
  const image = typeof data.url === 'string' && /\.(png|jpe?g|webp)(\?|$)/i.test(data.url) ? data.url : '';
  const content_type = video ? 'video' : image ? 'image' : 'text';
  return {
    platform_work_id: id,
    title: String(data.title || id).slice(0, 500),
    body_text: String(data.selftext || ''),
    original_url: 'https://www.reddit.com' + (data.permalink || ('/comments/' + id)),
    published_at: Number.isInteger(data.created_utc) ? data.created_utc : null,
    content_type,
    media_url: video || image || '',
    author: String(data.author || ''),
  };
}

async function collect(input) {
  if (!input || !['list', 'detail', 'saved'].includes(input.action)) fail('COLLECTOR_INPUT_INVALID');
  const root = resolve(__dirname, '..');
  const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
  const browser = await chromium.launch({headless: true, ...(input.channel === 'chromium' ? {} : {channel: input.channel})});
  try {
    const context = await browser.newContext({
      ...(input.session && existsSync(input.session) ? {storageState: input.session} : {}),
    });
    const page = await context.newPage();
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (hostOk(url.hostname) && /comment/i.test(url.pathname) && input.action === 'list') return route.abort();
      return route.continue();
    });
    const target = input.action === 'detail'
      ? 'https://www.reddit.com/comments/' + input.id + '.json'
      : input.action === 'saved'
        ? 'https://www.reddit.com/user/me/saved.json?limit=20'
        : 'https://www.reddit.com/' + input.id + '/new.json?limit=25' + (input.cursor ? '&after=' + encodeURIComponent(input.cursor) : '');
    const response = await page.goto(target, {waitUntil: 'domcontentloaded', timeout: (input.timeout || 60) * 1000});
    const status = response ? response.status() : 0;
    if (status === 429) fail('PLATFORM_RATE_LIMITED', true);
    if (status === 403 || status === 401) fail('PLATFORM_ACCESS_RESTRICTED');
    if (status >= 400) fail('PLATFORM_CONTENT_UNAVAILABLE');
    const text = await page.locator('body').innerText();
    let payload;
    try { payload = JSON.parse(text); } catch { fail('PLATFORM_RESPONSE_INVALID'); }
    if (input.action === 'detail') {
      const listing = Array.isArray(payload) ? payload[0] : payload;
      const child = listing && listing.data && listing.data.children && listing.data.children[0];
      const post = postFrom(child);
      if (!post || post.platform_work_id !== input.id) fail('PLATFORM_CONTENT_UNAVAILABLE');
      return post;
    }
    const children = payload && payload.data && Array.isArray(payload.data.children) ? payload.data.children : null;
    if (!children) fail('PLATFORM_SCHEMA_CHANGED');
    const works = children.filter(child => child.kind === 't3').map(postFrom).filter(Boolean);
    return {works, next_cursor: payload.data.after || null,
      coverage_state: payload.data.after ? 'more_available' : 'platform_returned_end_not_completeness_proof'};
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
module.exports = {postFrom};

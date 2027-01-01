// Opens one public WeChat article in the project browser and returns the page HTML. Stops on verification pages.
const {createRequire} = require('node:module');
const {resolve} = require('node:path');

class CollectorError extends Error {
  constructor(code) { super(code); this.code = code; this.retryable = false; }
}
const fail = code => { throw new CollectorError(code); };

async function collect(input) {
  if (!input || input.action !== 'detail' || typeof input.url !== 'string' || !input.url.startsWith('https://mp.weixin.qq.com/')) fail('COLLECTOR_INPUT_INVALID');
  const root = resolve(__dirname, '..');
  const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
  const browser = await chromium.launch({headless: false, ...(input.channel === 'chromium' ? {} : {channel: input.channel || 'msedge'})});
  try {
    const context = await browser.newContext({locale: 'zh-CN'});
    const page = await context.newPage();
    await page.goto(input.url, {waitUntil: 'domcontentloaded', timeout: (input.timeout || 60) * 1000});
    const html = await page.content();
    const current = page.url();
    if (/wappoc_appmsgcaptcha|secitptpage|环境异常|去验证/.test(html + current)) fail('PLATFORM_VERIFICATION_REQUIRED');
    if (/已被发布者删除|因违规无法查看|参数错误/.test(html)) fail('PLATFORM_CONTENT_UNAVAILABLE');
    if (html.length > 8 * 1024 * 1024) fail('PLATFORM_RESPONSE_TOO_LARGE');
    return {html, url: current};
  } finally { await browser.close(); }
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  try {
    const result = await collect(JSON.parse(Buffer.concat(chunks).toString('utf8')));
    process.stdout.write(JSON.stringify({ok: true, result}));
  } catch (error) {
    process.stdout.write(JSON.stringify({ok: false, error: {code: error.code || 'PLATFORM_BROWSER_FAILED', retryable: false}}));
  }
}
if (require.main === module) main();

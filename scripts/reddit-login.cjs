// Project-owned Reddit browser session. Does not read the user's normal browser profile.
const {createRequire} = require('node:module');
const {mkdirSync, writeFileSync, renameSync} = require('node:fs');
const {resolve, dirname} = require('node:path');
const root = resolve(__dirname, '..');
const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
const runtimeRoot = process.env.METIS_HOME ? resolve(process.env.METIS_HOME, 'runtime') : resolve(root, 'runtime');
const statePath = resolve(runtimeRoot, 'reddit-session.json');
const channel = ['msedge', 'chrome', 'chromium'].includes(process.argv[2]) ? process.argv[2] : 'msedge';
(async () => {
  const browser = await chromium.launch({...(channel === 'chromium' ? {} : {channel}), headless: false});
  try {
    const context = await browser.newContext({locale: 'en-US'});
    const page = await context.newPage();
    await page.goto('https://www.reddit.com/login', {waitUntil: 'domcontentloaded', timeout: 45000});
    const until = Date.now() + 900000;
    while (Date.now() < until && !page.isClosed()) {
      const cookies = await context.cookies();
      if (cookies.some(cookie => ['reddit_session', 'token_v2'].includes(cookie.name) && cookie.value)) {
        const state = await context.storageState();
        mkdirSync(dirname(statePath), {recursive: true});
        const temporary = statePath + '.' + process.pid + '.tmp';
        writeFileSync(temporary, JSON.stringify(state), {mode: 0o600});
        renameSync(temporary, statePath);
        return;
      }
      await page.waitForTimeout(1500);
    }
    process.exitCode = 1;
  } finally { await browser.close(); }
})().catch(() => { process.exitCode = 1; });

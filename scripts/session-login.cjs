// Project-owned browser login. Does not read the user's normal browser profile or alter fingerprints.
const {createRequire} = require('node:module');
const {mkdirSync, writeFileSync, renameSync} = require('node:fs');
const {resolve, dirname} = require('node:path');

const platforms = {
  bilibili: {url: 'https://passport.bilibili.com/login', cookie: 'SESSDATA', file: 'bilibili-session.json', locale: 'zh-CN'},
  tiktok: {url: 'https://www.tiktok.com/login', cookie: 'sessionid', file: 'tiktok-session.json', locale: 'en-US'},
  instagram: {url: 'https://www.instagram.com/accounts/login/', cookie: 'sessionid', file: 'instagram-session.json', locale: 'en-US'},
};

const platform = platforms[process.argv[2]];
const channel = ['msedge', 'chrome', 'chromium'].includes(process.argv[3]) ? process.argv[3] : 'msedge';
if (!platform) process.exit(1);

const root = resolve(__dirname, '..');
const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
const runtimeRoot = process.env.METIS_HOME ? resolve(process.env.METIS_HOME, 'runtime') : resolve(root, 'runtime');
const statePath = resolve(runtimeRoot, platform.file);

(async () => {
  const browser = await chromium.launch({...(channel === 'chromium' ? {} : {channel}), headless: false});
  try {
    const context = await browser.newContext({locale: platform.locale});
    const page = await context.newPage();
    await page.goto(platform.url, {waitUntil: 'domcontentloaded', timeout: 45000});
    const until = Date.now() + 900000;
    while (Date.now() < until && !page.isClosed()) {
      const cookies = await context.cookies();
      if (cookies.some(cookie => cookie.name === platform.cookie && cookie.value)) {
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

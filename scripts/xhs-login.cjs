// Project-owned browser session. Does not read the user's browser profile.
// XHS issues a web_session cookie to guests too, so login is confirmed only by
// the site's own user/me response (guest === false) or the login wall disappearing.
const {createRequire} = require('node:module');
const {mkdirSync, writeFileSync, renameSync} = require('node:fs');
const {resolve, dirname} = require('node:path');
const root = resolve(__dirname, '..');
const {chromium} = createRequire(resolve(root, 'frontend/package.json'))('playwright');
const runtimeRoot = process.env.METIS_HOME ? resolve(process.env.METIS_HOME, 'runtime') : resolve(root, 'runtime');
const statePath = resolve(runtimeRoot, 'xhs-session.json');
const channel = ['msedge', 'chrome', 'chromium'].includes(process.argv[2]) ? process.argv[2] : 'msedge';
(async () => {
  const browser = await chromium.launch({...(channel === 'chromium' ? {} : {channel}), headless: false});
  try {
    const context = await browser.newContext({locale: 'zh-CN', timezoneId: 'Asia/Hong_Kong'});
    const page = await context.newPage();
    let loggedIn = false;
    let wallSeen = false;
    page.on('response', response => {
      const url = new URL(response.url());
      if (!url.hostname.endsWith('xiaohongshu.com') || url.pathname !== '/api/sns/web/v2/user/me') return;
      response.text().then(text => {
        try {
          const payload = JSON.parse(text);
          if (payload?.data && payload.data.guest === false) loggedIn = true;
        } catch {}
      }).catch(() => {});
    });
    await page.goto('https://www.xiaohongshu.com/explore', {waitUntil: 'domcontentloaded', timeout: 45000});
    console.log(JSON.stringify({state: 'waiting_for_user_login', timeout_seconds: 900}));
    const until = Date.now() + 900000;
    while (Date.now() < until && !page.isClosed()) {
      if (!loggedIn) {
        const wall = await page.getByText(/扫码登录|手机号登录|新用户可直接登录/).first().isVisible().catch(() => false);
        if (wall) wallSeen = true;
        const profileLinks = await page.locator('a[href*="/user/profile/"]').count().catch(() => 0);
        if (wallSeen && !wall && profileLinks > 0) loggedIn = true;
      }
      if (loggedIn) {
        const state = await context.storageState();
        mkdirSync(dirname(statePath), {recursive: true});
        const temporary = statePath + '.' + process.pid + '.tmp';
        writeFileSync(temporary, JSON.stringify(state), {mode: 0o600});
        renameSync(temporary, statePath);
        console.log(JSON.stringify({state: 'login_saved', credentials_printed: false}));
        return;
      }
      await page.waitForTimeout(1500);
    }
    console.log(JSON.stringify({state: 'login_not_completed'}));
  } finally {await browser.close();}
})().catch(error => {console.log(JSON.stringify({state: 'failed', error_type: error.name})); process.exitCode = 1;});
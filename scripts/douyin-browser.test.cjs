const test = require('node:test');
const assert = require('node:assert/strict');
const {normalizeItem, normalizePage, statusGuard, validateInput, platformHost} = require('./douyin-browser.cjs');
const id = '7000000000000000001';
const item = {aweme_id: id, desc: '公开内容', create_time: 1780000000,
  video: {play_addr: {url_list: ['https://v.example.douyinvod.com/a.mp4']}},
  author: {sec_uid: 'creator-1', nickname: '作者', follower_count: 500},
  statistics: {digg_count: 100}, comments: ['excluded'], music: {play_url: 'not the video audio'}};
test('content whitelist excludes interactions and music track', () => {
  const result = normalizeItem(item);
  assert.equal(result.platform_work_id, id);
  assert.equal(result.media[0].asset_type, 'video');
  assert.equal(result.media[0].urls[0], item.video.play_addr.url_list[0]);
  assert.equal(JSON.stringify(result).includes('excluded'), false);
  assert.equal(JSON.stringify(result).includes('follower_count'), false);
  assert.equal(JSON.stringify(result).includes('music'), false);
});
test('image order is preserved', () => {
  const result = normalizeItem({...item, images: [{url_list: ['https://p.byteimg.com/1']}, {url_list: ['https://p.byteimg.com/2']}]});
  assert.equal(result.content_type, 'image');
  assert.deepEqual(result.media.map(x => x.order), [0, 1]);
});
test('private content is refused', () => {
  assert.throws(() => normalizeItem({...item, status: {private_status: 1}}), {code: 'PLATFORM_CONTENT_PRIVATE'});
});
test('missing envelope fields do not mean history ended', () => {
  assert.throws(() => normalizePage({}, '0'), {code: 'PLATFORM_SCHEMA_CHANGED'});
  assert.throws(() => normalizePage({aweme_list: [], has_more: 1}, '0'), {code: 'PLATFORM_CURSOR_STALLED'});
});
test('repeated cursor is refused', () => {
  assert.throws(() => normalizePage({aweme_list: [], has_more: 1, max_cursor: '123'}, '123'), {code: 'PLATFORM_CURSOR_STALLED'});
});
test('empty valid final page has explicit limited coverage', () => {
  const page = normalizePage({aweme_list: [], has_more: 0}, '123');
  assert.equal(page.next_cursor, null);
  assert.equal(page.coverage_state, 'platform_returned_end_not_completeness_proof');
});
test('risk response is refused', () => {
  assert.throws(() => normalizePage({captcha: {}, status_code: 2156}, '0'), {code: 'PLATFORM_ACCESS_RESTRICTED'});
});
test('rate limit respects retry-after, access denial stops', () => {
  assert.throws(() => statusGuard(429, '1200'), {code: 'PLATFORM_RATE_LIMITED', retryable: true, retryAfter: 1200});
  assert.throws(() => statusGuard(403), {code: 'PLATFORM_ACCESS_RESTRICTED', retryable: false});
  assert.throws(() => statusGuard(502), {code: 'PLATFORM_TEMPORARY_ERROR', retryable: true});
});
test('arbitrary URLs and invalid cursors never reach a browser', () => {
  assert.throws(() => validateInput({action: 'detail', id: 'https://localhost', channel: 'msedge', timeout: 60}), {code: 'COLLECTOR_INPUT_INVALID'});
  assert.throws(() => validateInput({action: 'list', id: 'creator-1', cursor: '../file', channel: 'msedge', timeout: 60}), {code: 'COLLECTOR_CURSOR_INVALID'});
});
test('platform regional API subdomains are accepted, lookalikes are refused', () => {
  assert.equal(platformHost('www-hj.douyin.com'), true);
  assert.equal(platformHost('www.douyin.com'), true);
  assert.equal(platformHost('www.douyin.com.evil.invalid'), false);
});
test('HTTP-date retry-after is respected', () => {
  const date = new Date(Date.now() + 7200000).toUTCString();
  assert.throws(() => statusGuard(429, date), error => error.code === 'PLATFORM_RATE_LIMITED' && error.retryAfter >= 7199);
});

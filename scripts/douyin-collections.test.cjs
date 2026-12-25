const test = require('node:test');
const assert = require('node:assert/strict');
const {folders, works, loginRequired, errorDiagnostic, scrollFolder} = require('./douyin-collections.cjs');
test('folder discovery returns only the explicitly named folder', () => {
  const result = folders({status_code: 0, collects_list: [
    {collects_id: '1234567890123456789', collects_name: '待学习'},
    {collects_id: '2234567890123456789', collects_name: '私人收藏'},
  ], has_more: 0}, '待学习');
  assert.deepEqual(result.matches, [{id: '1234567890123456789', name: '待学习'}]);
  assert.equal(JSON.stringify(result).includes('私人收藏'), false);
});
test('missing data or unsafe numeric ids cannot become an empty or wrong queue', () => {
  for (const payload of [{}, {status_code: 0, collects_list: []},
    {status_code: 0, collects_list: [{collects_id: 1234567890123456789, collects_name: '待学习'}], has_more: 0}]) {
    assert.throws(() => folders(payload, '待学习'), {code: 'COLLECTION_SCHEMA_CHANGED'});
  }
});
test('only an explicitly empty folder response can normalize null to empty', () => {
  assert.deepEqual(folders({status_code: 0, collects_list: null, total_number: 0, has_more: 0}, '待学习'), {matches: [], has_more: false});
  assert.throws(() => folders({status_code: 0, collects_list: null, total_number: 2, has_more: 0}, '待学习'), {code: 'COLLECTION_SCHEMA_CHANGED'});
});
test('prefer the exact string ID supplied by the current platform response', () => {
  const result = folders({status_code: 0, collects_list: [
    {collects_id: 1234567890123456789, collects_id_str: '1234567890123456789', collects_name: '待学习'},
  ], has_more: 0}, '待学习');
  assert.equal(result.matches[0].id, '1234567890123456789');
});
test('work identity stays a string and media is excluded', () => {
  const result = works({status_code: 0, aweme_list: [{aweme_id: '7000000000000000004', desc: '测试',
    video: {play_addr: 'not exported'}, statistics: {digg_count: 999}}], has_more: 1, cursor: 20});
  assert.equal(result.items[0].source_url, 'https://www.douyin.com/video/7000000000000000004');
  assert.equal(result.has_more, true);
  assert.equal(JSON.stringify(result).includes('play_addr'), false);
});
test('an incomplete page must supply a safe next cursor', () => {
  assert.throws(() => works({status_code: 0, aweme_list: [], has_more: 1}), {code: 'COLLECTION_CURSOR_INVALID'});
});

test('whole-account mode requires the author ID and exports only its minimal identity', () => {
  const payload = {status_code: 0, has_more: 0, aweme_list: [{aweme_id: '7000000000000000004',
    author: {sec_uid: 'MS4wLjABAAAA_test_author', nickname: '测试博主', uid: 'not exported'},
    statistics: {digg_count: 999}}]};
  const item = works(payload, true).items[0];
  assert.equal(item.creator_ref, 'MS4wLjABAAAA_test_author');
  assert.equal(item.creator_name, '测试博主');
  assert.equal('creator_ref' in works(payload).items[0], false);
  assert.equal(JSON.stringify(item).includes('not exported'), false);
  assert.throws(() => works({...payload, aweme_list: [{aweme_id: '7000000000000000004'}]}, true), {code: 'COLLECTION_AUTHOR_INVALID'});
});

test('transient login controls wait for identity while a persistent unauthenticated wall still stops', () => {
  assert.equal(loginRequired({verified: false}, 1000, 1100), false);
  assert.equal(loginRequired({verified: true}, 1000, 9000), false);
  assert.equal(loginRequired({verified: false}, null, 9000), false);
  assert.equal(loginRequired({verified: false}, 1000, 6000), true);
});

test('browser failure metadata identifies the operation without leaking URLs or messages', () => {
  const error = new Error('page.goto: Timeout 30000ms exceeded. https://example.com/?cookie=private-secret net::ERR_TIMED_OUT');
  error.name = 'TimeoutError';
  assert.deepEqual(errorDiagnostic(error, 31000), {error_type: 'TimeoutError', operation: 'page.goto',
    network_error: 'net::ERR_TIMED_OUT', timeout_ms: 30000, elapsed_ms: 31000});
  assert.equal(JSON.stringify(errorDiagnostic(error, 31000)).includes('private-secret'), false);
});

test('pagination scrolls atomically and tolerates a virtualized item disappearing', async () => {
  const calls = [], oldStyle = global.getComputedStyle, oldDocument = global.document;
  const parent = {scrollHeight: 2000, clientHeight: 600, scrollBy: (...args) => calls.push(['container', ...args])};
  const node = {parentElement: parent, getClientRects: () => [1], scrollIntoView: options => calls.push(['item', options.block])};
  const page = {evaluate: async (callback, argument) => callback(argument),
    locator() { throw new Error('separate locator checks race with virtualization'); }};
  try {
    global.getComputedStyle = () => ({overflowY: 'auto'});
    global.document = {querySelectorAll: () => [node]};
    await scrollFolder(page, '7000000000000000004');
    assert.deepEqual(calls, [['item', 'end'], ['container', 0, 800]]);
    global.document.querySelectorAll = () => [];
    assert.equal(await scrollFolder(page, '7000000000000000004'), false);
    assert.equal(calls.length, 2);
  } finally { global.getComputedStyle = oldStyle; global.document = oldDocument; }
});

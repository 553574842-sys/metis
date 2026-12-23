const {test} = require('node:test');
const assert = require('node:assert');
const {mkdtempSync, rmSync, readFileSync} = require('node:fs');
const {tmpdir} = require('node:os');
const {join} = require('node:path');
const {CollectorError, normalizeDetail, normalizePage, normalizeNotePage, normalizeBoards, inspectEnvelope, statusGuard, validateInput, readTokens, writeTokens, extractDetailState, extractListState, extractBoardState} = require('./xhs-browser.cjs');

const NOTE = 'a1b2c3d4e5f6a7b8c9d0e1f2';
const CREATOR = 'f1e2d3c4b5a6978879685746';
const baseInput = {action: 'list', id: CREATOR, channel: 'msedge', timeout: 60};

function codeOf(fn) {
  try {fn();} catch (error) {
    assert.ok(error instanceof CollectorError);
    return error.code;
  }
  assert.fail('expected CollectorError');
}

test('validateInput accepts list and detail, rejects bad ids and cursors', () => {
  validateInput(baseInput);
  validateInput({...baseInput, action: 'detail', id: NOTE, token: 'ABtoken_123='});
  assert.equal(codeOf(() => validateInput({...baseInput, id: '12345'})), 'COLLECTOR_INPUT_INVALID');
  assert.equal(codeOf(() => validateInput({...baseInput, cursor: 'bad cursor!'})), 'COLLECTOR_CURSOR_INVALID');
  assert.equal(codeOf(() => validateInput({...baseInput, action: 'detail', id: NOTE, token: 'bad token!'})), 'COLLECTOR_INPUT_INVALID');
});

test('normalizePage maps notes, tokens and cursor', () => {
  const payload = {success: true, code: 0, data: {has_more: true, cursor: '6520abcd', notes: [
    {note_id: NOTE, xsec_token: 'ABtoken123', type: 'normal', user: {user_id: CREATOR}},
    {note_id: 'b'.repeat(24), xsec_token: 'ABvideo456', type: 'video', user: {user_id: CREATOR}},
  ]}};
  const page = normalizePage(payload, '', CREATOR);
  assert.equal(page.works.length, 2);
  assert.equal(page.works[0].platform_work_id, NOTE);
  assert.equal(page.works[0].xsec_token, 'ABtoken123');
  assert.equal(page.works[1].content_type, 'video');
  assert.equal(page.next_cursor, '6520abcd');
  assert.equal(page.coverage_state, 'more_available');
});

test('normalizePage end page and stalled cursor', () => {
  const end = normalizePage({success: true, code: 0, data: {has_more: false, notes: []}}, '', CREATOR);
  assert.equal(end.next_cursor, null);
  assert.equal(end.coverage_state, 'platform_returned_end_not_completeness_proof');
  const stalled = {success: true, code: 0, data: {has_more: true, cursor: 'same', notes: []}};
  assert.equal(codeOf(() => normalizePage(stalled, 'same', CREATOR)), 'PLATFORM_CURSOR_STALLED');
});

test('normalizePage rejects foreign creator and malformed notes', () => {
  const foreign = {success: true, code: 0, data: {has_more: false, notes: [{note_id: NOTE, user: {user_id: 'c'.repeat(24)}}]}};
  assert.equal(codeOf(() => normalizePage(foreign, '', CREATOR)), 'ADAPTER_IDENTITY_INVALID');
  const badId = {success: true, code: 0, data: {has_more: false, notes: [{note_id: '123'}]}};
  assert.equal(codeOf(() => normalizePage(badId, '', CREATOR)), 'PLATFORM_SCHEMA_CHANGED');
});

test('envelope distinguishes login, verification and unavailable', () => {
  assert.equal(codeOf(() => inspectEnvelope({code: -100, success: false, msg: '登录已过期'})), 'PLATFORM_LOGIN_REQUIRED');
  assert.equal(codeOf(() => inspectEnvelope({success: false, msg: '需要安全验证'})), 'PLATFORM_VERIFICATION_REQUIRED');
  assert.equal(codeOf(() => inspectEnvelope({success: false, code: 300001, msg: '笔记不存在'})), 'PLATFORM_CONTENT_UNAVAILABLE');
  inspectEnvelope({success: true, code: 0, data: {}});
});

test('statusGuard maps risk-control statuses', () => {
  assert.equal(codeOf(() => statusGuard(461)), 'PLATFORM_VERIFICATION_REQUIRED');
  assert.equal(codeOf(() => statusGuard(403)), 'PLATFORM_ACCESS_RESTRICTED');
  assert.equal(codeOf(() => statusGuard(404)), 'PLATFORM_CONTENT_UNAVAILABLE');
  try {statusGuard(429, '60');} catch (error) {
    assert.equal(error.code, 'PLATFORM_RATE_LIMITED');
    assert.equal(error.retryable, true);
    assert.ok(error.retryAfter >= 600);
  }
  statusGuard(200);
});

test('normalizeDetail extracts image note with evidence fields', () => {
  const payload = {success: true, code: 0, data: {items: [{id: NOTE, note_card: {
    type: 'normal', title: '标题', desc: '第一行\n第二行', time: 1697000000000,
    user: {user_id: CREATOR, nickname: '作者'},
    tag_list: [{name: '话题', type: 'topic'}, {name: 5}],
    image_list: [
      {info_list: [{image_scene: 'WB_DFT', url: 'https://sns-webpic-qc.xhscdn.com/a.jpg'}], url_default: 'https://sns-img.xhscdn.com/a-default.jpg'},
      {info_list: [{url: 'http://insecure.example/x.jpg'}], url_default: 'https://sns-img.xhscdn.com/b.jpg'},
    ],
  }}]}};
  const item = normalizeDetail(payload, NOTE);
  assert.equal(item.platform_work_id, NOTE);
  assert.equal(item.content_type, 'image');
  assert.equal(item.title, '标题');
  assert.equal(item.published_at, 1697000000);
  assert.deepEqual(item.hashtags, ['话题']);
  assert.equal(item.media.length, 2);
  assert.deepEqual(item.media[0].urls, ['https://sns-webpic-qc.xhscdn.com/a.jpg', 'https://sns-img.xhscdn.com/a-default.jpg']);
  assert.deepEqual(item.media[1].urls, ['https://sns-img.xhscdn.com/b.jpg']);
});

test('normalizeDetail extracts video streams and falls back title', () => {
  const payload = {success: true, code: 0, data: {items: [{id: NOTE, note_card: {
    type: 'video', title: '', desc: '正文首行\n次行',
    video: {media: {stream: {h264: [{master_url: 'https://sns-video.xhscdn.com/stream/a.mp4', backup_urls: ['https://sns-video-bd.xhscdn.com/a.mp4']}], h265: []}}},
    image_list: [{url_default: 'https://cover.xhscdn.com/c.jpg'}],
  }}]}};
  const item = normalizeDetail(payload, NOTE);
  assert.equal(item.content_type, 'video');
  assert.equal(item.title, '正文首行');
  assert.equal(item.media.length, 1);
  assert.deepEqual(item.media[0].urls, ['https://sns-video.xhscdn.com/stream/a.mp4', 'https://sns-video-bd.xhscdn.com/a.mp4']);
});

test('normalizeDetail rejects missing note and unknown type', () => {
  const missing = {success: true, code: 0, data: {items: [{id: 'other', note_card: {type: 'normal'}}]}};
  assert.equal(codeOf(() => normalizeDetail(missing, NOTE)), 'PLATFORM_CONTENT_UNAVAILABLE');
  const unknown = {success: true, code: 0, data: {items: [{id: NOTE, note_card: {type: 'live'}}]}};
  assert.equal(codeOf(() => normalizeDetail(unknown, NOTE)), 'PLATFORM_SCHEMA_CHANGED');
});

test('http CDN URLs are upgraded for platform hosts only', () => {
  const payload = {success: true, code: 0, data: {items: [{id: NOTE, note_card: {
    type: 'normal', title: 't', desc: '',
    image_list: [{info_list: [
      {image_scene: 'WB_PRV', url: 'http://sns-webpic-qc.xhscdn.com/pre.jpg'},
      {image_scene: 'WB_DFT', url: 'http://sns-webpic-qc.xhscdn.com/dft.jpg'},
      {url: 'http://evil.example/x.jpg'},
    ], url_default: 'http://sns-img.xhscdn.com/default.jpg'}],
  }}]}};
  const item = normalizeDetail(payload, NOTE);
  assert.deepEqual(item.media[0].urls, ['https://sns-webpic-qc.xhscdn.com/dft.jpg',
    'https://sns-webpic-qc.xhscdn.com/pre.jpg', 'https://sns-img.xhscdn.com/default.jpg']);
});

test('video streams accept EF codec-family keys and prefer H.264 family', () => {
  const payload = {success: true, code: 0, data: {items: [{id: NOTE, note_card: {
    type: 'video', title: 't', desc: '',
    video: {media: {stream: {
      EF5: [{master_url: 'http://sns-video.xhscdn.com/h265.mp4', backup_urls: []}],
      EF4: [{master_url: 'http://sns-video.xhscdn.com/h264.mp4', backup_urls: ['http://sns-bak.xhscdn.com/h264.mp4']}],
      EF6: [], EF7: [],
    }}},
  }}]}};
  const item = normalizeDetail(payload, NOTE);
  assert.deepEqual(item.media[0].urls, ['https://sns-video.xhscdn.com/h264.mp4',
    'https://sns-bak.xhscdn.com/h264.mp4', 'https://sns-video.xhscdn.com/h265.mp4']);
});

test('extractDetailState reads ref-wrapped hydration state', () => {
  const ref = value => ({_value: value});
  global.window = {__INITIAL_STATE__: {note: {noteDetailMap: ref({[NOTE]: ref({note: ref({
    noteId: ref(NOTE), type: ref('video'), title: ref('标题'), desc: ref('正文'), time: ref(1697000000000),
    user: ref({userId: ref(CREATOR), nickname: ref('作者')}),
    tagList: ref([ref({name: ref('话题')})]),
    imageList: ref([]),
    video: ref({media: ref({stream: ref({EF4: ref([ref({masterUrl: ref('http://sns-video.xhscdn.com/a.mp4'), backupUrls: ref([])})])})})}),
  })})})}}};
  try {
    const card = extractDetailState(NOTE);
    assert.equal(card.note_id, NOTE);
    assert.equal(card.type, 'video');
    assert.equal(card.user.user_id, CREATOR);
    const item = normalizeDetail({success: true, code: 0, data: {items: [{id: NOTE, note_card: card}]}}, NOTE);
    assert.deepEqual(item.media[0].urls, ['https://sns-video.xhscdn.com/a.mp4']);
    assert.equal(item.published_at, 1697000000);
  } finally {delete global.window;}
});

test('extractListState slices first page by num and checks creator', () => {
  const notes = Array.from({length: 45}, (_, i) => ({id: 'a' + String(i).padStart(23, '0'), xsecToken: 'ABtok' + i,
    noteCard: {type: i % 2 ? 'video' : 'normal', user: {userId: CREATOR}}}));
  global.window = {__INITIAL_STATE__: {user: {notes: [notes, []], noteQueries: [{num: 30, cursor: '', userId: CREATOR, hasMore: true}]}}};
  try {
    const page = extractListState(CREATOR);
    assert.equal(page.works.length, 30);
    assert.equal(page.has_more, true);
    assert.equal(page.works[1].content_type, 'video');
    assert.equal(extractListState('f'.repeat(24)), null);
  } finally {delete global.window;}
});

test('validateInput accepts favorites actions and requires board id', () => {
  validateInput({...baseInput, action: 'collect', id: ''});
  validateInput({...baseInput, action: 'boards'});
  validateInput({...baseInput, action: 'status', id: ''});
  validateInput({...baseInput, action: 'board', id: NOTE});
  assert.equal(codeOf(() => validateInput({...baseInput, action: 'board', id: 'abc'})), 'COLLECTOR_INPUT_INVALID');
  assert.equal(codeOf(() => validateInput({...baseInput, action: 'status', channel: 'firefox'})), 'COLLECTOR_INPUT_INVALID');
  assert.equal(codeOf(() => validateInput({...baseInput, action: 'unknown'})), 'COLLECTOR_INPUT_INVALID');
});

test('normalizeNotePage handles favorites pages from mixed authors', () => {
  const payload = {success: true, code: 0, data: {has_more: true, cursor: '69aaa4a7000000001600b3f5', notes: [
    {note_id: NOTE, xsec_token: 'ABtok1', type: 'normal', user: {user_id: 'a'.repeat(24)}},
    {note_id: 'c'.repeat(24), xsec_token: 'ABtok2', type: 'video', user: {user_id: 'd'.repeat(24)}},
  ]}};
  const page = normalizeNotePage(payload, '', null);
  assert.equal(page.works.length, 2);
  assert.equal(page.works[1].content_type, 'video');
  assert.equal(page.next_cursor, '69aaa4a7000000001600b3f5');
  assert.equal(codeOf(() => normalizeNotePage({success: true, code: 0, data: {has_more: true, cursor: '', notes: []}}, '', null)), 'PLATFORM_CURSOR_STALLED');
});

test('normalizeBoards extracts album list', () => {
  const data = normalizeBoards({success: true, code: 0, data: {boards: [{id: NOTE, name: '巴黎机位', total: 5}], board_count: 1}});
  assert.deepEqual(data.boards, [{board_id: NOTE, name: '巴黎机位', note_count: 5}]);
  assert.equal(codeOf(() => normalizeBoards({success: true, code: 0, data: {boards: [{id: 'x'}]}})), 'PLATFORM_SCHEMA_CHANGED');
});

test('extractBoardState reads album notes from hydration state', () => {
  const ref = value => ({_value: value});
  global.window = {__INITIAL_STATE__: {board: {boardFeedsMap: ref({[NOTE]: ref({
    cursor: '', hasMore: ref(false),
    notes: ref([ref({noteId: ref(NOTE), type: ref('video'), xsecToken: ref('ABtok9'), displayTitle: ref('标题'),
      user: ref({userId: ref(CREATOR)})})]),
  })})}}};
  try {
    const state = extractBoardState(NOTE);
    assert.equal(state.has_more, false);
    assert.equal(state.notes[0].note_id, NOTE);
    assert.equal(state.notes[0].xsec_token, 'ABtok9');
    assert.equal(state.notes[0].type, 'video');
    assert.equal(extractBoardState('f'.repeat(24)), null);
  } finally {delete global.window;}
});

test('token cache roundtrip and pruning', () => {
  const dir = mkdtempSync(join(tmpdir(), 'xhs-tokens-'));
  try {
    const path = join(dir, 'tokens.json');
    assert.deepEqual(readTokens(path), {});
    const tokens = {};
    for (let i = 0; i < 2005; i++) tokens['n' + i] = {token: 't' + i, ts: i};
    writeTokens(path, tokens);
    const stored = readTokens(path);
    assert.equal(Object.keys(stored).length, 2000);
    assert.equal(stored.n2004.token, 't2004');
    assert.equal(stored.n0, undefined);
    assert.ok(JSON.parse(readFileSync(path, 'utf8')).n1999);
  } finally {rmSync(dir, {recursive: true, force: true});}
});
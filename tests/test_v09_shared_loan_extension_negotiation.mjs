/** Focused phone view/render/click test; no browser, service or model. */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const src = readFileSync(new URL('../components/phone/web/app.js', import.meta.url), 'utf8');
const context = vm.createContext({});
vm.runInContext(src, context);
const P = context.NyairoPhone;
const plain = value => JSON.parse(JSON.stringify(value));
const due = '2026-12-12T18:21:00+08:00';

function row(itemId, state = 'pending', overrides = {}) {
  return {
    item_id: itemId, name: itemId === 'folding_gauge' ? '折叠量规' : '一束彩色夹子',
    status: 'borrowed', holder: 'subject', due_at: due,
    extension_status: state,
    extension_request: state === 'not_requested' ? null : {
      request_id: 'sext:' + itemId, state, extra_hours: 24, reason: '还想用一会儿'
    },
    can_respond_extension: state === 'pending',
    ...overrides
  };
}

function doc(rows, subject = false) {
  return {ok: true, has_subject_capability: subject,
    data: {public_life: {shared_shelf: {items: rows}}}};
}

// Run the actual UI functions with tiny node and transport stubs.  Nothing in
// the fixture replaces the loan state machine; Python covers that real owner.
function sourceFunction(name, nextMarker) {
  const ordinary = src.indexOf('  function ' + name + '(');
  const start = ordinary >= 0 ? ordinary : src.indexOf('  async function ' + name + '(');
  const end = src.indexOf(nextMarker, start);
  assert.ok(start >= 0 && end > start, name);
  return src.slice(start, end);
}
function renderHarness(conn = {phase: 'ready', csrf: 'test-csrf', readOnly: false}) {
  const posts = [];
  const ui = vm.createContext({
    store: {conn, screen: 'world', data: {}, residentDelivery: {}},
    V04_NEIGHBORHOOD_PATH: P.V04_NEIGHBORHOOD_PATH,
    ops: {ensure: scope => ({key: 'key:' + scope})},
    canWrite: P.canWrite,
    buildSharedLoanExtensionResponsePayload: P.buildSharedLoanExtensionResponsePayload,
    deriveMutationOutcome: P.deriveMutationOutcome,
    h: (tag, attrs, children = []) => ({tag, attrs, children}),
    btn: (label, options) => ({tag: 'button', label, options}),
    renderAll: () => {}, loadV04Neighborhood: () => {},
    finishMutation: (scope, outcome) => {ui.store.result = {scope, ...outcome};},
    request: async (method, path, options) => {
      posts.push({method, path, ...plain(options)});
      return {kind: 'http', status: 200, doc: {ok: true, status: 'applied'}};
    }
  });
  vm.runInContext(
    sourceFunction('sendResidentCommand', '  function respondResidentRequest(') +
    sourceFunction('respondSharedLoanExtension', '  /* ---------------- 阅读材料') +
    sourceFunction('sharedLoanExtensionRow', '  function sharedLoanExtensionsPanel('), ui);
  return {ui, posts};
}
function buttons(node) {
  const result = [];
  const visit = value => {
    if (!value || typeof value !== 'object') return;
    if (value.tag === 'button') result.push(value);
    for (const child of value.children || []) visit(child);
  };
  visit(node);
  return result;
}
function text(node) {
  return [node.attrs?.text || '', ...(node.children || []).map(text)].join(' ');
}

 test('同一读面区分未申请、待回应、已同意和已拒绝，不推算新期限', () => {
  const view = P.sharedLoanExtensionsView(doc([
    row('folding_gauge', 'not_requested'), row('folding_gauge'),
    row('clip_bundle', 'accepted', {due_at: '2026-12-13T18:21:00+08:00'}),
    row('clip_bundle', 'declined')
  ]));
  assert.equal(view.missing, false);
  assert.deepEqual(Array.from(view.loans, r => r.statusText), [
    '尚未申请延期', '等待出借方回应', '出借方已同意延期', '出借方已拒绝延期'
  ]);
  assert.deepEqual(Array.from(view.loans, r => r.canRespond), [false, true, false, false]);
  assert.equal(view.loans[1].dueAt, due);
  assert.equal(view.loans[2].dueAt, '2026-12-13T18:21:00+08:00');
  assert.equal(view.loans[3].dueAt, due);
  assert.equal(P.sharedLoanExtensionsView(doc([row('folding_gauge')], true)).loans[0].canRespond, false);
});

test('旧记录和缺失数据如实显示，不编一份请求或截止时间', () => {
  const legacy = row('clip_bundle', 'not_requested');
  delete legacy.extension_status;
  delete legacy.extension_request;
  const view = P.sharedLoanExtensionsView(doc([legacy]));
  assert.equal(view.loans[0].state, 'not_requested');
  assert.equal(view.loans[0].requestId, '');
  assert.equal(view.loans[0].canRespond, false);
  assert.equal(P.sharedLoanExtensionsView(null).missing, true);
  assert.equal(P.sharedLoanExtensionsView({ok: false, ...doc([]), ok: false}).missing, true);
  assert.equal(P.sharedLoanExtensionsView(doc([null, 42, {item_id: 'x', status: 'on_shelf'}])).loans.length, 0);
  const unknown = P.sharedLoanExtensionsView(doc([row('clip_bundle', 'mystery', {due_at: null})])).loans[0];
  assert.equal(unknown.statusText, '延期状态未提供');
  assert.equal(unknown.dueAt, '');
  assert.equal(unknown.canRespond, false);
});

test('请求体只允许明确接受或拒绝，并绑定 item/request/operation key', () => {
  for (const item_id of ['folding_gauge', 'clip_bundle']) {
    for (const response of ['accept', 'decline']) {
      assert.deepEqual(plain(P.buildSharedLoanExtensionResponsePayload({
        item_id, request_id: 'sext:' + item_id, response, operation_key: 'op1',
        actor_side: 'subject', affection_delta: 9, extra_hours: 99
      })), {
        action: 'shared_shelf_loan', operation: 'respond_extension', item_id,
        request_id: 'sext:' + item_id, response, operation_key: 'op1'
      });
    }
  }
  const complete = {item_id: 'folding_gauge', request_id: 'sext:1', response: 'accept', operation_key: 'op1'};
  for (const field of Object.keys(complete)) {
    const invalid = {...complete}; delete invalid[field];
    assert.equal(P.buildSharedLoanExtensionResponsePayload(invalid), null);
  }
  assert.equal(P.buildSharedLoanExtensionResponsePayload({...complete, response: 'maybe'}), null);
  assert.equal(P.buildSharedLoanExtensionResponsePayload({...complete, request_id: 'bad id'}), null);
});

test('只渲染不提交；两件配置的按钮点击都通过既有 neighborhood POST 和 CSRF', async () => {
  for (const itemId of ['folding_gauge', 'clip_bundle']) {
    for (const response of ['accept', 'decline']) {
      const {ui, posts} = renderHarness();
      const loan = P.sharedLoanExtensionsView(doc([row(itemId)])).loans[0];
      const rendered = ui.sharedLoanExtensionRow(loan, true);
      assert.match(text(rendered), /等待出借方回应/);
      assert.match(text(rendered), /归还时间：2026-12-12T18:21:00\+08:00/);
      assert.equal(posts.length, 0);
      const controls = buttons(rendered);
      assert.deepEqual(controls.map(b => b.label), ['同意延期', '拒绝延期']);
      controls[response === 'accept' ? 0 : 1].options.onClick();
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(posts.length, 1);
      assert.equal(posts[0].method, 'POST');
      assert.equal(posts[0].path, '/v04/neighborhood');
      assert.equal(posts[0].csrf, 'test-csrf');
      assert.equal(posts[0].body.item_id, itemId);
      assert.equal(posts[0].body.request_id, loan.requestId);
      assert.equal(posts[0].body.response, response);
      assert.equal(posts[0].body.operation_key, 'key:shared-loan:respond:' + loan.requestId);
      assert.equal(posts[0].body.operation, 'respond_extension');
    }
  }
});

test('借用方、已解决、归还后和只读视角没有回应按钮；写闸拒绝零 POST', async () => {
  const {ui, posts} = renderHarness({phase: 'ready', csrf: null, readOnly: true});
  for (const source of [doc([row('folding_gauge')], true),
    doc([row('folding_gauge', 'accepted')]), doc([row('clip_bundle', 'declined')]),
    doc([row('clip_bundle', 'pending', {status: 'on_shelf'})])]) {
    const loan = P.sharedLoanExtensionsView(source).loans[0];
    assert.equal(buttons(ui.sharedLoanExtensionRow(loan, true)).length, 0);
    ui.respondSharedLoanExtension(loan, 'accept');
  }
  const pending = P.sharedLoanExtensionsView(doc([row('folding_gauge')])).loans[0];
  assert.equal(buttons(ui.sharedLoanExtensionRow(pending, false)).length, 0);
  ui.respondSharedLoanExtension(pending, 'accept');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(posts.length, 0);
  assert.equal(ui.store.result.status, 'blocked');
});

test('世界屏共用一次 neighborhood 读取，展示请求不发申请也不自动回应', () => {
  assert.match(src, /const sharedLoans = sharedLoanExtensionsPanel\(\);/);
  assert.match(src, /sharedLoanExtensionsView\(entry\.doc\)/);
  assert.match(src, /request\('GET', V04_NEIGHBORHOOD_PATH, \{\}\)/);
  assert.doesNotMatch(sourceFunction('sharedLoanExtensionsPanel', '  function residentRequestsPanel('), /request\(|sendResidentCommand\(/);
  assert.doesNotMatch(sourceFunction('sharedLoanExtensionsView', '  function buildSharedLoanExtensionResponsePayload('), /request\(|sendResidentCommand\(/);
  assert.doesNotMatch(src, /operation:\s*'request_extension'/);
});

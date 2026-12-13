/**
 * 手机主屏「到窗的约定」定向检查。
 *
 * 只检查本轮写集：/api/phone/v09/world-commitments 的只读投影 → 主屏可展开提示。
 * 不启动服务、不跑浏览器、不触达真实实例；真实 owner/API/日常候选窄回归由父级在 WSL 跑。
 *
 * 运行：node --test tests/test_v09_appointment_window_phone_notice.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const WEB = new URL('../components/phone/web/', import.meta.url);
const read = (name) => readFileSync(new URL(name, WEB), 'utf8');

const css = read('style.css');
const src = read('app.js');

const sandbox = vm.createContext({});
vm.runInContext(src, sandbox, {filename: 'components/phone/web/app.js'});
const P = sandbox.NyairoPhone;

const TITLE = '旧书铺新册试读碰面';
const VENUE = 'bookstore';
const START = '2026-12-11T10:00:00+00:00';
const END = '2026-12-11T11:00:00+00:00';
const CID = 'cmt_apt_0001_abc123';

/** 一行与 world_commitments_engine.create_commitment 保存字段一致的预约。 */
function appointmentRow(overrides = {}) {
  return {
    commitment_id: CID,
    kind: 'SCHEDULED_APPOINTMENT',
    npc_id: 'bookstore_keeper',
    npc_display_name: '旧书铺店主',
    npc_role_slot: 'bookstore_keeper',
    venue_id: VENUE,
    title_cn: TITLE,
    requested_by: 'partner',
    created_at: '2026-12-10T09:00:00+00:00',
    updated_at: '2026-12-11T10:00:01+00:00',
    source_ref: null,
    item_id: null,
    state: 'ACTIVE_WINDOW',
    window_start_at: START,
    window_end_at: END,
    next_due_at: START,
    weather_sensitive: false,
    indoor_fallback_venue_id: null,
    history: [],
    ...overrides
  };
}

/** 与 GET /api/phone/v09/world-commitments 同形状的只读信封。 */
function envelope(rows, overrides = {}) {
  return {
    ok: true,
    status: 'ok',
    command_status: 'READ',
    schema: 'phone.v09.world_commitments.v1',
    endpoint: '/api/phone/v09/world-commitments',
    view: 'partner',
    perspective: 'partner',
    zero_write: true,
    llm_calls: 0,
    data: {
      commitments: rows,
      active_commitments: rows,
      npcs: [],
      venue_notices: [],
      observed_venue_notices: [],
      min_next_due_at: START,
      state_exists: true
    },
    ...overrides
  };
}

test('约定路径只走同源 /api/phone 下的只读端点', () => {
  assert.equal(P.V09_WORLD_COMMITMENTS_PATH, '/v09/world-commitments');
  assert.equal(P.APPOINTMENT_WINDOW_STATE, 'ACTIVE_WINDOW');
  /* 读口只发 GET；兑现/接受/拒绝都不在这个界面里。 */
  assert.match(src, /request\('GET', V09_WORLD_COMMITMENTS_PATH, \{\}\)/);
  assert.doesNotMatch(src, /request\('POST', V09_WORLD_COMMITMENTS_PATH/);
});

test('没有真实预约时主屏没有到窗提示', () => {
  const empty = P.appointmentWindowNoticeView(envelope([]));
  assert.equal(empty.count, 0);
  assert.equal(empty.items.length, 0);
  /* 读不到或信封不成立时返回 null：不猜一个提示出来。 */
  assert.equal(P.appointmentWindowNoticeView(null), null);
  assert.equal(P.appointmentWindowNoticeView({ok: false, data: {commitments: [appointmentRow()]}}), null);
  assert.equal(P.appointmentWindowNoticeView({ok: true}), null);
});

test('真实 ACTIVE_WINDOW 行按 owner 原字段出现', () => {
  const view = P.appointmentWindowNoticeView(envelope([appointmentRow()]));
  assert.equal(view.count, 1);
  const item = view.items[0];
  assert.equal(item.commitmentId, CID);
  assert.equal(item.title, TITLE);
  assert.equal(item.titleLabel, '《' + TITLE + '》');
  assert.equal(item.windowStartAt, START);
  assert.equal(item.windowEndAt, END);
  assert.ok(item.timeText, '时间由 owner 的 window_start_at/window_end_at 生成');
  assert.equal(item.venueId, VENUE);
  assert.equal(item.venueLabel, VENUE);
  assert.equal(item.state, 'ACTIVE_WINDOW');
  assert.match(item.stateLabel, /ACTIVE_WINDOW/);
});

test('展开后显示同一 owner 行的标题、时间、地点和状态', () => {
  const view = P.appointmentWindowNoticeView(envelope([appointmentRow()]));
  const item = view.items[0];
  const lines = P.appointmentWindowNoticeLines(item);
  assert.deepEqual(Array.from(lines, (line) => line.label), ['约定', '时间', '地点', '状态']);
  assert.equal(lines[0].value, '《' + TITLE + '》');
  assert.equal(lines[1].value, item.timeText);
  assert.equal(lines[2].value, VENUE);
  assert.match(lines[3].value, /ACTIVE_WINDOW/);

  /* 页面结构：可折叠的 details/summary，展开正文由同一纯函数搬运。 */
  assert.match(src, /h\('details', \{class: 'appointment-notice'\}/);
  assert.match(src, /h\('summary', \{class: 'appointment-notice-summary'\}/);
  assert.match(src, /appointmentWindowNoticeLines\(item\)/);
  assert.match(src, /appointmentWindowNoticeView\(entry\.doc\)/);
});

test('时间缺失时如实写未提供，不拿读取时间或到期字段冒充', () => {
  assert.equal(P.appointmentWindowTimeText('', ''), '未提供时间');
  assert.equal(P.appointmentWindowTimeText('not-a-date', ''), 'not-a-date');
  const lines = P.appointmentWindowNoticeLines({titleLabel: '《x》', timeText: '', venueLabel: VENUE, stateLabel: 'ACTIVE_WINDOW'});
  assert.equal(lines[1].value, '未提供时间');
});

test('完成、错过、改约、取消后不再留下去窗提示', () => {
  for (const state of ['FULFILLED', 'MISSED_BY_SUBJECT', 'RESCHEDULED_INDOOR', 'CANCELLED_WITH_NOTICE', 'CANCELLED_BY_WEATHER', 'SCHEDULED']) {
    const view = P.appointmentWindowNoticeView(envelope([appointmentRow({state})]));
    assert.equal(view.count, 0, 'state=' + state + ' 不应出现到窗提示');
  }
  /* 别的 kind 即使碰巧带着 ACTIVE_WINDOW 也不冒充预约。 */
  const other = P.appointmentWindowNoticeView(envelope([appointmentRow({kind: 'BOOK_OR_ITEM_RESERVATION'})]));
  assert.equal(other.count, 0);
});

test('缺失或不可读行不猜、不留下上一行的提示', () => {
  const messy = P.appointmentWindowNoticeView(envelope([
    null,
    42,
    'not-a-row',
    {kind: 'SCHEDULED_APPOINTMENT', state: 'ACTIVE_WINDOW'},
    appointmentRow({title_cn: ''}),
    appointmentRow({venue_id: ''}),
    appointmentRow({window_start_at: ''})
  ]));
  assert.equal(messy.count, 0);
  assert.equal(messy.items.length, 0);

  /* 只认 commitments 里的真实行：active_commitments 或 next_due_at 不被拿来补造。 */
  const guesses = P.appointmentWindowNoticeView({
    ok: true,
    data: {commitments: [], active_commitments: [appointmentRow()], min_next_due_at: START}
  });
  assert.equal(guesses.count, 0);

  /* 同一条记录从 ACTIVE_WINDOW 变成 FULFILLED 后，整份投影重读就不再有提示。 */
  const before = P.appointmentWindowNoticeView(envelope([appointmentRow()]));
  const after = P.appointmentWindowNoticeView(envelope([appointmentRow({state: 'FULFILLED'})]));
  assert.equal(before.count, 1);
  assert.equal(after.count, 0);
});

test('装载只覆盖不合并：旧提示不会跨刷新留着', () => {
  assert.match(src, /store\.data\.appointments = \{phase: 'loading', doc: null, message: ''\};/);
  assert.match(src, /store\.data\.appointments = \{phase: 'ready', doc: outcome\.doc, message: ''\};/);
  assert.doesNotMatch(src, /Object\.assign\(store\.data\.appointments/);
  assert.match(src, /entry\.phase !== 'ready'\) return null/);
});

test('页面打开只读一次，不做轮询或定时器', () => {
  assert.match(src, /if \(!store\.data\.appointments\) loadAppointments\(\);/);
  assert.match(src, /async function loadAppointments\(\)/);
  assert.doesNotMatch(src, /setInterval\([^)]*loadAppointments/);
  assert.doesNotMatch(src, /setTimeout\([^)]*loadAppointments/);
  /* 主屏渲染只在提示非空时插入。 */
  assert.match(src, /const appointmentNotice = renderAppointments\(\);/);
  assert.match(src, /if \(appointmentNotice\) nodes\.push\(appointmentNotice\);/);
});

test('提示样式有可展开的焦点与窄屏约束', () => {
  assert.match(css, /\.appointment-notice \{/);
  assert.match(css, /\.appointment-notice-summary:focus-visible/);
  assert.match(css, /@media \(max-width: 430px\)[\s\S]*?\.appointment-notice \{/);
});

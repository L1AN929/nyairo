/**
 * 手机主屏「约见提议」定向检查。
 *
 * 只检查本轮写集：/api/phone/v09/world-commitments 的只读投影 → 主屏提议状态。
 * 不启动服务、不跑浏览器、不触达真实实例；真实 owner/日常候选窄回归由父级在 WSL 跑。
 *
 * 运行：node --test tests/test_v09_appointment_proposal_response.mjs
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
const CID = 'cmt_prp_0001_abc123';
const APT = 'cmt_apt_0002_def456';

function proposalRow(overrides = {}) {
  return {
    commitment_id: CID,
    kind: 'APPOINTMENT_PROPOSAL',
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
    state: 'PROPOSED',
    window_start_at: START,
    window_end_at: END,
    next_due_at: null,
    weather_sensitive: false,
    indoor_fallback_venue_id: null,
    proposal_response: null,
    responded_at: null,
    appointment_commitment_id: null,
    history: [],
    ...overrides
  };
}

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
      min_next_due_at: null,
      state_exists: true
    },
    ...overrides
  };
}

test('提议仍走同源只读端点，手机不代答', () => {
  assert.equal(P.APPOINTMENT_PROPOSAL_KIND, 'APPOINTMENT_PROPOSAL');
  assert.equal(P.APPOINTMENT_PROPOSAL_STATE_TEXT.PROPOSED, '待她回应');
  assert.equal(P.APPOINTMENT_PROPOSAL_STATE_TEXT.ACCEPTED, '她已接受');
  assert.equal(P.APPOINTMENT_PROPOSAL_STATE_TEXT.DECLINED, '她已婉拒');
  /* 手机端仍然只读：接受/婉拒是生活选择，不在这个界面里提交。 */
  assert.doesNotMatch(src, /request\('POST', V09_WORLD_COMMITMENTS_PATH/);
  assert.doesNotMatch(src, /respond_to_appointment_proposal/);
});

test('没有提议时主屏没有提议卡', () => {
  const empty = P.appointmentProposalStatusView(envelope([]));
  assert.equal(empty.count, 0);
  assert.equal(empty.items.length, 0);
  assert.equal(P.appointmentProposalStatusView(null), null);
  assert.equal(P.appointmentProposalStatusView({ok: false, data: {commitments: [proposalRow()]}}), null);
  assert.equal(P.appointmentProposalStatusView({ok: true}), null);
});

test('待回应提议如实显示，且不被当成到窗预约', () => {
  const doc = envelope([proposalRow()]);
  const view = P.appointmentProposalStatusView(doc);
  assert.equal(view.count, 1);
  const item = view.items[0];
  assert.equal(item.commitmentId, CID);
  assert.equal(item.title, TITLE);
  assert.equal(item.titleLabel, '《' + TITLE + '》');
  assert.equal(item.windowStartAt, START);
  assert.equal(item.windowEndAt, END);
  assert.equal(item.venueId, VENUE);
  assert.equal(item.state, 'PROPOSED');
  assert.equal(item.stateLabel, '待她回应');
  assert.equal(item.pending, true);
  /* 提议不是 ACTIVE_WINDOW 预约：到窗提示必须为空。 */
  assert.equal(P.appointmentWindowNoticeView(doc).count, 0);
});

test('已接受与已婉拒都从同一条记录显示，并带上正式预约引用', () => {
  const accepted = P.appointmentProposalStatusView(
    envelope([proposalRow({state: 'ACCEPTED', proposal_response: 'accept', appointment_commitment_id: APT})])
  );
  assert.equal(accepted.count, 1);
  assert.equal(accepted.items[0].stateLabel, '她已接受');
  assert.equal(accepted.items[0].pending, false);
  assert.equal(accepted.items[0].appointmentCommitmentId, APT);

  const declined = P.appointmentProposalStatusView(
    envelope([proposalRow({state: 'DECLINED', proposal_response: 'decline'})])
  );
  assert.equal(declined.count, 1);
  assert.equal(declined.items[0].stateLabel, '她已婉拒');
  assert.equal(declined.items[0].pending, false);
  assert.equal(declined.items[0].appointmentCommitmentId, '');
});

test('展开后显示同一 owner 行的约见、时间、地点和回应', () => {
  const view = P.appointmentProposalStatusView(envelope([proposalRow()]));
  const item = view.items[0];
  const lines = P.appointmentProposalStatusLines(item);
  assert.deepEqual(Array.from(lines, (line) => line.label), ['约见', '时间', '地点', '回应']);
  assert.equal(lines[0].value, '《' + TITLE + '》');
  assert.equal(lines[1].value, item.timeText);
  assert.equal(lines[2].value, VENUE);
  assert.equal(lines[3].value, '待她回应');

  assert.match(css, /@media \(max-width: 430px\)[\s\S]*?\.appointment-notice \{/);
  assert.match(src, /renderAppointmentProposals\(\)/);
  assert.match(src, /appointmentProposalStatusView\(entry\.doc\)/);
  assert.match(src, /appointmentProposalStatusLines\(item\)/);
});

test('缺失或不可读行不猜，也不把别的 kind 当成提议', () => {
  const messy = P.appointmentProposalStatusView(envelope([
    null,
    42,
    'not-a-row',
    {kind: 'APPOINTMENT_PROPOSAL', state: 'PROPOSED'},
    proposalRow({title_cn: ''}),
    proposalRow({state: 'SCHEDULED'}),
    proposalRow({kind: 'SCHEDULED_APPOINTMENT'}),
    proposalRow({kind: 'BOOK_OR_ITEM_RESERVATION'})
  ]));
  assert.equal(messy.count, 0);

  /* 只认 commitments：active_commitments / next_due_at 不补造提议。 */
  const guesses = P.appointmentProposalStatusView({
    ok: true,
    data: {commitments: [], active_commitments: [proposalRow()], min_next_due_at: START}
  });
  assert.equal(guesses.count, 0);
});

test('装载只覆盖不合并，提议与到窗提示共用一次只读', () => {
  assert.match(src, /store\.data\.appointments = \{phase: 'loading', doc: null, message: ''\};/);
  assert.match(src, /store\.data\.appointments = \{phase: 'ready', doc: outcome\.doc, message: ''\};/);
  assert.doesNotMatch(src, /Object\.assign\(store\.data\.appointments/);
  assert.doesNotMatch(src, /setInterval\([^)]*loadAppointments/);
  assert.doesNotMatch(src, /setTimeout\([^)]*loadAppointments/);
});

test('提议卡样式有待回应/已接受/已婉拒的可见区分', () => {
  assert.match(css, /\.appointment-proposals \{/);
  assert.match(css, /\.appointment-proposal\.is-pending \{/);
  assert.match(css, /\.appointment-proposal\.is-accepted/);
  assert.match(css, /\.appointment-proposal\.is-declined/);
  assert.match(css, /\.appointment-proposal-status \{/);
});

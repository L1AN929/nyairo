/**
 * NyAiro v0.4 · 手机「街区里的请求」界面数据层定向检查。
 *
 * 只检查这一轮新增的纯函数面（没有 DOM 时 app.js 走的就是这条路）：
 * 请求/交付视图、回答/交付/决定三个请求体、以及世界屏确实挂上了这块面板。
 * 不启动服务、不造数据；真实 HTTP 与 owner 交互由
 * tests/test_shopkeeper_requested_card_delivery.py 覆盖。
 *
 * 运行：node --test tests/test_shopkeeper_requested_card_delivery_ui.mjs
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const WEB = new URL('../components/phone/web/', import.meta.url);
const read = (name) => readFileSync(new URL(name, WEB), 'utf8');

const src = read('app.js');
const sandbox = vm.createContext({});
vm.runInContext(src, sandbox, {filename: 'components/phone/web/app.js'});
const P = sandbox.NyairoPhone;

const ART = 'artifact:' + 'a'.repeat(32);
const VER = 'version:' + '1'.repeat(32);
const VER2 = 'version:' + '2'.repeat(32);

const doc = {
  ok: true,
  status: 'applied',
  has_subject_capability: true,
  data: {
    public_life: {
      bookstore: {
        resident_requests: [
          {
            request_id: 'request_autumn_card',
            resident_id: 'nukui_shinichi',
            resident_name_cn: '温井慎一',
            title_cn: '秋天街口的说明卡',
            spec_cn: '写清楚秋天街口现在的样子。',
            spot_hint_cn: '柜台展示面',
            status: 'accepted',
            response_kind: 'accept',
            commitment_id: 'cmt_1',
            deliveries: [],
            adopted_delivery_id: null,
            adopted_version_ref: null,
            private_text_copied: false
          },
          {
            request_id: 'request_bell_leaflet',
            title_cn: '给巷口铃铛摊的短说明',
            status: 'delivered',
            deliveries: [
              {delivery_id: 'rdel_2', artifact_id: ART, version_id: VER,
                version_number: 2, title_cn: '铃铛摊说明', status: 'pending_resident_review',
                decision: null}
            ],
            adopted_delivery_id: null,
            adopted_version_ref: null,
            private_text_copied: false
          }
        ]
      }
    }
  }
};

test('请求视图：状态文案、交付引用与「不复制正文」都在', () => {
  const view = P.residentRequestsView(doc);
  assert.equal(view.missing, false);
  assert.equal(view.hasSubjectCapability, true);
  assert.equal(view.requests.length, 2);

  const accepted = view.requests[0];
  assert.equal(accepted.requestId, 'request_autumn_card');
  assert.equal(accepted.status, 'accepted');
  assert.equal(accepted.statusText, P.RESIDENT_REQUEST_STATUS_TEXT.accepted);
  assert.equal(accepted.canDeliver, true);
  assert.equal(accepted.canRespond, false);
  assert.equal(Object.prototype.hasOwnProperty.call(accepted, 'content'), false);

  const delivered = view.requests[1];
  assert.equal(delivered.canDeliver, false);
  assert.equal(delivered.canDecide, true);
  assert.equal(delivered.deliveries.length, 1);
  assert.equal(delivered.deliveries[0].artifactId, ART);
  assert.equal(delivered.deliveries[0].versionId, VER);
  assert.equal(delivered.deliveries[0].versionNumber, 2);
});

test('缺 resident_requests 就说没有，不编一份空列表冒充', () => {
  const view = P.residentRequestsView({ok: true, data: {public_life: {bookstore: {}}}});
  assert.equal(view.missing, true);
  assert.equal(view.requests.length, 0);
  assert.equal(P.residentRequestsView({ok: true}).missing, true);
});

test('采纳后的精确版本引用照原样显示', () => {
  const adopted = {
    ok: true,
    has_subject_capability: true,
    data: {public_life: {bookstore: {resident_requests: [{
      request_id: 'request_autumn_card',
      title_cn: '秋天街口的说明卡',
      status: 'adopted',
      adopted_delivery_id: 'rdel_1',
      adopted_version_ref: {artifact_id: ART, version_id: VER, version_number: 1,
        title_cn: '秋天街口'},
      deliveries: [{delivery_id: 'rdel_1', artifact_id: ART, version_id: VER,
        version_number: 1, status: 'adopted', decision: 'adopt'}]
    }]}}}
  };
  const view = P.residentRequestsView(adopted);
  const row = view.requests[0];
  assert.equal(row.statusText, P.RESIDENT_REQUEST_STATUS_TEXT.adopted);
  assert.equal(row.adoptedRef.versionId, VER);
  assert.equal(row.adoptedRef.versionNumber, 1);
  assert.equal(row.canDecide, false);
});

test('回答请求体：只接受三种明确回答，没操作键就不发', () => {
  const asJson = (value) => JSON.stringify(value);
  assert.equal(
    asJson(P.buildResidentRespondPayload({
      request_id: 'request_autumn_card', response: 'accept', operation_key: 'k1'
    })),
    asJson({
      action: 'bookstore_service', service: 'respond_to_resident_request',
      request_id: 'request_autumn_card', response: 'accept', operation_key: 'k1'
    }));
  assert.equal(
    P.buildResidentRespondPayload({
      request_id: 'request_autumn_card', response: 'maybe', operation_key: 'k1'
    }), null);
  assert.equal(
    P.buildResidentRespondPayload({
      request_id: 'request_autumn_card', response: 'accept'
    }), null);
  assert.equal(
    P.buildResidentRespondPayload({
      request_id: 'bad id with spaces', response: 'accept', operation_key: 'k1'
    }), null);
});

test('交付请求体：固定版本引用原样进载荷，缺一版就不发', () => {
  const asJson = (value) => JSON.stringify(value);
  assert.equal(
    asJson(P.buildResidentDeliverPayload({
      request_id: 'request_autumn_card', artifact_id: ART, version_id: VER,
      version_number: 2, title: '秋天街口', operation_key: 'k2'
    })),
    asJson({
      action: 'bookstore_service', service: 'deliver_requested_work',
      request_id: 'request_autumn_card', artifact_id: ART, version_id: VER,
      operation_key: 'k2', version_number: 2, title_cn: '秋天街口'
    }));
  assert.equal(
    P.buildResidentDeliverPayload({
      request_id: 'request_autumn_card', artifact_id: ART, operation_key: 'k2'
    }), null, '没有 version_id 不能交');
  assert.equal(
    P.buildResidentDeliverPayload({
      request_id: 'request_autumn_card', version_id: VER, operation_key: 'k2'
    }), null, '没有 artifact_id 不能交');
  // 负数/零版本号不塞进载荷；缺了也只是少一条元数据。
  const noNumber = P.buildResidentDeliverPayload({
    request_id: 'request_autumn_card', artifact_id: ART, version_id: VER2,
    version_number: 0, operation_key: 'k3'
  });
  assert.equal(Object.prototype.hasOwnProperty.call(noNumber, 'version_number'), false);
});

test('店主决定请求体：adopt/hold/reject 与可选的精确交付 id', () => {
  const asJson = (value) => JSON.stringify(value);
  assert.equal(
    asJson(P.buildResidentDecisionPayload({
      request_id: 'request_autumn_card', decision: 'adopt', delivery_id: 'rdel_1',
      operation_key: 'k4'
    })),
    asJson({
      action: 'bookstore_service', service: 'decide_requested_delivery',
      request_id: 'request_autumn_card', decision: 'adopt',
      operation_key: 'k4', delivery_id: 'rdel_1'
    }));
  assert.equal(
    P.buildResidentDecisionPayload({
      request_id: 'request_autumn_card', decision: 'maybe', operation_key: 'k4'
    }), null);
  assert.equal(
    P.buildResidentDecisionPayload({
      request_id: 'request_autumn_card', decision: 'hold'
    }), null);
});

test('世界屏真的挂上了请求面板与 /v04/neighborhood 读入口', () => {
  assert.equal(P.V04_NEIGHBORHOOD_PATH, '/v04/neighborhood');
  assert.match(src, /function residentRequestsPanel\(/);
  assert.match(src, /loadV04Neighborhood\(\)/);
  assert.match(src, /const residentRequests = residentRequestsPanel\(\);/);
  assert.match(src, /respondResidentRequest\(request\.requestId, 'accept'\)/);
  assert.match(src, /deliverResidentVersion\(request\.requestId, row\)/);
  assert.match(src, /decideResidentDelivery\(request\.requestId, 'adopt'\)/);
});

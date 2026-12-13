/**
 * NyAiro rc1 · 房间物件卡上的实物书签（真实产品页 + headless 浏览器）。
 *
 * 这个用例不测函数、不读 JSON 当验收，而是：
 *   · 在临时角色目录用真实的 compose_open_act 造两册真便笺、两枚真纸片，
 *     读一页后各夹一枚（一枚共享、一枚私有）；
 *   · 起一个只绑 127.0.0.1 临时端口的 PhoneHTTPServer，走真实
 *     GET /api/phone/v02/honest-ux（真投影）与真实 /world 路由；
 *   · 用本机已安装的 Chrome/Edge headless，独立 --user-data-dir，浏览产品页，
 *     点「世界 → 手边」的实物书卡，点「查看书签」，用 DOM 读回和截图取证；
 *   · 共享书签显示名字/页；私有书签只显示「夹着一枚书签」，不出现名字、页码、
 *     正文；移走书签并刷新后，卡片上不再留陈旧关系。
 *
 * 接点说明：/v02/honest-ux 是真实后端投影，数据来自真实 matter 行。这个用例里的
 * /world 物件列表**空着**（Windows 上 PhoneWorld 的 owner 绑定依赖 os.getuid，不能
 * 在本机临时目录里真实绑定），并且故意不塞任何 book id：可显示的书卡全部来自同一份
 * v02 实物投影，证明另一个列表空着或没有同名物时，书和书签仍然看得见。
 *
 * 运行（Windows 仓库根）：
 *   node --test tests/test_render_physical_bookmark_ui.mjs
 * 可用 NYAIRO_CHROME 指定浏览器，NYAIRO_PYTHON 指定解释器。
 */
import test from 'node:test';
import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const IS_WIN = process.platform === 'win32';

const PYTHON = process.env.NYAIRO_PYTHON || (IS_WIN ? 'python' : 'python3');
const CHROME_CANDIDATES = [
  process.env.NYAIRO_CHROME,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser'
].filter(Boolean);
const CHROME = CHROME_CANDIDATES.find((candidate) => existsSync(candidate));
const SCREENSHOT_DIR = path.join(ROOT, '.agents', 'worker-runs');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function killTree(child) {
  if (!child || child.exitCode !== null) return;
  if (IS_WIN) {
    try {
      spawnSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], {stdio: 'ignore'});
      return;
    } catch (_error) {
      /* fall through to kill() */
    }
  }
  try { child.kill(); } catch (_error) { /* already gone */ }
}

function waitForLine(child, predicate, timeoutMs) {
  return new Promise((resolve, reject) => {
    let buffer = '';
    const timer = setTimeout(() => {
      cleanup();
      reject(new Error('timeout waiting for python line: ' + buffer.slice(-400)));
    }, timeoutMs);
    function onData(chunk) {
      buffer += chunk.toString('utf8');
      let index = buffer.indexOf('\n');
      while (index >= 0) {
        const line = buffer.slice(0, index).trim();
        buffer = buffer.slice(index + 1);
        if (predicate(line)) {
          cleanup();
          resolve(line);
          return;
        }
        index = buffer.indexOf('\n');
      }
    }
    function onExit(code) {
      cleanup();
      reject(new Error('python exited before expected line (code ' + code + '): ' + buffer.slice(-400)));
    }
    function cleanup() {
      clearTimeout(timer);
      child.stdout.off('data', onData);
      child.off('exit', onExit);
    }
    child.stdout.on('data', onData);
    child.once('exit', onExit);
  });
}

const BOOTSTRAP = String.raw`
import json, sys, threading, time
from pathlib import Path

repo = Path(sys.argv[1])
role = Path(sys.argv[2])
for entry in (str(repo), str(repo / "components"), str(repo / "components" / "life" / "scripts"),
              str(repo / "components" / "world" / "scripts"), str(repo / "components" / "phone")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from components.world.scripts import v08_universal_matter as matter
from components.phone import service as phone_service
from components.phone import server as phone_server

(role / "phone").mkdir(parents=True, exist_ok=True)
(role / "world").mkdir(parents=True, exist_ok=True)
T = "2026-11-24T11:30:00+08:00"
PAGES = ["第一页的字", "第二页的字", "第三页的字", "第四页的字"]
CAP = "read_note_pad"

def act(steps, intent):
    receipt = matter.compose_open_act(
        role, {"intent_cn": intent, "steps": steps},
        actor_side="subject", now_iso=T,
    )
    if receipt.get("status") != "applied":
        raise SystemExit("compose_open_act failed: " + json.dumps(receipt, ensure_ascii=False))
    return receipt

def introduce_book(oid, label):
    act([{
        "op": "INTRODUCE_ITEM",
        "object_id": oid,
        "label_cn": label,
        "item_kind": "paper",
        "paper_like": True,
        "visibility": "shared",
        "target_parent_id": "home_staging_corner",
        "use_profile": {"capabilities": [{
            "capability_id": CAP,
            "kind": "readable",
            "label_cn": "翻便笺",
            "pages": list(PAGES),
            "default_step_pages": 1,
        }]},
    }], "把" + label + "放在桌上")

def introduce_marker(oid, label, visibility):
    act([{
        "op": "INTRODUCE_ITEM",
        "object_id": oid,
        "label_cn": label,
        "item_kind": "paper",
        "paper_like": True,
        "visibility": visibility,
        "target_parent_id": "home_staging_corner",
    }], "把" + label + "放在桌上")

def read_once(oid):
    act([{"op": "USE_OBJECT", "object_id": oid, "capability_id": CAP}], "翻开便笺读一页")

def tuck(marker, book):
    act([{
        "op": "PLACE_OR_MOVE",
        "object_id": marker,
        "target_parent_id": book,
        "placement_relation": "tucked_in",
    }], "把书签夹进书里")

introduce_book("book_shared", "四页便笺本")
introduce_marker("old_ticket_01", "旧车票", "shared")
read_once("book_shared")
tuck("old_ticket_01", "book_shared")

introduce_book("book_private", "有私密书签的便笺")
introduce_marker("private_slip_01", "私密纸条", "private")
read_once("book_private")
tuck("private_slip_01", "book_private")

class FixedWorld:
    """The separate world substrate deliberately carries none of these books.

    This is the real-product shape the phone UI must survive: /world may be
    empty (or list unrelated objects) while the book and its tucked marker
    still exist in the live v08 matter projection.  No object_id from the
    matter rows is injected here, so no card can be carried by a twin.
    """
    def snapshot(self):
        return {"ok": True, "status": "applied", "data": {
            "world": {"status": "available", "world_id": "fixture", "revision": 1,
                      "schema_version": 1, "timezone": "Asia/Shanghai", "scene_id": "home",
                      "local_time": "2026-11-24T11:30:00+08:00",
                      "local_date": "2026-11-24", "weekday": 1},
            "location": {"status": "available", "node": "home_staging_corner",
                         "place_id": "home_staging_corner", "area_id": "desk",
                         "name": "家", "kind": "home", "home": True},
            "local_environment": {"status": "available", "light": {"status": "unknown"}},
            "destinations": {"status": "available", "nodes": [], "places": []},
            "travel": {"status": "available", "active": False},
            "objects": {"status": "available", "substrate_revision": 1, "here": [],
                        "hands": {"left_hand": None, "right_hand": None},
                        "held": [], "counts": {"here": 0, "hands": 0}},
            "body": {"status": "unavailable", "reason_code": "FIXTURE"},
            "actions": {"status": "available", "verbs": {}},
            "recent_executions": {"status": "available", "items": [], "limit": 10},
        }}

instance = {
    "root": str(role),
    "subject": "chiyo.global",
    "world_home": str(role),
    "supply_socket": str(role / "run" / "supply.sock"),
    "private_items_artifact_id": "art_private_items",
    "artifact_grant_id": "grant_private_items",
    "workspace_id": "ws_default",
}
service = phone_service.PhoneService(instance, world=FixedWorld())
server = phone_server.PhoneHTTPServer(
    ("127.0.0.1", 0), service=service, csrf_token="physical-bookmark-ui-csrf",
)
print("PORT %d" % server.server_address[1])
sys.stdout.flush()
threading.Thread(target=server.serve_forever, daemon=True).start()

for raw in sys.stdin:
    line = raw.strip()
    if line == "quit":
        break
    if line == "untuck old_ticket_01 book_shared":
        act([{
            "op": "PLACE_OR_MOVE",
            "object_id": "old_ticket_01",
            "target_parent_id": "home_staging_corner",
            "placement_relation": "on",
        }], "把书签取出来放回桌上")
        print("UNTOOK old_ticket_01")
        sys.stdout.flush()

server.shutdown()
server.server_close()
`;

async function readDevtoolsPort(profileDir, timeoutMs) {
  const file = path.join(profileDir, 'DevToolsActivePort');
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (existsSync(file)) {
      const lines = readFileSync(file, 'utf8').split(/\r?\n/).filter(Boolean);
      if (lines.length && /^\d+$/.test(lines[0].trim())) return Number(lines[0].trim());
    }
    await sleep(100);
  }
  throw new Error('headless browser did not write DevToolsActivePort');
}

async function openPageTarget(port, url) {
  let response = await fetch(
    'http://127.0.0.1:' + port + '/json/new?' + encodeURIComponent(url),
    {method: 'PUT'}
  );
  if (response.status === 405) {
    response = await fetch('http://127.0.0.1:' + port + '/json/new?' + encodeURIComponent(url));
  }
  if (!response.ok) throw new Error('cannot create CDP target: HTTP ' + response.status);
  const target = await response.json();
  if (!target || !target.webSocketDebuggerUrl) throw new Error('CDP target has no websocket');
  return target.webSocketDebuggerUrl;
}

class Cdp {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.nextId = 1;
    this.pending = new Map();
    this.ws = null;
  }

  async connect() {
    this.ws = new WebSocket(this.wsUrl);
    this.ws.addEventListener('message', (event) => {
      const message = JSON.parse(String(event.data));
      if (message.id && this.pending.has(message.id)) {
        const entry = this.pending.get(message.id);
        this.pending.delete(message.id);
        if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
        else entry.resolve(message.result);
      }
    });
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('CDP websocket open timeout')), 15000);
      this.ws.addEventListener('open', () => { clearTimeout(timer); resolve(); }, {once: true});
      this.ws.addEventListener('error', (event) => { clearTimeout(timer); reject(event.error || new Error('CDP websocket error')); }, {once: true});
    });
  }

  send(method, params) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, {resolve, reject});
      this.ws.send(JSON.stringify({id, method, params: params || {}}));
    });
  }

  async evaluate(expression) {
    const result = await this.send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true
    });
    if (result.exceptionDetails) {
      throw new Error('page evaluation failed: ' + JSON.stringify(result.exceptionDetails));
    }
    return result.result ? result.result.value : undefined;
  }

  async waitFor(expression, timeoutMs, label) {
    const deadline = Date.now() + (timeoutMs || 20000);
    let last = undefined;
    while (Date.now() < deadline) {
      last = await this.evaluate(expression);
      if (last) return last;
      await sleep(120);
    }
    throw new Error('timeout waiting for ' + (label || expression));
  }

  async screenshot(file) {
    const shot = await this.send('Page.captureScreenshot', {format: 'png', captureBeyondViewport: false});
    writeFileSync(file, Buffer.from(shot.data, 'base64'));
  }

  close() {
    try { this.ws && this.ws.close(); } catch (_error) { /* ignore */ }
  }
}

test('房间物件卡显示真实书签；点击看到只读入口；私有明细不泄漏；移走后不留陈旧关系', {timeout: 180000}, async (t) => {
  if (!CHROME) {
    t.skip('本机没有找到 Chrome/Edge；设置 NYAIRO_CHROME 后重跑');
    return;
  }
  const work = mkdtempSync(path.join(tmpdir(), 'nyairo-bookmark-ui-'));
  const role = path.join(work, 'role');
  const profile = path.join(work, 'chrome-profile');
  const bootstrapPath = path.join(work, 'bootstrap_physical_bookmark_ui.py');
  mkdirSync(role);
  mkdirSync(profile);
  mkdirSync(SCREENSHOT_DIR, {recursive: true});
  writeFileSync(bootstrapPath, BOOTSTRAP, 'utf8');

  let python = null;
  let chrome = null;
  let cdp = null;
  try {
    python = spawn(PYTHON, ['-I', '-X', 'utf8', '-B', bootstrapPath, ROOT, role], {
      cwd: ROOT,
      env: Object.assign({}, process.env, {
        PYTHONIOENCODING: 'utf-8',
        PYTHONUTF8: '1'
      }),
      stdio: ['pipe', 'pipe', 'pipe']
    });
    let pythonStderr = '';
    python.stderr.on('data', (chunk) => { pythonStderr += chunk.toString('utf8'); });
    const portLine = await waitForLine(python, (line) => line.startsWith('PORT '), 30000);
    const serverPort = Number(portLine.slice(5));
    assert.ok(serverPort > 0, 'phone server should bind a real loopback port');

    chrome = spawn(CHROME, [
      '--headless=new',
      '--disable-gpu',
      '--no-first-run',
      '--no-default-browser-check',
      '--disable-background-networking',
      '--disable-component-update',
      '--disable-domain-reliability',
      '--disable-extensions',
      '--disable-sync',
      '--metrics-recording-only',
      '--mute-audio',
      '--no-pings',
      '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1',
      '--window-size=430,900',
      '--user-data-dir=' + profile,
      '--remote-debugging-port=0',
      'about:blank'
    ], {stdio: 'ignore'});
    const devtoolsPort = await readDevtoolsPort(profile, 20000);
    const baseUrl = 'http://127.0.0.1:' + serverPort + '/';
    const wsUrl = await openPageTarget(devtoolsPort, baseUrl);

    cdp = new Cdp(wsUrl);
    await cdp.connect();
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Page.navigate', {url: baseUrl});

    await cdp.waitFor(
      'document.readyState === "complete" && !!document.querySelector("button.tile[aria-label^=\\"世界\\"]")',
      20000,
      'home screen / world tile'
    );
    const clickedWorld = await cdp.evaluate(`(() => {
      const tile = Array.from(document.querySelectorAll('button.tile'))
        .find((node) => (node.getAttribute('aria-label') || '').startsWith('世界'));
      if (!tile) return false;
      tile.click();
      return true;
    })()`);
    assert.equal(clickedWorld, true, 'world tile should be clickable');

    await cdp.waitFor(
      'document.querySelector("#screen-body") && document.querySelector("#screen-body").innerText.includes("手边")',
      20000,
      'world objects panel'
    );
    await cdp.waitFor(
      'document.querySelectorAll(".physical-bookmark").length === 2',
      20000,
      'two bookmark cards from the v02 projection, with an empty /world list'
    );

    const cardText = (title) => `(() => {
      const item = Array.from(document.querySelectorAll('#screen-body .list-item'))
        .find((node) => (node.querySelector('.list-title') || {}).textContent === ${JSON.stringify(title)});
      return item ? item.innerText : null;
    })()`;

    const scrollCard = (title) => `(() => {
      const item = Array.from(document.querySelectorAll('#screen-body .list-item'))
        .find((node) => (node.querySelector('.list-title') || {}).textContent === ${JSON.stringify(title)});
      if (!item) return false;
      item.scrollIntoView({block: 'center'});
      return true;
    })()`;

    const sharedText = await cdp.evaluate(cardText('四页便笺本'));
    assert.ok(sharedText && sharedText.includes('夹着「旧车票」'), 'shared marker label should be visible');
    assert.ok(sharedText.includes('第 1 页'), 'shared marker page should be visible');
    assert.equal(sharedText.includes('第一页的字'), false, 'page body must never be rendered');
    assert.equal(sharedText.includes('能拿'), false, 'the book card must come from the v02 projection, not a /world twin');

    const privateText = await cdp.evaluate(cardText('有私密书签的便笺'));
    assert.ok(privateText && privateText.includes('夹着一枚书签'), 'private marker should only say it is tucked in');
    assert.equal(privateText.includes('私密纸条'), false, 'private marker name must not leak');
    assert.equal(privateText.includes('第 1 页'), false, 'private marker page must not leak');
    assert.equal(privateText.includes('第一页的字'), false, 'private page body must not leak');
    assert.ok(privateText.includes('明细没有共享给这一侧'), 'withheld notice should be visible');

    assert.equal(await cdp.evaluate(scrollCard('四页便笺本')), true, 'shared card should scroll into view');
    await sleep(200);
    await cdp.screenshot(path.join(SCREENSHOT_DIR, 'physical-bookmark-ui-list.png'));

    const clickedShared = await cdp.evaluate(`(() => {
      const item = Array.from(document.querySelectorAll('#screen-body .list-item'))
        .find((node) => (node.querySelector('.list-title') || {}).textContent === '四页便笺本');
      if (!item) return false;
      const button = Array.from(item.querySelectorAll('button')).find((node) => node.innerText.includes('查看书签'));
      if (!button) return false;
      button.click();
      return true;
    })()`);
    assert.equal(clickedShared, true, 'bookmark button on the shared book should be clickable');
    await cdp.waitFor('!!document.querySelector(".sheet")', 10000, 'bookmark sheet');
    await cdp.waitFor(
      '!document.getAnimations().some(function (a) { return a.playState === "running"; })',
      10000,
      'sheet enter animation finished before the screenshot'
    );
    const sharedSheet = await cdp.evaluate('document.querySelector(".sheet").innerText');
    assert.ok(sharedSheet.includes('书签：旧车票'), 'sheet should name the visible marker');
    assert.ok(sharedSheet.includes('夹在：第 1 页（她已经翻到的页）'), 'sheet should show the obtained page');
    assert.ok(sharedSheet.includes('不会替她翻动书页'), 'sheet should state it never turns the page');
    assert.equal(sharedSheet.includes('第一页的字'), false, 'sheet must not render page body');
    assert.equal(sharedSheet.includes('读入口'), false, 'sheet must not use implementation wording');
    assert.equal(sharedSheet.includes('只读指针'), false, 'sheet must not use implementation wording');
    await cdp.screenshot(path.join(SCREENSHOT_DIR, 'physical-bookmark-ui-sheet.png'));

    await cdp.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll('.sheet-actions button'))
        .find((node) => node.innerText.trim() === '取消');
      if (button) button.click();
    })()`);
    await cdp.waitFor('!document.querySelector(".sheet")', 10000, 'sheet closed');

    const clickedPrivate = await cdp.evaluate(`(() => {
      const item = Array.from(document.querySelectorAll('#screen-body .list-item'))
        .find((node) => (node.querySelector('.list-title') || {}).textContent === '有私密书签的便笺');
      if (!item) return false;
      const button = Array.from(item.querySelectorAll('button')).find((node) => node.innerText.includes('查看书签'));
      if (!button) return false;
      button.click();
      return true;
    })()`);
    assert.equal(clickedPrivate, true, 'bookmark button on the private book should be clickable');
    await cdp.waitFor('!!document.querySelector(".sheet")', 10000, 'private bookmark sheet');
    const privateSheet = await cdp.evaluate('document.querySelector(".sheet").innerText');
    assert.ok(privateSheet.includes('书签：明细没有共享给这一侧'), 'private sheet should withhold details');
    assert.equal(privateSheet.includes('私密纸条'), false, 'private sheet must not name the marker');
    assert.equal(privateSheet.includes('第 1 页'), false, 'private sheet must not show a page');
    assert.equal(privateSheet.includes('第一页的字'), false, 'private sheet must not show page body');

    await cdp.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll('.sheet-actions button'))
        .find((node) => node.innerText.trim() === '取消');
      if (button) button.click();
    })()`);
    await cdp.waitFor('!document.querySelector(".sheet")', 10000, 'sheet closed before refresh');

    python.stdin.write('untuck old_ticket_01 book_shared\n');
    await waitForLine(python, (line) => line === 'UNTOOK old_ticket_01', 20000);

    const clickedRefresh = await cdp.evaluate(`(() => {
      const button = Array.from(document.querySelectorAll('.screen-actions button'))
        .find((node) => node.innerText.includes('刷新'));
      if (!button) return false;
      button.click();
      return true;
    })()`);
    assert.equal(clickedRefresh, true, 'world refresh should be clickable');

    await cdp.waitFor(
      `(() => {
        const rows = Array.from(document.querySelectorAll(".physical-bookmark"));
        return rows.length === 1 && !rows.some((node) => node.innerText.includes("旧车票"));
      })()`,
      20000,
      'stale bookmark entry removed after the marker is taken out'
    );
    assert.equal(
      await cdp.evaluate(cardText('四页便笺本')),
      null,
      'a card carried only by the projection should leave the hand area once its marker is gone'
    );
    assert.equal(await cdp.evaluate(
      'Array.from(document.querySelectorAll(".physical-bookmark")).some((node) => node.innerText.includes("旧车票"))'
    ), false, 'removed marker name must not linger in any bookmark row');
    const afterPrivate = await cdp.evaluate(cardText('有私密书签的便笺'));
    assert.ok(afterPrivate && afterPrivate.includes('夹着一枚书签'), 'the remaining private marker stays visible');

    assert.equal(await cdp.evaluate(scrollCard('有私密书签的便笺')), true, 'remaining card should scroll into view');
    await sleep(300);
    await cdp.screenshot(path.join(SCREENSHOT_DIR, 'physical-bookmark-ui-after-removal.png'));
  } finally {
    if (cdp) cdp.close();
    killTree(chrome);
    if (python && python.exitCode === null) {
      try { python.stdin.write('quit\n'); } catch (_error) { /* ignore */ }
      await sleep(300);
      killTree(python);
    }
    try { rmSync(work, {recursive: true, force: true}); } catch (_error) { /* Windows may still hold a file */ }
  }
});

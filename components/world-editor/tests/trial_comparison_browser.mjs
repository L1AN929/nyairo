// Actual world-editor UI and Python HTTP server, with isolated data and headless Chrome.
// node components/world-editor/tests/trial_comparison_browser.mjs --repo <repo> --work <scratch> --output <output>
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';

const args=process.argv.slice(2);
const arg=(name,fallback)=>{const i=args.indexOf(name);return i<0?fallback:args[i+1];};
const repo=path.resolve(arg('--repo',path.join(path.dirname(fileURLToPath(import.meta.url)),'../../..')));
const work=path.resolve(arg('--work',path.join(os.tmpdir(),'nyairo-trial-comparison-browser')));
const output=path.resolve(arg('--output',path.join(work,'output')));
const runDir=path.join(work,new Date().toISOString().replace(/[:.]/g,'-'));
fs.mkdirSync(runDir,{recursive:true});fs.mkdirSync(output,{recursive:true});
const result={scope:'Real editor UI + real Python HTTP + isolated physics; no model or live profile',runDir,checks:[],screenshots:[],layouts:[]};
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
let python,browser,cdp,origin,serverOutput='';
const requests=[],responses=[];
let failNextTrial=false,holdNextTrial=false,heldResponse=null;

async function until(fn,name,timeout=15000){const end=Date.now()+timeout;do{if(await fn())return;await delay(80);}while(Date.now()<end);throw Error('Timed out: '+name);}
class CDP{
  constructor(ws){this.ws=ws;this.seq=0;this.pending=new Map();this.exceptions=[];this.external=[];}
  static async connect(url){const ws=new WebSocket(url);await new Promise((res,rej)=>{ws.addEventListener('open',res,{once:true});ws.addEventListener('error',rej,{once:true});});const c=new CDP(ws);
    ws.addEventListener('message',async event=>{const m=JSON.parse(String(event.data)),p=c.pending.get(m.id);if(p){clearTimeout(p.timer);c.pending.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);return;}
      if(m.method==='Runtime.exceptionThrown')c.exceptions.push(m.params.exceptionDetails);
      if(m.method==='Fetch.requestPaused'){
        const e=m.params,isTrial=new URL(e.request.url).pathname==='/api/nyairo/trial-hour';
        try{
          if(e.responseStatusCode){
            if(isTrial&&e.responseStatusCode===200){const b=await c.call('Fetch.getResponseBody',{requestId:e.requestId});responses.push(JSON.parse(b.base64Encoded?Buffer.from(b.body,'base64').toString():b.body));}
            if(isTrial&&holdNextTrial){holdNextTrial=false;heldResponse=e;return;}
            await c.call('Fetch.continueRequest',{requestId:e.requestId});return;
          }
          const allowed=e.request.url.startsWith(origin+'/')||/^(data:|blob:)/.test(e.request.url);
          if(!allowed){c.external.push(e.request.url);await c.call('Fetch.failRequest',{requestId:e.requestId,errorReason:'BlockedByClient'});return;}
          requests.push({url:e.request.url,method:e.request.method,body:e.request.postData?JSON.parse(e.request.postData):null});
          if(isTrial&&failNextTrial){failNextTrial=false;await c.call('Fetch.failRequest',{requestId:e.requestId,errorReason:'ConnectionFailed'});return;}
          await c.call('Fetch.continueRequest',{requestId:e.requestId});
        }catch(error){c.exceptions.push({tooling:String(error)});}
      }
    });await c.call('Page.enable');await c.call('Runtime.enable');
    await c.call('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'},{urlPattern:'*/api/nyairo/trial-hour',requestStage:'Response'}]});return c;
  }
  call(method,params={}){const id=++this.seq;return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{this.pending.delete(id);reject(Error('CDP timeout: '+method));},20000);this.pending.set(id,{resolve,reject,timer});this.ws.send(JSON.stringify({id,method,params}));});}
  async eval(body){const r=await this.call('Runtime.evaluate',{expression:'(async()=>{'+body+'})()',returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
}
async function click(selector){let p;await until(async()=>{p=await cdp.eval(`const e=document.querySelector(${JSON.stringify(selector)});if(!e||e.disabled)return null;e.scrollIntoView({block:'center',behavior:'instant'});const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return r.width&&r.height&&e.contains(document.elementFromPoint(x,y))?{x,y}:null;`);return !!p;},'clickable '+selector);await cdp.call('Input.dispatchMouseEvent',{type:'mousePressed',...p,button:'left',clickCount:1});await cdp.call('Input.dispatchMouseEvent',{type:'mouseReleased',...p,button:'left',clickCount:1});}
async function key(key,code,virtual,text){for(const type of ['keyDown','keyUp'])await cdp.call('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:virtual,...(type==='keyDown'&&text?{text,unmodifiedText:text}:{})});}
async function fill(selector,value){await click(selector);await cdp.call('Input.dispatchKeyEvent',{type:'keyDown',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2});await cdp.call('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2});await cdp.call('Input.insertText',{text:String(value)});await key('Tab','Tab',9);}
async function capacity(value){await click('[data-list-object="round-table"]');await fill('[data-matter="capacity_slots"]',value);}
const capacityValue=()=>cdp.eval('return document.querySelector("[data-matter=capacity_slots]")?.value;');
const status=()=>cdp.eval('return document.getElementById("trial-compare-status").textContent;');
const enabled=id=>cdp.eval(`return !document.getElementById(${JSON.stringify(id)}).disabled;`);
async function confirm(){await until(()=>cdp.eval('return document.getElementById("confirm-dialog").open;'),'confirmation dialog');await click('#confirm-dialog button[value="ok"]');}
async function capture(){await click('#trial-baseline-btn');if(await cdp.eval('return document.getElementById("confirm-dialog").open;'))await confirm();await until(async()=>/改造前方案已保留/.test(await status()),'captured baseline');}
async function compare(){const n=responses.length;await click('#trial-compare-btn');await until(async()=>responses.length>n&&await enabled('trial-keep-btn'),'comparison complete');return responses.at(-1);}
async function check(name,fn){await fn();result.checks.push({name,passed:true});console.log('PASS '+name);}
async function screenshot(name){const file=path.join(output,'trial-comparison-'+name+'.png');const shot=await cdp.call('Page.captureScreenshot',{format:'png'});fs.writeFileSync(file,Buffer.from(shot.data,'base64'));result.screenshots.push(file);}
async function launch(){
  const editor=path.join(repo,'components/world-editor');
  python=spawn(arg('--python','python'),['-u','-B',path.join(editor,'server.py'),'--port','0','--data-dir',path.join(runDir,'editor-data')],{cwd:editor,windowsHide:true,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',NYAIRO_EDITOR_WORLD_PACKAGE:''},stdio:['ignore','pipe','pipe']});
  const log=fs.createWriteStream(path.join(runDir,'server.log'));python.stdout.on('data',b=>{serverOutput+=b.toString();log.write(b);});python.stderr.pipe(log);
  await until(()=>{const m=serverOutput.match(/http:\/\/127\.0\.0\.1:\d+/);if(m)origin=m[0];return !!origin;},'isolated Python server',20000);
  const candidates=[process.env.NYAIRO_TEST_CHROME,'C:/Program Files/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Google/Chrome/Application/chrome.exe','C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe','/usr/bin/google-chrome','/usr/bin/chromium'];
  const exe=candidates.find(x=>x&&fs.existsSync(x));assert(exe,'Chrome/Edge missing');
  const profile=path.join(runDir,'chrome-profile');
  browser=spawn(exe,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-component-update','--disable-sync','--disable-extensions','--remote-debugging-address=127.0.0.1','--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:['ignore','ignore','pipe']});browser.stderr.pipe(fs.createWriteStream(path.join(runDir,'chrome.log')));
  await until(()=>fs.existsSync(path.join(profile,'DevToolsActivePort')),'headless Chrome',20000);
  const port=fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0],pages=await(await fetch('http://127.0.0.1:'+port+'/json/list')).json();
  cdp=await CDP.connect(pages.find(x=>x.type==='page').webSocketDebuggerUrl);
  await cdp.call('Emulation.setDeviceMetricsOverride',{width:1280,height:1100,deviceScaleFactor:1,mobile:false});
  await cdp.call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  await cdp.call('Page.navigate',{url:origin});
  await until(()=>cdp.eval('return document.querySelector("[data-list-object=round-table]")&&!document.getElementById("trial-baseline-btn").disabled;'),'editor ready');
  await click('#feedback-panel > summary');
}
async function test(){
  await launch();
  const before=await(await fetch(origin+'/api/bootstrap')).json();
  await check('keyboard captures baseline; real property edit produces two actual trial results',async()=>{
    await cdp.eval('document.getElementById("trial-baseline-btn").focus();');await key('Enter','Enter',13,'\r');
    await until(async()=>/改造前方案已保留/.test(await status()),'keyboard baseline');
    await capacity(8);assert.equal(await capacityValue(),'8');const r=await compare();
    assert(r.comparison);assert.equal(r.llm_calls,0);assert.equal(r.real_lived_state_touched,false);
    const find=side=>side.discovered_zones.find(x=>x.zone_id==='round-table');
    assert.equal(find(r.comparison.baseline).capacity_slots,4);assert.equal(find(r.comparison.candidate).capacity_slots,8);
    const change=r.comparison.diff.zones.changed.find(x=>x.id==='round-table').changes.find(x=>x.field==='capacity_slots');assert.deepEqual(change,{field:'capacity_slots',before:4,after:8});
    assert.equal(await cdp.eval('return document.querySelectorAll("[data-comparison-side]").length;'),2);
    assert.match(await cdp.eval('return document.getElementById("trial-comparison-diff").textContent;'),/盛放格位.*4\s*→\s*8/);
    const sent=requests.filter(x=>new URL(x.url).pathname==='/api/nyairo/trial-hour').at(-1).body;
    assert.equal(sent.package.objects.find(x=>x.id==='round-table').matter_profile.capacity_slots,4);
    assert.equal(sent.compare_package.objects.find(x=>x.id==='round-table').matter_profile.capacity_slots,8);
    assert.equal(r.comparison.baseline.hour,r.comparison.candidate.hour);assert.equal(r.comparison.baseline.weather,r.comparison.candidate.weather);
    const after=await(await fetch(origin+'/api/bootstrap')).json();assert.deepEqual(after.draft,before.draft);assert.deepEqual(after.trials,before.trials);
  });
  await check('desktop and mobile show readable paired results without overflow',async()=>{
    if(await cdp.eval('return document.documentElement.dataset.theme!=="light";'))await click('#editor-theme-btn');
    for(const width of [1280,390]){
      await cdp.call('Emulation.setDeviceMetricsOverride',{width,height:width===390?1600:1100,deviceScaleFactor:1,mobile:false});
      await cdp.eval('document.getElementById("trial-comparison-panel").scrollIntoView({block:"start",behavior:"instant"});');await delay(150);
      const m=await cdp.eval('const root=document.getElementById("trial-comparison-panel"),r=root.getBoundingClientRect();return {width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth+1,localOverflow:root.scrollWidth>root.clientWidth+1,left:r.left,right:r.right,columns:getComputedStyle(root.querySelector(".trial-comparison-columns")).gridTemplateColumns};');
      result.layouts.push(m);assert.equal(m.overflow,false);assert.equal(m.localOverflow,false);assert(m.left>=0&&m.right<=width+1);await screenshot(width+'-light');
      await cdp.eval('document.getElementById("trial-keep-btn").scrollIntoView({block:"center",behavior:"instant"});');
      assert(await cdp.eval('const e=document.getElementById("trial-keep-btn"),r=e.getBoundingClientRect();return !e.disabled&&r.left>=0&&r.right<=innerWidth&&e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));'));
    }
    await cdp.call('Emulation.setDeviceMetricsOverride',{width:1280,height:1100,deviceScaleFactor:1,mobile:false});
  });
  await check('keep retains candidate draft; explicit save persists it',async()=>{
    await click('#trial-keep-btn');assert.match(await status(),/已保留改造后草稿/);await click('#save-btn');
    await until(()=>cdp.eval('return document.getElementById("save-indicator").textContent==="草稿已保存在本机";'),'saved draft');
    const saved=await(await fetch(origin+'/api/bootstrap')).json();assert.equal(saved.draft.package.objects.find(x=>x.id==='round-table').matter_profile.capacity_slots,8);assert.deepEqual(saved.trials,before.trials);
  });
  await check('revert restores baseline and ordinary undo recovers candidate',async()=>{
    await capture();await capacity(12);await compare();await click('#trial-revert-btn');await confirm();
    await until(async()=>/草稿已恢复到改造前/.test(await status()),'baseline restored');
    await click('[data-list-object="round-table"]');assert.equal(await capacityValue(),'8');
    await click('#undo-btn');await click('[data-list-object="round-table"]');assert.equal(await capacityValue(),'12');
  });
  await check('identical worlds show no physical difference',async()=>{
    await capture();const r=await compare();assert.equal(r.comparison.diff.has_observable_changes,false);
    assert.match(await cdp.eval('return document.getElementById("trial-comparison-diff").textContent;'),/未观察到物理差异/);
  });
  await check('condition and draft changes invalidate prior results',async()=>{
    await cdp.eval('const e=document.getElementById("trial-hour-weather");e.value="rain";e.dispatchEvent(new Event("change",{bubbles:true}));');
    assert.equal(await enabled('trial-keep-btn'),false);assert.equal(await enabled('trial-revert-btn'),false);assert.match(await status(),/修改|变化/);
    await compare();await capacity(14);assert.equal(await enabled('trial-keep-btn'),false);assert.match(await status(),/修改|变化/);
  });
  await check('changed draft rejects an in-flight real response',async()=>{
    holdNextTrial=true;await click('#trial-compare-btn');await until(()=>!!heldResponse,'held real response');
    await capacity(15);await cdp.call('Fetch.continueRequest',{requestId:heldResponse.requestId});heldResponse=null;
    await until(async()=>/忽略/.test(await status()),'stale response ignored');assert.equal(await enabled('trial-keep-btn'),false);assert.equal(await capacityValue(),'15');
  });
  await check('cancelled wait does not restore a late real response',async()=>{
    holdNextTrial=true;await click('#trial-compare-btn');await until(()=>!!heldResponse,'held response for cancel');
    await click('#trial-compare-cancel');assert.match(await status(),/已取消等待/);
    await cdp.call('Fetch.continueRequest',{requestId:heldResponse.requestId});heldResponse=null;await delay(180);
    assert.match(await status(),/已取消等待/);assert.equal(await enabled('trial-keep-btn'),false);
    assert.equal(await cdp.eval('return document.querySelectorAll("[data-comparison-side]").length;'),0);assert.equal(await capacityValue(),'15');
  });
  await check('network failure preserves draft and baseline; retry succeeds',async()=>{
    failNextTrial=true;await click('#trial-compare-btn');await until(async()=>/试住未完成/.test(await status()),'network error surfaced');
    assert.equal(await capacityValue(),'15');assert.equal(await enabled('trial-compare-btn'),true);assert.equal(await enabled('trial-keep-btn'),false);
    const r=await compare();assert.equal(r.comparison.candidate.discovered_zones.find(x=>x.zone_id==='round-table').capacity_slots,15);
  });
  await check('new world clears baseline and comparison state',async()=>{
    await click('#new-world');await confirm();await until(()=>cdp.eval('return document.getElementById("world-title").textContent==="新的世界";'),'new world');
    assert.equal(await enabled('trial-compare-btn'),false);assert.equal(await enabled('trial-keep-btn'),false);assert.equal(await cdp.eval('return document.querySelectorAll("[data-comparison-side]").length;'),0);
  });
  await check('no live-world writes, trial-resident mutation, external calls or script exceptions',async()=>{
    const forbidden=requests.filter(r=>r.method!=='GET'&&/\/api\/(?:nyairo\/(?:export|diff-merge)|trials|exports|talk|chat|completions)/.test(new URL(r.url).pathname));assert.deepEqual(forbidden,[]);assert.deepEqual(cdp.exceptions,[]);assert.deepEqual(cdp.external,[]);
  });
}
try{await test();result.passed=true;}catch(error){result.passed=false;result.error=error.stack||String(error);console.error(result.error);process.exitCode=1;if(cdp)try{await screenshot('failure');}catch{}}
finally{
  if(heldResponse&&cdp)try{await cdp.call('Fetch.continueRequest',{requestId:heldResponse.requestId});}catch{}
  result.exceptions=cdp?.exceptions||[];result.blockedExternal=cdp?.external||[];result.actualTrialResponses=responses.length;
  fs.writeFileSync(path.join(runDir,'requests.json'),JSON.stringify(requests,null,2));fs.writeFileSync(path.join(runDir,'trial-responses.json'),JSON.stringify(responses,null,2));
  if(cdp){try{await cdp.call('Browser.close');}catch{}cdp.ws.close();}
  for(const proc of [browser,python])if(proc&&proc.exitCode===null){if(proc===browser)await Promise.race([new Promise(r=>proc.once('exit',r)),delay(1500)]);if(proc.exitCode===null)proc.kill();await Promise.race([new Promise(r=>proc.once('exit',r)),delay(3000)]);}
  result.ownedProcessCleanup={browserPid:browser?.pid,serverPid:python?.pid,browserStopped:!browser||browser.exitCode!==null||browser.signalCode!==null,serverStopped:!python||python.exitCode!==null||python.signalCode!==null,browserExitCode:browser?.exitCode,serverExitCode:python?.exitCode,browserSignal:browser?.signalCode,serverSignal:python?.signalCode};
  for(const proc of [browser,python])if(proc?.pid){try{process.kill(proc.pid,0);result.ownedProcessCleanup.allOwnedPidsGone=false;}catch(error){if(error.code!=='ESRCH')result.ownedProcessCleanup.allOwnedPidsGone=false;}}
  if(result.ownedProcessCleanup.allOwnedPidsGone!==false)result.ownedProcessCleanup.allOwnedPidsGone=true;
  const file=path.join(output,'trial-comparison-browser-results.json');fs.writeFileSync(file,JSON.stringify(result,null,2));console.log(JSON.stringify({passed:result.passed,checks:result.checks.length,result:file,runDir}));
}

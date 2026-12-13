// Actual world-editor UI and Python HTTP server, with isolated data and headless Chrome.
// node components/world-editor/tests/object_provenance_browser.mjs --repo <repo> --work <scratch> --output <output>
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';

const args=process.argv.slice(2);
const arg=(name,fallback)=>{const i=args.indexOf(name);return i<0?fallback:args[i+1];};
const repo=path.resolve(arg('--repo',path.join(path.dirname(fileURLToPath(import.meta.url)),'../../..')));
const work=path.resolve(arg('--work',path.join(os.tmpdir(),'nyairo-object-provenance-browser')));
const output=path.resolve(arg('--output',path.join(work,'output')));
const runDir=path.join(work,new Date().toISOString().replace(/[:.]/g,'-'));
fs.mkdirSync(runDir,{recursive:true});fs.mkdirSync(output,{recursive:true});
const result={scope:'Real editor HTTP + real matter commands + isolated headless browser; no models or live profiles',runDir,checks:[],screenshots:[],layouts:[]};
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
        const e=m.params,isTrial=new URL(e.request.url).pathname==='/api/nyairo/provenance';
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
    await c.call('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'},{urlPattern:'*/api/nyairo/provenance',requestStage:'Response'}]});return c;
  }
  call(method,params={}){const id=++this.seq;return new Promise((resolve,reject)=>{const timer=setTimeout(()=>{this.pending.delete(id);reject(Error('CDP timeout: '+method));},20000);this.pending.set(id,{resolve,reject,timer});this.ws.send(JSON.stringify({id,method,params}));});}
  async eval(body){const r=await this.call('Runtime.evaluate',{expression:'(async()=>{'+body+'})()',returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
}
async function click(selector){let p;await until(async()=>{p=await cdp.eval(`const e=document.querySelector(${JSON.stringify(selector)});if(!e||e.disabled)return null;e.scrollIntoView({block:'center',behavior:'instant'});const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return r.width&&r.height&&e.contains(document.elementFromPoint(x,y))?{x,y}:null;`);return !!p;},'clickable '+selector);await cdp.call('Input.dispatchMouseEvent',{type:'mousePressed',...p,button:'left',clickCount:1});await cdp.call('Input.dispatchMouseEvent',{type:'mouseReleased',...p,button:'left',clickCount:1});}
async function key(key,code,virtual,text){for(const type of ['keyDown','keyUp'])await cdp.call('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:virtual,...(type==='keyDown'&&text?{text,unmodifiedText:text}:{})});}
async function fill(selector,value){await click(selector);await cdp.call('Input.dispatchKeyEvent',{type:'keyDown',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2});await cdp.call('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2});await cdp.call('Input.insertText',{text:String(value)});await key('Tab','Tab',9);}
async function check(name,fn){await fn();result.checks.push({name,passed:true});console.log('PASS '+name);}
async function screenshot(name){const file=path.join(output,'object-provenance-'+name+'.png');const shot=await cdp.call('Page.captureScreenshot',{format:'png'});fs.writeFileSync(file,Buffer.from(shot.data,'base64'));result.screenshots.push(file);}
async function launch(){
  const editor=path.join(repo,'components/world-editor');
  await fixture('setup');
  python=spawn(arg('--python','python'),['-u','-B',path.join(editor,'server.py'),'--port','0','--data-dir',path.join(runDir,'editor-data'),'--instance-root',path.join(runDir,'day')],{cwd:editor,windowsHide:true,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1',NYAIRO_EDITOR_WORLD_PACKAGE:'',HERMES_HOME:path.join(runDir,'profile'),NYAIRO_EDITOR_ALLOWED_ROOTS:runDir},stdio:['ignore','pipe','pipe']});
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

}

async function fixture(action){
 const proc=spawn(arg('--python','python'),['-X','utf8','-B',path.join(repo,'components/world-editor/tests/provenance_fixture.py'),path.join(runDir,'day'),action],{cwd:repo,windowsHide:true,env:{...process.env,HERMES_HOME:path.join(runDir,'profile')},stdio:['ignore','pipe','pipe']});
 let stderr='';proc.stderr.on('data',b=>stderr+=b);const exit=await new Promise(r=>proc.once('exit',r));assert.equal(exit,0,stderr);
}
const pane=()=>cdp.eval('return document.getElementById("object-provenance")?.textContent||"";');
async function inspect(id){await click('[data-list-object="'+id+'"]');await click('[data-provenance-open]');await until(()=>cdp.eval('return !!document.querySelector("[data-provenance-builder]");'),'object result');}
async function test(){
 await launch();const lived=path.join(runDir,'day/world/v08_matter_space.json'),before=fs.readFileSync(lived),stamp=fs.statSync(lived).mtimeMs;
 await check('actual move differs from character impression; read is zero-write',async()=>{
   await inspect('empty-cup');
   assert.match(await cdp.eval('return document.querySelector("[data-provenance-builder]").textContent;'),/备餐台/);
   assert.match(await cdp.eval('return document.querySelector("[data-provenance-character]").textContent;'),/顺手暂放角/);
   assert.match(await pane(),/没有跟上/);assert.match(await pane(),/不等于已证实/);
   assert.deepEqual(fs.readFileSync(lived),before);assert.equal(fs.statSync(lived).mtimeMs,stamp);
 });
 await check('1280 and 390 keyboard operation, safe text, no overflow',async()=>{
   for(const width of [1280,390]){
     await cdp.call('Emulation.setDeviceMetricsOverride',{width,height:1100,deviceScaleFactor:1,mobile:false});
     await cdp.eval('document.querySelector("[data-provenance-open]").focus();');await key('Enter','Enter',13,'\r');
     await until(()=>cdp.eval('return !!document.querySelector("[data-provenance-builder]");'),'keyboard result');
     await cdp.eval('document.getElementById("object-provenance").scrollIntoView({block:"start",behavior:"instant"});');
     const layout=await cdp.eval('const e=document.getElementById("object-provenance"),r=e.getBoundingClientRect();return {width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth+1,localOverflow:e.scrollWidth>e.clientWidth+1,left:r.left,right:r.right};');
     result.layouts.push(layout);assert.equal(layout.overflow,false);assert.equal(layout.localOverflow,false);assert(layout.left>=0&&layout.right<=width+1);await screenshot(String(width));
   }
 });
 await check('switching objects rejects delayed result; unknown source clears content',async()=>{
   await cdp.call('Emulation.setDeviceMetricsOverride',{width:1280,height:1100,deviceScaleFactor:1,mobile:false});
   holdNextTrial=true;await click('[data-provenance-open]');await until(()=>!!heldResponse,'held response');
   await click('[data-list-object="lamp"]');
   await cdp.call('Fetch.continueRequest',{requestId:heldResponse.requestId});heldResponse=null;await delay(150);
   assert.equal(await cdp.eval('return document.querySelectorAll("[data-provenance-builder]").length;'),0);
   await click('[data-provenance-open]');await until(()=>cdp.eval('return document.querySelector("[data-provenance-builder]")?.textContent.includes("水吧灯");'),'second object');
   await click('[data-list-object="round-table"]');await click('[data-provenance-open]');
   await until(async()=>/没有这件物品/.test(await pane()),'unknown source refusal');
   assert.equal(await cdp.eval('return document.querySelectorAll("[data-provenance-builder]").length;'),0);
 });
 await check('real observation updates knowledge; network and corrupt archive clear old result',async()=>{
   await fixture('observe');await inspect('empty-cup');
   assert.match(await cdp.eval('return document.querySelector("[data-provenance-character]").textContent;'),/备餐台/);
   assert.doesNotMatch(await pane(),/没有跟上/);assert.match(await pane(),/看看空杯现在在哪里/);assert.match(await pane(),/关联操作记录/);
   failNextTrial=true;await click('[data-provenance-open]');await until(()=>cdp.eval('return !document.querySelector("[data-provenance-open]").disabled;'),'network error');
   assert.equal(await cdp.eval('return document.querySelectorAll("[data-provenance-builder]").length;'),0);
   await click('[data-provenance-open]');await until(()=>cdp.eval('return !!document.querySelector("[data-provenance-builder]");'),'retry');
   await fixture('corrupt');await click('[data-provenance-open]');await until(async()=>/无法读取/.test(await pane()),'corrupt source refusal');
   assert.equal(await cdp.eval('return document.querySelectorAll("[data-provenance-builder]").length;'),0);
   await screenshot('source-unavailable');
 });
 await check('new world detaches lived inspection; no external calls or script errors',async()=>{
   await click('#new-world');await until(()=>cdp.eval('return document.getElementById("confirm-dialog").open;'),'new world confirmation');await click('#confirm-dialog button[value="ok"]');
   await until(()=>cdp.eval('return document.getElementById("world-title").textContent==="新的世界";'),'new world');
   assert.equal(await cdp.eval('return document.querySelectorAll("[data-provenance-builder]").length;'),0);
   assert.deepEqual(cdp.exceptions,[]);assert.deepEqual(cdp.external,[]);
   assert.equal(requests.filter(r=>r.method!=='GET'&&/\/api\/nyairo\/(export|diff-merge)/.test(new URL(r.url).pathname)).length,0);
 });
}

try{await test();result.passed=true;}catch(error){result.passed=false;result.error=error.stack||String(error);console.error(result.error);process.exitCode=1;if(cdp)try{await screenshot('failure');}catch{}}
finally{
  if(heldResponse&&cdp)try{await cdp.call('Fetch.continueRequest',{requestId:heldResponse.requestId});}catch{}
  result.exceptions=cdp?.exceptions||[];result.blockedExternal=cdp?.external||[];result.actualProvenanceResponses=responses.length;
  fs.writeFileSync(path.join(runDir,'requests.json'),JSON.stringify(requests,null,2));fs.writeFileSync(path.join(runDir,'trial-responses.json'),JSON.stringify(responses,null,2));
  if(cdp){try{await cdp.call('Browser.close');}catch{}cdp.ws.close();}
  for(const proc of [browser,python])if(proc&&proc.exitCode===null){if(proc===browser)await Promise.race([new Promise(r=>proc.once('exit',r)),delay(1500)]);if(proc.exitCode===null)proc.kill();await Promise.race([new Promise(r=>proc.once('exit',r)),delay(3000)]);}
  result.ownedProcessCleanup={browserPid:browser?.pid,serverPid:python?.pid,browserStopped:!browser||browser.exitCode!==null||browser.signalCode!==null,serverStopped:!python||python.exitCode!==null||python.signalCode!==null,browserExitCode:browser?.exitCode,serverExitCode:python?.exitCode,browserSignal:browser?.signalCode,serverSignal:python?.signalCode};
  for(const proc of [browser,python])if(proc?.pid){try{process.kill(proc.pid,0);result.ownedProcessCleanup.allOwnedPidsGone=false;}catch(error){if(error.code!=='ESRCH')result.ownedProcessCleanup.allOwnedPidsGone=false;}}
  if(result.ownedProcessCleanup.allOwnedPidsGone!==false)result.ownedProcessCleanup.allOwnedPidsGone=true;
  const file=path.join(output,'object-provenance-browser-results.json');fs.writeFileSync(file,JSON.stringify(result,null,2));console.log(JSON.stringify({passed:result.passed,checks:result.checks.length,result:file,runDir}));
}

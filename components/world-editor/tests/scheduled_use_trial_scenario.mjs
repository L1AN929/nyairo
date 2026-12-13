import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
export const scope='Real UI scheduled generic use with same plan on both temporary worlds, timers and late-response invalidation';
export async function run(h){
  const {cdp,click,fill,check,screenshot,selectItem,selectValue,add,apply,until,delay,fixtureInfo,responses,result}=h;
  let reader,device;
  const step=(i,name)=>`[data-plan-step="${i}"] [data-plan-field="${name}"]`;
  const status=()=>cdp.eval('return document.getElementById("trial-compare-status").textContent;');
  async function addStep(i,cid,minute){await click('[data-plan-add]');await selectValue(step(i,'object_id'),fixtureInfo.first);assert(await cdp.eval(`return document.activeElement.matches('${step(i,'capability_id')}');`));await selectValue(step(i,'capability_id'),cid);assert(await cdp.eval(`return document.activeElement.closest('[data-plan-step="${i}"]')!==null;`));await fill(step(i,'at_minute'),minute);}
  await check('author generic device/reader then arrange turn-on at0 and reads at1/3; same schedule observes different timers',async()=>{
    await selectItem(fixtureInfo.first);await add('readable');await fill('[data-use-index="0"] [data-use-field="pages"]','按安排真正读到的内容');await add('device');await fill('[data-use-index="1"] [data-use-field="modes"]','关闭，阅读');await fill('[data-use-index="1"] [data-use-field="resource"]','5');await fill('[data-use-index="1"] [data-use-field="cost"]','1');
    await click('[data-use-index="1"] [data-use-advanced] > summary');await click('[data-use-index="1"] [data-use-refresh-modes]');await fill('[data-use-mode="阅读"] [data-use-field="timer"]','2');await click('[data-use-index="0"] [data-use-condition-mode="阅读"]');await apply();await click('#save-btn');
    await until(async()=>!!(await h.body()).objects.find(o=>o.id===fixtureInfo.first).use_profile,'saved authored capabilities');
    [reader,device]=(await h.body()).objects.find(o=>o.id===fixtureInfo.first).use_profile.capabilities;
    await click('#feedback-panel > summary');await click('#trial-use-plan > details > summary');await click('[data-trial-plan-enabled]');
    await addStep(0,device.capability_id,0);await addStep(1,reader.capability_id,1);await addStep(2,reader.capability_id,3);
    await click('#trial-baseline-btn');await until(async()=>/改造前方案已保留/.test(await status()),'baseline');
    await click('[data-use-index="1"] [data-use-advanced] > summary');await fill('[data-use-mode="阅读"] [data-use-field="timer"]','90');await apply();
    await click('#trial-compare-btn');await until(()=>cdp.eval('return !document.getElementById("trial-keep-btn").disabled;'),'scheduled comparison');
    const r=responses.at(-1).comparison,a=r.baseline.use_trials.rows,b=r.candidate.use_trials.rows;
    assert.deepEqual(a.map(r=>r.at_minute),[0,1,3]);assert.equal(a[1].page_content_cn,'按安排真正读到的内容');assert.equal(a[2].reason_code,'USE_CONDITION_UNMET');assert(!a[2].page_content_cn);assert.equal(b[2].page_content_cn,'按安排真正读到的内容');
    assert.match(await cdp.eval('return document.querySelector("[data-comparison-side=baseline]").textContent;'),/第 3 分钟.*条件未满足/s);
  });
  await check('mobile steps and keyboard edit; backwards schedule blocked; changing plan discards late result',async()=>{
    await until(()=>cdp.eval('return document.getElementById("toast").hidden;'),'toast cleared');
    for(const width of [1280,390]){
      await cdp.call('Emulation.setDeviceMetricsOverride',{width,height:1200,deviceScaleFactor:1,mobile:false});await cdp.eval('document.getElementById("trial-use-plan").scrollIntoView({block:"start",behavior:"instant"});');
      const m=await cdp.eval('const e=document.getElementById("trial-use-plan");return {width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth+1,localOverflow:e.scrollWidth>e.clientWidth+1};');result.layouts.push(m);assert(!m.overflow&&!m.localOverflow);await screenshot('scheduled-'+width);
    }
    await fill(step(2,'at_minute'),0);const count=responses.length;await click('#trial-compare-btn');await until(async()=>/先后顺序/.test(await status()),'backwards schedule error');assert.equal(responses.length,count);
    await fill(step(2,'at_minute'),3);h.holdNext();await click('#trial-compare-btn');await until(()=>!!h.held(),'held scheduled response');await fill(step(2,'at_minute'),4);await h.release();await until(async()=>/忽略/.test(await status()),'stale schedule ignored');
    assert(await cdp.eval('return document.getElementById("trial-keep-btn").disabled;'));
    await cdp.eval('document.getElementById("trial-compare-btn").focus();');await h.key('Enter','Enter',13,'\r');await until(()=>cdp.eval('return !document.getElementById("trial-keep-btn").disabled;'),'fresh schedule via keyboard');assert.equal(responses.at(-1).comparison.candidate.use_trials.rows[2].at_minute,4);
  });
  await check('same arrangement supports single trial; default returns without plan; no real state or hidden processes',async()=>{
    await click('#trial-hour-btn');await until(()=>cdp.eval('return !!document.querySelector("#rule-results .trial-use-results");'),'single scheduled trial');assert.deepEqual(responses.at(-1).use_trials.rows.map(r=>r.at_minute),[0,1,4]);
    h.holdNext();await click('#trial-hour-btn');await until(()=>!!h.held(),'held single trial');await fill(step(2,'at_minute'),5);await h.release();await until(()=>cdp.eval('return document.getElementById("toast").textContent.includes("试用安排已变化");'),'stale single ignored');
    assert(await cdp.eval('return !document.querySelector("#rule-results .trial-use-results");'));
    await click('[data-trial-plan-enabled]');await click('#trial-hour-btn');await until(()=>cdp.eval('return !!document.querySelector("#rule-results .trial-use-results");'),'default trial');assert.equal(responses.at(-1).use_trials.rows.length,2);assert(!('at_minute' in responses.at(-1).use_trials.rows[0]));
    for(const reply of responses){assert.equal(reply.llm_calls,0);assert.equal(reply.real_lived_state_touched,false);}
    assert.deepEqual(cdp.exceptions,[]);assert.deepEqual(cdp.external,[]);
    fs.writeFileSync(path.join(h.output,'scheduled-results.json'),JSON.stringify(responses,null,2));
  });
}

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

export const scope='Real advanced authoring form -> saved WorldGen -> production precondition, cost, light, timer and free stop; synthetic time only';
export async function run(h){
  const {cdp,click,key,fill,check,screenshot,fixture,selectItem,selectValue,useStatus,add,apply,body,until,fixtureInfo,runDir,output,result}=h;
  const cap=i=>`[data-use-index="${i}"]`;
  const field=(i,f)=>`${cap(i)} [data-use-field="${f}"]`;
  const mode=(i,m,f)=>`${cap(i)} [data-use-mode="${m}"] [data-use-field="${f}"]`;
  const openAdvanced=async i=>{if(!await cdp.eval(`return document.querySelector('${cap(i)} [data-use-advanced]').open;`))await click(`${cap(i)} [data-use-advanced] > summary`);};
  const saved=async()=> (await body()).objects.find(o=>o.id===fixtureInfo.first).use_profile;
  let profile;
  await check('configure reading gated by a timed light device; refresh retains text and advanced values',async()=>{
    await selectItem(fixtureInfo.first);await add('readable');
    await fill(field(0,'pages'),'通用配置第一段。\n---\n开机后才可读到的第二段。');
    await click(field(0,'partner'));await click(field(0,'light'));
    await add('device');await fill(field(1,'modes'),'关闭，阅读');await fill(field(1,'resource'),'5');await fill(field(1,'cost'),'1');await click(field(1,'partner'));
    await openAdvanced(1);await click(`${cap(1)} [data-use-refresh-modes]`);
    assert.match(await cdp.eval(`return document.querySelector('${field(0,'pages')}').value;`),/第二段/);
    await fill(field(1,'resource-label'),'电量');await fill(field(1,'resource-key'),'通用电量');await fill(field(1,'capacity'),'8');await fill(field(1,'cooldown'),'10');
    await fill(mode(1,'关闭','mode-cost'),'0');await selectValue(mode(1,'关闭','mode-light'),'off');await click(mode(1,'关闭','stop'));
    await fill(mode(1,'阅读','mode-cost'),'2');await selectValue(mode(1,'阅读','mode-light'),'soft');await fill(mode(1,'阅读','timer'),'2');await selectValue(mode(1,'阅读','timer-target'),'关闭');
    await fill(field(0,'step-pages'),'2');await click(`${cap(0)} [data-use-condition-mode="阅读"]`);
    await apply();await click('#save-btn');await until(async()=>!!(await saved())?.capabilities?.[1]?.mode_timeouts,'saved advanced data');
    profile=await saved();const [r,d]=profile.capabilities;
    assert.deepEqual(r.requires_modes,[{capability_id:d.capability_id,modes:['阅读']}]);assert.equal(r.default_step_pages,2);
    assert.deepEqual(d.mode_costs,{'关闭':0,'阅读':2});assert.deepEqual(d.mode_timeouts,{'阅读':{minutes:2,next_mode:'关闭'}});assert.deepEqual(d.stop_modes,['关闭']);assert.equal(d.resource_capacity,8);assert.equal(d.cooldown_minutes,10);
  });
  await check('reload and mobile keyboard preserve advanced config; invalid stop/timer and renamed targets never silently change draft',async()=>{
    await cdp.call('Page.navigate',{url:h.origin});await until(()=>cdp.eval('return !!document.querySelector("[data-list-object]");'),'reload');await selectItem(fixtureInfo.first);await openAdvanced(1);
    await selectValue(mode(1,'关闭','mode-light'),'bright');await click('[data-use-apply]');await until(async()=>/配置无效/.test(await useStatus()),'stop light rejected');assert.deepEqual(await saved(),profile);
    await selectValue(mode(1,'关闭','mode-light'),'off');await selectValue(mode(1,'阅读','timer-target'),'阅读');await click('[data-use-apply]');await until(async()=>/配置无效/.test(await useStatus()),'timed target rejected');assert.deepEqual(await saved(),profile);
    await selectValue(mode(1,'阅读','timer-target'),'关闭');await fill(field(1,'modes'),'停用，阅读');await fill(field(1,'initial'),'停用');await click(`${cap(1)} [data-use-refresh-modes]`);
    assert.equal(await cdp.eval(`return document.querySelector('${mode(1,'阅读','timer-target')}').value;`),'关闭');
    await click('[data-use-apply]');await until(async()=>/配置无效/.test(await useStatus()),'stale mode rejected');assert.deepEqual(await saved(),profile);
    // Return to the saved draft; an invalid edit is not an implicit migration.
    await cdp.call('Page.navigate',{url:h.origin});await until(()=>cdp.eval('return !!document.querySelector("[data-list-object]");'),'reload unchanged');await selectItem(fixtureInfo.first);
    for(const width of [1280,390]){
      await cdp.call('Emulation.setDeviceMetricsOverride',{width,height:1200,deviceScaleFactor:1,mobile:false});await openAdvanced(1);
      await cdp.eval(`document.querySelector('${field(1,'cooldown')}').focus();`);await key('Tab','Tab',9);
      assert(await cdp.eval('return document.activeElement.matches("[data-use-refresh-modes]");'));
      await key('Enter','Enter',13,'\r');assert.equal(await cdp.eval(`return document.querySelector('${mode(1,'阅读','timer')}').value;`),'2');
      await cdp.eval('document.querySelector("[data-use-apply]").focus();');await key('Enter','Enter',13,'\r');await until(async()=>/已应用到草稿/.test(await useStatus()),'keyboard apply');
      await openAdvanced(1);await cdp.eval(`document.querySelector('${cap(1)} [data-use-advanced]').scrollIntoView({block:'start',behavior:'instant'});`);
      const m=await cdp.eval('const e=document.querySelector(".object-use-profile");return {width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth+1,localOverflow:e.scrollWidth>e.clientWidth+1};');result.layouts.push(m);assert(!m.overflow&&!m.localOverflow);await screenshot('advanced-'+width);
    }
    await click('#save-btn');await until(async()=>JSON.stringify(await saved())===JSON.stringify(profile),'roundtrip unchanged');
  });
  await check('cyclic conditions reject; removed dependencies require explicit clearing; consumption warmth persists',async()=>{
    await cdp.call('Emulation.setDeviceMetricsOverride',{width:1280,height:1200,deviceScaleFactor:1,mobile:false});await selectItem(fixtureInfo.second);await add('device');await add('device');
    await openAdvanced(0);await click(`${cap(0)} [data-use-condition-mode="运行"]`);await openAdvanced(1);await click(`${cap(1)} [data-use-condition-mode="运行"]`);
    await click('[data-use-apply]');await until(async()=>/配置无效/.test(await useStatus()),'cycle rejected');assert(!(await body()).objects.find(o=>o.id===fixtureInfo.second).use_profile);
    await click('[data-use-remove="1"]');await openAdvanced(0);assert.match(await cdp.eval(`return document.querySelector('${cap(0)} [data-use-advanced]').textContent;`),/已移除的设备/);
    await click('[data-use-apply]');await until(async()=>/配置无效/.test(await useStatus()),'dangling condition rejected');
    await click(`${cap(0)} [data-use-condition-mode="运行"]`);await add('consume');await openAdvanced(1);await selectValue(field(1,'warmth'),'cooling');await fill(field(1,'thirst'),'0.2');await apply();await click('#save-btn');
    await until(async()=>!!(await body()).objects.find(o=>o.id===fixtureInfo.second).use_profile,'cleared dependency saved');
    const [d,c]=(await body()).objects.find(o=>o.id===fixtureInfo.second).use_profile.capabilities;assert(!d.requires_modes);assert.equal(c.warmth_effect,'cooling');assert.equal(c.need_effects.thirst,0.2);
  });
  await check('actual exported rules gate reads, spend mode cost, illuminate, time out and freely stop during cooldown; fresh process continues',async()=>{
    const pkg=await body();const exported=await cdp.eval(`return await(await fetch('/api/exports',{method:'POST',headers:{'Content-Type':'application/json','X-Nyairo-Editor':'1'},body:JSON.stringify({kind:'world',package:${JSON.stringify(pkg)}})})).json();`);
    const actual=await fixture('advanced',path.join(runDir,'editor-data',exported.local_file));
    assert.equal(actual.off.rejected,'USE_CONDITION_UNMET');assert.equal(actual.powered.resource_left,3);assert.equal(actual.powered.resource_cost_applied,2);
    assert.equal(actual.read.current_page,2);assert.match(actual.read.page_content_cn,/第二段/);assert.equal(actual.before.local_light,'soft_lamp');
    assert(actual.settled.settled_items>0);assert.equal(actual.after_timer.rejected,'USE_CONDITION_UNMET');assert.equal(actual.cooling.rejected,'COOLDOWN_ACTIVE');
    assert.equal(actual.restarted.resource_left,1);assert.equal(actual.stopped.current_mode,'关闭');assert.equal(actual.stopped.resource_cost_applied,0);assert.equal(actual.stopped.resource_left,1);assert.equal(actual.stopped.cooldown_until_iso,actual.restarted.cooldown_until_iso);
    const reread=await fixture('advanced-reread'),obj=reread.objects.find(o=>o.object_id===actual.id),state=obj.use_state.by_capability;
    assert.equal(state[actual.reader_id].current_page,2);assert.equal(state[actual.device_id].current_mode,'关闭');assert.equal(state[actual.device_id].resource_left,1);
    fs.writeFileSync(path.join(output,'advanced-actual-use.json'),JSON.stringify({actual,reread:obj},null,2));
    assert.deepEqual(cdp.exceptions,[]);assert.deepEqual(cdp.external,[]);
  });
}

// A session-local before/after comparison. Draft writes stay in the editor's
// existing history/recovery path; this module never applies a live world pack.
import {fingerprint} from './editor-state.mjs';

const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const names = {
  weather: {clear:'晴天', rain:'下雨', drizzle:'细雨'},
  window_state: {closed:'关窗', ajar:'半开窗', open:'开窗'},
  season: {spring:'春季', summer:'夏季', autumn:'秋季', winter:'冬季'},
  moisture: {dry:'干燥', damp:'返潮', wet:'湿透'},
  note_legibility: {clear:'清晰', smudged:'洇开'},
};
const fields = {
  capacity_slots:'盛放格位', occupancy:'已占格位', ambient_zone:'温区', water_source:'供水',
  surface_cleanliness:'台面清洁', item_kind:'材质类别', material_units:'份数 / 张数',
  assembly_role:'装配角色', parent_id:'所在位置', paper_like:'纸质属性', moisture:'潮湿状态',
  thermal:'温度状态', freshness:'新鲜程度', note_legibility:'字迹', portions_left:'剩余份数',
  outcome_cn:'执行结果',reason_cn:'拒绝原因',current_mode:'切换后的模式',resource_left:'剩余资源',
  resource_cost_applied:'实际消耗',current_page:'读到页码',page_content_cn:'实际读到的正文',
  end_state_cn:'一小时后状态',end_current_mode:'一小时后模式',end_resource_left:'一小时后剩余资源',
  end_current_page:'一小时后停点',end_portions_left:'一小时后剩余份数',end_cooldown_active:'一小时后仍在冷却',
  end_timer_cn:'一小时后定时',end_condition_cn:'一小时后模式前提',
};
const values = {room:'常温区',cold:'冷藏区',heating:'加热区',clean:'干净',dirty:'待清理',
  everyday:'普通物件',paper:'纸质品',ingredient:'食材',prepared_food:'熟食',drink:'饮品',
  vessel:'器皿',tool:'工具',keepsake:'纪念物',none:'普通单件',host_frame:'容器',insert_part:'配件',
  dry:'干燥',damp:'返潮',wet:'湿透',clear:'清晰',smudged:'洇开'};
const asList = value => Array.isArray(value) ? value : [];
const display = value => value == null ? '未记录' : typeof value === 'boolean' ? (value ? '是' : '否') : values[value] || String(value);
const label = row => row?.label_cn || row?.zone_id || row?.object_id || row?.id || '未命名';

export function useTrialsHTML(trial){
  if(!trial?.configured_count)return '';
  const rows=asList(trial.rows),skipped=asList(trial.skipped);
  return `<section class="trial-use-results"><h4>声明用途的实际试用</h4><p class="field-hint">${esc(trial.scope_note_cn)}</p><ul class="trial-comparison-inventory">${rows.map(row=>{
    const effects=['current_mode','resource_left','resource_cost_applied','current_page','portions_left'].filter(k=>row[k]!=null).map(k=>fields[k]+'：'+display(row[k])).join(' · ');
    const ending=['end_current_mode','end_resource_left','end_current_page','end_portions_left','end_cooldown_active','end_timer_cn','end_condition_cn'].filter(k=>row[k]!=null).map(k=>fields[k].replace('一小时后','')+'：'+display(row[k])).join(' · ');
    return `<li><strong>${row.at_minute!=null?`第 ${esc(row.at_minute)} 分钟 · `:''}${esc(label(row))} · ${esc(row.outcome_cn)}</strong>${effects?`<span>操作当时 · ${esc(effects)}</span>`:''}${row.reason_cn?`<span>${esc(row.reason_cn)}</span>`:''}${row.page_content_cn?`<p class="trial-use-excerpt">${esc(row.page_content_cn)}</p>`:''}${row.end_state_cn?`<p class="trial-use-ending"><b>一小时后</b> · ${esc(ending||row.end_state_cn)}</p>`:''}</li>`;
  }).join('')}</ul>${skipped.length?`<details><summary>${skipped.length} 项尚未试用</summary><ul>${skipped.map(r=>`<li>${esc(label(r))}：${esc(r.skip_reason_cn)}</li>`).join('')}</ul></details>`:''}</section>`;
}

// Only a session-local test arrangement. Never put trial steps in the world or
// use them as an autonomous schedule; execution remains with the matter owner.
export function createTrialUsePlan({host,getDraft,changed}){
  let enabled=false,steps=[],sourceKey='';
  const objects=()=>asList(getDraft()?.objects).filter(o=>o.use_profile?.capabilities?.length);
  const find=(row)=>{const obj=objects().find(o=>o.id===row.object_id);return {obj,cap:obj?.use_profile.capabilities.find(c=>c.capability_id===row.capability_id)};};
  function choose(row,obj,cap){
    delete row.mode;delete row.page;delete row.portions;row.object_id=obj.id;row.capability_id=cap.capability_id;
    if(cap.kind==='device')row.mode=cap.modes.at(-1);else row[cap.kind==='readable'?'page':'portions']=1;
  }
  function options(items,value,missing){return (items.some(([id])=>id===value)?items:[[value,missing],...items]).map(([id,label])=>`<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');}
  function notify(){changed();}
  function draw(){
    const all=objects();
    host.innerHTML=`<details><summary>安排这次试用的步骤</summary><p class="field-hint">可指定何时切换模式、翻页或取用。两份方案按相同顺序尝试，失败会记录并继续；只在本页临时保留，刷新后回到默认试用。</p><label class="check-row"><input type="checkbox" data-trial-plan-enabled ${enabled?'checked':''}>使用我的安排（最多12步，0–59分钟）</label><div data-trial-plan-steps ${enabled?'':'hidden'}>${steps.map((row,i)=>{
      const {obj,cap}=find(row);const caps=obj?.use_profile.capabilities||[];
      const parameter=cap?.kind==='device'?`<label class="field">切换到<select data-plan-field="mode">${options(cap.modes.map(m=>[m,m]),row.mode,'原模式已移除')}</select></label>`:cap?`<label class="field">${cap.kind==='readable'?'读第几页':'取用几份'}<input data-plan-field="${cap.kind==='readable'?'page':'portions'}" type="number" min="1" max="${cap.kind==='readable'?48:12}" value="${esc(row.page??row.portions)}"></label>`:'<p class="field-hint">原用途已移除，试住会记录拒绝；也可重新选择。</p>';
      return `<fieldset data-plan-step="${i}"><legend>第 ${i+1} 步</legend><label class="field">开始后第几分钟<input data-plan-field="at_minute" type="number" min="0" max="59" step="1" value="${row.at_minute}"></label><label class="field">物件<select data-plan-field="object_id">${options(all.map(o=>[o.id,o.name]),row.object_id,'原物件已移除')}</select></label><label class="field">用途<select data-plan-field="capability_id">${options(caps.map(c=>[c.capability_id,c.label_cn||{device:'切换模式',readable:'阅读',consume:'取用'}[c.kind]]),row.capability_id,'原用途已移除')}</select></label>${parameter}<button type="button" data-plan-remove="${i}">移除此步</button></fieldset>`;
    }).join('')}<button type="button" data-plan-add ${steps.length>=12||!all.length?'disabled':''}>添加一步</button></div><p class="field-hint" data-plan-status role="status">${enabled?(steps.length?'按分钟先后填写；同一分钟按列表顺序执行。':'先添加至少一步。'):'默认仍先切到各设备最后一档，再读第一页或取一份。'}</p></details>`;
    host.querySelector('[data-trial-plan-enabled]').onchange=e=>{enabled=e.target.checked;draw();host.querySelector('details').open=true;notify();};
    host.querySelector('[data-plan-add]').onclick=()=>{const obj=all[0],row={at_minute:steps.at(-1)?.at_minute||0};choose(row,obj,obj.use_profile.capabilities[0]);steps.push(row);draw();host.querySelector('details').open=true;host.querySelector(`[data-plan-step="${steps.length-1}"] input`).focus();notify();};
    host.querySelectorAll('[data-plan-remove]').forEach(button=>button.onclick=()=>{steps.splice(Number(button.dataset.planRemove),1);draw();host.querySelector('details').open=true;host.querySelector('[data-plan-add]').focus();notify();});
    host.querySelectorAll('[data-plan-field]').forEach(input=>input.onchange=()=>{
      const index=Number(input.closest('[data-plan-step]').dataset.planStep),row=steps[index],field=input.dataset.planField;
      if(field==='object_id'){const obj=all.find(o=>o.id===input.value);if(obj)choose(row,obj,obj.use_profile.capabilities[0]);}
      else if(field==='capability_id'){const obj=find(row).obj,cap=obj?.use_profile.capabilities.find(c=>c.capability_id===input.value);if(cap)choose(row,obj,cap);}
      else row[field]=field==='mode'?input.value:Number(input.value);
      if(field==='object_id'||field==='capability_id'){
        draw();host.querySelector('details').open=true;
        const next=field==='object_id'?'capability_id':('mode' in row?'mode':'page' in row?'page':'portions');
        host.querySelector(`[data-plan-step="${index}"] [data-plan-field="${next}"]`)?.focus();
      }
      notify();
    });
  }
  function value(){
    if(!enabled)return null;
    let previous=0;
    const error=!steps.length?'请先添加试用步骤。':steps.some(s=>{const invalid=!Number.isInteger(s.at_minute)||s.at_minute<previous||s.at_minute>59;previous=s.at_minute;return invalid;})?'步骤需按0–59分钟的先后顺序填写。':null;
    if(error){host.querySelector('[data-plan-status]').textContent=error;throw Error(error);}
    return structuredClone(steps);
  }
  function sync(){const key=JSON.stringify(objects().map(o=>[o.id,o.name,o.use_profile]));if(key!==sourceKey){sourceKey=key;const open=host.querySelector('details')?.open;draw();if(open)host.querySelector('details').open=true;}}
  function reset(){enabled=false;steps=[];sourceKey='';draw();}
  draw();return {value,sync,reset};
}

function sideHTML(side, title, packageName) {
  const micro = side.microzone_summary || {}, note = side.paper_note_state || {};
  const zones = asList(side.discovered_zones), objects = asList(side.discovered_objects);
  const observation = [micro.window_side?.observation_cn && `窗边：${micro.window_side.observation_cn}`,
    micro.room_side?.observation_cn && `室内：${micro.room_side.observation_cn}`].filter(Boolean).join('；');
  return `<article class="trial-comparison-side" data-comparison-side="${title === '改造前' ? 'baseline' : 'candidate'}">
    <header><h4>${title}</h4><span>${esc(packageName)}</span></header>
    <dl class="trial-comparison-facts"><div><dt>可用台面 / 物件</dt><dd>${zones.length} 处 / ${objects.length} 件</dd></div>
      <div><dt>一小时后的纸片</dt><dd>${esc(names.moisture[note.moisture] || display(note.moisture))} · 字迹${esc(names.note_legibility[note.note_legibility] || display(note.note_legibility))}</dd></div>
      <div><dt>光线与气流</dt><dd>${esc(observation || '没有记录')}</dd></div></dl>
    <details><summary>查看台面与物件</summary><ul class="trial-comparison-inventory">${zones.map(z => `<li><strong>${esc(label(z))}</strong><span>${esc(display(z.capacity_slots))} 格 · 已占 ${esc(display(z.occupancy))} 格</span></li>`).join('')}${objects.map(o => `<li><strong>${esc(label(o))}</strong><span>${esc(display(o.item_kind))} · ${esc(display(o.material_units))} 份</span></li>`).join('') || '<li>没有记录到物件</li>'}</ul></details>
    <details><summary>查看这次试住的过程</summary><ol>${asList(side.trial_steps_cn).map(step => `<li>${esc(step)}</li>`).join('')}</ol></details>
    ${useTrialsHTML(side.use_trials)}
  </article>`;
}

function diffHTML(diff) {
  const lines = [];
  for (const [key, kind] of [['zones','台面'],['objects','物件'],['uses','用途试用']]) {
    const group = diff[key] || {};
    for (const row of asList(group.added)) lines.push(`<li><span class="trial-change-label">新增${kind}</span> ${esc(label(row))}</li>`);
    for (const row of asList(group.removed)) lines.push(`<li><span class="trial-change-label">移除${kind}</span> ${esc(label(row))}</li>`);
    for (const row of asList(group.changed)) {
      for (const change of asList(row.changes)) lines.push(`<li><strong>${esc(label(row))}</strong> · ${esc(fields[change.field] || change.field)}：<span>${esc(display(change.before))}</span> → <span>${esc(display(change.after))}</span></li>`);
    }
  }
  return `<section id="trial-comparison-diff" class="trial-comparison-diff"><h4>${diff.has_observable_changes ? '这次改造带来的差异' : '本次试住未观察到物理差异'}</h4>
    <p>${esc(diff.diff_summary_cn || '两份方案在本次试住范围内没有记录到差异。')}</p>
    ${lines.length ? `<ul>${lines.join('')}</ul>` : '<p class="field-hint">外观、文字或画布位置的修改，可能不会改变当前试住规则的计算结果。</p>'}</section>`;
}

export function createTrialComparison({root, getDraft, canEdit, worldKey, conditions, request, restore, confirm, notify}) {
  const $ = id => root.querySelector('#' + id);
  const baselineButton = $('trial-baseline-btn'), compareButton = $('trial-compare-btn');
  const cancelButton = $('trial-compare-cancel'), keepButton = $('trial-keep-btn'), revertButton = $('trial-revert-btn');
  const status = $('trial-compare-status'), summary = $('trial-baseline-summary'), results = $('trial-comparison-results');
  let baseline = null, result = null, busy = false, sequence = 0, generation = 0, resolved = false;

  function message(text, error = false) {
    status.textContent = text;
    status.classList.toggle('error', error);
  }
  function isFresh() {
    if (!result || result.stale || resolved || !baseline) return false;
    try { return result.draftKey === fingerprint(getDraft()) && result.conditionKey === fingerprint(conditions()); }
    catch { return false; }
  }
  function sync() {
    const editable = canEdit();
    baselineButton.disabled = !editable || busy;
    baselineButton.textContent = baseline ? '重新选当前方案作基线' : '保存当前方案作基线';
    compareButton.disabled = !editable || !baseline || busy;
    compareButton.textContent = busy ? '正在分别试住…' : '并排试住一小时';
    cancelButton.hidden = !busy;
    cancelButton.disabled = !busy;
    keepButton.disabled = !editable || busy || !isFresh();
    revertButton.disabled = !editable || busy || !isFresh();
    root.setAttribute('aria-busy', String(busy));
    summary.textContent = baseline
      ? `改造前：${baseline.package.meta?.name || '未命名世界'} · ${baseline.package.rooms.length} 个区域 / ${baseline.package.objects.length} 个物件`
      : '先保留改造前的方案，再去画布或属性面板做修改。';
    results.classList.toggle('is-stale', !!result?.stale);
  }
  function reset(text = '已切换世界，请为当前方案重新保存基线。') {
    sequence++; generation++; busy = false; baseline = null; result = null; resolved = false;
    results.replaceChildren(); message(text); sync();
  }
  function invalidate(text = '方案或试住条件已修改，请重新并排试住。') {
    generation++;
    if (baseline && baseline.world !== worldKey()) { reset(); return; }
    if (result) { result.stale = true; message(text); }
    else if (busy) message('试住期间方案或条件有变化，本次结果不会用于当前草稿。');
    sync();
  }
  async function capture() {
    if (!canEdit() || busy) return;
    if (baseline && !await confirm('重新保存改造前方案？','会用当前草稿替换本页的对照基线，上一轮结果会清空；当前草稿不变。')) return;
    if (!canEdit() || busy) return;
    baseline = {package:structuredClone(getDraft()), world:worldKey()};
    result = null; resolved = false; generation++; results.replaceChildren();
    message('改造前方案已保留。现在修改物件或盛放属性，再并排试住。'); sync();
  }
  async function compare() {
    if (!canEdit() || !baseline || busy) return;
    let shared;
    try { shared = conditions(); } catch (error) { message(error.message, true); return; }
    const candidate = structuredClone(getDraft()), before = structuredClone(baseline.package);
    const draftKey = fingerprint(candidate), conditionKey = fingerprint(shared), atGeneration = generation, ticket = ++sequence;
    busy = true; resolved = false; result = null; results.replaceChildren();
    message('正用相同条件分别运行两份隔离方案，当前草稿不会被替换。'); sync();
    try {
      const reply = await request({package:before, compare_package:candidate, ...shared});
      if (ticket !== sequence) return;
      if (generation !== atGeneration || !baseline || baseline.world !== worldKey() || fingerprint(getDraft()) !== draftKey || fingerprint(conditions()) !== conditionKey) {
        message('方案或条件已变化，本次结果已忽略；请重新并排试住。'); return;
      }
      const comparison = reply.comparison;
      if (!comparison?.baseline || !comparison?.candidate || !comparison?.diff) throw new Error('试住服务未返回完整对照结果，请更新服务后重试。');
      result = {draftKey, conditionKey, candidate, stale:false};
      const c = comparison.conditions || shared;
      results.innerHTML = `<p class="trial-comparison-conditions">两边相同条件 · ${esc(names.weather[c.weather] || c.weather)} · ${esc(names.window_state[c.window_state] || c.window_state)} · ${esc(names.season[c.season] || c.season)} · ${esc(String(c.hour).padStart(2,'0'))}:00 起，模拟一小时</p>
        <div class="trial-comparison-columns">${sideHTML(comparison.baseline,'改造前',before.meta?.name)}${sideHTML(comparison.candidate,'改造后',candidate.meta?.name)}</div>
        ${diffHTML(comparison.diff)}<details class="trial-comparison-scope"><summary>这次试住计算了哪些变化</summary><p>${esc(comparison.scope_note_cn || '仅计算当前支持的台面、物件与环境规则；画布布局不等于连续物理空间。')}</p></details>`;
      message('对照已完成。可以保留改造后草稿，或撤销到改造前。');
    } catch (error) {
      if (ticket === sequence) message(`试住未完成：${error.message || '请重试'}。草稿与基线均保留。`, true);
    } finally { if (ticket === sequence) { busy = false; sync(); } }
  }
  function cancel() {
    sequence++; busy = false; result = null;
    message('已取消等待，稍后返回的结果会被忽略。草稿和基线均保留。'); sync();
  }
  function keep() {
    if (!canEdit() || busy || !isFresh()) { invalidate(); return; }
    resolved = true;
    message('已保留改造后草稿；请点击“保存草稿”持久保存。本次没有替换正式世界。'); sync();
    notify('改造后方案留在草稿中，可继续编辑或保存。');
  }
  async function revert() {
    if (!canEdit() || busy || !isFresh()) return;
    const atGeneration = generation;
    if (!await confirm('撤销到改造前？','当前草稿会恢复为本次对照基线。可以通过编辑器的“撤销”找回改造后方案；正式世界不变。')) return;
    if (!canEdit() || busy || atGeneration !== generation || !isFresh()) { message('确认期间方案已变化，请重新试住后再选择。'); sync(); return; }
    const previous = structuredClone(baseline.package);
    restore(previous);
    resolved = true;
    message('草稿已恢复到改造前；可用编辑器“撤销”找回刚才的改造。请按需保存草稿。'); sync();
  }
  for (const [button, handler] of [[baselineButton,capture],[compareButton,compare],[cancelButton,cancel],[keepButton,keep],[revertButton,revert]]) {
    button.addEventListener('click', () => Promise.resolve(handler()).catch(error => { message(error.message || '操作未完成', true); sync(); }));
  }
  sync();
  return {sync, invalidate, reset};
}

// Author initial capability data; the live general-object owner still executes it.
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const labels={readable:'阅读正文',device:'切换设备模式',consume:'取用食物或饮品'};
export function mountObjectUseProfile(host,item,{api,source,changed,render,fingerprint}){
  let caps=structuredClone(item.use_profile?.capabilities||[]),busy=false;
  const field=(name,label,value,type='text',extra='')=>`<label class="field">${esc(label)}<input data-use-field="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
  const select=(name,label,value,options)=>{
    // Keep a deleted target explicit. Silently selecting the first option would
    // change a timer merely because the author refreshed the mode controls.
    if(value&&!options.some(([key])=>key===value))options=[...options,[value,value+'（旧值，请重新选择）']];
    return `<label class="field">${esc(label)}<select data-use-field="${name}">${options.map(([key,text])=>`<option value="${esc(key)}" ${key===value?'selected':''}>${esc(text)}</option>`).join('')}</select></label>`;
  };
  function optional(cap,key,value){if(value==null||value===''||(typeof value==='object'&&!Object.keys(value).length))delete cap[key];else cap[key]=value;}
  function advanced(c){
    let html='<details data-use-advanced><summary>使用条件与细项</summary>';
    const devices=caps.filter(d=>d.kind==='device'&&d.capability_id!==c.capability_id).map(d=>({id:d.capability_id,label:d.label_cn||labels.device,modes:d.modes||[]}));
    for(const condition of c.requires_modes||[])if(!devices.some(d=>d.id===condition.capability_id))devices.push({id:condition.capability_id,label:'已移除的设备用途（请取消条件）',modes:condition.modes});
    if(devices.length){
      html+='<p class="field-hint">只有以下设备用途处于勾选模式之一时才能使用。不同设备之间需同时满足；全不勾选表示不限制。</p>';
      for(const d of devices){const selected=c.requires_modes?.find(r=>r.capability_id===d.id)?.modes||[];const modes=[...new Set([...d.modes,...selected])];
        html+=`<div data-use-condition="${esc(d.id)}"><strong>${esc(d.label)}</strong>${modes.map(m=>`<label class="check-row"><input type="checkbox" data-use-condition-mode="${esc(m)}" ${selected.includes(m)?'checked':''}>${esc(m)}${d.modes.includes(m)?'':'（旧模式）'}</label>`).join('')}</div>`;
      }
    }else html+='<p class="field-hint">添加另一个设备用途后，可选择开机等前置条件。</p>';
    if(c.kind==='device'){
      html+=field('resource-label','资源名称',c.resource_name_cn||'','text','maxlength="24"')+field('resource-key','可互相补充的资源规格',c.resource_key||'','text','maxlength="48"')+field('capacity','资源容量（与规格一起填写）',c.resource_capacity??'','number','min="1" max="999" step="1"')+field('cooldown','再次启动前等待分钟',c.cooldown_minutes??0,'number','min="0" max="1440" step="1"');
      const modes=[...new Set([...(c.modes||[]),...Object.keys(c.mode_costs||{}),...Object.keys(c.mode_light||{}),...Object.keys(c.mode_timeouts||{}),...(c.stop_modes||[])])];
      html+='<p class="field-hint">分档成本留空时沿用上方成本；停用档必须免费、不发光、无定时。定时结束档不能再带定时。</p><button type="button" data-use-refresh-modes>按当前模式刷新细项</button>';
      for(const mode of modes){const timer=c.mode_timeouts?.[mode];
        html+=`<div class="use-mode-rule" data-use-mode="${esc(mode)}"><strong>${esc(mode)}${c.modes?.includes(mode)?'':'（已删模式，请清空细项）'}</strong>`+field('mode-cost','这个档位的成本',c.mode_costs?.[mode]??'','number','min="0" max="99" step="1"')+select('mode-light','发光',c.mode_light?.[mode]||'',[['','未声明'],['off','不发光'],['soft','柔光'],['bright','明亮'],['glare','刺眼']])+field('timer','运行几分钟后结束（空着不定时）',timer?.minutes??'','number','min="1" max="1440" step="1"')+select('timer-target','结束后回到',timer?.next_mode||c.initial_mode||'',(c.modes||[]).map(m=>[m,m]))+`<label class="check-row"><input type="checkbox" data-use-field="stop" ${c.stop_modes?.includes(mode)?'checked':''}>作为停用档（不受冷却阻止）</label></div>`;
      }
    }else if(c.kind==='consume')html+=select('warmth','温凉感',c.warmth_effect||'neutral',[['neutral','无变化'],['warming','暖和一点'],['cooling','清凉一点']]);
    else html+=field('step-pages','每次默认翻几页',c.default_step_pages??1,'number','min="1" max="10" step="1"');
    return html+'</details>';
  }
  function read(){
    host.querySelectorAll('[data-use-index]').forEach(box=>{
      const cap=caps[Number(box.dataset.useIndex)],get=name=>box.querySelector(`[data-use-field="${name}"]`);
      cap.label_cn=get('label').value.trim()||labels[cap.kind];
      if(cap.kind!=='consume'&&get('partner').checked!==!!cap.allowed_actors?.includes('partner'))cap.allowed_actors=get('partner').checked?['subject','partner']:['subject'];
      if(cap.kind==='readable'){
        cap.pages=get('pages').value.split(/\n\s*---\s*\n/).map(x=>x.trim()).filter(Boolean);
        cap.requires_light=get('light').checked;
      }else if(cap.kind==='device'){
        cap.modes=get('modes').value.split(/[,，\n]/).map(x=>x.trim()).filter(Boolean);
        cap.initial_mode=get('initial').value.trim();
        cap.resource_initial=get('resource').value===''?null:Number(get('resource').value);
        cap.resource_cost=Number(get('cost').value);
      }else{
        cap.need_effects={...cap.need_effects,hunger:Number(get('hunger').value),thirst:Number(get('thirst').value)};
      }
      const conditions=[];
      box.querySelectorAll('[data-use-condition]').forEach(group=>{const modes=[...group.querySelectorAll('[data-use-condition-mode]:checked')].map(e=>e.dataset.useConditionMode);if(modes.length)conditions.push({capability_id:group.dataset.useCondition,modes});});
      optional(cap,'requires_modes',conditions);
      if(cap.kind==='device'){
        optional(cap,'resource_name_cn',get('resource-label').value.trim());optional(cap,'resource_key',get('resource-key').value.trim());
        optional(cap,'resource_capacity',get('capacity').value===''?null:Number(get('capacity').value));cap.cooldown_minutes=Number(get('cooldown').value);
        const costs={},lights={},timers={},stops=[];
        box.querySelectorAll('[data-use-mode]').forEach(group=>{const m=group.dataset.useMode,g=name=>group.querySelector(`[data-use-field="${name}"]`);
          if(g('mode-cost').value!=='')costs[m]=Number(g('mode-cost').value);
          if(g('mode-light').value!=='')lights[m]=g('mode-light').value;
          if(g('timer').value!=='')timers[m]={minutes:Number(g('timer').value),next_mode:g('timer-target').value};
          if(g('stop').checked)stops.push(m);
        });
        optional(cap,'mode_costs',costs);optional(cap,'mode_light',lights);optional(cap,'mode_timeouts',timers);optional(cap,'stop_modes',stops);
      }else if(cap.kind==='consume')cap.warmth_effect=get('warmth').value;
      else cap.default_step_pages=Number(get('step-pages').value);
    });
  }
  function draw(){
    host.innerHTML=`<h3>随世界保存的通用用途</h3><p class="field-hint">为新物件填写初始规则。实际生活沿用通用动作；修改草稿不会改动屋里已使用的物件。</p><div data-use-list>${caps.map((c,i)=>{
      let html=`<fieldset data-use-index="${i}"><legend>${labels[c.kind]}</legend>${field('label','操作名称',c.label_cn||labels[c.kind],'text','maxlength="40"')}`;
      if(c.kind!=='consume')html+=`<label class="check-row"><input data-use-field="partner" type="checkbox" ${c.allowed_actors?.includes('partner')?'checked':''}>允许用户一起翻阅或操作</label>`;
      if(c.kind==='readable')html+=`<label class="field">分页正文（单独一行 --- 分页）<textarea data-use-field="pages" rows="5" maxlength="20000">${esc((c.pages||[]).join('\n---\n'))}</textarea></label><p class="field-hint">最多48页，每页400字；只有填写的正文可供阅读。</p><label class="check-row"><input data-use-field="light" type="checkbox" ${c.requires_light?'checked':''}>阅读时需要足够光线</label>`;
      else if(c.kind==='device')html+=field('modes','模式（逗号分开）',(c.modes||[]).join('，'))+field('initial','初始模式',c.initial_mode||'')+field('resource','初始资源量（空着表示不限）',c.resource_initial??'','number','min="0" max="999" step="1"')+field('cost','每次切换成本',c.resource_cost??0,'number','min="0" max="99" step="1"');
      else html+='<p class="field-hint">由 TA 自己取用；份数沿用下方物理属性，未设份数时为1份。</p>'+field('hunger','充饥幅度（0–1）',c.need_effects?.hunger??0,'number','min="0" max="1" step="0.05"')+field('thirst','解渴幅度（0–1）',c.need_effects?.thirst??0,'number','min="0" max="1" step="0.05"');
      html+=advanced(c);
      return html+`<button type="button" data-use-remove="${i}" class="danger">移除此用途</button></fieldset>`;
    }).join('')}</div><div class="field-pair"><label class="field">添加用途<select data-use-kind>${Object.entries(labels).map(([key,label])=>`<option value="${key}">${label}</option>`).join('')}</select></label><button type="button" data-use-add ${caps.length>=6?'disabled':''}>添加</button></div><button type="button" data-use-apply>检查并应用到草稿</button><p class="field-hint" role="status" aria-live="polite" data-use-status>填写后先应用，再用编辑器的保存或导出。</p>`;
    host.querySelector('[data-use-add]').onclick=()=>{
      read();const kind=host.querySelector('[data-use-kind]').value;
      const cap={capability_id:'use_'+crypto.randomUUID().slice(0,8),kind,label_cn:labels[kind],allowed_actors:['subject']};
      if(kind==='readable')Object.assign(cap,{pages:[],requires_light:false});
      if(kind==='device')Object.assign(cap,{modes:['关闭','运行'],initial_mode:'关闭',resource_initial:null,resource_cost:0});
      if(kind==='consume')Object.assign(cap,{need_effects:{hunger:0,thirst:0}});
      caps.push(cap);draw();host.querySelector(`[data-use-index="${caps.length-1}"] input`)?.focus();
    };
    host.querySelectorAll('[data-use-remove]').forEach(button=>button.onclick=()=>{read();caps.splice(Number(button.dataset.useRemove),1);draw();});
    host.querySelectorAll('[data-use-refresh-modes]').forEach(button=>button.onclick=()=>{const index=button.closest('[data-use-index]').dataset.useIndex;read();draw();host.querySelectorAll('[data-use-advanced]').forEach(d=>d.open=true);host.querySelector(`[data-use-index="${index}"] [data-use-refresh-modes]`)?.focus();});
    host.querySelector('[data-use-apply]').onclick=async()=>{
      if(busy)return;busy=true;
      const button=host.querySelector('[data-use-apply]'),status=host.querySelector('[data-use-status]');button.disabled=true;
      try{
        read();
        if(caps.some(c=>c.kind==='readable'&&!c.pages.length))throw Error('阅读用途至少填写一页实际正文。');
        if(caps.some(c=>c.kind==='device'&&(!c.modes.length||!c.modes.includes(c.initial_mode))))throw Error('设备的初始模式必须是已填写的模式。');
        const baseline=fingerprint(source()),candidate=structuredClone(source()),target=candidate.objects.find(o=>o.id===item.id);
        if(caps.length)target.use_profile={capabilities:caps};else delete target.use_profile;
        status.textContent='正在检查用途配置…';
        const result=await api('/api/validate',{package:candidate});
        if(!host.isConnected)return;
        if(baseline!==fingerprint(source()))throw Error('方案在检查期间有变化，请重新应用。');
        const valid=result.package.objects.find(o=>o.id===item.id);
        if(valid.use_profile)item.use_profile=valid.use_profile;else delete item.use_profile;
        changed();render();
        const drawer=document.querySelector('.object-use-profile');if(drawer)drawer.open=true;
        const current=document.querySelector('[data-use-status]');if(current)current.textContent='用途已应用到草稿；保存或导出后随世界包保留。';
      }catch(error){if(host.isConnected)status.textContent=error.message||'配置未通过，原草稿未改动。';}
      finally{busy=false;if(host.isConnected)button.disabled=false;}
    };
  }
  draw();
}

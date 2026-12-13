// One read-only view of the existing lived matter owner. No stored UI copy.
const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const words={dry:'干爽',damp:'发潮',wet:'湿了',room:'常温',cold:'冷',cool:'偏凉',warm:'温热',hot:'热',scalding:'烫',clear:'清楚',smudged:'晕开',illegible:'难以辨认',fresh:'新鲜',stale:'不新鲜',spoiled:'变质',non_perishable:'不易腐坏',applied:'已执行',partial:'只完成一部分',stopped:'中途停下'};
const value=x=>x==null||x===''?'没有记录':words[x]||String(x);
const line=(title,text)=>`<div class="provenance-line"><dt>${esc(title)}</dt><dd>${esc(text)}</dd></div>`;
export function createObjectProvenance({api,binding,worldId}){
  let serial=0,active=null;
  function invalidate(){serial++;if(active?.isConnected){active.querySelector('[data-provenance-result]')?.replaceChildren();const status=active.querySelector('[data-provenance-status]');if(status)status.textContent='选择或方案已变化，请重新查看。';const btn=active.querySelector('button');if(btn)btn.disabled=false;}}
  function mount(host,item){
    invalidate();active=host;
    const canRead=binding?.available&&binding.world_id===worldId();
    host.innerHTML=`<h3>这件物品的生活痕迹</h3><p class="field-hint">查看连接存档中的记录；这里修改的草稿还不是生活现场。</p><button type="button" data-provenance-open ${canRead?'':'disabled'}>查看物件来历</button><p class="field-hint" data-provenance-status role="status" aria-live="polite">${canRead?'只查询，不会移动物件，也不会让 TA 自动得知变化。':'当前方案未连接对应生活存档。从角色的世界编辑入口打开后可查看。'}</p><div data-provenance-result></div>`;
    host.querySelector('button').onclick=async()=>{
      const request=++serial,id=worldId(),button=host.querySelector('button'),status=host.querySelector('[data-provenance-status]'),out=host.querySelector('[data-provenance-result]');
      button.disabled=true;out.replaceChildren();status.textContent='正在读取生活记录…';
      try{
        const r=await api('/api/nyairo/provenance',{bound_instance:true,world_id:id,object_id:item.id});
        if(request!==serial||!host.isConnected||worldId()!==id)return;
        const b=r.builder_provenance,c=r.character_surface_view;
        const history=(b.recent_acts_mentioning_object||[]).map(h=>`<li><small>${esc(h.at||'时间未记录')} · ${h.source==='name_mention_only'?'仅文字提到同名物品':'关联操作记录'}</small><p>${esc(h.intent_cn||'没有保存动作说明')}</p>${h.status?`<small>${esc(value(h.status))}</small>`:''}</li>`).join('');
        out.innerHTML=`<section data-provenance-builder><h4>建设者：当前实际状态</h4><dl>${line('物品',b.label_cn||item.name)}${line('实际位置',b.parent_zone_label_cn||'位置没有完整记录')}${line('温度 / 潮湿',value(b.thermal)+' / '+value(b.moisture))}${line('字迹',value(b.note_legibility))}${b.inscribed_text_cn?line('物件上的文字',b.inscribed_text_cn):''}${line('保存状况',value(b.freshness))}</dl>${b.impression_stale?'<p class="notice-box">TA 的印象还没有跟上当前变化。</p>':''}</section><section data-provenance-character><h4>TA：目前保留的印象</h4>${c?`<dl>${line('记得的位置',r.character_zone_label_cn||'位置尚不明确')}${line('温度 / 潮湿',value(c.thermal)+' / '+value(c.moisture))}${line('字迹',value(c.note_legibility))}</dl>`:'<p>TA 还没有可用的观察，不能用建设者视角替 TA 补全。</p>'}</section><section><h4>已有的相关记录</h4>${history?`<ol class="provenance-history">${history}</ol>`:`<p>${esc(b.missing_history_note_cn||'没有可核实的相关记录。')}</p>`}</section><section><h4>此刻的环境条件</h4><p>${esc((b.weather_factors_cn||[]).join('；')||'没有额外环境条件记录。')}</p><p class="field-hint">${esc(r.scope_note_cn)}</p></section>`;
        status.textContent='已读取当前存档。切换物件后需重新查看。';
      }catch(error){if(request===serial&&host.isConnected){out.replaceChildren();status.textContent=error.message||'暂时读不到记录，请重试。';}}
      finally{if(request===serial&&host.isConnected)button.disabled=false;}
    };
  }
  return {mount,invalidate};
}

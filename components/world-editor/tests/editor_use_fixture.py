"""Actual authoring export -> WorldGen -> matter commands, isolated only."""
import json
import sys
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE),str(BASE.parents[1])]
from components.worldgen import schema
from components.worldgen.generator import generate_world
from components.worldgen.loader import load
from components.worldgen.editor_bridge import to_editor_world,import_from_editor
from components.world.scripts import v08_universal_matter as matter


def run(root,action,extra=None):
    root=Path(root)
    if action=='setup':
        original=root/'original'
        schema.write_package(original,generate_world(seed=831217,theme='coastal_town'))
        view=to_editor_world(load(original))
        first=next(o for o in view['objects'] if o['kind']=='lamp')
        second=next(o for o in view['objects'] if o['kind']=='bed')
        return {'first':first['id'],'second':second['id']}
    if action=='exercise':
        edited=json.loads(Path(extra).read_text(encoding='utf-8'))
        day=root/'used-day'
        import_from_editor(root/'original',edited,out_dir=day/'world-package')
        results=[]
        for item in edited['objects']:
            caps=(item.get('use_profile') or {}).get('capabilities') or []
            if not caps:continue
            row={'id':item['id'],'effects':[]}
            for cap in caps:
                payload={'object_id':item['id'],'capability_id':cap['capability_id']}
                if cap['kind']=='readable':payload['page']=2
                elif cap['kind']=='device':payload['mode']=cap['modes'][-1]
                else:raise ValueError('This fixture uses reader/device operations')
                effect=matter.partner_use_shared_object(day,payload)
                row['effects'].append(effect)
            results.append(row)
        return {'results':results,'day':str(day)}
    if action=='reread':
        return matter.read_matter_space_view(root/'used-day',actor_side='partner')
    if action=='advanced':
        edited=json.loads(Path(extra).read_text(encoding='utf-8'))
        day=root/'advanced-day'
        import_from_editor(root/'original',edited,out_dir=day/'world-package')
        item=next(o for o in edited['objects'] if {c['kind'] for c in (o.get('use_profile') or {}).get('capabilities',[])}=={'readable','device'})
        reader=next(c for c in item['use_profile']['capabilities'] if c['kind']=='readable')
        device=next(c for c in item['use_profile']['capabilities'] if c['kind']=='device')
        start='2026-12-08T21:00:00+08:00'
        def use(cap,now=start,**fields):
            try:
                return matter.partner_use_shared_object(day,{'object_id':item['id'],'capability_id':cap['capability_id'],**fields},now_iso=now)
            except matter.V08MatterError as exc:
                return {'rejected':exc.reason_code}
        off=use(reader)
        powered=use(device,mode='阅读')
        read=use(reader)
        before=next(o for o in matter.read_matter_space_view(day,actor_side='partner',now_iso=start)['objects'] if o['object_id']==item['id'])
        settled=matter.settle_matter_physics(day,now_iso='2026-12-08T21:03:00+08:00')
        after_timer=use(reader,now='2026-12-08T21:03:00+08:00')
        cooling=use(device,now='2026-12-08T21:03:00+08:00',mode='阅读')
        restarted=use(device,now='2026-12-08T21:11:00+08:00',mode='阅读')
        stopped=use(device,now='2026-12-08T21:11:01+08:00',mode='关闭')
        return {'id':item['id'],'reader_id':reader['capability_id'],'device_id':device['capability_id'],
            'off':off,'powered':powered,'read':read,'before':before,'settled':settled,
            'after_timer':after_timer,'cooling':cooling,'restarted':restarted,'stopped':stopped}
    if action=='advanced-reread':
        return matter.read_matter_space_view(root/'advanced-day',actor_side='partner',now_iso='2026-12-08T21:11:02+08:00')
    raise ValueError(action)


if __name__=='__main__':
    print(json.dumps(run(sys.argv[1],sys.argv[2],sys.argv[3] if len(sys.argv)>3 else None),ensure_ascii=False))

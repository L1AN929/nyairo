import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE));sys.path.insert(0,str(BASE.parents[1]))
import model
from store import Store
from components.world.scripts import v08_universal_matter as matter
from components.worldgen import schema
from components.worldgen.generator import generate_world
from components.worldgen.loader import load
from components.worldgen.editor_bridge import to_editor_world, import_from_editor

PROFILE={"capabilities":[
    {"capability_id":"read","kind":"readable","pages":["第一份实际正文","另一页实际正文"],"allowed_actors":["subject","partner"]},
    {"capability_id":"mode","kind":"device","modes":["关闭","显示"],"initial_mode":"关闭","resource_initial":5,"resource_cost":1,"allowed_actors":["subject","partner"]},
]}


class EditorUseProfileTests(unittest.TestCase):
    def package(self):
        p,_=model.validate_package(json.loads((BASE/'examples/cafe.nyairo-world.json').read_text(encoding='utf-8')))
        p['objects'][0]['use_profile']=copy.deepcopy(PROFILE)
        return p

    def test_editor_save_export_reload_and_reject_state(self):
        p=self.package();p,_=model.validate_package(p)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'editor.sqlite3';store=Store(path,p)
            actual=Store(path,p).draft()['package']
            self.assertEqual(actual['objects'][0]['use_profile'],p['objects'][0]['use_profile'])
            self.assertEqual(model.export_package(actual)['objects'][0]['use_profile'],p['objects'][0]['use_profile'])
        for field in ('use_state','current_page'):
            invalid=copy.deepcopy(p);invalid['objects'][0][field]={}
            with self.assertRaises(model.WorldError):model.validate_package(invalid)
        invalid=copy.deepcopy(p);invalid['objects'][0]['use_profile']['capabilities'][0]['current_page']=2
        with self.assertRaises(model.WorldError):model.validate_package(invalid)
        self.assertNotIn('use_profile',model.projection(p)['objects'][0])

    def test_worldgen_roundtrip_real_use_and_existing_instance_keeps_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);original=root/'original'
            schema.write_package(original,generate_world(seed=831216,theme='coastal_town'))
            editor=to_editor_world(load(original))
            item=next(o for o in editor['objects'] if o['kind']=='lamp')
            oid=item['id'];item['use_profile']=copy.deepcopy(PROFILE)
            target=root/'day'/'world-package'
            import_from_editor(original,editor,out_dir=target)
            loaded=load(target)
            back=to_editor_world(loaded)
            cap=next(o for o in back['objects'] if o['id']==oid)['use_profile']
            self.assertEqual(cap,model.validate_use_profile(PROFILE))
            # A pre-existing structural facility anchor must not mask its use.
            state=matter._load_for_write(root/'day')
            matter._materialize_custom_zone(state,root/'day',oid)
            matter._atomic_write_state(root/'day',state)
            result=matter.partner_use_shared_object(root/'day',{'object_id':oid,'capability_id':'read','page':2})
            self.assertEqual(result['current_page'],2)
            result=matter.partner_use_shared_object(root/'day',{'object_id':oid,'capability_id':'mode','mode':'显示'})
            self.assertEqual(result['resource_left'],4)
            # Revised authoring data is for new objects; never reset lived state.
            item['use_profile']['capabilities'][1]['resource_initial']=8
            altered=root/'modified'
            import_from_editor(original,editor,out_dir=altered)
            for file in altered.iterdir():
                if file.is_file():(target/file.name).write_bytes(file.read_bytes())
            row=next(o for o in matter.read_matter_space_view(root/'day',actor_side='partner')['objects'] if o['object_id']==oid)
            self.assertEqual(row['use_state']['by_capability']['read']['current_page'],2)
            self.assertEqual(row['use_state']['by_capability']['mode']['resource_left'],4)
            # Removing the optional authored capability survives reverse conversion.
            without=to_editor_world(load(altered));next(o for o in without['objects'] if o['id']==oid).pop('use_profile')
            removed=root/'removed';import_from_editor(altered,without,out_dir=removed)
            self.assertNotIn('use_profile',next(o for o in to_editor_world(load(removed))['objects'] if o['id']==oid))
            schema.load_package(original,verify=True)

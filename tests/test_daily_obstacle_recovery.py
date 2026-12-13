"""Existing daily decisions can handle known conditions before resuming physics."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_v08_general_object_discovery import engine, bridge
from components.world.scripts import v08_microzone_ecology as room

NIGHT='2026-12-09T21:00:00+08:00'


class DailyObstacleRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='daily-obstacles-')
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        room.adjust_microzone_comfort(self.root,{'lamp_on':False},now_iso=NIGHT)
        self.act([dict(op='DISCARD_ITEM',object_id='pen_02')])

    def act(self,steps,**extra):
        return engine.compose_open_act(self.root,dict(intent_cn='继续自己的事',steps=steps,**extra),now_iso=NIGHT)

    def add(self,oid,caps,parent='home_staging_corner'):
        self.act([dict(op='INTRODUCE_ITEM',object_id=oid,label_cn=oid,item_kind='everyday',
            target_parent_id=parent,use_profile=dict(capabilities=caps))])

    def retain(self,step):
        return self.act([dict(op='CLEAN_SURFACE_OR_VESSEL',target_id='home_desk'),step],
                        keep_remaining=True,stop_after_step=1,operation_key='retained')

    def scan(self,minute=0):
        return engine.scan_open_act_continuations_zero_write(self.root,now_iso=f'2026-12-09T21:{minute:02d}:00+08:00')

    def cycle(self,prefix,minute):
        cmd=dict(action='cycle',target=prefix,now=f'2026-12-09T21:{minute:02d}:00+08:00',trigger=f'evt:obstacle-{minute}')
        p=subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).parent/'helpers/general_discovery_driver.py'),
            str(self.root),str(self.root/'world'),json.dumps(cmd)],capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(p.returncode,0,p.stderr)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def book(self):
        self.add('field_book',[dict(kind='readable',capability_id='pages',pages=['晚间读到的一页'],requires_light=True)])

    def lamp(self,oid='unusual_light',**extra):
        self.add(oid,[{**dict(kind='device',capability_id='dial',modes=['休息','刺眼','柔和'],initial_mode='休息',
            mode_light={'休息':'off','刺眼':'glare','柔和':'soft'},resource_initial=3,resource_cost=1),**extra}])

    def test_dark_reading_selects_usable_light_then_original_remainder(self):
        self.book();self.lamp()
        self.retain(dict(op='USE_OBJECT',object_id='field_book',capability_id='pages'))
        before=engine.state_path(self.root).read_bytes()
        opp=self.scan()[0]
        self.assertTrue(opp['target_ref'].startswith('v08_matter:prepare:'))
        self.assertEqual(opp['open_act_payload']['steps'][0]['mode'],'柔和')
        self.assertEqual(before,engine.state_path(self.root).read_bytes())
        light=self.cycle('v08_matter:prepare:',1)
        self.assertEqual(light['outcome'],'ACTED',light)
        self.assertIsNone(light['test_foreground'])
        self.assertTrue(self.scan(2)[0]['target_ref'].startswith('v08_matter:resume:'))
        done=self.cycle('v08_matter:resume:',2)
        self.assertEqual(done['outcome'],'ACTED',done)
        state=engine._read_state_zero_write(self.root)
        self.assertEqual(state['matter_objects']['field_book']['use_state']['by_capability']['pages']['current_page'],1)
        self.assertEqual(state['matter_objects']['unusual_light']['use_state']['by_capability']['dial']['resource_left'],2)
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['status'],'completed')
        self.assertFalse((self.root/'memory').exists())

    def test_dependency_uses_configured_modes_not_cycle_order(self):
        self.add('reader_box',[
            dict(kind='device',capability_id='power',modes=['停','检修','读'],initial_mode='停',resource_initial=3,resource_cost=1),
            dict(kind='readable',capability_id='page',pages=['设备里的正文'],requires_modes=[dict(capability_id='power',modes=['读'])])])
        self.retain(dict(op='USE_OBJECT',object_id='reader_box',capability_id='page'))
        self.assertEqual(self.scan()[0]['open_act_payload']['steps'][0]['mode'],'读')
        self.assertEqual(self.cycle('v08_matter:prepare:',1)['outcome'],'ACTED')
        self.assertEqual(self.cycle('v08_matter:resume:',2)['outcome'],'ACTED')

    def test_nested_mode_dependencies_are_separate_choices_with_no_read_side_effect(self):
        self.add('layered_reader',[
            dict(kind='device',capability_id='power',modes=['off','on']),
            dict(kind='device',capability_id='screen',modes=['blank','text'],requires_modes=[dict(capability_id='power',modes=['on'])]),
            dict(kind='readable',capability_id='read',pages=['原来的正文'],requires_modes=[dict(capability_id='screen',modes=['text'])])])
        self.retain(dict(op='USE_OBJECT',object_id='layered_reader',capability_id='read'))
        self.assertEqual(self.scan()[0]['open_act_payload']['steps'][0]['capability_id'],'power')
        self.assertEqual(self.cycle('v08_matter:prepare:',1)['outcome'],'ACTED')
        self.assertEqual(self.scan(2)[0]['open_act_payload']['steps'][0]['capability_id'],'screen')
        self.assertEqual(self.cycle('v08_matter:prepare:',2)['outcome'],'ACTED')
        self.assertEqual(engine._read_state_zero_write(self.root)['matter_objects']['layered_reader']['use_state']['by_capability']['read']['current_page'],0)
        self.assertEqual(self.cycle('v08_matter:resume:',3)['outcome'],'ACTED')

    def test_cooldown_waits_and_unusable_first_checkpoint_does_not_starve_others(self):
        self.add('device',[dict(kind='device',capability_id='dial',modes=['off','on'],cooldown_minutes=5)])
        self.act([dict(op='USE_OBJECT',object_id='device',capability_id='dial',mode='on')])
        self.retain(dict(op='USE_OBJECT',object_id='device',capability_id='dial',mode='off'))
        self.assertEqual(self.scan(1),[])
        self.assertTrue(self.scan(6)[0]['target_ref'].startswith('v08_matter:resume:'))
        other=self.act([dict(op='CLEAN_SURFACE_OR_VESSEL',target_id='dining_table'),dict(op='PLACE_OR_MOVE',object_id='pen_01',target_parent_id='home_staging_corner')],keep_remaining=True,stop_after_step=1,operation_key='second')
        self.assertIn(other['continuation_id'],self.scan(1)[0]['target_ref'])

    def test_no_permission_resource_or_hidden_light_leak_and_stale_preparation_refuses(self):
        self.book();self.lamp(allowed_actors=['partner'])
        r=self.retain(dict(op='USE_OBJECT',object_id='field_book',capability_id='pages'))
        self.assertEqual(self.scan(),[])
        self.lamp('usable')
        collected=bridge.collect_v02_v03_loop_candidates(self.root,now_iso=NIGHT)
        event=bridge.v02_v03_round_event_for_selected_candidate(collected,'v08_matter:prepare:'+r['continuation_id'],decision_id='prep')
        self.assertIsNotNone(event)
        engine.abandon_open_act(self.root,dict(continuation_id=r['continuation_id'],expected_continuation_revision=1,operation_key='abandon'),now_iso=NIGHT)
        refused=bridge.settle_v02_v03_round_consequences(self.root,event,now_iso=NIGHT)
        self.assertEqual(refused['reason_code'],'REVISION_CONFLICT')
        self.assertEqual(engine._read_state_zero_write(self.root)['matter_objects']['usable']['use_state']['by_capability']['dial']['resource_left'],3)

    def test_exhausted_and_enclosed_lights_cannot_supply_preparation(self):
        self.book();self.lamp(resource_initial=0)
        self.retain(dict(op='USE_OBJECT',object_id='field_book',capability_id='pages'))
        self.assertEqual(self.scan(),[])
        self.add('private_light',[dict(kind='device',capability_id='glow',modes=['off','on'],mode_light={'on':'bright'})],parent='subject_private_drawer')
        self.assertEqual(self.scan(),[])
        public=engine.read_matter_space_view(self.root,actor_side='partner',now_iso=NIGHT)
        self.assertNotIn('private_light',str(public))

    def test_forgotten_light_is_not_reintroduced_by_preparation(self):
        from components.life.scripts import v02_representation_lease_forget as rlf
        self.book();self.lamp()
        self.retain(dict(op='USE_OBJECT',object_id='field_book',capability_id='pages'))
        real_check=rlf.is_entity_forget_blocked
        with patch.object(rlf,'is_entity_forget_blocked',side_effect=lambda ref,barrier: ref=='unusual_light' or real_check(ref,barrier)):
            self.assertEqual(self.scan(),[])

    def test_reobserve_is_already_a_real_daily_choice_not_an_external_repair(self):
        r=self.retain(dict(op='PLACE_OR_MOVE',object_id='pen_01',target_parent_id='home_staging_corner'))
        engine.partner_move_shared_object(self.root,dict(object_id='pen_01',target_parent_id='dining_table'),now_iso=NIGHT)
        self.assertEqual(self.cycle('v08_matter:resume:',1)['outcome'],'STEP_REFUSED')
        self.assertEqual(self.scan(2),[])
        observed=self.cycle('v08_matter:observe:pen_01',2)
        self.assertEqual(observed['outcome'],'ACTED',observed)
        self.assertEqual(self.cycle('v08_matter:resume:',3)['outcome'],'ACTED')
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['status'],'completed')


if __name__=='__main__': unittest.main()

"""Real daily lifecycle with a controlled selector; never a natural-LLM claim."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_v08_general_object_discovery import engine, bridge, T0, cycle_mod


class AutonomousDailyContinuityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='daily-continuity-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        engine.compose_open_act(self.root, {'intent_cn':'准备一段真实日常', 'steps':[
            {'op':'DISCARD_ITEM', 'object_id':'pen_02'},
            {'op':'INTRODUCE_ITEM', 'object_id':'small_cup', 'label_cn':'临时小杯',
             'item_kind':'vessel', 'target_parent_id':'dining_table'},
        ]}, now_iso=T0)

    def cycle(self, target, minute, **extra):
        command = dict(action='cycle', target=target, now=f'2026-12-07T09:{minute:02d}:00+08:00',
                       trigger=f'evt:continuity-{minute}', **extra)
        proc = subprocess.run([sys.executable, '-X', 'utf8',
            str(Path(__file__).parent/'helpers/general_discovery_driver.py'),
            str(self.root), str(self.root/'world'), json.dumps(command)],
            text=True, encoding='utf-8', capture_output=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def retained(self):
        return engine.compose_open_act(self.root, {'intent_cn':'挪好杯子，再收起画笔',
            'steps':[{'op':'PLACE_OR_MOVE','object_id':'small_cup','target_parent_id':'kitchen_sink'},
                     {'op':'PLACE_OR_MOVE','object_id':'pen_01','target_parent_id':'home_staging_corner'}],
            'keep_remaining':True, 'stop_after_step':1, 'operation_key':'fixture-prefix'}, now_iso=T0)

    def test_retained_action_reaches_real_choice_and_restart_resume(self):
        receipt = self.retained()
        before = engine.state_path(self.root).read_bytes()
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        self.assertEqual(engine.state_path(self.root).read_bytes(), before)
        refs = [r for c in collected['candidates'] for r in c['target_refs']]
        self.assertTrue(any(r.startswith('v08_matter:resume:') for r in refs), refs)
        quiet = self.cycle('does-not-exist:', 1)
        self.assertEqual(quiet['decision'], 'NO_ACTION', quiet)
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['status'], 'paused')
        # Existing no-change suppression is intentional; it releases after three
        # quiet rounds. A checkpoint does not bypass that policy or model budget.
        for minute in (2, 3, 4):
            self.assertEqual(self.cycle('v08_matter:resume:', minute)['outcome'], 'QUIET')
        done = self.cycle('v08_matter:resume:', 5)
        self.assertEqual(done['outcome'], 'ACTED', done)
        self.assertIsNone(done['test_foreground'])
        row = engine.read_open_act_continuations_zero_write(self.root)[0]
        self.assertEqual(row['continuation_id'], receipt['continuation_id'])
        self.assertEqual(row['status'], 'completed')
        self.assertEqual(row['steps_completed'], 2)
        state = engine._read_state_zero_write(self.root)
        self.assertEqual(state['matter_objects']['small_cup']['parent_id'], 'kitchen_sink')
        self.assertNotIn('v08_matter:resume:', str(bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)))

    def test_daily_partial_does_not_complete_and_retains_original_steps(self):
        # The real scan offers two steps for a used vessel. A test-only fault
        # interrupts its second primitive after the actual move has executed.
        engine.compose_open_act(self.root, {'intent_cn':'用过杯子', 'steps':[
            {'op':'INTRODUCE_ITEM', 'object_id':'water', 'label_cn':'杯里的水',
             'item_kind':'drink', 'target_parent_id':'small_cup', 'portions':1},
            {'op':'CONSUME_PORTION', 'object_id':'small_cup', 'portions':1},
            {'op':'OBSERVE_OBJECT', 'object_id':'small_cup'}]}, now_iso=T0)
        result = self.cycle('v08_matter:tidy_clean', 1, interrupt_primitive=2)
        self.assertEqual(result['outcome'], 'ACTED', result)
        rows = engine.read_open_act_continuations_zero_write(self.root)
        self.assertEqual(len(rows), 1, result)
        self.assertEqual(rows[0]['status'], 'paused')
        self.assertEqual(rows[0]['steps_completed'], 1)
        self.assertNotEqual(result.get('progress_state'), 'COMPLETED', result)
        self.assertEqual(result['soft_land_release']['owner_status_after'], 'BLOCKED')
        self.assertIsNone(result['test_foreground'])
        done = self.cycle('v08_matter:resume:', 2)
        self.assertEqual(done['outcome'], 'ACTED', done)
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['status'], 'completed')
        self.assertEqual(engine._read_state_zero_write(self.root)['matter_objects']['small_cup']['cleanliness'], 'clean')

    def test_stale_move_refuses_then_observation_restores_optional_resume(self):
        receipt = self.retained()
        engine.partner_move_shared_object(self.root, {'object_id':'pen_01', 'target_parent_id':'dining_table'}, now_iso=T0)
        # The hidden move is not an oracle; the old candidate can be tried once.
        refused = self.cycle('v08_matter:resume:', 1)
        self.assertEqual(refused['outcome'], 'STEP_REFUSED', refused)
        self.assertIsNone(refused['test_foreground'])
        self.assertEqual(refused['soft_land_release']['owner_status_after'], 'BLOCKED')
        self.assertEqual(engine.scan_open_act_continuations_zero_write(self.root, now_iso=T0), [])
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['continuation_revision'], 1)
        engine.compose_open_act(self.root, {'intent_cn':'看看笔在哪里', 'steps':[
            {'op':'OBSERVE_OBJECT','object_id':'pen_01'}]}, now_iso=T0)
        done = self.cycle('v08_matter:resume:', 2)
        self.assertEqual(done['outcome'], 'ACTED', done)
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root)[0]['status'], 'completed')
        # The original decision's event can replay but cannot execute again.
        event = bridge.v02_v03_round_event_for_selected_candidate(
            bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0), 'v08_matter:resume:'+receipt['continuation_id'])
        self.assertIsNone(event)

    def test_new_daily_material_reopens_quiet_gate_without_clock_bypass(self):
        self.retained()
        self.assertEqual(self.cycle('no-choice:',1)['decision'],'NO_ACTION')
        self.assertEqual(self.cycle('v08_matter:resume:',2)['outcome'],'QUIET')
        engine.compose_open_act(self.root,dict(intent_cn='新拿出一页书',steps=[dict(
            op='INTRODUCE_ITEM',object_id='other_book',label_cn='另一份读物',item_kind='paper',
            target_parent_id='home_staging_corner',use_profile=dict(capabilities=[dict(
                capability_id='page',kind='readable',pages=['真实新增的读物'])]))]),now_iso=T0)
        new=self.cycle('v08_matter:use:other_book:',3)
        self.assertEqual(new['outcome'],'ACTED',new)

    def test_replayed_resume_does_not_reapply_or_publish_private_plan(self):
        receipt = self.retained()
        collected = bridge.collect_v02_v03_loop_candidates(self.root, now_iso=T0)
        event = bridge.v02_v03_round_event_for_selected_candidate(collected,
            'v08_matter:resume:'+receipt['continuation_id'], decision_id='daily-replay')
        self.assertTrue(event['private'])
        first = bridge.settle_v02_v03_round_consequences(self.root,event,now_iso=T0)
        self.assertTrue(first['settled'], first)
        before = engine.state_path(self.root).read_bytes()
        replay = bridge.settle_v02_v03_round_consequences(self.root,event,now_iso=T0)
        self.assertTrue(replay['already_applied'], replay)
        self.assertEqual(engine.state_path(self.root).read_bytes(), before)
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root,actor_side='partner'), [])
        self.assertFalse((self.root/'memory').exists())
        self.assertFalse((self.root/'state/v02_midscale_ecology.json').exists())

    def test_cooldown_refusal_can_be_reconsidered_when_time_allows(self):
        engine.compose_open_act(self.root, dict(intent_cn='准备一台通用设备',steps=[dict(
            op='INTRODUCE_ITEM',object_id='timer_box',label_cn='随手的计时盒',item_kind='everyday',
            target_parent_id='home_staging_corner',use_profile=dict(capabilities=[dict(
                capability_id='switch',kind='device',modes=['off','on'],initial_mode='off',
                cooldown_minutes=5,resource_initial=3,resource_cost=1)]))]),now_iso=T0)
        r=engine.compose_open_act(self.root,dict(intent_cn='开一会再关掉',operation_key='timed-prefix',
            keep_remaining=True,stop_after_step=1,steps=[
                dict(op='USE_OBJECT',object_id='timer_box',capability_id='switch',mode='on'),
                dict(op='USE_OBJECT',object_id='timer_box',capability_id='switch',mode='off')]),now_iso=T0)
        refused=self.cycle('v08_matter:resume:',1)
        self.assertNotIn(refused['outcome'],{'ACTED','STEP_REFUSED'},refused)
        self.assertFalse(any('v08_matter:resume:' in str(refs) for refs in refused['test_offered_targets']))
        self.assertIsNone(refused['test_foreground'])
        done=self.cycle('v08_matter:resume:',6)
        self.assertEqual(done['outcome'],'ACTED',done)
        state=engine._read_state_zero_write(self.root)
        use=state['matter_objects']['timer_box']['use_state']['by_capability']['switch']
        self.assertEqual(use['current_mode'],'off')
        self.assertEqual(use['resource_left'],1)
        self.assertEqual(state['open_act_checkpoints'][r['continuation_id']]['status'],'completed')

    def test_old_nonretaining_bridge_loses_remaining_steps_negative_control(self):
        # Exact previous bridge policy: a real partial receipt without opting in
        # to the owner's existing checkpoint. Both executions use real physics.
        event = dict(actor_side='life_resident', effect_state='APPLIED', action_kind='OPEN_MATTER_ACT',
            matter_target_ref='v08_matter:tidy_clean', operation_key='old-policy', decision_id='old-policy', receipt_ref='old-policy',
            open_act_payload=dict(intent_cn='挪杯子再收笔',stop_after_step=1,steps=[
                dict(op='PLACE_OR_MOVE',object_id='small_cup',target_parent_id='kitchen_sink'),
                dict(op='PLACE_OR_MOVE',object_id='pen_01',target_parent_id='home_staging_corner')]))
        original = bridge.v08_matter.compose_open_act
        def old_policy(root,payload,**kwargs):
            payload=dict(payload); payload.pop('keep_remaining',None)
            return original(root,payload,**kwargs)
        with patch.object(bridge.v08_matter,'compose_open_act',side_effect=old_policy):
            old = bridge.settle_v02_v03_round_consequences(self.root,event,now_iso=T0)
        self.assertTrue(old.get('settled'), old)
        self.assertEqual(old['details']['v08_matter_act']['status'],'partially_applied')
        self.assertEqual(engine.read_open_act_continuations_zero_write(self.root),[])
        self.assertEqual(engine._read_state_zero_write(self.root)['matter_objects']['small_cup']['parent_id'],'kitchen_sink')

    def test_attempt_exception_cannot_release_artifact_atomic_or_unknown_outcome(self):
        row=dict(status='BLOCKED',activity_kind=cycle_mod.V02_V03_ACTIVITY_KIND,
            origin_ref='v08_matter:resume:act_a',foreground_released=True,interruptibility='LIGHT',
            blocked_reason_code='OBJECT_NOT_AT_EXPECTED_SPOT',blocked_assessment=dict(
                assessed_by='s09_activity_owner',blocked_reason_code='OBJECT_NOT_AT_EXPECTED_SPOT'))
        cycle=object.__new__(cycle_mod.AutonomousLifeCycle)
        for change in ({'interruptibility':'ATOMIC'}, {'foreground_released':False},
                       {'activity_kind':'READING'}, {'blocked_assessment':{}},
                       {'blocked_reason_code':'SETTLEMENT_RAISED'}):
            cycle.open_activities=lambda: [{**row,**change}]
            self.assertIn(row['origin_ref'],cycle._paused_activity_targets())
        cycle.open_activities=lambda:[row]
        self.assertNotIn(row['origin_ref'],cycle._paused_activity_targets())


if __name__ == '__main__':
    unittest.main()

"""Retained generic plans share the physical commit; no prefix replay or private leak."""
import copy
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from tests.test_v08_universal_matter_engine import engine, T0
from components.phone import v08_living_traces_view as view


class OpenActContinuationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='open-act-continuation-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.act([dict(op='INTRODUCE_ITEM', object_id='snack', label_cn='三份小点心',
                       item_kind='prepared_food', target_parent_id='dining_table', portions=3, cook_state='cooked')])

    def act(self, steps, **kwargs):
        return engine.compose_open_act(self.root, dict(intent_cn='吃一份点心，再整理桌面', steps=steps, **kwargs), now_iso=T0)

    def start(self, **kwargs):
        opts = dict(keep_remaining=True, stop_after_step=1, operation_key='start')
        opts.update(kwargs)
        return self.act([dict(op='CONSUME_PORTION', object_id='snack', portions=1),
                         dict(op='PLACE_OR_MOVE', object_id='pen_01', target_parent_id='home_staging_corner')], **opts)

    def resume_body(self, receipt, **kwargs):
        return dict(continuation_id=receipt['continuation_id'],
                    expected_continuation_revision=receipt['continuation_revision'],
                    operation_key='resume', **kwargs)

    def disk(self):
        return json.loads(engine.state_path(self.root).read_text(encoding='utf-8'))

    def test_prefix_resume_duplicate_and_stale_revision(self):
        r = self.start()
        self.assertEqual(self.disk()['matter_objects']['snack']['portions_left'], 2)
        body = self.resume_body(r)
        done = engine.resume_open_act(self.root, body, now_iso=T0)
        self.assertEqual(done['continuation_status'], 'completed')
        self.assertTrue(engine.resume_open_act(self.root, body, now_iso=T0)['already_applied'])
        state = self.disk()
        self.assertEqual(state['matter_objects']['snack']['portions_left'], 2)
        self.assertEqual(state['matter_objects']['pen_01']['parent_id'], 'home_staging_corner')
        self.assertEqual(state['open_act_checkpoints'][r['continuation_id']]['steps_completed'], 2)
        with self.assertRaises(engine.V08MatterError) as err:
            engine.resume_open_act(self.root, {**body, 'operation_key':'stale'}, now_iso=T0)
        self.assertEqual(err.exception.reason_code, 'CONTINUATION_REVISION_CONFLICT')

    def test_moved_target_blocks_without_replaying_then_observe_and_resume(self):
        r = self.start()
        engine.partner_move_shared_object(self.root, dict(object_id='pen_01', target_parent_id='dining_table'), now_iso=T0)
        body = self.resume_body(r)
        with self.assertRaises(engine.V08MatterError) as err:
            engine.resume_open_act(self.root, body, now_iso=T0)
        self.assertEqual(err.exception.reason_code, 'OBJECT_NOT_AT_EXPECTED_SPOT')
        self.assertEqual(self.disk()['matter_objects']['snack']['portions_left'], 2)
        self.assertEqual(self.disk()['open_act_checkpoints'][r['continuation_id']]['continuation_revision'], 1)
        self.act([dict(op='OBSERVE_OBJECT', object_id='pen_01')])
        done = engine.resume_open_act(self.root, body, now_iso=T0)
        self.assertEqual(done['continuation_status'], 'completed')
        self.assertEqual(self.disk()['matter_objects']['snack']['portions_left'], 2)

    def test_abandon_keeps_physics_and_replay(self):
        r = self.start()
        body = self.resume_body(r)
        before = copy.deepcopy(self.disk()['matter_objects'])
        done = engine.abandon_open_act(self.root, body, now_iso=T0)
        self.assertFalse(done['physical_changes'])
        self.assertEqual(self.disk()['matter_objects'], before)
        row = self.disk()['open_act_checkpoints'][r['continuation_id']]
        self.assertEqual(row['remaining_steps'], [])
        self.assertEqual(row['status'], 'abandoned')
        self.assertTrue(engine.abandon_open_act(self.root, body, now_iso=T0)['already_applied'])

    def test_atomic_failure_has_no_prefix_or_checkpoint(self):
        before = engine.state_path(self.root).read_bytes()
        with patch.object(engine, '_atomic_write_state', side_effect=OSError('disk unavailable')):
            with self.assertRaises(OSError): self.start()
        self.assertEqual(engine.state_path(self.root).read_bytes(), before)
        self.assertEqual(self.start()['continuation_status'], 'paused')
        self.assertEqual(self.disk()['matter_objects']['snack']['portions_left'], 2)

    def test_resume_atomic_failure_and_competing_revision(self):
        r = self.start()
        before = engine.state_path(self.root).read_bytes()
        with patch.object(engine, '_atomic_write_state', side_effect=OSError('disk unavailable')):
            with self.assertRaises(OSError): engine.resume_open_act(self.root, self.resume_body(r), now_iso=T0)
        self.assertEqual(engine.state_path(self.root).read_bytes(), before)
        def attempt(key):
            try:
                return engine.resume_open_act(self.root, {**self.resume_body(r), 'operation_key':key}, now_iso=T0)['continuation_status']
            except engine.V08MatterError as err:
                return err.reason_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ['resume-a', 'resume-b']))
        self.assertCountEqual(results, ['completed', 'CONTINUATION_REVISION_CONFLICT'])
        self.assertEqual(self.disk()['matter_objects']['snack']['portions_left'], 2)

    def test_private_default_shared_summary_and_dynamic_withdrawal(self):
        self.start()
        self.assertEqual(engine.read_matter_space_view(self.root, actor_side='partner', now_iso=T0)['open_act_continuations'], [])
        r = self.start(operation_key='shared', share_progress=True)
        rows = engine.read_matter_space_view(self.root, actor_side='partner', now_iso=T0)['open_act_continuations']
        self.assertEqual(len(rows), 1)
        self.assertNotIn('remaining_steps', rows[0])
        self.assertNotIn('object_refs', rows[0])
        self.act([dict(op='PLACE_OR_MOVE', object_id='pen_01', target_parent_id='subject_private_drawer')])
        self.assertEqual(engine.read_matter_space_view(self.root, actor_side='partner', now_iso=T0)['open_act_continuations'], [])
        self.assertEqual(len(engine.read_matter_space_view(self.root, actor_side='subject', now_iso=T0)['open_act_continuations']), 2)
        with self.assertRaises(engine.V08MatterError):
            engine.resume_open_act(self.root, self.resume_body(r), actor_side='partner', now_iso=T0)

    def test_reach_miss_after_prefix_is_one_atomic_checkpoint_commit(self):
        engine.partner_move_shared_object(self.root, dict(object_id='pen_01', target_parent_id='dining_table'), now_iso=T0)
        writes = []
        original = engine._atomic_write_state
        def capture(root, state):
            writes.append(copy.deepcopy(state))
            return original(root, state)
        with patch.object(engine, '_atomic_write_state', side_effect=capture):
            r = self.start(stop_after_step=2)
        self.assertEqual(r['continuation_status'], 'paused')
        self.assertTrue(writes)
        for state in writes:
            self.assertEqual(state['matter_objects']['snack']['portions_left'], 2)
            self.assertIn(r['continuation_id'], state['open_act_checkpoints'])

    def test_capacity_refuses_before_effects_and_legacy_does_not_save(self):
        steps = [dict(op='CLEAN_SURFACE_OR_VESSEL', target_id='home_desk'),
                 dict(op='CLEAN_SURFACE_OR_VESSEL', target_id='dining_table')]
        for i in range(16):
            self.act(steps, keep_remaining=True, stop_after_step=1, operation_key=f'capacity-{i}')
        before = engine.state_path(self.root).read_bytes()
        with self.assertRaises(engine.V08MatterError) as err: self.start()
        self.assertEqual(err.exception.reason_code, 'CONTINUATION_CAPACITY_FULL')
        self.assertEqual(engine.state_path(self.root).read_bytes(), before)
        self.act(steps, stop_after_step=1)
        self.assertEqual(len(self.disk()['open_act_checkpoints']), 16)

        row = next(iter(self.disk()['open_act_checkpoints'].values()))
        engine.abandon_open_act(self.root, self.resume_body(row), now_iso=T0)
        self.start()
        self.assertEqual(len(self.disk()['open_act_checkpoints']), 16)

    def test_external_owner_steps_refused_before_any_prefix_or_handoff(self):
        before = engine.state_path(self.root).read_bytes()
        for op in ('BORROW_NEIGHBORHOOD_ITEM', 'RETURN_BORROWED_ITEM', 'DELIVER_CARD_TO_PUBLIC_BOARD'):
            with patch.object(engine, '_apply_neighborhood_command') as external:
                with self.assertRaises(engine.V08MatterError) as error:
                    self.act([dict(op='CONSUME_PORTION', object_id='snack', portions=1),dict(op=op)],
                             keep_remaining=True,stop_after_step=1,operation_key=op)
                self.assertEqual(error.exception.reason_code,'CONTINUATION_EXTERNAL_COMMIT_UNSUPPORTED')
                external.assert_not_called()
            self.assertEqual(engine.state_path(self.root).read_bytes(),before)

    def test_phone_permissions_fields_and_forget_projection(self):
        r = self.start(share_progress=True)
        body = dict(action='resume_open_act', **self.resume_body(r))
        self.assertEqual(view._validate_request_payload(body, actor_side='subject'), ('resume_open_act','subject'))
        with self.assertRaises(Exception): view._validate_request_payload(body, actor_side='partner')
        with self.assertRaises(Exception): view._validate_request_payload({**body,'expected_continuation_revision':True},actor_side='subject')
        with patch('components.life.scripts.v02_representation_lease_forget.load_unified_forget_barrier_readonly', return_value={'fail_closed':True}):
            self.assertEqual(engine.read_matter_space_view(self.root, actor_side='subject', now_iso=T0)['open_act_continuations'], [])
            with self.assertRaises(engine.V08MatterError): engine.resume_open_act(self.root, body, now_iso=T0)

    def test_reentry_hint_is_optional_private_zero_write_and_cleared(self):
        from chiyo_bundle import lived_context_bridge as lcb
        from components.life.scripts import v02_v03_daily_loop_bridge as bridge
        r = self.start()
        def line(**kwargs):
            args=dict(v04_ep=None, root=self.root, include_private=True,now_dt=datetime.fromisoformat(T0))
            args.update(kwargs)
            return lcb._format_v04_project_reentry_micro(**args) or ''
        before=engine.state_path(self.root).read_bytes()
        self.assertIn('有一件事留在断点',line())
        self.assertIn('也可以放下',line())
        self.assertNotIn('有一件事留在断点',line(include_private=False))
        self.assertNotIn('有一件事留在断点',line(npc_present=True))
        self.assertNotIn('有一件事留在断点',line(barrier={'fail_closed':True}))
        result=bridge.project_wake_and_interruption_reentry_zero_write(self.root,now_iso=T0,host_interrupted=True)
        checkpoint=next(row for row in result['resumable_threads'] if row['kind']=='open_act_continuation')
        self.assertFalse(checkpoint['forced_resume'])
        self.assertTrue(checkpoint['requires_fresh_conditions'])
        self.assertEqual(engine.state_path(self.root).read_bytes(),before)
        engine.abandon_open_act(self.root,self.resume_body(r),now_iso=T0)
        self.assertNotIn('有一件事留在断点',line())


if __name__ == '__main__': unittest.main()

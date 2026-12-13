"""Daily cognition consumes current known state, not a synthetic success story."""
import json
import unittest
from unittest.mock import patch

from tests import test_daily_choice_context as choice
from tests import test_daily_obstacle_recovery as fixture


class DailyMatterFeedbackTest(unittest.TestCase):
    def setUp(self):
        self.driver = choice.DailyChoiceContextTest()
        self.driver.setUp()
        self.addCleanup(self.driver.doCleanups)
        self.scene = self.driver.scene
        self.root = self.driver.root

    def rows(self, result):
        self.assertTrue(result.get('test_prompts'), result)
        return result['test_prompts'][0]['situation_context'].get('matter_use', {}).get('items', [])

    def test_finished_reading_and_device_effects_survive_restart_in_next_choice(self):
        self.scene.add('field_notes', [dict(kind='readable', capability_id='read',
            pages=['PRIVATE_PAGE_BODY'], requires_light=False)])
        self.scene.lamp('quiet_device')
        first = self.driver.cycle('v08_matter:use:field_notes:', 1)
        self.assertEqual(first['outcome'], 'ACTED', first)
        self.assertEqual(self.rows(first), [])
        second = self.driver.cycle('v08_matter:use:quiet_device:', 2)
        self.assertEqual(second['outcome'], 'ACTED', second)
        book = next((r for r in self.rows(second) if r['object_id'] == 'field_notes'), None)
        self.assertIsNotNone(book, self.rows(second))
        self.assertEqual(book['state']['current_page'], 1)
        self.assertTrue(book['state']['at_last_page'])
        self.assertFalse(any('v08_matter:use:field_notes:' in str(t) for t in second['test_offered_targets']))
        # New material permits a fresh choice; this is a new process on the same stores.
        self.scene.add('other_notes', [dict(kind='readable', capability_id='read',
            pages=['UNREAD_PAGE_BODY'], requires_light=False)])
        third = self.driver.cycle('do-not-select', 3)
        device = next((r for r in self.rows(third) if r['object_id'] == 'quiet_device'), None)
        self.assertIsNotNone(device, self.rows(third))
        self.assertEqual(device['state']['current_mode'], '刺眼')
        self.assertEqual(device['state']['resource_left'], 2)
        self.assertNotIn('PRIVATE_PAGE_BODY', json.dumps(third['test_prompts']))
        self.assertNotIn('UNREAD_PAGE_BODY', json.dumps(third['test_prompts']))
        self.assertFalse((self.root / 'memory').exists())

    def test_partner_change_only_reaches_daily_choice_after_observation(self):
        self.scene.add('shared_dial', [dict(kind='device', capability_id='dial',
            modes=['off', 'on', 'hidden_change'], allowed_actors=['subject', 'partner'])])
        self.assertEqual(self.driver.cycle('v08_matter:use:shared_dial:', 1)['outcome'], 'ACTED')
        fixture.engine.partner_use_shared_object(self.root, dict(object_id='shared_dial',
            capability_id='dial', mode='hidden_change', operation_key='partner-change'),
            now_iso='2026-12-09T21:02:00+08:00')
        self.scene.add('new_book', [dict(kind='readable', capability_id='read',
            pages=['UNREAD'], requires_light=False)])
        before = self.driver.cycle('v08_matter:use:new_book:', 3)
        old = next(r for r in self.rows(before) if r['object_id'] == 'shared_dial')
        self.assertEqual(old['state']['current_mode'], 'on')
        self.assertEqual(before['outcome'], 'ACTED', before)
        # An unseen mode edit cannot itself be a reason to inspect the object.
        # Explicit observation uses the existing physical primitive.
        fixture.engine.compose_open_act(self.root, dict(intent_cn='看看设备现在的状态',
            steps=[dict(op='OBSERVE_OBJECT', object_id='shared_dial')]),
            now_iso='2026-12-09T21:04:00+08:00')
        self.scene.add('next_book', [dict(kind='readable', capability_id='read',
            pages=['ANOTHER_UNREAD_PAGE'], requires_light=False)])
        after = self.driver.cycle('v08_matter:use:next_book:', 5)
        observed = next(r for r in self.rows(after) if r['object_id'] == 'shared_dial')
        self.assertEqual(observed['state']['current_mode'], 'hidden_change')

    def test_readonly_projection_filters_forgetting_and_hidden_state_and_marks_private(self):
        from components.life.scripts import v02_representation_lease_forget as rlf
        for oid in ('known', 'forgotten', 'hidden', 'private'):
            self.scene.add(oid, [dict(kind='readable', capability_id='read',
                pages=['PRIVATE_BODY_' + oid], requires_light=False)],
                parent='subject_private_drawer' if oid == 'private' else 'home_staging_corner')
            self.scene.act([dict(op='USE_OBJECT', object_id=oid, capability_id='read')])
        # Owner belief-loss path: a missed location must not reveal true state.
        fixture.engine.partner_move_shared_object(self.root, dict(object_id='hidden', target_parent_id='dining_table'), now_iso=fixture.NIGHT)
        with self.assertRaises(fixture.engine.V08MatterError):
            self.scene.act([dict(op='USE_OBJECT', object_id='hidden', capability_id='read', page=1)])
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.rglob('*') if p.is_file()}
        real_check = rlf.is_entity_forget_blocked
        with patch.object(rlf, 'is_entity_forget_blocked', side_effect=lambda ref, barrier: ref == 'forgotten' or real_check(ref, barrier)):
            view = fixture.engine.read_matter_use_context_zero_write(self.root, now_iso=fixture.NIGHT)
        self.assertEqual(view['status'], 'available')
        self.assertEqual({r['object_id'] for r in view['items']}, {'known', 'private'})
        self.assertTrue(next(r for r in view['items'] if r['object_id'] == 'private')['private'])
        self.assertTrue(view['not_for_sharing'])
        self.assertNotIn('PRIVATE_BODY', json.dumps(view))
        self.assertEqual(before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.root.rglob('*') if p.is_file()})
        with patch.object(rlf, 'load_unified_forget_barrier_readonly', return_value={'fail_closed': True}):
            self.assertEqual(fixture.engine.read_matter_use_context_zero_write(self.root)['status'], 'unavailable')
        fixture.engine.state_path(self.root).write_text('{broken', encoding='utf-8')
        broken = fixture.engine.read_matter_use_context_zero_write(self.root)
        self.assertEqual(broken['status'], 'unavailable')
        self.assertEqual(broken['items'], [])

    def test_timer_and_prompt_bounds_keep_facts_without_raw_payload(self):
        from tests.test_lived_day_core_v04 import _adapter, _request
        self.scene.add('timer_box', [dict(kind='device', capability_id='dial', modes=['off', 'on'],
            mode_timeouts={'on': dict(minutes=2, next_mode='off')}, cooldown_minutes=5)])
        self.scene.act([dict(op='USE_OBJECT', object_id='timer_box', capability_id='dial', mode='on')])
        before = fixture.engine.state_path(self.root).read_bytes()
        view = fixture.engine.read_matter_use_context_zero_write(self.root, now_iso='2026-12-09T21:01:00+08:00')
        self.assertEqual(view['items'][0]['state']['timer_status'], 'running')
        self.assertTrue(view['items'][0]['state']['cooldown_active'])
        after = fixture.engine.read_matter_use_context_zero_write(self.root, now_iso='2026-12-09T21:03:00+08:00')
        self.assertEqual(after['items'][0]['state']['current_mode'], 'off')
        self.assertEqual(after['items'][0]['state']['last_auto_transition_to'], 'off')
        self.assertEqual(before, fixture.engine.state_path(self.root).read_bytes())
        row = view['items'][0]
        row['label'] = 'label' * 100
        row['state']['page_content_cn'] = 'DO_NOT_LEAK_PAGE'
        row['execution_payload'] = 'DO_NOT_LEAK_STEPS'
        view['items'] = [row] * 20
        text, payload = _adapter().build_prompt(_request(situation_context={'matter_use': view}))
        self.assertEqual(len(payload['situation_context']['matter_use']['items']), 4)
        self.assertNotIn('DO_NOT_LEAK', text)
        self.assertLessEqual(len(payload['situation_context']['matter_use']['items'][0]['label']), 40)
        text, payload = _adapter(max_prompt_chars=2400).build_prompt(_request(situation_context={'matter_use': view}))
        self.assertEqual(json.loads(text), payload)
        self.assertTrue(payload['candidates'])


if __name__ == '__main__':
    unittest.main()

"""Real daily prompt and physical execution, with only the model answer controlled."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from tests import test_daily_obstacle_recovery as fixture


class DailyChoiceContextTest(unittest.TestCase):
    def setUp(self):
        self.scene = fixture.DailyObstacleRecoveryTest()
        self.scene.setUp()
        self.addCleanup(self.scene.doCleanups)
        self.root = self.scene.root

    def cycle(self, target, minute, **extra):
        command = dict(action='cycle', target=target, capture_prompt=True,
            now=f'2026-12-09T21:{minute:02d}:00+08:00', trigger=f'evt:choice-{minute}', **extra)
        result = subprocess.run([sys.executable, '-X', 'utf8',
            str(Path(__file__).parent / 'helpers/general_discovery_driver.py'),
            str(self.root), str(self.root / 'world'), json.dumps(command)],
            capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.strip().splitlines()[-1])

    def candidate(self, result, target):
        rows = [c for p in result['test_prompts'] for c in p['candidates']
                if any(t.startswith(target) for t in c.get('target_refs', []))]
        self.assertTrue(rows, result)
        return rows[0]

    def test_two_objects_have_distinct_actions_and_execute_the_selected_one(self):
        self.scene.add('travel_book', [dict(kind='readable', capability_id='pages',
            pages=['PRIVATE_PAGE_MUST_NOT_BE_IN_DECISION'], requires_light=False)])
        self.scene.lamp('desk_light')
        result = self.cycle('v08_matter:use:travel_book:', 1)
        self.assertEqual(result['outcome'], 'ACTED', result)
        book = self.candidate(result, 'v08_matter:use:travel_book:')
        light = self.candidate(result, 'v08_matter:use:desk_light:')
        self.assertIn('travel_book', book['description'])
        self.assertIn('翻一页', book['description'])
        self.assertIn('1/1', book['description'])
        self.assertIn('desk_light', light['description'])
        self.assertIn('切到', light['description'])
        self.assertNotIn('PRIVATE_PAGE_MUST_NOT_BE_IN_DECISION', json.dumps(result['test_prompts']))
        state = fixture.engine._read_state_zero_write(self.root)['matter_objects']
        self.assertEqual(state['travel_book']['use_state']['by_capability']['pages']['current_page'], 1)
        self.assertEqual(state['desk_light']['use_state']['by_capability']['dial']['current_mode'], '休息')

    def test_preparation_explains_original_intent_and_progress_then_resumes(self):
        self.scene.book()
        self.scene.lamp()
        fixture.engine.compose_open_act(self.root, dict(intent_cn='读完旅行札记', steps=[
            dict(op='CLEAN_SURFACE_OR_VESSEL', target_id='home_desk'),
            dict(op='USE_OBJECT', object_id='field_book', capability_id='pages')],
            keep_remaining=True, stop_after_step=1, operation_key='choice-retain'), now_iso=fixture.NIGHT)
        preparation = self.cycle('v08_matter:prepare:', 1)
        self.assertEqual(preparation['outcome'], 'ACTED', preparation)
        description = self.candidate(preparation, 'v08_matter:prepare:')['description']
        for text in ('读完旅行札记', 'unusual_light', '柔和', '光线不足', '已做1步', '剩1步'):
            self.assertIn(text, description)
        state = fixture.engine._read_state_zero_write(self.root)['matter_objects']
        self.assertEqual(state['field_book']['use_state']['by_capability']['pages']['current_page'], 0)
        resumed = self.cycle('v08_matter:resume:', 2)
        self.assertEqual(resumed['outcome'], 'ACTED', resumed)
        description = self.candidate(resumed, 'v08_matter:resume:')['description']
        for text in ('读完旅行札记', '已做1步', '剩1步'):
            self.assertIn(text, description)
        self.assertNotIn('晚间读到的一页', json.dumps(resumed['test_prompts'], ensure_ascii=False))
        state = fixture.engine._read_state_zero_write(self.root)['matter_objects']
        self.assertEqual(state['field_book']['use_state']['by_capability']['pages']['current_page'], 1)
        self.assertEqual(fixture.engine.read_open_act_continuations_zero_write(self.root)[0]['status'], 'completed')

    def test_changed_world_during_choice_does_not_replace_selected_version(self):
        self.scene.add('travel_book', [dict(kind='readable', capability_id='pages',
            pages=['first page', 'second page'], requires_light=False)])
        result = self.cycle('v08_matter:use:travel_book:', 1, change_while_choosing=dict(
            intent_cn='选择期间整理桌面', operation_key='change-during-choice',
            steps=[dict(op='CLEAN_SURFACE_OR_VESSEL', target_id='home_desk')]))
        self.assertNotEqual(result['outcome'], 'ACTED', result)
        self.assertEqual(result['outcome'], 'DECISION_FAILED', result)
        selected = self.candidate(result, 'v08_matter:use:travel_book:')
        self.assertEqual(result['test_candidate_status'][selected['candidate_id']]['invalidation_reason'],
                         'EXTRA_OPPORTUNITY_REVISED')
        self.assertIn('1/2', self.candidate(result, 'v08_matter:use:travel_book:')['description'])
        state = fixture.engine._read_state_zero_write(self.root)['matter_objects']
        self.assertEqual(state['travel_book']['use_state']['by_capability']['pages']['current_page'], 0)

    def test_updated_checkpoint_has_new_progress_and_unavailable_source_stays_absent(self):
        self.scene.add('travel_book', [dict(kind='readable', capability_id='pages', pages=['PRIVATE_BODY'], requires_light=False)])
        self.scene.lamp()
        self.scene.add('FORBIDDEN_DEVICE', [dict(kind='device', capability_id='switch',
            modes=['off', 'on'], allowed_actors=['partner'])])
        checkpoint = fixture.engine.compose_open_act(self.root, dict(intent_cn='读书后调整设备', steps=[
            dict(op='CLEAN_SURFACE_OR_VESSEL', target_id='home_desk'),
            dict(op='USE_OBJECT', object_id='travel_book', capability_id='pages'),
            dict(op='USE_OBJECT', object_id='unusual_light', capability_id='dial', mode='柔和')],
            keep_remaining=True, stop_after_step=1, operation_key='three-steps'), now_iso=fixture.NIGHT)
        before = self.cycle('do-not-select', 1)
        self.assertIn('已做1步，剩2步', self.candidate(before, 'v08_matter:resume:')['description'])
        fixture.engine.resume_open_act(self.root, dict(continuation_id=checkpoint['continuation_id'],
            expected_continuation_revision=1, operation_key='partial-resume', stop_after_step=1),
            now_iso='2026-12-09T21:02:00+08:00')
        after = self.cycle('v08_matter:resume:', 3)
        self.assertEqual(after['outcome'], 'ACTED', after)
        self.assertIn('已做2步，剩1步', self.candidate(after, 'v08_matter:resume:')['description'])
        for result in (before, after):
            prompt_text = json.dumps(result['test_prompts'], ensure_ascii=False)
            self.assertNotIn('FORBIDDEN_DEVICE', prompt_text)
            self.assertNotIn('PRIVATE_BODY', prompt_text)
            for prompt in result['test_prompts']:
                for candidate in prompt['candidates']:
                    self.assertLessEqual(len(candidate.get('description', '')), 160)
        self.assertNotIn('已做1步，剩2步', json.dumps(after['test_prompts'], ensure_ascii=False))
        state = fixture.engine._read_state_zero_write(self.root)['matter_objects']
        self.assertEqual(state['travel_book']['use_state']['by_capability']['pages']['current_page'], 1)
        self.assertEqual(state['unusual_light']['use_state']['by_capability']['dial']['current_mode'], '柔和')


if __name__ == '__main__':
    unittest.main()

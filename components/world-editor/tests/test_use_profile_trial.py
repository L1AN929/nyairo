import copy
import json
import sys
import unittest
from unittest.mock import patch
from pathlib import Path

BASE=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(BASE),str(Path(__file__).parent)]
from trial_sandbox import run_isolated_trial_hour
from model import WorldError
from test_v08_ch44_trial_and_merge import build_package


def configured():
    p=build_package()
    p['objects'][1]['use_profile']={'capabilities':[
        {'kind':'readable','capability_id':'read','pages':['原正文'], 'requires_modes':[{'capability_id':'power','modes':['阅读']} ]},
        {'kind':'device','capability_id':'power','modes':['关闭','阅读'],'resource_initial':5,'resource_cost':1},
    ]}
    return p


class UseProfileTrialTests(unittest.TestCase):
    def test_actual_cost_and_content_difference_without_input_mutation(self):
        p=configured();before=copy.deepcopy(p);q=copy.deepcopy(p)
        q['objects'][1]['use_profile']['capabilities'][0]['pages']=['改后的正文']
        q['objects'][1]['use_profile']['capabilities'][1]['resource_cost']=3
        r=run_isolated_trial_hour(p,compare_package=q)['comparison']
        old=r['baseline']['use_trials']['rows'];new=r['candidate']['use_trials']['rows']
        self.assertEqual(old[0]['resource_left'],4);self.assertEqual(new[0]['resource_left'],2)
        self.assertEqual(old[1]['page_content_cn'],'原正文');self.assertEqual(new[1]['page_content_cn'],'改后的正文')
        self.assertTrue(r['diff']['has_observable_changes']);self.assertEqual(len(r['diff']['uses']['changed']),2)
        self.assertEqual(p,before)

    def test_refusal_does_not_turn_into_reading_or_simulated_success(self):
        p=configured();p['objects'][1]['use_profile']['capabilities'][1]['resource_initial']=0
        r=run_isolated_trial_hour(p)
        rows=r['use_trials']['rows']
        self.assertEqual(rows[0]['reason_code'],'RESOURCE_EXHAUSTED')
        self.assertEqual(rows[1]['reason_code'],'USE_CONDITION_UNMET')
        self.assertNotIn('page_content_cn',rows[1]);self.assertEqual(r['llm_calls'],0)

    def test_untested_remote_objects_and_step_cap_are_explicit(self):
        p=configured();sample=p['objects'][1]
        for i in range(7):
            obj=copy.deepcopy(sample);obj.update(id=f'book-{i}',name=f'配置物件{i}');p['objects'].append(obj)
        r=run_isolated_trial_hour(p)
        self.assertEqual(len(r['use_trials']['rows']),12)
        self.assertEqual(len(r['use_trials']['skipped']),4)
        self.assertEqual(r['use_trials']['configured_count'],16)
        p=build_package(extra_room=True);obj=p['objects'][-1]
        p['rooms'][-1].update(id='public-market',name='市集',kind='shop')
        p['connections'][0]['to']='public-market';obj['room_id']='public-market'
        obj['use_profile']={'capabilities':[{'kind':'readable','pages':['远处内容']}]}
        r=run_isolated_trial_hour(p)
        self.assertEqual(len(r['use_trials']['rows']),0)
        self.assertEqual(r['use_trials']['skipped'][0]['skip_reason_cn'],'不在试住起点可见范围')

    def test_timer_only_change_appears_in_final_state_not_action_receipt(self):
        p=configured();cap=p['objects'][1]['use_profile']['capabilities'][1]
        cap['mode_timeouts']={'阅读':{'minutes':2,'next_mode':'关闭'}}
        q=copy.deepcopy(p);q['objects'][1]['use_profile']['capabilities'][1]['mode_timeouts']['阅读']['minutes']=90
        r=run_isolated_trial_hour(p,compare_package=q)['comparison']
        old,new=r['baseline']['use_trials']['rows'],r['candidate']['use_trials']['rows']
        self.assertEqual(old[0]['current_mode'],new[0]['current_mode'])
        self.assertEqual(old[0]['end_current_mode'],'关闭');self.assertEqual(new[0]['end_current_mode'],'阅读')
        self.assertEqual(old[0]['end_timer_cn'],'已按定时切换');self.assertEqual(new[0]['end_timer_cn'],'仍在计时')
        self.assertEqual(old[1]['end_condition_cn'],'模式前提未满足');self.assertEqual(new[1]['end_condition_cn'],'模式前提满足')
        self.assertEqual(old[0]['end_resource_left'],4);self.assertEqual(new[0]['end_resource_left'],4)
        self.assertTrue(r['diff']['has_observable_changes'])
        changed=[c for row in r['diff']['uses']['changed'] for c in row['changes']]
        self.assertTrue(changed);self.assertTrue(all(c['field'].startswith('end_') for c in changed))

    def test_rejected_start_does_not_invent_a_timer_expiry(self):
        p=configured();cap=p['objects'][1]['use_profile']['capabilities'][1]
        cap['resource_initial']=0;cap['mode_timeouts']={'阅读':{'minutes':2,'next_mode':'关闭'}}
        row=run_isolated_trial_hour(p)['use_trials']['rows'][0]
        self.assertEqual(row['outcome_cn'],'条件未满足');self.assertEqual(row['end_current_mode'],'关闭')
        self.assertEqual(row['end_timer_cn'],'未运行定时');self.assertEqual(row['end_resource_left'],0)

    def test_shared_schedule_waits_and_reuses_same_capability_without_false_reads(self):
        p=configured();obj=p['objects'][1];cap=obj['use_profile']['capabilities'][1]
        cap['mode_timeouts']={'阅读':{'minutes':2,'next_mode':'关闭'}}
        q=copy.deepcopy(p);q['objects'][1]['use_profile']['capabilities'][1]['mode_timeouts']['阅读']['minutes']=90
        plan=[{'at_minute':0,'object_id':obj['id'],'capability_id':'power','mode':'阅读'},
              {'at_minute':1,'object_id':obj['id'],'capability_id':'read','page':1},
              {'at_minute':3,'object_id':obj['id'],'capability_id':'read','page':1}]
        original=copy.deepcopy(plan)
        result=run_isolated_trial_hour(p,compare_package=q,use_plan=plan)['comparison']
        a,b=result['baseline']['use_trials']['rows'],result['candidate']['use_trials']['rows']
        self.assertEqual(a[1]['page_content_cn'],'原正文');self.assertEqual(a[2]['reason_code'],'USE_CONDITION_UNMET')
        self.assertNotIn('page_content_cn',a[2]);self.assertEqual(b[2]['page_content_cn'],'原正文')
        self.assertEqual(len({r['probe_id'] for r in a}),3);self.assertEqual([r['at_minute'] for r in b],[0,1,3]);self.assertEqual(plan,original)
        q['objects'].pop(1)
        missing=run_isolated_trial_hour(p,compare_package=q,use_plan=plan)['comparison']['candidate']['use_trials']['rows']
        self.assertEqual(len(missing),3);self.assertTrue(all(r['outcome_cn']=='条件未满足' for r in missing))

    def test_malformed_plan_rejected_before_any_trial(self):
        step={'at_minute':0,'object_id':'book','capability_id':'read','page':1}
        for bad in [[],[step]*13,[{**step,'at_minute':True}],[{**step,'at_minute':60}],
                    [{**step,'at_minute':3},step],[{**step,'page':0}],[{**step,'raw_state':{}}],[{**step,'mode':'on'}]]:
            with self.subTest(plan=bad),patch('trial_sandbox._run_trial_once') as run:
                with self.assertRaises(WorldError):run_isolated_trial_hour(configured(),use_plan=bad)
                run.assert_not_called()

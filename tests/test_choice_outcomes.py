import json
import tempfile
import unittest
from pathlib import Path
from components.life.scripts import v02_agency_depth_engine as engine
from components.phone import v02_agency_depth_view as view


class ChoiceOutcomes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def call(self, action, when='2026-12-08T12:00:00Z', actor='subject', **data):
        code, doc = view.mutate_v02_agency_depth_view(self.root,
            dict(action=action, **data), actor_side=actor, now_iso=when)
        self.assertEqual(code, 200, doc)
        return doc

    def choice(self, day=1, chosen='茶', options=None, shared=True, context='alone'):
        return self.call('record_choice_episode', f'2026-12-{day:02}T08:00:00Z',
            domain='任意领域', chosen=chosen, options=options or ['茶','水'],
            choice_mode='spontaneous', forgone_cost='放弃另一项带来的清爽口感',
            social_context=context, shared=shared)['choice_episodes'][0]['episode_id']

    def outcome(self, eid, revision=0, **kw):
        return self.call('record_choice_outcome', episode_id=eid,
            expected_outcome_revision=revision,
            **(dict(assessment='positive', summary_cn='体验之后仍然喜欢',
                    feedback_stage='before_feedback', shared=True) | kw))

    def test_choice_without_outcome_and_confounded_outcomes_do_not_promote(self):
        self.choice(chosen='水', options=['水','果汁'])
        ids=[self.choice(d, options=['茶','水'] if d<4 else ['茶','果汁'],
                         context='alone' if d<4 else 'with_partner') for d in (2,3,4)]
        state=engine.project_v02_agency_depth(self.root, has_subject_capability=True)
        self.assertTrue(all(p['status']!='SUPPORTED' for p in state['preferences']))
        for eid in ids:self.outcome(eid, feedback_stage='after_feedback')
        self.assertFalse(engine.summarize_agency_depth_state_for_context(self.root)['supported_preferences'])
        for eid in ids: self.outcome(eid,1)
        self.assertEqual(engine.summarize_agency_depth_state_for_context(self.root)['supported_preferences'][0]['title'],'茶')
        self.outcome(ids[-1],2,assessment='negative',summary_cn='重新想过，这次不合口味')
        self.assertFalse(engine.summarize_agency_depth_state_for_context(self.root)['supported_preferences'])

    def test_revision_retry_private_withdrawal_restart_and_context(self):
        eid=self.choice()
        self.outcome(eid,operation_key='review-once',summary_cn='仅这一次分享')
        self.outcome(eid,operation_key='review-once',summary_cn='仅这一次分享')
        self.assertEqual(engine.project_v02_agency_depth(self.root,has_subject_capability=True)['choice_episodes'][0]['outcome']['revision'],1)
        code,_=view.mutate_v02_agency_depth_view(self.root,dict(action='record_choice_outcome',episode_id=eid,
            expected_outcome_revision=0,assessment='mixed',summary_cn='旧窗口覆盖',feedback_stage='unknown'),actor_side='subject')
        self.assertEqual(code,409)
        self.outcome(eid,1,shared=False,summary_cn='私人评价不得泄漏')
        disk=self.root/'state/v02_agency_depth_state.json';before=disk.read_bytes()
        public=engine.project_v02_agency_depth(self.root)
        self.assertNotIn('outcome',public['choice_episodes'][0])
        self.assertNotIn('私人评价',json.dumps(public,ensure_ascii=False))
        self.assertFalse(engine.summarize_agency_depth_state_for_context(self.root,include_private=False)['recent_choice_outcomes'])
        private=engine.project_v02_agency_depth(self.root,has_subject_capability=True)
        self.assertEqual(private['choice_episodes'][0]['outcome']['revision'],2)
        self.assertEqual(before,disk.read_bytes())
        from chiyo_bundle.lived_context_bridge import _format_v02_deep_surfaces
        from datetime import datetime, timezone
        args=dict(runtime_doc=None, agency_doc=private, crossmodal_doc=None,
                  now_dt=datetime.now(timezone.utc), include_private_ad=False, include_private_cm=False)
        self.assertNotIn('私人评价',_format_v02_deep_surfaces(**args) or '')
        args['include_private_ad']=True
        self.assertIn('私人评价',_format_v02_deep_surfaces(**args))

    def test_missing_choice_partner_forgery_and_private_origin(self):
        payload=dict(action='record_choice_outcome',episode_id='missing',expected_outcome_revision=0,
                     assessment='positive',summary_cn='不能凭空评价',feedback_stage='before_feedback',shared=True)
        self.assertEqual(view.mutate_v02_agency_depth_view(self.root,payload,actor_side='subject')[0],404)
        eid=self.choice(shared=False);payload['episode_id']=eid
        self.assertEqual(view.mutate_v02_agency_depth_view(self.root,payload,actor_side='partner')[0],403)
        self.assertEqual(view.mutate_v02_agency_depth_view(self.root,payload,actor_side='subject')[0],409)
        payload['shared']=False
        self.assertEqual(view.mutate_v02_agency_depth_view(self.root,payload,actor_side='subject',now_iso='2026-11-01T00:00:00Z')[0],400)

    def test_legacy_verified_label_is_not_exempt_from_result_evidence(self):
        self.choice()
        path=self.root/'state/v02_agency_depth_state.json'
        raw=json.loads(path.read_text(encoding='utf-8'));raw['preferences'][0].update(status='SUPPORTED',choice_evidence_verified=True)
        path.write_text(json.dumps(raw),encoding='utf-8');before=path.read_bytes()
        self.assertEqual(engine.project_v02_agency_depth(self.root)['preferences'][0]['status'],'TENTATIVE')
        self.assertEqual(before,path.read_bytes())

if __name__ == '__main__': unittest.main()

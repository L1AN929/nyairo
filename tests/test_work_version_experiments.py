import json
import tempfile
import unittest
from pathlib import Path
from components.phone import v04_elastic_play_view as view
from components.life.scripts import v04_elastic_play_learning as engine


class WorkVersionExperiments(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.refs=dict(artifact_id='work-a',left_version_id='v1',right_version_id='v2')
        self.live=True;self.share='share-1'

    def source(self, **refs):
        self.assertEqual(refs,self.refs)
        return dict(ok=True,data=dict(view='partner_default',withheld=not self.live,
            artifact=dict(artifact_id='work-a'),versions={
                'left':dict(status='available',version_id='v1',delivered_share_id=self.share,excerpt='已寄达左侧片段'),
                'right':dict(status='available',version_id='v2',delivered_share_id='share-2',excerpt='已寄达右侧片段')}))

    def action(self, **payload):
        return view.mutate_v04_elastic_play_view(self.root,
            dict(action='propose_or_respond_experiment',**payload),actor_side='partner',
            work_source_resolver=self.source)

    def propose(self):
        code,doc=self.action(exp_op='propose',title='两版怎么读',question='这里有引用左侧片段吗？',
            experiment_id='test-exp',work_versions=self.refs,operation_key='first')
        self.assertEqual(code,200,doc);return doc

    def test_bound_read_no_copied_body_and_idempotent_reopen(self):
        first=self.propose();self.propose()
        self.assertEqual(len(first['data']['experiments']),1)
        path=engine.elastic_play_state_path(self.root);before=path.read_bytes()
        self.assertNotIn('已寄达',before.decode('utf-8'))
        code,doc=view.read_v04_elastic_play_view(self.root,work_source_resolver=self.source)
        self.assertEqual(code,200)
        self.assertEqual(doc['data']['experiments'][0]['original_snippet'],'已寄达左侧片段')
        self.assertEqual(before,path.read_bytes())
        _,without=view.read_v04_elastic_play_view(self.root)
        self.assertFalse(without['data']['experiments'][0]['source_available'])

    def test_revoke_hides_all_derived_text_and_blocks_mutation(self):
        self.propose()
        self.assertEqual(self.action(exp_op='record_take',experiment_id='test-exp',take_text='评价引用左侧原文')[0],200)
        self.assertEqual(self.action(exp_op='pause_keep_both',experiment_id='test-exp',divergence_memo_cn='只保留这个敏感小结')[0],200)
        self.live=False
        _,doc=view.read_v04_elastic_play_view(self.root,work_source_resolver=self.source)
        text=json.dumps(doc,ensure_ascii=False)
        for secret in ('评价引用','敏感小结','两版怎么读','已寄达左侧'):
            self.assertNotIn(secret,text)
        self.assertEqual(self.action(exp_op='record_take',experiment_id='test-exp',take_text='迟来的评价')[0],409)
        self.assertEqual(self.action(exp_op='pause_keep_both',target_work_ref='work-a',divergence_memo_cn='不能借作品引用绕过')[0],409)
        self.assertEqual(engine.project_divergence_for_work_zero_write(self.root,'work-a'),[])
        # No source service: raw-state hint paths must not revive a kept memo.
        self.assertEqual(engine.project_v04_elastic_play(self.root)['unresolved_bound_divergences']['rows'],[])

    def test_new_delivery_cannot_silently_replace_comparison_basis(self):
        self.propose();self.share='replacement-share'
        _,doc=view.read_v04_elastic_play_view(self.root,work_source_resolver=self.source)
        self.assertFalse(doc['experiments'][0]['source_available'])

    def test_forged_text_bad_refs_and_duplicate_identity_rejected(self):
        code,_=self.action(exp_op='propose',title='mixed',work_versions=self.refs,original_snippet='造的原文')
        self.assertEqual(code,400)
        code,_=self.action(exp_op='propose',title='invalid',work_versions=dict(self.refs,subject_view=True))
        self.assertEqual(code,400)  # Existing view rejects forged identity fields first.
        self.propose()
        code,_=self.action(exp_op='propose',title='覆写',experiment_id='test-exp',work_versions=self.refs)
        self.assertEqual(code,409)


if __name__ == '__main__':unittest.main()

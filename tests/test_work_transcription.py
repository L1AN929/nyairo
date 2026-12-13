import json
import tempfile
import unittest
from pathlib import Path
from components.world.scripts import v08_universal_matter as matter
from components.phone.v08_living_traces_view import mutate_v08_living_traces_view


class WorkTranscriptionTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        matter.partner_bring_item(self.root,{'object_id':'paper-a','label_cn':'卡片','item_kind':'paper','paper_like':True,'target_parent_id':'home_staging_corner'})
        self.source={'ok':True,'view':'subject','artifact_id':'work-a','version_id':'version-a','version_number':3,'excerpt':'第一行旧正文。第二行正文。'}
        self.step={'op':'TRANSCRIBE_TO_PAPER','object_id':'paper-a','artifact_id':'work-a','version_id':'version-a','snapshot_excerpt_cn':'第一行旧正文。'}
    def resolver(self,**kwargs):return dict(self.source)
    def act(self,**extra):
        return matter.compose_open_act(self.root,{'intent_cn':'把作品开头抄下来','operation_key':'transcribe-a','steps':[dict(self.step,**extra)]},work_source_resolver=self.resolver)
    def paper(self):return matter._read_state_zero_write(self.root)['matter_objects']['paper-a']
    def test_unverified_forged_source_and_excerpt_fail_without_paper_write(self):
        original=matter.state_path(self.root).read_bytes()
        with self.assertRaises(matter.V08MatterError):matter.compose_open_act(self.root,{'intent_cn':'抄写','steps':[self.step]})
        for source in (dict(self.source,ok=False),dict(self.source,view='partner'),dict(self.source,version_id='another')):
            self.source=source
            with self.assertRaises(matter.V08MatterError):self.act(source_verified=True)
            self.assertEqual(matter.state_path(self.root).read_bytes(),original)
        self.source.update(ok=True,view='subject',version_id='version-a')
        with self.assertRaises(matter.V08MatterError) as error:self.act(snapshot_excerpt_cn='从未写过的文字')
        self.assertEqual(error.exception.reason_code,'WORK_EXCERPT_MISMATCH');self.assertEqual(matter.state_path(self.root).read_bytes(),original)
    def test_verified_copy_replay_and_source_change_do_not_rewrite_physical_paper(self):
        receipt=self.act();self.assertTrue(receipt['step_results'][0]['source_verified'])
        self.assertEqual(self.paper()['transcribed_source']['source_version_number'],3)
        original=matter.state_path(self.root).read_bytes();self.source.update(ok=False,excerpt='新正文')
        self.assertTrue(self.act()['already_applied'])
        self.assertEqual(matter.state_path(self.root).read_bytes(),original)
        self.assertEqual(self.paper()['inscribed_text_cn'],'第一行旧正文。')
    def test_phone_permissions_and_pending_resume_recheck_source(self):
        payload={'action':'compose_open_act','intent_cn':'抄写','steps':[self.step]}
        status,_=mutate_v08_living_traces_view(self.root,payload,actor_side='partner',work_source_resolver=self.resolver)
        self.assertEqual(status,403)
        payload.update(keep_remaining=True,stop_after_step=1,operation_key='pause-before-copy',steps=[{'op':'OBSERVE_OBJECT','object_id':'paper-a'},self.step])
        status,r=mutate_v08_living_traces_view(self.root,payload,actor_side='subject',work_source_resolver=self.resolver)
        self.assertEqual(status,200,r)
        row=next(iter(matter._read_state_zero_write(self.root)['open_act_checkpoints'].values()))
        self.source['ok']=False
        with self.assertRaises(matter.V08MatterError) as error:
            matter.resume_open_act(self.root,{'continuation_id':row['continuation_id'],'expected_continuation_revision':row['continuation_revision'],'operation_key':'resume-no-source'},work_source_resolver=self.resolver)
        self.assertEqual(error.exception.reason_code,'WORK_SOURCE_UNAVAILABLE')
        self.assertIsNone(self.paper()['inscribed_text_cn'])

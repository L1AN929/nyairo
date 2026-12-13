import json
import tempfile
import unittest
from pathlib import Path
from datetime import datetime
from components.phone import v04_elastic_play_view as view
from components.life.scripts import v04_elastic_play_learning as engine


class PersonalProjectWorkPages(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.live = True; self.delivered = False; self.share_id = 'share-one'
        self.ref = dict(artifact_id='work-one', version_id='version-one')
        self.act(op='start', project_id='small-book', purpose_cn='手边小册', medium_kind='place_booklet')

    def source(self, *, artifact_id, version_id, subject_view=False):
        if not self.live or dict(artifact_id=artifact_id, version_id=version_id) != self.ref or (not subject_view and not self.delivered):
            return dict(ok=False)
        return dict(ok=True, artifact_id=artifact_id, version_id=version_id,
                    view='subject' if subject_view else 'partner', version_number=1,
                    excerpt='私人全文内容' if subject_view else '仅授权的一小段', share_id=self.share_id)

    def read(self, subject=True):
        code, doc = view.read_v04_elastic_play_view(self.root, has_subject_capability=subject,
                                                   project_source_resolver=self.source)
        self.assertEqual(code,200,doc)
        return doc['data']

    def act(self, **payload):
        payload.setdefault('project_id','small-book')
        code,doc = view.mutate_v04_elastic_play_view(self.root,dict(action='curate_personal_project',**payload),
            actor_side='subject',project_source_resolver=self.source)
        self.assertEqual(code,200,doc)
        return doc['data']

    def add(self):
        return self.act(op='add_work_version',work_version=self.ref,expected_revision=self.read()['revision'],operation_key='add-version')

    def share(self):
        self.delivered=True
        data=self.read(); row=data['personal_projects'][0]['entries'][0]
        return self.act(op='share_page',entry_id=row['entry_id'],expected_revision=data['revision'])

    def test_private_reference_and_no_body_copy(self):
        data=self.add();entry=data['personal_projects'][0]['entries'][0]
        self.assertEqual(entry['source_excerpt'],'私人全文内容')
        self.assertEqual(self.read(False)['personal_projects'],[])
        path=engine.elastic_play_state_path(self.root);before=path.read_bytes()
        self.assertNotIn('私人全文',before.decode('utf-8'))
        self.read();self.assertEqual(path.read_bytes(),before)
        self.share()
        text=json.dumps(self.read(False),ensure_ascii=False)
        self.assertIn('仅授权的一小段',text);self.assertNotIn('私人全文',text)

    def test_unshared_version_cannot_be_disclosed_and_duplicate_is_idempotent(self):
        first=self.add()
        code,doc=view.mutate_v04_elastic_play_view(self.root,dict(action='curate_personal_project',op='share_page',
            project_id='small-book',entry_id=first['personal_projects'][0]['entries'][0]['entry_id'],expected_revision=first['revision']),
            actor_side='subject',project_source_resolver=self.source)
        self.assertEqual(code,409,doc)
        # Same exact original command is replayed even after the state revision advances.
        self.act(op='add_work_version',work_version=self.ref,expected_revision=first['revision']-1,operation_key='add-version')
        self.assertEqual(len(self.read()['personal_projects'][0]['entries']),1)

    def test_source_loss_share_replacement_and_withdrawal(self):
        self.add();self.share()
        self.share_id='different-delivery'
        self.assertFalse(self.read(False)['personal_projects'][0]['entries'][0]['source_available'])
        self.assertNotIn('仅授权',json.dumps(self.read(False),ensure_ascii=False))
        self.live=False
        self.assertFalse(self.read()['personal_projects'][0]['entries'][0]['source_available'])
        data=self.read();eid=data['personal_projects'][0]['entries'][0]['entry_id']
        self.act(op='withdraw_page',entry_id=eid,expected_revision=data['revision'])
        self.assertEqual(self.read(False)['personal_projects'],[])
        self.live=True
        self.assertEqual(self.read(False)['personal_projects'],[])

    def test_permissions_forged_refs_and_stale_mutation(self):
        before=engine.elastic_play_state_path(self.root).read_bytes()
        for ref in [dict(self.ref,subject_view=True),dict(self.ref,version_id='unknown'),dict(self.ref,excerpt='forged')]:
            code,_=view.mutate_v04_elastic_play_view(self.root,dict(action='curate_personal_project',op='add_work_version',
                project_id='small-book',work_version=ref,expected_revision=self.read()['revision']),actor_side='subject',project_source_resolver=self.source)
            self.assertNotEqual(code,200)
        self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(),before)
        self.add()
        payload=dict(action='curate_personal_project',op='withdraw_page',project_id='small-book',entry_index=0,expected_revision=0)
        self.assertEqual(view.mutate_v04_elastic_play_view(self.root,payload,actor_side='subject')[0],409)
        self.assertEqual(view.mutate_v04_elastic_play_view(self.root,payload,actor_side='partner')[0],403)

    def test_no_resolver_and_plain_pages_still_work(self):
        self.add();self.share()
        projected=engine.project_v04_elastic_play(self.root)
        self.assertFalse(projected['personal_projects'][0]['entries'][0]['source_available'])
        data=self.act(op='add_field_note',place_id='home',entry_status='visited_noted',note_cn='手写小记')
        eid=data['personal_projects'][0]['entries'][-1]['entry_id']
        self.act(op='share_page',entry_id=eid)
        self.assertEqual(self.read(False)['personal_projects'][0]['entries'][-1]['note_cn'],'手写小记')
        self.act(op='withdraw_page',entry_id=eid,expected_revision=self.read()['revision'])
        self.assertNotIn('手写小记',json.dumps(self.read(False),ensure_ascii=False))

    def test_existing_project_candidate_uses_real_purpose_and_honors_pause(self):
        from components.life.scripts import v09_daily_living_routine as daily
        def candidates(subject=True):
            rows=daily.read_active_prop_affordances_zero_write(self.root,datetime.now().astimezone(),limit=100,
                                                              has_subject_capability=subject)
            return [r for r in rows if r['prop_ref']=='elastic:personal_project']
        before=engine.elastic_play_state_path(self.root).read_bytes()
        self.assertEqual(candidates()[0]['meta']['title_cn'],'手边小册')
        self.assertEqual(candidates(False),[])
        self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(),before)
        self.act(op='pause_not_feeling_it')
        self.assertEqual(candidates(),[])
        self.act(op='resume')
        self.assertEqual(len(candidates()),1)

    def test_plan_changes_preserve_pages_and_pause_clear_without_new_project(self):
        self.add()
        data=self.act(op='pause_not_feeling_it')
        pages=data['personal_projects'][0]['entries']
        data=self.act(op='update_plan',purpose_cn='只留下喜欢的两页',next_step_cn='看看第二版的开头',
                      expected_revision=data['revision'],operation_key='change-plan')
        project=data['personal_projects'][0]
        self.assertEqual(project['entries'],pages)
        self.assertEqual(project['status'],'resting_not_feeling_it')
        self.assertTrue(project['reminder_suppressed'])
        self.assertEqual(project['purpose_cn'],'只留下喜欢的两页')
        data=self.act(op='update_plan',next_step_cn='',expected_revision=data['revision'])
        self.assertEqual(data['personal_projects'][0]['next_step_cn'],'')
        self.assertEqual(len(data['personal_projects']),1)
        self.assertEqual(data['personal_projects'][0]['entries'],pages)


if __name__ == '__main__': unittest.main()

import tempfile
import unittest
from pathlib import Path
from components.world.scripts import v08_general_object_use as use
from components.world.scripts import v08_universal_matter as matter
from components.world.scripts import v08_object_resources as resources

START='2026-12-08T13:00:00+08:00'
AFTER='2026-12-08T13:11:00+08:00'


def profile():
    return {'capabilities':[{'kind':'device','capability_id':'power','modes':['停用','低档','高档'],
        'allowed_actors':['subject','partner'],'resource_initial':3,'resource_cost':1,
        'resource_key':'单位','resource_capacity':3,'mode_costs':{'停用':0,'低档':1,'高档':3},
        'stop_modes':['停用'],'cooldown_minutes':10,'mode_timeouts':{'低档':{'minutes':20,'next_mode':'停用'}}}]}


class ObjectModeControlsTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        matter.compose_open_act(self.root,{'intent_cn':'加入测试设备','steps':[{'op':'INTRODUCE_ITEM','object_id':'device','label_cn':'设备','item_kind':'everyday','target_parent_id':'home_staging_corner','use_profile':profile()}]},now_iso=START)
    def tearDown(self):self.tmp.cleanup()
    def mode(self,mode,now=START):
        return matter.partner_use_shared_object(self.root,{'object_id':'device','capability_id':'power','mode':mode},now_iso=now)
    def row(self,now=START):
        obj=next(o for o in matter.read_matter_space_view(self.root,actor_side='partner',now_iso=now)['objects'] if o['object_id']=='device')
        return obj['use_state']['by_capability']['power']

    def test_empty_and_cooling_device_can_stop_without_resetting_cooldown(self):
        high=self.mode('高档');self.assertEqual(high['resource_left'],0)
        stopped=self.mode('停用');self.assertEqual(stopped['resource_cost_applied'],0)
        self.assertEqual(stopped['cooldown_until_iso'],high['cooldown_until_iso'])
        with self.assertRaises(matter.V08MatterError) as e:self.mode('低档')
        self.assertEqual(e.exception.reason_code,'COOLDOWN_ACTIVE')
        with self.assertRaises(matter.V08MatterError) as e:self.mode('低档',AFTER)
        self.assertEqual(e.exception.reason_code,'RESOURCE_EXHAUSTED')

    def test_reselect_does_not_charge_or_extend_timer_and_low_cost_applies(self):
        first=self.mode('低档');self.assertEqual(first['resource_left'],2)
        before=self.row()
        again=self.mode('低档','2026-12-08T13:05:00+08:00')
        self.assertTrue(again['unchanged'])
        after=self.row();self.assertEqual(before,after)
        self.mode('停用')
        self.mode('低档',AFTER);self.assertEqual(self.row(AFTER)['resource_left'],1)
        cap=use.normalize_use_profile(profile())['capabilities'][0]
        target={'object_id':'target','parent_id':'desk','use_profile':{'capabilities':[cap]},'use_state':{'by_capability':{'power':{'current_mode':'低档','resource_left':1}}}}
        source={'object_id':'source','parent_id':'desk','use_profile':{'capabilities':[cap]},'use_state':{'by_capability':{'power':{'current_mode':'停用','resource_left':3}}}}
        rows=resources.discover_transfers({'target':target,'source':source},'subject')
        row=next(r for r in rows if r['object_id']=='target')
        self.assertEqual(row['open_act_payload']['steps'][0]['amount'],2)

    def test_stop_is_explicit_safe_and_can_exit_failed_prerequisite(self):
        for patch in [{'mode_costs':{'bad':1}},{'mode_costs':{'低档':True}}, {'stop_modes':['高档']},
                      {'stop_modes':['低档']}, {'stop_modes':['停用'],'mode_light':{'停用':'bright'}}]:
            p=profile();p['capabilities'][0].update(patch)
            with self.assertRaises(use.GeneralUseValidationError):use.normalize_use_profile(p)
        p=profile();p['capabilities'].append({'kind':'device','capability_id':'gate','modes':['closed','open']})
        p['capabilities'][0]['requires_modes']=[{'capability_id':'gate','modes':['open']}]
        p=use.normalize_use_profile(p)
        obj={'object_id':'sample','use_profile':p,'use_state':use.initial_use_state(p)}
        obj['use_state']['by_capability']['power']['current_mode']='高档'
        obj['use_state']['by_capability']['power']['resource_left']=0
        r=use.apply_use_object(obj,{'capability_id':'power','mode':'停用'},actor_side='subject',now_dt=use._parse_iso(START),now_text=START)
        self.assertEqual(r['current_mode'],'停用')

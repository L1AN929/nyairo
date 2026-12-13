"""Native Windows fixture regression; the business action is never replayed."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from tests.test_v08_universal_matter_engine import engine, T0


@unittest.skipUnless(os.name == 'nt', 'Windows file-sharing semantics')
class MatterNativeReadOverlap(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        engine.compose_open_act(self.root,dict(intent_cn='放入点心',steps=[dict(op='INTRODUCE_ITEM',
            object_id='food',label_cn='点心',item_kind='prepared_food',cook_state='cooked',portions=3,target_parent_id='dining_table')]),now_iso=T0)
        self.body=dict(intent_cn='吃一份',operation_key='eat-once',steps=[dict(op='CONSUME_PORTION',object_id='food',portions=1)])

    def test_short_lived_reader_then_single_business_execution(self):
        handle=engine.state_path(self.root).open('rb')
        self.addCleanup(handle.close)
        # Negative control: ordinary replace really fails while this reader is held.
        candidate=self.root/'control.tmp';candidate.write_bytes(b'unchanged test')
        with self.assertRaises(PermissionError):os.replace(candidate,engine.state_path(self.root))
        timer=threading.Timer(.08,handle.close);timer.start();self.addCleanup(timer.join)
        with patch.object(engine,'_apply_primitive',wraps=engine._apply_primitive) as primitive:
            engine.compose_open_act(self.root,self.body,now_iso=T0)
            self.assertEqual(primitive.call_count,1)
        timer.join()
        self.assertTrue(engine.compose_open_act(self.root,self.body,now_iso=T0)['already_applied'])
        state=engine._read_state_zero_write(self.root)
        self.assertEqual(state['matter_objects']['food']['portions_left'],2)
        self.assertEqual(list(engine.state_path(self.root).parent.glob('.v08_matter_*.tmp')),[])

    def test_persistent_reader_is_bounded_and_keeps_old_state(self):
        before=engine.state_path(self.root).read_bytes()
        started=time.monotonic()
        with engine.state_path(self.root).open('rb'):
            with self.assertRaises(PermissionError):engine.compose_open_act(self.root,self.body,now_iso=T0)
        self.assertLess(time.monotonic()-started,1.5)
        self.assertEqual(engine.state_path(self.root).read_bytes(),before)
        self.assertEqual(list(engine.state_path(self.root).parent.glob('.v08_matter_*.tmp')),[])


if __name__=='__main__':unittest.main()

import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(Path(__file__).parent))
from server import create_server, _provenance_binding
from trial_sandbox import explain_matter_provenance_for_builder
from model import WorldError
from provenance_fixture import prepare, command, matter


class ProvenanceOwnerTest(unittest.TestCase):
    def test_real_move_then_observe_and_snapshot_stays_zero_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prepare(root)
            state = matter.state_path(root)
            before = (state.read_bytes(), state.stat().st_mtime_ns)
            r = explain_matter_provenance_for_builder(root, "empty-cup")
            self.assertEqual(r["builder_provenance"]["parent_zone_id"], "kitchen_counter")
            self.assertEqual(r["character_surface_view"]["parent_id"], "home_staging_corner")
            self.assertTrue(r["builder_provenance"]["impression_stale"])
            self.assertEqual((state.read_bytes(), state.stat().st_mtime_ns), before)
            command(root, "observe")
            r = explain_matter_provenance_for_builder(root, "empty-cup")
            self.assertEqual(r["character_surface_view"]["parent_id"], "kitchen_counter")
            self.assertFalse(r["builder_provenance"]["impression_stale"])

    def test_current_state_does_not_use_old_snapshot_and_hidden_is_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); prepare(root)
            path = matter.state_path(root)
            doc = json.loads(path.read_text(encoding="utf-8"))
            obj = doc["matter_objects"]["empty-cup"]
            obj.update(thermal="warm", moisture="wet", inscribed_text_cn="新的真实字迹", paper_like=True)
            obj["subject_last_seen_snapshot"].update(thermal="cold", moisture="dry", inscribed_text_cn="旧字迹")
            path.write_text(json.dumps(doc), encoding="utf-8")
            r = explain_matter_provenance_for_builder(root, "empty-cup")
            self.assertEqual(r["builder_provenance"]["moisture"], "wet")
            self.assertEqual(r["builder_provenance"]["inscribed_text_cn"], "新的真实字迹")
            self.assertEqual(r["character_surface_view"]["moisture"], "dry")
            # Actual existence survives an absent character impression.
            obj["subject_last_seen_parent"] = ""
            obj["subject_last_seen_snapshot"] = None
            path.write_text(json.dumps(doc), encoding="utf-8")
            r = explain_matter_provenance_for_builder(root, "empty-cup")
            self.assertIsNone(r["character_surface_view"])
            obj["discarded"] = True
            path.write_text(json.dumps(doc), encoding="utf-8")
            with self.assertRaises(WorldError) as error:
                explain_matter_provenance_for_builder(root, "empty-cup")
            self.assertEqual(error.exception.code, "OBJECT_INACTIVE")

    def test_corrupt_missing_and_unregistered_do_not_become_default_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for raw in (None, "not json", "{}"):
                if raw is not None:
                    matter.state_path(root).parent.mkdir(exist_ok=True)
                    matter.state_path(root).write_text(raw, encoding="utf-8")
                with self.assertRaises(WorldError) as error:
                    explain_matter_provenance_for_builder(root, "mug")
                self.assertEqual(error.exception.code, "SOURCE_UNAVAILABLE")
            self.assertEqual(matter.state_path(root).read_text(), "{}")


class ProvenanceBindingTest(unittest.TestCase):
    def test_live_http_explicit_binding_and_world_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "day"; prepare(root)
            clean_env = patch.dict(os.environ, {"HERMES_HOME": str(Path(tmp) / "profile"), "NYAIRO_EDITOR_ALLOWED_ROOTS": str(Path(tmp))})
            clean_env.start(); self.addCleanup(clean_env.stop)
            server = create_server(Path(tmp) / "editor", instance_root=root)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            def post(body):
                request = Request(origin + "/api/nyairo/provenance", json.dumps(body).encode(), {"Content-Type":"application/json", "X-Nyairo-Editor":"1"})
                try:
                    with urlopen(request) as response:
                        return response.status, json.loads(response.read())
                except HTTPError as error:
                    with error:
                        return error.code, json.loads(error.read())
            try:
                with urlopen(origin + "/api/bootstrap") as response:
                    boot = json.loads(response.read())
                self.assertEqual(boot["provenance_binding"], {"available": True, "world_id": "sunlit-cafe"})
                status, r = post({"bound_instance": True, "world_id": "sunlit-cafe", "object_id": "empty-cup", "instance_root": "/untrusted/override"})
                self.assertEqual(status, 200); self.assertTrue(r["zero_write"])
                status, r = post({"bound_instance": True, "world_id": "other-world", "object_id": "empty-cup"})
                self.assertEqual((status, r["code"]), (409, "WORLD_MISMATCH"))
                server.instance_root = None
                status, r = post({"bound_instance": True, "world_id": "sunlit-cafe", "object_id": "empty-cup"})
                self.assertEqual((status, r["code"]), (409, "INSTANCE_UNBOUND"))
            finally:
                server.shutdown(); server.server_close(); thread.join()

    def test_beacon_requires_explicit_root_and_matching_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); pkg = root / "package"
            active = {"package_dir": str(pkg), "package": {"meta": {"id": "world-a"}}}
            class Server:
                data_dir = root
                instance_root = None
            for doc, expected in (({"active_world_dir": str(pkg)},False), ({"active_world_dir":str(pkg),"instance_root":str(root / "day")},True), ({"active_world_dir":str(root / "other"),"instance_root":str(root / "day")},False)):
                (root / "active_world_beacon.json").write_text(json.dumps(doc),encoding="utf-8")
                with patch("server._resolve_active_world", return_value=active):
                    self.assertEqual(_provenance_binding(Server()) is not None, expected)

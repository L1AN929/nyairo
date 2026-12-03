"""Regression for the world owner locks made portable to native Windows.

The world engine used POSIX ``flock`` only.  The same files now fall back to a
one-byte ``msvcrt.locking`` lease on Windows.  These tests pin the observable
contract — single writer, released on exit, and a real persisted move — and run
on every platform.

Run with: python -X utf8 -m unittest discover -s tests -p test_windows_world_locks.py
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "components" / "world" / "scripts"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from chiyo_bundle import world_journey, world_runner  # noqa: E402

_ENV_KEYS = (
    "CHIYO_WORLD_HOME",
    "CHIYO_WORLD_LIVING_SKELETON_ENABLED",
    "CHIYO_WORLD_TRAVEL_TIME_ENABLED",
)


class WorldLockTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "world-home"

    def test_run_lease_is_single_writer_and_releases(self):
        with world_runner.run_lease(self.home) as lease_path:
            self.assertTrue(Path(lease_path).is_file())
            self.assertEqual(world_runner.probe_lease(self.home), world_runner.LIVENESS_HELD)
            with self.assertRaises(world_runner.RunnerError):
                with world_runner.run_lease(self.home):
                    pass
        self.assertEqual(world_runner.probe_lease(self.home), world_runner.LIVENESS_FREE)
        with world_runner.run_lease(self.home):
            pass

    def test_journey_lock_acquires_and_reenters_after_release(self):
        with world_journey.journey_lock(self.home):
            pass
        # A second acquisition after release must not deadlock on either backend.
        with world_journey.journey_lock(self.home):
            pass

    def test_immediate_move_persists_in_world_state(self):
        from chiyo_bundle import world_move_tool, world_read_service

        world_read_service.initialize(self.home)
        env = {
            "CHIYO_WORLD_HOME": str(self.home),
            "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "true",
            "CHIYO_WORLD_TRAVEL_TIME_ENABLED": "false",
        }
        saved = {key: os.environ.get(key) for key in _ENV_KEYS}
        os.environ.update(env)
        self.addCleanup(self._restore_env, saved)
        try:
            raw = world_move_tool.move_handler(
                {"location": "convenience_store"}, hermes_home=self.home, environment=env
            )
            result = json.loads(raw) if isinstance(raw, str) else raw
            self.assertTrue(result.get("ok"), result)
            wls, _wtd = world_move_tool._world_modules()
            state = wls.read_move_state(hermes_home=self.home, environment=env)
            self.assertEqual(state["world_location_id"], "convenience_store")
        finally:
            self._restore_env(saved)

    @staticmethod
    def _restore_env(saved):
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


if __name__ == "__main__":
    unittest.main()

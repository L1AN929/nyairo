"""Long instance paths use private runtime sockets through the normal owner entry points."""
from __future__ import annotations

import os
import socket
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from components.phone import demo, service
from scripts import nyairo_day


@unittest.skipUnless(os.name == "posix", "requires Unix sockets and peer credentials")
class LongSocketPathsTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="nya-socket-", dir="/tmp")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / ("nested-instance-" * 10)
        self.runtime_dirs = set()
        self.addCleanup(self.cleanup_runtime_dirs)

    def cleanup_runtime_dirs(self):
        for directory in self.runtime_dirs:
            for path in directory.iterdir():
                if stat.S_ISSOCK(path.lstat().st_mode):
                    path.unlink()
            directory.rmdir()

    def remember(self, path):
        self.runtime_dirs.add(path.parent)
        return path

    def test_normal_prepare_and_owner_start_use_long_instance(self):
        report = demo.prepare_demo(self.root)
        prepared = self.remember(Path(report["supply_socket"]))
        self.assertTrue(report["ok"])
        self.assertLessEqual(len(os.fsencode(prepared)), 103)
        instance = service.load_instance(self.root)
        world_path = self.remember(Path(instance["world_body_socket"]))
        self.assertLessEqual(len(os.fsencode(world_path)), 103)
        for name in ("serve-1700000000-999997", "serve-1700000001-999997"):
            child = demo._supply_child(self.root, writer_instance="long-path-test", generation=name)
            self.remember(child.socket_path)
            child.start()
            try:
                self.assertTrue(child.wait_ready(child.socket_path, timeout=20))
                self.assertTrue(service.supply_ready(child.socket_path))
            finally:
                child.stop()
        world = demo._world_child(self.root, instance)
        world.start()
        try:
            self.assertEqual(world.socket_path, world_path)
            self.assertTrue(world.wait_ready(world.socket_path, timeout=20, probe="gateway"))
            # The authoritative writer lease stays in the data root.
            self.assertTrue((Path(instance["world_home"]) / "run").is_dir())
        finally:
            world.stop()

    def test_paths_are_stable_private_isolated_and_recreated(self):
        generation = "serve-1700000000-999999"
        first = self.remember(demo.supply_socket_for(self.root, generation))
        self.assertEqual(first, demo.supply_socket_for(self.root / ".", generation))
        second = self.remember(demo.supply_socket_for(self.root.with_name("other-" + self.root.name), generation))
        self.assertNotEqual(first, second)
        self.assertNotEqual(first, demo.supply_socket_for(self.root, "serve-1700000001-999999"))
        self.assertLessEqual(len(os.fsencode(demo.supply_socket_for(self.root, "a" * 64))), 103)
        for directory in (first.parent, first.parent.parent):
            self.assertEqual(directory.stat().st_uid, os.geteuid())
            self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        first.parent.rmdir()
        self.assertEqual(first, demo.supply_socket_for(self.root, generation))
        short_root = Path(self.temporary.name)
        self.assertEqual(demo.supply_socket_for(short_root, generation), short_root / "run" / ("supply-" + generation + ".sock"))

    def test_unsafe_directories_are_refused(self):
        directory = Path(self.temporary.name) / "unsafe"
        directory.mkdir(mode=0o755)
        with self.assertRaisesRegex(demo.PhoneDemoError, "SOCKET_DIRECTORY_UNSAFE"):
            demo._private_socket_directory(directory, create=True)
        link = Path(self.temporary.name) / "link"
        link.symlink_to(directory, target_is_directory=True)
        with self.assertRaisesRegex(demo.PhoneDemoError, "SOCKET_DIRECTORY_UNSAFE"):
            demo._private_socket_directory(link, create=True)

    def test_cleanup_reaches_short_directory_and_preserves_listener(self):
        stale = self.remember(demo.supply_socket_for(self.root, "serve-1700000000-999999"))
        live = demo.supply_socket_for(self.root, "serve-1700000001-999998")
        regular = demo.supply_socket_for(self.root, "serve-1700000002-999997")
        regular.write_text("preserve", encoding="utf-8")
        self.addCleanup(regular.unlink)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as dead:
            dead.bind(str(stale))
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(live))
            listener.listen(1)
            self.assertEqual(nyairo_day._cleanup_stale_supply_sockets(self.root), [stale.name])
            self.assertTrue(live.exists())
            self.assertTrue(regular.exists())


if __name__ == "__main__":
    unittest.main()

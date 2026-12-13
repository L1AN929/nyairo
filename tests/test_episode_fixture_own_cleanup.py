#!/usr/bin/env python3
"""``EpisodeFixture`` 只清理自己：真起一个 World，然后正常退出 / 抛异常。

这一条只证明夹具的**清理契约**，不重复连续 episode 的业务断言：

* 每次运行用一个调用方自建的临时父目录，里面放一个**同级哨兵**；
* 夹具在父目录下建自己的根，并在根里真起 World/Supply 子服务；
* 正常结束和 body 抛异常两条路径都走同一个 ``_close``：先停自己启动的子服务，
  再删自己的精确临时根；
* 清理后根不存在、World/Supply 线程已停、socket 已消失，而哨兵（代表共享父目录里
  别人的、旧的目录）仍在。

不扫描、不枚举、不删除共享父目录；不碰真实档案、产品模型或网络。原生 Windows 上
``posix_only`` 会跳过。
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "world" / "scripts"),
              str(ROOT / "components" / "world" / "service"),
              str(ROOT / "components" / "world" / "service" / "bridge"),
              str(ROOT / "components" / "supply"), str(ROOT / "tests")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from test_one_day_life import posix_only  # noqa: E402
from test_world_daily_life_continuous import EpisodeFixture  # noqa: E402

SENTINEL = "keep this sibling\n"


@posix_only
class EpisodeFixtureOwnCleanupTest(EpisodeFixture):
    """One real fixture run, one own parent with a sibling, two exit shapes."""

    def setUp(self) -> None:
        # The parent is created by this test, so removing it at the very end is still
        # "our own exact object"; the fixture itself never touches it.
        self._own_parent = Path(tempfile.mkdtemp(prefix="nyairo-ec-"))
        self._sentinel = self._own_parent / "sibling-sentinel.txt"
        self._sentinel.write_text(SENTINEL, encoding="utf-8")
        # Registered before the fixture's cleanup, so it runs *after* ``_close`` (LIFO).
        self.addCleanup(self._remove_own_parent)
        self.fixture_parent = self._own_parent
        super().setUp()

    def _remove_own_parent(self) -> None:
        if self._own_parent.is_symlink():
            self._own_parent.unlink()
        else:
            shutil.rmtree(self._own_parent, ignore_errors=True)

    def _assert_only_own_root_went_away(self) -> None:
        root = self._fixture_root
        self.assertIsNotNone(root)
        # Own root gone ...
        self.assertFalse(root.exists(), "the drill's own temp root must not remain: %s" % root)
        # ... sibling (an old/foreign directory in the shared parent) untouched.
        self.assertTrue(self._sentinel.exists(), "a sibling of the root must survive")
        self.assertEqual(self._sentinel.read_text(encoding="utf-8"), SENTINEL)
        self.assertTrue(self._own_parent.is_dir())
        # The World service really stopped: loop thread ended and its sockets are gone.
        self.assertFalse(self.gateway._thread.is_alive(), "World serve loop still running")
        self.assertFalse(Path(self.gateway.socket_path).exists(),
                         "World admin socket still on disk")
        self.assertFalse(Path(self.gateway.service.gateway_socket_path).exists(),
                         "World gateway socket still on disk")
        # The real Supply owner stopped too.
        self.assertFalse(self.base.services._thread.is_alive(),
                         "Supply socket loop still running")
        self.assertTrue(self.base.services._closed)

    def _running_under_own_parent(self) -> None:
        root = self._fixture_root
        self.assertTrue(root.is_dir())
        self.assertTrue(str(root).startswith(str(self._own_parent) + os.sep),
                        "%s is not under %s" % (root, self._own_parent))
        self.assertTrue(self.gateway._thread.is_alive(), "the World must really be running")
        self.assertTrue(Path(self.gateway.socket_path).exists(),
                        "the World gateway socket must exist before cleanup")

    def test_normal_exit_leaves_no_home_but_keeps_the_sibling(self):
        self._running_under_own_parent()
        self._close()
        self._assert_only_own_root_went_away()

    def test_an_exception_still_stops_services_then_removes_only_its_root(self):
        self._running_under_own_parent()
        with self.assertRaises(RuntimeError):
            try:
                raise RuntimeError("simulated failure inside the drill body")
            finally:
                # unittest calls the same cleanup after an uncaught exception; invoking it
                # from the propagating path is the controllable proof of that order.
                self._close()
        self._assert_only_own_root_went_away()

    def test_the_existing_explicit_retention_hand_off_keeps_the_root(self):
        # ``NeighborhoodFixture.close`` already keeps its directories by clearing the
        # tracked list; that debug-evidence option must still work after this change.
        self.base._temp_dirs.clear()
        self._close()
        self.assertTrue(self._fixture_root.is_dir(),
                        "an explicitly handed-off root must be kept for inspection")
        self.assertTrue(self._sentinel.exists())
        # Retention is about the directory, never about leaving services running.
        self.assertFalse(self.gateway._thread.is_alive(), "World serve loop still running")
        self.assertFalse(self.base.services._thread.is_alive(),
                         "Supply socket loop still running")


if __name__ == "__main__":
    unittest.main()

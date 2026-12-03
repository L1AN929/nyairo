#!/usr/bin/env python3
"""Windows 回环监听的独占绑定：真实 ``PhoneHTTPServer`` 的短冒烟。

Windows 的 ``SO_REUSEADDR`` 允许后绑定的 socket 抢占正在监听的同端口；手机/Day 入口
在 Windows 上必须改用 ``SO_EXCLUSIVEADDRUSE``，让第二个活着的 listener 在 bind 时失败。
覆盖：socket 选项确实独占、正常 HTTP 200、第二个普通监听者被拒、清理后同端口可重启。
只用本测试自己的临时根和临时端口。
"""
from __future__ import annotations

import errno
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402


def _make_service(root: Path) -> phone_service.PhoneService:
    return phone_service.PhoneService({
        "root": str(root), "subject": "chiyo",
        "world_home": str(root / "world"),
        "supply_socket": str(root / "run" / "supply.sock"),
        "private_items_artifact_id": "artifact:private-items",
        "artifact_grant_id": "grant:1", "workspace_id": "workspace:1",
    })


@unittest.skipUnless(os.name == "nt", "Windows SO_REUSEADDR/SO_EXCLUSIVEADDRUSE semantics")
class LoopbackExclusiveBindTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="nyairo-loopback-bind-"))
        self.server = None
        self.thread = None

    def tearDown(self) -> None:
        self._stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _start(self, port: int = 0) -> int:
        self.server = phone_server.PhoneHTTPServer(
            ("127.0.0.1", port), service=_make_service(self.tmp),
            csrf_token="t" * 32, reuse_address=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return int(self.server.server_address[1])

    def _stop(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            if self.thread is not None:
                self.thread.join(timeout=5)
            self.server = None
            self.thread = None

    def _get_state(self, port: int) -> tuple[int, dict]:
        with urllib.request.urlopen(
                "http://127.0.0.1:%d/api/phone/state" % port, timeout=10) as answer:
            return answer.status, json.loads(answer.read().decode("utf-8"))

    def test_socket_is_bound_exclusive(self):
        self._start()
        self.assertEqual(
            self.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE), 1)

    def test_explicit_lan_loopback_keeps_reuse_options(self):
        self.server = phone_server.create_server(
            _make_service(self.tmp), csrf_token="t" * 32, port=0,
            reuse_address=True, allow_lan=True, lan_bind_host="127.0.0.1")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.assertIs(self.server.allow_reuse_address, True)
        self.assertEqual(self.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR), 1)
        self.assertEqual(
            self.server.socket.getsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE), 0)

    def test_second_listener_is_refused(self):
        port = self._start()
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.addCleanup(probe.close)
        with self.assertRaises(OSError) as caught:
            probe.bind(("127.0.0.1", port))
        self.assertEqual(getattr(caught.exception, "winerror", None), 10048)
        self.assertIn(caught.exception.errno, (errno.EADDRINUSE, 10048))

    def test_serves_http_200(self):
        port = self._start()
        status, payload = self._get_state(port)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])

    def test_restart_same_port_after_clean_close(self):
        port = self._start()
        status, _ = self._get_state(port)
        self.assertEqual(status, 200)
        self._stop()
        self.assertEqual(self._start(port=port), port)
        status, payload = self._get_state(port)
        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])


if __name__ == "__main__":
    unittest.main()

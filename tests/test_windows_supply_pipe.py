"""Native-Windows Life Supply owner regression (fencing + named pipe).

The POSIX owner holds three ``flock`` writer fences and serves one ``AF_UNIX``
socket with ``SO_PEERCRED``.  Native Windows has no ``fcntl``/``AF_UNIX``/
``SO_PEERCRED``, so the ported owner uses ``msvcrt.locking`` and the verified
same-user named pipe.

These tests pin the contract on real Windows:

* the fence admits exactly one writer and its JSON state stays readable while the
  writer holds the lock;
* the real ``LifeSupplyService`` answers ``health`` over the pipe, and a request
  that tries to name its own identity is refused (the body is never trusted);
* a request over the wire bound is refused explicitly;
* a clean stop releases the pipe name and both fences, so the same owner can
  start again on the same path with the next epoch.

Run with: python -X utf8 -m unittest tests.test_windows_supply_pipe
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (ROOT, ROOT / "components",
               ROOT / "components" / "supply",
               ROOT / "components" / "world" / "service"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

WINDOWS_ONLY = unittest.skipUnless(os.name == "nt", "native Windows owner transport")

from lifesupply.fencing import FenceHeld, WriterFence  # noqa: E402
from lifesupply.service.life_supply import (  # noqa: E402
    LifeSupplyService,
    answer_wire_request,
)
from lifesupply.service.switches import FeatureSwitches  # noqa: E402
from lifesupply.service.win_pipe_server import LifeSupplyPipeServer  # noqa: E402
from lifesupply.win_transport import local_owner_uid, transport  # noqa: E402


def _cleanup_temporary_directory(directory: tempfile.TemporaryDirectory,
                                 timeout: float = 15.0) -> None:
    """Remove the fixture dir after a hard-stopped child, waiting out Windows teardown.

    ``Popen.terminate()`` is ``TerminateProcess`` on Windows: the kernel releases the child's
    writer lock at exit (the next generation takes epoch 2), but the *open handles* behind that
    lock can linger for a moment after ``wait()`` returns, so an immediate
    ``TemporaryDirectory.cleanup`` raises ``WinError 32``.  Poll until the OS finishes releasing
    them; re-raise (never swallow) if it never does.
    """

    deadline = time.monotonic() + timeout
    while True:
        try:
            directory.cleanup()
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


@WINDOWS_ONLY
class WriterFenceWindowsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "fences"

    def test_one_writer_and_readable_state(self) -> None:
        first = WriterFence("Governance", self.root, instance_id="first")
        try:
            self.assertEqual(first.epoch, 1)
            self.assertEqual(first.status()["state"], "HELD")
            # The lock is a mandatory byte-range lock on Windows; this read proves the
            # fence state is not covered by it.
            first.assert_current()
            with self.assertRaises(FenceHeld):
                WriterFence("Governance", self.root, instance_id="second")
        finally:
            first.release()
        second = WriterFence("Governance", self.root, instance_id="second")
        try:
            self.assertEqual(second.epoch, 2)
            second.assert_current()
        finally:
            second.release()


@WINDOWS_ONLY
class SupplyPipeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "run" / "supply-test.sock"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.uid = local_owner_uid()
        self.service = LifeSupplyService(
            self.root / "data",
            operator_uids={self.uid}, service_uids={self.uid},
            switches=FeatureSwitches.all_on(), writer_instance="supply-test",
            require_non_root_identity=False)
        self.assertIsNone(self.service.startup_error)
        self.server = LifeSupplyPipeServer(str(self.path), self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self) -> None:
        self.server.server_close()
        self.thread.join(timeout=10.0)
        if self.thread.is_alive():
            raise AssertionError("supply accept thread did not stop")
        self.service.close()

    def _wait_health(self) -> bytes:
        pipe = transport()
        deadline = time.monotonic() + 15.0
        last: BaseException | None = None
        while time.monotonic() < deadline:
            try:
                return pipe.call(self.path, b'{"op":"health"}\n', timeout=2.0)
            except OSError as exc:  # not bound yet
                last = exc
                time.sleep(0.05)
        raise AssertionError("supply health never answered: %r" % (last,))

    def test_health_over_pipe(self) -> None:
        import json

        answer = json.loads(self._wait_health().decode("utf-8"))
        self.assertEqual(answer["status"], "OK")
        self.assertEqual(answer["service_state"], "READY")
        self.assertEqual(answer["writers"]["Governance"]["state"], "HELD")

    def test_body_identity_is_refused(self) -> None:
        import json

        self._wait_health()
        answer = json.loads(transport().call(
            self.path,
            json.dumps({"op": "health", "actor_uid": self.uid}).encode() + b"\n",
            timeout=2.0).decode("utf-8"))
        self.assertEqual(answer["status"], "DENY")
        self.assertEqual(answer["reason"], "IDENTITY_FIELD_IN_REQUEST")

    def test_wire_limits_are_enforced(self) -> None:
        """Same payload/malformed contract the POSIX handler uses, shared verbatim."""

        oversized = (b'{"op":"health","padding":"' + b"x" * 2048 + b'"}')
        answer = answer_wire_request(self.service, oversized, peer_uid=self.uid,
                                     max_payload_bytes=1024)
        self.assertEqual(answer["status"], "DENY")
        self.assertEqual(answer["reason"], "PAYLOAD_TOO_LARGE")

        answer = answer_wire_request(self.service, b"not json\n", peer_uid=self.uid,
                                     max_payload_bytes=1024)
        self.assertEqual(answer["status"], "DENY")
        self.assertEqual(answer["reason"], "MALFORMED_REQUEST")

    def test_clean_stop_releases_pipe_and_fences(self) -> None:
        import json

        self.assertEqual(json.loads(self._wait_health().decode("utf-8"))["status"], "OK")
        self._stop()
        pipe = transport()
        handle = pipe.bind_first_instance(self.path)
        pipe.close_instance(handle, disconnect=False)
        # Fences are released: a fresh owner takes the next epoch on the same directory.
        again = LifeSupplyService(
            self.root / "data",
            operator_uids={self.uid}, service_uids={self.uid},
            switches=FeatureSwitches.all_on(), writer_instance="supply-test-2",
            require_non_root_identity=False)
        try:
            self.assertIsNone(again.startup_error)
            self.assertEqual(again.fences["Governance"].epoch, 2)
        finally:
            again.close()


@WINDOWS_ONLY
class OwnerSupplyProcessTests(unittest.TestCase):
    """The real ``scripts/phone.py owner-supply`` child, as ``demo`` starts it."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(_cleanup_temporary_directory, self.temp)
        self.root = Path(self.temp.name)
        self.log = self.root / "supply.log"

    def _start(self, path: Path) -> subprocess.Popen:
        log = self.log.open("ab")
        self.addCleanup(log.close)
        return subprocess.Popen(
            [sys.executable, str(ROOT / "scripts" / "phone.py"), "owner-supply",
             "--data-root", str(self.root / "data"), "--socket", str(path),
             "--writer-instance", "process-test"],
            cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONUNBUFFERED": "1"})

    def _wait_health(self, path: Path, timeout: float = 30.0) -> dict:
        import json

        pipe = transport()
        deadline = time.monotonic() + timeout
        last: BaseException | None = None
        while time.monotonic() < deadline:
            try:
                return json.loads(
                    pipe.call(path, b'{"op":"health"}\n', timeout=2.0).decode("utf-8"))
            except OSError as exc:
                last = exc
                time.sleep(0.1)
        raise AssertionError("owner-supply did not answer: %r\n%s"
                             % (last, self.log.read_text("utf-8", "replace")[-2000:]))

    def _stop(self, process: subprocess.Popen) -> None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)

    def test_start_stop_restart_same_root(self) -> None:
        path = self.root / "run" / "supply-p1.sock"
        path.parent.mkdir(parents=True, exist_ok=True)
        first = self._start(path)
        try:
            answer = self._wait_health(path)
            self.assertEqual(answer["status"], "OK")
            self.assertEqual(answer["state"]["state"], "READY")
        finally:
            self._stop(first)
        # The next generation uses a new endpoint but the same canonical db; taking the
        # fences proves the previous process released them.
        second_path = self.root / "run" / "supply-p2.sock"
        second = self._start(second_path)
        try:
            answer = self._wait_health(second_path)
            self.assertEqual(answer["status"], "OK")
            self.assertEqual(answer["writers"]["Governance"]["epoch"], 2)
        finally:
            self._stop(second)


if __name__ == "__main__":
    unittest.main()

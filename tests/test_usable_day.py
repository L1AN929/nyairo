#!/usr/bin/env python3
"""``scripts/usable_day.py`` 的本机入口正负控（离线、零产品调用）。

覆盖的是启动器自己的守卫，不是生活语义：

* 没有本监督记录时，``stop`` 不去停任何进程；
* 记录和实例不匹配、监督进程已不在时，``stop`` 具名拒绝；
* ``window`` 的越界参数在启动前就被拒绝；
* ``view`` 对不存在的实例也不崩，并且明确 ``model_called=false``。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts"), str(ROOT / "components"),
                str(ROOT / "components" / "life" / "scripts")]

import usable_day  # noqa: E402


def run_cli(*argv: str) -> tuple[int, dict]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = usable_day.main(list(argv))
    text = out.getvalue().strip()
    payload = {}
    if text:
        try:
            payload = json.loads(text.splitlines()[-1])
        except ValueError:
            payload = {"raw": text}
    return code, payload


class UsableDayCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="usable-day-")) / "phone"
        self.root.mkdir(parents=True)

    def test_usage_errors(self):
        self.assertEqual(usable_day.main([]), usable_day.EXIT_USAGE)
        self.assertEqual(usable_day.main(["not-a-command"]), usable_day.EXIT_USAGE)

    def test_pid_probe_is_honest(self):
        self.assertTrue(usable_day._pid_alive(os.getpid()))
        self.assertFalse(usable_day._pid_alive(99999999))
        self.assertFalse(usable_day._pid_alive(None))
        self.assertFalse(usable_day._pid_alive("not-a-pid"))

    @unittest.skipUnless(os.name == "nt", "Windows liveness probe")
    def test_pid_probe_never_signals_on_windows(self):
        # ``os.kill(pid, 0)`` maps to CTRL_C_EVENT on Windows and can interrupt
        # the process that is merely probing liveness.
        real_kill = os.kill

        def _forbidden(*_args, **_kwargs):
            raise AssertionError("_pid_alive must not call os.kill on Windows")

        os.kill = _forbidden
        try:
            self.assertTrue(usable_day._pid_alive(os.getpid()))
            self.assertFalse(usable_day._pid_alive(99999999))
            self.assertFalse(usable_day._pid_alive(0))
        finally:
            os.kill = real_kill

    def test_stop_refuses_when_it_has_no_supervised_child(self):
        code, payload = run_cli("stop", "--root", str(self.root))
        self.assertEqual(code, usable_day.EXIT_REFUSED)
        self.assertEqual(payload.get("reason"), "NO_SUPERVISED_WINDOW")
        self.assertFalse(payload.get("ok"))

    def test_stop_refuses_a_record_for_another_root(self):
        from components.phone import living

        living._atomic_write(living.supervisor_path(self.root), {
            "pid": os.getpid(), "root": "/somewhere/else",
            "child": {"pid": os.getpid(), "alive": True}})
        code, payload = run_cli("stop", "--root", str(self.root))
        self.assertEqual(code, usable_day.EXIT_REFUSED)
        self.assertEqual(payload.get("reason"), "SUPERVISOR_RECORD_ROOT_MISMATCH")

    def test_stop_refuses_when_the_supervisor_is_gone(self):
        from components.phone import living

        living._atomic_write(living.supervisor_path(self.root), {
            "pid": 99999999, "root": str(self.root),
            "child": {"pid": 99999998, "alive": True}})
        code, payload = run_cli("stop", "--root", str(self.root))
        self.assertEqual(code, usable_day.EXIT_REFUSED)
        self.assertEqual(payload.get("reason"), "SUPERVISOR_PROCESS_GONE")

    def test_window_refuses_out_of_range_before_starting(self):
        from components.phone import living

        for argv, reason in (
            (("window", "--root", str(self.root), "--duration-seconds", str(living.MAX_WINDOW_SECONDS + 1)), "DURATION_OUT_OF_RANGE"),
            (("window", "--root", str(self.root), "--max-new-requests", str(living.MAX_WINDOW_REQUESTS + 1)), "REQUEST_CAP_OUT_OF_RANGE"),
        ):
            code, payload = run_cli(*argv)
            self.assertEqual(code, usable_day.EXIT_REFUSED)
            self.assertEqual(payload.get("reason"), reason)
            self.assertFalse(payload.get("model_called"))

    def test_view_of_a_missing_instance_is_read_only_and_does_not_crash(self):
        code, payload = run_cli("view", "--root", str(self.root / "missing"))
        self.assertEqual(code, usable_day.EXIT_OK)
        self.assertTrue(payload.get("read_only"))
        self.assertFalse(payload.get("model_called"))
        self.assertEqual(payload.get("services_started"), 0)
        self.assertEqual(payload.get("schema"), "phone.living.v1")

    def test_pause_without_a_nested_life_instance_is_refused(self):
        code, payload = run_cli("pause", "--root", str(self.root))
        self.assertEqual(code, usable_day.EXIT_REFUSED)
        self.assertEqual(payload.get("reason"), "NESTED_LIFE_INSTANCE_MISSING")


class ServeFailureReasonTest(unittest.TestCase):
    """A failed ``serve`` must say *why*, without echoing paths or command lines."""

    def test_safe_reason_codes_keeps_tokens_and_drops_paths(self):
        from components.phone import demo

        codes = demo.safe_reason_codes(
            "CHILD_SERVICE_TIMEOUT:supply:/root/nyairo-day-20261022/logs/supply.log")
        self.assertEqual(codes, ["CHILD_SERVICE_TIMEOUT"])
        codes = demo.safe_reason_codes(
            "CHILD_EXITED:supply:1:WRITE_FENCE_HELD:Governance")
        self.assertEqual(codes, ["CHILD_EXITED", "WRITE_FENCE_HELD"])

    def test_cli_serve_failure_preserves_the_owner_reason(self):
        from unittest import mock

        from components.phone import demo

        root = Path(tempfile.mkdtemp(prefix="usable-day-serve-")) / "phone"
        root.mkdir(parents=True)
        with mock.patch.object(
                demo, "serve_instance",
                side_effect=demo.PhoneDemoError(
                    "CHILD_EXITED:supply:1:WRITE_FENCE_HELD:Governance")):
            code, payload = run_cli("serve", "--root", str(root))
        self.assertEqual(code, usable_day.EXIT_REFUSED)
        self.assertEqual(payload.get("reason_code"), "USABLE_SERVE_FAILED")
        self.assertIn("WRITE_FENCE_HELD", payload.get("serve_reasons") or [])
        self.assertNotIn("/", json.dumps(payload))
        self.assertNotIn("Governance", json.dumps(payload.get("serve_reasons")))


@unittest.skipUnless(sys.platform.startswith("linux"), "proves ownership via /proc")
class PreviousGenerationTest(unittest.TestCase):
    """Only the marker's own, argv-verified children may ever be signalled."""

    def setUp(self) -> None:
        from components.phone import demo

        self.demo = demo
        self.root = Path(tempfile.mkdtemp(prefix="usable-day-reclaim-"))
        (self.root / "run").mkdir(parents=True)
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()

    def _marker(self, **overrides) -> None:
        payload = {"instance": str(self.root), "pid": 99999999,
                   "supply_socket": str(self.root / "run" / "supply-gen.sock"),
                   "children": {}}
        payload.update(overrides)
        (self.root / "run" / "phone.serve.json").write_text(
            json.dumps(payload), encoding="utf-8")

    def _spawn(self, *tail: str) -> subprocess.Popen:
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)", *tail],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(child)
        return child

    def test_reclaims_only_the_recorded_child_after_argv_proof(self):
        socket_path = str(self.root / "run" / "supply-gen.sock")
        child = self._spawn("owner-supply", "--socket", socket_path)
        self._marker(children={"supply": child.pid})
        reclaimed = self.demo._reclaim_previous_generation(
            self.root, {"world_home": str(self.root / "world-home")})
        self.assertEqual([row["child"] for row in reclaimed], ["supply"])
        self.assertIsNotNone(child.poll())

    def test_refuses_an_unverified_child_without_signalling_it(self):
        child = self._spawn("something-else", "--socket", "/tmp/other.sock")
        self._marker(children={"supply": child.pid})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_while_a_previous_serve_is_still_recorded_alive(self):
        child = self._spawn("usable_day.py", "serve", "--root", str(self.root))
        self._marker(pid=child.pid, children={})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_SERVE_STILL_RUNNING", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_child_that_exits_says_why_without_waiting_the_ready_timeout(self):
        log_path = self.root / "logs" / "supply.log"
        child = self.demo.ChildService(
            "supply",
            [sys.executable, "-c",
             "import sys; sys.stderr.write('life-supply startup error: FenceHeld: "
             "WRITE_FENCE_HELD:Governance\\n'); sys.exit(1)"],
            log_path, {})
        started = time.monotonic()
        child.start()
        try:
            with self.assertRaises(self.demo.PhoneDemoError) as caught:
                child.wait_ready(self.root / "run" / "missing.sock",
                                 timeout=60, probe="supply")
        finally:
            child.stop()
        elapsed = time.monotonic() - started
        message = str(caught.exception)
        self.assertIn("CHILD_EXITED", message)
        self.assertIn("WRITE_FENCE_HELD", message)
        self.assertNotIn(str(self.root), message)
        self.assertLess(elapsed, 10.0)


def _win_child_pids(pid: int) -> list[int]:
    """Direct live child pids of *pid* on Windows.

    A venv ``Scripts/python.exe`` is a launcher: the marker records the *launcher* pid, and the
    real lock-holding owner is its direct child in a kill-on-close job.  Following the recorded
    pid to its children is how the orphan test proves the genuine holders survive and then exit,
    without ever scanning by image name or path.
    """
    import ctypes
    from ctypes import wintypes

    class _PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    snapshot = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snapshot or snapshot == ctypes.c_void_p(-1).value:
        return []
    children: list[int] = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                if int(entry.th32ParentProcessID) == int(pid):
                    children.append(int(entry.th32ProcessID))
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    return children


def _win_process_tree(pid: int) -> list[int]:
    """*pid* plus its direct children (a venv launcher and the real owner it fronts)."""

    return sorted({int(pid)} | set(_win_child_pids(int(pid))))


def _wait_all_dead(pids, *, timeout: float) -> bool:
    """Bounded wait until every pid in *pids* is gone; returns whether all are dead."""

    from components.phone import demo

    deadline = time.monotonic() + float(timeout)
    while True:
        alive = [int(pid) for pid in pids
                 if pid and int(pid) > 0 and demo._pid_alive(int(pid))]
        if not alive:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


@unittest.skipUnless(sys.platform.startswith("win"), "native-Windows ownership evidence")
class WindowsPreviousGenerationTest(unittest.TestCase):
    """Native Windows proves custody from argv + owner SID + creation time, not /proc.

    The negative controls assert the *process stays alive*: an unknown or reused pid, or a
    matching role token with a different path, is refused, never signalled.
    """

    def setUp(self) -> None:
        from components.phone import demo

        self.demo = demo
        self.root = Path(tempfile.mkdtemp(prefix="win-reclaim-"))
        (self.root / "run").mkdir(parents=True)
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                child.kill()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass

    def _marker(self, *, started_at: float | None = None, **overrides) -> None:
        stamp = time.gmtime(time.time() if started_at is None else started_at)
        payload = {"instance": str(self.root), "pid": 99999999,
                   "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", stamp),
                   "supply_socket": str(self.root / "run" / "supply-gen.sock"),
                   "children": {}}
        payload.update(overrides)
        (self.root / "run" / "phone.serve.json").write_text(
            json.dumps(payload), encoding="utf-8")

    def _spawn(self, *tail: str) -> subprocess.Popen:
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(120)", *tail],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children.append(child)
        return child

    def test_reclaims_only_the_recorded_child_after_evidence_proof(self):
        socket_path = str(self.root / "run" / "supply-gen.sock")
        child = self._spawn("owner-supply", "--socket", socket_path)
        self._marker(children={"supply": child.pid})  # started_at is *after* the spawn
        reclaimed = self.demo._reclaim_previous_generation(
            self.root, {"world_home": str(self.root / "world-home")})
        self.assertEqual([row["child"] for row in reclaimed], ["supply"])
        self.assertIsNotNone(child.poll())
        self.assertIn("TERMINATE_VERIFIED", reclaimed[0]["how"])

    def test_refuses_an_unverified_child_without_signalling_it(self):
        child = self._spawn("something-else", "--socket", str(self.root / "run" / "x.sock"))
        self._marker(children={"supply": child.pid})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_a_path_mismatch_without_signalling(self):
        # Correct role token, but the owner socket is *not* the one the marker recorded.
        child = self._spawn("owner-supply", "--socket", str(self.root / "run" / "other.sock"))
        self._marker(children={"supply": child.pid})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_a_reused_pid_by_creation_time(self):
        # Matching argv, but the process was created *after* the recorded generation: a reused
        # pid.  The creation-time guard must reject it and leave it running.
        socket_path = str(self.root / "run" / "supply-gen.sock")
        child = self._spawn("owner-supply", "--socket", socket_path)
        self._marker(started_at=time.time() - 3600.0, children={"supply": child.pid})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_a_live_but_unreadable_child(self):
        # A pid the OS will not let us open (access denied / another user / protected) is
        # "alive but unverifiable", never "gone": refuse by name and leave it running.
        from unittest import mock

        from components.phone import win_process

        socket_path = str(self.root / "run" / "supply-gen.sock")
        child = self._spawn("owner-supply", "--socket", socket_path)
        self._marker(children={"supply": child.pid})
        original = win_process.probe_process

        def denied(pid, *, access=win_process.RECLAIM_ACCESS):
            try:
                target = int(pid) == int(child.pid)
            except (TypeError, ValueError):
                target = False
            if target:
                return win_process.PROBE_UNVERIFIED, None
            return original(pid, access=access)

        with mock.patch.object(win_process, "probe_process", denied):
            with self.assertRaises(self.demo.PhoneDemoError) as caught:
                self.demo._reclaim_previous_generation(
                    self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_a_newer_same_role_owner(self):
        # Matching role token + recorded socket, but created *after* the marker: a newer owner
        # of the same root/role is a different generation and must be left running.  The bound
        # is the marker's real whole-second precision -- no padded tolerance.
        socket_path = str(self.root / "run" / "supply-gen.sock")
        child = self._spawn("owner-supply", "--socket", socket_path)  # created now
        self._marker(started_at=time.time() - 2.0, children={"supply": child.pid})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_an_unreadable_previous_serve(self):
        # A previous serve whose pid is alive but cannot be read is *unknown*; it is never a
        # safe reclaim precondition.  Refuse by name and leave every process running.
        from unittest import mock

        from components.phone import win_process

        child = self._spawn(str(ROOT / "scripts" / "nyairo_day.py"), "_serve",
                            "--root", str(self.root), "--port", "0")
        self._marker(pid=child.pid, children={})
        original = win_process.probe_process

        def denied(pid, *, access=win_process.RECLAIM_ACCESS):
            try:
                target = int(pid) == int(child.pid)
            except (TypeError, ValueError):
                target = False
            if target:
                return win_process.PROBE_UNVERIFIED, None
            return original(pid, access=access)

        with mock.patch.object(win_process, "probe_process", denied):
            with self.assertRaises(self.demo.PhoneDemoError) as caught:
                self.demo._reclaim_previous_generation(
                    self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_SERVE_UNVERIFIED", str(caught.exception))
        self.assertIsNone(child.poll())

    def test_refuses_while_a_previous_serve_is_still_recorded_alive(self):
        # A live previous serve (nyairo_day _serve) must be refused, not have its children taken.
        child = self._spawn(str(ROOT / "scripts" / "nyairo_day.py"), "_serve",
                            "--root", str(self.root), "--port", "0")
        self._marker(pid=child.pid, children={})
        with self.assertRaises(self.demo.PhoneDemoError) as caught:
            self.demo._reclaim_previous_generation(
                self.root, {"world_home": str(self.root / "world-home")})
        self.assertIn("PREVIOUS_SERVE_STILL_RUNNING", str(caught.exception))
        self.assertIsNone(child.poll())


@unittest.skipUnless(sys.platform.startswith("win"), "native-Windows orphan reclaim")
class WindowsOrphanReclaimTest(unittest.TestCase):
    """Hard-kill a real serve, then start a second one on the same root.

    The first serve leaves its real Supply/World owners alive; the restart must reclaim only
    those recorded, evidence-proven owners, bind HTTP, and on a clean stop leave nothing.
    """

    @classmethod
    def setUpClass(cls) -> None:
        from components.phone import demo

        cls.demo = demo
        cls.root = Path(tempfile.mkdtemp(prefix="win-orphan-")) / "phone"
        cls.prepared = demo.prepare_demo(cls.root, with_world=True)

    def _marker(self) -> dict:
        path = self.root / "run" / "phone.serve.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _state_ok(self, port: int) -> bool:
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:%d/api/phone/state" % int(port), timeout=2.0) as response:
                return response.status == 200
        except Exception:  # noqa: BLE001 - any transport failure means "not ready yet"
            return False

    def test_restart_reclaims_orphans_and_stops_clean(self):
        from components.phone import demo

        # 1) First serve in its own process; wait until it has real children and answers HTTP.
        driver = ("from components.phone import demo\n"
                  "demo.serve_instance(r%r, port=0, announce=False)\n" % str(self.root))
        first = subprocess.Popen([sys.executable, "-c", driver], cwd=str(ROOT),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        # Exactly the pids this test owns, so the finally can stop these and nothing else.
        serve_pid: int | None = None
        first_tree: list[int] = []
        restart_tree: list[int] = []
        restart_stop: threading.Event | None = None
        restart_thread: threading.Thread | None = None
        try:
            deadline = time.monotonic() + 180.0
            marker: dict = {}
            while time.monotonic() < deadline:
                if first.poll() is not None:
                    self.fail("first serve exited early: %s" % first.returncode)
                marker = self._marker()
                children = marker.get("children") or {}
                if (marker.get("port") and isinstance(children.get("supply"), int)
                        and isinstance(children.get("world"), int)
                        and self._state_ok(int(marker["port"]))):
                    break
                time.sleep(0.2)
            else:
                self.fail("first serve never became ready")
            serve_pid = int(marker["pid"])
            # The marker records the owner *wrappers*; a venv launcher fronts the real lock
            # holder as its direct child, so the tree is wrapper + that child.
            first_tree = sorted({pid
                                 for wrapper in (children["supply"], children["world"])
                                 for pid in _win_process_tree(int(wrapper))})

            # The recorded pid is the real serve, which need not equal the launcher Popen pid
            # under a venv redirector -- prove it rather than assume it.
            self.assertTrue(demo._pid_alive(serve_pid), "recorded serve pid should be alive")
            if serve_pid != first.pid:
                self.assertIn(serve_pid, _win_child_pids(first.pid),
                              "recorded serve pid should be the launcher's real serve child")

            # 2) Hard-kill the serve itself (TerminateProcess: no finally, owners survive).
            os.kill(serve_pid, signal.SIGTERM)
            try:
                first.wait(timeout=15)
            except subprocess.TimeoutExpired:
                first.terminate()
                try:
                    first.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    first.kill()
                    first.wait(timeout=5)
            self.assertFalse(demo._pid_alive(serve_pid), "hard-killed serve is still alive")
            # At least one genuine lock holder must survive its own serve being killed.
            survivors = [pid for pid in first_tree if demo._pid_alive(pid)]
            self.assertTrue(survivors, "at least one real owner should survive the hard kill")

            # 3) Restart on the same root: it must reclaim the orphans, then bind HTTP.
            restart_stop = threading.Event()
            ready: dict = {}
            errors: list = []

            def run() -> None:
                try:
                    demo.serve_instance(self.root, port=0, stop_event=restart_stop,
                                        on_ready=lambda info: ready.update(info),
                                        announce=False)
                except Exception as exc:  # noqa: BLE001 - surfaced below
                    errors.append("%s: %s" % (type(exc).__name__, exc))

            restart_thread = threading.Thread(target=run, daemon=True)
            restart_thread.start()
            deadline = time.monotonic() + 180.0
            while time.monotonic() < deadline:
                if errors or (ready.get("port") and self._state_ok(int(ready["port"]))):
                    break
                time.sleep(0.2)
            if errors:
                self.fail("restart serve failed: %s" % errors[0])
            self.assertTrue(ready.get("port"), "restart serve never became ready")
            self.assertTrue(self._state_ok(int(ready["port"])))
            final = self._marker()
            restart_tree = sorted({pid
                                   for wrapper in (final.get("children") or {}).values()
                                   if isinstance(wrapper, int)
                                   for pid in _win_process_tree(int(wrapper))})
            reclaimed_names = {row["child"] for row in ready.get("reclaimed_children", [])}
            self.assertTrue(reclaimed_names, "the orphaned owners should have been reclaimed by evidence")
            self.assertLessEqual(reclaimed_names, {"supply", "world"})
            # The old real lock holders must be gone by the time the new owners are healthy --
            # otherwise the new generation could not have acquired the fences they held.
            for pid in first_tree:
                self.assertFalse(demo._pid_alive(pid),
                                 "old owner process %s still alive after restart" % pid)

            # 4) Clean stop, then prove nothing this test started is left running.
            restart_stop.set()
            restart_thread.join(timeout=120)
            self.assertFalse(restart_thread.is_alive(), "restart serve did not stop after stop_event")
            self.assertTrue(_wait_all_dead(first_tree + restart_tree, timeout=20.0),
                            "some owner process is still alive after clean stop")
            for pid in first_tree + restart_tree:
                self.assertFalse(demo._pid_alive(pid),
                                 "process %s still alive after clean stop" % pid)
        finally:
            # Stop only the processes this test created and verified, even when an assertion
            # fired: set the stop event, join the restart, kill the launcher if still up, and
            # terminate any recorded pid (wrappers + the real owners they front) still alive.
            if restart_stop is not None:
                restart_stop.set()
            if restart_thread is not None:
                restart_thread.join(timeout=120)
            if first.poll() is None:
                first.terminate()
                try:
                    first.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    first.kill()
                    try:
                        first.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
            cleanup = set(first_tree) | set(restart_tree)
            if serve_pid:
                cleanup.add(serve_pid)
            for wrapper in (self._marker().get("children") or {}).values():
                if isinstance(wrapper, int):
                    cleanup.update(_win_process_tree(int(wrapper)))
            for pid in cleanup:
                if pid and int(pid) > 0 and demo._pid_alive(int(pid)):
                    try:
                        os.kill(int(pid), signal.SIGTERM)
                    except OSError:
                        pass
            _wait_all_dead(cleanup, timeout=10.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

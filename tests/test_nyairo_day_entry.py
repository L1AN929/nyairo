#!/usr/bin/env python3
"""``scripts/nyairo_day.py`` 的直接相关小测：入口文字、边界和默认值。

不建实例、不起服务、不调用模型；真实一遍使用流程在 WSL 里由验收命令跑。
"""
from __future__ import annotations

import http.server
import importlib
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def _entry():
    return importlib.import_module("nyairo_day")


class NyairoDayEntryTest(unittest.TestCase):
    def test_default_memory_authority_is_outside_the_instance(self) -> None:
        entry = _entry()
        root = Path("/root/nyairo-day")
        authority = entry._default_authority(root)
        self.assertEqual(authority, Path("/root/nyairo-day-memory-authority/authority.db"))
        self.assertNotIn(root, authority.parents)
        self.assertFalse(str(authority).startswith(str(root) + "/"))

    def test_human_reasons_are_plain_chinese_and_keep_the_code(self) -> None:
        entry = _entry()
        self.assertIn("换一个还不存在的目录", entry._human("ROOT_NOT_EMPTY"))
        self.assertIn("没有发任何请求", entry._human("NO_MODEL_PROVIDER"))
        unknown = entry._human("SOMETHING_ELSE", "detail")
        self.assertIn("SOMETHING_ELSE", unknown)
        self.assertIn("detail", unknown)

    def test_start_text_says_ready_but_not_living(self) -> None:
        entry = _entry()
        text = entry._start_text(Path("/root/nyairo-day"), 3831, already=False)
        self.assertIn("服务就绪，尚未开始自主活动。", text)
        self.assertIn("/api/phone/today", text)
        self.assertIn("/api/phone/today/arrangements", text)
        self.assertIn("/api/phone/projects", text)

    def test_run_day_requires_the_explicit_live_model_switch(self) -> None:
        entry = _entry()
        args = entry.build_parser().parse_args([
            "run-day", "--root", "/root/nyairo-day",
            "--duration-seconds", "120", "--max-new-requests", "1"])
        self.assertFalse(args.live_model)
        self.assertEqual(args.duration_seconds, 120)
        self.assertEqual(args.max_new_requests, 1)
        with_switch = entry.build_parser().parse_args([
            "run-day", "--root", "/root/nyairo-day", "--live-model",
            "--duration-seconds", "120", "--max-new-requests", "1"])
        self.assertTrue(with_switch.live_model)

    def test_status_text_is_chinese_and_names_unbound_reading(self) -> None:
        entry = _entry()
        view = {
            "sentence": "现在没有在运行，也没有读到上次的停点。",
            "where": {"status": "UNKNOWN", "unknowns": ["live_owner_unread"]},
            "work": {},
            "reading": {},
            "memory": {"binding_status": "READY", "recall_ready": True,
                       "experience_count": 0},
            "budget": {"utc_day_calls": 0, "utc_day_max": 96,
                       "run_window_calls": 0, "run_window_max": 96},
            "next": {},
        }
        today = {"ok": True, "data": {"day": "2026-10-26", "activity_count": 0,
                                       "work_count": 0}}
        arrangements = {"ok": True, "data": {"plan": {"count": 0},
                                             "obligations": {"count": 0}}}
        projects = {"ok": True, "projects": []}
        text = entry._status_text(Path("/root/nyairo-day"), view, today, arrangements,
                                  projects, {})
        self.assertIn("此刻：", text)
        self.assertIn("今天（2026-10-26）：活动 0 件，作品版本 0 件", text)
        self.assertIn("阅读：还没有绑定材料", text)
        self.assertIn("0/96", text)

    def test_relative_root_is_refused_before_any_write(self) -> None:
        entry = _entry()
        with self.assertRaises(RuntimeError) as caught:
            entry._ensure_instance(Path("nyairo-day"))
        self.assertEqual(str(caught.exception), "ROOT_NOT_ABSOLUTE")

    def test_managed_marker_gates_adoption(self) -> None:
        entry = _entry()
        root = Path(tempfile.mkdtemp(prefix="nyairo-day-entry-"))
        (root / "run").mkdir(parents=True, exist_ok=True)
        self.assertFalse(entry._is_managed(root))
        (root / "run" / entry.MANAGED_NAME).write_text(
            json.dumps({"schema": entry.SCHEMA_MANAGED}), encoding="utf-8")
        self.assertTrue(entry._is_managed(root))

    def test_init_accepts_package_and_lived_needs_with_neutral_defaults(self) -> None:
        entry = _entry()
        args = entry.build_parser().parse_args([
            "init", "--root", "/root/nyairo-day",
            "--world-package", "daily_neighborhood_v1", "--lived-needs"])
        self.assertEqual(args.world_package, "daily_neighborhood_v1")
        self.assertTrue(args.lived_needs)
        self.assertEqual(entry._lived_needs_from_args(args),
                         {"enabled": True, "hunger": 0.0, "thirst": 0.0, "toilet": 0.0})
        values = entry.build_parser().parse_args([
            "init", "--root", "/root/nyairo-day", "--lived-needs",
            "--lived-needs-thirst", "0.72"])
        self.assertEqual(entry._lived_needs_from_args(values)["thirst"], 0.72)

    def test_lived_needs_values_require_the_enabling_switch(self) -> None:
        entry = _entry()
        args = entry.build_parser().parse_args([
            "init", "--root", "/root/nyairo-day", "--lived-needs-thirst", "0.5"])
        with self.assertRaises(RuntimeError) as caught:
            entry._lived_needs_from_args(args)
        self.assertIn("LIVED_NEEDS_INVALID", str(caught.exception))

    def test_out_of_range_initial_need_is_refused(self) -> None:
        entry = _entry()
        with self.assertRaises(RuntimeError):
            entry._normalize_lived_needs({"hunger": 1.5, "thirst": 0.0, "toilet": 0.0})

    def test_example_package_name_resolves(self) -> None:
        from components.phone import demo

        path = demo.resolve_world_package("daily_neighborhood_v1")
        self.assertTrue((path / "world.json").exists())
        identity = demo.world_package_identity(path)
        self.assertEqual(identity["world_id"], "daily_neighborhood_v1")

    def test_existing_root_refuses_a_different_package_or_profile(self) -> None:
        entry = _entry()
        marker = {"world_package": {"world_id": "daily_neighborhood_v1"},
                  "lived_needs": {"enabled": True, "hunger": 0.0,
                                  "thirst": 0.72, "toilet": 0.0}}
        self.assertIsNone(entry._config_conflict(
            marker, world_package="daily_neighborhood_v1",
            lived_needs={"hunger": 0.0, "thirst": 0.72, "toilet": 0.0}))
        self.assertEqual(entry._config_conflict(
            marker, world_package=None,
            lived_needs={"hunger": 0.0, "thirst": 0.3, "toilet": 0.0}),
            "NEED_NEW_ROOT_FOR_LIVED_NEEDS")
        self.assertEqual(entry._config_conflict(
            {"world_package": {"world_id": "something_else"},
             "lived_needs": {}}, world_package="daily_neighborhood_v1",
            lived_needs=None), "NEED_NEW_ROOT_FOR_WORLD_PACKAGE")

    def test_explicit_run_switches_win_over_the_recorded_choice(self) -> None:
        entry = _entry()
        args = entry.build_parser().parse_args(["start", "--root", "/root/nyairo-day"])
        self.assertIsNone(args.room_living)
        self.assertIsNone(args.world_actions)
        self.assertIsNone(args.ambient_events)
        self.assertTrue(entry._resolve_run_switch(args, "room_living", True))
        self.assertTrue(entry._resolve_run_switch(args, "ambient_events", True))
        args_on = entry.build_parser().parse_args([
            "start", "--root", "/root/nyairo-day", "--no-room-living",
            "--world-actions", "--ambient-events"])
        self.assertFalse(entry._resolve_run_switch(args_on, "room_living", True))
        self.assertTrue(entry._resolve_run_switch(args_on, "world_actions", False))
        self.assertTrue(entry._resolve_run_switch(args_on, "ambient_events", False))

    def test_ambient_events_switch_persists_across_start_and_run_day(self) -> None:
        entry = _entry()
        root = Path(tempfile.mkdtemp(prefix="nyairo-day-ambient-"))
        (root / "run").mkdir(parents=True, exist_ok=True)
        (root / "run" / entry.MANAGED_NAME).write_text(
            json.dumps({"schema": entry.SCHEMA_MANAGED}), encoding="utf-8")
        self.assertFalse(entry._managed_config(root)["ambient_events"])

        entry._persist_run_switches(root, room_living=False, world_actions=False,
                                    ambient_events=True)
        self.assertTrue(entry._managed_config(root)["ambient_events"])

        run_default = entry.build_parser().parse_args([
            "run-day", "--root", str(root), "--live-model",
            "--duration-seconds", "60", "--max-new-requests", "1"])
        self.assertIsNone(run_default.ambient_events)
        self.assertTrue(entry._resolve_run_switch(
            run_default, "ambient_events", entry._managed_config(root)["ambient_events"]))

        run_off = entry.build_parser().parse_args([
            "run-day", "--root", str(root), "--live-model", "--no-ambient-events",
            "--duration-seconds", "60", "--max-new-requests", "1"])
        self.assertFalse(entry._resolve_run_switch(
            run_off, "ambient_events", entry._managed_config(root)["ambient_events"]))

    def test_ambient_events_reaches_world_and_life_binding_not_stray_os_environ(self) -> None:
        from components.phone import demo, life as phone_life

        phone = {
            "root": "/tmp/nyairo-ambient-check",
            "subject": "chiyo",
            "supply_socket": "/tmp/nyairo-ambient-check/run/supply.sock",
            "workspace_id": "ws-1",
            "artifact_grant_id": "grant-1",
            "world_home": "/tmp/nyairo-ambient-check/world",
            "private_items_artifact_id": "priv-1",
            "work_artifact_id": "work-1",
            "features": {
                "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "1",
                "CHIYO_WORLD_PACKAGE": str(demo.resolve_world_package("daily_neighborhood_v1")),
            },
        }
        nested = {
            "environment": {
                "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "0",
                "CHIYO_AUTONOMOUS_RUN_ID": "run:test",
                "CHIYO_AUTONOMOUS_MAX_TOTAL_REQUESTS_PER_UTC_DAY": "10",
            }
        }
        # 1. Stray shell export alone is stripped and overwritten back to nested "0".
        stray_env = phone_life.map_life_environment(
            phone, nested, base_env={"CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "1"})
        self.assertEqual(stray_env["CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"], "0")
        self.assertNotIn("CHIYO_WORLD_AMBIENT_EVENTS_ENABLED",
                         demo.effective_features(phone, ambient_events=False))

        # 2. Explicit --ambient-events override reaches both World/Phone and Life binding.
        world_features = demo.effective_features(phone, ambient_events=True)
        self.assertEqual(world_features["CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"], "1")
        bound_env = phone_life.map_life_environment(
            phone, nested, feature_overrides=demo.AMBIENT_EVENTS_FEATURES)
        self.assertEqual(bound_env["CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"], "1")

    def test_background_environment_forces_utf8_only_on_windows(self) -> None:
        entry = _entry()
        base = {"PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252", "PATH": "/usr/bin"}
        with mock.patch.object(entry, "_IS_WINDOWS", True):
            windows_env = entry._background_environment(base)
        self.assertEqual(windows_env["PYTHONUTF8"], "1")
        self.assertEqual(windows_env["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(windows_env["PATH"], "/usr/bin")
        self.assertEqual(base["PYTHONUTF8"], "0")  # caller's mapping is not mutated
        self.assertEqual(base["PYTHONIOENCODING"], "cp1252")

        with mock.patch.object(entry, "_IS_WINDOWS", False):
            posix_env = entry._background_environment(base)
        self.assertEqual(posix_env["PYTHONUTF8"], "0")
        self.assertEqual(posix_env["PYTHONIOENCODING"], "cp1252")

    def test_spawn_background_hands_utf8_env_to_windows_child(self) -> None:
        entry = _entry()
        root = Path(tempfile.mkdtemp(prefix="nyairo-day-spawn-"))

        class _FakeChild:
            pid = 424242

        captured = {}

        def _fake_popen(command, **kwargs):
            captured["command"] = command
            captured["env"] = kwargs["env"]
            return _FakeChild()

        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry.subprocess, "Popen", _fake_popen):
            child, log_path = entry._spawn_background(root, 3831)

        self.assertEqual(child.pid, 424242)
        self.assertEqual(captured["env"]["PYTHONUTF8"], "1")
        self.assertEqual(captured["env"]["PYTHONIOENCODING"], "utf-8")
        self.assertIn("3831", captured["command"])  # port stays on the command
        self.assertTrue(log_path)


class _SlowStateProbe:
    """A controllable ``/api/phone/state`` that would answer only after 3.246263s."""

    ANSWER_SECONDS = 3.246263

    def __init__(self) -> None:
        self.now = 0.0
        self.timeouts: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def http_json(self, port: int, path: str, timeout: float = 2.0) -> dict:
        self.timeouts.append(timeout)
        if timeout < self.ANSWER_SECONDS:
            self.now += timeout
            raise TimeoutError("gave up before the slow but healthy state answer")
        self.now += self.ANSWER_SECONDS
        return {"ok": True}


def _write_generation(root: Path, *, port: int = 3831,
                      nonce: str = "this-start", pid: int | None = None,
                      ready: dict | None = None,
                      record: dict | None = None) -> None:
    """Write this start's own runtime record + ready identity into *root*."""

    entry = _entry()
    run = root / "run"
    run.mkdir(parents=True, exist_ok=True)
    pid = os.getpid() if pid is None else pid
    record_payload = {
        "schema": entry.SCHEMA_RECORD, "root": str(root), "pid": pid,
        "port": int(port), "stop_nonce": nonce, "status": "STARTING",
    }
    ready_payload = {
        "schema": entry.SCHEMA_READY, "root": str(root), "pid": pid,
        "port": int(port), "nonce": nonce,
    }
    record_payload.update(record or {})
    ready_payload.update(ready or {})
    (run / entry.RECORD_NAME).write_text(json.dumps(record_payload), encoding="utf-8")
    (run / entry.READY_NAME).write_text(json.dumps(ready_payload), encoding="utf-8")


def _drop_ready_root(root: Path, entry) -> None:
    """Rewrite the ready file the way an old candidate did: no ``root`` key."""

    path = root / "run" / entry.READY_NAME
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.pop("root", None)
    path.write_text(json.dumps(payload), encoding="utf-8")


class _HeadHandler(http.server.BaseHTTPRequestHandler):
    # Mirror ``PhoneRequestHandler`` so the probe can recognise the instance.
    server_version = "chiyo-phone/0.4"
    sys_version = ""

    def do_HEAD(self) -> None:  # noqa: N802 - stdlib signature
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def log_message(self, *_args) -> None:
        pass


class NyairoDayHttpProbeTest(unittest.TestCase):
    """The identity check still requires a real HTTP answer from the endpoint."""

    def test_http_head_ok_accepts_a_real_local_http_response(self) -> None:
        entry = _entry()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _HeadHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = int(server.server_address[1])
            self.assertTrue(entry._http_head_ok(port, "/", timeout=2.0))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_http_head_ok_rejects_an_open_port_that_is_not_http(self) -> None:
        entry = _entry()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            port = int(listener.getsockname()[1])
            # A bare listening socket accepts the connection but never answers.
            self.assertFalse(entry._http_head_ok(port, "/", timeout=0.5))

    def test_http_head_ok_rejects_a_200_from_a_foreign_server_identity(self) -> None:
        entry = _entry()

        class Foreign(http.server.BaseHTTPRequestHandler):
            server_version = "nginx"
            sys_version = ""

            def do_HEAD(self) -> None:  # noqa: N802 - stdlib signature
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args) -> None:
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Foreign)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = int(server.server_address[1])
            # A plain HTTP 200 that is not this instance is not accepted.
            self.assertFalse(entry._http_head_ok(port, "/", timeout=2.0))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_http_head_ok_does_not_follow_a_redirect(self) -> None:
        entry = _entry()
        hits: list[str] = []

        class Target(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self) -> None:  # noqa: N802 - stdlib signature
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_args) -> None:
                pass

        target = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Target)
        target_port = int(target.server_address[1])
        target_thread = threading.Thread(target=target.serve_forever, daemon=True)
        target_thread.start()

        class Redirector(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self) -> None:  # noqa: N802 - stdlib signature
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:%d/" % target_port)
                self.end_headers()

            def log_message(self, *_args) -> None:
                pass

        redirect = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Redirector)
        redirect_port = int(redirect.server_address[1])
        redirect_thread = threading.Thread(target=redirect.serve_forever, daemon=True)
        redirect_thread.start()
        try:
            self.assertFalse(entry._http_head_ok(redirect_port, "/", timeout=2.0))
            self.assertEqual(hits, [])  # the redirect target was never requested
        finally:
            for server, thread in ((redirect, redirect_thread),
                                   (target, target_thread)):
                server.shutdown()
                server.server_close()
                thread.join(timeout=2)


class NyairoDayReadyHandshakeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="nyairo-day-ready-"))
        self.nonce = "start-nonce-1234"
        self.port = 3831

    def _patched(self, entry, *, head: bool = True, timeout: float = 1.0,
                 clock: _SlowStateProbe | None = None):
        clock = clock or _SlowStateProbe()

        def fake_head(port: int, path: str = "/", timeout: float = 2.0) -> bool:
            return bool(head)

        return mock.patch.multiple(
            entry, _IS_WINDOWS=True, READY_TIMEOUT_SECONDS=timeout,
            _http_head_ok=fake_head), clock

    def test_windows_ready_passes_on_lightweight_route_and_skips_slow_state(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce=self.nonce)
        slow = _SlowStateProbe()
        calls: list[tuple[int, str]] = []

        def head(port: int, path: str = "/", timeout: float = 2.0) -> bool:
            calls.append((port, path))
            return True

        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", head), \
                mock.patch.object(entry, "_http_json", slow.http_json):
            self.assertTrue(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))
        self.assertEqual(calls, [(self.port, entry.READY_PROBE_PATH)])
        # The expensive business state projection is never rebuilt to prove readiness.
        self.assertEqual(slow.timeouts, [])

    def test_windows_ready_rejects_a_stale_nonce(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce="previous-run")
        patches, clock = self._patched(entry)
        with patches, \
                mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                mock.patch.object(entry.time, "sleep", clock.sleep):
            self.assertFalse(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))
        self.assertLessEqual(clock.now, 1.0)

    def test_windows_ready_rejects_root_or_port_mismatch(self) -> None:
        entry = _entry()
        cases = [
            {"root": "/some/other/root"},
            {"port": self.port + 1},
        ]
        for override in cases:
            with self.subTest(override=override):
                _write_generation(self.root, port=self.port, nonce=self.nonce,
                                  ready=override)
                patches, clock = self._patched(entry)
                with patches, \
                        mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                        mock.patch.object(entry.time, "sleep", clock.sleep):
                    self.assertFalse(entry._wait_ready(
                        None, self.root, self.port, nonce=self.nonce))

    def test_windows_ready_rejects_a_pid_mismatch_or_dead_serve(self) -> None:
        entry = _entry()
        # Ready names a different pid than the runtime record.
        _write_generation(self.root, port=self.port, nonce=self.nonce,
                          ready={"pid": os.getpid() + 1})
        patches, clock = self._patched(entry)
        with patches, \
                mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                mock.patch.object(entry.time, "sleep", clock.sleep):
            self.assertFalse(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))

        # Both files agree, but the serve pid is not alive.
        _write_generation(self.root, port=self.port, nonce=self.nonce)
        patches, clock = self._patched(entry)
        with patches, \
                mock.patch.object(entry, "_pid_alive", lambda _pid: False), \
                mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                mock.patch.object(entry.time, "sleep", clock.sleep):
            self.assertFalse(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))

    def test_windows_ready_rejects_unreadable_files(self) -> None:
        entry = _entry()
        for name in (entry.RECORD_NAME, entry.READY_NAME):
            with self.subTest(missing=name):
                run = self.root / "run"
                run.mkdir(parents=True, exist_ok=True)
                _write_generation(self.root, port=self.port, nonce=self.nonce)
                (run / name).write_text("{not json", encoding="utf-8")
                patches, clock = self._patched(entry)
                with patches, \
                        mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                        mock.patch.object(entry.time, "sleep", clock.sleep):
                    self.assertFalse(entry._wait_ready(
                        None, self.root, self.port, nonce=self.nonce))

    def test_windows_ready_rejects_open_port_without_valid_http(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce=self.nonce)
        clock = _SlowStateProbe()

        def fake_head(port: int, path: str = "/", timeout: float = 2.0) -> bool:
            clock.now += timeout
            return False

        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "READY_TIMEOUT_SECONDS", 1.0), \
                mock.patch.object(entry, "_http_head_ok", fake_head), \
                mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                mock.patch.object(entry.time, "sleep", clock.sleep):
            self.assertFalse(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))
        self.assertLessEqual(clock.now, 1.0)

    def test_record_running_accepts_only_its_own_ready_generation(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce="live-nonce")
        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", lambda *a, **k: True):
            running = entry._record_running(self.root)
        self.assertEqual(running["port"], self.port)

        # A stale/foreign ready generation is not claimed even when the port answers.
        _write_generation(self.root, port=self.port, nonce="live-nonce",
                          ready={"nonce": "foreign-nonce"})
        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", lambda *a, **k: True):
            self.assertEqual(entry._record_running(self.root), {})

    def test_record_running_accepts_a_legacy_ready_without_root(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce="live-nonce")
        _drop_ready_root(self.root, entry)
        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", lambda *a, **k: True):
            running = entry._record_running(self.root)
        self.assertEqual(running["port"], self.port)

    def test_record_running_rejects_a_conflicting_root_even_when_legacy(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce="live-nonce",
                          ready={"root": "/some/other/root"})
        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", lambda *a, **k: True):
            self.assertEqual(entry._record_running(self.root), {})

    def test_wait_ready_stays_strict_on_a_legacy_ready_without_root(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce=self.nonce)
        _drop_ready_root(self.root, entry)
        clock = _SlowStateProbe()

        def head(port: int, path: str = "/", timeout: float = 2.0) -> bool:
            clock.now += timeout
            return True

        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "READY_TIMEOUT_SECONDS", 1.0), \
                mock.patch.object(entry, "_http_head_ok", head), \
                mock.patch.object(entry.time, "monotonic", clock.monotonic), \
                mock.patch.object(entry.time, "sleep", clock.sleep):
            self.assertFalse(entry._wait_ready(
                None, self.root, self.port, nonce=self.nonce))

    def test_wait_ready_does_not_count_an_exited_child(self) -> None:
        entry = _entry()
        _write_generation(self.root, port=self.port, nonce=self.nonce)

        class _ExitedChild:
            def poll(self) -> int:
                return 1

        with mock.patch.object(entry, "_IS_WINDOWS", True), \
                mock.patch.object(entry, "_http_head_ok", lambda *a, **k: True):
            self.assertFalse(entry._wait_ready(
                _ExitedChild(), self.root, self.port, nonce=self.nonce))

    def test_posix_record_running_ignores_ready_and_uses_state_probe(self) -> None:
        entry = _entry()
        # A live record with a stale/missing ready file: POSIX must not care.
        run = self.root / "run"
        run.mkdir(parents=True, exist_ok=True)
        record = {"schema": entry.SCHEMA_RECORD, "root": str(self.root),
                  "pid": os.getpid(), "port": int(self.port),
                  "stop_nonce": "live-nonce", "status": "RUNNING"}
        (run / entry.RECORD_NAME).write_text(json.dumps(record), encoding="utf-8")
        with mock.patch.object(entry, "_IS_WINDOWS", False), \
                mock.patch.object(entry, "_port_answers", lambda *a, **k: True):
            running = entry._record_running(self.root)
        self.assertEqual(running["port"], self.port)

        with mock.patch.object(entry, "_IS_WINDOWS", False), \
                mock.patch.object(entry, "_port_answers", lambda *a, **k: False):
            self.assertEqual(entry._record_running(self.root), {})

    def test_posix_wait_ready_keeps_the_short_state_probe(self) -> None:
        entry = _entry()
        calls: list[float] = []

        def healthy(port: int, path: str, timeout: float = 2.0) -> dict:
            calls.append(timeout)
            return {"ok": True}

        with mock.patch.object(entry, "_IS_WINDOWS", False), \
                mock.patch.object(entry, "_http_json", healthy):
            self.assertTrue(entry._wait_ready(None, self.root, self.port))
        self.assertEqual(calls, [1.5])


if __name__ == "__main__":
    unittest.main()

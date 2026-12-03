"""Native-Windows owner transport regression (named pipes).

The POSIX World/Body owner speaks over ``AF_UNIX`` + ``SO_PEERCRED``.  Native
Windows has neither, so the equivalent endpoint is a local named pipe whose DACL
grants only the current user, created with ``PIPE_REJECT_REMOTE_CLIENTS``.  The
server takes the peer identity from the OS (impersonation + token SID) and never
from the request body.

These tests pin the observable contract on real Windows:

* same-user round trip through the real ``WorldBodyService`` and its real
  ``WorldBodyClient`` (status + body read);
* a mismatched token SID is refused, and an identity that cannot be obtained is
  refused (fail closed);
* a request over the 64 KiB frame is refused explicitly;
* a second writer cannot own the same endpoint; after a clean stop the name is
  bindable again.

Run with: python -X utf8 -m unittest tests.test_windows_owner_pipe
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (ROOT, ROOT / "components",
               ROOT / "components" / "world" / "scripts",
               ROOT / "components" / "world" / "service",
               ROOT / "components" / "world" / "service" / "bridge"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from components.worldgen.instance import init_instance  # noqa: E402

import win_owner_pipe  # noqa: E402

WINDOWS_ONLY = unittest.skipUnless(os.name == "nt", "native Windows named pipes")
WORLD_PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"


class _PipeServer:
    """One tiny named-pipe server that runs *handler(handle)* per connection."""

    def __init__(self, path: Path, handler) -> None:
        self.path = Path(path)
        self.handler = handler
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.error: BaseException | None = None

    def __enter__(self) -> "_PipeServer":
        self.first = win_owner_pipe.bind_first_instance(self.path)
        self.thread.start()
        return self

    def _run(self) -> None:
        handle = self.first
        try:
            while not self.stop_event.is_set():
                win_owner_pipe.wait_for_client(handle)
                if self.stop_event.is_set():
                    break
                try:
                    self.handler(handle)
                finally:
                    win_owner_pipe.close_instance(handle, disconnect=True)
                handle = win_owner_pipe.new_instance(self.path)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the test
            self.error = exc
        finally:
            win_owner_pipe.close_instance(handle, disconnect=False)

    def __exit__(self, *exc) -> None:
        self.stop_event.set()
        try:
            wake = win_owner_pipe.wake_listener(self.path, timeout=1.0)
        except Exception:
            pass
        else:
            win_owner_pipe.close_instance(wake, disconnect=False)
        self.thread.join(timeout=5.0)
        if self.thread.is_alive():
            raise AssertionError("pipe accept thread did not stop")
        if self.error is not None:
            raise self.error


@WINDOWS_ONLY
class PipeTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "run" / "gateway.sock"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def test_same_user_round_trip_and_identity(self) -> None:
        seen: dict[str, object] = {}

        def handler(handle) -> None:
            raw = win_owner_pipe.read_request(handle)
            ok, detail = win_owner_pipe.verify_client_identity(handle)
            seen["identity"] = (ok, detail)
            if not ok:
                win_owner_pipe.write_all(
                    handle, win_owner_pipe.refusal_payload("unauthorized_peer", detail))
                return
            win_owner_pipe.write_all(
                handle, (json.dumps({"ok": True, "echo": raw.decode("utf-8").strip()})
                         + "\n").encode("utf-8"))

        with _PipeServer(self.path, handler):
            reply = win_owner_pipe.call(self.path, b'{"command": "status"}\n', timeout=5.0)
        payload = json.loads(reply.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["echo"], '{"command": "status"}')
        ok, detail = seen["identity"]
        self.assertTrue(ok)
        self.assertEqual(detail, win_owner_pipe.current_user_sid_string())
        self.assertEqual(detail, win_owner_pipe.current_user_sid_string())

    def test_mismatched_token_sid_is_refused(self) -> None:
        other_sid = "S-1-5-21-1111111111-2222222222-3333333333-4444"
        self.assertNotEqual(other_sid, win_owner_pipe.current_user_sid_string())

        def handler(handle) -> None:
            win_owner_pipe.read_request(handle)
            ok, detail = win_owner_pipe.verify_client_identity(
                handle, expected_sid=other_sid)
            if not ok:
                win_owner_pipe.write_all(
                    handle, win_owner_pipe.refusal_payload("unauthorized_peer", detail))
                return
            win_owner_pipe.write_all(handle, b'{"ok": true}\n')

        with _PipeServer(self.path, handler):
            reply = win_owner_pipe.call(self.path, b'{"command": "status"}\n', timeout=5.0)
        payload = json.loads(reply.decode("utf-8"))
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "unauthorized_peer")
        self.assertEqual(payload["detail"], "peer_sid_mismatch")

    def test_identity_unavailable_is_refused(self) -> None:
        handle = win_owner_pipe.bind_first_instance(self.path)
        try:
            ok, detail = win_owner_pipe.verify_client_identity(handle)
        finally:
            win_owner_pipe.close_instance(handle, disconnect=False)
        self.assertFalse(ok)
        self.assertTrue(detail)

    def test_oversize_request_is_refused(self) -> None:
        def handler(handle) -> None:
            try:
                win_owner_pipe.read_request(handle)
            except win_owner_pipe.PipeRequestTooLarge as exc:
                win_owner_pipe.write_all(
                    handle, win_owner_pipe.refusal_payload("request_too_large", str(exc)))
                return
            win_owner_pipe.write_all(handle, b'{"ok": true}\n')

        oversized = b"x" * (win_owner_pipe.MAX_REQUEST_BYTES + 1024) + b"\n"
        with _PipeServer(self.path, handler):
            reply = win_owner_pipe.call(self.path, oversized, timeout=5.0)
        payload = json.loads(reply.decode("utf-8"))
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "request_too_large")

    def test_second_writer_is_rejected_and_released_on_close(self) -> None:
        first = win_owner_pipe.bind_first_instance(self.path)
        try:
            with self.assertRaises(win_owner_pipe.PipeAlreadyLive):
                win_owner_pipe.bind_first_instance(self.path)
        finally:
            win_owner_pipe.close_instance(first, disconnect=False)
        again = win_owner_pipe.bind_first_instance(self.path)
        win_owner_pipe.close_instance(again, disconnect=False)


@WINDOWS_ONLY
class RealWorldBodyPipeTests(unittest.TestCase):
    """The real owner server and the real client, over the Windows pipe path."""

    def setUp(self) -> None:
        import world_body_config as wcfg
        import world_body_service as wbsvc
        import world_body_substrate as wbs
        import world_runtime_data as wrd

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "world-home"
        init_instance(WORLD_PACKAGE, self.home)
        self.world_id = json.loads(
            (self.home / "data" / "world" / "world_state.json").read_text("utf-8")
        )["world_id"]
        (self.home / "run").mkdir(parents=True, exist_ok=True)
        wbs.SubstrateStore(wbs.substrate_path(self.home)).save(
            wbs.initial_substrate(world_id=self.world_id))
        self.environment = {
            "CHIYO_WORLD_PACKAGE": str(WORLD_PACKAGE),
            "CHIYO_WORLD_HOME": str(self.home),
            "CHIYO_WORLD_ID": self.world_id,
            "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "1",
            "CHIYO_WORLD_TRAVEL_TIME_ENABLED": "1",
            "CHIYO_WORLD_BODY_SUBSTRATE_ENABLED": "1",
            "WORLD_ACTION_AUTH_REGISTRY_DIR": str(self.home / "run"),
            "WORLD_ACTION_LIFECYCLE_PATH": str(self.home / "run" / "action_lifecycle.jsonl"),
            "WORLD_BODY_INTEGRATION_MODE": "canonical",
            "NYAIRO_WORLD_BRIDGE_DIR": str(
                ROOT / "components" / "world" / "service" / "bridge"),
            "CHIYO_WORLD_LOCAL_OWNER_PHONE": "chiyo",
        }
        self._saved_env = dict(os.environ)
        os.environ.update(self.environment)
        wrd.reset_cache()
        self.addCleanup(self._restore_env)

        config = wcfg.load_config(
            dict(self.environment),
            runtime_root=ROOT / "components" / "world",
            world_home=self.home,
            runtime_mode="canonical",
            authority="production",
            world_id=self.world_id,
        )
        self.service = wbsvc.WorldBodyService(
            config, tick_seconds=0.2, instance_id="win-pipe-%d" % os.getpid())
        self.service.startup()
        self.thread = threading.Thread(
            target=self.service.serve, kwargs={"max_seconds": 120.0}, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_service)

    def _restore_env(self) -> None:
        import world_runtime_data as wrd

        os.environ.clear()
        os.environ.update(self._saved_env)
        wrd.reset_cache()

    def _stop_service(self) -> None:
        self.service._stop_requested = True
        self.thread.join(timeout=10.0)
        if self.thread.is_alive():
            raise AssertionError("WorldBodyService serve thread did not stop")
        # Release the authority lease and flush Body state (the serve loop's
        # own finally only stops accepting work).
        self.service.shutdown()

    def _client(self):
        import world_body_client as wbc

        return wbc.WorldBodyClient(
            socket_path=self.service.gateway_socket_path,
            mode=wbc.MODE_CANONICAL,
            environment=self.environment,
        )

    def test_status_and_body_read_over_pipe(self) -> None:
        client = self._client()
        deadline = time.monotonic() + 15.0
        status = None
        while time.monotonic() < deadline:
            status = client.get_status()
            if status.ok:
                break
            time.sleep(0.05)
        self.assertIsNotNone(status)
        self.assertTrue(status.ok, status.as_dict())

        body = client.get_body_signals()
        self.assertTrue(body.ok, body.as_dict())
        self.assertIsInstance(body.data, dict)
        self.assertIn("signals", body.data)
        self.assertFalse(body.data.get("raw_values_exposed"))

    def test_clean_stop_releases_the_pipe_name(self) -> None:
        client = self._client()
        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline and not client.get_status().ok:
            time.sleep(0.05)
        self._stop_service()
        handle = win_owner_pipe.bind_first_instance(self.service.gateway_socket_path)
        win_owner_pipe.close_instance(handle, disconnect=False)


if __name__ == "__main__":
    unittest.main()

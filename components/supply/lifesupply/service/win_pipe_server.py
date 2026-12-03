"""Native-Windows transport for the Life Supply owner.

The POSIX owner is a ``ThreadingUnixStreamServer`` and takes the caller's uid from
``SO_PEERCRED``.  Native Windows has neither, so this server speaks the same
newline-delimited UTF-8 JSON frame over the verified same-user named pipe used by
the World/Body owner (``win_owner_pipe``).

Identity is never read from the request body:

1. the client writes one bounded frame;
2. the server impersonates the pipe client and compares its token SID with the
   process user SID (``win_owner_pipe.verify_client_identity``); a missing token
   or a different SID is a named refusal;
3. only then is ``peer_uid`` set to ``win_owner_pipe.local_owner_uid()`` -- the
   same integer projection ``demo`` configured as the operator/service uid -- and
   the request goes through the unchanged ``LifeSupplyService.dispatch`` path
   (business grants, owner checks, single-writer fences).

The pipe name is derived from the configured ``--socket`` path, so configuration
and instance documents keep their POSIX shapes.
"""

from __future__ import annotations

import json
import threading
from typing import Any

from lifesupply.service.life_supply import (
    ALBUM_MAX_WIRE_BYTES,
    DEFAULT_MAX_PAYLOAD_BYTES,
    answer_wire_request,
    refusal,
)
from lifesupply.win_transport import transport


class LifeSupplyPipeServer:
    """One same-user named pipe, same wire contract as ``LifeSupplySocketServer``."""

    def __init__(self, path: str, service: Any, *,
                 max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES) -> None:
        self.service = service
        self.max_payload_bytes = int(max_payload_bytes)
        self.socket_path = str(path)
        self._accept_handle: Any = None
        self._stopped = threading.Event()
        self._inflight = 0
        self._inflight_lock = threading.Lock()
        self._inflight_idle = threading.Event()
        self._inflight_idle.set()
        self._workers: list[threading.Thread] = []
        self._workers_lock = threading.Lock()

    # -- in-flight accounting, same contract as the socket server ------------------------
    def _enter_request(self) -> None:
        with self._inflight_lock:
            self._inflight += 1
            self._inflight_idle.clear()

    def _leave_request(self) -> None:
        with self._inflight_lock:
            self._inflight -= 1
            if self._inflight <= 0:
                self._inflight_idle.set()

    @property
    def inflight_requests(self) -> int:
        with self._inflight_lock:
            return int(self._inflight)

    def drain(self, timeout: float) -> bool:
        if timeout <= 0:
            return bool(self._inflight_idle.is_set())
        return bool(self._inflight_idle.wait(timeout))

    # -- accept loop ---------------------------------------------------------------------
    def serve_forever(self, poll_interval: float = 0.5) -> None:
        pipe = transport()
        handle = pipe.bind_first_instance(self.socket_path)
        self._accept_handle = handle
        if self._stopped.is_set():
            pipe.close_instance(handle, disconnect=False)
            self._accept_handle = None
            return
        try:
            while not self._stopped.is_set():
                pipe.wait_for_client(handle)
                if self._stopped.is_set():
                    break
                worker = threading.Thread(target=self._serve_connection, args=(handle,),
                                          daemon=True)
                with self._workers_lock:
                    self._workers = [item for item in self._workers if item.is_alive()]
                    self._workers.append(worker)
                worker.start()
                handle = pipe.new_instance(self.socket_path)
                self._accept_handle = handle
        finally:
            pipe.close_instance(handle, disconnect=False)
            self._accept_handle = None

    def server_close(self) -> None:
        """Stop accepting and wake a blocked ``ConnectNamedPipe`` on this listener."""

        self._stopped.set()
        try:
            pipe = transport()
            wake = pipe.wake_listener(self.socket_path, timeout=1.0)
        except Exception:
            return
        else:
            pipe.close_instance(wake, disconnect=False)

    # -- one connection ------------------------------------------------------------------
    def _serve_connection(self, handle: Any) -> None:
        pipe = transport()
        self._enter_request()
        try:
            self._serve_one(handle)
        except Exception:
            # A broken client must never take the owner down; the refusal path already
            # answered every request that could be attributed to a peer.
            pass
        finally:
            try:
                pipe.close_instance(handle, disconnect=True)
            finally:
                self._leave_request()

    def _serve_one(self, handle: Any) -> None:
        pipe = transport()
        limit = int(self.max_payload_bytes)
        wire_limit = max(limit, ALBUM_MAX_WIRE_BYTES)
        try:
            raw = pipe.read_request(handle, limit=wire_limit)
        except pipe.PipeRequestTooLarge:
            self._write(handle, refusal("DENY", "PAYLOAD_TOO_LARGE",
                                        "request exceeds %d bytes" % wire_limit,
                                        limit=wire_limit))
            return
        if not raw:
            return
        ok, detail = pipe.verify_client_identity(handle)
        if not ok:
            # Same fail-closed answer as the POSIX missing-peer-credential path: the
            # request is read (Windows requires it before impersonation) but never
            # dispatched, and its body is not consulted for identity.
            self._write(handle, refusal("DENY", "PEER_CREDENTIAL_REJECTED", str(detail)))
            return
        response = answer_wire_request(self.service, raw,
                                       peer_uid=pipe.local_owner_uid(),
                                       max_payload_bytes=limit)
        self._write(handle, response)

    def _write(self, handle: Any, response: Any) -> None:
        data = (json.dumps(response, ensure_ascii=False, separators=(",", ":"))
                .encode("utf-8") + b"\n")
        transport().write_all(handle, data)

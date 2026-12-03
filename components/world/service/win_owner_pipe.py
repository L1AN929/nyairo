#!/usr/bin/env python3
"""Windows named-pipe transport for the local World/Body owner endpoints.

The POSIX build talks to the owner over one ``AF_UNIX`` stream socket per surface
(``control.sock`` admin, ``gateway.sock`` owner).  Native Windows has no
``AF_UNIX`` (and no ``SO_PEERCRED``), so this module provides the *equivalent*
local transport: a named pipe whose name is derived from the same socket path.

Security properties (must match the Unix socket contract):

* the pipe's DACL grants only the current user, and the pipe is created with
  ``PIPE_REJECT_REMOTE_CLIENTS`` so a remote client can never connect;
* the server obtains the client's token from the OS by impersonating it on the
  pipe (``ImpersonateNamedPipeClient``), compares the SID with the process user,
  and always reverts.  A missing token or a different SID is refused.  The
  request body is never consulted for identity;
* the JSON framing and the request size bound are the same as the socket path
  (newline-delimited UTF-8, 64 KiB).

Only imported on Windows; the module imports ``pywin32`` lazily so the POSIX
paths never need it.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Callable, Optional

IS_WINDOWS = os.name == "nt"

PIPE_PREFIX = "nyairo-"
MAX_REQUEST_BYTES = 65536
CLIENT_READ_BYTES = 1 << 20


class PipeRequestTooLarge(Exception):
    """The peer wrote more than the bounded request frame."""


def endpoint_present(path: Any) -> bool:
    """Whether an owner endpoint *may* be live.

    A Unix socket is a filesystem object, so its existence is a cheap check.  A
    named pipe has no path, so the caller attempts the call; a missing pipe is
    reported as ``FileNotFoundError`` by the transport itself.
    """

    if IS_WINDOWS:
        return True
    return os.path.exists(os.fspath(path))


def pipe_name_for(path: Any) -> str:
    """Deterministic pipe name for one owner endpoint path.

    The socket path stays the configuration value (no schema change); the pipe
    name is just a stable, case-/separator-insensitive projection of it.  Both
    the service and every client derive it the same way.
    """

    normalized = os.path.normcase(os.path.abspath(os.fspath(path)))
    digest = hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).hexdigest()[:32]
    return "\\\\.\\pipe\\" + PIPE_PREFIX + digest


# ---------------------------------------------------------------------------
# security
# ---------------------------------------------------------------------------


def _imports():
    import win32api
    import win32con
    import win32file
    import win32pipe
    import win32security
    import pywintypes

    return win32api, win32con, win32file, win32pipe, win32security, pywintypes


def local_owner_uid() -> int:
    """The numeric local-owner identity used by the binding documents.

    POSIX keeps the process uid unchanged.  Windows has no uid, so the stable
    projection of the *current user SID* is used: it is still an int >= 0 (the
    binding schema does not change), it is identical for every process of the
    same user, and a different user projects to a different value.
    """

    if os.name == "posix":
        return int(os.getuid())
    digest = hashlib.sha256(current_user_sid_string().encode("utf-8")).digest()
    value = int.from_bytes(digest[:4], "big") & 0x7FFFFFFF
    return value or 1


def process_alive(pid: Any) -> bool:
    """Whether *pid* names a live process.

    ``os.kill(pid, 0)`` is not a liveness probe on Windows -- it calls
    ``TerminateProcess`` -- so the Windows path opens the process and reads its
    exit code instead.  POSIX keeps the signal-0 probe.
    """

    try:
        value = int(pid)
    except (TypeError, ValueError):
        return False
    if value <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(value, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True

    import ctypes

    kernel32 = ctypes.windll.kernel32
    # PROCESS_QUERY_LIMITED_INFORMATION; enough for GetExitCodeProcess.
    handle = kernel32.OpenProcess(0x1000, False, value)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def current_user_sid_string() -> str:
    """The SID of the user this process runs as (never a request field)."""

    win32api, _con, _file, _pipe, win32security, _err = _imports()
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(),
                                           win32security.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        return win32security.ConvertSidToStringSid(sid)
    finally:
        try:
            token.Close()
        except Exception:
            pass


def _security_attributes():
    win32api, win32con, _file, _pipe, win32security, _err = _imports()
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(),
                                           win32security.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        try:
            token.Close()
        except Exception:
            pass
    descriptor = win32security.SECURITY_DESCRIPTOR()
    acl = win32security.ACL()
    # Read+write, plus the synchronize bit ConnectNamedPipe needs; nothing for
    # Everyone/ANONYMOUS/NETWORK.
    acl.AddAccessAllowedAce(
        win32security.ACL_REVISION,
        win32con.GENERIC_READ | win32con.GENERIC_WRITE,
        sid,
    )
    descriptor.SetSecurityDescriptorDacl(1, acl, 0)
    attributes = win32security.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    return attributes


def verify_client_identity(handle: Any, *, expected_sid: Optional[str] = None
                           ) -> tuple[bool, str]:
    """Impersonate the pipe client and compare its token SID.

    Windows only lets a server impersonate a pipe client *after* the client has
    written something, so callers must read the bounded request first and then
    verify before dispatching anything.  Returns ``(ok, detail)``.  Always
    reverts; a failure to obtain the token is a refusal, never a guess.
    """

    win32api, _con, _file, _pipe, win32security, _err = _imports()
    expected = expected_sid or current_user_sid_string()
    try:
        win32security.ImpersonateNamedPipeClient(handle)
    except Exception as exc:  # noqa: BLE001 - any failure is fail-closed
        return False, "impersonation_failed:%s" % type(exc).__name__
    try:
        thread = win32api.GetCurrentThread()
        token = win32security.OpenThreadToken(thread, win32security.TOKEN_QUERY, True)
        try:
            sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
            actual = win32security.ConvertSidToStringSid(sid)
        finally:
            try:
                token.Close()
            except Exception:
                pass
        if actual != expected:
            return False, "peer_sid_mismatch"
        return True, actual
    except Exception as exc:  # noqa: BLE001
        return False, "identity_unavailable:%s" % type(exc).__name__
    finally:
        try:
            win32security.RevertToSelf()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# server side
# ---------------------------------------------------------------------------


def bind_first_instance(path: Any) -> Any:
    """Create the first pipe instance, refusing if a live server owns the name.

    ``FILE_FLAG_FIRST_PIPE_INSTANCE`` makes the OS itself the arbiter: a second
    process gets ERROR_ACCESS_DENIED instead of silently sharing the endpoint.
    """

    win32api, win32con, win32file, win32pipe, win32security, pywintypes = _imports()
    name = pipe_name_for(path)
    # 0x00080000 == FILE_FLAG_FIRST_PIPE_INSTANCE (not exported by win32file).
    open_mode = win32pipe.PIPE_ACCESS_DUPLEX | 0x00080000
    pipe_mode = (win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE
                 | win32pipe.PIPE_WAIT | getattr(win32pipe, "PIPE_REJECT_REMOTE_CLIENTS", 0x8))
    try:
        return win32pipe.CreateNamedPipe(
            name, open_mode, pipe_mode, win32pipe.PIPE_UNLIMITED_INSTANCES,
            MAX_REQUEST_BYTES, MAX_REQUEST_BYTES, 0, _security_attributes())
    except pywintypes.error as exc:
        raise PipeAlreadyLive("%s: %s" % (name, exc)) from None


class PipeAlreadyLive(RuntimeError):
    """A live service already owns this pipe name."""


def new_instance(path: Any) -> Any:
    """Create one additional pipe instance (no FIRST_PIPE_INSTANCE)."""

    _api, _con, _file, win32pipe, _sec, _err = _imports()
    name = pipe_name_for(path)
    open_mode = win32pipe.PIPE_ACCESS_DUPLEX
    pipe_mode = (win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE
                 | win32pipe.PIPE_WAIT | getattr(win32pipe, "PIPE_REJECT_REMOTE_CLIENTS", 0x8))
    return win32pipe.CreateNamedPipe(
        name, open_mode, pipe_mode, win32pipe.PIPE_UNLIMITED_INSTANCES,
        MAX_REQUEST_BYTES, MAX_REQUEST_BYTES, 0, _security_attributes())


def wait_for_client(handle: Any) -> None:
    """Block until a client connects.  ``ERROR_PIPE_CONNECTED`` is success."""

    _api, _con, _file, win32pipe, _sec, pywintypes = _imports()
    try:
        win32pipe.ConnectNamedPipe(handle, None)
    except pywintypes.error as exc:
        # 535 == ERROR_PIPE_CONNECTED: the client won the race between
        # CreateNamedPipe and ConnectNamedPipe; the pipe is connected.
        if getattr(exc, "winerror", None) == 535:
            return
        raise


def read_request(handle: Any, *, limit: int = MAX_REQUEST_BYTES) -> bytes:
    """Read one newline-terminated frame, bounded like the socket path."""

    _api, _con, win32file, _pipe, _sec, pywintypes = _imports()
    buffer = b""
    while b"\n" not in buffer:
        want = min(MAX_REQUEST_BYTES, limit + 1 - len(buffer))
        if want <= 0:
            raise PipeRequestTooLarge("request exceeds %d bytes" % limit)
        try:
            _err, chunk = win32file.ReadFile(handle, want)
        except pywintypes.error as exc:
            # 109/232/233: the client disconnected.
            if getattr(exc, "winerror", None) in (109, 232, 233):
                break
            raise
        if not chunk:
            break
        buffer += chunk
        if len(buffer) > limit:
            raise PipeRequestTooLarge("request exceeds %d bytes" % limit)
    return buffer


def write_all(handle: Any, data: bytes) -> None:
    _api, _con, win32file, _pipe, _sec, pywintypes = _imports()
    offset = 0
    while offset < len(data):
        _err, written = win32file.WriteFile(handle, data[offset:offset + MAX_REQUEST_BYTES])
        if written <= 0:
            raise OSError("named pipe write made no progress")
        offset += written


def close_instance(handle: Any, *, disconnect: bool = True) -> None:
    _api, _con, win32file, win32pipe, _sec, _err = _imports()
    if disconnect:
        try:
            win32pipe.DisconnectNamedPipe(handle)
        except Exception:
            pass
    try:
        win32file.CloseHandle(handle)
    except Exception:
        pass


class PipeConnection:
    """Minimal socket-shaped adapter so ``_serve_connection`` runs unchanged."""

    def __init__(self, handle: Any, *, limit: int = MAX_REQUEST_BYTES):
        self.handle = handle
        self._limit = int(limit)
        self._buffer: Optional[bytes] = None

    def settimeout(self, _seconds: Any) -> None:  # the pipe is local and bounded
        return None

    def recv(self, _size: int = MAX_REQUEST_BYTES) -> bytes:
        if self._buffer is not None:
            return b""
        self._buffer = read_request(self.handle, limit=self._limit)
        return self._buffer

    def sendall(self, data: bytes) -> None:
        write_all(self.handle, data)

    def close(self) -> None:
        close_instance(self.handle, disconnect=True)


def refusal_payload(error: str, detail: str) -> bytes:
    return (json.dumps({"ok": False, "error": error, "detail": detail},
                       ensure_ascii=False) + "\n").encode("utf-8")


# ---------------------------------------------------------------------------
# client side
# ---------------------------------------------------------------------------


def _translate_error(exc: Any) -> BaseException:
    code = getattr(exc, "winerror", None)
    if code == 2:  # ERROR_FILE_NOT_FOUND -- no server instance
        return FileNotFoundError(str(exc))
    if code in (121, 1460):  # semaphore timeout / operation timed out
        return TimeoutError(str(exc))
    if code in (109, 232, 233):
        return BrokenPipeError(str(exc))
    if code == 5:  # ERROR_ACCESS_DENIED -- DACL/SID or a non-listening state
        return PermissionError(str(exc))
    return OSError(str(exc))


def _open_client(path: Any, deadline: float) -> Any:
    _api, win32con, win32file, win32pipe, _sec, pywintypes = _imports()
    name = pipe_name_for(path)
    attempt = 0
    while True:
        try:
            return win32file.CreateFile(
                name,
                win32con.GENERIC_READ | win32con.GENERIC_WRITE,
                0, None, win32con.OPEN_EXISTING, 0, None)
        except pywintypes.error as exc:
            code = getattr(exc, "winerror", None)
            # ERROR_PIPE_BUSY: every instance is connected.  Wait inside the
            # caller's deadline instead of failing a healthy-but-busy owner.
            if code == 231 and time.monotonic() < deadline:
                attempt += 1
                time.sleep(min(0.02 * attempt, 0.1))
                continue
            raise _translate_error(exc) from None


def wake_listener(path: Any, *, timeout: float = 1.0) -> Any:
    """Connect to a listening instance so its blocked ``ConnectNamedPipe`` returns.

    Used only when a service stops: a synchronous ``ConnectNamedPipe`` cannot be
    cancelled by closing its handle from another thread, so we satisfy it with a
    local client.  The caller closes the returned handle immediately.
    """

    return _open_client(path, time.monotonic() + max(0.05, float(timeout)))


def call(path: Any, payload: bytes, *, timeout: float, read_bytes: int = CLIENT_READ_BYTES
         ) -> bytes:
    """One request/response round trip on the owner pipe (client)."""

    _api, _con, win32file, _pipe, _sec, pywintypes = _imports()
    deadline = time.monotonic() + max(0.0, float(timeout))
    handle = _open_client(path, deadline)
    try:
        write_all(handle, payload)
        buffer = b""
        while b"\n" not in buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("named pipe read timed out")
            try:
                _err, chunk = win32file.ReadFile(handle, MAX_REQUEST_BYTES)
            except pywintypes.error as exc:
                if getattr(exc, "winerror", None) in (109, 232, 233):
                    break
                raise _translate_error(exc) from None
            if not chunk:
                break
            buffer += chunk
            if len(buffer) > int(read_bytes):
                raise OSError("named pipe response exceeds %d bytes" % int(read_bytes))
        return buffer
    finally:
        try:
            win32file.CloseHandle(handle)
        except Exception:
            pass

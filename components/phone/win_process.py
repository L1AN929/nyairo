#!/usr/bin/env python3
"""Native-Windows process evidence for reclaiming a previous serve generation.

A serve that is killed hard (not through its own ``finally``) can leave its two owner
children alive.  Before a new serve of the *same* root may stop them it must prove custody.
POSIX proves that with ``/proc/<pid>/cmdline`` and ``st_uid``; native Windows has neither.
This module supplies the equivalent, using only the OS APIs (no third-party runtime):

* the full ``argv`` of a pid, read from the process itself with
  ``NtQueryInformationProcess(ProcessCommandLineInformation)`` and split with the OS's own
  ``CommandLineToArgvW`` -- so paths with spaces / quoting are parsed exactly as the child's
  own ``subprocess`` serialised them;
* the owner SID of the same process, read from a token opened on the *same* process handle;
* the process creation time, so a reused pid (created after the generation's marker was
  written) is rejected rather than mistaken for a surviving child;
* termination through that same handle (``TerminateProcess`` + ``WaitForSingleObject``), so
  the pid cannot be re-bound to another process between the proof and the signal.

Only used on Windows; the read helpers are fail-closed (``None`` / ``False``) rather than
raising when the process is gone, unreadable, or of another user.  Crucially,
:func:`probe_process` keeps "gone" and "could not be opened" *apart*: a reclaim decision may
skip a process the OS reports as dead, but must refuse -- never silently skip -- one it simply
could not read.  POSIX callers never touch this.
"""

from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Optional

IS_WINDOWS = os.name == "nt"

# Same helper demo.py already imports for the local-owner identity / liveness projection.
_WORLD_SERVICE = Path(__file__).resolve().parents[1] / "world" / "service"
if str(_WORLD_SERVICE) not in sys.path:
    sys.path.insert(0, str(_WORLD_SERVICE))
import win_owner_pipe  # noqa: E402

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
PROCESS_SYNCHRONIZE = 0x00100000
#: Access requested in the single handle used for proof *and* termination.
RECLAIM_ACCESS = (PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | PROCESS_SYNCHRONIZE)

_PROCESS_COMMAND_LINE_INFORMATION = 60
_TOKEN_QUERY = 0x0008
_TOKEN_USER = 1
_STILL_ACTIVE = 259
_WAIT_OBJECT_0 = 0
_FILETIME_UNIX_EPOCH_OFFSET = 11644473600  # 1601-01-01 -> 1970-01-01, seconds
_MAX_COMMAND_LINE_BYTES = 1 << 20


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", ctypes.c_uint32),
                ("dwHighDateTime", ctypes.c_uint32)]


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort),
                ("MaximumLength", ctypes.c_ushort),
                ("Buffer", ctypes.c_void_p)]


_dll_cache: Optional[dict] = None


def _dlls() -> dict:
    """Load and prototype the Win32/NT entry points once (Windows only)."""

    global _dll_cache
    if _dll_cache is not None:
        return _dll_cache
    if not IS_WINDOWS:
        raise OSError("win_process is Windows-only")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ntdll = ctypes.WinDLL("ntdll")
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel32.CloseHandle.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.GetExitCodeProcess.restype = ctypes.c_int
    kernel32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
    kernel32.GetProcessTimes.restype = ctypes.c_int
    kernel32.GetProcessTimes.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME),
        ctypes.POINTER(_FILETIME), ctypes.POINTER(_FILETIME)]
    kernel32.TerminateProcess.restype = ctypes.c_int
    kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.WaitForSingleObject.restype = ctypes.c_uint32
    kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel32.LocalFree.restype = ctypes.c_void_p
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    ntdll.NtQueryInformationProcess.restype = ctypes.c_long
    ntdll.NtQueryInformationProcess.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
        ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]

    advapi32.OpenProcessToken.restype = ctypes.c_int
    advapi32.OpenProcessToken.argtypes = [
        ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
    advapi32.GetTokenInformation.restype = ctypes.c_int
    advapi32.GetTokenInformation.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
        ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    advapi32.ConvertSidToStringSidW.restype = ctypes.c_int
    advapi32.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]

    shell32.CommandLineToArgvW.restype = ctypes.c_void_p
    shell32.CommandLineToArgvW.argtypes = [
        ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]

    _dll_cache = {"kernel32": kernel32, "ntdll": ntdll,
                  "advapi32": advapi32, "shell32": shell32}
    return _dll_cache


def _split_command_line(command_line: str) -> Optional[list[str]]:
    """Split a Windows command line exactly as the OS does (``CommandLineToArgvW``)."""

    shell32 = _dlls()["shell32"]
    kernel32 = _dlls()["kernel32"]
    argc = ctypes.c_int(0)
    argv = shell32.CommandLineToArgvW(ctypes.c_wchar_p(command_line), ctypes.byref(argc))
    if not argv:
        return None
    try:
        array = ctypes.cast(argv, ctypes.POINTER(ctypes.c_wchar_p))
        return [array[index] for index in range(argc.value)]
    finally:
        kernel32.LocalFree(ctypes.c_void_p(argv))


def _command_line_from_handle(handle) -> Optional[list[str]]:
    ntdll = _dlls()["ntdll"]
    size = ctypes.c_ulong(0)
    ntdll.NtQueryInformationProcess(ctypes.c_void_p(handle),
                                    _PROCESS_COMMAND_LINE_INFORMATION,
                                    None, 0, ctypes.byref(size))
    if not size.value or size.value > _MAX_COMMAND_LINE_BYTES:
        return None
    buffer = ctypes.create_string_buffer(size.value)
    status = ntdll.NtQueryInformationProcess(ctypes.c_void_p(handle),
                                             _PROCESS_COMMAND_LINE_INFORMATION,
                                             buffer, size.value, ctypes.byref(size))
    if status != 0:
        return None
    header = _UNICODE_STRING.from_buffer(buffer)
    if not header.Length or not header.Buffer:
        return None
    raw = ctypes.string_at(header.Buffer, header.Length)
    try:
        command_line = raw.decode("utf-16-le")
    except UnicodeDecodeError:
        return None
    if "\0" in command_line:
        command_line = command_line.split("\0", 1)[0]
    return _split_command_line(command_line)


def _owner_sid_from_handle(handle) -> Optional[str]:
    kernel32 = _dlls()["kernel32"]
    advapi32 = _dlls()["advapi32"]
    token = ctypes.c_void_p()
    if not advapi32.OpenProcessToken(ctypes.c_void_p(handle), _TOKEN_QUERY,
                                     ctypes.byref(token)):
        return None
    try:
        needed = ctypes.c_ulong(0)
        advapi32.GetTokenInformation(token, _TOKEN_USER, None, 0, ctypes.byref(needed))
        if not needed.value:
            return None
        user = ctypes.create_string_buffer(needed.value)
        if not advapi32.GetTokenInformation(token, _TOKEN_USER, user, needed.value,
                                           ctypes.byref(needed)):
            return None
        # TOKEN_USER begins with SID_AND_ATTRIBUTES { PSID Sid; DWORD Attributes; }.
        sid = ctypes.c_void_p.from_buffer(user, 0).value
        if not sid:
            return None
        string_sid = ctypes.c_void_p()
        if not advapi32.ConvertSidToStringSidW(ctypes.c_void_p(sid),
                                               ctypes.byref(string_sid)):
            return None
        try:
            return ctypes.wstring_at(string_sid.value)
        finally:
            if string_sid.value:
                kernel32.LocalFree(ctypes.c_void_p(string_sid.value))
    finally:
        kernel32.CloseHandle(token)


def _filetime_to_epoch(stamp: _FILETIME) -> Optional[float]:
    ticks = (int(stamp.dwHighDateTime) << 32) | int(stamp.dwLowDateTime)
    if ticks == 0:
        return None
    return ticks / 10_000_000.0 - _FILETIME_UNIX_EPOCH_OFFSET


class ProcessEvidence:
    """One open process handle plus the evidence needed to reclaim it safely."""

    def __init__(self, pid: int, handle, *, command_line: Optional[list[str]],
                 owner_sid: Optional[str], created_at: Optional[float]) -> None:
        self.pid = int(pid)
        self.handle = handle
        self.command_line = command_line
        self.owner_sid = owner_sid
        self.created_at = created_at

    def alive(self) -> bool:
        kernel32 = _dlls()["kernel32"]
        code = ctypes.c_uint32(0)
        if not kernel32.GetExitCodeProcess(self.handle, ctypes.byref(code)):
            return False
        return code.value == _STILL_ACTIVE

    def terminate_and_wait(self, timeout: float) -> bool:
        """Terminate *this* handle's process, then wait bounded for it to die.

        ``TerminateProcess`` is the Windows equivalent of a hard stop; the kernel releases
        the dead child's writer fence / authority lease, which is exactly what unblocks the
        new generation.  It is never escalated and never re-resolved by pid.
        """

        kernel32 = _dlls()["kernel32"]
        kernel32.TerminateProcess(self.handle, 1)  # already-exited is fine; wait decides
        milliseconds = max(0, int(float(timeout) * 1000))
        return kernel32.WaitForSingleObject(self.handle, milliseconds) == _WAIT_OBJECT_0

    def close(self) -> None:
        if self.handle:
            try:
                _dlls()["kernel32"].CloseHandle(self.handle)
            except Exception:  # noqa: BLE001 - close is best effort
                pass
            self.handle = None


#: Outcome of :func:`probe_process`.
PROBE_GONE = "gone"            # the OS says no live process owns this pid
PROBE_UNVERIFIED = "denied"    # a process may exist but could not be opened/verified
PROBE_ALIVE = "alive"          # opened; evidence (and its handle) is attached

#: ``OpenProcess`` failures: a missing pid is ``ERROR_INVALID_PARAMETER``; anything else
#: (notably ``ERROR_ACCESS_DENIED = 5`` for another user / a protected process) means the
#: process may well be alive -- it just cannot be opened.
_ERROR_INVALID_PARAMETER = 87


def probe_process(pid, *, access: int = RECLAIM_ACCESS
                  ) -> tuple[str, Optional[ProcessEvidence]]:
    """Classify *pid* for safe reclaim and, when alive, attach its evidence.

    Returns ``(status, evidence)`` where *status* is one of:

    * ``PROBE_GONE`` -- the OS reports no live process owns this pid (``OpenProcess`` fails
      with ``ERROR_INVALID_PARAMETER`` for a non-existent pid, or an opened process already has
      a non-pending exit code).  The caller may skip it.
    * ``PROBE_UNVERIFIED`` -- a process may own this pid but it could not be opened with
      *access* (``ERROR_ACCESS_DENIED``, a protected process, or any other open failure).  The
      caller must **refuse by name**, never treat it as gone.
    * ``PROBE_ALIVE`` -- opened; *evidence* owns the handle and must be ``close``\\ d by the
      caller.

    The default *access* includes ``PROCESS_TERMINATE`` so the same handle both proves custody
    and stops the process, with no second lookup a reused pid could race.
    """

    try:
        value = int(pid)
    except (TypeError, ValueError):
        return PROBE_GONE, None
    if value <= 0:
        return PROBE_GONE, None
    if not IS_WINDOWS:
        return PROBE_UNVERIFIED, None
    kernel32 = _dlls()["kernel32"]
    ctypes.set_last_error(0)
    handle = kernel32.OpenProcess(int(access), False, value)
    if not handle:
        if ctypes.get_last_error() == _ERROR_INVALID_PARAMETER:
            return PROBE_GONE, None
        return PROBE_UNVERIFIED, None
    try:
        code = ctypes.c_uint32(0)
        if (not kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
                or code.value != _STILL_ACTIVE):
            kernel32.CloseHandle(handle)
            return PROBE_GONE, None
        created_at = None
        creation = _FILETIME()
        exit_time = _FILETIME()
        kernel_time = _FILETIME()
        user_time = _FILETIME()
        if kernel32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_time),
                                    ctypes.byref(kernel_time), ctypes.byref(user_time)):
            created_at = _filetime_to_epoch(creation)
        command_line = _command_line_from_handle(handle)
        owner_sid = _owner_sid_from_handle(handle)
        return PROBE_ALIVE, ProcessEvidence(value, handle, command_line=command_line,
                                            owner_sid=owner_sid, created_at=created_at)
    except Exception:  # noqa: BLE001 - a failed probe is "unverified", not "gone"
        try:
            kernel32.CloseHandle(handle)
        except Exception:
            pass
        return PROBE_UNVERIFIED, None


def open_process_evidence(pid) -> Optional[ProcessEvidence]:
    """The open evidence for a live *pid*, or ``None`` if it is gone or unverifiable.

    Prefer :func:`probe_process` whenever the difference matters: ``None`` here folds "no such
    process" together with "could not be opened", which a reclaim decision must not conflate.
    """

    _status, evidence = probe_process(pid)
    return evidence


def process_command_line(pid) -> Optional[list[str]]:
    """The full argv of *pid*, or ``None`` if it cannot be read."""

    _status, evidence = probe_process(pid, access=PROCESS_QUERY_LIMITED_INFORMATION)
    if evidence is None:
        return None
    try:
        return list(evidence.command_line) if evidence.command_line is not None else None
    finally:
        evidence.close()


def process_owner_uid(pid) -> Optional[int]:
    """The local-owner uid projection of *pid*'s user, or ``None``.

    Mirrors :func:`win_owner_pipe.local_owner_uid` so the result is directly comparable to
    the instance's recorded ``local_owner_uid``.
    """

    _status, evidence = probe_process(pid, access=PROCESS_QUERY_LIMITED_INFORMATION)
    if evidence is None:
        return None
    try:
        if not evidence.owner_sid:
            return None
        import hashlib

        digest = hashlib.sha256(evidence.owner_sid.encode("utf-8")).digest()
        projected = int.from_bytes(digest[:4], "big") & 0x7FFFFFFF
        return projected or 1
    finally:
        evidence.close()


__all__ = [
    "IS_WINDOWS",
    "PROBE_ALIVE",
    "PROBE_GONE",
    "PROBE_UNVERIFIED",
    "PROCESS_QUERY_LIMITED_INFORMATION",
    "ProcessEvidence",
    "open_process_evidence",
    "probe_process",
    "process_command_line",
    "process_owner_uid",
]

"""Cross-platform advisory file lock for the Life store's single-writer leases.

POSIX keeps ``fcntl.flock`` unchanged.  Native Windows has neither ``fcntl`` nor
``flock``; the equivalent is ``msvcrt.locking`` on one byte of the same lock
file.  A contended non-blocking lock raises ``OSError`` with ``EACCES`` so the
callers' existing ``errno``-based retry loops work unchanged.

Windows has no shared locks, so a requested shared lock is taken exclusively.
That serialises readers slightly more than POSIX but never weakens single-writer
or durability guarantees.

The lock files themselves never carry data; the NUL byte written before locking
on Windows only gives the byte range something to lock.
"""

from __future__ import annotations

import errno
import os
from typing import Any

try:  # POSIX
    import fcntl
except ImportError:  # native Windows
    fcntl = None
try:  # native Windows
    import msvcrt
except ImportError:  # POSIX
    msvcrt = None


def lock_handle(handle: Any, *, shared: bool = False, blocking: bool = False) -> None:
    if fcntl is not None:
        mode = fcntl.LOCK_SH if shared else fcntl.LOCK_EX
        if not blocking:
            mode |= fcntl.LOCK_NB
        fcntl.flock(handle.fileno(), mode)
        return
    if msvcrt is None:  # pragma: no cover - no file-lock backend at all
        raise OSError(errno.ENOSYS, "no file-lock backend")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write("\0")
        handle.flush()
    handle.seek(0)
    try:
        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        if blocking:
            raise
        raise OSError(errno.EACCES, str(exc)) from exc


def unlock_handle(handle: Any) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

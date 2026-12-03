"""Cross-platform advisory lock for the local Memory store's per-file locks.

POSIX keeps ``fcntl.flock``.  Native Windows has no ``fcntl``/``flock``; the
equivalent is ``msvcrt.locking`` on one byte of the same lock file.  Windows has
no shared locks, so a requested shared lock is taken exclusively (stricter, never
weaker).  The lock files carry no data; the NUL byte only gives the range
something to lock.
"""

from __future__ import annotations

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


def lock(handle: Any, *, shared: bool = False) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        return
    if msvcrt is None:  # pragma: no cover - no file-lock backend at all
        raise OSError("no file-lock backend")
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write("\0")
        handle.flush()
    handle.seek(0)
    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)


def unlock(handle: Any) -> None:
    if fcntl is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        return
    if msvcrt is not None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

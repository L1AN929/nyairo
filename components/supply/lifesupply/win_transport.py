"""Access to the verified same-user Windows pipe transport.

The transport itself lives in ``components/world/service/win_owner_pipe.py`` and was
verified for the World/Body owner: a named pipe whose DACL grants only the current
user, client identity taken from the impersonated token SID (never the request
body), and a deterministic pipe name derived from the configured endpoint path.

Life Supply reuses that module mechanically instead of growing a second copy.  The
module is imported lazily so POSIX never touches ``pywin32``; ``components`` may be
a namespace package, so the one directory that makes the import top-level is added
here and nowhere else.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

IS_WINDOWS = os.name == "nt"

_module = None


def transport():
    """The shared ``win_owner_pipe`` module (imported on first use)."""

    global _module
    if _module is None:
        world_service = Path(__file__).resolve().parents[2] / "world" / "service"
        entry = str(world_service)
        if entry not in sys.path:
            sys.path.insert(0, entry)
        import win_owner_pipe as module

        _module = module
    return _module


def local_owner_uid() -> int:
    """Stable integer projection of the current user (POSIX uid / Windows SID digest)."""

    if os.name == "posix":
        return int(os.getuid())
    return int(transport().local_owner_uid())

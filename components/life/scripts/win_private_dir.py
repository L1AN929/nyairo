"""NTFS private-directory proof for the native Windows Life state root.

POSIX's ``0o700`` check really proves "only this user may traverse/read/write".
Native Windows synthesises ``0o777`` for every directory, so the equivalent
proof is the directory's own DACL, not the mode bits:

* every *effective* allow entry must belong to the current user or to the
  trusted system boundary (``SYSTEM`` / ``Administrators``);
* ``OWNER RIGHTS`` (``S-1-3-4``) is the owner's placeholder, so it counts only
  once the object owner has itself been verified as one of those principals;
* entries with ``INHERIT_ONLY_ACE`` do not apply to the directory itself and are
  not access to it; inherited entries *without* that flag are effective and are
  evaluated normally;
* a NULL DACL (everyone full access) or an unreadable security descriptor is a
  refusal, never a pass.

This module is deliberately read-only: it never calls ``SetNamedSecurityInfo``
or any other ACL writer.  A brand-new directory is created by the caller with
``0o700`` (Python 3.13 gives it a protected DACL); an existing directory is
only inspected, never silently re-secured.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

#: Well-known principals that are part of the trusted system boundary and are
#: present on private NT ACLs created by the OS itself.
SYSTEM_SID = "S-1-5-18"              # NT AUTHORITY\SYSTEM
ADMINISTRATORS_SID = "S-1-5-32-544"  # BUILTIN\Administrators
OWNER_RIGHTS_SID = "S-1-3-4"         # "current owner of the object"

INHERIT_ONLY_ACE = 0x08

# ACE types (winnt.h).  Allow entries grant access; deny/audit entries never do.
_ALLOW_ACE_TYPES = frozenset({0, 4, 5, 9, 11})
_NON_GRANTING_ACE_TYPES = frozenset({1, 2, 3, 6, 7, 8, 10, 12, 13, 14, 15, 16})


class PrivateDirectoryRejected(RuntimeError):
    """The directory cannot be proven private to the current user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _win32security() -> Any:
    # Imported lazily so POSIX never needs pywin32 and module import stays safe.
    import win32security

    return win32security


def current_user_sid_string() -> str:
    """The SID of the user this process runs as (same forensics as the owner pipe)."""

    import win32api

    win32security = _win32security()
    token = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
        return str(win32security.ConvertSidToStringSid(sid))
    finally:
        try:
            token.Close()
        except Exception:  # noqa: BLE001 - closing a token must never mask the refusal
            pass


def _ace_parts(ace: Any) -> tuple[int, int, int, Any]:
    """Normalise ``ACL.GetAce`` into ``(type, flags, mask, sid)``.

    pywin32 returns ``((ace_type, ace_flags), mask, sid[, ...])``; object ACEs
    append their GUID fields, which this check does not need.
    """

    header = ace[0]
    if not isinstance(header, tuple):  # pragma: no cover - defensive for older bindings
        raise PrivateDirectoryRejected("ace_header_unexpected:%s" % type(header).__name__)
    ace_type, ace_flags = int(header[0]), int(header[1])
    return ace_type, ace_flags, int(ace[1]), ace[2]


def inspect_private_directory(path: Path | str, *, own_sid: str | None = None) -> dict[str, Any]:
    """Return a read-only description of *path*, or raise :class:`PrivateDirectoryRejected`.

    The returned mapping is diagnostic only; it never carries a handle to the
    security descriptor and changes nothing on disk.
    """

    win32security = _win32security()
    own = own_sid or current_user_sid_string()
    try:
        descriptor = win32security.GetNamedSecurityInfo(
            str(path),
            win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION | win32security.OWNER_SECURITY_INFORMATION,
        )
    except Exception as exc:  # noqa: BLE001 - unreadable descriptor is fail-closed
        raise PrivateDirectoryRejected(
            "security_descriptor_unreadable:%s" % type(exc).__name__) from exc

    owner_sid_obj = descriptor.GetSecurityDescriptorOwner()
    if owner_sid_obj is None:
        raise PrivateDirectoryRejected("owner_unreadable")
    owner = str(win32security.ConvertSidToStringSid(owner_sid_obj))

    trusted_owners = {own, SYSTEM_SID, ADMINISTRATORS_SID}
    if owner not in trusted_owners:
        raise PrivateDirectoryRejected("owner_not_trusted:%s" % owner)

    # ``OWNER RIGHTS`` resolves to *this* object's owner, which we just proved is a
    # trusted principal, so it is an allowed trustee here.
    allowed = set(trusted_owners)
    allowed.add(OWNER_RIGHTS_SID)

    dacl = descriptor.GetSecurityDescriptorDacl()
    if dacl is None:
        # A NULL DACL grants everyone full control -- the exact opposite of private.
        raise PrivateDirectoryRejected("dacl_absent_grants_everyone")

    violations: set[str] = set()
    effective_allows = 0
    for index in range(dacl.GetAceCount()):
        ace_type, ace_flags, ace_mask, sid_obj = _ace_parts(dacl.GetAce(index))
        if ace_flags & INHERIT_ONLY_ACE:
            # Applies to children only, never to this directory itself.
            continue
        if ace_type in _NON_GRANTING_ACE_TYPES:
            continue
        if ace_type not in _ALLOW_ACE_TYPES:  # pragma: no cover - unknown ACE kind
            raise PrivateDirectoryRejected("unsupported_ace_type:%s" % ace_type)
        if ace_mask == 0:
            continue
        effective_allows += 1
        trustee = str(win32security.ConvertSidToStringSid(sid_obj))
        if trustee not in allowed:
            violations.add(trustee)

    if violations:
        raise PrivateDirectoryRejected(
            "cross_user_access:%s" % ",".join(sorted(violations)))

    return {
        "path": os.fspath(path),
        "owner_sid": owner,
        "current_user_sid": own,
        "effective_allow_entries": effective_allows,
        "allowed_trustees": sorted(allowed),
    }


def assert_private_ntfs_directory(path: Path | str, *, own_sid: str | None = None) -> dict[str, Any]:
    """Convenience wrapper: :func:`inspect_private_directory` (raises on refusal)."""

    return inspect_private_directory(path, own_sid=own_sid)

"""Native Windows equivalence of the POSIX ``0o700`` state-root check.

On POSIX the mode bits prove the state root is private.  Native Windows has no
POSIX mode (``st_mode`` is always ``0o777``), so the proof is the directory's
actual NTFS DACL.  These tests build real directories in a throwaway fixture and
exercise the real ``resolve_state_root`` / ``_fsync_dir`` code paths.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(ROOT), str(ROOT / "components"), str(ROOT / "components" / "life" / "scripts"),
               str(ROOT / "components" / "world" / "scripts"),
               str(ROOT / "components" / "world" / "service")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import activity_continuity as ac  # noqa: E402
import life_runtime_production as lrp  # noqa: E402
import win_private_dir as wpd  # noqa: E402

USERS_SID = "S-1-5-32-545"
SYSTEM_SID = "S-1-5-18"
ADMINISTRATORS_SID = "S-1-5-32-544"


def _win():
    import win32security

    return win32security


def _sid(sid_string: str):
    return _win().ConvertStringSidToSid(sid_string)


def _fingerprint(path: Path):
    """Everything the check reads: protection bit, owner, and every ACE."""

    win32security = _win()
    descriptor = win32security.GetNamedSecurityInfo(
        str(path), win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION | win32security.OWNER_SECURITY_INFORMATION)
    control, _revision = descriptor.GetSecurityDescriptorControl()
    dacl = descriptor.GetSecurityDescriptorDacl()
    entries = []
    if dacl is not None:
        for index in range(dacl.GetAceCount()):
            ace = dacl.GetAce(index)
            entries.append((tuple(ace[0]), int(ace[1]),
                            str(win32security.ConvertSidToStringSid(ace[2]))))
    owner = descriptor.GetSecurityDescriptorOwner()
    owner_text = str(win32security.ConvertSidToStringSid(owner)) if owner else None
    return (bool(control & win32security.SE_DACL_PROTECTED), owner_text, tuple(entries))


def _set_dacl(path: Path, entries) -> None:
    """Set a protected explicit DACL on a throwaway fixture directory.

    ``entries`` is ``(mask, sid_string, flags_or_None)`` tuples.  This only ever
    touches directories created inside the test fixture, never a real object.
    """

    win32security = _win()
    import win32con

    acl = win32security.ACL()
    for mask, sid_string, flags in entries:
        if flags is None:
            acl.AddAccessAllowedAce(win32security.ACL_REVISION, mask, _sid(sid_string))
        else:
            acl.AddAccessAllowedAceEx(win32security.ACL_REVISION, flags, mask, _sid(sid_string))
    win32security.SetNamedSecurityInfo(
        str(path), win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION
        | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, acl, None)


@unittest.skipIf(os.name != "nt", "NTFS DACL checks only run on native Windows")
class WindowsPrivateStateRootTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="win-private-state-"))
        self.own = wpd.current_user_sid_string()

    def _root(self, name: str) -> Path:
        return self.base / name

    def test_a_brand_new_root_is_created_private_and_accepted(self):
        root = self._root("state-new")
        resolved = lrp.resolve_state_root(root, install_root=self.base)
        self.assertEqual(resolved, root.resolve())
        self.assertTrue(root.is_dir())
        info = wpd.inspect_private_directory(root)
        self.assertEqual(info["owner_sid"], self.own)
        self.assertGreaterEqual(info["effective_allow_entries"], 1)
        # The owner never appears with a cross-user trustee.
        self.assertNotIn(USERS_SID, info["allowed_trustees"])

    def test_an_existing_private_root_is_accepted(self):
        root = self._root("state-existing")
        os.mkdir(root, 0o700)
        self.assertEqual(lrp.resolve_state_root(root, install_root=self.base), root.resolve())

    def test_a_cross_user_acl_is_refused_and_not_rewritten(self):
        root = self._root("state-shared")
        root.mkdir()
        _set_dacl(root, [
            (0x1F01FF, self.own, None),
            (0x1F01FF, SYSTEM_SID, None),
            (0x1F01FF, ADMINISTRATORS_SID, None),
            (0x1201BF, USERS_SID, None),  # BUILTIN\Users: read+write
        ])
        before = _fingerprint(root)
        with self.assertRaises(lrp.ProductionRootRejected) as caught:
            lrp.resolve_state_root(root, install_root=self.base)
        self.assertIn("cross_user_access", str(caught.exception))
        # "Existing directory: never silently rewritten." The whole DACL is byte-for-byte
        # the same before and after the refusal.
        self.assertEqual(_fingerprint(root), before)

    def test_inherit_only_entries_are_not_effective_on_the_directory(self):
        root = self._root("state-inherit-only")
        root.mkdir()
        win32security = _win()
        _set_dacl(root, [
            (0x1F01FF, self.own, None),
            (0x1F01FF, SYSTEM_SID, None),
            (0x1F01FF, ADMINISTRATORS_SID, None),
            # Applies to children only, so it grants no access to this directory itself.
            (0x1201BF, USERS_SID,
             win32security.INHERIT_ONLY_ACE
             | win32security.CONTAINER_INHERIT_ACE
             | win32security.OBJECT_INHERIT_ACE),
        ])
        self.assertEqual(lrp.resolve_state_root(root, install_root=self.base), root.resolve())

    def test_inherited_but_effective_cross_user_entry_is_refused(self):
        root = self._root("state-inherited")
        root.mkdir()
        win32security = _win()
        _set_dacl(root, [
            (0x1F01FF, self.own, None),
            # Inherited from the parent *and* effective on this object (no INHERIT_ONLY):
            # inheritance is recognised, not used as an excuse to skip the entry.
            (0x1201BF, USERS_SID,
             win32security.INHERITED_ACE
             | win32security.CONTAINER_INHERIT_ACE
             | win32security.OBJECT_INHERIT_ACE),
        ])
        with self.assertRaises(lrp.ProductionRootRejected) as caught:
            lrp.resolve_state_root(root, install_root=self.base)
        self.assertIn(USERS_SID, str(caught.exception))

    def test_a_null_dacl_is_refused(self):
        root = self._root("state-null-dacl")
        root.mkdir()
        win32security = _win()
        win32security.SetNamedSecurityInfo(
            str(root), win32security.SE_FILE_OBJECT,
            win32security.DACL_SECURITY_INFORMATION
            | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
            None, None, None, None)
        with self.assertRaises(lrp.ProductionRootRejected) as caught:
            lrp.resolve_state_root(root, install_root=self.base)
        self.assertIn("dacl_absent", str(caught.exception))

    def test_an_unreadable_security_descriptor_is_refused(self):
        missing = self._root("does-not-exist")
        with self.assertRaises(wpd.PrivateDirectoryRejected) as caught:
            wpd.inspect_private_directory(missing)
        self.assertIn("security_descriptor_unreadable", str(caught.exception))

    def test_the_posix_branch_still_requires_exact_0o700(self):
        # Negative control: narrowing the Windows branch must not weaken POSIX.  This is the
        # exact rule the POSIX branch still applies (0o777/0o755 fail, 0o700 passes).
        self.assertTrue(lrp._posix_mode_is_private(0o700))
        self.assertFalse(lrp._posix_mode_is_private(0o777))
        self.assertFalse(lrp._posix_mode_is_private(0o755))
        self.assertFalse(lrp._posix_mode_is_private(0o770))


class FsyncDirTests(unittest.TestCase):
    def test_native_windows_directory_fsync_is_a_noop(self):
        if os.name != "nt":
            self.skipTest("native Windows branch")
        with tempfile.TemporaryDirectory() as temp:
            ac._fsync_dir(Path(temp))  # must not raise

    def test_posix_fsync_errors_propagate(self):
        # With the POSIX branch selected, an error opening the directory is *not*
        # swallowed -- the durability failure reaches the caller again.
        with tempfile.TemporaryDirectory() as temp:
            missing = Path(temp) / "missing"
            with mock.patch.object(ac.os, "name", "posix"):
                with self.assertRaises(OSError):
                    ac._fsync_dir(missing)


if __name__ == "__main__":
    unittest.main()

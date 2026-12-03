#!/usr/bin/env python3
"""Interrupted first daily prepare on native Windows must be retryable.

Reproduces the v0.9.2 candidate failure: the desktop start deadline kills
``nyairo_day.py start`` while ``demo.prepare_demo`` is still creating the first
instance.  The root is left with ``logs/phone/run/world-package/supply`` but no
``instance.json``; the next open used to refuse forever with ``ROOT_NOT_EMPTY``.

These tests pin the admission boundary only (no real Supply/World is started):

* an interrupted root that *this entry* marked before preparing is moved aside
  intact, and the same entry can prepare again;
* a foreign/adopted/unknown non-empty root (no marker) is still refused and left
  byte-identical;
* a live first prepare for the same root is refused without touching it.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "components" / "world" / "service"),
              str(ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)


def _entry():
    return importlib.import_module("nyairo_day")


def _tree(root: Path) -> list[str]:
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


@unittest.skipUnless(os.name == "nt", "native Windows recovery only")
class FirstPrepareRecoveryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="nyairo-first-prepare-"))
        self.root = self.base / "day"

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.base, ignore_errors=True)

    def _partial_root(self) -> None:
        for relative in ("run", "logs", "phone", "world-package", "supply"):
            (self.root / relative).mkdir(parents=True, exist_ok=True)
        (self.root / "logs" / "supply.log").write_text("supply start\n", encoding="utf-8")

    def _rewrite_marker(self, **fields) -> Path:
        entry = _entry()
        marker = entry._first_prepare_marker_path(self.root)
        record = json.loads(marker.read_text(encoding="utf-8"))
        record.update(fields)
        marker.write_text(json.dumps(record), encoding="utf-8")
        return marker

    def test_unknown_nonempty_root_is_refused_and_preserved(self) -> None:
        entry = _entry()
        self._partial_root()
        before = _tree(self.root)

        with self.assertRaises(RuntimeError) as caught:
            entry._admit_prepare_root(self.root)

        self.assertEqual(str(caught.exception), "ROOT_NOT_EMPTY")
        self.assertEqual(_tree(self.root), before)
        self.assertFalse(entry._first_prepare_marker_path(self.root).exists())

    def test_interrupted_owned_prepare_is_quarantined_and_retryable(self) -> None:
        entry = _entry()
        self._partial_root()
        entry._begin_first_prepare(self.root)
        # The owning start process was killed: its pid is no longer alive.
        marker = self._rewrite_marker(pid=2**31 - 1, stage="prepare")
        before = _tree(self.root)

        recovered = entry._admit_prepare_root(self.root)

        self.assertIsNotNone(recovered)
        assert recovered is not None
        self.assertFalse(self.root.exists())
        self.assertEqual(recovered.parent, self.root.parent)  # sibling, same volume
        self.assertEqual(_tree(recovered), before)             # scene preserved
        self.assertFalse(marker.exists())                      # transaction closed
        self.assertIsNone(entry._admit_prepare_root(self.root))  # retry admitted

    def test_live_first_prepare_is_refused_without_touching(self) -> None:
        entry = _entry()
        self._partial_root()
        sleeper = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            entry._begin_first_prepare(self.root)
            self._rewrite_marker(pid=sleeper.pid)
            before = _tree(self.root)

            with self.assertRaises(RuntimeError) as caught:
                entry._admit_prepare_root(self.root)

            self.assertTrue(str(caught.exception).startswith("FIRST_PREPARE_IN_PROGRESS"))
            self.assertEqual(_tree(self.root), before)
        finally:
            sleeper.terminate()
            try:
                sleeper.wait(timeout=10)
            except subprocess.TimeoutExpired:
                sleeper.kill()

    def test_marker_for_another_root_does_not_authorize_a_move(self) -> None:
        entry = _entry()
        self._partial_root()
        entry._begin_first_prepare(self.base / "other")
        before = _tree(self.root)

        with self.assertRaises(RuntimeError) as caught:
            entry._admit_prepare_root(self.root)

        self.assertEqual(str(caught.exception), "ROOT_NOT_EMPTY")
        self.assertEqual(_tree(self.root), before)


if __name__ == "__main__":
    unittest.main()

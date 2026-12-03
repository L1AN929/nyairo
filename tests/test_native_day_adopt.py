#!/usr/bin/env python3
"""``nyairo_day.py adopt``: explicit binding of one migrated offline snapshot.

The source is a frozen on-disk volume set (evidence/controls/authority/floor + the world
state the owner actually wrote); the target is a brand-new root.  These tests pin:

* the source is verified before anything is written (frozen, world id matches the explicit
  package, Memory governance chain healthy);
* a non-empty/existing/running target is refused and left byte-identical;
* a successful adopt restores the cafe location and the M0/controls/authority chain into the
  target's own binding, with no WSL path or endpoint copied over;
* re-importing into the adopted target is refused and changes nothing.

A lightweight ``prepare_target`` stands in for the real ``_ensure_instance`` so the test never
starts Supply/World; the real path is exercised by the smoke run, not here.
"""

from __future__ import annotations

import importlib
import json
import sqlite3
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (str(ROOT), str(ROOT / "components"),
              str(ROOT / "components" / "life" / "scripts"),
              str(ROOT / "scripts")):
    if entry not in sys.path:
        sys.path.insert(0, entry)

GENESIS_DIGEST = sha256(b"nyairo-memory-authority-v1").hexdigest()
PACKAGE = "daily_neighborhood_v1"


def _entry():
    return importlib.import_module("nyairo_day")


def _package_dir() -> Path:
    from components.phone import demo

    return demo.resolve_world_package(PACKAGE)


def _make_evidence(path: Path, owner: str = "chiyo") -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
        CREATE TABLE evidence_events (
            event_id TEXT PRIMARY KEY,
            occurred_at TEXT NOT NULL,
            memory_owner TEXT NOT NULL,
            source_origin TEXT NOT NULL,
            delivery_status TEXT NOT NULL,
            epistemic_role TEXT NOT NULL,
            speaker TEXT NOT NULL,
            content TEXT NOT NULL,
            conversation_id TEXT NOT NULL,
            turn_id TEXT NOT NULL,
            primary_source_ref_id TEXT NOT NULL,
            source_refs_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            payload_erased INTEGER NOT NULL DEFAULT 0,
            erased_at TEXT,
            CHECK (
                (source_origin='USER_VISIBLE_INPUT'
                 AND delivery_status='RECEIVED'
                 AND epistemic_role='OBSERVED_EXTERNAL_EXPRESSION'
                 AND speaker='user')
                OR
                (source_origin='CHIYO_VISIBLE_OUTPUT'
                 AND delivery_status='DELIVERED'
                 AND epistemic_role='SELF_EXPRESSION'
                 AND speaker='chiyo')
                OR
                (source_origin='LIFE_VERIFIED_OUTCOME'
                 AND delivery_status='VERIFIED'
                 AND epistemic_role='VERIFIED_EXECUTION_OUTCOME'
                 AND speaker='chiyo')
            )
        );
        """
    )
    con.execute(
        "INSERT INTO evidence_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        ("ev-1", "2026-12-02T07:49:59+00:00", owner, "LIFE_VERIFIED_OUTCOME",
         "VERIFIED", "VERIFIED_EXECUTION_OUTCOME", "chiyo",
         "记忆迁移验收：在凪浦收起海边旧日历 R7。",
         "life:chiyo", "fixture:r7", "fixture:r7", "[]",
         "2026-12-02T07:49:59+00:00", 0, None))
    con.commit()
    con.close()


def _make_controls(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE memory_controls(
            operation_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
            conversation TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('DELETE','CORRECT')),
            target_event TEXT NOT NULL, replacement_event TEXT,
            fingerprint TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE memory_erasures(
            operation_id TEXT PRIMARY KEY, owner TEXT NOT NULL,
            conversation TEXT NOT NULL, event_ids_json TEXT NOT NULL,
            barrier_seq INTEGER NOT NULL, fingerprint TEXT NOT NULL,
            result_json TEXT NOT NULL, created_at TEXT NOT NULL);
        """
    )
    con.commit()
    con.close()


def _make_authority(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE authority_records(
            seq INTEGER PRIMARY KEY, operation_id TEXT NOT NULL UNIQUE,
            owner TEXT NOT NULL, conversation TEXT NOT NULL,
            target_event TEXT NOT NULL, turn_id TEXT,
            blocked_event_ids TEXT NOT NULL,
            blocked_sources_json TEXT NOT NULL DEFAULT '[]',
            fingerprint TEXT NOT NULL, created_at TEXT NOT NULL, digest TEXT NOT NULL);
        CREATE TABLE authority_head(
            id INTEGER PRIMARY KEY CHECK(id=1), seq INTEGER NOT NULL, digest TEXT NOT NULL);
        """
    )
    con.execute("INSERT INTO authority_head VALUES (1, 0, ?)", (GENESIS_DIGEST,))
    con.commit()
    con.close()


def _build_source(root: Path, *, world_id: str = PACKAGE, place_id: str = "cafe",
                  area_id: str = "bar", owner: str = "chiyo") -> dict[str, Path]:
    day = root / "day"
    one_day = day / "one-day"
    memory = one_day / "life" / "memory"
    memory.mkdir(parents=True)
    authority_dir = root / "day-memory-authority"
    authority_dir.mkdir(parents=True)
    paths = {
        "evidence": memory / "evidence.db",
        "controls": memory / "controls.db",
        "authority": authority_dir / "authority.db",
        "floor": authority_dir / "authority.db.floor.json",
        "world_state": one_day / "world-home" / "data" / "world" / "world_state.json",
        "world_timeline": one_day / "world-home" / "data" / "world" / "world_timeline.json",
    }
    _make_evidence(paths["evidence"], owner)
    _make_controls(paths["controls"])
    _make_authority(paths["authority"])
    paths["floor"].write_text(json.dumps({
        "head_digest": GENESIS_DIGEST, "seq": 0,
        "updated_at": "2026-12-02T07:49:03+00:00"}), encoding="utf-8")
    paths["world_state"].parent.mkdir(parents=True, exist_ok=True)
    paths["world_state"].write_text(json.dumps({
        "facts": [], "location": {"area_id": area_id, "place_id": place_id},
        "revision": 5, "scene": {"revision": 5, "scene_id": "%s.%s" % (place_id, area_id)},
        "schema_version": "world.foundation.v0", "timezone": "Asia/Tokyo",
        "world_id": world_id}), encoding="utf-8")
    paths["world_timeline"].write_text(json.dumps({
        "processes": [], "revision": 1, "schema_version": "world.timeline.v1",
        "world_id": world_id}), encoding="utf-8")
    # A migrated WSL root records absolute WSL paths; the adopt entry must never use them.
    (one_day / "instance.json").write_text(json.dumps({
        "schema_version": "life.one_day.v1",
        "environment": {
            "NYA02_MEMORY_DB": "/tmp/nyairo-wsl/day/one-day/life/memory/evidence.db",
            "NYA02_MEMORY_CONTROLS_DB": "/tmp/nyairo-wsl/day/one-day/life/memory/controls.db",
            "NYA02_MEMORY_AUTHORITY_DB": "/tmp/nyairo-wsl/day-memory-authority/authority.db",
            "NYA02_MEMORY_AUTHORITY_MIN_SEQ": "0",
            "NYA02_MEMORY_SUBJECT": owner,
            "CHIYO_WORLD_HOME": "/tmp/nyairo-wsl/day/one-day/world-home",
        },
    }, ensure_ascii=False), encoding="utf-8")
    return paths


def _fake_prepare(target: Path, *, world_id: str = PACKAGE, owner: str = "chiyo"):
    """Create the layout ``_ensure_instance`` would leave, without starting a service."""

    def prepare() -> dict:
        entry = _entry()
        target.mkdir(parents=True)
        (target / "run").mkdir()
        (target / "one-day" / "life" / "memory").mkdir(parents=True)
        world_home = target / "one-day" / "world-home"
        (world_home / "data" / "world").mkdir(parents=True)
        authority = target.parent / (target.name + "-memory-authority") / "authority.db"
        authority.parent.mkdir(parents=True)
        evidence = target / "one-day" / "life" / "memory" / "evidence.db"
        controls = target / "one-day" / "life" / "memory" / "controls.db"
        environment = {
            "NYA02_MEMORY_DB": str(evidence),
            "NYA02_MEMORY_CONTROLS_DB": str(controls),
            "NYA02_MEMORY_AUTHORITY_DB": str(authority),
            "NYA02_MEMORY_AUTHORITY_MIN_SEQ": "0",
            "NYA02_MEMORY_SUBJECT": owner,
            "CHIYO_WORLD_HOME": str(world_home),
        }
        (target / "one-day" / "instance.json").write_text(json.dumps({
            "schema_version": "life.one_day.v1", "environment": environment,
            "world_home": str(world_home), "world_id": world_id,
        }), encoding="utf-8")
        (target / "instance.json").write_text(json.dumps({
            "schema_version": "phone.instance.v1", "kind": "phone_local_instance",
            "root": str(target), "world_home": str(world_home),
            "supply_socket": str(target / "run" / "supply.sock"),
            "private_items_artifact_id": "priv", "artifact_grant_id": "grant",
            "workspace_id": "ws", "subject": owner, "world_id": world_id,
        }), encoding="utf-8")
        (target / "run" / entry.MANAGED_NAME).write_text(json.dumps({
            "schema": entry.SCHEMA_MANAGED,
            "world_package": {"world_id": world_id},
        }), encoding="utf-8")
        for path in (evidence, controls, authority):
            path.write_bytes(b"fresh-empty-placeholder")
        return {"ok": True, "created": True, "config": {}}

    return prepare


def _tree_bytes(root: Path) -> dict[str, bytes]:
    return {str(path.relative_to(root)): path.read_bytes()
            for path in sorted(root.rglob("*")) if path.is_file()}


class AdoptRefusalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.entry = _entry()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        self.paths = _build_source(self.source)
        self.package = _package_dir()

    def test_non_empty_target_is_untouched(self) -> None:
        target = self.base / "target"
        target.mkdir()
        (target / "keep.txt").write_text("do not touch", encoding="utf-8")
        before = _tree_bytes(target)
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, target, str(self.package),
                                       prepare_target=_fake_prepare(target))
        self.assertTrue(str(caught.exception).startswith("ADOPT_TARGET_NOT_EMPTY"))
        self.assertEqual(_tree_bytes(target), before)

    def test_unknown_world_package_is_refused(self) -> None:
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, target, str(self.base / "no-such-package"))
        self.assertTrue(str(caught.exception).startswith("WORLD_PACKAGE_MISSING"))
        self.assertFalse(target.exists())

    def test_world_id_mismatch_is_refused(self) -> None:
        other = self.base / "other-source"
        _build_source(other, world_id="somewhere_else")
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(other, target, str(self.package))
        self.assertTrue(str(caught.exception).startswith("ADOPT_WORLD_ID_MISMATCH"))
        self.assertFalse(target.exists())

    def test_wal_sidecar_means_source_is_not_frozen(self) -> None:
        Path(str(self.paths["evidence"]) + "-wal").write_bytes(b"live")
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, target, str(self.package))
        self.assertTrue(str(caught.exception).startswith("ADOPT_SOURCE_NOT_FROZEN"))
        self.assertFalse(target.exists())

    def test_running_source_record_is_refused(self) -> None:
        (self.source / "day" / "run").mkdir(parents=True)
        (self.source / "day" / "run" / self.entry.RECORD_NAME).write_text(
            json.dumps({"status": "RUNNING", "pid": 1}), encoding="utf-8")
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, target, str(self.package))
        self.assertTrue(str(caught.exception).startswith("ADOPT_SOURCE_MAY_BE_RUNNING"))
        self.assertFalse(target.exists())

    def test_unhealthy_source_memory_is_refused_before_any_target_write(self) -> None:
        self.paths["evidence"].write_bytes(b"not a sqlite database")
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, target, str(self.package))
        self.assertTrue(str(caught.exception).startswith("ADOPT_MEMORY_UNHEALTHY"))
        self.assertFalse(target.exists())

    def test_owner_mismatch_is_refused(self) -> None:
        other = self.base / "other-owner"
        _build_source(other, owner="someone")
        target = self.base / "target"
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(other, target, str(self.package),
                                       prepare_target=_fake_prepare(target))
        self.assertTrue(str(caught.exception).startswith("ADOPT_MEMORY_OWNER_MISMATCH"))


class AdoptSuccessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.entry = _entry()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        self.paths = _build_source(self.source)
        self.package = _package_dir()
        self.target = self.base / "target"

    def test_adopts_cafe_and_memory_chain_into_the_new_root(self) -> None:
        prepare = _fake_prepare(self.target)
        report = self.entry._adopt_snapshot(self.source, self.target, str(self.package),
                                            prepare_target=prepare)
        self.assertTrue(report["ok"])
        self.assertEqual(report["status"], "ADOPTED")
        self.assertEqual(report["world"]["place_id"], "cafe")
        self.assertEqual(report["world"]["area_id"], "bar")
        self.assertEqual(report["world"]["revision"], 5)
        self.assertEqual(report["world"]["world_id"], PACKAGE)
        self.assertEqual(report["memory"]["status"], "READY")
        self.assertEqual(report["memory"]["life_outcomes"], 1)
        self.assertEqual(report["memory"]["authority_seq"], 0)
        self.assertTrue(report["memory"]["authority_healthy"])
        # Byte-for-byte restore of the verified originals, under the target's own paths.
        self.assertEqual(Path(report["memory"]["database"]).read_bytes(),
                         self.paths["evidence"].read_bytes())
        self.assertEqual(Path(report["memory"]["controls_database"]).read_bytes(),
                         self.paths["controls"].read_bytes())
        self.assertEqual(Path(report["memory"]["authority_database"]).read_bytes(),
                         self.paths["authority"].read_bytes())
        restored_state = json.loads(Path(report["restored"][4]).read_text(encoding="utf-8"))
        self.assertEqual(restored_state["location"]["place_id"], "cafe")
        # The migrated WSL paths never reach the target binding.
        environment = json.loads(
            (self.target / "one-day" / "instance.json").read_text(encoding="utf-8"))["environment"]
        for value in environment.values():
            self.assertNotIn("/tmp/nyairo-wsl", str(value))

    def test_importing_again_into_the_adopted_target_changes_nothing(self) -> None:
        prepare = _fake_prepare(self.target)
        self.entry._adopt_snapshot(self.source, self.target, str(self.package),
                                   prepare_target=prepare)
        before = _tree_bytes(self.target)
        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, self.target, str(self.package))
        self.assertTrue(str(caught.exception).startswith("ADOPT_TARGET_EXISTS")
                        or str(caught.exception).startswith("ADOPT_TARGET_NOT_EMPTY"))
        self.assertEqual(_tree_bytes(self.target), before)

    def test_failed_prepare_leaves_the_source_untouched(self) -> None:
        before = _tree_bytes(self.source)

        def failing() -> dict:
            return {"ok": False, "created": True, "reason": "MEMORY_NOT_READY"}

        with self.assertRaises(RuntimeError) as caught:
            self.entry._adopt_snapshot(self.source, self.target, str(self.package),
                                       prepare_target=failing)
        self.assertTrue(str(caught.exception).startswith("ADOPT_TARGET_PREPARE_FAILED"))
        self.assertEqual(_tree_bytes(self.source), before)


if __name__ == "__main__":
    unittest.main()

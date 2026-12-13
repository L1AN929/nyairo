#!/usr/bin/env python3
"""0.3 Ch.33/37 — 口渴时手边真有一杯能喝的，喝到的才是真解渴。

同一实例口渴（在 ``CONSUME_NEED_MIN_LEVEL`` 之上、还没到急性照料线）时，日常候选
把**当前真的够得着的**饮品作为普通选项递上来；它可以被暂缓，暂缓不改变任何身体或
物件。真的喝下一份，才同时改变杯里剩下的量（``portions_left``）和 Body 的口渴；
同一决定重放只记一次。

空杯（份数已喝完）或被带走/换了地方之后，旧选项再递上来也换不到身体改善：世界层
据实拒绝，Body 一分为不动。本域复用既有的真实 Body owner
（``somatic_comfort_view.apply_lived_needs_relief`` 经由
``pending_body_reliefs`` 回执桥），不另造水量或口渴机制。

Run (WSL): ``python -B -m unittest tests.test_daily_body_drink_when_thirsty -v``.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-20T09:00:00+08:00"
T_MID_WALK = "2026-11-20T09:07:00+08:00"
T_ARRIVE_STORE = "2026-11-20T09:14:00+08:00"
T_DEPART_HOME = "2026-11-20T09:30:00+08:00"
T_ARRIVE_HOME = "2026-11-20T09:50:00+08:00"

DRINK_ID = "water_bottle_01"
DRINK_LABEL = "柠檬水"
DRINK_CAP = "sip_water"
DRINK_REF = f"v08_matter:use:{DRINK_ID}:{DRINK_CAP}"
THIRST_RELIEF = 0.30


class _DrinkBase(unittest.TestCase):
    thirst: float = 0.66

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="daily-drink-")
        self.root = Path(self._tmp.name)
        self.day_root = self.root / "day"
        self.world_home = self.root / "world_home"
        self.day_root.mkdir(parents=True, exist_ok=True)
        self.world_home.mkdir(parents=True, exist_ok=True)
        self.body_dir = self.world_home / "data" / "body"
        self.body_dir.mkdir(parents=True, exist_ok=True)
        self._write_instance()
        self._write_body(self.thirst)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real instance / real Body owner state -------------------------------
    def _write_instance(self) -> None:
        (self.day_root / "instance.json").write_text(
            json.dumps(
                {
                    "root": str(self.day_root),
                    "world_home": str(self.world_home),
                    "subject": "daily_drink_subject",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def _write_body(self, thirst: float) -> None:
        prof = bln.build_profile(
            hunger=0.30, thirst=thirst, toilet=0.10, body_id="body_daily_drink"
        )
        bln.save_profile(self.body_dir, prof)
        (self.body_dir / "runtime.json").write_text(
            json.dumps(
                {
                    "schema_version": "body.runtime.v2",
                    "kind": "body_runtime_state",
                    "runtime_version": "embodiment.runtime.v1",
                    "body_id": "body_daily_drink",
                    "version": 1,
                    "valid_from": T0,
                    "last_advanced_at": T0,
                    "somatic": {
                        "fatigue": 0.15,
                        "activation": 0.50,
                        "comfort": 0.70,
                        "sensory_load": 0.10,
                        "tension": 0.15,
                        "warmth": 0.50,
                    },
                    "recovery": {
                        "state": "inactive",
                        "started_at": None,
                        "last_advanced_at": None,
                        "mode": None,
                        "progress": 0.0,
                        "trend": "stalled",
                    },
                    "signal_latch": {},
                    "lived_needs": bln.initial_state(prof),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def levels(self) -> dict[str, float]:
        rt = json.loads((self.body_dir / "runtime.json").read_text(encoding="utf-8"))
        return dict(rt["lived_needs"]["levels"])

    def thirst_level(self) -> float:
        return float(self.levels()["thirst"])

    def relief_transitions(self) -> list[dict[str, Any]]:
        """Every real Body transition written by the LIVED_NEED_RELIEF cause."""

        path = self.body_dir / "transitions.jsonl"
        if not path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and str(row.get("cause_class") or "") == "LIVED_NEED_RELIEF":
                rows.append(row)
        return rows

    # -- real matter introduction / daily scan -------------------------------
    def introduce_drink(self, *, portions: int = 2, target: str = "home_staging_corner") -> None:
        receipt = engine.compose_open_act(
            self.day_root,
            {
                "intent_cn": f"把{DRINK_LABEL}放到手边",
                "steps": [
                    {
                        "op": "INTRODUCE_ITEM",
                        "object_id": DRINK_ID,
                        "label_cn": DRINK_LABEL,
                        "item_kind": "drink",
                        "target_parent_id": target,
                        "portions": portions,
                        "use_profile": {
                            "capabilities": [
                                {
                                    "capability_id": DRINK_CAP,
                                    "kind": "consume",
                                    "need_effects": {"thirst": THIRST_RELIEF},
                                }
                            ]
                        },
                    }
                ],
            },
            now_iso=T0,
        )
        self.assertEqual(receipt["status"], "applied", receipt)

    def collect(self, *, now: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.day_root, now_iso=now)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def refs(self, collected: dict) -> list[str]:
        return [str(desc.get("source_ref") or "") for desc in self.descriptors(collected)]

    def descriptor(self, collected: dict, ref: str = DRINK_REF) -> dict:
        for desc in self.descriptors(collected):
            if str(desc.get("source_ref") or "") == ref:
                return desc
        raise AssertionError(f"missing candidate {ref!r} in {self.refs(collected)}")

    def event(self, collected: dict, *, decision_id: str, ref: str = DRINK_REF) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.day_root, event, now_iso=now)

    def state(self) -> dict:
        return engine._read_state_zero_write(self.day_root)

    def drink(self) -> dict:
        return self.state()["matter_objects"][DRINK_ID]


class DrinkWhenThirstyTest(_DrinkBase):
    def test_01_thirsty_offers_a_real_reachable_drink_and_does_not_drink_for_her(self) -> None:
        self.introduce_drink(portions=2)

        collected = self.collect()
        self.assertIn(DRINK_REF, self.refs(collected))
        desc = self.descriptor(collected)
        self.assertEqual(desc.get("availability_basis"), "MATTER_USE_PROFILE_CONSUME")
        self.assertEqual(desc["open_act_payload"]["steps"], [
            {"op": "USE_OBJECT", "object_id": DRINK_ID, "capability_id": DRINK_CAP, "portions": 1}
        ])
        self.assertIn(DRINK_LABEL, str(desc.get("title_hint") or ""))

        # Merely being offered a drink relieves nothing: she may leave it.
        self.assertEqual(self.drink()["portions_left"], 2, self.drink())
        self.assertFalse(self.drink()["consumed"])
        self.assertAlmostEqual(self.thirst_level(), 0.66, places=4)
        self.assertEqual(self.state().get("pending_body_reliefs") or [], [])

        # A second scan is still only an offer.
        again = self.collect(now=T0)
        self.assertIn(DRINK_REF, self.refs(again))
        self.assertEqual(self.drink()["portions_left"], 2)
        self.assertAlmostEqual(self.thirst_level(), 0.66, places=4)

    def test_02_one_real_portion_changes_amount_and_thirst_and_retry_counts_once(self) -> None:
        self.introduce_drink(portions=2)

        collected = self.collect()
        first = self.event(collected, decision_id="drink-one-portion")
        settled = self.settle(first)

        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(settled["details"]["v08_matter_body_sync"]["status"], "synced", settled)
        step = settled["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["op"], "CONSUME_PORTION")
        self.assertEqual(step["portions_consumed"], 1)
        self.assertEqual(step["portions_left"], 1)
        self.assertTrue(step["counted_as_intake"])
        self.assertEqual(step["need_effects"], {"thirst": THIRST_RELIEF})
        self.assertTrue(step["body_receipt_id"])

        self.assertEqual(self.drink()["portions_left"], 1)
        self.assertFalse(self.drink()["consumed"])
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        # Replaying the very same decision must not deduct or relieve twice.
        replay = self.settle(first)
        self.assertEqual(replay["status"], "APPLIED", replay)
        self.assertEqual(self.drink()["portions_left"], 1)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

    def test_03_empty_cup_old_option_cannot_improve_the_body_again(self) -> None:
        self.introduce_drink(portions=1)

        # A real option that was formed while the cup still had something in it.
        home = self.collect()
        old = self.event(home, decision_id="old-drink-option")

        # She really finishes it through another, separate act.
        emptied = engine.compose_open_act(
            self.day_root,
            {
                "intent_cn": f"喝掉{DRINK_LABEL}",
                "operation_key": "empty-the-cup-for-real",
                "steps": [{"op": "CONSUME_PORTION", "object_id": DRINK_ID, "portions": 1}],
            },
            now_iso=T0,
        )
        self.assertEqual(emptied["status"], "applied", emptied)
        self.assertTrue(self.drink()["consumed"])
        self.assertEqual(self.drink()["portions_left"], 0)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        # The old empty-cup option no longer buys any body improvement.  The
        # ordinary daily payload carries its pre-execution revision guard, which
        # already refuses the stale choice; with that guard passed, the real
        # emptiness still refuses at the physical layer.
        stale = self.settle(old)
        self.assertEqual(stale["status"], "REFUSED", stale)
        self.assertIn(
            stale["reason_code"],
            {
                "REVISION_CONFLICT",
                "OBJECT_NOT_FOUND",
                "VESSEL_OCCUPIED_OR_SOILED",
                "INSUFFICIENT_PORTIONS",
            },
            stale,
        )
        past_revision = self.event(home, decision_id="old-drink-option-past-revision")
        past_revision["open_act_payload"].pop("expected_revision", None)
        stale_physical = self.settle(past_revision)
        self.assertEqual(stale_physical["status"], "REFUSED", stale_physical)
        self.assertIn(
            stale_physical["reason_code"],
            {"OBJECT_NOT_FOUND", "VESSEL_OCCUPIED_OR_SOILED", "INSUFFICIENT_PORTIONS"},
            stale_physical,
        )
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        # And the emptied drink is no longer offered as an ordinary choice.
        self.assertNotIn(DRINK_REF, self.refs(self.collect()))

class NotThirstyTest(_DrinkBase):
    thirst = 0.20

    def test_04_no_drink_cue_when_not_thirsty(self) -> None:
        self.introduce_drink(portions=2)
        self.assertNotIn(DRINK_REF, self.refs(self.collect()))
        self.assertEqual(self.drink()["portions_left"], 2)
        self.assertAlmostEqual(self.thirst_level(), 0.20, places=4)


class DrinkAwayFromHomeTest(_DrinkBase):
    @_POSIX_ONLY
    def test_05_away_from_home_no_drink_cue_and_old_option_relieves_nothing(self) -> None:
        self.introduce_drink(portions=2)

        # At home the reachable drink is an ordinary choice; the decision to
        # drink it is formed but left unexecuted.
        home = self.collect()
        self.assertIn(DRINK_REF, self.refs(home))
        old_decision = self.event(home, decision_id="drink-at-home-later")
        self.assertEqual(old_decision["action_kind"], "OPEN_MATTER_ACT")

        # She really walks out.  Mid-walk and at the bookshop there is no
        # reachable drink to offer -- the flat's bottle stays behind.
        self.travel("bookstore", now=T0)
        mid = self.collect(now=T_MID_WALK)
        self.assertNotIn(DRINK_REF, self.refs(mid), mid)
        self.assertNotIn(DRINK_LABEL, json.dumps(self.descriptors(mid), ensure_ascii=False))
        self.assertTrue(engine._subject_presence_zero_write(self.day_root)["in_transit"])

        self.arrive(now=T_ARRIVE_STORE)
        away = self.collect(now=T_ARRIVE_STORE)
        self.assertNotIn(DRINK_REF, self.refs(away), away)
        self.assertNotIn(DRINK_LABEL, json.dumps(self.descriptors(away), ensure_ascii=False))

        # Submitting the old home decision from the bookshop reaches nothing:
        # no portion is consumed and the Body does not get quenched.
        refused = self.settle(old_decision, now=T_ARRIVE_STORE)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", refused)
        self.assertTrue(refused.get("soft_landed"), refused)
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertEqual(self.drink()["portions_left"], 2)
        self.assertFalse(self.drink()["consumed"])
        self.assertEqual(self.drink()["parent_id"], "home_staging_corner")
        self.assertAlmostEqual(self.thirst_level(), 0.66, places=4)
        self.assertEqual(self.relief_transitions(), [])

        # Back within reach, the same instance can really drink again.
        self.travel("home", now=T_DEPART_HOME)
        self.arrive(now=T_ARRIVE_HOME)
        back = self.collect(now=T_ARRIVE_HOME)
        self.assertIn(DRINK_REF, self.refs(back))
        settled = self.settle(
            self.event(back, decision_id="drink-back-home"), now=T_ARRIVE_HOME
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(self.drink()["portions_left"], 1)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

    # -- real travel path (product commands, not a hand-written journey) -----
    def travel(self, target: str, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.day_root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body

    def arrive(self, *, now: str) -> dict:
        code, body = mutate_v04_neighborhood_view(
            self.day_root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return body


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""0.3 Ch.33/37 — 伙伴递到手边的真实饮品：先不喝只是提议，之后由普通日常选择真喝。

同一位口渴（在 ``CONSUME_NEED_MIN_LEVEL`` 之上、还没到急性照料线）的角色，另一人
用**正常手机入口**（v08 物件门的伴侣带物动作 ``partner_bring_item``）把一份真实的、
声明了 ``consume/thirst`` 的饮品放到她在的这一处。此时：

* 只是被递上、放在手边，并不算喝：份数、``consumed``、口渴、``pending_body_reliefs``
  和 Body 的 ``transitions.jsonl`` 全都一分为不动；重复扫描仍只是提议，她可以先把
  手上的事做完。
* 之后普通日常候选（``collect_v02_v03_loop_candidates``）指向的仍是**同一个**
  ``object_id``；真的选它喝一份，才由既有的 ``USE_OBJECT``/``CONSUME_PORTION``
  扣掉那一份、按它自己的声明效果缓解口渴；整条链只有这一份真实物件和一条
  ``body_receipt_id``（同一决定重放不再第二次解渴）。
* 伙伴把没动过的那杯收回（既有的 ``partner_move_shared_object``，只挪不删），
  她离开这一处，或她已经喝完：先前形成的旧选项都不再生效（先被修订门前置拒绝，
  去掉修订门后仍在物理层被拒），口渴与份数不变。
* 杯/瓶等**任何**声明了可饮用的物件都走同一条路，不按名字或外形特判。

本域不新增第二套水量、库存或口渴机制：递送是既有的伴侣带物授权，物件仍是
``v08_universal_matter`` 里那一件，口渴仍由 ``body_lived_needs`` +
``apply_lived_needs_relief`` 记账；也不在照料提供的局部 JSON 里再捏一只镜像杯。

Run (WSL): ``python -B -m unittest tests.test_body_offered_drink_in_same_room -v``.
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
from components.phone import v08_living_traces_view as living_traces  # noqa: E402
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

# v0.4 travel takes a real POSIX file lock; native Windows degrades to a shim.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "real v0.4 travel needs POSIX file locks (run under WSL)"
)

T0 = "2026-11-20T09:00:00+08:00"
T_DEFER = "2026-11-20T09:07:00+08:00"
T_ARRIVE_STORE = "2026-11-20T09:14:00+08:00"
T_DEPART_HOME = "2026-11-20T09:30:00+08:00"
T_ARRIVE_HOME = "2026-11-20T09:50:00+08:00"

DRINK_LABEL = "柠檬水"
DRINK_CAP = "sip_water"
THIRST_RELIEF = 0.30


class _OfferedDrinkBase(unittest.TestCase):
    thirst: float = 0.66

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="body-offered-drink-")
        self.root = Path(self._tmp.name)
        self.day_root = self.root / "day"
        self.world_home = self.root / "world_home"
        self.body_dir = self.world_home / "data" / "body"
        self.day_root.mkdir(parents=True, exist_ok=True)
        self.world_home.mkdir(parents=True, exist_ok=True)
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
                    "subject": "offered_drink_subject",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def _write_body(self, thirst: float) -> None:
        prof = bln.build_profile(
            hunger=0.30, thirst=thirst, toilet=0.10, body_id="body_offered_drink"
        )
        bln.save_profile(self.body_dir, prof)
        (self.body_dir / "runtime.json").write_text(
            json.dumps(
                {
                    "schema_version": "body.runtime.v2",
                    "kind": "body_runtime_state",
                    "runtime_version": "embodiment.runtime.v1",
                    "body_id": "body_offered_drink",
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

    # -- the partner's real phone entry --------------------------------------
    def bring_drink(
        self,
        *,
        label: str = DRINK_LABEL,
        capability_id: str = DRINK_CAP,
        relief: float = THIRST_RELIEF,
        portions: int = 1,
        item_kind: str = "drink",
        target: str = "home_staging_corner",
        now: str = T0,
    ) -> dict[str, Any]:
        """A partner really places a declared drink through the v08 phone door."""

        code, body = living_traces.mutate_v08_living_traces_view(
            self.day_root,
            {
                "action": "partner_bring_item",
                "label_cn": label,
                "item_kind": item_kind,
                "target_parent_id": target,
                "portions": portions,
                "use_profile": {
                    "capabilities": [
                        {
                            "capability_id": capability_id,
                            "kind": "consume",
                            "need_effects": {"thirst": relief},
                        }
                    ]
                },
            },
            actor_side="partner",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        self.assertEqual(body["data"]["status"], "applied", body)
        return dict(body["data"])

    def retract_drink(self, object_id: str, *, target: str = "dining_table",
                      now: str = T_DEFER) -> dict:
        """The partner's own existing move door: retract the untouched cup."""

        code, body = living_traces.mutate_v08_living_traces_view(
            self.day_root,
            {
                "action": "partner_move_shared_object",
                "object_id": object_id,
                "target_parent_id": target,
            },
            actor_side="partner",
            now_iso=now,
        )
        self.assertEqual(code, 200, json.dumps(body, ensure_ascii=False)[:400])
        return dict(body["data"])

    # -- real daily scan / event / settle ------------------------------------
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

    def descriptor(self, collected: dict, object_id: str, capability_id: str = DRINK_CAP) -> dict:
        ref = f"v08_matter:use:{object_id}:{capability_id}"
        for desc in self.descriptors(collected):
            if str(desc.get("source_ref") or "") == ref:
                return desc
        raise AssertionError(f"missing candidate {ref!r} in {self.refs(collected)}")

    def event(self, collected: dict, *, decision_id: str, object_id: str,
              capability_id: str = DRINK_CAP) -> dict:
        ref = f"v08_matter:use:{object_id}:{capability_id}"
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, ref)
        return event

    def settle(self, event: dict, *, now: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.day_root, event, now_iso=now
        )

    # -- real on-disk facts ---------------------------------------------------
    def state(self) -> dict:
        return engine._read_state_zero_write(self.day_root)

    def drink(self, object_id: str) -> dict[str, Any]:
        return dict(self.state()["matter_objects"][object_id])

    def pending(self) -> list:
        return list(self.state().get("pending_body_reliefs") or [])

    def assert_not_intake(self, object_id: str, *, portions: int, thirst: float) -> None:
        obj = self.drink(object_id)
        self.assertEqual(obj["portions_left"], portions)
        self.assertFalse(obj["consumed"])
        self.assertAlmostEqual(self.thirst_level(), thirst, places=4)
        self.assertEqual(self.pending(), [])
        self.assertEqual(self.relief_transitions(), [])


class OfferedDrinkInSameRoomTest(_OfferedDrinkBase):
    def test_01_partner_places_a_real_drink_and_merely_offering_it_changes_nothing(self) -> None:
        delivered = self.bring_drink()
        object_id = str(delivered["object_id"])
        self.assertTrue(object_id)
        self.assertEqual(delivered["action"], "partner_bring_item")
        self.assertEqual(delivered["target_parent_id"], "home_staging_corner")

        # One real object, where the partner really put it; no second "care slot"
        # JSON cup was minted alongside it.
        obj = self.drink(object_id)
        self.assertEqual(obj["label_cn"], DRINK_LABEL)
        self.assertEqual(obj["item_kind"], "drink")
        self.assertEqual(obj["parent_id"], "home_staging_corner")
        self.assertFalse((self.day_root / "phone" / "somatic_comfort.json").exists())
        self.assertEqual(
            sorted(
                oid for oid, row in self.state()["matter_objects"].items()
                if str(row.get("label_cn") or "") == DRINK_LABEL
            ),
            [object_id],
        )

        collected = self.collect()
        self.assertIn(f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(collected))
        desc = self.descriptor(collected, object_id)
        self.assertEqual(desc.get("availability_basis"), "MATTER_USE_PROFILE_CONSUME")
        self.assertEqual(
            desc["open_act_payload"]["steps"],
            [{"op": "USE_OBJECT", "object_id": object_id,
              "capability_id": DRINK_CAP, "portions": 1}],
        )
        self.assertIn(DRINK_LABEL, str(desc.get("title_hint") or ""))

        # Being offered a drink relieves nothing: she may go on with her own thing.
        self.assert_not_intake(object_id, portions=1, thirst=0.66)
        again = self.collect(now=T_DEFER)
        self.assertIn(f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(again))
        self.assert_not_intake(object_id, portions=1, thirst=0.66)

    def test_02_the_ordinary_daily_choice_drinks_that_same_object_once(self) -> None:
        delivered = self.bring_drink()
        object_id = str(delivered["object_id"])

        collected = self.collect()
        event = self.event(collected, decision_id="drink-offered-cup", object_id=object_id)
        settled = self.settle(event)

        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertEqual(settled["details"]["v08_matter_body_sync"]["status"], "synced", settled)
        step = settled["details"]["v08_matter_act"]["step_results"][0]
        self.assertEqual(step["op"], "CONSUME_PORTION")
        self.assertEqual(step["object_id"], object_id)
        self.assertEqual(step["via_capability_id"], DRINK_CAP)
        self.assertEqual(step["portions_consumed"], 1)
        self.assertEqual(step["portions_left"], 0)
        self.assertTrue(step["counted_as_intake"])
        self.assertEqual(step["need_effects"], {"thirst": THIRST_RELIEF})
        self.assertTrue(step["body_receipt_id"])

        self.assertTrue(self.drink(object_id)["consumed"])
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        transitions = self.relief_transitions()
        self.assertEqual(len(transitions), 1)
        self.assertEqual(
            transitions[0]["input_summary"]["receipt_id"], step["body_receipt_id"]
        )
        self.assertEqual(self.pending(), [])

        # Replaying the very same daily decision never drinks or relieves twice.
        replay = self.settle(event)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        # The emptied drink is no longer an ordinary choice.
        self.assertNotIn(
            f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(self.collect(now=T_DEFER))
        )

    def test_03_partner_retracting_the_untouched_drink_makes_the_old_choice_inert(self) -> None:
        delivered = self.bring_drink()
        object_id = str(delivered["object_id"])

        collected = self.collect()
        old = self.event(collected, decision_id="drink-before-retraction", object_id=object_id)
        self.assert_not_intake(object_id, portions=1, thirst=0.66)

        # The partner takes the untouched cup away through the existing move door.
        moved = self.retract_drink(object_id)
        self.assertEqual(moved["action"], "partner_move_shared_object")
        self.assertEqual(self.drink(object_id)["parent_id"], "dining_table")
        self.assertEqual(self.drink(object_id)["portions_left"], 1)

        # The old option carries its pre-execution revision guard, so it is refused
        # there; with that guard passed, the real location still refuses it.
        stale = self.settle(old)
        self.assertEqual(stale["status"], "REFUSED", stale)
        self.assertIn(
            stale["reason_code"], {"REVISION_CONFLICT", "OBJECT_NOT_AT_EXPECTED_SPOT"}, stale
        )
        past_revision = dict(old)
        past_revision["open_act_payload"] = dict(old["open_act_payload"])
        past_revision["open_act_payload"].pop("expected_revision", None)
        stale_physical = self.settle(past_revision)
        self.assertEqual(stale_physical["status"], "REFUSED", stale_physical)
        self.assertEqual(stale_physical["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", stale_physical)
        self.assertAlmostEqual(self.thirst_level(), 0.66, places=4)
        self.assertEqual(self.drink(object_id)["portions_left"], 1)
        self.assertEqual(self.relief_transitions(), [])

    @_POSIX_ONLY
    def test_04_away_from_home_the_offer_does_not_follow_her_and_old_choice_fails(self) -> None:
        delivered = self.bring_drink()
        object_id = str(delivered["object_id"])

        home = self.collect()
        self.assertIn(f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(home))
        old = self.event(home, decision_id="drink-at-home-later", object_id=object_id)

        # She really walks out; the cup stays in the flat.
        self.travel("bookstore", now=T0)
        self.arrive(now=T_ARRIVE_STORE)
        away = self.collect(now=T_ARRIVE_STORE)
        self.assertNotIn(f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(away), away)
        self.assertNotIn(DRINK_LABEL, json.dumps(self.descriptors(away), ensure_ascii=False))

        # Submitting the old home decision from elsewhere reaches nothing.
        refused = self.settle(old, now=T_ARRIVE_STORE)
        self.assertEqual(refused["status"], "REFUSED", refused)
        self.assertEqual(refused["reason_code"], "OBJECT_NOT_AT_EXPECTED_SPOT", refused)
        self.assertTrue(refused.get("soft_landed"), refused)
        self.assertEqual(refused["optimistic_writes"], 0)
        self.assertAlmostEqual(self.thirst_level(), 0.66, places=4)
        self.assertEqual(self.drink(object_id)["portions_left"], 1)
        self.assertEqual(self.relief_transitions(), [])

        # Back within reach, the same instance can really drink that same cup.
        self.travel("home", now=T_DEPART_HOME)
        self.arrive(now=T_ARRIVE_HOME)
        back = self.collect(now=T_ARRIVE_HOME)
        self.assertIn(f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(back))
        settled = self.settle(
            self.event(back, decision_id="drink-back-home", object_id=object_id),
            now=T_ARRIVE_HOME,
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

    def test_05_an_already_finished_drink_cannot_be_drunk_again_by_the_old_option(self) -> None:
        delivered = self.bring_drink(portions=1)
        object_id = str(delivered["object_id"])

        collected = self.collect()
        old = self.event(collected, decision_id="old-offer", object_id=object_id)
        now_drink = self.event(collected, decision_id="drink-it-now", object_id=object_id)

        # She really finishes it through the other, separate daily decision.
        finished = self.settle(now_drink)
        self.assertEqual(finished["status"], "APPLIED", finished)
        self.assertTrue(self.drink(object_id)["consumed"])
        self.assertEqual(self.drink(object_id)["portions_left"], 0)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

        stale = self.settle(old)
        self.assertEqual(stale["status"], "REFUSED", stale)
        self.assertEqual(stale["reason_code"], "REVISION_CONFLICT", stale)
        past_revision = dict(old)
        past_revision["open_act_payload"] = dict(old["open_act_payload"])
        past_revision["open_act_payload"].pop("expected_revision", None)
        stale_physical = self.settle(past_revision)
        self.assertEqual(stale_physical["status"], "REFUSED", stale_physical)
        self.assertEqual(stale_physical["reason_code"], "OBJECT_NOT_FOUND", stale_physical)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - THIRST_RELIEF, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)
        self.assertNotIn(
            f"v08_matter:use:{object_id}:{DRINK_CAP}", self.refs(self.collect(now=T_DEFER))
        )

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


class AnyDeclaredDrinkTest(_OfferedDrinkBase):
    def test_06_a_declared_cup_drink_works_by_its_own_declaration(self) -> None:
        delivered = self.bring_drink(
            label="玻璃杯里的温水", capability_id="sip_cup", relief=0.22,
            item_kind="drink",
        )
        object_id = str(delivered["object_id"])
        collected = self.collect()
        settled = self.settle(
            self.event(collected, decision_id="drink-cup", object_id=object_id,
                       capability_id="sip_cup")
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - 0.22, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)

    def test_07_a_declared_bottle_drink_works_by_its_own_declaration(self) -> None:
        delivered = self.bring_drink(
            label="保温瓶里的淡茶", capability_id="sip_bottle", relief=0.18,
            item_kind="drink",
        )
        object_id = str(delivered["object_id"])
        collected = self.collect()
        settled = self.settle(
            self.event(collected, decision_id="drink-bottle", object_id=object_id,
                       capability_id="sip_bottle")
        )
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertAlmostEqual(self.thirst_level(), 0.66 - 0.18, places=4)
        self.assertEqual(len(self.relief_transitions()), 1)


if __name__ == "__main__":
    unittest.main()

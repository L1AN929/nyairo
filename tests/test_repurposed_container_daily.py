#!/usr/bin/env python3
"""v3.0 Ch.25 §二 / §七 -- a drinkable cup temporarily used as a pen holder.

Same-instance everyday slice, driven only through production entry points:

* a partner proposal (and her adoption of it) never moves real matter: the pens
  stay where they are, an empty cup stays a cup, and a drink can still be poured
  into it -- a name or a suggestion is not a physical capability;
* putting a pen *inside* that cup for real changes the day's options: drinking
  from it is refused with zero side effect (nothing consumed, revision
  unchanged), washing it is refused with the content still inside (never
  silently dropped), and the generic daily scan offers the honest way out --
  take the pen out for real -- instead of a doomed drink;
* the real contents survive a day's settle; once the pen is out the original use
  returns (washing succeeds, a real drink succeeds and counts as intake);
* the judgement is name-free: arbitrary ids/labels behave the same, a vessel
  labelled like a pen holder still holds a drink, and a fitted accessory is not
  mistaken for a pen.

Run: ``python -B -m unittest tests.test_repurposed_container_daily -v``.
"""

from __future__ import annotations

import json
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

from components.world.scripts import body_lived_needs as bln  # noqa: E402
from components.world.scripts import v08_general_object_use as general_use  # noqa: E402
from components.world.scripts import v08_universal_matter as engine  # noqa: E402

T0 = "2026-11-16T09:00:00+08:00"
#: 隔日 -- the world is rebuilt from disk and nothing about the content may have
#: quietly evaporated in the meantime.
T1 = "2026-11-17T09:00:00+08:00"

_TEA_SIP = {
    "capabilities": [
        {
            "capability_id": "sip_tea",
            "kind": "consume",
            "need_effects": {"thirst": 0.30},
            "warmth_effect": "neutral",
        }
    ]
}


def _seed_body_runtime(root: Path, *, hunger: float, thirst: float) -> None:
    body_dir = root / "data" / "body"
    body_dir.mkdir(parents=True, exist_ok=True)
    prof = bln.build_profile(hunger=hunger, thirst=thirst, toilet=0.15, body_id="body_repurpose_test")
    bln.save_profile(body_dir, prof)
    (body_dir / "runtime.json").write_text(
        json.dumps(
            {
                "schema_version": "body.runtime.v2",
                "kind": "body_runtime_state",
                "runtime_version": "embodiment.runtime.v1",
                "body_id": "body_repurpose_test",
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


class RepurposedContainerDailyTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-repurposed-container-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir(parents=True, exist_ok=True)
        (self.root / "state").mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------

    def _act(self, intent: str, steps: list[dict[str, Any]], *, now: str = T0) -> dict:
        return engine.compose_open_act(
            self.root, {"intent_cn": intent, "steps": steps}, now_iso=now
        )

    def _move(self, object_id: str, target_id: str, *, now: str = T0) -> dict:
        return self._act(
            f"把{object_id}挪到{target_id}",
            [{"op": "PLACE_OR_MOVE", "object_id": object_id, "target_parent_id": target_id}],
            now=now,
        )

    def _introduce(self, object_id: str, label: str, kind: str, target: str, *, now: str = T0, **extra) -> dict:
        step: dict[str, Any] = {
            "op": "INTRODUCE_ITEM",
            "object_id": object_id,
            "label_cn": label,
            "item_kind": kind,
            "target_parent_id": target,
        }
        step.update(extra)
        return self._act(f"放入{label}", [step], now=now)

    def _view(self, *, now: str = T0) -> dict:
        return engine.read_matter_space_view(self.root, actor_side="subject", now_iso=now)

    def _obj(self, object_id: str, *, now: str = T0) -> dict:
        for row in self._view(now=now)["objects"]:
            if row["object_id"] == object_id:
                return row
        raise AssertionError(f"object not in view: {object_id}")

    def _scan(self, *, now: str = T0) -> list[dict[str, Any]]:
        return engine.scan_matter_opportunities_zero_write(self.root, now_iso=now)

    def _stored(self, object_id: str, *, now: str = T1) -> dict:
        """Read the state back off disk after a real settle (隔日重建)."""
        state = engine._project_state(
            engine._read_state_zero_write(self.root),
            *engine._resolve_now(now),
            root=self.root,
        )
        return state["matter_objects"][object_id]

    def _refused(self, ctx) -> str:
        return str(ctx.exception.reason_code)

    # -- 1 ---------------------------------------------------------------
    def test_1_proposal_and_adoption_never_move_real_matter(self) -> None:
        engine.partner_propose_object_use(
            self.root,
            {"object_id": "ceramic_cup_01", "proposed_use_cn": "临时作笔筒"},
            now_iso=T0,
        )
        pending = self._obj("ceramic_cup_01")
        self.assertIn("伴侣建议：临时作笔筒（待决定）", pending["derived_role_cn"])
        # A suggestion is text only: the cup is still empty and the pens are
        # still on the desk, because nothing was physically done.
        self.assertEqual(pending["occupancy"], 0)
        self.assertEqual(pending["children_ids"], [])
        self.assertEqual(self._obj("pen_01")["parent_id"], "home_desk")
        self.assertEqual(self._obj("pen_02")["parent_id"], "home_desk")

        engine.respond_proposed_use(
            self.root, {"object_id": "ceramic_cup_01", "decision": "adopt"}, now_iso=T0
        )
        adopted = self._obj("ceramic_cup_01")
        self.assertIn("已采纳用法：临时作笔筒", adopted["derived_role_cn"])
        self.assertEqual(adopted["occupancy"], 0)
        self.assertEqual(self._obj("pen_01")["parent_id"], "home_desk")

        # The adopted *name* still grants no physics: an empty cup keeps being
        # an ordinary drinking vessel, so a real drink can be poured into it.
        self._introduce("tea_leaf_01", "茶叶", "ingredient", "kitchen_counter", cook_state="raw")
        pour = self._act(
            "用这个杯子泡一杯茶",
            [
                {
                    "op": "TRANSFORM_CREATE",
                    "source_object_ids": ["tea_leaf_01"],
                    "output_label_cn": "一杯茶",
                    "output_kind": "drink",
                    "output_portions": 1,
                    "target_vessel_id": "ceramic_cup_01",
                }
            ],
        )
        self.assertEqual(pour["status"], "applied", pour)
        self.assertEqual(pour["step_results"][0]["parent_id"], "ceramic_cup_01")
        self.assertIn("正盛着一杯茶", self._obj("ceramic_cup_01")["derived_role_cn"])

    # -- 2 ---------------------------------------------------------------
    def test_2_real_occupancy_changes_options_then_original_use_returns(self) -> None:
        # A real drink already sits in the cup (2 free slots, 1 used).
        self._introduce("tea_leaf_01", "茶叶", "ingredient", "kitchen_counter", cook_state="raw")
        self._act(
            "泡一杯茶放桌上",
            [
                {
                    "op": "TRANSFORM_CREATE",
                    "source_object_ids": ["tea_leaf_01"],
                    "output_label_cn": "一杯茶",
                    "output_kind": "drink",
                    "output_portions": 1,
                    "target_vessel_id": "ceramic_cup_01",
                }
            ],
        )

        # Now she really stands a pen in it -- the cup becomes a pen holder.
        self._move("pen_01", "ceramic_cup_01")
        occupied = self._obj("ceramic_cup_01")
        self.assertEqual(occupied["occupancy"], 2)
        self.assertIn("临时装着常用勾线笔", occupied["derived_role_cn"])
        self.assertEqual(self._obj("pen_01")["parent_id"], "ceramic_cup_01")

        state_before = engine._read_state_zero_write(self.root)
        cup_before = state_before["matter_objects"]["ceramic_cup_01"]

        # Drinking is physically blocked -- and changes nothing on the way out.
        with self.assertRaises(engine.V08MatterError) as drink_ctx:
            self._act("用这只杯子喝水", [{"op": "CONSUME_PORTION", "object_id": "ceramic_cup_01"}])
        self.assertEqual(self._refused(drink_ctx), "VESSEL_OCCUPIED_OR_SOILED")
        self.assertIn("常用勾线笔", str(drink_ctx.exception.message))

        # Washing is blocked too, and the pen is not silently dropped.
        with self.assertRaises(engine.V08MatterError) as wash_ctx:
            self._act(
                "洗这只杯子",
                [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "ceramic_cup_01", "helper_object_id": "kitchen_sink"}],
            )
        self.assertEqual(self._refused(wash_ctx), "CONTAINER_NOT_EMPTY")
        self.assertIn("常用勾线笔", str(wash_ctx.exception.message))

        state_after = engine._read_state_zero_write(self.root)
        self.assertEqual(state_after["revision"], state_before["revision"])
        self.assertEqual(state_after["discards"], [])
        self.assertEqual(state_after["matter_objects"]["pen_01"]["parent_id"], "ceramic_cup_01")
        self.assertEqual(
            state_after["matter_objects"]["ceramic_cup_01"]["cleanliness"],
            cup_before["cleanliness"],
        )

        # 隔日: the real content is still there; nothing evaporated overnight.
        next_day_pen = self._stored("pen_01")
        self.assertEqual(next_day_pen["parent_id"], "ceramic_cup_01")
        self.assertIn("临时装着常用勾线笔", self._obj("ceramic_cup_01", now=T1)["derived_role_cn"])
        with self.assertRaises(engine.V08MatterError) as next_day_ctx:
            self._act("第二天想喝这杯茶", [{"op": "CONSUME_PORTION", "object_id": "ceramic_cup_01"}], now=T1)
        self.assertEqual(self._refused(next_day_ctx), "VESSEL_OCCUPIED_OR_SOILED")

        # The generic daily scan offers the honest way out, not a doomed drink.
        candidates = self._scan(now=T1)
        freed = [
            cand for cand in candidates
            if str(cand.get("target_ref") or "") == "v08_matter:free_vessel:ceramic_cup_01"
        ]
        self.assertEqual(len(freed), 1, candidates)
        self.assertEqual(freed[0]["availability_basis"], "MATTER_VESSEL_CONTENT_OCCUPIED")
        blocked_drink = [
            cand for cand in candidates
            if "CONSUME_PORTION" in json.dumps(cand.get("open_act_payload") or {}, ensure_ascii=False)
        ]
        self.assertEqual(blocked_drink, [])

        receipt = engine.compose_open_act(
            self.root,
            {
                "intent_cn": freed[0]["open_act_payload"]["intent_cn"],
                "steps": freed[0]["open_act_payload"]["steps"],
            },
            now_iso=T1,
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        self.assertEqual(self._obj("pen_01", now=T1)["parent_id"], "home_desk")
        # The tea she poured is still inside -- taking the pen out never throws
        # away the drink.
        self.assertEqual(self._obj("ceramic_cup_01", now=T1)["occupancy"], 1)
        self.assertIn("正盛着一杯茶", self._obj("ceramic_cup_01", now=T1)["derived_role_cn"])

        # ... and the original use is back: a real drink succeeds and counts.
        drink = self._act("把这杯茶喝了", [{"op": "CONSUME_PORTION", "object_id": "ceramic_cup_01"}], now=T1)
        self.assertEqual(drink["status"], "applied", drink)
        self.assertTrue(drink["step_results"][0]["counted_as_intake"])
        self.assertTrue(drink["step_results"][0]["consumed_fully"])

        # The used cup is washable again, with nothing left inside.
        wash = self._act(
            "洗这只空杯",
            [{"op": "CLEAN_SURFACE_OR_VESSEL", "target_id": "ceramic_cup_01", "helper_object_id": "kitchen_sink"}],
            now=T1,
        )
        self.assertEqual(wash["status"], "applied", wash)
        self.assertEqual(wash["step_results"][0]["cleanliness"], "clean")
        self.assertEqual(self._obj("ceramic_cup_01", now=T1)["derived_role_cn"], "空置可用的容器")

    # -- 3 ---------------------------------------------------------------
    def test_3_dirty_occupied_vessel_offer_takes_content_out_first(self) -> None:
        self._introduce("tea_leaf_01", "茶叶", "ingredient", "kitchen_counter", cook_state="raw")
        self._act(
            "泡一杯茶",
            [
                {
                    "op": "TRANSFORM_CREATE",
                    "source_object_ids": ["tea_leaf_01"],
                    "output_label_cn": "一杯茶",
                    "output_kind": "drink",
                    "output_portions": 1,
                    "target_vessel_id": "ceramic_cup_01",
                }
            ],
        )
        self._act("把这杯茶喝了", [{"op": "CONSUME_PORTION", "object_id": "ceramic_cup_01"}])
        self.assertEqual(self._obj("ceramic_cup_01")["cleanliness"], "used")

        self._move("pen_01", "ceramic_cup_01")
        candidates = self._scan()
        tidy = [c for c in candidates if c.get("availability_basis") == "MATTER_USED_OR_CLUTTERED"]
        self.assertEqual(len(tidy), 1, candidates)
        steps = tidy[0]["open_act_payload"]["steps"]
        ops = [str(step.get("op")) for step in steps]
        # The pen really comes out *before* the wash, so the offer can land.
        self.assertEqual(ops, ["PLACE_OR_MOVE", "PLACE_OR_MOVE", "CLEAN_SURFACE_OR_VESSEL"], steps)
        self.assertEqual(steps[0]["object_id"], "pen_01")
        self.assertEqual(steps[1]["object_id"], "ceramic_cup_01")

        receipt = engine.compose_open_act(
            self.root,
            {"intent_cn": tidy[0]["open_act_payload"]["intent_cn"], "steps": steps},
            now_iso=T0,
        )
        self.assertEqual(receipt["status"], "applied", receipt)
        self.assertIsNone(receipt["failed_step"])
        self.assertEqual(receipt["steps_applied"], 3)
        self.assertEqual(engine._read_state_zero_write(self.root)["discards"], [])
        self.assertEqual(self._obj("pen_01")["parent_id"], "home_desk")
        washed = self._obj("ceramic_cup_01")
        self.assertEqual(washed["cleanliness"], "clean")
        self.assertEqual(washed["parent_id"], "kitchen_sink")

    # -- 4 ---------------------------------------------------------------
    def test_4_arbitrary_names_and_legal_accessory_follow_the_same_rule(self) -> None:
        _seed_body_runtime(self.root, hunger=0.18, thirst=0.58)
        # Free a desk slot so the scan talks about the containers, not about a
        # full desk (the starter desk is genuinely 4/4 otherwise).
        self._act("收走一支不用的画笔", [{"op": "DISCARD_ITEM", "object_id": "pen_02"}])

        # Arbitrary ids/labels: a vessel whose label literally reads like a pen
        # holder still holds a drink; a solid with an arbitrary name is judged
        # only by what it declares.
        self._introduce(
            "holder_alpha", "笔筒样子的陶罐", "vessel", "home_staging_corner", capacity_slots=2
        )
        self._introduce(
            "brew_alpha", "酸梅汤", "drink", "holder_alpha", portions=2, use_profile=_TEA_SIP
        )
        self._introduce(
            "spare_beta", "备用玻璃杯", "vessel", "home_staging_corner", capacity_slots=2
        )
        self._introduce(
            "water_beta", "温白开水", "drink", "spare_beta", portions=1, use_profile=_TEA_SIP
        )

        baseline = self._scan()
        self.assertTrue(
            any("brew_alpha" in str(c.get("target_ref") or "") for c in baseline), baseline
        )
        self.assertIn("正盛着酸梅汤", self._obj("holder_alpha")["derived_role_cn"])

        # A real solid goes in: now the drink cannot be taken, but the *other*
        # container stays a real option -- no global ban, no forced choice.
        self._introduce("stick_alpha", "木柄小刷", "tool", "holder_alpha")
        self.assertEqual(self._obj("holder_alpha")["occupancy"], 2)
        self.assertIn("临时装着木柄小刷", self._obj("holder_alpha")["derived_role_cn"])

        blocked_scan = self._scan()
        self.assertFalse(
            any("brew_alpha" in str(c.get("target_ref") or "") for c in blocked_scan), blocked_scan
        )
        self.assertTrue(
            any("v08_matter:use:water_beta" in str(c.get("target_ref") or "") for c in blocked_scan),
            blocked_scan,
        )
        freed = [c for c in blocked_scan if str(c.get("target_ref") or "").startswith("v08_matter:free_vessel:")]
        self.assertEqual([c["target_ref"] for c in freed], ["v08_matter:free_vessel:holder_alpha"])
        self.assertIn("木柄小刷", freed[0]["title_hint"])

        with self.assertRaises(engine.V08MatterError) as drink_ctx:
            self._act(
                "喝酸梅汤",
                [{"op": "CONSUME_PORTION", "object_id": "brew_alpha"}],
            )
        self.assertEqual(self._refused(drink_ctx), "VESSEL_OCCUPIED_OR_SOILED")
        self.assertIn("木柄小刷", str(drink_ctx.exception.message))
        self.assertEqual(engine._read_state_zero_write(self.root)["matter_objects"]["brew_alpha"]["portions_left"], 2)

        # The other container is genuinely usable meanwhile.
        other = self._act("喝那杯温水", [{"op": "CONSUME_PORTION", "object_id": "water_beta"}])
        self.assertEqual(other["status"], "applied", other)
        self.assertTrue(other["step_results"][0]["counted_as_intake"])

        # She is never pushed to accept the suggestion: the proposal stays open.
        engine.partner_propose_object_use(
            self.root, {"object_id": "holder_alpha", "proposed_use_cn": "当笔筒用"}, now_iso=T0
        )
        self.assertEqual(
            engine._read_state_zero_write(self.root)["matter_objects"]["holder_alpha"]["proposed_use"]["status"],
            "proposed",
        )

        # A fitted accessory is a legal part of the vessel, not a pen: the same
        # drink becomes ordinary again without any name being consulted.
        self._introduce(
            "filter_alpha", "陶滤芯", "everyday", "home_staging_corner", assembly_role="insert_part"
        )
        self._act(
            "把滤芯装进陶罐",
            [{"op": "ASSEMBLE_OR_DETACH_PART", "mode": "assemble", "host_object_id": "holder_alpha", "part_object_id": "filter_alpha"}],
        )
        self.assertEqual(
            engine._read_state_zero_write(self.root)["matter_objects"]["filter_alpha"]["assembled_into_id"],
            "holder_alpha",
        )
        report = general_use.container_content_report(
            engine._read_state_zero_write(self.root)["matter_objects"], "holder_alpha"
        )
        self.assertEqual(report["incompatible_labels"], ["木柄小刷"])
        self.assertEqual(report["edible_labels"], ["酸梅汤"])

        # Declared compatibility is read from the row/profile it is declared on,
        # never from a label: a ``container_compatible`` solid stops blocking.
        declared = {
            "holder_alpha": {"object_id": "holder_alpha", "item_kind": "vessel", "capacity_slots": 2},
            "brew_alpha": {"object_id": "brew_alpha", "item_kind": "drink", "parent_id": "holder_alpha"},
            "stick_alpha": {
                "object_id": "stick_alpha",
                "label_cn": "笔形小棍",
                "item_kind": "tool",
                "parent_id": "holder_alpha",
                "container_compatible": True,
            },
        }
        self.assertEqual(
            general_use.container_content_report(declared, "holder_alpha")["incompatible_ids"], []
        )
        self.assertIsNone(general_use.content_use_block(declared, declared["brew_alpha"]))

        # A drink carried in a bag beside a notebook or a pencil is still a
        # drink: only a real drink vessel's own contents can forbid intake.
        carried = {
            "bag_alpha": {"object_id": "bag_alpha", "item_kind": "everyday", "capacity_slots": 6},
            "brew_alpha": {"object_id": "brew_alpha", "item_kind": "drink", "parent_id": "bag_alpha"},
            "stick_alpha": {"object_id": "stick_alpha", "item_kind": "tool", "parent_id": "bag_alpha"},
        }
        self.assertIsNone(general_use.content_use_block(carried, carried["brew_alpha"]))

        # Take the solid out for real and the original use returns here too.
        takeout = self._act(
            "把小刷拿出来",
            [{"op": "PLACE_OR_MOVE", "object_id": "stick_alpha", "target_parent_id": "home_staging_corner"}],
        )
        self.assertEqual(takeout["status"], "applied", takeout)
        self.assertIs(
            general_use.content_use_block(
                engine._read_state_zero_write(self.root)["matter_objects"],
                engine._read_state_zero_write(self.root)["matter_objects"]["brew_alpha"],
            ),
            None,
        )
        drank = self._act("喝酸梅汤", [{"op": "CONSUME_PORTION", "object_id": "brew_alpha"}], now=T1)
        self.assertEqual(drank["status"], "applied", drank)
        self.assertTrue(drank["step_results"][0]["counted_as_intake"])


if __name__ == "__main__":
    unittest.main()

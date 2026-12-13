#!/usr/bin/env python3
"""Ch.39/42/49: having an appointment is not the same as having met.

The v0.9 commitments engine already owns the ``SCHEDULED_APPOINTMENT`` lifecycle.
This suite proves the *experience* around it on the instance's own map authority:

* an ordinary character can read the active appointment from the zero-write
  projection and see whether it is a currently departable trip;
* time reaching the window while she is still at home is not an arrival, and the
  server-side contact refuses by name (``NOT_AT_APPOINTMENT_VENUE``, zero write);
* once the real movement command puts her at the explicitly bound place, the same
  commitment is settled in person -- and only then;
* merely standing at the place, without choosing to speak, never settles it: the
  window passes and the commitment becomes ``MISSED_BY_SUBJECT`` (no favour or
  relationship penalty is written anywhere);
* after a rain reschedule the old venue/old choice cannot fulfil the commitment;
* a same-sounding venue from another map is not silently accepted: only a formal
  ``instance_paths.CANONICAL_LOCATION_BRIDGE`` row counts.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_actually_meet_for_appointment -v
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.world.scripts import instance_paths as ip  # noqa: E402
from components.world.scripts import v05_living_town_engine as town  # noqa: E402
from components.world.scripts import world_commitments_engine as engine  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
T0 = "2026-11-21T09:00:00+08:00"


def _at(hours: float) -> str:
    dt = datetime.fromisoformat(T0) + timedelta(hours=hours)
    return dt.isoformat(timespec="seconds")


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int]]:
    snap: dict[str, tuple[int, int]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        try:
            st = path.lstat()
        except OSError:
            continue
        size = int(st.st_size) if (path.is_file() and not path.is_symlink()) else 0
        snap[rel] = (size, int(st.st_mtime_ns))
    return snap


class ActuallyMeetForAppointmentTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="actually-meet-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        (self.root / "run").mkdir(parents=True, exist_ok=True)
        (self.root / "world").mkdir(parents=True, exist_ok=True)
        (self.root / "run" / "nyairo-day.instance.json").write_text(
            json.dumps(
                {
                    "schema": "nyairo.day.managed.v1",
                    "instance_seed": "seed_meet_2026",
                    "world_package": {
                        "world_id": "daily_neighborhood_v1",
                        "theme": "residential_town",
                        "seed": 2026,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )

    # -- product entry points ------------------------------------------------
    def make_appointment(
        self,
        venue: str,
        start_hours: float,
        end_hours: float,
        *,
        title: str,
        **extra: Any,
    ) -> str:
        result = engine.create_commitment(
            self.root,
            {
                "kind": "SCHEDULED_APPOINTMENT",
                "venue_id": venue,
                "title_cn": title,
                "window_start_at": _at(start_hours),
                "window_end_at": _at(end_hours),
                **extra,
            },
            actor_side="partner",
            operation_key=f"appt:{venue}:{start_hours}",
            now_iso=T0,
        )
        return str(result["commitment_id"])

    def move(self, spot: str, now_iso: str) -> None:
        """The real v0.5 movement command -- never a forged location field."""
        result = town.record_subject_outing_transition(
            self.root,
            target_spot_id=spot,
            operation_key=f"move:{spot}:{now_iso}",
            now_iso=now_iso,
        )
        self.assertTrue(result.get("ok"), result)

    def current_place(self, now_iso: str) -> str:
        snap = town.read_living_town_snapshot(self.root, now_iso=now_iso)
        return str(snap["ta_presence"]["world_place_id"])

    def commitment(self, cid: str, now_iso: str, *, side: str = "subject") -> dict[str, Any]:
        view = engine.read_world_commitments_zero_write(self.root, actor_side=side, now_iso=now_iso)
        return next(row for row in view["commitments"] if row["commitment_id"] == cid)

    def trips(self, now_iso: str) -> dict[str, Any]:
        return engine.read_appointment_trips_zero_write(self.root, now_iso=now_iso)

    # -- 1. home is not the venue; arrival + real contact settles once ------
    def test_01_time_at_home_is_not_arrival_then_real_contact_settles(self) -> None:
        cid = self.make_appointment("bookstore", 1, 2, title="旧书铺新册试读碰面")

        # She can see the applicable commitment and the departable trip.
        before_read = _snapshot_tree(self.root)
        seen = self.commitment(cid, _at(0.5))
        self.assertEqual(seen["state"], "SCHEDULED")
        self.assertEqual(seen["title_cn"], "旧书铺新册试读碰面")
        options = self.trips(_at(0.5))
        self.assertEqual(len(options["trips"]), 1)
        trip = options["trips"][0]
        self.assertEqual(trip["commitment_id"], cid)
        self.assertEqual(options["current_world_place_id"], "home")
        self.assertFalse(trip["at_bound_venue"])
        self.assertTrue(trip["can_depart_trip"])
        self.assertEqual(trip["bound_venue"]["v05_spot_id"], "old_bookshop")
        self.assertEqual(_snapshot_tree(self.root), before_read, "reads must stay zero-write")

        # The clock reaches the window while she is still at home -> active, not met.
        engine.advance_due_commitments(self.root, now_iso=_at(1.1))
        self.assertEqual(self.commitment(cid, _at(1.1))["state"], "ACTIVE_WINDOW")
        before_refusal = _snapshot_tree(self.root)
        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.contact_npc_or_venue_in_person(
                self.root, commitment_id=cid, now_iso=_at(1.15)
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.reason_code, "NOT_AT_APPOINTMENT_VENUE")
        self.assertEqual(_snapshot_tree(self.root), before_refusal, "refusal must be zero-write")
        self.assertEqual(self.commitment(cid, _at(1.15))["state"], "ACTIVE_WINDOW")

        # The map's own movement command really walks her to the bound place.
        self.move("old_bookshop", _at(1.2))
        self.assertEqual(self.current_place(_at(1.2)), "old_bookshop")
        here = self.trips(_at(1.25))["trips"][0]
        self.assertTrue(here["at_bound_venue"])
        self.assertFalse(here["can_depart_trip"])

        # Same commitment, in the window, real server-side contact -> fulfilled.
        met = engine.contact_npc_or_venue_in_person(
            self.root,
            commitment_id=cid,
            operation_key="op_meet_bookstore_1",
            now_iso=_at(1.3),
        )
        self.assertTrue(met["ok"])
        self.assertEqual(met["commitment"]["commitment_id"], cid)
        self.assertEqual(met["commitment"]["state"], "FULFILLED")
        after = self.commitment(cid, _at(1.35))
        self.assertEqual(after["state"], "FULFILLED")
        self.assertIsNotNone(after["fulfilled_at"])
        self.assertEqual(after["history"][-1]["to_state"], "FULFILLED")
        self.assertEqual(after["history"][-1]["from_state"], "ACTIVE_WINDOW")

        # Replaying the same decision is a cached replay, not a second meeting.
        replay = engine.contact_npc_or_venue_in_person(
            self.root,
            commitment_id=cid,
            operation_key="op_meet_bookstore_1",
            now_iso=_at(1.4),
        )
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.commitment(cid, _at(1.4))["state"], "FULFILLED")

    # -- 2. standing there without choosing to speak is not speaking -------
    def test_02_presence_without_choosing_does_not_count(self) -> None:
        cid = self.make_appointment("cafe", 3, 4, title="街角咖啡店说两句")

        # She is at the bound place before the window even opens.
        self.move("bakery_corner", _at(2.8))
        engine.advance_due_commitments(self.root, now_iso=_at(3.1))
        active = self.commitment(cid, _at(3.1))
        self.assertEqual(active["state"], "ACTIVE_WINDOW")
        self.assertIsNone(active.get("fulfilled_at"))

        # No contact choice is made; time passes the window.
        engine.advance_due_commitments(self.root, now_iso=_at(4.1))
        missed = self.commitment(cid, _at(4.1))
        self.assertEqual(missed["state"], "MISSED_BY_SUBJECT")

        # A missed appointment is not retroactively fulfilled and does not
        # write any favour/affinity/relationship penalty.
        for key in missed:
            low = str(key).lower()
            self.assertNotIn("favor", low)
            self.assertNotIn("affinity", low)
            self.assertNotIn("relationship", low)
        raw_state = json.loads(
            (self.root / "world" / "npc_commitments_state.json").read_text(encoding="utf-8")
        )
        self.assertFalse(
            any(token in key.lower() for key in raw_state for token in ("favor", "affinity"))
        )

        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.contact_npc_or_venue_in_person(
                self.root, commitment_id=cid, now_iso=_at(4.2)
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.reason_code, "APPOINTMENT_MISSED")
        self.assertEqual(self.commitment(cid, _at(4.2))["state"], "MISSED_BY_SUBJECT")
        self.assertEqual(self.trips(_at(4.2))["trips"], [])

    # -- 3. rescheduled: the old choice/old venue cannot fulfil ------------
    def test_03_rescheduled_old_choice_does_not_fulfil_new_place_does(self) -> None:
        cid = self.make_appointment(
            "porch_market",
            6,
            7,
            title="露天茶摊试饮碰面",
            weather_sensitive=True,
            indoor_fallback_venue_id="cafe",
            current_weather="clear",
        )
        changed = engine.notify_world_condition_changed(
            self.root, condition_kind="weather", new_value="rain", now_iso=_at(5)
        )
        self.assertTrue(changed["ok"])
        moved = self.commitment(cid, _at(5))
        self.assertEqual(moved["state"], "RESCHEDULED_INDOOR")
        self.assertEqual(moved["venue_id"], "cafe")

        # Executing the old venue is refused by the server-side record itself.
        with self.assertRaises(engine.WorldCommitmentsError) as old_ctx:
            engine.contact_npc_or_venue(
                self.root,
                venue_id="porch_market",
                contact_action="fulfill_appointment",
                commitment_id=cid,
                actor_side="subject",
                now_iso=_at(6.1),
            )
        self.assertEqual(old_ctx.exception.status_code, 404)
        self.assertEqual(old_ctx.exception.reason_code, "COMMITMENT_NOT_FOUND")
        self.assertNotEqual(self.commitment(cid, _at(6.15))["state"], "FULFILLED")

        # The formally bound indoor place, in the window, does settle it.
        self.move("bakery_corner", _at(6.2))
        met = engine.contact_npc_or_venue_in_person(
            self.root,
            commitment_id=cid,
            operation_key="op_meet_rescheduled_1",
            now_iso=_at(6.25),
        )
        self.assertEqual(met["commitment"]["commitment_id"], cid)
        self.assertEqual(met["commitment"]["state"], "FULFILLED")

    # -- 4. same-sounding venue from another map is not an explicit binding -
    def test_04_same_sounding_world_venue_does_not_count(self) -> None:
        cid = self.make_appointment("cafe", 8, 9, title="另一张地图上的咖啡店道别")

        # The town normaliser maps this raw id to bakery_corner, but the id is
        # not an explicit bridge row: the appointment engine must not accept it.
        self.move("coffee_house", _at(8.1))
        self.assertEqual(self.current_place(_at(8.1)), "coffee_house")
        options = self.trips(_at(8.15))
        self.assertIsNone(options["current_explicit_v05_spot_id"])
        self.assertFalse(options["trips"][0]["at_bound_venue"])
        before = _snapshot_tree(self.root)
        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.contact_npc_or_venue_in_person(
                self.root, commitment_id=cid, now_iso=_at(8.2)
            )
        self.assertEqual(ctx.exception.reason_code, "NOT_AT_APPOINTMENT_VENUE")
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertNotEqual(self.commitment(cid, _at(8.2))["state"], "FULFILLED")

        # The explicitly bound place does work.
        self.move("bakery_corner", _at(8.3))
        met = engine.contact_npc_or_venue_in_person(
            self.root,
            commitment_id=cid,
            operation_key="op_meet_cafe_bound_1",
            now_iso=_at(8.35),
        )
        self.assertEqual(met["commitment"]["state"], "FULFILLED")

    # -- 5. no explicit map binding is reported as a gap, not guessed -------
    def test_05_unbound_venue_is_reported_and_refused(self) -> None:
        cid = self.make_appointment("porch_market", 2, 3, title="露台集上的碰面")
        engine.advance_due_commitments(self.root, now_iso=_at(2.1))
        options = self.trips(_at(2.1))
        trip = options["trips"][0]
        self.assertIsNone(trip["bound_venue"])
        self.assertEqual(trip["unbound_reason"], "NO_EXPLICIT_WORLD_BINDING")
        self.assertFalse(trip["can_depart_trip"])

        with self.assertRaises(engine.WorldCommitmentsError) as ctx:
            engine.contact_npc_or_venue_in_person(
                self.root, commitment_id=cid, now_iso=_at(2.2)
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.reason_code, "APPOINTMENT_VENUE_UNBOUND")
        self.assertEqual(self.commitment(cid, _at(2.2))["state"], "ACTIVE_WINDOW")


if __name__ == "__main__":
    unittest.main()

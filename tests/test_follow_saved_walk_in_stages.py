#!/usr/bin/env python3
"""A saved walk route of her own, followed one stage at a time (0.2 / Ch.39 / Ch.49).

What this proves, against the real owners:

* saving a route does not make her set out: a plain read/projection and candidate
  collection leave the route's ``walk_state`` at ``not_started`` and write nothing;
* choosing the route walks to the *first* stop only, through the town's own movement
  authority, and records only that stop's visit + that leg's real elevation;
* the next stops are never registered as visits, exertion or works until she chooses
  to continue;
* at a stop, a rebuilt instance (re-read from disk) keeps the real progress and offers
  continue / turn back as fresh options -- a restart never advances for her;
* turning back walks home through the same authority, marks the walk ended, and still
  records no unwalked stop;
* a route whose stops have no *explicit* canonical correspondence is left on the old
  one-shot behaviour (the pack has no walking authority it can prove).

Run:  /root/nya-venv/bin/python -B -m unittest tests.test_follow_saved_walk_in_stages -v
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "world" / "service" / "bridge"),
    str(ROOT / "components" / "phone"),
    str(ROOT / "components" / "native" / "integration"),
    str(ROOT / "tests"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone import outing_places_view as outing_view  # noqa: E402

T0 = "2026-11-15T09:00:00+08:00"
T1 = "2026-11-15T09:15:00+08:00"
T2 = "2026-11-15T09:30:00+08:00"
T3 = "2026-11-15T09:45:00+08:00"

ECO_SCHEMA = "v03.ecology.bridge.v1"

#: Every stop here has an *explicit* entry in ``instance_paths.CANONICAL_LOCATION_BRIDGE``:
#: street_1 -> bakery_corner, bookstore -> old_bookshop, riverside -> river_pier.  That
#: declared correspondence -- never a Chinese name or a look-alike id -- is what makes
#: the route walkable through the town's own movement authority.
ROUTE_STOPS = ["street_1", "bookstore", "riverside"]
ROUTE_TITLE = "坡道到河岸的慢走"


def _snapshot_tree(root: Path) -> dict[str, str]:
    snap: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.suffix != ".lock":
            snap[path.relative_to(root).as_posix()] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    return snap


class _SavedWalkBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="follow-saved-walk-")
        self.root = Path(self._tmp.name)
        (self.root / "phone").mkdir()
        self.write_ecology()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -- real owner entries -------------------------------------------------------
    def write_ecology(self, *, phase: str = "healthy", severity: float = 0.0) -> None:
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(
                {
                    "schema": ECO_SCHEMA,
                    "schema_version": 1,
                    "revision": 0,
                    "illness": {
                        "phase": phase,
                        "severity": severity,
                        "strain_load": 0.5 if phase != "healthy" else 0.0,
                        "rest_active": False,
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf8",
        )

    def save_route(
        self,
        *,
        title: str = ROUTE_TITLE,
        place_ids: list[str] | None = None,
        valid_place_ids: set[str] | None = None,
        now_iso: str = T0,
    ) -> dict:
        stops = list(place_ids if place_ids is not None else ROUTE_STOPS)
        valid = set(valid_place_ids if valid_place_ids is not None else stops)
        state, _reason = outing_view.read_routes_market_state(self.root)
        state, route, changed = outing_view.apply_save_walk_route(
            state,
            title=title,
            place_ids=stops,
            valid_place_ids=valid,
            shared=True,
            now_iso=now_iso,
        )
        self.assertTrue(changed)
        outing_view.write_routes_market_state(self.root, state)
        return route

    # -- collection / controlled selection ---------------------------------------
    def collect(self, now_iso: str = T0) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=now_iso)

    @staticmethod
    def descriptors_by_ref(collected: dict) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for desc in collected.get("descriptors", {}).values():
            ref = str(desc.get("source_ref") or "")
            if ref:
                out.setdefault(ref, desc)
        return out

    def event_for(self, collected: dict, source_ref: str, *, decision_id: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, now_iso: str = T0) -> dict:
        return bridge.settle_v02_v03_round_consequences(
            self.root, event, now_iso=now_iso
        )

    def route_state(self, route_id: str) -> dict:
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        return next(row for row in state["routes"] if row["route_id"] == route_id)

    def bench_visits(self) -> list[dict]:
        state, reason = outing_view.read_bench_bookstore_state(self.root)
        self.assertIsNone(reason)
        return list(state.get("bench_visits") or [])

    def ledgers(self) -> dict:
        path = self.root / "phone" / bridge.CONSEQUENCE_LEDGER_FILENAME
        if not path.is_file():
            return {}
        return dict(json.loads(path.read_text(encoding="utf8")).get("receipts") or {})


class ReadDoesNotDepartTest(_SavedWalkBase):
    def test_01_saved_route_reads_without_setting_out(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.assertEqual(route["walk_state"]["status"], outing_view.WALK_STAGE_NOT_STARTED)
        self.assertEqual(route["walk_state"]["reached_stop_index"], -1)
        self.assertEqual(route["walk_state"]["reached_place_ids"], [])

        # The real read projection exposes the unstarted progress to her, and never to
        # the partner view (that is her own private walking state).
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        subject = outing_view.routes_market_block(
            state=state,
            state_reason=None,
            world_places=outing_view.classify_world_places([]),
            world_available=True,
            world_reason=None,
            album_readability={},
            wallet={"wallet_status": "unavailable",
                    "reason_code": outing_view.GENESIS_NOT_INITIALIZED},
            local_date="2026-11-15",
            subject_view=True,
        )
        subject_route = subject["routes"][0]
        self.assertEqual(subject_route["walk_state"]["status"], "not_started")
        partner = outing_view.routes_market_block(
            state=state,
            state_reason=None,
            world_places=outing_view.classify_world_places([]),
            world_available=True,
            world_reason=None,
            album_readability={},
            wallet={"wallet_status": "unavailable",
                    "reason_code": outing_view.GENESIS_NOT_INITIALIZED},
            local_date="2026-11-15",
            subject_view=False,
        )
        self.assertEqual(len(partner["routes"]), 1)
        self.assertNotIn("walk_state", partner["routes"][0])

        # Collecting the ordinary options is a pure read: it offers the route, but does
        # not walk it, log a visit, or touch the town.
        before = _snapshot_tree(self.root)
        collected = self.collect()
        after = _snapshot_tree(self.root)
        self.assertEqual(before, after)
        descs = self.descriptors_by_ref(collected)
        start = descs[f"route:{route_id}"]
        self.assertEqual(start["action_family"], "strenuous_outing_walk")
        self.assertEqual(start["saved_walk_route_id"], route_id)
        self.assertEqual(start["stage_index"], 0)
        self.assertEqual(start["stage_intent"], "continue")
        self.assertEqual(start["stops"], ROUTE_STOPS)
        self.assertEqual(self.bench_visits(), [])
        self.assertFalse((self.root / "world" / "v05_living_town.json").exists())


class FirstStageTest(_SavedWalkBase):
    def test_02_choosing_the_route_walks_only_the_first_stop(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        collected = self.collect()
        event = self.event_for(collected, f"route:{route_id}", decision_id="walk-1")
        self.assertEqual(event["action_kind"], "STRENUOUS_OUTING_WALK")
        self.assertEqual(event["route_id"], route_id)
        self.assertEqual(event["stage_index"], 0)
        self.assertEqual(event["stage_intent"], "continue")

        first = self.settle(event, now_iso=T0)
        self.assertEqual(first["status"], "APPLIED", first)
        self.assertIn("outing_routes_market", first["slices_updated"])
        self.assertIn("outing_bench_bookstore", first["slices_updated"])
        self.assertIn("v05_living_town", first["slices_updated"])
        self.assertNotIn("managed_artifact", first["slices_updated"])

        walk = first["details"]["strenuous_outing_walk"]
        self.assertEqual(walk["stage_index"], 0)
        self.assertEqual(walk["reached_place_id"], "street_1")
        self.assertEqual(walk["remaining_stops"], 2)
        self.assertTrue(walk["can_continue"])
        self.assertEqual(walk["elevation_delta"], 4)  # home 12m -> bakery_corner 16m
        self.assertIn("uphill_strain", walk["body_tags"])
        self.assertEqual(len(walk["transitions"]), 1)
        self.assertEqual(walk["transitions"][0]["to_spot"], "bakery_corner")
        # The un-walked legs never become body/exertion facts in this round.
        self.assertNotIn("old_bookshop",
                         json.dumps(walk["transitions"], ensure_ascii=False))
        self.assertNotIn("river_pier",
                         json.dumps(walk["transitions"], ensure_ascii=False))

        state_route = self.route_state(route_id)
        self.assertEqual(state_route["walk_state"]["status"], "at_stop")
        self.assertEqual(state_route["walk_state"]["reached_stop_index"], 0)
        self.assertEqual(state_route["walk_state"]["reached_place_ids"], ["street_1"])
        self.assertIn("第一站", state_route["caption"])
        self.assertNotIn("走完", state_route["caption"])

        # Exactly one real stop visit: the one she actually reached.
        visits = self.bench_visits()
        self.assertEqual(len(visits), 1)
        self.assertEqual(visits[0]["place_id"], "street_1")
        self.assertNotIn("bookstore", [row["place_id"] for row in visits])
        self.assertNotIn("riverside", [row["place_id"] for row in visits])

        # Replaying the same Decision is a ledger hit, not a second visit.
        replay = self.settle(event, now_iso=T0)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(len(self.bench_visits()), 1)
        self.assertIn(first["operation_key"], self.ledgers())


class MidpointRestartTest(_SavedWalkBase):
    def test_03_rebuilt_instance_keeps_progress_and_continues_on_choice(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.settle(
            self.event_for(self.collect(), f"route:{route_id}", decision_id="walk-1"),
            now_iso=T0,
        )

        # Rebuild the whole view from disk (the same instance, restarted): the progress
        # is still exactly the first stop, and collecting does not advance it.
        persisted = self.route_state(route_id)
        self.assertEqual(persisted["walk_state"]["status"], "at_stop")
        self.assertEqual(persisted["walk_state"]["reached_place_ids"], ["street_1"])
        self.assertEqual(len(self.bench_visits()), 1)

        collected = self.collect(now_iso=T1)
        descs = self.descriptors_by_ref(collected)
        self.assertNotIn(f"route:{route_id}", descs)
        self.assertIn(f"route:{route_id}:stage:1", descs)
        self.assertIn(f"route:{route_id}:turn_back", descs)
        next_desc = descs[f"route:{route_id}:stage:1"]
        self.assertEqual(next_desc["stage_index"], 1)
        self.assertEqual(next_desc["stage_intent"], "continue")
        self.assertEqual(next_desc["place_id"], "bookstore")
        # Merely restarting and looking changed no visit and no progress.
        self.assertEqual(len(self.bench_visits()), 1)

        second = self.settle(
            self.event_for(collected, f"route:{route_id}:stage:1", decision_id="walk-2"),
            now_iso=T1,
        )
        self.assertEqual(second["status"], "APPLIED", second)
        walk = second["details"]["strenuous_outing_walk"]
        self.assertEqual(walk["stage_index"], 1)
        self.assertEqual(walk["reached_place_id"], "bookstore")
        self.assertEqual(walk["remaining_stops"], 1)
        self.assertEqual(walk["elevation_delta"], 4)  # bakery 16m -> bookshop 20m
        self.assertEqual(walk["transitions"][0]["from_spot"], "bakery_corner")
        self.assertEqual(walk["transitions"][0]["to_spot"], "old_bookshop")

        persisted = self.route_state(route_id)
        self.assertEqual(persisted["walk_state"]["status"], "at_stop")
        self.assertEqual(persisted["walk_state"]["reached_stop_index"], 1)
        self.assertEqual(persisted["walk_state"]["reached_place_ids"],
                         ["street_1", "bookstore"])

        visits = self.bench_visits()
        self.assertEqual([row["place_id"] for row in visits], ["street_1", "bookstore"])
        self.assertNotIn("riverside", [row["place_id"] for row in visits])

        # The last stop completes the walk and offers no further ordinary option.
        collected2 = self.collect(now_iso=T2)
        descs2 = self.descriptors_by_ref(collected2)
        self.assertIn(f"route:{route_id}:stage:2", descs2)
        third = self.settle(
            self.event_for(collected2, f"route:{route_id}:stage:2", decision_id="walk-3"),
            now_iso=T2,
        )
        self.assertEqual(third["status"], "APPLIED", third)
        self.assertEqual(third["details"]["strenuous_outing_walk"]["remaining_stops"], 0)
        self.assertTrue(third["details"]["strenuous_outing_walk"]["transitions"])
        persisted = self.route_state(route_id)
        self.assertEqual(persisted["walk_state"]["status"], "completed")
        self.assertEqual(persisted["walk_state"]["reached_stop_index"], 2)
        visits = self.bench_visits()
        self.assertEqual([row["place_id"] for row in visits],
                         ["street_1", "bookstore", "riverside"])

        descs3 = self.descriptors_by_ref(self.collect(now_iso=T3))
        self.assertNotIn(f"route:{route_id}", descs3)
        self.assertNotIn(f"route:{route_id}:stage:2", descs3)
        self.assertNotIn(f"route:{route_id}:turn_back", descs3)


class TurnBackTest(_SavedWalkBase):
    def test_04_turning_back_records_no_unwalked_stop(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.settle(
            self.event_for(self.collect(), f"route:{route_id}", decision_id="walk-1"),
            now_iso=T0,
        )
        self.assertEqual(len(self.bench_visits()), 1)

        collected = self.collect(now_iso=T1)
        back_event = self.event_for(
            collected, f"route:{route_id}:turn_back", decision_id="back-1"
        )
        self.assertEqual(back_event["stage_intent"], "turn_back")
        self.assertEqual(back_event["route_id"], route_id)

        ended = self.settle(back_event, now_iso=T1)
        self.assertEqual(ended["status"], "APPLIED", ended)
        walk = ended["details"]["strenuous_outing_walk"]
        self.assertEqual(walk["stage_intent"], "turn_back")
        self.assertTrue(walk["returned_home"])
        self.assertIsNone(walk["visit"])
        self.assertEqual(walk["elevation_delta"], -4)  # bakery 16m -> home 12m
        self.assertEqual(walk["transitions"][0]["to_spot"], "home")
        self.assertNotIn("old_bookshop",
                         json.dumps(walk["transitions"], ensure_ascii=False))
        self.assertNotIn("river_pier",
                         json.dumps(walk["transitions"], ensure_ascii=False))

        persisted = self.route_state(route_id)
        self.assertEqual(persisted["walk_state"]["status"], "ended")
        self.assertEqual(persisted["walk_state"]["reached_stop_index"], 0)
        self.assertEqual(persisted["walk_state"]["ended_reason"], "turned_back")
        self.assertIsNotNone(persisted["walk_state"]["ended_at"])

        # Still only the one stop she really reached; no unwalked stop or home visit.
        visits = self.bench_visits()
        self.assertEqual([row["place_id"] for row in visits], ["street_1"])

        # A replay is a ledger hit; an ended route offers no new option at all.
        replay = self.settle(back_event, now_iso=T1)
        self.assertTrue(replay.get("already_applied"), replay)
        descs = self.descriptors_by_ref(self.collect(now_iso=T2))
        self.assertNotIn(f"route:{route_id}", descs)
        self.assertNotIn(f"route:{route_id}:stage:1", descs)
        self.assertNotIn(f"route:{route_id}:turn_back", descs)


class UnprovableRouteTest(_SavedWalkBase):
    def test_05_route_without_explicit_correspondence_keeps_legacy_behaviour(self) -> None:
        stops = ["beach_hut_xyz", "promenade_north_zzz"]
        route = self.save_route(
            title="没有正式对应地点的散步",
            place_ids=stops,
            valid_place_ids=set(stops),
        )
        route_id = route["route_id"]

        # The exact non-conditions are named: no stop has a declared v05 spot.
        mapped, unmapped = bridge._saved_walk_stage_spots(stops)
        self.assertIsNone(mapped)
        self.assertEqual(unmapped, stops)

        collected = self.collect()
        desc = self.descriptors_by_ref(collected)[f"route:{route_id}"]
        self.assertNotIn("saved_walk_route_id", desc)
        self.assertNotIn("stage_index", desc)

        result = self.settle(
            self.event_for(collected, f"route:{route_id}", decision_id="legacy-1"),
            now_iso=T0,
        )
        self.assertEqual(result["status"], "APPLIED", result)
        walk = result["details"]["strenuous_outing_walk"]
        self.assertIn("走完了一趟", walk["caption"])
        # This is the pre-existing one-shot walk, not the staged one: no stage bookkeeping
        # was invented for a route whose correspondence cannot be proven.
        self.assertNotIn("stage_index", walk)
        self.assertNotIn("remaining_stops", walk)
        self.assertEqual([row["place_id"] for row in self.bench_visits()], [stops[0]])


if __name__ == "__main__":
    unittest.main(verbosity=2)

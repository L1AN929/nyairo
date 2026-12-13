#!/usr/bin/env python3
"""0.4 Ch.39 §三: the ordinary walk lets her pick the open-air shortcut or the
sheltered eaves walkway, one controlled choice at the start of the trip.

What is proven here, through the real phone entry in an isolated temp role dir:

* both roads are known, open and offered while she is still at home;
* merely reading the view / the route catalogue does not move her;
* the explicit ``preferred_branch`` she picks changes the walked legs and the
  arrival time (shortcut saves three minutes, eaves keeps the rain off);
* rain changes local exposure, never the choice of road;
* an unknown partner-side closure is not leaked into her route knowledge; she
  learns it only when she really reaches the junction, and can then choose the
  other open road.

Run:  python3 tests/test_shortcut_or_eaves.py
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
_WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
for _p in (str(REPO_ROOT), str(_WORLD_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)

T_HOME = "2026-11-15T09:55:00+08:00"
T_DEPART = "2026-11-15T10:00:00+08:00"


def _tree_snapshot(root: Path) -> list[tuple[str, int, int]]:
    rows: list[tuple[str, int, int]] = []
    if not root.exists():
        return rows
    for path in sorted(root.rglob("*")):
        stat = path.lstat()
        rows.append((str(path.relative_to(root)), stat.st_size, stat.st_mtime_ns))
    return rows


class ShortcutOrEavesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v04-shortcut-or-eaves-")
        self.day_root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------ helpers
    def _read(self, *, now_iso: str = T_HOME, subject: bool = True):
        return read_v04_neighborhood_view(
            self.day_root, has_subject_capability=subject, now_iso=now_iso
        )

    def _mutate(self, payload: dict, *, now_iso: str, actor: str = "subject"):
        return mutate_v04_neighborhood_view(
            self.day_root, payload, actor_side=actor, now_iso=now_iso
        )

    def _rain(self) -> None:
        code, body = self._mutate(
            {"action": "set_local_weather", "weather": "rain", "airflow": "medium"},
            now_iso=T_HOME,
            actor="partner",
        )
        self.assertEqual(code, 200, body)
        self.assertEqual(body["environment"]["weather"], "rain")

    # ------------------------------------------------------------------- tests
    def test_01_both_roads_are_known_open_and_reading_never_departs(self) -> None:
        code, view = self._read()
        self.assertEqual(code, 200, view)
        journey = view["journey"]
        self.assertEqual(journey["state"], "at_place")
        self.assertEqual(journey["current_place_id"], "home")
        self.assertIsNone(journey["target_place_id"])
        self.assertEqual(journey["planned_route_ids"], [])

        catalog = journey["routes_catalog"]
        shortcut = catalog["open_shortcut"]
        eaves = catalog["eaves_walkway"]
        # The same ordinary trip has two real, catalogue-declared roads.
        self.assertEqual(shortcut["endpoints"], ["yard", "street_corner"])
        self.assertEqual(eaves["endpoints"], ["yard", "street_corner"])
        self.assertFalse(shortcut["sheltered"])
        self.assertTrue(eaves["sheltered"])
        self.assertEqual(shortcut["duration_minutes"], 4)
        self.assertEqual(eaves["duration_minutes"], 7)
        # Both are known and open to her: nothing in her own map says closed.
        self.assertFalse(shortcut["known_blocked_to_subject"])
        self.assertFalse(eaves["known_blocked_to_subject"])
        self.assertEqual(journey["discovered_roadblocks"], [])

        # Reading the offered roads is zero-write and does not put her on one.
        before = _tree_snapshot(self.day_root)
        self._read(now_iso=T_HOME)
        self._read(now_iso=T_HOME, subject=False)
        self.assertEqual(_tree_snapshot(self.day_root), before)
        _, still_home = self._read(now_iso=T_HOME)
        self.assertEqual(still_home["journey"]["state"], "at_place")
        self.assertEqual(still_home["journey"]["current_place_id"], "home")

    def test_02_choice_changes_walked_legs_and_arrival_time(self) -> None:
        # Same departure, same destination; only her road choice differs.
        with tempfile.TemporaryDirectory(prefix="v04-shortcut-") as shortcut_dir, \
                tempfile.TemporaryDirectory(prefix="v04-eaves-") as eaves_dir:
            runs = {}
            for label, root, branch in (
                ("shortcut", Path(shortcut_dir), "open_shortcut"),
                ("eaves", Path(eaves_dir), "eaves_walkway"),
            ):
                code, body = mutate_v04_neighborhood_view(
                    root,
                    {
                        "action": "start_journey",
                        "target_place": "bookstore",
                        "preferred_branch": branch,
                    },
                    actor_side="subject",
                    now_iso=T_DEPART,
                )
                self.assertEqual(code, 200, (label, body))
                runs[label] = (root, body)

            shortcut_body = runs["shortcut"][1]
            eaves_body = runs["eaves"][1]
            self.assertEqual(
                shortcut_body["journey"]["planned_route_ids"],
                ["home_to_porch", "porch_to_yard", "open_shortcut", "street_to_bookstore"],
            )
            self.assertEqual(
                eaves_body["journey"]["planned_route_ids"],
                ["home_to_porch", "porch_to_yard", "eaves_walkway", "street_to_bookstore"],
            )
            # 1 + 1 + 4 + 5 = 11 min vs 1 + 1 + 7 + 5 = 14 min.
            self.assertEqual(shortcut_body["journey"]["expected_arrival_at"], "2026-11-15T10:11:00+08:00")
            self.assertEqual(eaves_body["journey"]["expected_arrival_at"], "2026-11-15T10:14:00+08:00")

            # Mid-trip the actually walked leg is the one she picked.
            _, shortcut_mid = read_v04_neighborhood_view(
                runs["shortcut"][0], has_subject_capability=True, now_iso="2026-11-15T10:05:00+08:00"
            )
            _, eaves_mid = read_v04_neighborhood_view(
                runs["eaves"][0], has_subject_capability=True, now_iso="2026-11-15T10:05:00+08:00"
            )
            self.assertEqual(shortcut_mid["journey"]["active_route_id"], "open_shortcut")
            self.assertFalse(shortcut_mid["journey"]["active_route_sheltered"])
            self.assertEqual(
                shortcut_mid["journey"]["transit_location_cn"],
                "在从小院前往街角的路上（露天近道）",
            )
            self.assertEqual(eaves_mid["journey"]["active_route_id"], "eaves_walkway")
            self.assertTrue(eaves_mid["journey"]["active_route_sheltered"])
            self.assertEqual(
                eaves_mid["journey"]["transit_location_cn"],
                "在从小院前往街角的路上（有檐长廊）",
            )
            # Neither has faked an early arrival while still walking.
            self.assertIsNone(shortcut_mid["journey"]["current_place_id"])
            self.assertIsNone(eaves_mid["journey"]["current_place_id"])

            # Arrival happens at the projected times, with different walked totals.
            _, shortcut_done = mutate_v04_neighborhood_view(
                runs["shortcut"][0],
                {"action": "advance_or_turnback_journey", "operation": "advance"},
                actor_side="subject",
                now_iso="2026-11-15T10:12:00+08:00",
            )
            _, eaves_done = mutate_v04_neighborhood_view(
                runs["eaves"][0],
                {"action": "advance_or_turnback_journey", "operation": "advance"},
                actor_side="subject",
                now_iso="2026-11-15T10:15:00+08:00",
            )
            self.assertEqual(shortcut_done["journey"]["state"], "arrived")
            self.assertEqual(eaves_done["journey"]["state"], "arrived")
            self.assertEqual(shortcut_done["journey"]["current_place_id"], "bookstore")
            self.assertEqual(eaves_done["journey"]["current_place_id"], "bookstore")
            self.assertAlmostEqual(
                shortcut_done["journey"]["accumulated_walk_seconds"], 660.0, places=1
            )
            self.assertAlmostEqual(
                eaves_done["journey"]["accumulated_walk_seconds"], 840.0, places=1
            )

    def test_03_rain_changes_exposure_but_never_chooses_for_her(self) -> None:
        self._rain()
        _, view = self._read()
        self.assertEqual(view["environment"]["weather"], "rain")
        self.assertEqual(view["environment"]["ground_by_place"]["street_corner"], "wet")

        # Rain outside, yet she may still take the open-air shortcut...
        code, shortcut = self._mutate(
            {
                "action": "start_journey",
                "target_place": "street_corner",
                "preferred_branch": "open_shortcut",
            },
            now_iso=T_DEPART,
        )
        self.assertEqual(code, 200, shortcut)
        self.assertEqual(shortcut["journey"]["planned_route_ids"][-1], "open_shortcut")

        # ...or the sheltered long way. The weather did not override either pick.
        with tempfile.TemporaryDirectory(prefix="v04-rain-eaves-") as eaves_dir:
            code, eaves = mutate_v04_neighborhood_view(
                Path(eaves_dir),
                {
                    "action": "start_journey",
                    "target_place": "street_corner",
                    "preferred_branch": "eaves_walkway",
                },
                actor_side="subject",
                now_iso=T_DEPART,
            )
            self.assertEqual(code, 200, eaves)
            self.assertEqual(eaves["journey"]["planned_route_ids"][-1], "eaves_walkway")

    def test_04_unknown_closure_is_not_leaked_and_is_seen_at_the_junction(self) -> None:
        # Partner closes the eaves walkway while she is still indoors at home.
        code, _ = self._mutate(
            {"action": "set_roadblock", "route_id": "eaves_walkway", "blocked": True, "reason": "檐下修补"},
            now_iso="2026-11-15T09:00:00+08:00",
            actor="partner",
        )
        self.assertEqual(code, 200)

        # Her own view must not know it yet: both roads still read as open.
        _, home_view = self._read()
        self.assertEqual(home_view["journey"]["discovered_roadblocks"], [])
        self.assertEqual(
            [r["route_id"] for r in home_view["roadblocks"]], []
        )
        self.assertFalse(
            home_view["journey"]["routes_catalog"]["eaves_walkway"]["known_blocked_to_subject"]
        )

        # She picks the eaves walkway on the strength of the open map. The first
        # leg is fine; she only sees the barrier once she really reaches the junction.
        code, departed = self._mutate(
            {
                "action": "start_journey",
                "target_place": "street_corner",
                "preferred_branch": "eaves_walkway",
            },
            now_iso=T_DEPART,
        )
        self.assertEqual(code, 200, departed)
        self.assertEqual(departed["journey"]["state"], "in_transit")
        self.assertEqual(departed["journey"]["active_route_id"], "home_to_porch")
        self.assertNotIn("eaves_walkway", departed["journey"]["discovered_roadblocks"])

        code, halted = self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso="2026-11-15T10:02:00+08:00",
        )
        self.assertEqual(code, 200, halted)
        self.assertEqual(halted["journey"]["state"], "paused_at_node")
        self.assertEqual(halted["journey"]["current_place_id"], "yard")
        self.assertEqual(halted["journey"]["halt_reason"], "ROADBLOCK_ENCOUNTERED")
        self.assertIn("eaves_walkway", halted["journey"]["discovered_roadblocks"])
        self.assertEqual(
            [r["route_id"] for r in halted["roadblocks"]], ["eaves_walkway"]
        )

        # From the junction the other open road is still hers to pick.
        code, rerouted = self._mutate(
            {
                "action": "start_journey",
                "target_place": "street_corner",
                "preferred_branch": "open_shortcut",
            },
            now_iso="2026-11-15T10:03:00+08:00",
        )
        self.assertEqual(code, 200, rerouted)
        self.assertEqual(rerouted["journey"]["state"], "in_transit")
        self.assertEqual(rerouted["journey"]["active_route_id"], "open_shortcut")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""0.4 §39/§42 + 0.3 第 23/26 篇: a read "restored" notice never reopens a road by itself.

The experience under test: the subject already read a public notice warning that
``open_shortcut`` was closed.  Later someone posts a paper saying the shortcut
is restored ("午后恢复").  She reads it too, then really goes out in the
afternoon and still finds the entrance blocked.  Reading the newer claim must
not erase the closure she already knows, must not rewrite it into "currently
passable", and must not let her verify the road from home.  Only the next real
travel -- physically reaching the entrance -- corrects the belief, and both
detour and turn-back stay her choice.

Everything runs through the formal v04 phone endpoints on isolated temp day
roots (no real archives, no product model, no network).  Notice labels are the
only road/notice correspondence: unlabelled text is never guessed.

Run:  python -B -m unittest tests.test_outdated_road_notice -v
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

DAY = "2026-11-20"
T_BLOCK = f"{DAY}T09:00:00+08:00"
T_POST_BLOCK = f"{DAY}T09:05:00+08:00"
T_WALK_BOARD = f"{DAY}T09:06:00+08:00"
T_AT_BOARD = f"{DAY}T09:15:00+08:00"
T_READ_BLOCK = f"{DAY}T09:16:00+08:00"
T_POST_CLEAR = f"{DAY}T13:00:00+08:00"
T_BEFORE_CLEAR_READ = f"{DAY}T13:05:00+08:00"
T_READ_CLEAR = f"{DAY}T13:10:00+08:00"
# 读完后她走回家，再从家出发去验那张“恢复了”的纸；出发前后各差 2/5/20 分钟。
T_WALK_HOME = f"{DAY}T13:20:00+08:00"
T_AT_HOME = f"{DAY}T13:29:00+08:00"
T_DEPART = f"{DAY}T13:30:00+08:00"
T_AT_YARD = f"{DAY}T13:32:00+08:00"
T_REROUTE = f"{DAY}T13:35:00+08:00"
T_ARRIVE = f"{DAY}T13:50:00+08:00"

BOARD = "street_corner"
ROUTE = "open_shortcut"


class TestOutdatedRoadNotice(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="v08-outdated-notice-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------ helpers
    def _mutate(self, payload: dict, *, actor: str = "subject", now_iso: str):
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )

    def _view(self, *, now_iso: str):
        return read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=now_iso
        )

    def _block(self, route_id: str = ROUTE) -> None:
        code, body = self._mutate(
            {"action": "set_roadblock", "route_id": route_id, "blocked": True,
             "reason": "临时围栏施工"},
            actor="partner", now_iso=T_BLOCK,
        )
        self.assertEqual(code, 200, body)

    def _unblock(self, route_id: str = ROUTE) -> None:
        code, body = self._mutate(
            {"action": "set_roadblock", "route_id": route_id, "blocked": False},
            actor="partner", now_iso=f"{DAY}T13:15:00+08:00",
        )
        self.assertEqual(code, 200, body)

    def _post_notice(self, *, title: str, body: str, at: str,
                     route: str | None = None, claim: str | None = None,
                     valid_hours: int = 12) -> str:
        payload: dict = {
            "action": "post_public_notice",
            "title": title,
            "body": body,
            "valid_hours": valid_hours,
        }
        if route is not None:
            payload["related_route_id"] = route
            if claim is not None:
                payload["roadblock_claim"] = claim
        code, posted = self._mutate(payload, actor="partner", now_iso=at)
        self.assertEqual(code, 200, posted)
        return posted["result"]["notice_id"]

    def _read_notice(self, notice_id: str, *, at: str):
        # 公告是钉在公告栏上的纸：读之前她得真的站在那条公告栏前，不是从家里看。
        code, view = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=at
        )
        self.assertEqual(code, 200, view)
        self.assertEqual(view["journey"]["state"], "arrived")
        self.assertEqual(view["journey"]["current_place_id"], BOARD)
        code, body = self._mutate(
            {"action": "read_public_notice", "notice_id": notice_id},
            now_iso=at,
        )
        self.assertEqual(code, 200, body)
        return body

    def _walk_to_notice_board(self) -> None:
        """真的走到街角公告栏：绕有檐长廊，避开已知会封的近路。"""
        self._start_journey(BOARD, branch="eaves_walkway", at=T_WALK_BOARD)
        self._journey_op("advance", at=T_AT_BOARD)

    def _walk_home(self) -> None:
        """读完走回家，让“从家出发”这件事也是真的走过。"""
        self._start_journey("home", branch="eaves_walkway", at=T_WALK_HOME)
        self._journey_op("advance", at=T_AT_HOME)

    @staticmethod
    def _notice(view: dict, notice_id: str) -> dict:
        return next(n for n in view["public_notices"] if n["notice_id"] == notice_id)

    def _start_journey(self, target: str, *, branch: str, at: str):
        code, body = self._mutate(
            {"action": "start_journey", "target_place": target,
             "preferred_branch": branch},
            now_iso=at,
        )
        self.assertEqual(code, 200, body)
        return body

    def _journey_op(self, operation: str, *, at: str):
        code, body = self._mutate(
            {"action": "advance_or_turnback_journey", "operation": operation},
            now_iso=at,
        )
        self.assertEqual(code, 200, body)
        return body

    # ------------------------------------------------------------------- tests
    def test_01_read_restored_notice_keeps_known_closure_and_real_entrance_corrects(self) -> None:
        self._block()
        nid_blocked = self._post_notice(
            title="近路台阶维护", at=T_POST_BLOCK, route=ROUTE, claim="blocked",
            body="今日上午院门至街角近路刷漆暂封，请绕行有檐长廊。",
        )
        self._walk_to_notice_board()
        first_read = self._read_notice(nid_blocked, at=T_READ_BLOCK)
        self.assertIn(ROUTE, first_read["result"]["synced_roadblock_routes"])
        self.assertIn(ROUTE, first_read["result"]["discovered_roadblocks"])

        nid_clear = self._post_notice(
            title="近路午后恢复", at=T_POST_CLEAR, route=ROUTE, claim="clear",
            body="午后近路已恢复通行，可从院门直接往街角。",
        )
        # Before she reads it, the claim is just a sealed sheet: no body, no
        # knowledge change, and no remote reopening from home.
        code, before = self._view(now_iso=T_BEFORE_CLEAR_READ)
        self.assertEqual(code, 200)
        pending = self._notice(before, nid_clear)
        self.assertIsNone(pending["body"])
        self.assertTrue(pending["body_withheld_until_read"])
        self.assertIn(ROUTE, before["journey"]["discovered_roadblocks"])
        self.assertTrue(
            before["journey"]["routes_catalog"][ROUTE]["known_blocked_to_subject"]
        )
        self.assertIn(ROUTE, [r["route_id"] for r in before["roadblocks"]])

        # Reading the "restored" claim does not turn the old word into current
        # passability: no sync, closure still known.
        second_read = self._read_notice(nid_clear, at=T_READ_CLEAR)
        self.assertNotIn(ROUTE, second_read["result"]["synced_roadblock_routes"])
        self.assertIn(ROUTE, second_read["result"]["discovered_roadblocks"])

        # Both papers stay readable as history, with their source and timing.
        code, after = self._view(now_iso=T_READ_CLEAR)
        self.assertEqual(code, 200)
        old = self._notice(after, nid_blocked)
        new = self._notice(after, nid_clear)
        self.assertIn("暂封", old["body"])
        self.assertEqual(old["roadblock_claim"], "blocked")
        self.assertIn("恢复", new["body"])
        self.assertEqual(new["roadblock_claim"], "clear")
        for row, posted, read_at in (
            (old, T_POST_BLOCK, T_READ_BLOCK),
            (new, T_POST_CLEAR, T_READ_CLEAR),
        ):
            self.assertTrue(row["read_by_subject"])
            self.assertEqual(row["posted_at"], posted)
            self.assertEqual(row["read_at"], read_at)
            self.assertEqual(row["text_origin"], "public_notice_board")
            self.assertTrue(row["author_name"])
            self.assertFalse(row["expired"])
        self.assertTrue(
            after["journey"]["routes_catalog"][ROUTE]["known_blocked_to_subject"]
        )
        self.assertIn(ROUTE, [r["route_id"] for r in after["roadblocks"]])

        # She chooses to test the claim on a real trip: the entrance, not the
        # announcement, has the final word.
        self._walk_home()
        departed = self._start_journey("bookstore", branch=ROUTE, at=T_DEPART)
        self.assertEqual(departed["journey"]["state"], "in_transit")
        self.assertEqual(departed["journey"]["active_route_id"], "home_to_porch")

        halted = self._journey_op("advance", at=T_AT_YARD)
        self.assertEqual(halted["journey"]["state"], "paused_at_node")
        self.assertEqual(halted["journey"]["current_place_id"], "yard")
        self.assertEqual(halted["journey"]["halt_reason"], "ROADBLOCK_ENCOUNTERED")
        self.assertIn(ROUTE, halted["journey"]["discovered_roadblocks"])
        # 这一趟走到院子为止确实只走了两分钟（累计步数是跨行程的，不再拿来当这趟的证据）。
        self.assertEqual(halted["journey"]["elapsed_current_trip_seconds"], 120)

        # Detouring is her choice, and it does not erase what she saw.
        rerouted = self._journey_op("reroute", at=T_REROUTE)
        self.assertEqual(rerouted["result"]["outcome"], "rerouted")
        self.assertEqual(rerouted["journey"]["active_route_id"], "eaves_walkway")
        self.assertIn(ROUTE, rerouted["journey"]["discovered_roadblocks"])

        arrived = self._journey_op("advance", at=T_ARRIVE)
        self.assertEqual(arrived["journey"]["state"], "arrived")
        self.assertEqual(arrived["journey"]["current_place_id"], "bookstore")
        self.assertIn(ROUTE, arrived["journey"]["discovered_roadblocks"])

    def test_02_turning_back_after_outdated_notice_is_her_own_choice(self) -> None:
        self._block()
        nid_blocked = self._post_notice(
            title="近路台阶维护", at=T_POST_BLOCK, route=ROUTE, claim="blocked",
            body="院门至街角近路暂封。",
        )
        self._walk_to_notice_board()
        self._read_notice(nid_blocked, at=T_READ_BLOCK)
        nid_clear = self._post_notice(
            title="近路午后恢复", at=T_POST_CLEAR, route=ROUTE, claim="clear",
            body="午后近路已恢复通行。",
        )
        self._read_notice(nid_clear, at=T_READ_CLEAR)

        self._walk_home()
        self._start_journey("bookstore", branch=ROUTE, at=T_DEPART)
        halted = self._journey_op("advance", at=T_AT_YARD)
        self.assertEqual(halted["journey"]["halt_reason"], "ROADBLOCK_ENCOUNTERED")

        turned = self._journey_op("turn_back", at=T_REROUTE)
        self.assertEqual(turned["journey"]["state"], "in_transit")
        self.assertTrue(turned["journey"]["is_turning_back"])
        self.assertEqual(turned["journey"]["target_place_id"], "home")
        self.assertIn(ROUTE, turned["journey"]["discovered_roadblocks"])

        home = self._journey_op("advance", at=T_ARRIVE)
        self.assertEqual(home["journey"]["state"], "arrived")
        self.assertEqual(home["journey"]["current_place_id"], "home")
        self.assertIn(ROUTE, home["journey"]["discovered_roadblocks"])

    def test_03_unlabelled_or_mislabelled_notice_never_guesses_the_road(self) -> None:
        self._block()
        nid_blocked = self._post_notice(
            title="近路台阶维护", at=T_POST_BLOCK, route=ROUTE, claim="blocked",
            body="院门至街角近路暂封。",
        )
        self._walk_to_notice_board()
        self._read_notice(nid_blocked, at=T_READ_BLOCK)

        # Text says the shortcut is open again, but the sheet carries no
        # related_route_id: never infer the road from wording.
        nid_unlabelled = self._post_notice(
            title="午后随手记", at=T_POST_CLEAR,
            body="午后近路已经恢复通行，可以从院门直接过去了。",
        )
        unlabelled_read = self._read_notice(nid_unlabelled, at=T_READ_CLEAR)
        self.assertEqual(unlabelled_read["result"]["synced_roadblock_routes"], [])
        self.assertIn(ROUTE, unlabelled_read["result"]["discovered_roadblocks"])

        # A clear claim explicitly mapped to another route cannot touch this one.
        nid_other = self._post_notice(
            title="河边步道恢复", at=f"{DAY}T13:12:00+08:00",
            route="street_to_riverside", claim="clear",
            body="河边步道午后恢复通行。",
        )
        other_read = self._read_notice(nid_other, at=f"{DAY}T13:14:00+08:00")
        self.assertNotIn(ROUTE, other_read["result"]["synced_roadblock_routes"])
        self.assertIn(ROUTE, other_read["result"]["discovered_roadblocks"])
        self.assertNotIn("street_to_riverside", other_read["result"]["discovered_roadblocks"])

    def test_04_real_open_entrance_corrects_the_belief_not_the_new_notice(self) -> None:
        self._block()
        nid_blocked = self._post_notice(
            title="近路台阶维护", at=T_POST_BLOCK, route=ROUTE, claim="blocked",
            body="院门至街角近路暂封。",
        )
        self._walk_to_notice_board()
        self._read_notice(nid_blocked, at=T_READ_BLOCK)
        nid_clear = self._post_notice(
            title="近路午后恢复", at=T_POST_CLEAR, route=ROUTE, claim="clear",
            body="午后近路已恢复通行。",
        )
        self._read_notice(nid_clear, at=T_READ_CLEAR)

        # The real world really reopens; the subject still has not been there.
        self._unblock()
        self._walk_home()
        code, before = self._view(now_iso=T_DEPART)
        self.assertIn(ROUTE, before["journey"]["discovered_roadblocks"])

        # Only walking onto the now-open entrance clears the stale belief.
        self._start_journey("bookstore", branch=ROUTE, at=T_DEPART)
        arrived = self._journey_op("advance", at=T_ARRIVE)
        self.assertEqual(arrived["journey"]["state"], "arrived")
        self.assertEqual(arrived["journey"]["current_place_id"], "bookstore")
        self.assertNotIn(ROUTE, arrived["journey"]["discovered_roadblocks"])
        self.assertFalse(
            arrived["journey"]["routes_catalog"][ROUTE]["known_blocked_to_subject"]
        )

    def test_05_expired_warning_is_history_not_current_truth(self) -> None:
        # No real roadblock: only an old sheet claiming a closure.
        nid = self._post_notice(
            title="临时的封路提醒", at=T_POST_BLOCK, route=ROUTE, claim="blocked",
            body="上午近路暂封，午后应已恢复。", valid_hours=1,
        )
        # Read four hours later: the paper expired, so it cannot light up a
        # closure; its wording is still preserved as something once said.
        self._walk_to_notice_board()
        read = self._read_notice(nid, at=T_POST_CLEAR)
        self.assertEqual(read["result"]["synced_roadblock_routes"], [])
        self.assertNotIn(ROUTE, read["result"]["discovered_roadblocks"])
        row = read["result"]["read_notices"][0]
        self.assertTrue(row["expired"])
        self.assertEqual(row["roadblock_claim"], "blocked")
        self.assertIn("暂封", row["body"])


if __name__ == "__main__":
    unittest.main()

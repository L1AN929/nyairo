#!/usr/bin/env python3
"""0.4 §39/§42: 公告先到场，再实际阅读。

主体看到的公告是钉在公告栏上的一张纸，不是广播。原来的普通日常链在人在家时就直接给出
``READ_PUBLIC_NOTICE``（``requires_outing=False``），选中就拿到正文并学进封路说法——她一步
都没走，纸就自己跑到眼前了。这里把这一条链补成真实的样子：

* 在家里：普通候选只给「走到公告栏去」这一条既有的出行机会（复用 ``start_journey``），
  不给正文、不标已读；直接调 ``read_public_notice`` 被 owner 拒绝（409 NOT_AT_NOTICE_BOARD）。
* 路上：``journey.current_place_id is None`` 的途中同样拒绝，不用 origin/destination/
  默认 home 冒充到达；同一趟旅程不重开。
* 真正到达带着公告栏能力的地点，只改变旅程事实，不替她读；另外选中 ``READ_PUBLIC_NOTICE``
  才拿到正文、记下 ``read_at`` 与公告自己声明的路况。
* 公告栏是哪一处由世界自己的 ``places[*]["supports"]`` 声明：没有能力就没有候选、读不到；
  把能力声明挪到别的地点，同一套机制照样成立（不硬编码街角）。

测试只用隔离临时日根、真实 owner 动作与受控候选选择；不启动产品模型，也不预写
「已到达 / 已读」。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(REPO_ROOT),
    str(REPO_ROOT / "components"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import v02_v03_daily_loop_bridge as bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
    read_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402

TZ8 = timezone(timedelta(hours=8))
ECO_SCHEMA = "v03.ecology.bridge.v1"

DAY = "2026-11-20"
T0 = f"{DAY}T09:00:00+08:00"
T_REJECT_HOME = f"{DAY}T09:02:00+08:00"
T_DEPART = f"{DAY}T09:05:00+08:00"
T_MID = f"{DAY}T09:07:00+08:00"
T_ARRIVE = f"{DAY}T09:12:00+08:00"
T_READ = f"{DAY}T09:14:00+08:00"
T_WALK_BACK = f"{DAY}T09:20:00+08:00"
T_BACK_YARD = f"{DAY}T09:26:00+08:00"
# 走到旧书店要多走一段街角到书店的石板路（全程 11 分钟），到达时间相应更晚。
T_ARRIVE_BOOKSTORE = f"{DAY}T09:20:00+08:00"
T_READ_OTHER = f"{DAY}T09:22:00+08:00"

NOTICE_TITLE = "近路台阶维护"
NOTICE_BODY = "今日上午院门至街角近路刷漆暂封，请绕行有檐长廊。"
NOTICE_ROUTE = "open_shortcut"
NOTICE_ID = "n_notice_1"

BOARD = "street_corner"
GO_PREFIX = "v04_journey_go:"
NOTICE_PREFIX = "v04_public_notice:"
JOURNEY_STEP_PREFIX = "v04_journey_step:"


def _eco_doc() -> dict:
    return {
        "schema": ECO_SCHEMA,
        "schema_version": 1,
        "revision": 0,
        "illness": {
            "phase": "healthy",
            "severity": 0.0,
            "strain_load": 0.0,
            "rest_active": False,
        },
    }


class PublicNoticeDailyJourneyTest(unittest.TestCase):
    """同一份临时存档：家中被拒 → 出门 → 途中重建 → 到达 → 另选阅读。"""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="notice-daily-journey-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        (self.root / "world").mkdir()
        (self.root / "phone" / "v03_ecology.json").write_text(
            json.dumps(_eco_doc(), ensure_ascii=False), encoding="utf8"
        )

    # -- world / day setup ------------------------------------------------
    def start_day(self) -> None:
        code, body = self._mutate(
            {"action": "set_local_weather", "weather": "clear"}, actor="partner", at=T0
        )
        self.assertEqual(code, 200, body)

    def post_notice(
        self,
        *,
        route: str = NOTICE_ROUTE,
        claim: str = "blocked",
        title: str = NOTICE_TITLE,
        body_text: str = NOTICE_BODY,
    ) -> None:
        code, posted = self._mutate(
            {
                "action": "post_public_notice",
                "notice_id": NOTICE_ID,
                "title": title,
                "body": body_text,
                "valid_hours": 12,
                "related_route_id": route,
                "roadblock_claim": claim,
            },
            actor="partner",
            at=T0,
        )
        self.assertEqual(code, 200, posted)

    def _state_path(self) -> Path:
        return self.root / "world" / "v04_neighborhood_state.json"

    def rewrite_board_capability(self, *, board_on: str | None) -> None:
        """Inject the world fact: which place really declares a notice board.

        The capability lives in ``places[*]["supports"]``; there is no other field
        to declare it, so moving it here is the same mechanism a different world
        would author.
        """
        doc = json.loads(self._state_path().read_text(encoding="utf8"))
        for place in doc["places"].values():
            supports = [s for s in place.get("supports") or [] if s != "public_notice_board"]
            place["supports"] = supports
        if board_on is not None:
            self.assertIn(board_on, doc["places"])
            doc["places"][board_on]["supports"].append("public_notice_board")
        self._state_path().write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf8"
        )

    def clear_shared_shelf(self) -> None:
        """Empty the corner shelf so the notice chain is the only outing offered."""
        doc = json.loads(self._state_path().read_text(encoding="utf8"))
        shelf = doc["public_life"]["shared_shelf"]
        shelf["items"] = {}
        self._state_path().write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf8"
        )

    # -- owner calls ------------------------------------------------------
    def _mutate(self, payload: dict, *, actor: str = "subject", at: str):
        return mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=at
        )

    def _view(self, *, at: str) -> dict:
        code, view = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=at
        )
        self.assertEqual(code, 200, view)
        return view

    def journey(self, *, at: str) -> dict:
        return self._view(at=at)["journey"]

    def notice(self, *, at: str) -> dict:
        return next(
            row for row in self._view(at=at)["public_notices"]
            if row["notice_id"] == NOTICE_ID
        )

    def state_revision(self) -> int:
        return int(json.loads(self._state_path().read_text(encoding="utf8"))["revision"])

    def read_notice_direct(self, *, at: str) -> tuple[int, dict]:
        return self._mutate(
            {"action": "read_public_notice", "notice_id": NOTICE_ID}, at=at
        )

    # -- candidate collection / controlled selection ----------------------
    def collect(self, *, at: str) -> dict:
        return bridge.collect_v02_v03_loop_candidates(self.root, now_iso=at)

    @staticmethod
    def descriptors(collected: dict) -> list[dict]:
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if isinstance(desc, dict)
        ]

    def refs(self, collected: dict, prefix: str) -> list[str]:
        return [
            str(desc.get("source_ref") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("source_ref") or "").startswith(prefix)
        ]

    def outing_targets(self, collected: dict) -> list[str]:
        """Every ordinary outing this round offers, by target place (``start_journey``)."""
        return [
            str((desc.get("v04_payload") or {}).get("target_place") or "")
            for desc in self.descriptors(collected)
            if str(desc.get("v04_action") or "") == "start_journey"
        ]

    def choose(self, collected: dict, source_ref: str, *, decision_id: str, at: str) -> dict:
        event = bridge.v02_v03_round_event_for_selected_candidate(
            collected, source_ref, now_iso=at, decision_id=decision_id
        )
        self.assertIsInstance(event, dict, source_ref)
        return event

    def settle(self, event: dict, *, at: str) -> dict:
        return bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=at)

    # -- independent rebuild in a real new process ------------------------
    def rebuild_journey_in_new_process(self, *, at: str) -> dict:
        code = "\n".join([
            "import json, sys",
            f"for entry in {list(map(str, self._sys_paths()))!r}:",
            "    if entry not in sys.path:",
            "        sys.path.insert(0, entry)",
            "from components.world.scripts import v04_neighborhood_living as v04",
            "root, now_iso = sys.argv[1], sys.argv[2]",
            "journey = v04.project_v04_neighborhood(",
            "    root, has_subject_capability=True, now_iso=now_iso",
            ")['data']['journey']",
            "print(json.dumps({",
            "    'state': journey.get('state'),",
            "    'current_place_id': journey.get('current_place_id'),",
            "    'origin_place_id': journey.get('origin_place_id'),",
            "    'target_place_id': journey.get('target_place_id'),",
            "    'planned_route_ids': list(journey.get('planned_route_ids') or []),",
            "    'discovered_roadblocks': list(journey.get('discovered_roadblocks') or []),",
            "}, ensure_ascii=False))",
        ])
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        proc = subprocess.run(
            [sys.executable, "-B", "-c", code, str(self.root), at],
            capture_output=True, text=True, env=env, cwd=str(REPO_ROOT),
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    @staticmethod
    def _sys_paths() -> tuple[str, ...]:
        return (
            str(REPO_ROOT),
            str(REPO_ROOT / "components"),
            str(REPO_ROOT / "components" / "world" / "scripts"),
            str(REPO_ROOT / "components" / "phone"),
        )

    # ==================================================================
    # 主场景
    # ==================================================================
    def test_notice_takes_a_real_walk_and_is_read_only_after_arrival(self) -> None:
        self.start_day()
        self.clear_shared_shelf()
        self.post_notice()

        # -------- 在家：读不到，也拿不到候选正文；只得到一条出门机会 --------
        self.assertEqual(self.journey(at=T_REJECT_HOME)["current_place_id"], "home")
        code, err = self.read_notice_direct(at=T_REJECT_HOME)
        self.assertEqual(code, 409, err)
        self.assertEqual(err["reason_code"], "NOT_AT_NOTICE_BOARD")
        self.assertNotIn("read_notices", err)
        home_view = self._view(at=T_REJECT_HOME)
        home_notice = next(
            row for row in home_view["public_notices"] if row["notice_id"] == NOTICE_ID
        )
        self.assertIsNone(home_notice["body"])
        self.assertTrue(home_notice["body_withheld_until_read"])
        self.assertFalse(home_notice["read_by_subject"])
        self.assertIsNone(home_notice["read_at"])
        self.assertEqual(home_view["journey"]["discovered_roadblocks"], [])

        home_cues = self.collect(at=T_REJECT_HOME)
        self.assertEqual(self.refs(home_cues, NOTICE_PREFIX), [])
        self.assertEqual(self.refs(home_cues, GO_PREFIX), [f"{GO_PREFIX}{BOARD}"])
        self.assertNotIn(
            NOTICE_BODY,
            json.dumps(self.descriptors(home_cues), ensure_ascii=False, default=str),
        )
        outings = self.outing_targets(home_cues)
        self.assertEqual(outings, [BOARD])
        board_cue = next(
            desc for desc in self.descriptors(home_cues)
            if desc.get("source_ref") == f"{GO_PREFIX}{BOARD}"
        )
        self.assertEqual(board_cue["v04_action"], "start_journey")
        self.assertEqual(board_cue["v04_payload"]["target_place"], BOARD)
        self.assertTrue(board_cue["requires_outing"])

        # -------- 受控选择：她决定出门，真实旅程启动 --------
        go_event = self.choose(
            home_cues, f"{GO_PREFIX}{BOARD}", decision_id="notice-go-1", at=T_DEPART
        )
        departed = self.settle(go_event, at=T_DEPART)
        self.assertEqual(departed["status"], "APPLIED", departed)
        out_journey = self.journey(at=T_DEPART)
        self.assertEqual(out_journey["state"], "in_transit")
        self.assertEqual(out_journey["origin_place_id"], "home")
        self.assertEqual(out_journey["target_place_id"], BOARD)
        # 出门这一步没有替她读任何东西。
        self.assertFalse(self.notice(at=T_DEPART)["read_by_subject"])

        # -------- 途中：仍然读不到，且不重开同一趟旅程 --------
        mid_view = self._view(at=T_MID)
        self.assertEqual(mid_view["journey"]["state"], "in_transit")
        self.assertIsNone(mid_view["journey"]["current_place_id"])
        code, err = self.read_notice_direct(at=T_MID)
        self.assertEqual(code, 409, err)
        self.assertEqual(err["reason_code"], "NOT_AT_NOTICE_BOARD")
        self.assertNotIn("read_notices", err)
        self.assertFalse(self.notice(at=T_MID)["read_by_subject"])
        self.assertEqual(self.journey(at=T_MID)["discovered_roadblocks"], [])

        mid_cues = self.collect(at=T_MID)
        self.assertEqual(self.refs(mid_cues, NOTICE_PREFIX), [])
        self.assertEqual(self.refs(mid_cues, GO_PREFIX), [])
        self.assertEqual(len(self.refs(mid_cues, JOURNEY_STEP_PREFIX)), 1)

        # -------- 真实新进程从同一临时根重读：还是同一趟行程 --------
        rebuilt = self.rebuild_journey_in_new_process(at=T_MID)
        self.assertEqual(rebuilt["state"], "in_transit")
        self.assertIsNone(rebuilt["current_place_id"])
        self.assertEqual(rebuilt["origin_place_id"], "home")
        self.assertEqual(rebuilt["target_place_id"], BOARD)
        self.assertEqual(
            rebuilt["planned_route_ids"],
            departed["details"]["v04_neighborhood"]["result"]["planned_route_ids"],
        )
        self.assertEqual(rebuilt["discovered_roadblocks"], [])

        # -------- 到达：旅程变了，阅读没有自动发生 --------
        step_event = self.choose(
            mid_cues, self.refs(mid_cues, JOURNEY_STEP_PREFIX)[0],
            decision_id="notice-go-2", at=T_ARRIVE,
        )
        arrived = self.settle(step_event, at=T_ARRIVE)
        self.assertEqual(arrived["status"], "APPLIED", arrived)
        self.assertEqual(
            arrived["details"]["v04_neighborhood"]["result"]["state"], "arrived"
        )
        arrived_journey = self.journey(at=T_ARRIVE)
        self.assertEqual(arrived_journey["state"], "arrived")
        self.assertEqual(arrived_journey["current_place_id"], BOARD)
        self.assertFalse(self.notice(at=T_ARRIVE)["read_by_subject"])
        self.assertIsNone(self.notice(at=T_ARRIVE)["body"])
        self.assertEqual(arrived_journey["discovered_roadblocks"], [])

        # -------- 站在公告栏前：这时才有可选的阅读机会 --------
        at_board_cues = self.collect(at=T_ARRIVE)
        self.assertEqual(self.refs(at_board_cues, GO_PREFIX), [])
        read_refs = self.refs(at_board_cues, NOTICE_PREFIX)
        self.assertEqual(read_refs, [f"{NOTICE_PREFIX}{NOTICE_ID}"])
        self.assertNotIn(
            NOTICE_BODY,
            json.dumps(self.descriptors(at_board_cues), ensure_ascii=False, default=str),
        )
        read_cue = next(
            desc for desc in self.descriptors(at_board_cues)
            if desc.get("source_ref") == read_refs[0]
        )
        self.assertEqual(read_cue["v04_action"], "read_public_notice")
        self.assertEqual(read_cue["v04_payload"]["notice_id"], NOTICE_ID)

        # -------- 另选阅读：正文与公告声称的路况才进来 --------
        read_event = self.choose(
            at_board_cues, read_refs[0], decision_id="notice-read-1", at=T_READ
        )
        read_result = self.settle(read_event, at=T_READ)
        self.assertEqual(read_result["status"], "APPLIED", read_result)
        read_details = read_result["details"]["v04_neighborhood"]
        self.assertFalse(read_details["already_applied"])
        self.assertEqual(
            read_details["result"]["read_notices"][0]["body"], NOTICE_BODY
        )
        self.assertIn(
            NOTICE_ROUTE, read_details["result"]["synced_roadblock_routes"]
        )
        self.assertIn(
            NOTICE_ROUTE, read_details["result"]["discovered_roadblocks"]
        )
        read_notice = self.notice(at=T_READ)
        self.assertTrue(read_notice["read_by_subject"])
        self.assertEqual(read_notice["read_at"], T_READ)
        self.assertEqual(read_notice["body"], NOTICE_BODY)
        self.assertEqual(read_notice["roadblock_claim"], "blocked")

        # 同一张纸不会反复成为新的阅读机会。
        self.assertEqual(self.refs(self.collect(at=T_READ), NOTICE_PREFIX), [])

        # -------- 重复的既有 operation key 不重复提交 --------
        revision_after_read = self.state_revision()
        replay = self.settle(read_event, at=T_READ)
        self.assertTrue(replay.get("already_applied"), replay)
        self.assertEqual(self.state_revision(), revision_after_read)
        self.assertEqual(self.notice(at=T_READ)["read_at"], T_READ)

        # -------- 过时/二手说法与真实道路各归各：亲历道路仍能纠正旧公告 --------
        # 她从街角原路走回小院，真的走过那段近路。
        self._mutate(
            {"action": "start_journey", "target_place": "yard",
             "preferred_branch": NOTICE_ROUTE},
            at=T_WALK_BACK,
        )
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            at=T_BACK_YARD,
        )
        back_home = self.journey(at=T_BACK_YARD)
        self.assertEqual(back_home["state"], "arrived")
        self.assertEqual(back_home["current_place_id"], "yard")
        # 真的走过那段路（且它是通的），旧纸上写的封路不再算她已知的路况……
        self.assertNotIn(NOTICE_ROUTE, back_home["discovered_roadblocks"])
        # ……但那张纸本身仍是“当时确实这么写过”，不改写、不删。
        still = self.notice(at=T_BACK_YARD)
        self.assertEqual(still["body"], NOTICE_BODY)
        self.assertEqual(still["roadblock_claim"], "blocked")
        self.assertTrue(still["read_by_subject"])

        print(
            "public-notice-daily-journey:"
            f" 家中拒绝(409, 正文未返回, 候选只有 {GO_PREFIX}{BOARD})"
            f" → 出发({out_journey['origin_place_id']}→{out_journey['target_place_id']})"
            f" → 途中重建(新进程: in_transit, current_place_id=None)"
            f" → 到达({BOARD}, 仍未读)"
            f" → 选中阅读(读后 read_at={read_notice['read_at']}, claim={read_notice['roadblock_claim']})"
            f" → 真实走过近路后 discovered={back_home['discovered_roadblocks']}"
        )

    # ==================================================================
    # 对照一：世上没有公告栏能力 -> 不给候选，也不兜底当作能读
    # ==================================================================
    def test_no_board_capability_emits_no_cue_and_refuses_reading(self) -> None:
        self.start_day()
        self.clear_shared_shelf()
        self.rewrite_board_capability(board_on=None)
        self.post_notice()

        cues = self.collect(at=T_REJECT_HOME)
        self.assertEqual(self.refs(cues, NOTICE_PREFIX), [])
        self.assertEqual(self.outing_targets(cues), [])

        # 真的走到街角也一样读不到：能力不存在，不假设它存在。
        self._mutate({"action": "start_journey", "target_place": BOARD}, at=T_DEPART)
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"}, at=T_ARRIVE
        )
        at_corner = self.journey(at=T_ARRIVE)
        self.assertEqual(at_corner["state"], "arrived")
        self.assertEqual(at_corner["current_place_id"], BOARD)

        code, err = self.read_notice_direct(at=T_READ)
        self.assertEqual(code, 409, err)
        self.assertEqual(err["reason_code"], "NOT_AT_NOTICE_BOARD")
        self.assertNotIn("read_notices", err)
        self.assertFalse(self.notice(at=T_READ)["read_by_subject"])
        self.assertIsNone(self.notice(at=T_READ)["body"])
        self.assertEqual(self.journey(at=T_READ)["discovered_roadblocks"], [])
        self.assertEqual(self.refs(self.collect(at=T_READ), NOTICE_PREFIX), [])

    # ==================================================================
    # 对照二：公告栏声明在另一个地点 -> 同一机制照样成立
    # ==================================================================
    def test_board_declared_elsewhere_uses_the_same_mechanism(self) -> None:
        self.start_day()
        self.clear_shared_shelf()
        other_board = "bookstore"
        self.rewrite_board_capability(board_on=other_board)
        self.post_notice(route="street_to_riverside")

        cues = self.collect(at=T_REJECT_HOME)
        self.assertEqual(self.refs(cues, NOTICE_PREFIX), [])
        self.assertEqual(self.outing_targets(cues), [other_board])
        self.assertEqual(self.refs(cues, GO_PREFIX), [f"{GO_PREFIX}{other_board}"])

        go_event = self.choose(
            cues, f"{GO_PREFIX}{other_board}", decision_id="notice-go-other-1", at=T_DEPART
        )
        departed = self.settle(go_event, at=T_DEPART)
        self.assertEqual(departed["status"], "APPLIED", departed)
        self.assertEqual(self.journey(at=T_DEPART)["target_place_id"], other_board)

        # 走到旧书店（途经街角，但街角已经不是公告栏）。
        step_cues = self.collect(at=T_MID)
        step_event = self.choose(
            step_cues, self.refs(step_cues, JOURNEY_STEP_PREFIX)[0],
            decision_id="notice-go-other-2", at=T_ARRIVE_BOOKSTORE,
        )
        self.settle(step_event, at=T_ARRIVE_BOOKSTORE)
        arrived = self.journey(at=T_ARRIVE_BOOKSTORE)
        self.assertEqual(arrived["state"], "arrived")
        self.assertEqual(arrived["current_place_id"], other_board)
        self.assertFalse(self.notice(at=T_ARRIVE_BOOKSTORE)["read_by_subject"])

        at_board_cues = self.collect(at=T_ARRIVE_BOOKSTORE)
        self.assertEqual(
            self.refs(at_board_cues, NOTICE_PREFIX), [f"{NOTICE_PREFIX}{NOTICE_ID}"]
        )
        read_event = self.choose(
            at_board_cues, f"{NOTICE_PREFIX}{NOTICE_ID}",
            decision_id="notice-read-other-1", at=T_READ_OTHER,
        )
        read_result = self.settle(read_event, at=T_READ_OTHER)
        self.assertEqual(read_result["status"], "APPLIED", read_result)
        self.assertIn(
            "street_to_riverside",
            read_result["details"]["v04_neighborhood"]["result"][
                "synced_roadblock_routes"
            ],
        )
        self.assertEqual(self.notice(at=T_READ_OTHER)["read_at"], T_READ_OTHER)
        self.assertEqual(self.notice(at=T_READ_OTHER)["body"], NOTICE_BODY)
        print(
            "public-notice-daily-journey(elsewhere):"
            f" 候选 {GO_PREFIX}{other_board} → 到达 {arrived['current_place_id']}"
            f" → 读后 read_at={self.notice(at=T_READ_OTHER)['read_at']}"
        )


if __name__ == "__main__":
    unittest.main()

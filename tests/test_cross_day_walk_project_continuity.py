#!/usr/bin/env python3
"""同一隔离角色的一条散步路线，跨日仍能接着走，也能把路上的手记收进私人项目。

这是**整合验收**，不是自然模型自主性证明：全程使用受控选择、显式时间与临时根，
不调用产品模型、产品服务或真实角色数据。测试把已分别落地的机制串成一条链，并只走
现有正式入口：

1. **真实路线 owner**（``outing_places_view``）保存一条多站路线；读路线、收集候选
   都不出发，``walk_state`` 仍是 ``not_started``。
2. **日常候选与轮次结算**（``v02_v03_daily_loop_bridge``）显式选定整条路线后，只走
   第一站：只有 ``street_1`` 产生真实到访，后面的站不记到访、不生成观察。
3. 本趟地点小册里真实写下的亲历文字，使普通日常多出一条 ``keep_walk_note`` 候选；
   收集候选是纯读（整树哈希不变），只有显式选择才由 owner 把手记落进路线。
4. **既有私人项目入口**（``PhoneService.v04_elastic_play_action`` 的
   ``curate_personal_project / add_walk_observation``）只保存手记引用；项目页每次从
   同一路线 owner 重读正文与来源。重建一个新的 ``PhoneService``（＝隔日打开）后，
   仍解析出同一个 ``observation_id`` 与同一段正文。
5. **模拟跨日**：重建服务、读路线、收集候选、时间流逝都不会替她继续走；路线仍停在
   已到达的第一站。显式选择另一条普通日常后，路线原地不动；只有显式选定下一站，
   才真的走到 ``bookstore``，且仍未自动生成第二条观察。

所有落盘都限制在本测试的临时根内；没有真实模型、网络、真实数据或常驻服务调用。

运行：
    /root/nya-venv/bin/python -B -m unittest tests.test_cross_day_walk_project_continuity -v
"""

from __future__ import annotations

import json
import sys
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

from components.life.scripts import v04_elastic_play_learning as engine  # noqa: E402
from components.phone import outing_places_view as outing_view  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.world.scripts import v04_neighborhood_living as v04  # noqa: E402
from tests.test_follow_saved_walk_in_stages import (  # noqa: E402
    ROUTE_STOPS,
    ROUTE_TITLE,
    T0,
    _SavedWalkBase,
    _snapshot_tree,
)

T1 = "2026-11-15T09:15:00+08:00"
T2 = "2026-11-15T09:30:00+08:00"
T_DAY2 = "2026-11-16T09:00:00+08:00"
T_DAY2_LATER = "2026-11-16T09:10:00+08:00"

#: A firsthand sentence she wrote at the first stop during this trip.  It is the real
#: source for the note; nothing below invents a caption, a photo or a weather line.
BOOKLET_TEXT = "坡道街角的窗台积着一层薄灰，午前的光走得很慢。"

PROJECT_ID = "cross-day-walk-book"


class CrossDayWalkProjectContinuityTest(_SavedWalkBase):
    """One temp role root: route -> real stop -> kept note -> project -> next day."""

    # -- real entries / controlled choices ---------------------------------------
    def walk_to(self, route_id: str, source_ref: str, decision_id: str, now_iso: str) -> dict:
        event = self.event_for(
            self.collect(now_iso=now_iso), source_ref, decision_id=decision_id
        )
        result = self.settle(event, now_iso=now_iso)
        self.assertEqual(result["status"], "APPLIED", result)
        return result

    def seed_booklet(self, impression: str, recorded_at: str) -> Path:
        """A real firsthand v04 booklet entry at the first stop, written during this trip."""

        state = v04.default_state()
        state["places"]["street_corner"]["knowledge_status"] = "visited"
        state["public_life"]["place_booklet"]["entries"]["street_corner"] = {
            "place_id": "street_corner",
            "place_name": state["places"]["street_corner"]["name"],
            "quietness_band": "quiet",
            "impression": impression,
            "next_step_hint": None,
            "recorded_at": recorded_at,
        }
        v04.save_state_atomic(self.root, state)
        return self.root / "world" / "v04_neighborhood_state.json"

    def observations(self, route_id: str) -> list[dict]:
        return list(self.route_state(route_id).get("observations") or [])

    def note_ref(self, route_id: str, journey_seq: int = 0, stop_index: int = 0) -> str:
        return f"route:{route_id}:observation:{journey_seq}:{stop_index}"

    # -- the real phone/project surface ------------------------------------------
    def open_service(self) -> "phone_service.PhoneService":
        """One real ``PhoneService`` over this root; rebuilding it is a restart."""

        world_home = self.root / "world"
        world_home.mkdir(parents=True, exist_ok=True)
        instance = {
            "schema_version": phone_service.SCHEMA_INSTANCE,
            "kind": phone_service.KIND_INSTANCE,
            "name": "cross-day-walk-project",
            "subject": "chiyo",
            "local_owner_uid": 0,
            "profile_home": str(self.root),
            "root": str(self.root),
            "world_home": str(world_home),
            "world_id": "w-cross-day-walk-project",
            "supply_socket": str(self.root / "run" / "supply.sock"),
            "private_items_artifact_id": "artifact:" + "a" * 32,
            "reading_artifact_id": "artifact:" + "b" * 32,
            "artifact_grant_id": "grant",
            "workspace_id": "workspace",
            "world_body_socket": str(world_home / "run" / "gateway.sock"),
            "features": {},
        }
        service = phone_service.PhoneService(instance, environment={})
        self.assertEqual(Path(service.root), self.root)
        return service

    def read(self, service, *, subject: bool = True) -> dict:
        code, doc = service.v04_elastic_play(subject_view=subject)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def act_ok(self, service, **payload) -> dict:
        payload.setdefault("project_id", PROJECT_ID)
        payload.setdefault("action", "curate_personal_project")
        code, doc = service.v04_elastic_play_action(payload=dict(payload), subject_view=True)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def entries(self, service, *, subject: bool = True) -> list:
        projects = self.read(service, subject=subject)["personal_projects"]
        project = next(
            (row for row in projects if row.get("project_id") == PROJECT_ID), None
        )
        self.assertIsNotNone(project, projects)
        return project["entries"]

    def persisted_elastic_state(self) -> str:
        return engine.elastic_play_state_path(self.root).read_bytes().decode("utf-8")

    # -- the whole chain ---------------------------------------------------------
    def test_01_same_role_keeps_walk_note_and_project_across_a_simulated_day(self) -> None:
        # (0) A saved route is only a plan: reading it does not set out.
        route = self.save_route()
        route_id = route["route_id"]
        self.assertEqual(route["walk_state"]["status"], outing_view.WALK_STAGE_NOT_STARTED)
        self.assertEqual(route["walk_state"]["reached_stop_index"], -1)
        before = _snapshot_tree(self.root)
        planned = self.descriptors_by_ref(self.collect(now_iso=T0))
        self.assertEqual(_snapshot_tree(self.root), before)
        self.assertIn(f"route:{route_id}", planned)
        self.assertNotIn(f"route:{route_id}:stage:1", planned)
        self.assertEqual(self.bench_visits(), [])
        self.assertEqual(self.observations(route_id), [])

        # (1) Explicitly choosing the route walks exactly the first stop, through the
        #     town's own movement authority.  No unwalked stop becomes a visit.
        walked = self.walk_to(route_id, f"route:{route_id}", "d1-walk-0", T0)
        self.assertEqual(walked["details"]["strenuous_outing_walk"]["reached_place_id"],
                         ROUTE_STOPS[0])
        walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(
            (walk["status"], walk["reached_stop_index"], walk["journey_seq"]),
            (outing_view.WALK_STAGE_AT_STOP, 0, 0),
        )
        self.assertEqual(walk["reached_place_ids"], [ROUTE_STOPS[0]])
        arrival_visits = self.bench_visits()
        self.assertEqual([row["place_id"] for row in arrival_visits], [ROUTE_STOPS[0]])
        self.assertEqual(self.observations(route_id), [])

        # (2) Only this trip's real booklet sentence at the reached stop yields an
        #     ordinary option.  Collecting it is a pure read; choosing it saves the note.
        booklet_path = self.seed_booklet(BOOKLET_TEXT, T1)
        before = _snapshot_tree(self.root)
        collected = self.collect(now_iso=T1)
        self.assertEqual(_snapshot_tree(self.root), before, "candidate collection wrote")
        self.assertEqual(self.observations(route_id), [], "collection saved a note by itself")

        refs = self.descriptors_by_ref(collected)
        note_ref = self.note_ref(route_id, 0, 0)
        self.assertIn(note_ref, refs)
        note_desc = refs[note_ref]
        self.assertEqual(note_desc["action_family"], "keep_walk_note")
        self.assertEqual(note_desc["saved_walk_route_id"], route_id)
        self.assertEqual(
            (note_desc["journey_seq"], note_desc["stop_index"], note_desc["place_id"]),
            (0, 0, ROUTE_STOPS[0]),
        )
        # There is no option for a stop she has not walked, and no private text leaks.
        self.assertNotIn(self.note_ref(route_id, 0, 1), refs)
        self.assertNotIn(self.note_ref(route_id, 0, 2), refs)
        self.assertNotIn(
            BOOKLET_TEXT,
            json.dumps(collected.get("descriptors", {}), ensure_ascii=False),
        )

        event = self.event_for(collected, note_ref, decision_id="d1-keep-note")
        self.assertEqual(event["action_kind"], "KEEP_WALK_NOTE")
        self.assertEqual(
            (event["route_id"], event["journey_seq"], event["stop_index"],
             event["place_id"]),
            (route_id, 0, 0, ROUTE_STOPS[0]),
        )
        self.assertNotIn(BOOKLET_TEXT, json.dumps(event, ensure_ascii=False))

        settled = self.settle(event, now_iso=T2)
        self.assertEqual(settled["status"], "APPLIED", settled)
        self.assertIn("outing_routes_market", settled["slices_updated"])
        # The isolated chain makes no model call; the shared settlement reports it.
        self.assertEqual(settled["llm_calls"], 0)
        # Saving a note is not a world move: no generic outing sync runs for it.
        self.assertNotIn("outing_sync", settled["details"])
        saved = settled["details"]["walk_observation"]
        self.assertEqual(
            (saved["route_id"], saved["journey_seq"], saved["stop_index"],
             saved["place_id"], saved["kind"]),
            (route_id, 0, 0, ROUTE_STOPS[0], "text"),
        )
        self.assertNotIn(BOOKLET_TEXT, json.dumps(settled, ensure_ascii=False))

        notes = self.observations(route_id)
        self.assertEqual(len(notes), 1)
        note = notes[0]
        self.assertEqual(note["observation_id"], saved["observation_id"])
        self.assertEqual(note["text"], BOOKLET_TEXT)
        self.assertEqual(note["source"], "place_booklet")
        self.assertEqual((note["journey_seq"], note["stop_index"]), (0, 0))
        self.assertEqual(note["place_id"], ROUTE_STOPS[0])
        self.assertEqual(note["reached_at"], walk["last_reached_at"])
        self.assertEqual(note["recorded_at"], T2)
        # Only the first stop has an observation; the other stops were never walked.
        self.assertNotIn(ROUTE_STOPS[1], [row["place_id"] for row in notes])
        self.assertNotIn(ROUTE_STOPS[2], [row["place_id"] for row in notes])
        # Saving the note is not another arrival: the one real visit from the walk is
        # still the only bench row, unchanged (same place and same arrival time).  The
        # note-save choice carries ``place_id`` for owner re-validation, so the generic
        # non-home move branch must not re-record her as arriving again.
        self.assertEqual(self.bench_visits(), arrival_visits)
        self.assertEqual(len(self.bench_visits()), 1)
        visit_places = [row["place_id"] for row in self.bench_visits()]
        self.assertEqual(visit_places, [ROUTE_STOPS[0]])

        # (3) The existing private-project entry stores a reference only; the page reads
        #     the body and source back from the same route owner.
        service = self.open_service()
        self.act_ok(service, op="start", purpose_cn="沿路留下的小册",
                    medium_kind="place_booklet")
        walk_ref = {
            "route_id": route_id,
            "observation_id": note["observation_id"],
            "journey_seq": 0,
            "stop_index": 0,
            "place_id": ROUTE_STOPS[0],
        }
        linked = self.act_ok(
            service,
            op="add_walk_observation",
            walk_observation=walk_ref,
            expected_revision=self.read(service)["revision"],
            operation_key="d1-link-walk-note",
        )
        entry = linked["personal_projects"][0]["entries"][0]
        self.assertEqual(entry["entry_status"], "walk_observation")
        self.assertEqual(entry["walk_observation"], walk_ref)
        self.assertTrue(entry["source_available"])
        self.assertEqual(entry["source_excerpt"], BOOKLET_TEXT)
        self.assertEqual(entry["source_kind"], "walk_observation")
        self.assertEqual(entry["source_route_title"], ROUTE_TITLE)
        self.assertEqual(entry["source_place_id"], ROUTE_STOPS[0])
        self.assertEqual(entry["source_journey_seq"], 0)
        self.assertEqual(entry["source_stop_index"], 0)
        self.assertEqual(entry["source_note_source"], "place_booklet")
        self.assertEqual(entry["source_reached_at"], note["reached_at"])
        self.assertEqual(entry["source_recorded_at"], T2)
        persisted = self.persisted_elastic_state()
        self.assertIn(note["observation_id"], persisted)
        self.assertNotIn(BOOKLET_TEXT, persisted, "project store copied the note body")

        # (4) Simulated next day + rebuilt phone service: still the same observation and
        #     body, still the same reached stop, and nothing advanced by reading.
        day2_before = _snapshot_tree(self.root)
        reopened = self.open_service()
        day2_doc = self.read(reopened, subject=True)
        partner_doc = self.read(reopened, subject=False)
        self.assertEqual(_snapshot_tree(self.root), day2_before, "reopen/read wrote state")
        reopened_entry = next(
            row for row in day2_doc["personal_projects"]
            if row.get("project_id") == PROJECT_ID
        )["entries"][0]
        self.assertTrue(reopened_entry["source_available"])
        self.assertEqual(reopened_entry["walk_observation"], walk_ref)
        self.assertEqual(reopened_entry["source_excerpt"], BOOKLET_TEXT)
        self.assertEqual(reopened_entry["source_recorded_at"], T2)
        self.assertNotIn(BOOKLET_TEXT, json.dumps(partner_doc, ensure_ascii=False))

        persisted_walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(
            (persisted_walk["status"], persisted_walk["reached_stop_index"],
             persisted_walk["journey_seq"]),
            (outing_view.WALK_STAGE_AT_STOP, 0, 0),
        )
        self.assertEqual(persisted_walk["reached_place_ids"], [ROUTE_STOPS[0]])
        self.assertEqual(len(self.observations(route_id)), 1)
        self.assertEqual(self.bench_visits(), arrival_visits)

        # (5) On the next day, collecting offers continue / turn back, but never moves
        #     her by itself; the kept note is not offered twice.
        day2_before = _snapshot_tree(self.root)
        day2_collected = self.collect(now_iso=T_DAY2)
        self.assertEqual(_snapshot_tree(self.root), day2_before, "day-2 collection wrote")
        day2_refs = self.descriptors_by_ref(day2_collected)
        self.assertIn(f"route:{route_id}:stage:1", day2_refs)
        self.assertIn(f"route:{route_id}:turn_back", day2_refs)
        self.assertNotIn(f"route:{route_id}", day2_refs)
        self.assertNotIn(f"route:{route_id}:rewalk", day2_refs)
        self.assertNotIn(self.note_ref(route_id, 0, 0), day2_refs)
        self.assertEqual(self.route_state(route_id)["walk_state"]["reached_stop_index"], 0)

        # (6) An explicit *other* ordinary daily leaves the route exactly where it was.
        idle_event = self.event_for(
            day2_collected, "v03_idle:daydream_window", decision_id="d2-idle"
        )
        idle_result = self.settle(idle_event, now_iso=T_DAY2)
        self.assertEqual(idle_result["status"], "APPLIED", idle_result)
        self.assertEqual(idle_result["action_kind"], "MEANINGLESS_IDLE")
        self.assertEqual(idle_result["details"]["meaningless_idle"]["llm_calls"], 0)
        unchanged = self.route_state(route_id)["walk_state"]
        self.assertEqual(
            (unchanged["status"], unchanged["reached_stop_index"],
             unchanged["journey_seq"]),
            (outing_view.WALK_STAGE_AT_STOP, 0, 0),
        )
        self.assertEqual(unchanged["reached_place_ids"], [ROUTE_STOPS[0]])
        self.assertEqual(len(self.observations(route_id)), 1)
        self.assertEqual(self.bench_visits(), arrival_visits)

        # (7) Only an explicit choice of the next stage actually walks it.  The second
        #     stop becomes a real visit, but no observation is auto-generated there.
        later_collected = self.collect(now_iso=T_DAY2_LATER)
        later_refs = self.descriptors_by_ref(later_collected)
        self.assertIn(f"route:{route_id}:stage:1", later_refs)
        second = self.walk_to(
            route_id, f"route:{route_id}:stage:1", "d2-walk-1", T_DAY2_LATER
        )
        self.assertEqual(
            second["details"]["strenuous_outing_walk"]["reached_place_id"], ROUTE_STOPS[1]
        )
        final_walk = self.route_state(route_id)["walk_state"]
        self.assertEqual(
            (final_walk["status"], final_walk["reached_stop_index"],
             final_walk["journey_seq"]),
            (outing_view.WALK_STAGE_AT_STOP, 1, 0),
        )
        self.assertEqual(final_walk["reached_place_ids"], ROUTE_STOPS[:2])
        visit_places = [row["place_id"] for row in self.bench_visits()]
        # The next stage is the only thing that added a visit, and the first stop's
        # original arrival row is still exactly the one recorded before the note.
        self.assertEqual(visit_places, ROUTE_STOPS[:2])
        self.assertEqual(self.bench_visits()[0], arrival_visits[0])
        self.assertNotIn(ROUTE_STOPS[2], visit_places)
        # The kept note stays the single observation from the first stop; arriving at
        # the second stop did not write a note for her.
        notes_again = self.observations(route_id)
        self.assertEqual(len(notes_again), 1)
        self.assertEqual(notes_again[0]["observation_id"], note["observation_id"])
        self.assertEqual(notes_again[0]["text"], BOOKLET_TEXT)
        self.assertEqual(notes_again[0]["stop_index"], 0)
        # The booklet itself was only ever read, never rewritten by the note linkage.
        booklet_doc = json.loads(booklet_path.read_text(encoding="utf-8"))
        booklet_entry = booklet_doc["public_life"]["place_booklet"]["entries"][
            "street_corner"
        ]
        self.assertEqual(booklet_entry.get("impression"), BOOKLET_TEXT)
        self.assertEqual(booklet_entry.get("recorded_at"), T1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

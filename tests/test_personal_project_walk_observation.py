#!/usr/bin/env python3
"""0.2 / Ch.45：她自己走到的一站留下的路线手记，进入同一本私人地点册。

这个文件证明的是真实生产接缝，而不是一份平行副本：

1. 先用**真实路线 owner** 保存一条多站路线，并真的分段走到某站（``bridge`` 的
   候选与结算，和 ``test_follow_saved_walk_in_stages`` 同一入口）；
2. 用**真实手记入口** ``walk_observation_view.record_walk_observation_from_walk``
   在该站保存一条现场手记；
3. 再用**真实主体手机入口** ``PhoneService.v04_elastic_play_action`` 的既有
   ``curate_personal_project`` 动作，把这条手记的引用加进既有私人小册；
4. 小册只存 ``{route_id, observation_id, journey_seq, stop_index, place_id}`` 引用，
   正文不落进小册；换一个新的 ``PhoneService``（＝重建/隔日打开）仍解析出同一条
   observation 与同一段正文；
5. 第二趟走到另一站可再添一条，旧条目原样保留；
6. 未知/未到访站、错 route/journey/stop/place 一律拒绝且零写入；
7. 来源被删后，主体与伙伴都读不回正文；
8. 即使项目页被分享，伙伴视图也拿不到私密路线手记的正文或引用；
9. 同一 ``operation_key`` 重放不产生第二条；同一 ``observation_id`` 换个键也不覆盖；
10. 普通无引用页与原手记页不受影响。

运行：
    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \
        tests.test_personal_project_walk_observation -v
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

from components.phone import outing_places_view as outing_view  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import walk_observation_view as obs_view  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as engine  # noqa: E402
from tests.test_follow_saved_walk_in_stages import (  # noqa: E402
    ROUTE_STOPS,
    ROUTE_TITLE,
    T0,
    _SavedWalkBase,
)

T1 = "2026-11-15T09:15:00+08:00"
T2 = "2026-11-15T09:30:00+08:00"
T3 = "2026-11-15T09:45:00+08:00"
T_DAY2 = "2026-11-16T09:00:00+08:00"

NOTE_A = "坡道街角的窗台积着一层薄灰，午前的光走得很慢。"
NOTE_B = "旧书店临街的那张小桌比想象中安静，翻页声都听得见。"
NOTE_C = "又走到河边，这次水面比上次亮。"

PROJECT_ID = "small-book"


def _ref(note: dict) -> dict:
    return {
        "route_id": note["route_id"],
        "observation_id": note["observation_id"],
        "journey_seq": note["journey_seq"],
        "stop_index": note["stop_index"],
        "place_id": note["place_id"],
    }


class _ProjectWalkObservationBase(_SavedWalkBase):
    """Real walk owner + real hand-note entry + real PhoneService."""

    def open_service(self) -> "phone_service.PhoneService":
        """One real ``PhoneService`` over this root: rebuilding it is a restart."""

        world_home = self.root / "world"
        world_home.mkdir(parents=True, exist_ok=True)
        instance = {
            "schema_version": phone_service.SCHEMA_INSTANCE,
            "kind": phone_service.KIND_INSTANCE,
            "name": "project-walk-observation",
            "subject": "chiyo",
            "local_owner_uid": 0,
            "profile_home": str(self.root),
            "root": str(self.root),
            "world_home": str(world_home),
            "world_id": "w-project-walk-observation",
            "supply_socket": str(self.root / "run" / "supply.sock"),
            "private_items_artifact_id": "artifact:" + "a" * 32,
            "reading_artifact_id": "artifact:" + "b" * 32,
            "artifact_grant_id": "grant",
            "workspace_id": "workspace",
            "world_body_socket": str(world_home / "run" / "gateway.sock"),
            "features": {},
        }
        return phone_service.PhoneService(instance, environment={})

    def read(self, service, *, subject: bool = True) -> dict:
        code, doc = service.v04_elastic_play(subject_view=subject)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def act(self, service, *, subject: bool = True, **payload) -> tuple[int, dict]:
        payload.setdefault("project_id", PROJECT_ID)
        payload.setdefault("action", "curate_personal_project")
        return service.v04_elastic_play_action(payload=dict(payload), subject_view=subject)

    def act_ok(self, service, **payload) -> dict:
        code, doc = self.act(service, **payload)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def start_project(self, service) -> dict:
        return self.act_ok(service, op="start", project_id=PROJECT_ID,
                           purpose_cn="沿路留下的小册", medium_kind="place_booklet")

    def link(self, service, note: dict, *, operation_key: str = "link-note") -> dict:
        return self.act_ok(
            service,
            op="add_walk_observation",
            walk_observation=_ref(note),
            expected_revision=self.read(service)["revision"],
            operation_key=operation_key,
        )

    def walk_to(self, route_id: str, source_ref: str, decision_id: str, now_iso: str) -> dict:
        event = self.event_for(self.collect(now_iso=now_iso), source_ref, decision_id=decision_id)
        result = self.settle(event, now_iso=now_iso)
        self.assertEqual(result["status"], "APPLIED", result)
        return result

    def record(self, route_id: str, *, journey_seq: int, stop_index: int, place_id: str,
               text: str, operation_key: str, now_iso: str) -> dict:
        result = obs_view.record_walk_observation_from_walk(
            self.root,
            route_id=route_id,
            journey_seq=journey_seq,
            stop_index=stop_index,
            place_id=place_id,
            text=text,
            operation_key=operation_key,
            now_iso=now_iso,
        )
        self.assertEqual(result["status"], "APPLIED", result)
        return result["observation"]

    def entries(self, service, *, subject: bool = True) -> list:
        projects = self.read(service, subject=subject)["personal_projects"]
        project = next(
            (row for row in projects if row.get("project_id") == PROJECT_ID), None)
        self.assertIsNotNone(project, projects)
        return project["entries"]

    def persisted_elastic_state(self) -> str:
        return engine.elastic_play_state_path(self.root).read_bytes().decode("utf-8")


class ReferenceOnlyTest(_ProjectWalkObservationBase):
    def test_01_real_walk_note_joins_project_by_reference_and_survives_restart(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)
        note = self.record(route_id, journey_seq=0, stop_index=0, place_id=ROUTE_STOPS[0],
                           text=NOTE_A, operation_key="note-a", now_iso=T1)

        service = self.open_service()
        self.start_project(service)
        data = self.link(service, note)
        entry = data["personal_projects"][0]["entries"][0]

        self.assertEqual(entry["entry_status"], "walk_observation")
        self.assertEqual(entry["walk_observation"], _ref(note))
        self.assertTrue(entry["source_available"])
        self.assertEqual(entry["source_excerpt"], NOTE_A)
        self.assertEqual(entry["source_kind"], "walk_observation")
        self.assertEqual(entry["source_route_title"], ROUTE_TITLE)
        self.assertEqual(entry["source_place_id"], ROUTE_STOPS[0])
        self.assertEqual(entry["source_stop_name"], ROUTE_STOPS[0])
        self.assertEqual(entry["source_journey_seq"], 0)
        self.assertEqual(entry["source_stop_index"], 0)
        self.assertEqual(entry["source_note_source"], "text")
        self.assertEqual(entry["source_reached_at"], note["reached_at"])
        self.assertEqual(entry["source_recorded_at"], T1)

        # 小册落盘只有引用：手记正文仍只在路线 owner 里，不在小册里。
        persisted = self.persisted_elastic_state()
        self.assertIn(note["observation_id"], persisted)
        self.assertNotIn(NOTE_A, persisted)

        # 重建手机服务（隔日打开）：仍指向同一条 observation，正文从来源解析。
        reopened = self.open_service()
        entry = self.entries(reopened)[0]
        self.assertTrue(entry["source_available"])
        self.assertEqual(entry["walk_observation"], _ref(note))
        self.assertEqual(entry["source_excerpt"], NOTE_A)
        self.assertEqual(entry["source_recorded_at"], T1)
        # 读是纯读：重开再读不改写小册。
        before = engine.elastic_play_state_path(self.root).read_bytes()
        self.read(reopened, subject=True)
        self.read(reopened, subject=False)
        self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(), before)


class SecondTripTest(_ProjectWalkObservationBase):
    def test_02_a_second_trip_to_another_stop_adds_a_note_and_keeps_the_first(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "d1-walk-0", T0)
        trip1 = self.record(route_id, journey_seq=0, stop_index=0, place_id=ROUTE_STOPS[0],
                            text=NOTE_A, operation_key="d1-note-0", now_iso=T1)
        self.walk_to(route_id, f"route:{route_id}:stage:1", "d1-walk-1", T1)
        self.walk_to(route_id, f"route:{route_id}:stage:2", "d1-walk-2", T2)

        # 新的一趟：同一路线重走，走到另一站再记一笔。
        self.walk_to(route_id, f"route:{route_id}:rewalk", "d2-rewalk", T_DAY2)
        self.walk_to(route_id, f"route:{route_id}:stage:1", "d2-walk-1", T_DAY2)
        trip2 = self.record(route_id, journey_seq=1, stop_index=1, place_id=ROUTE_STOPS[1],
                            text=NOTE_C, operation_key="d2-note-1", now_iso=T3)
        self.assertEqual((trip1["journey_seq"], trip1["stop_index"]), (0, 0))
        self.assertEqual((trip2["journey_seq"], trip2["stop_index"]), (1, 1))

        service = self.open_service()
        self.start_project(service)
        self.link(service, trip1, operation_key="link-trip1")
        data = self.link(service, trip2, operation_key="link-trip2")
        entries = data["personal_projects"][0]["entries"]
        self.assertEqual([entry["walk_observation"]["observation_id"] for entry in entries],
                         [trip1["observation_id"], trip2["observation_id"]])
        self.assertEqual([entry["source_excerpt"] for entry in entries], [NOTE_A, NOTE_C])
        self.assertEqual([entry["source_journey_seq"] for entry in entries], [0, 1])
        # 第一趟的条目仍原样指向第一趟。
        self.assertEqual(entries[0]["walk_observation"], _ref(trip1))
        self.assertEqual(entries[1]["walk_observation"], _ref(trip2))
        self.assertEqual(self.persisted_elastic_state().count(NOTE_A), 0)
        self.assertEqual(self.persisted_elastic_state().count(NOTE_C), 0)


class RefusalAndWithholdingTest(_ProjectWalkObservationBase):
    def setUp(self) -> None:
        super().setUp()
        route = self.save_route()
        self.route_id = route["route_id"]
        self.walk_to(self.route_id, f"route:{self.route_id}", "walk-1", T0)
        self.note = self.record(self.route_id, journey_seq=0, stop_index=0,
                                place_id=ROUTE_STOPS[0], text=NOTE_A,
                                operation_key="note-a", now_iso=T1)
        self.service = self.open_service()
        self.start_project(self.service)

    def test_03_unknown_unreached_and_wrong_identity_are_refused_with_no_write(self) -> None:
        good = _ref(self.note)
        forged_refs = [
            dict(good, observation_id="wobs-does-not-exist"),
            dict(good, route_id="route-does-not-exist"),
            dict(good, journey_seq=99),
            dict(good, stop_index=1, place_id=ROUTE_STOPS[1]),
            dict(good, place_id=ROUTE_STOPS[1]),
        ]
        for ref in forged_refs:
            before = engine.elastic_play_state_path(self.root).read_bytes()
            code, doc = self.act(
                self.service,
                op="add_walk_observation",
                walk_observation=ref,
                expected_revision=self.read(self.service)["revision"],
            )
            self.assertNotEqual(code, 200, (ref, doc))
            self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(), before, ref)
        self.assertEqual(self.entries(self.service), [])

        # 不许借字段塞副本；伙伴不能替她整理小册；过期修订被拒。
        for extra in (
            dict(walk_observation=good, note_cn="抄一份"),
            dict(walk_observation=good, text="替她写的正文"),
            dict(walk_observation=good, place_id=ROUTE_STOPS[0]),
        ):
            code, _doc = self.act(self.service, op="add_walk_observation",
                                  expected_revision=self.read(self.service)["revision"], **extra)
            self.assertNotEqual(code, 200, extra)
        code, _doc = self.act(self.service, subject=False, op="add_walk_observation",
                              walk_observation=good,
                              expected_revision=self.read(self.service)["revision"])
        self.assertEqual(code, 403)
        code, _doc = self.act(self.service, op="add_walk_observation",
                              walk_observation=good, expected_revision=0)
        self.assertEqual(code, 409)

    def test_04_replay_and_duplicate_observation_never_add_a_second_entry(self) -> None:
        first = self.link(self.service, self.note, operation_key="link-once")
        self.assertEqual(len(first["personal_projects"][0]["entries"]), 1)

        # 同一 operation_key + 同一 payload：幂等重放，不追加。
        code, replay = self.act(
            self.service, op="add_walk_observation", walk_observation=_ref(self.note),
            expected_revision=self.read(self.service)["revision"], operation_key="link-once")
        self.assertEqual(code, 200, replay)
        self.assertEqual(len(self.read(self.service)["personal_projects"][0]["entries"]), 1)

        # 换一个键但同一条 observation：拒绝重复，不覆盖旧条目。
        code, dup = self.act(
            self.service, op="add_walk_observation", walk_observation=_ref(self.note),
            expected_revision=self.read(self.service)["revision"], operation_key="link-again")
        self.assertEqual(code, 409, dup)
        entries = self.entries(self.service)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source_excerpt"], NOTE_A)

    def test_05_deleted_source_is_withheld_from_both_views(self) -> None:
        data = self.link(self.service, self.note, operation_key="link-once")
        entry_id = data["personal_projects"][0]["entries"][0]["entry_id"]
        # 分享项目页不会给路线手记开新的披露通路。
        self.act_ok(self.service, op="share_page", entry_id=entry_id,
                    expected_revision=self.read(self.service)["revision"])
        partner = self.read(self.service, subject=False)
        shown = partner["personal_projects"][0]["entries"][0]
        self.assertFalse(shown["source_available"])
        self.assertEqual(shown["source_excerpt"], "")
        self.assertNotIn(NOTE_A, json.dumps(partner, ensure_ascii=False))
        self.assertNotIn("walk_observation", shown)

        # 来源被删除（observation 不再存在）：主体也读不回正文。
        state, reason = outing_view.read_routes_market_state(self.root)
        self.assertIsNone(reason)
        for route in state["routes"]:
            route["observations"] = []
        outing_view.write_routes_market_state(self.root, state)

        reopened = self.open_service()
        entry = self.entries(reopened)[0]
        self.assertFalse(entry["source_available"])
        self.assertEqual(entry["source_excerpt"], "")
        self.assertNotIn(NOTE_A, json.dumps(self.read(reopened, subject=True), ensure_ascii=False))
        self.assertNotIn(NOTE_A, json.dumps(self.read(reopened, subject=False), ensure_ascii=False))


class OrdinaryPagesStillWorkTest(_ProjectWalkObservationBase):
    def test_06_plain_page_and_hand_note_keep_working_next_to_a_route_note(self) -> None:
        route = self.save_route()
        route_id = route["route_id"]
        self.walk_to(route_id, f"route:{route_id}", "walk-1", T0)
        note = self.record(route_id, journey_seq=0, stop_index=0, place_id=ROUTE_STOPS[0],
                           text=NOTE_A, operation_key="note-a", now_iso=T1)

        service = self.open_service()
        # 普通无引用项目仍可读、可写。
        self.act_ok(service, op="start", project_id="plain-book",
                    purpose_cn="手边小册", medium_kind="place_booklet")
        self.act_ok(service, op="add_field_note", project_id="plain-book", place_id="home",
                    entry_status="visited_noted", note_cn="手写小记")
        plain = next(row for row in self.read(service)["personal_projects"]
                     if row["project_id"] == "plain-book")
        self.assertEqual(plain["entries"][-1]["note_cn"], "手写小记")

        # 路线手记页与普通手记页并存，互不覆盖。
        self.start_project(service)
        self.link(service, note)
        self.act_ok(service, op="add_field_note", place_id="home",
                    entry_status="visited_noted", note_cn="另一页手写")
        entries = self.entries(service)
        self.assertEqual(entries[0]["entry_status"], "walk_observation")
        self.assertEqual(entries[-1]["note_cn"], "另一页手写")
        self.assertEqual(len(entries), 2)


class ExistingSubjectToolTest(unittest.TestCase):
    def test_07_existing_phone_tool_carries_the_walk_note_action(self) -> None:
        sys.path.insert(0, str(ROOT / "chiyo_bundle"))
        try:
            import phone_tool
        finally:
            sys.path.remove(str(ROOT / "chiyo_bundle"))

        payload = {
            "action": "curate_personal_project",
            "op": "add_walk_observation",
            "project_id": PROJECT_ID,
            "walk_observation": {
                "route_id": "route-abc",
                "observation_id": "wobs-abc",
                "journey_seq": 0,
                "stop_index": 0,
                "place_id": "street_1",
            },
            "expected_revision": 3,
            "operation_key": "link-walk-note",
        }
        body = phone_tool._normalize_life_update_payload("v04_elastic_play", dict(payload))
        self.assertEqual(body["walk_observation"], payload["walk_observation"])
        # 身份/越权扫描不会把这条普通主体动作拦下来
        phone_tool._scan_life_payload_security(
            body, surface="v04_elastic_play",
            sub_action="curate_personal_project", top_level=True)
        hint = phone_tool._surface_supported_hint("v04_elastic_play")["core_fields"][
            "curate_personal_project"][0]
        self.assertIn("add_walk_observation", hint)
        self.assertIn("walk_observation(", json.dumps(
            phone_tool._surface_supported_hint("v04_elastic_play")["core_fields"][
                "curate_personal_project"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)

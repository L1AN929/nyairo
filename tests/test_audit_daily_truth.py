"""Regressions through the resident, daily routine and reading owners."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from chiyo_bundle import phone_tool
from tests import test_v08_ch46_seven_day_verification as ch46
from components.life.scripts import life_attention_stance_containment as stance
from components.life.scripts import phone_reading as reading
from components.life.scripts import v09_daily_living_routine as routine
from components.phone import v09_daily_living_view as phone


def booklet_note_submissions():
    """Return real phone responses for the desktop GET and note submit regression."""
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        bound = reading.bind_custom_desk_booklet(
            root, title="海边故事", pages=["第一页", "第二页", "第三页"],
            ta_current_page=2, partner_current_page=1, now_iso="2026-12-05T09:00:00+08:00",
        )
        assert bound["ok"], bound
        get_status, before = phone.read_v09_daily_living_view(root, now_iso="2026-12-05T09:01:00+08:00")
        post_status, after = phone.mutate_v09_daily_living_view(
            root, {"action": "leave_outing_note", "note_cn": "记得带伞"},
            now_iso="2026-12-05T09:02:00+08:00",
        )
        assert (get_status, post_status) == (200, 200), (before, after)
        return {"get": before, "post": after}


class ResidentIdentity(unittest.TestCase):
    def test_two_committed_decisions_hang_the_same_cloth(self):
        # Reuse the real resident + cycle + world fixture without inheriting its old scenario.
        fixture = ch46.TestCh46SevenDayContinuousLife()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.addCleanup(fixture.tearDown)
        fixture.prepare_instance()
        fixture._set_clock(ch46.T0)
        fixture._mutate({"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
                        actor_side="partner", now_iso=fixture._iso())
        cognition = ch46._ScriptedCognition()
        resident, _, _ = fixture._make_epoch(cognition)
        self.addCleanup(resident.stop)
        ref = "v04_courtyard_hang:wet_cloth_main"
        def hang():
            root = fixture._instance_root()
            cues = ch46.bridge.collect_v02_v03_loop_candidates(root, now_iso=fixture._iso())
            rec = fixture._tick(resident, cognition, decision="START", prefix=ref)
            self.assertEqual(rec["due"]["status"], "ACTED", rec["due"])
            self.assertEqual(fixture._state()["drying_items"]["wet_cloth_main"]["support_id"], "yard_line")
            did = rec["due"]["extra"]["decision_id"]
            event = ch46.bridge.v02_v03_round_event_for_selected_candidate(cues, ref, decision_id=did)
            self.assertTrue(did)
            before = fixture._v04_state_path().read_bytes()
            replay = ch46.bridge.settle_v02_v03_round_consequences(root, event, now_iso=fixture._iso())
            self.assertTrue(replay.get("already_applied"), replay)
            self.assertEqual(fixture._v04_state_path().read_bytes(), before)
            return event["operation_key"]
        first = hang()
        fixture._set_clock("2026-10-15T17:00:00+08:00")
        fixture._advance(now_iso=fixture._iso())
        self.assertTrue(fixture._state()["drying_items"]["wet_cloth_main"]["sleeping_dry"])
        fixture._tick(resident, cognition, decision="START", prefix="v04_courtyard_collect:")
        self.assertEqual(fixture._state()["drying_items"]["wet_cloth_main"]["support_id"], "home_rack")
        fixture._set_clock("2026-10-16T09:00:00+08:00")
        fixture._mutate({"action": "hang_or_collect_cloth", "operation": "wet",
                         "item_id": "wet_cloth_main", "target_support": "home_rack"},
                        actor_side="subject", now_iso=fixture._iso())
        self.assertNotEqual(first, hang())


class DailyReceipts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.day = "2026-12-05"

    def now(self, hm):
        return f"{self.day}T{hm}:00+08:00"

    def view(self, hm):
        code, body = phone.read_v09_daily_living_view(self.root, now_iso=self.now(hm))
        self.assertEqual(code, 200, body)
        return body["data"]

    def write(self, hm, action, side="partner", **fields):
        code, body = phone.mutate_v09_daily_living_view(
            self.root, {"action": action, **fields}, actor_side=side, now_iso=self.now(hm))
        self.assertEqual(code, 200, body)
        return body

    def schedule(self, at, title):
        self.write(at, "update_schedule", weekday=6, blocks=[{
            "start_hm": "09:30", "end_hm": "10:00", "primitive": "focused_home",
            "title_cn": title, "location_cn": "书桌"}])

    def test_edit_cannot_create_or_relabel_the_past(self):
        self.schedule("11:00", "读古地图册")
        self.assertEqual(self.view("11:00")["daily_journal"], [])
        fields = {"title_cn": "写明信片", "primitive": "focused_home", "operation_key": "card_start"}
        started = self.write("11:01", "start_activity", side="subject", **fields)
        replay = self.write("11:02", "start_activity", side="subject", **fields)
        activity_id = started["receipt"]["active_override"]["activity_id"]
        self.assertEqual(replay["receipt"]["active_override"]["activity_id"], activity_id)
        self.assertEqual(started["data"]["current_activity"]["activity_id"], activity_id)
        self.assertEqual(self.view("11:03")["current_activity"]["activity_id"], activity_id)
        self.assertEqual(self.view("11:03")["daily_journal"], [])
        finish_fields = {"activity_id": activity_id, "operation_key": "card_finish"}
        self.write("11:11", "finish_activity", side="subject", **finish_fields)
        before = self.view("11:12")["daily_journal"]
        self.assertEqual([row["title_cn"] for row in before], ["完成「写明信片」"])
        self.assertEqual(before[0]["time_hm"], "11:11")
        self.write("11:12", "finish_activity", side="subject", **finish_fields)
        self.schedule("11:13", "昨天的画展")
        after = self.view("11:14")
        self.assertEqual(after["daily_journal"], before)
        self.assertFalse(any("画展" in str(row) for row in after["daily_journal"]))
        self.assertTrue(any("画展" in str(row) for row in after["timeline_slots"]))
        self.assertEqual(after["vitals"]["blocks_done_today"], 1)
        self.day = "2026-12-06"
        self.assertIn("写明信片", self.view("10:00")["yesterday_journal_summary"])

    def bind(self):
        res = reading.bind_custom_desk_booklet(self.root, title="海边故事",
            pages=["第一页", "第二页", "第三页", "第四页", "第五页"], ta_current_page=1,
            partner_current_page=4, now_iso=self.now("08:00"))
        self.assertTrue(res["ok"], res)
        return res["booklet_id"]

    def tick(self, hm):
        return routine.tick_daily_living_routine(self.root, self.now(hm), release_autonomy=False)

    def test_online_schedule_and_activity_timeout_do_not_finish_reading(self):
        self.bind()
        self.schedule("09:00", "读《海边故事》")
        self.tick("09:30")
        for hm in ("09:38", "09:46", "09:54"):
            self.tick(hm)
        self.tick("10:00")
        scheduled = self.view("10:01")
        self.assertEqual(scheduled["desk_booklet_progress"]["ta_current_page"], 1)
        self.assertEqual(scheduled["daily_journal"], [])
        self.write("10:05", "start_activity", side="subject", primitive="focused_home",
                   title_cn="读《海边故事》", duration_minutes=35)
        self.tick("10:05")
        for hm in ("10:13", "10:21", "10:29", "10:37"):
            self.tick(hm)
        self.tick("10:40")
        view = self.view("10:41")
        self.assertEqual(view["desk_booklet_progress"]["ta_current_page"], 1)
        self.assertEqual(view["daily_journal"], [])
        self.assertEqual(view["today_settled_summary"]["traces"], [])

    def test_explicit_reading_finish_and_owner_page_turn_are_separate(self):
        booklet_id = self.bind()
        started = self.write("13:00", "start_activity", side="subject", primitive="focused_home", title_cn="读《海边故事》")
        self.write("13:10", "finish_activity", side="subject", activity_id=started["receipt"]["active_override"]["activity_id"])
        finished = self.view("13:11")
        self.assertEqual([row["title_cn"] for row in finished["daily_journal"]], ["完成「读《海边故事》」"])
        self.assertEqual(finished["desk_booklet_progress"]["ta_current_page"], 1)
        flip = reading.advance_custom_desk_booklet_page(
            self.root, booklet_id=booklet_id, new_page=3, reader_side="subject", now_iso=self.now("13:12")
        )
        self.assertTrue(flip["ok"], flip)
        progress = self.view("13:13")["desk_booklet_progress"]
        self.assertEqual(progress["ta_current_page"], flip["ta_current_page"])
        self.assertEqual(progress["ta_current_page"], 3)
        self.assertEqual(progress["partner_current_page"], 4)
        self.assertEqual(set(progress), {"title", "ta_current_page", "partner_current_page", "total_pages"})
        self.tick("13:14")
        self.assertEqual(self.view("13:15")["desk_booklet_progress"], progress)

    def test_note_submission_preserves_both_bookmarks(self):
        envelopes = booklet_note_submissions()
        before = envelopes["get"]["data"]["desk_booklet_progress"]
        self.assertEqual(before["ta_current_page"], 2)
        self.assertEqual(before["partner_current_page"], 1)
        data = envelopes["post"]["data"]
        self.assertEqual(data["desk_booklet_progress"], before)
        self.assertTrue(any(row["detail_cn"] == "记得带伞" for row in data["daily_journal"]))

    def test_stale_and_unbound_finish_preserve_the_next_activity(self):
        def start(hm, title):
            result = self.write(hm, "start_activity", side="subject", primitive="focused_home", title_cn=title)
            return result["receipt"]["active_override"]["activity_id"]

        first = start("13:00", "写明信片")
        self.write("13:05", "finish_activity", side="subject", activity_id=first)
        second = start("13:06", "整理书桌")
        third = start("13:06", "整理书桌")
        self.assertNotEqual(second, third)
        state_path = routine.daily_living_state_path(self.root)
        before = state_path.read_bytes()
        # A retry for the completed activity, a first submission for the
        # replaced activity, and an old unbound request can all arrive late.
        for fields, expected in (
            ({"activity_id": first}, (409, "ACTIVITY_CHANGED")),
            ({"activity_id": second}, (409, "ACTIVITY_CHANGED")),
            ({}, (400, "ACTIVITY_ID_REQUIRED")),
        ):
            code, result = phone.mutate_v09_daily_living_view(
                self.root, {"action": "finish_activity", **fields}, actor_side="subject", now_iso=self.now("13:08")
            )
            self.assertEqual((code, result["reason_code"]), expected)
            self.assertEqual(state_path.read_bytes(), before)
        view = self.view("13:09")
        self.assertEqual(view["current_activity"]["activity_id"], third)
        self.assertEqual([row["title_cn"] for row in view["daily_journal"]], ["完成「写明信片」"])
        self.write("13:10", "finish_activity", side="subject", activity_id=third)
        self.assertEqual([row["title_cn"] for row in self.view("13:11")["daily_journal"]],
                         ["完成「写明信片」", "完成「整理书桌」"])

    def test_legacy_started_activity_can_be_identified_with_zero_write_read(self):
        self.write("13:00", "start_activity", side="subject", primitive="focused_home", title_cn="整理书桌")
        state_path = routine.daily_living_state_path(self.root)
        doc = json.loads(state_path.read_text(encoding="utf8"))
        doc["active_override"].pop("activity_id")
        state_path.write_text(json.dumps(doc), encoding="utf8")
        before = state_path.read_bytes()
        restored_id = self.view("13:02")["current_activity"]["activity_id"]
        self.assertEqual(self.view("13:07")["current_activity"]["activity_id"], restored_id)
        self.assertEqual(state_path.read_bytes(), before)
        self.write("13:10", "finish_activity", side="subject", activity_id=restored_id)
        self.assertEqual(self.view("13:11")["daily_journal"][0]["title_cn"], "完成「整理书桌」")

    def test_subject_phone_tool_forwards_nested_activity_id_and_reports_refusal(self):
        settings = {"write_enabled": True, "config": {}}
        submitted = []

        def request(_settings, method, endpoint, payload, **_):
            self.assertEqual((method, endpoint), ("POST", "/api/phone/v09/daily-living"))
            submitted.append(payload)
            return phone.mutate_v09_daily_living_view(
                self.root, payload, actor_side="subject", now_iso=self.now("13:09")
            )

        with (
            patch.object(phone_tool, "load_settings", return_value=settings),
            patch.object(phone_tool, "_authorize"),
            patch.object(phone_tool, "_state", return_value=({}, "test-csrf")),
            patch.object(phone_tool, "_subject_capability", return_value="test-subject-capability"),
            patch.object(phone_tool, "_request", side_effect=request),
            patch("chiyo_bundle.companion_extras.record_phone_action_receipt"),
        ):
            for index, outer_key in enumerate((True, False)):
                start = self.write("13:05", "start_activity", side="subject", primitive="focused_home", title_cn="理纸")
                act_id = start["receipt"]["active_override"]["activity_id"]
                args = {"action": "v09_daily_living_act", "payload": {"action": "FINISH_ACTIVITY", "activity_id": act_id}}
                key = f"finish_{index}"
                (args if outer_key else args["payload"])["operation_key"] = key
                result = json.loads(phone_tool.phone_handler(args))
                self.assertTrue(result["ok"], result)
                self.assertEqual(submitted[-1], {"action": "finish_activity", "activity_id": act_id, "operation_key": key})
            refused = json.loads(phone_tool.phone_handler(
                {"action": "v09_daily_living_act", "payload": {"action": "finish_activity"}}
            ))
            self.assertEqual(refused["reason_code"], "ACTIVITY_ID_REQUIRED", refused)
            self.assertIn("重新读取日常作息", refused["message"])

    def test_offline_resume_does_not_finish_book_or_work(self):
        self.bind()
        self.schedule("09:00", "读《海边故事》")
        self.tick("09:35")
        self.day = "2026-12-08"
        result = self.tick("11:00")
        self.assertIsNotNone(result)
        self.assertFalse(any(e.startswith(("book", "desk_booklet", "trace:", "memory:"))
                             for e in result["settled_events"]))
        view = self.view("11:01")
        self.assertEqual(view["desk_booklet_progress"]["ta_current_page"], 1)
        self.assertEqual(view["daily_journal"], [])
        self.assertEqual(view["yesterday_journal_summary"], "")
        state = {}
        marker = {"ticked_at": "2026-12-05T13:58:00+08:00", "local_date": "2026-12-05",
                  "kind": "focused_home", "primitive": "focused_home", "started_hm": "13:30",
                  "effect": {"verb": "ADVANCE_ARC", "arc_id": "arc1",
                             "publish_creation": {"title_cn": "旧计划", "creation_kind": "booklet"}}}
        settled = routine.settle_slot_transition_effects(self.root, state, marker, view,
                                                         datetime.fromisoformat(self.now("11:02")))
        self.assertEqual(settled["settled_events"], [])
        self.assertEqual(settled["memory_events"], [])
        self.assertFalse(state.get("settled_traces"))

    def test_old_synthetic_history_is_retained_but_hidden(self):
        self.schedule("11:00", "未执行安排")
        state_path = routine.daily_living_state_path(self.root)
        doc = json.loads(state_path.read_text(encoding="utf8"))
        ghost = {"time_hm": "09:30", "kind": "focused_home", "title_cn": "补出来的经历"}
        doc["journal_history"][self.day] = [ghost]
        doc["settled_traces"] = [{"local_date": self.day, "slot_key": "done:old",
                                  "at": self.now("10:00"), "primitive": "focused_home",
                                  "summary_cn": ghost["title_cn"]}]
        state_path.write_text(json.dumps(doc), encoding="utf8")
        self.assertEqual(self.view("11:01")["daily_journal"], [])
        self.assertEqual(self.view("11:01")["today_settled_summary"]["traces"], [])
        self.schedule("11:02", "再编辑")
        self.assertIn(ghost, json.loads(state_path.read_text(encoding="utf8"))["journal_history"][self.day])
        self.day = "2026-12-06"
        self.assertEqual(self.view("11:03")["yesterday_journal_summary"], "")

    def test_planner_context_reads_verified_yesterday_receipts(self):
        self.schedule("11:00", "未执行安排")
        state_path = routine.daily_living_state_path(self.root)
        doc = json.loads(state_path.read_text(encoding="utf8"))
        doc["yesterday_journal_summary"] = "合成的昨天摘要"
        previous = "2026-12-04"
        doc["journal_history"][previous] = [
            {"time_hm": "11:00", "title_cn": "合成的一节课", "kind": "studying"}
        ]
        now = datetime.fromisoformat(self.now("11:03"))
        self.assertEqual(routine._build_safe_llm_context(doc, now, self.root)["recent_yesterday_summary"], "")
        doc["journal_history"][previous].append({
            "time_hm": "12:00", "title_cn": "完成「整理书桌」", "kind": "activity_finish",
            "receipt_ref": "activity_finish:activity_1",
        })
        summary = routine._build_safe_llm_context(doc, now, self.root)["recent_yesterday_summary"]
        self.assertIn("完成「整理书桌」", summary)
        self.assertNotIn("合成", summary)

    def test_gap_in_same_slot_cannot_be_erased_by_later_heartbeat(self):
        self.bind()
        self.write("13:00", "start_activity", side="subject", primitive="focused_home",
                   title_cn="读《海边故事》", duration_minutes=90)
        self.tick("13:00")
        self.tick("14:15")
        self.tick("14:23")
        self.tick("14:30")
        self.assertEqual(self.view("14:31")["desk_booklet_progress"]["ta_current_page"], 1)

    def test_online_schedule_cannot_publish_a_creation(self):
        self.schedule("09:00", "编小册")
        state_path = routine.daily_living_state_path(self.root)
        self.tick("09:54")
        state = json.loads(state_path.read_text(encoding="utf8"))
        state["last_tick_marker"]["effect"] = {
            "verb": "ADVANCE_ARC",
            "publish_creation": {"title_cn": "仅有草案", "creation_kind": "booklet"},
        }
        state_path.write_text(json.dumps(state), encoding="utf8")
        result = self.tick("10:00")
        self.assertIsNotNone(result)
        self.assertFalse(any(event.startswith("creation_world:") for event in result["settled_events"]))
        self.assertFalse(self.view("10:01")["daily_journal"])

    def test_reading_progress_and_authored_stance_versions(self):
        (self.root / "supply").mkdir()
        (self.root / "supply" / "reading_materials.json").write_text(json.dumps({"materials": [
            {"material_id": "moss", "title": "苔藓", "source_revision": "r1",
             "obtained_pages": [1], "total_pages": 12}]}), encoding="utf8")
        def propose(facet, text):
            return stance.apply_attention_stance_containment_action(self.root, {
                "action": "propose_stance", "scope_ref": "moss", "source_revision": "r1",
                "page_or_anchor": "p.1", "text": text, "facet": facet,
                "operation_key": "op_" + facet}, now=self.now("09:00"), subject_view=True)["stance"]["stance_id"]
        original = propose("content", "配土一般")
        sibling = propose("appearance", "封面淡绿")
        def read(key, **fields):
            event = {"operation_key": key, "receipt_ref": "read_" + key,
                     "effect_state": "APPLIED", "scope_ref": "moss",
                     "action_kind": "REVISIT_READING_MATERIAL", **fields}
            res = ch46.bridge.settle_v02_v03_round_consequences(self.root, event, now_iso=self.now("10:00"))
            self.assertTrue(res["ok"], res)
            return stance.read_attention_stance_containment_state(self.root)[0]["stance_domain"]
        first = read("pages", obtained_pages=[1, 2, 3])
        self.assertIn(3, first["obtained_pages_by_scope"]["moss"]["obtained_pages"])
        self.assertEqual(len(first["stances"]), 2)
        for key, fields in (
            ("same", {"revised_stance_text": " 配土一般 "}),
            ("stale", {"revised_stance_text": "更新", "source_revision": "wrong"}),
            ("wrongpage", {"revised_stance_text": "更新", "page_or_anchor": "p.11"}),
            ("version", {"revised_stance_text": "更新", "expected_version": 4}),
        ):
            self.assertEqual(len(read(key, **fields)["stances"]), 2)
        final = read("new", revised_stance_text="湿土试验有对照", facet="content")
        by_id = {row["stance_id"]: row for row in final["stances"]}
        self.assertEqual(by_id[sibling]["status"], "ACTIVE")
        self.assertEqual(by_id[original]["status"], "SUPERSEDED")
        revised = by_id[by_id[original]["superseded_by"]]
        self.assertEqual((revised["text"], revised["source_revision"], revised["page_or_anchor"]),
                         ("湿土试验有对照", "r1", "p.3"))
        self.assertEqual(len(read("repeat_new", revised_stance_text=revised["text"])["stances"]), 3)

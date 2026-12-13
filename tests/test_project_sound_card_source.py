#!/usr/bin/env python3
"""v0.4 第 45 章：她自己的文字声景卡进入既有私人小册（来源引用，不复制私稿）。

这个文件测什么
--------------
1. 她先用**既有普通主体入口**（``POST /api/phone/body/sensory`` 的
   ``capture_sound_card``，走 ``PhoneService.body_sensory_action``）录一张真实声源
   的文字卡 —— 声源来自 World 的当真环境事件，不是编的。
2. 她再把这张卡放进**既有私人小册**（``curate_personal_project`` 的
   ``add_sound_card``，走 ``PhoneService.v04_elastic_play_action``）。
3. 小册里只留 ``{card_id}`` 引用：落盘状态里没有卡的正文；重建组件（换新的
   ``PhoneService``）＝隔日重新打开，仍然认得出来源，并分得清「实际听到的声源」
   「她自己的印象」「没有录音」。
4. 卡本身没共享时，别人读不到这张卡，也不能靠分享页绕开。
5. 原卡被收回共享或删除后，小册不能借旧引用把内容复活。

这里用的是**真的** ``PhoneService`` 和真的来源 resolver（``personal_project_source``），
不是伪 resolver。只有两处夹具：World 快照（``_world``）与业务时钟（``_somatic_now_iso``），
它们不是本单的来源通路。根目录独占在临时目录下。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(ROOT), str(ROOT / "components"),
               str(ROOT / "components" / "life" / "scripts"),
               str(Path(__file__).resolve().parent)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from components.phone import service as phone_service  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as engine  # noqa: E402

AMBIENT_ENV = {"CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "1"}
YESTERDAY = "2026-11-11T16:05:00+09:00"
TODAY = "2026-11-12T09:00:00+09:00"


def _world_snapshot(*, place_id: str = "school", label: str = "学校", home: bool = False,
                    local_time: str = "2026-11-11T16:05:00+09:00",
                    local_date: str = "2026-11-11") -> dict:
    return {
        "ok": True,
        "status": "applied",
        "data": {
            "location": {"status": "available", "place_id": place_id, "label": label,
                         "area_id": "outdoor" if not home else "bedroom", "home": home},
            "world": {"local_time": local_time, "local_date": local_date, "revision": 3},
            "destinations": {"places": [
                {"place_id": "home", "label": "家", "here": home, "reach": "reachable",
                 "route": [place_id, "home"]},
            ]},
            "local_environment": {"status": "available", "light": {"status": "unknown"}},
            "travel": {"status": "idle"},
        },
    }


class _FixtureWorld:
    """A read-only World snapshot stand-in.  Not a source resolver -- only ``snapshot()``."""

    def __init__(self, snapshot: dict) -> None:
        self._snapshot = snapshot

    def snapshot(self) -> dict:
        return self._snapshot


class ProjectSoundCardSource(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        world_home = self.root / "world"
        world_home.mkdir(parents=True, exist_ok=True)
        self.instance = {
            "schema_version": phone_service.SCHEMA_INSTANCE,
            "kind": phone_service.KIND_INSTANCE,
            "name": "project-sound-card",
            "subject": "chiyo",
            "local_owner_uid": 0,
            "profile_home": str(self.root),
            "root": str(self.root),
            "world_home": str(world_home),
            "world_id": "w-project-sound-card",
            "supply_socket": str(self.root / "run" / "supply.sock"),
            "private_items_artifact_id": "artifact:" + "a" * 32,
            "reading_artifact_id": "artifact:" + "b" * 32,
            "artifact_grant_id": "grant",
            "workspace_id": "workspace",
            "world_body_socket": str(world_home / "run" / "gateway.sock"),
            "features": {},
        }
        self.snapshot = _world_snapshot()
        self.service = self._open_service(YESTERDAY)
        self.act(op="start", project_id="small-book", purpose_cn="安静念书的地方小册",
                 medium_kind="place_booklet")

    # -- 真实入口 -------------------------------------------------------------------
    def _open_service(self, now_iso: str) -> "phone_service.PhoneService":
        """One real ``PhoneService`` over this root: a restart is a new instance."""

        service = phone_service.PhoneService(self.instance, environment=dict(AMBIENT_ENV))
        service._world = _FixtureWorld(self.snapshot)
        service._somatic_now_iso = lambda: now_iso
        return service

    def capture(self, *, title: str, impression: str | None = None,
                shared: bool = False, service=None) -> dict:
        payload = {"title": title, "shared": shared}
        if impression is not None:
            payload["impression_note"] = impression
        answer = (service or self.service).body_sensory_action(
            action="capture_sound_card",
            payload=payload,
            subject_view=True,
        )
        self.assertTrue(answer.get("ok"), answer)
        return answer["data"]["sound_card"]

    def read(self, *, subject: bool, service=None) -> dict:
        code, doc = (service or self.service).v04_elastic_play(subject_view=subject)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def act(self, *, subject: bool = True, service=None, **payload) -> tuple[int, dict]:
        payload.setdefault("project_id", "small-book")
        payload.setdefault("action", "curate_personal_project")
        return (service or self.service).v04_elastic_play_action(
            payload=dict(payload), subject_view=subject)

    def act_ok(self, **payload) -> dict:
        code, doc = self.act(**payload)
        self.assertEqual(code, 200, doc)
        return doc["data"]

    def link(self, card_id: str, **extra) -> dict:
        return self.act_ok(op="add_sound_card", sound_card={"card_id": card_id},
                           expected_revision=self.read(subject=True)["revision"], **extra)

    def entries(self, *, subject: bool = True, service=None) -> list:
        return self.read(subject=subject, service=service)["personal_projects"][0]["entries"]

    # -- 1. 真实采集 → 进小册 → 重建后仍认出来源 ------------------------------------
    def test_captured_card_is_referenced_not_copied_and_survives_restart(self) -> None:
        card = self.capture(title="操场边的练习声", impression="风把铜管声吹得很散")
        self.assertFalse(card["has_audio_recording"])
        self.assertFalse(card["quiet_fallback"])
        self.assertEqual(card["heard_sources"], ["操场上传来社团练习的声音"])
        self.assertEqual(card["recorded_at"], YESTERDAY)

        data = self.link(card["card_id"], operation_key="link-sound-card")
        entry = data["personal_projects"][0]["entries"][0]
        self.assertEqual(entry["entry_status"], "sound_card")
        self.assertEqual(entry["sound_card"], {"card_id": card["card_id"]})
        self.assertTrue(entry["source_available"])
        self.assertFalse(entry["source_has_audio_recording"])
        self.assertEqual(entry["source_heard_sources"], ["操场上传来社团练习的声音"])
        self.assertEqual(entry["source_impression_note"], "风把铜管声吹得很散")
        self.assertEqual(entry["source_recorded_at"], YESTERDAY)

        # 落盘状态里只有引用：卡的正文（声源文字、作者印象）没有被复制进小册。
        state_bytes = engine.elastic_play_state_path(self.root).read_bytes().decode("utf-8")
        self.assertIn(card["card_id"], state_bytes)
        self.assertNotIn("操场上传来社团练习的声音", state_bytes)
        self.assertNotIn("风把铜管声吹得很散", state_bytes)

        # 隔日/重建组件：新的 PhoneService 读同一个根，仍然认得这张卡。
        tomorrow = self._open_service(TODAY)
        entry = self.entries(service=tomorrow)[0]
        self.assertTrue(entry["source_available"])
        self.assertEqual(entry["sound_card"], {"card_id": card["card_id"]})
        self.assertEqual(entry["source_heard_sources"], ["操场上传来社团练习的声音"])
        self.assertEqual(entry["source_recorded_at"], YESTERDAY)
        self.assertFalse(entry["source_has_audio_recording"])
        self.assertIn("没有录音", entry["source_excerpt"])
        self.assertIn("她自己的印象", entry["source_excerpt"])

        # 读是纯读：重开一次不会改写小册。
        project_bytes = engine.elastic_play_state_path(self.root).read_bytes()
        tomorrow.v04_elastic_play(subject_view=True)
        tomorrow.v04_elastic_play(subject_view=False)
        self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(), project_bytes)

    # -- 2. 私下时别人读不到；分享页不授予私卡许可 ----------------------------------
    def test_private_card_stays_private_and_page_share_does_not_widen_it(self) -> None:
        card = self.capture(title="深夜书桌的声音", impression="连钟表声都很轻")
        self.link(card["card_id"])
        entry = self.entries()[0]

        # 未共享：别人既看不到这张卡，也看不到小册页。
        partner = self.read(subject=False)
        self.assertEqual(partner["personal_projects"], [])
        self.assertNotIn("连钟表声都很轻", json.dumps(partner, ensure_ascii=False))

        # 直接分享页会被拒：页不是私卡的披露通路。
        code, doc = self.act(op="share_page", entry_id=entry["entry_id"],
                             expected_revision=self.read(subject=True)["revision"])
        self.assertEqual(code, 409, doc)
        self.assertEqual(self.read(subject=False)["personal_projects"], [])

        # 她用自己的卡工具共享这张卡，才允许分享这一页。
        self.service.body_sensory_action(
            action="set_sound_card_share",
            payload={"card_id": card["card_id"], "shared": True},
            subject_view=True,
        )
        self.act_ok(op="share_page", entry_id=entry["entry_id"],
                    expected_revision=self.read(subject=True)["revision"])
        shared_view = self.read(subject=False)
        shown = shared_view["personal_projects"][0]["entries"][0]
        self.assertTrue(shown["source_available"])
        self.assertIn("连钟表声都很轻", shown["source_excerpt"])
        # 卡的私人正文没有因为分享页而多出来
        self.assertNotIn("private_raw_note_cn", shown)

        # 撤回卡的共享：别人立刻读不到内容，页只剩一个空页。
        self.service.body_sensory_action(
            action="set_sound_card_share",
            payload={"card_id": card["card_id"], "shared": False},
            subject_view=True,
        )
        withheld = self.read(subject=False)["personal_projects"][0]["entries"][0]
        self.assertFalse(withheld["source_available"])
        self.assertEqual(withheld["source_excerpt"], "")
        self.assertNotIn("连钟表声都很轻", json.dumps(self.read(subject=False), ensure_ascii=False))
        # 她自己仍然读得到（卡还在，只是不对外）。
        self.assertTrue(self.entries()[0]["source_available"])

    # -- 3. 删除原卡后，旧引用不能把内容复活 ----------------------------------------
    def test_deleted_card_does_not_resurrect_content_through_the_page(self) -> None:
        card = self.capture(title="檐下细雨", impression="雨点敲着木栏杆", shared=True)
        self.link(card["card_id"])
        entry = self.entries()[0]
        self.act_ok(op="share_page", entry_id=entry["entry_id"],
                    expected_revision=self.read(subject=True)["revision"])
        self.assertTrue(self.read(subject=False)["personal_projects"][0]["entries"][0]["source_available"])

        self.service.body_sensory_action(
            action="remove_sound_card", payload={"card_id": card["card_id"]}, subject_view=True
        )

        for subject in (True, False):
            entry = self.entries(subject=subject)[0]
            self.assertFalse(entry["source_available"], entry)
            self.assertEqual(entry["source_excerpt"], "")
            self.assertNotIn("雨点敲着木栏杆", json.dumps(self.read(subject=subject), ensure_ascii=False))
        # 重建组件也不会把删除的卡读回来。
        tomorrow = self._open_service(TODAY)
        self.assertFalse(self.entries(service=tomorrow)[0]["source_available"])
        self.assertNotIn("檐下细雨", json.dumps(self.read(subject=True, service=tomorrow),
                                               ensure_ascii=False))

    # -- 4. 安静房间的卡：分得清“没有声源/没有录音” ---------------------------------
    def test_quiet_card_keeps_quiet_fallback_and_no_recording(self) -> None:
        self.snapshot = _world_snapshot(place_id="home", label="家", home=True,
                                       local_time="2026-11-11T03:10:00+09:00")
        quiet_service = self._open_service(YESTERDAY)
        card = self.capture(title="凌晨的房间", impression="只听见自己的呼吸",
                            service=quiet_service)
        self.assertTrue(card["quiet_fallback"])
        self.assertEqual(card["heard_sources"], ["quiet_ambient_room"])
        self.assertFalse(card["has_audio_recording"])

        data = self.act_ok(op="add_sound_card", sound_card={"card_id": card["card_id"]},
                           expected_revision=self.read(subject=True, service=quiet_service)["revision"])
        entry = data["personal_projects"][0]["entries"][0]
        self.assertTrue(entry["source_available"])
        self.assertTrue(entry["source_quiet_fallback"])
        self.assertIn("没有可分辨的声源", entry["source_excerpt"])
        self.assertIn("没有录音", entry["source_excerpt"])
        self.assertNotIn("实际听到", entry["source_excerpt"])

    # -- 5. 不许塞副本、不许外来卡、不许过期修订 ------------------------------------
    def test_no_supplied_copy_foreign_card_and_permissions(self) -> None:
        card = self.capture(title="窗边的风")
        revision = self.read(subject=True)["revision"]
        before = engine.elastic_play_state_path(self.root).read_bytes()

        forged = [
            dict(sound_card={"card_id": card["card_id"]}, note_cn="抄一份"),
            dict(sound_card={"card_id": card["card_id"]}, heard_sources=["编的声源"]),
            dict(sound_card={"card_id": card["card_id"]}, impression_note="替她写印象"),
            dict(sound_card={"card_id": "scard-does-not-exist"}),
            dict(sound_card={"card_id": card["card_id"], "artifact_id": "artifact:" + "c" * 32}),
        ]
        for extra in forged:
            code, _doc = self.act(op="add_sound_card", expected_revision=revision, **extra)
            self.assertNotEqual(code, 200, extra)
        self.assertEqual(engine.elastic_play_state_path(self.root).read_bytes(), before)

        # partner 不能替她整理小册；过期修订被拒。
        self.link(card["card_id"])
        code, _doc = self.act(subject=False, op="add_sound_card",
                              sound_card={"card_id": card["card_id"]},
                              expected_revision=self.read(subject=True)["revision"])
        self.assertEqual(code, 403)
        code, _doc = self.act(op="add_sound_card", sound_card={"card_id": card["card_id"]},
                              expected_revision=0)
        self.assertEqual(code, 409)

    # -- 6. 既有普通主体工具确实能把这条动作带过去 ----------------------------------
    def test_existing_subject_tool_carries_the_link_action(self) -> None:
        sys.path.insert(0, str(ROOT / "chiyo_bundle"))
        try:
            import phone_tool
        finally:
            sys.path.remove(str(ROOT / "chiyo_bundle"))

        payload = {
            "action": "curate_personal_project",
            "op": "add_sound_card",
            "project_id": "small-book",
            "sound_card": {"card_id": "scard-916ff21db6cdca10"},
            "expected_revision": 3,
            "operation_key": "link-sound-card",
        }
        body = phone_tool._normalize_life_update_payload("v04_elastic_play", dict(payload))
        self.assertEqual(body["sound_card"], {"card_id": "scard-916ff21db6cdca10"})
        # 身份/越权扫描不会把这条普通主体动作拦下来
        phone_tool._scan_life_payload_security(body, surface="v04_elastic_play",
                                              sub_action="curate_personal_project",
                                              top_level=True)
        self.assertIn("add_sound_card",
                      phone_tool._surface_supported_hint("v04_elastic_play")["core_fields"]
                      ["curate_personal_project"][0])


if __name__ == "__main__":
    unittest.main()

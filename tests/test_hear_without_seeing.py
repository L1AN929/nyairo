#!/usr/bin/env python3
"""0.3 第 23 篇有限视野 + 0.4 第 41 篇 §六、§45：隔墙听到声音，不等于看见或确认。

这个文件测什么
--------------
1. 同一个 ``PhoneService`` 实例、真世界包 ``daily_neighborhood_v1`` 的**真实环境
   事件记录**（``world_ambient_events``）：人在家，直连相邻的 ``street_front`` 有
   可听事件时，``/body/sensory`` 的 ``auditory`` 把它投影成 ``adjacent_unseen_sounds``
   —— 有来源地点、``visual_access=False``、``identity_certainty=sound_only_unverified``。
2. 本人主动留下的文字声景卡走正式入口 ``capture_sound_card``，只取作者声明的
   可听投影；卡不是录音（``has_audio_recording=False``），读感知不会自动造卡。
3. 纯视觉事件（``street_front_shadow``）隔墙不会被写成听到；走到 ``street_front``
   后，同一个真实事件进入现有 ``visual`` 现场观察，但不会因为“看见了”就变成听觉。
4. 缺少作者可听声明的事件，不把整段混合叙述照搬到隔墙可听面：保留“邻处有环境声”
   的未知，不编具体是谁/发生了什么。
5. 关窗/耳机沿用既有衰减门：声音仍在，只是 ``muffled`` / ``headphones_ambient_filter``，
   不写成沉默世界。
6. 重读稳定：同一实例连续读，事件记录不改写、不补生成新事件，世界包目录字节不变；
   制卡只写实例自己的 ``sensory_cards.json``。
7. 旧 v1 包没有声明能力时，清晰单一声源仍按既有读法可读（本文件用 ``wakaba``
   的环卫车事件验证地名不被词表删掉）。

边界：不新增身份核实动作，不把“正确听觉结果”冒充最终感知；测试只声明在场时能
获得的原证据（声源地点、可听文本、未知身份）。夹具只有 World 快照与业务时钟，
事件本身来自世界包的真实投影，不是手写 ``ambient_map``。
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "life" / "scripts"),
    str(Path(__file__).resolve().parent),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import world_ambient_events as ambient  # noqa: E402
import world_runtime_data as wrd  # noqa: E402
from components.phone import sensory_character_view as view  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402

PACKAGE = ROOT / "examples" / "worlds" / "daily_neighborhood_v1"
ENV = {
    "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "1",
    "CHIYO_WORLD_PACKAGE": str(PACKAGE),
}
#: 旧 v1 包：没有可听声明能力，清晰单一声源继续按既有读法保持可读。
V1_PACKAGE = ROOT / "examples" / "worlds" / "wakaba"
V1_ENV = {
    "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "1",
    "CHIYO_WORLD_PACKAGE": str(V1_PACKAGE),
}
TOKYO = ZoneInfo("Asia/Tokyo")

_DAY_CACHE: dict[tuple[str, int], tuple[date, datetime]] = {}


def _find_day(event_type: str, hour: int) -> tuple[date, datetime]:
    """Find a real package day whose only active street_front event is ``event_type``."""

    key = (event_type, hour)
    if key in _DAY_CACHE:
        return _DAY_CACHE[key]
    wrd.reset_cache()
    for offset in range(240):
        day = date(2026, 11, 1) + timedelta(days=offset)
        now = datetime(day.year, day.month, day.day, hour, 0, tzinfo=TOKYO)
        events = ambient.active_ambient_events(
            day,
            now,
            relevant_location_ids={"home", "street_front"},
            environment=ENV,
        )
        street = [
            event["event_type"]
            for event in events
            if event["location_id"] == "street_front"
        ]
        if street == [event_type]:
            _DAY_CACHE[key] = (day, now)
            return day, now
    raise AssertionError(f"no package day found for {event_type} at {hour}:00")


def _digest_tree(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def _world_snapshot(
    *,
    place_id: str,
    label: str,
    area_id: str,
    home: bool,
    now: datetime,
) -> dict:
    return {
        "ok": True,
        "status": "applied",
        "data": {
            "location": {
                "status": "available",
                "place_id": place_id,
                "label": label,
                "area_id": area_id,
                "home": home,
            },
            "world": {
                "local_time": now.isoformat(),
                "local_date": now.date().isoformat(),
                "revision": 3,
            },
            "destinations": {"places": []},
            "local_environment": {"status": "available", "light": {"status": "unknown"}},
            "travel": {"status": "idle"},
        },
    }


class _FixtureWorld:
    """Read-only World snapshot stand-in (test fixture, not a source resolver)."""

    def __init__(self, snapshot: dict) -> None:
        self.snapshot_doc = snapshot

    def snapshot(self) -> dict:
        return self.snapshot_doc


class HearWithoutSeeing(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        world_home = self.root / "world"
        world_home.mkdir(parents=True, exist_ok=True)
        self.instance = {
            "schema_version": phone_service.SCHEMA_INSTANCE,
            "kind": phone_service.KIND_INSTANCE,
            "name": "hear-without-seeing",
            "subject": "chiyo",
            "local_owner_uid": 0,
            "profile_home": str(self.root),
            "root": str(self.root),
            "world_home": str(world_home),
            "world_id": "w-hear-without-seeing",
            "supply_socket": str(self.root / "run" / "supply.sock"),
            "private_items_artifact_id": "artifact:" + "a" * 32,
            "reading_artifact_id": "artifact:" + "b" * 32,
            "artifact_grant_id": "grant",
            "workspace_id": "workspace",
            "world_body_socket": str(world_home / "run" / "gateway.sock"),
            "features": {},
        }
        self.service: phone_service.PhoneService | None = None
        self.day: date | None = None
        self.now: datetime | None = None
        wrd.reset_cache()
        self.addCleanup(wrd.reset_cache)

    # -- official entries -------------------------------------------------------
    def _open(
        self,
        now: datetime,
        *,
        environment: dict | None = None,
        place_id: str = "home",
        label: str = "千代的家",
        area_id: str = "bedroom",
        home: bool = True,
    ) -> phone_service.PhoneService:
        service = phone_service.PhoneService(
            self.instance, environment=dict(environment or ENV)
        )
        service._world = _FixtureWorld(
            _world_snapshot(
                place_id=place_id,
                label=label,
                area_id=area_id,
                home=home,
                now=now,
            )
        )
        service._somatic_now_iso = lambda: now.isoformat()
        self.service = service
        return service

    def _move_to_street(self, now: datetime) -> None:
        assert self.service is not None
        self.service._world = _FixtureWorld(
            _world_snapshot(
                place_id="street_front",
                label="家门前街道",
                area_id="street_front",
                home=False,
                now=now,
            )
        )

    def _sensory(self) -> dict:
        assert self.service is not None
        answer = self.service.body_sensory(subject_view=True)
        self.assertTrue(answer.get("ok"), answer)
        return answer["data"]

    def _capture(self, *, title: str, impression: str | None = None) -> dict:
        assert self.service is not None
        payload: dict = {"title": title}
        if impression is not None:
            payload["impression_note"] = impression
        answer = self.service.body_sensory_action(
            action="capture_sound_card", payload=payload, subject_view=True
        )
        self.assertTrue(answer.get("ok"), answer)
        return answer["data"]["sound_card"]

    def _world_events(self) -> list[dict]:
        assert self.day is not None and self.now is not None
        return ambient.active_ambient_events(
            self.day,
            self.now,
            relevant_location_ids={"home", "street_front"},
            environment=ENV,
        )

    def _use_day(self, event_type: str, hour: int) -> None:
        self.day, self.now = _find_day(event_type, hour)
        self._open(self.now)

    # -- 1. 室内听到相邻真实事件，但看不见也认不出人 ---------------------------
    def test_indoor_hears_adjacent_public_sound_without_seeing_it(self) -> None:
        self._use_day("street_traffic", 16)
        before_events = self._world_events()
        before_digest = _digest_tree(PACKAGE)
        self.assertTrue(
            any(event["event_type"] == "street_traffic" for event in before_events),
            before_events,
        )

        projected = self._sensory()
        auditory = projected["channels"]["auditory"]
        self.assertEqual(auditory["local_sounds"], [])
        self.assertEqual(len(auditory["adjacent_unseen_sounds"]), 1)
        heard = auditory["adjacent_unseen_sounds"][0]
        self.assertEqual(heard["source_id"], "street_traffic")
        self.assertEqual(heard["from_place_id"], "street_front")
        self.assertEqual(heard["from_place_label"], "家门前街道")
        self.assertEqual(heard["summary"], "门前街道上偶尔有车经过的声响")
        self.assertFalse(heard["visual_access"])
        self.assertEqual(heard["identity_certainty"], "sound_only_unverified")
        self.assertEqual(heard["clarity"], "distant_or_doorway")
        # 这不是“看见了车”，视觉通道没有这条现场细节。
        self.assertFalse(
            any("车" in str(cue.get("summary") or "")
                for cue in projected["channels"]["visual"]["visual_cues"])
        )
        self.assertFalse(projected["boundaries"]["adjacent_sound_verifies_identity"])
        self.assertFalse(
            projected["boundaries"]["closed_door_or_window_is_absolute_soundproof"]
        )

        # 读感知是零写：不会自动建卡，也不会改写/新增世界事件。
        self.assertFalse(view.sensory_cards_state_path(self.root).exists())
        again = self._sensory()
        self.assertEqual(
            again["channels"]["auditory"]["adjacent_unseen_sounds"],
            auditory["adjacent_unseen_sounds"],
        )
        self.assertFalse(view.sensory_cards_state_path(self.root).exists())
        self.assertEqual(self._world_events(), before_events)
        self.assertEqual(_digest_tree(PACKAGE), before_digest)

        # 卡是一个动作：只写实例自己的卡状态，不录声音、不写世界包。
        card = self._capture(
            title="门口的车声", impression="隔着一层窗，只听得出来往的车"
        )
        self.assertEqual(
            card["heard_sources"],
            ["[家门前街道·远处传声] 门前街道上偶尔有车经过的声响"],
        )
        self.assertEqual(card["medium"], "text_sound_card")
        self.assertFalse(card["has_audio_recording"])
        self.assertFalse(card["quiet_fallback"])
        self.assertTrue(view.sensory_cards_state_path(self.root).exists())
        self.assertEqual(self._world_events(), before_events)
        self.assertEqual(_digest_tree(PACKAGE), before_digest)

        # 同一实例走到现场：原事件变成同处可听的 local_sounds，现场事实未被改写。
        self._move_to_street(self.now)
        here = self._sensory()["channels"]["auditory"]
        self.assertIn("street_traffic", [row["source_id"] for row in here["local_sounds"]])
        self.assertNotIn(
            "street_traffic",
            [row["source_id"] for row in here["adjacent_unseen_sounds"]],
        )
        self.assertEqual(self._world_events(), before_events)

    # -- 2. 纯视觉事实隔墙不可听；走到现场才进入可见场景 -----------------------
    def test_visual_fact_is_not_heard_through_wall_but_is_visible_when_present(self) -> None:
        self._use_day("street_front_shadow", 16)
        before_events = self._world_events()
        before_digest = _digest_tree(PACKAGE)

        projected = self._sensory()
        auditory = projected["channels"]["auditory"]
        self.assertEqual(auditory["adjacent_unseen_sounds"], [])
        self.assertNotIn("楼影", json.dumps(auditory, ensure_ascii=False))
        self.assertFalse(projected["channels"]["visual"]["visual_cues"])
        card = self._capture(title="家里很安静")
        self.assertTrue(card["quiet_fallback"])
        self.assertEqual(card["heard_sources"], ["quiet_ambient_room"])
        self.assertNotIn("楼影", json.dumps(card, ensure_ascii=False))

        # 走到可见处：原 World 事件的可见细节补进现有视觉现场观察；
        # 它不是声音，声景卡也不再把它写成听到。
        self._move_to_street(self.now)
        here = self._sensory()
        cue_ids = [
            cue["cue_id"] for cue in here["channels"]["visual"]["visual_cues"]
        ]
        self.assertIn("street_front_shadow", cue_ids)
        shadows = [
            cue for cue in here["channels"]["visual"]["visual_cues"]
            if cue["cue_id"] == "street_front_shadow"
        ]
        self.assertEqual(shadows[0]["summary"], "楼影盖住了半条人行道")
        self.assertNotIn(
            "street_front_shadow",
            [row["source_id"] for row in here["channels"]["auditory"]["local_sounds"]],
        )
        self.assertEqual(self._world_events(), before_events)
        self.assertEqual(_digest_tree(PACKAGE), before_digest)

    # -- 3. 未声明混合叙述不当成隔墙可听原文 ---------------------------------
    def test_undeclared_mixed_narration_is_not_copied_through_the_wall(self) -> None:
        self._use_day("street_front_sweeper", 7)
        before_events = self._world_events()
        projected = self._sensory()
        rows = projected["channels"]["auditory"]["adjacent_unseen_sounds"]
        self.assertEqual(len(rows), 1)
        heard = rows[0]
        self.assertEqual(heard["source_id"], "street_front_sweeper")
        self.assertEqual(heard["summary"], view.UNDECLARED_ADJACENT_SOUND_SUMMARY)
        # 清洁工、扫过等现场叙述没有被照搬成“听到的内容”。
        self.assertNotIn("清洁工", heard["summary"])
        self.assertNotIn("扫过", heard["summary"])
        self.assertEqual(heard["identity_certainty"], "sound_only_unverified")

        card = self._capture(title="清晨的门外")
        self.assertEqual(
            card["heard_sources"],
            ["[家门前街道·远处传声] " + view.UNDECLARED_ADJACENT_SOUND_SUMMARY],
        )
        self.assertNotIn("清洁工", json.dumps(card, ensure_ascii=False))

        # 走到同一处也不把未声明的混合叙述算成“听到的声源”；现场事实仍在
        # World 事件记录里，只是不进入文字声景卡的听觉来源。
        self._move_to_street(self.now)
        here = self._sensory()["channels"]["auditory"]
        self.assertNotIn(
            "street_front_sweeper",
            [row["source_id"] for row in here["local_sounds"]],
        )
        standing_card = self._capture(title="站在门口")
        self.assertNotIn("清洁工", json.dumps(standing_card, ensure_ascii=False))
        self.assertEqual(self._world_events(), before_events)

    # -- 4. 关窗/耳机沿用衰减门：声音仍在，不写成沉默世界 ---------------------
    def test_closed_window_and_headphones_attenuate_without_silencing(self) -> None:
        self._use_day("street_traffic", 16)
        closed, _, _ = somatic_view.set_window(
            somatic_view.empty_state(), "closed", self.now.isoformat()
        )
        somatic_view.write_state(self.root, closed)

        projected = self._sensory()
        auditory = projected["channels"]["auditory"]
        self.assertEqual(auditory["attenuation"], "closed_window_not_soundproof")
        self.assertEqual(auditory["clarity"], "muffled")
        self.assertEqual(len(auditory["adjacent_unseen_sounds"]), 1)

        character = view.apply_update_identity(
            view.default_character_pack_state(),
            fields_present={
                "everyday_accessories": [
                    {"kind": "headphones", "label": "轻便耳机", "mode": "ambient_filter"}
                ]
            },
            now_iso=self.now.isoformat(),
        )
        view.write_character_pack_state(self.root, character)
        filtered = self._sensory()["channels"]["auditory"]
        self.assertTrue(filtered["headphones_ambient_filter"])
        self.assertEqual(filtered["attenuation"], "headphones_ambient_filter")
        self.assertEqual(len(filtered["adjacent_unseen_sounds"]), 1)
        self.assertNotEqual(filtered["quietness_band"], "quiet")

    # -- 5. 旧 v1 包没有声明能力，清晰单一声源仍按既有读法可读 -----------------
    def test_legacy_v1_pack_keeps_clear_single_source_readable(self) -> None:
        wrd.reset_cache()
        found: tuple[date, datetime] | None = None
        for offset in range(240):
            day = date(2026, 11, 1) + timedelta(days=offset)
            now = datetime(day.year, day.month, day.day, 10, 0, tzinfo=TOKYO)
            events = ambient.active_ambient_events(
                day,
                now,
                relevant_location_ids={"street_1", "street_2"},
                environment=V1_ENV,
            )
            if any(item["event_type"] == "local_dad2bfd0" for item in events):
                found = (day, now)
                break
        self.assertIsNotNone(found)
        assert found is not None
        self.day, self.now = found
        self._open(
            self.now,
            environment=V1_ENV,
            place_id="street_2",
            label="栞泽小路",
            area_id="street_2",
            home=False,
        )
        projected = self._sensory()
        rows = projected["channels"]["auditory"]["adjacent_unseen_sounds"]
        heard = [row for row in rows if row["source_id"] == "local_dad2bfd0"]
        self.assertEqual(len(heard), 1)
        self.assertEqual(heard[0]["from_place_id"], "street_1")
        self.assertEqual(
            heard[0]["summary"],
            "环卫车逢周一与周四清晨沿栞泽小路收运生活垃圾。",
        )
        self.assertIn("栞泽小路", heard[0]["summary"])
        self.assertEqual(heard[0]["identity_certainty"], "sound_only_unverified")


if __name__ == "__main__":
    unittest.main()

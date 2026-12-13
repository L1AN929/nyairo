#!/usr/bin/env python3
"""门口小牌子必须与实际 v0.4 行程兼容（0.2《千代的生活设计》门口小牌子 + 0.4 §39/45）。

现有 ``desk_presence_view`` 用 World 位置 / Body 恢复 / canonical 前台给四态木牌。
12 月的 v0.4 日常真出门是另一份真实 owner（``world/v04_neighborhood_state.json`` 的
``journey``），World 的旧位置可能还停在家里或停在上一个地点。本文件用真实
``start_journey`` / ``advance_or_turnback_journey`` 造出「在家 → 出门 → 途中 → 书店 →
回家」，再走手机正式读取 ``GET /api/phone/desk/presence`` 对照：

* 真实 journey 说在途 / 在书店时，木牌不得是 AT_HOME_OPEN / FOCUSED_WORK / RESTING；
* journey 说在家而 World 说在外时保留 unknown，不挑一个来源当真相；
* 回家本身不算「又在写」或「睡着了」：只有真实的睡眠恢复或新的前台专注才成立；
* 伙伴门口那一屏不出现具体私人地点，木牌只说明「外出」；
* 读视图 100% 零写，不推进 journey。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_door_sign_during_real_outing -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    ROOT,
    ROOT / "components",
    ROOT / "components" / "life" / "scripts",
    ROOT / "components" / "world" / "scripts",
    ROOT / "components" / "world" / "service",
    ROOT / "components" / "world" / "service" / "bridge",
    ROOT / "components" / "supply",
    ROOT / "components" / "phone",
    ROOT / "tests",
    ROOT / "scripts",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from components.phone import capability as phone_capability  # noqa: E402
from components.phone import desk_presence_view as desk  # noqa: E402
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

BOOKSTORE_ID = "bookstore"
BOOKSTORE_CN = "街角旧书店"

# The trip is dated well after the fixture's synthetic Activity start, so the
# "started before she left" branch is exercised by the real canonical record.
T_DEPART = "2027-01-01T09:00:00+08:00"
T_ON_WAY = "2027-01-01T09:02:00+08:00"
T_STORE = "2027-01-01T10:30:00+08:00"
T_RETURN_DEPART = "2027-01-01T10:31:00+08:00"
T_HOME = "2027-01-01T11:30:00+08:00"

_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 journey commands need POSIX file locks; run under WSL")


def _spatial(locale: str, *, settled_at: str | None = None,
             departed_at: str | None = None, current_place_id: str | None = None,
             target_place_id: str | None = None, state_available: bool = True,
             reason_code: str | None = None) -> dict:
    """Shape-compatible with ``read_subject_spatial_continuity_readonly``."""

    return {
        "schema": "life.v03.copresence.spatial.v1",
        "read_only": True,
        "zero_write": True,
        "state_available": state_available,
        "source": "world/v04_neighborhood_state.json" if state_available else None,
        "journey_state": None,
        "current_place_id": current_place_id,
        "origin_place_id": None,
        "target_place_id": target_place_id,
        "place_label": BOOKSTORE_CN if current_place_id == BOOKSTORE_ID else None,
        "target_place_label": BOOKSTORE_CN if target_place_id == BOOKSTORE_ID else None,
        "character_locale": locale,
        "at_home_ground": True if locale == "home_ground" else (
            False if locale == "away" else None),
        "settled_at": settled_at,
        "departed_at": departed_at,
        "user_location_owner": False,
        "user_presence": "unknown",
        "reason_code": reason_code,
    }


class DoorSignJourneyContractTest(unittest.TestCase):
    """Pure inputs: the journey is the physical-presence authority, not a second guess."""

    def _classify(self, *, location: dict | None = None, recovery: dict | None = None,
                  foreground: dict | None = None, activity: dict | None = None,
                  spatial: dict | None = None, canonical_ok: bool = True) -> dict:
        canonical = {
            "available": canonical_ok,
            "reason_code": None if canonical_ok else "CANONICAL_STATE_ABSENT",
            "foreground": foreground,
            "activity": activity or {},
        }
        return desk.classify_door(
            location=location or {"status": "available", "home": True,
                                  "place_id": "home", "area_id": "bedroom", "name": "家"},
            world_ok=True, world_reason="", canonical=canonical,
            body={"status": "available",
                  "recovery": recovery or {"state": "inactive", "mode": None}},
            spatial=spatial)

    # -- away / in transit ---------------------------------------------------------------
    def test_away_overrides_a_stale_world_home_flag(self):
        result = self._classify(
            location={"status": "available", "home": True, "place_id": "home",
                      "area_id": "bedroom", "name": "家"},
            spatial=_spatial("away", current_place_id=BOOKSTORE_ID))
        self.assertEqual(result["door_sign"], desk.DOOR_OUT_IN_TOWN)
        self.assertTrue(result["evidence"]["spatial"]["source_conflict"])

    def test_in_transit_is_out_not_at_home(self):
        result = self._classify(
            spatial=_spatial("in_transit", target_place_id=BOOKSTORE_ID))
        self.assertEqual(result["door_sign"], desk.DOOR_OUT_IN_TOWN)
        self.assertNotEqual(result["door_sign"], desk.DOOR_AT_HOME_OPEN)

    def test_away_redacts_the_private_place(self):
        result = self._classify(
            location={"status": "available", "home": False, "place_id": BOOKSTORE_ID,
                      "area_id": "shop", "name": BOOKSTORE_CN},
            spatial=_spatial("away", current_place_id=BOOKSTORE_ID))
        self.assertEqual(result["door_sign"], desk.DOOR_OUT_IN_TOWN)
        self.assertIsNone(result["evidence"]["location"]["place_id"])
        self.assertIsNone(result["evidence"]["location"]["name"])
        dumped = json.dumps(result, ensure_ascii=False)
        self.assertNotIn(BOOKSTORE_ID, dumped)
        self.assertNotIn(BOOKSTORE_CN, dumped)

    # -- source conflicts / unknown ------------------------------------------------------
    def test_journey_home_but_world_says_out_is_unknown(self):
        result = self._classify(
            location={"status": "available", "home": False, "place_id": BOOKSTORE_ID,
                      "area_id": "shop", "name": BOOKSTORE_CN},
            spatial=_spatial("home_ground", settled_at=T_HOME, departed_at=T_RETURN_DEPART))
        self.assertIsNone(result["door_sign"])
        self.assertEqual(result["door_status"], desk.DOOR_STATUS_UNKNOWN)
        self.assertEqual(result["door_reason_code"], desk.DOOR_REASON_LOCATION_CONFLICT)
        self.assertTrue(result["evidence"]["spatial"]["source_conflict"])

    def test_unusable_journey_locale_stays_unknown_not_world_fallback(self):
        result = self._classify(
            spatial=_spatial("unknown", state_available=True,
                             reason_code="JOURNEY_SECTION_MISSING"))
        self.assertIsNone(result["door_sign"])
        self.assertEqual(result["door_status"], desk.DOOR_STATUS_UNKNOWN)

    def test_no_neighborhood_world_keeps_the_old_semantics(self):
        absent = _spatial("unknown", state_available=False,
                          reason_code="NEIGHBORHOOD_WORLD_ABSENT")
        result = self._classify(
            location={"status": "available", "home": True, "place_id": "home",
                      "area_id": "bedroom", "name": "家"},
            foreground={"ref": "actv_1", "status": "ACTIVE", "kind": "WRITING"},
            activity={"started_at": "2026-11-11T09:00:00+08:00"},
            spatial=absent)
        self.assertEqual(result["door_sign"], desk.DOOR_FOCUSED_WORK)

        legacy = self._classify(
            location={"status": "available", "home": False, "place_id": "square",
                      "area_id": "plaza", "name": "广场"},
            spatial=None)
        self.assertEqual(legacy["door_sign"], desk.DOOR_OUT_IN_TOWN)

    # -- home: only real rest / focus counts --------------------------------------------
    def test_real_journey_home_with_an_idle_body_is_open(self):
        result = self._classify(
            spatial=_spatial("home_ground", settled_at=T_HOME, departed_at=T_RETURN_DEPART))
        self.assertEqual(result["door_sign"], desk.DOOR_AT_HOME_OPEN)

    def test_real_sleep_like_recovery_still_reads_as_resting(self):
        result = self._classify(
            recovery={"state": "active", "mode": "sleep_like"},
            spatial=_spatial("home_ground", settled_at=T_HOME, departed_at=T_RETURN_DEPART))
        self.assertEqual(result["door_sign"], desk.DOOR_RESTING)
        self.assertEqual(result["evidence"]["resting_basis"],
                         "OWNER_RECOVERY_ACTIVE_SLEEP_LIKE")

    def test_return_alone_does_not_restore_a_pre_departure_focus(self):
        result = self._classify(
            foreground={"ref": "actv_1", "status": "ACTIVE", "kind": "WRITING"},
            activity={"started_at": "2026-12-10T08:00:00+08:00"},
            spatial=_spatial("home_ground", settled_at=T_HOME, departed_at=T_RETURN_DEPART))
        self.assertEqual(result["door_sign"], desk.DOOR_AT_HOME_OPEN)
        self.assertEqual(result["evidence"]["activity"]["focus_basis"],
                         "PRE_DEPARTURE_ACTIVITY_NOT_RECONFIRMED")

    def test_a_genuinely_new_activity_after_leaving_is_focus(self):
        result = self._classify(
            foreground={"ref": "actv_2", "status": "ACTIVE", "kind": "WRITING"},
            activity={"started_at": "2027-01-01T10:40:00+08:00"},
            spatial=_spatial("home_ground", settled_at=T_HOME, departed_at=T_RETURN_DEPART))
        self.assertEqual(result["door_sign"], desk.DOOR_FOCUSED_WORK)
        self.assertEqual(result["evidence"]["activity"]["focus_basis"], "ACTIVE_FOREGROUND")


@_POSIX_ONLY
class DoorSignDuringRealOutingTest(unittest.TestCase):
    """Real owners, real loopback phone server, real HTTP door screen."""

    def setUp(self) -> None:
        import desk_presence_fixture as fixture

        self.fixture = fixture
        self.root = Path(tempfile.mkdtemp(prefix="door-sign-outing-"))
        self.capability = phone_capability.Capability(
            token="door-sign-capability", subject=fixture.SUBJECT,
            endpoint="http://127.0.0.1:1", issued_at="2026-11-11T12:00:00+08:00")
        self.stack = fixture.build_stack(self.root, port=0, start_world=True,
                                         capability=self.capability)
        fixture.serve_stack(self.stack)
        self.addCleanup(fixture.close_stack, self.stack)
        self.day_root = Path(str(self.stack.instance_dir))
        self.base = self.stack.base

    def _presence(self) -> dict:
        request = urllib.request.Request(self.base + "/api/phone/desk/presence")
        with urllib.request.urlopen(request, timeout=10) as answer:
            self.assertEqual(answer.status, 200)
            payload = json.loads(answer.read().decode("utf-8"))
        self.assertTrue(payload.get("ok"), payload)
        return payload["data"]

    def _journey(self) -> dict:
        state, _exists = owner.load_state_readonly(self.day_root)
        return dict(state["journey"])

    def _revision(self) -> int:
        state, _exists = owner.load_state_readonly(self.day_root)
        return int(state.get("revision") or 0)

    def _command(self, payload: dict, now_iso: str) -> dict:
        status, result, _projection = owner.apply_v04_neighborhood_command(
            self.day_root, payload, actor_side="subject", now_iso=now_iso)
        self.assertEqual(status, "applied", result)
        return result

    def test_door_sign_tracks_the_real_journey_and_never_leaks_the_place(self):
        # 0) No journey yet: the legacy World+Activity reading still holds.
        data = self._presence()
        self.assertEqual(data["door_sign"], desk.DOOR_FOCUSED_WORK)

        # 1) Really walk out: stale World "home" must not keep the home sign.
        departed = self._command(
            {"action": "start_journey", "target_place": BOOKSTORE_ID}, T_DEPART)
        self.assertEqual(departed["state"], "in_transit")
        before_revision = self._revision()
        data = self._presence()
        self.assertEqual(data["door_sign"], desk.DOOR_OUT_IN_TOWN)
        self.assertNotIn(data["door_sign"],
                         (desk.DOOR_AT_HOME_OPEN, desk.DOOR_FOCUSED_WORK, desk.DOOR_RESTING))
        self.assertEqual(self._revision(), before_revision)
        self.assertEqual(self._journey()["state"], "in_transit")

        # 1b) Still on the way at another wall-clock instant.
        self.assertEqual(self._presence()["door_sign"], desk.DOOR_OUT_IN_TOWN)

        # 2) Really arrive at the bookstore.
        arrived = self._command(
            {"action": "advance_or_turnback_journey", "operation": "advance"}, T_STORE)
        self.assertEqual(arrived["state"], "arrived")
        self.assertEqual(self._journey()["current_place_id"], BOOKSTORE_ID)
        data = self._presence()
        self.assertEqual(data["door_sign"], desk.DOOR_OUT_IN_TOWN)
        dumped = json.dumps(data, ensure_ascii=False)
        self.assertNotIn(BOOKSTORE_ID, dumped)
        self.assertNotIn(BOOKSTORE_CN, dumped)

        # 3) Really walk back home.  Re-entering does not by itself prove focus/rest:
        #    the fixture's ACTIVE work started before this trip.
        self._command({"action": "start_journey", "target_place": "home"},
                      T_RETURN_DEPART)
        returned = self._command(
            {"action": "advance_or_turnback_journey", "operation": "advance"}, T_HOME)
        self.assertEqual(returned["state"], "arrived")
        self.assertEqual(self._journey()["current_place_id"], "home")
        before_revision = self._revision()
        data = self._presence()
        self.assertEqual(data["door_sign"], desk.DOOR_AT_HOME_OPEN)
        self.assertNotEqual(data["door_sign"], desk.DOOR_FOCUSED_WORK)
        self.assertNotEqual(data["door_sign"], desk.DOOR_RESTING)
        self.assertEqual(data["evidence"]["activity"]["focus_basis"],
                         "PRE_DEPARTURE_ACTIVITY_NOT_RECONFIRMED")
        self.assertEqual(self._revision(), before_revision)

    def test_door_reads_never_advance_the_journey(self):
        self._command({"action": "start_journey", "target_place": BOOKSTORE_ID}, T_DEPART)
        before = self._journey()
        self._presence()
        self._presence()
        self.assertEqual(self._journey(), before)
        self.assertEqual(self._journey()["state"], "in_transit")


if __name__ == "__main__":
    unittest.main(verbosity=2)

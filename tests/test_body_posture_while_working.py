#!/usr/bin/env python3
"""0.3 Ch.33/37 — 正做事时换姿势：同一件私人手作，坐下、用够得着的坐垫，再接着做。

这一篇接的是什么
----------------
从一件**真实已经开始**的私人手作出发（``v04_home_craft:card_organizer_box`` 的
``divider_cut`` 是真实进度，不是最终态），坐久了手腕缺支撑时，走 World owner 自己的
``POSE`` 换到坐姿，再使用**同一 place/area 里真的被放下的坐垫**（``somatic_comfort_view``
的 offer/use），然后回到同一只纸盒的下一道工序（``trial_fitted``）。作品身份、已裁隔板、
切口时刻都不变。

没有为“手作时换姿势”新造动作，也没有为某一种活动或某一种坐垫写分支：

* 姿态仍是 ``WorldBodyService.act("POSE", ...)``，坐垫仍是同一个 ``slot=cushion`` 的
  offer/use，靠垫支持仍由 ``derive_care`` 按“本人 seated 且仍在绑定 place/area”重核；
* 手作仍是 v0.4 自己的 ``craft_paper_or_box`` 工序，姿态与作品是两个独立事实；
* 坐垫只有真正 ``in_use`` 且位置未变、姿态仍 seated 时 ``support_active``；换到另一处
  或站起来，它不会凭空继续支撑（``LOCATION_CHANGED`` / ``POSTURE_CHANGED``）。

这一篇不证明自然模型采用、不写最终进度、不新增疲劳条；全程只走临时实例、受控时钟和
既有 owner 入口，``llm_calls == 0``。

Run（WSL/POSIX）::

    python3 -B -m unittest tests.test_body_posture_while_working -v
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import timedelta
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "world" / "service"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

_IMPORT_ERROR: Optional[str] = None
try:
    from components.phone import somatic_comfort_view as somatic  # noqa: E402
    from tests.test_body_walk_rest_resume_one_afternoon import (  # noqa: E402
        BOX_ID,
        _AfternoonFixture,
        _POSIX,
        _POSIX_REASON,
        _iso,
    )
except Exception as error:  # noqa: BLE001 - POSIX owner modules may be unavailable
    _IMPORT_ERROR = "%s: %s" % (type(error).__name__, error)

_POSIX = _POSIX and _IMPORT_ERROR is None
_POSIX_REASON = _POSIX_REASON if _IMPORT_ERROR is None else (
    "真实 World/Body owner 需要 POSIX：%s" % _IMPORT_ERROR
)


class PostureWhileWorkingTest(unittest.TestCase):
    """同一件手作：开始 -> 换姿势/用附近坐垫 -> 接着做；也可以不换。"""

    @classmethod
    def setUpClass(cls) -> None:
        if not _POSIX:
            raise unittest.SkipTest(_POSIX_REASON)

    def setUp(self) -> None:
        self.f = _AfternoonFixture(case=self)
        self.addCleanup(self.f.close)
        self.place = "home"
        self.area = self.current_area()
        self.assertTrue(self.area, "the instance must publish its own area")

    # -- real owner entries ------------------------------------------------
    def current_area(self) -> str:
        doc = json.loads(
            (self.f.home / "data" / "world" / "world_state.json").read_text("utf-8")
        )
        return str((doc.get("location") or {}).get("area_id") or "")

    def start_work(self) -> dict[str, Any]:
        """Start the real craft at its first material progress (not the final step)."""

        now = self.f.clock.now + timedelta(minutes=1)
        self.f.clock.now = now
        box = self.f.cut_one_divider(now=now)
        self.assertEqual(box["box_id"], BOX_ID)
        self.assertEqual(box["step"], "divider_cut")
        self.assertEqual(box["dividers_cut"], 1)
        self.assertNotIn(box["step"], ("finished", "set_aside"))
        return box

    def continue_work(self) -> dict[str, Any]:
        """Return to the same box's next real step (still not the final one)."""

        now = self.f.clock.now + timedelta(minutes=2)
        self.f.clock.now = now
        self.f.v04_mutate(
            {
                "action": "craft_paper_or_box",
                "operation": "box_step",
                "target_step": "trial_fitted",
                "units": 1,
            },
            now=now,
        )
        box = dict(self.f.v04_state()["craft_bench"][BOX_ID])
        self.assertEqual(box["box_id"], BOX_ID)
        self.assertEqual(box["step"], "trial_fitted")
        self.assertNotIn(box["step"], ("finished", "set_aside"))
        return box

    def offer_cushion(self, *, place_id: Optional[str] = None,
                      area_id: Optional[str] = None) -> dict[str, Any]:
        now = self.f.clock.now
        code, body = somatic.mutate_somatic_comfort_view(
            self.f.home,
            {
                "action": "offer",
                "slot": "cushion",
                "kind": "floor_cushion",
                "actor_side": "partner",
                "position": "hand_side",
            },
            actor_side="partner",
            place_id=place_id or self.place,
            area_id=area_id or self.area,
            pose="seated",
            now_iso=_iso(now),
        )
        self.assertEqual(code, 200, body)
        return dict((body.get("data") or {}).get("offer") or body.get("offer") or {})

    def use_cushion(self) -> tuple[int, dict[str, Any]]:
        now = self.f.clock.now
        return somatic.mutate_somatic_comfort_view(
            self.f.home,
            {"action": "use", "slot": "cushion"},
            actor_side="her",
            place_id=self.place,
            area_id=self.area,
            pose=self.f.pose(),
            now_iso=_iso(now),
        )

    def care_here(self, *, place_id: Optional[str] = None,
                  area_id: Optional[str] = None,
                  pose: Optional[str] = None) -> dict[str, Any]:
        state, reason = somatic.read_state(self.f.home)
        self.assertIsNone(reason, reason)
        return somatic.derive_care(
            state,
            now_iso=_iso(self.f.clock.now),
            place_id=place_id or self.place,
            area_id=area_id or self.area,
            pose=pose or self.f.pose(),
        )

    # -- one real piece of work -------------------------------------------
    def test_01_sit_with_the_nearby_cushion_then_continue_the_same_work(self) -> None:
        before = self.start_work()
        cut_at = before["dividers"][0]["cut_at"]
        divider_id = before["dividers"][0]["divider_id"]

        # 坐久了、手腕缺支撑：换到坐姿，用的仍是 World owner 的 POSE 入口。
        self.f.sit()
        self.assertEqual(self.f.pose(), "seated")

        # 同一 place/area 里真的有人放下了一只坐垫；本人 seated 才用得上。
        self.offer_cushion()
        available = self.care_here()
        self.assertTrue(available["cushion"]["available_here"], available)
        code, body = self.use_cushion()
        self.assertEqual(code, 200, body)
        supported = self.care_here()
        self.assertTrue(supported["cushion"]["support_active"], supported)
        self.assertTrue(supported["cushion"]["support_rechecked"], supported)
        self.assertEqual(supported["cushion"]["kind"], "floor_cushion")

        # 回到同一只纸盒的下一道工序：作品身份与已裁内容连续。
        after = self.continue_work()
        self.assertEqual(after["box_id"], BOX_ID)
        self.assertEqual(after["dividers_cut"], 1)
        self.assertEqual(after["dividers"][0]["cut_at"], cut_at)
        self.assertEqual(after["dividers"][0]["divider_id"], divider_id)
        # 姿态/靠垫没有替她写作品：同一件手作只是往下走了一道工序。
        self.assertEqual(self.f.pose(), "seated")
        self.assertTrue(self.care_here()["cushion"]["support_active"])

    def test_02_ignoring_the_cushion_still_continues_the_same_work(self) -> None:
        before = self.start_work()
        cut_at = before["dividers"][0]["cut_at"]
        self.offer_cushion()

        # 不换姿势、不用坐垫，先把手里这一步做完；选择权在她自己。
        self.assertEqual(self.f.pose(), "standing")
        after = self.continue_work()
        self.assertEqual(self.f.pose(), "standing")
        self.assertEqual(after["box_id"], BOX_ID)
        self.assertEqual(after["dividers"][0]["cut_at"], cut_at)
        self.assertFalse(self.care_here()["cushion"]["support_active"])
        # 没被用掉的坐垫仍是 available，晚些时候照样可选。
        state, reason = somatic.read_state(self.f.home)
        self.assertIsNone(reason, reason)
        self.assertEqual(state["care"]["cushion"]["state"], "available")

    def test_03_a_cushion_bound_elsewhere_never_supports_here(self) -> None:
        self.start_work()
        self.f.sit()
        # 另一处（阅读点）放下的坐垫，不能在家里的坐姿上凭空生效。
        self.offer_cushion(place_id="reading_point", area_id="reading_room")
        elsewhere = self.care_here()
        self.assertFalse(elsewhere["cushion"]["available_here"], elsewhere)
        self.assertFalse(elsewhere["cushion"]["support_active"], elsewhere)
        state, reason = somatic.read_state(self.f.home)
        self.assertIsNone(reason, reason)
        _state, changed, error, _offer = somatic.use_cushion(
            state,
            pose="seated",
            place_id=self.place,
            area_id=self.area,
            now_iso=_iso(self.f.clock.now),
        )
        self.assertFalse(changed)
        self.assertEqual(error, "LOCATION_CHANGED")
        # 它确实还在阅读点；只是不能跨地点冒充这里的支撑。
        there = self.care_here(place_id="reading_point", area_id="reading_room")
        self.assertTrue(there["cushion"]["available_here"], there)

    def test_04_standing_up_ends_the_support_without_rewriting_the_work(self) -> None:
        before = self.start_work()
        cut_at = before["dividers"][0]["cut_at"]
        self.f.sit()
        self.offer_cushion()
        code, body = self.use_cushion()
        self.assertEqual(code, 200, body)
        self.assertTrue(self.care_here()["cushion"]["support_active"])

        # 站起来：靠垫文件仍是 in_use，但当前坐姿不再得到支撑。
        self.f.stand()
        stood = self.care_here()
        self.assertFalse(stood["cushion"]["support_active"], stood)
        self.assertEqual(stood["cushion"]["support_reason_code"], "POSTURE_CHANGED")
        state, reason = somatic.read_state(self.f.home)
        self.assertIsNone(reason, reason)
        self.assertEqual(state["care"]["cushion"]["state"], "in_use")

        # 同一件手作继续；姿态变化没有改写作品进度。
        after = self.continue_work()
        self.assertEqual(after["box_id"], BOX_ID)
        self.assertEqual(after["dividers"][0]["cut_at"], cut_at)


if __name__ == "__main__":
    unittest.main(verbosity=2)

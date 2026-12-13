#!/usr/bin/env python3
"""安静共处的空间连续性：她真的出门后，普通共处视图不再是"同桌"。

场景来自 0.2《千代的生活设计》安静陪伴、0.3 第 27 篇 §三 具体共同空间、0.4 第 39 篇
在路上也能回应用户：

* 两个人在家桌边安静地各自做事，用户仍在家；
* 角色真实走出家门去书店（用 ``start_journey`` / ``advance_or_turnback_journey``
  两个 v0.4 journey owner 命令造出在途与到达，不 mock 地点、不直接改旅程 JSON）；
* 路上 / 到店时可以线上联系、关系仍在，但普通共处用户视图不能说二人还在同一张桌边，
  也不补写用户随行；
* 回家以后，旧会话不能证明又坐回同一张桌；要重新确认一次才算同处。

纯 v0.3 旧实例没有街区世界，保持原有"同桌安静并行"语义。所有读视图 100% 零写，
旅程不会被共处投影推进。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_quiet_company_while_away -v
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    ROOT,
    ROOT / "components",
    ROOT / "components" / "world" / "scripts",
    ROOT / "components" / "life" / "scripts",
    ROOT / "components" / "phone",
):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

from components.life.scripts import v03_copresence_unifier as unifier  # noqa: E402
from components.phone import stance_containment_view as phone_sc  # noqa: E402
from components.phone.v03_embodied_social_view import (  # noqa: E402
    read_v03_embodied_social_view,
)
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

T_SIT = "2026-12-09T09:00:00+08:00"
T_ON_WAY = "2026-12-09T09:02:00+08:00"
T_STORE = "2026-12-09T10:30:00+08:00"
T_RETURN_DEPART = "2026-12-09T10:31:00+08:00"
T_HOME = "2026-12-09T11:30:00+08:00"
T_FRESH = "2026-12-09T11:45:00+08:00"

BOOKSTORE_ID = "bookstore"
BOOKSTORE_CN = "街角旧书店"
DECLARED_MINUTES = 300  # 09:00 + 300m = 14:00, all reads stay inside the bracket

# v0.4 journey commands take a POSIX file lock; native Windows falls back to a
# no-op shim, so the journey-backed cases are WSL-only (same as the sibling
# chat-on-the-way suite).
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 journey commands need POSIX file locks; run under WSL"
)


def _snapshot(root: Path) -> dict[str, tuple[int, str]]:
    snap: dict[str, tuple[int, str]] = {}
    if not root.exists():
        return snap
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        if path.is_file() and not path.is_symlink():
            snap[rel] = (
                int(path.stat().st_size),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            snap[rel] = (0, "dir")
    return snap


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nya-quiet-company-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "day"
        self.root.mkdir(parents=True, exist_ok=True)

    # -- real participant operations --------------------------------------
    def sit_quietly(self, now_iso: str = T_SIT) -> dict[str, Any]:
        result = phone_sc.apply_stance_containment_action(
            self.root,
            {
                "action": "switch_copresence_mode",
                "mode": "quiet_parallel",
                "declared_minutes": DECLARED_MINUTES,
            },
            now=now_iso,
            subject_view=True,
        )
        self.assertEqual(
            result["shared_desk_table"]["copresence"]["mode"], "quiet_parallel"
        )
        return result

    def exit_quietly(self, now_iso: str) -> dict[str, Any]:
        return phone_sc.apply_stance_containment_action(
            self.root,
            {"action": "exit_copresence"},
            now=now_iso,
            subject_view=True,
        )

    def journey(self, payload: dict[str, Any], now_iso: str) -> dict[str, Any]:
        status, result, _proj = owner.apply_v04_neighborhood_command(
            self.root, payload, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(status, "applied")
        return result

    def depart(self, target: str, now_iso: str = T_SIT) -> dict[str, Any]:
        result = self.journey(
            {"action": "start_journey", "target_place": target}, now_iso
        )
        self.assertEqual(result["state"], "in_transit")
        return result

    def advance(self, now_iso: str) -> dict[str, Any]:
        return self.journey(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso,
        )

    def arrive(self, now_iso: str) -> dict[str, Any]:
        result = self.advance(now_iso)
        self.assertEqual(result["state"], "arrived")
        return result

    # -- read surfaces -----------------------------------------------------
    def user_view(self, now_iso: str) -> dict[str, Any]:
        """The ordinary co-presence view the user (partner) actually sees."""
        return phone_sc.read_stance_containment(
            self.root, now=now_iso, subject_view=False
        )

    def unified(self, now_iso: str) -> dict[str, Any]:
        return unifier.read_unified_copresence_readonly(self.root, now_iso=now_iso)

    def journey_state(self) -> dict[str, Any]:
        state, _exists = owner.load_state_readonly(self.root)
        return dict(state["journey"])


# ===========================================================================
# 1. Legacy: no neighborhood world -> original same-desk semantics
# ===========================================================================


class LegacyNoWorldTests(_Base):
    def test_01_no_world_keeps_the_same_desk_wording(self) -> None:
        self.sit_quietly(T_SIT)
        self.assertFalse(
            (self.root / "world" / "v04_neighborhood_state.json").exists()
        )

        before = _snapshot(self.root)
        view = self.user_view(T_ON_WAY)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "共处读视图必须零写")

        cp = view["shared_desk_table"]["copresence"]
        self.assertIn("书桌前安静并行陪伴", cp["status_line"])
        self.assertEqual(cp["copresence_locale"], "at_shared_scene")
        self.assertTrue(cp["physical_copresence"])
        self.assertTrue(cp["in_room"])

        unified = self.unified(T_ON_WAY)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["presence"], "beside_at_desk")
        self.assertEqual(unified["copresence_locale"], "at_shared_scene")
        self.assertFalse(unified["spatial_continuity"]["state_available"])
        self.assertEqual(
            unified["spatial_continuity"]["reason_code"], "NEIGHBORHOOD_WORLD_ABSENT"
        )


# ===========================================================================
# 2. Real outing: in transit / arrived / returned
# ===========================================================================


@_POSIX_ONLY
class QuietCompanyOnTheWayTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.sit_quietly(T_SIT)
        self.depart(BOOKSTORE_ID, T_SIT)

    def test_02_in_transit_is_remote_contact_not_same_desk(self) -> None:
        before = _snapshot(self.root)
        view = self.user_view(T_ON_WAY)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "在途共处读视图必须零写")

        cp = view["shared_desk_table"]["copresence"]
        line = cp["status_line"]
        self.assertIn("路上还没到", line)
        self.assertIn("线上联系", line)
        # 不得再说还是同一张桌 / 用户随行
        for banned in ("书桌前安静并行陪伴", "桌边", "一起", "并肩"):
            self.assertNotIn(banned, line, line)
        self.assertEqual(cp["copresence_locale"], "remote_contact")
        self.assertFalse(cp["physical_copresence"])
        self.assertFalse(cp["in_room"])
        # 关系/会话没被粗暴取消，只是转为远程
        self.assertEqual(cp["mode"], "quiet_parallel")
        self.assertTrue(cp["active"])
        self.assertIsNotNone(cp["session_id"])

        unified = self.unified(T_ON_WAY)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["presence"], "remote_contact")
        self.assertEqual(unified["copresence_locale"], "remote_contact")
        self.assertFalse(unified["physical_copresence"])
        self.assertFalse(unified["in_room"])
        spatial = unified["spatial_continuity"]
        self.assertEqual(spatial["character_locale"], "in_transit")
        self.assertEqual(spatial["target_place_id"], BOOKSTORE_ID)
        self.assertEqual(spatial["target_place_label"], BOOKSTORE_CN)
        self.assertFalse(spatial["user_location_owner"])
        self.assertEqual(spatial["user_presence"], "unknown")

    def test_03_arrived_states_real_place_not_the_desk(self) -> None:
        self.arrive(T_STORE)
        self.assertEqual(self.journey_state()["current_place_id"], BOOKSTORE_ID)

        before = _snapshot(self.root)
        view = self.user_view(T_STORE)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "到店共处读视图必须零写")

        cp = view["shared_desk_table"]["copresence"]
        line = cp["status_line"]
        self.assertIn(BOOKSTORE_CN, line)
        self.assertIn("不是同桌共处", line)
        self.assertNotIn("书桌前安静并行陪伴", line)
        self.assertEqual(cp["copresence_locale"], "remote_contact")
        self.assertFalse(cp["physical_copresence"])
        self.assertEqual(cp["character_place_id"], BOOKSTORE_ID)
        self.assertEqual(cp["character_place_label"], BOOKSTORE_CN)

        unified = self.unified(T_STORE)
        self.assertEqual(unified["presence"], "remote_contact")
        self.assertEqual(unified["character_place_id"], BOOKSTORE_ID)
        self.assertEqual(
            unified["spatial_continuity"]["character_locale"], "away"
        )

    def test_04_multidevice_arbitration_prefers_the_remote_channel(self) -> None:
        self.arrive(T_STORE)
        arb = unifier.arbitrate_multidevice_presence_readonly(
            self.root, now_iso=T_STORE
        )
        self.assertFalse(arb["in_room_copresence"])
        self.assertEqual(arb["winning_channel"], unifier.DEVICE_CHANNEL_REMOTE_PHONE)
        self.assertEqual(arb["delivery_policy"], "remote_async_message")
        self.assertTrue(arb["zero_write"])

    def test_05_return_home_needs_a_fresh_confirmation(self) -> None:
        self.arrive(T_STORE)
        # Real trip back: start at 10:31, settle arrival at 11:30.
        self.journey(
            {"action": "start_journey", "target_place": "home"}, T_RETURN_DEPART
        )
        returned = self.arrive(T_HOME)
        self.assertEqual(returned["current_place_id"], "home")

        before = _snapshot(self.root)
        view = self.user_view(T_HOME)
        after = _snapshot(self.root)
        self.assertEqual(before, after, "回家后共处读视图必须零写")

        cp = view["shared_desk_table"]["copresence"]
        line = cp["status_line"]
        self.assertIn("已经回到家里", line)
        self.assertIn("新的确认", line)
        self.assertNotIn("书桌前安静并行陪伴", line)
        self.assertEqual(cp["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(cp["physical_copresence"])
        self.assertFalse(cp["reunion_confirmed"])

        unified = self.unified(T_HOME)
        self.assertEqual(unified["presence"], "reunion_unconfirmed")
        self.assertEqual(unified["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(unified["reunion_confirmed"])
        self.assertEqual(
            unified["spatial_continuity"]["character_locale"], "home_ground"
        )
        self.assertEqual(
            unified["reunion_reason_code"], "SESSION_PREDATES_RETURN"
        )

        # Only a *fresh* invitation after the real return re-establishes the desk.
        self.exit_quietly(T_FRESH)
        self.sit_quietly(T_FRESH)
        refreshed = self.user_view(T_FRESH)
        cp2 = refreshed["shared_desk_table"]["copresence"]
        self.assertIn("书桌前安静并行陪伴", cp2["status_line"])
        self.assertEqual(cp2["copresence_locale"], "at_shared_scene")
        self.assertTrue(cp2["physical_copresence"])
        unified2 = self.unified(T_FRESH)
        self.assertEqual(unified2["copresence_locale"], "at_shared_scene")
        self.assertTrue(unified2["reunion_confirmed"])

    def test_06_reads_never_advance_the_journey(self) -> None:
        self.arrive(T_STORE)
        before = self.journey_state()
        before_tree = _snapshot(self.root)

        self.user_view(T_STORE)
        self.unified(T_STORE)
        code, embodied = read_v03_embodied_social_view(self.root, now_iso=T_STORE)
        self.assertEqual(code, 200)
        self.assertEqual(
            embodied["unified_copresence"]["copresence_locale"], "remote_contact"
        )
        self.assertFalse(embodied["unified_copresence"]["physical_copresence"])

        self.assertEqual(self.journey_state(), before, "读视图不得改写旅程")
        self.assertEqual(_snapshot(self.root), before_tree, "读视图必须零写")


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""安静共处接普通聊天：她真的出门后，聊天上下文不再把她写成还在桌边。

接续 0.2《千代的生活设计》安静陪伴、0.3 第 27 篇 §三 具体共同空间、0.4 第 39 篇
在路上也能回应用户。真实入口是 ``chiyo_bundle.hermes_plugin`` →
``lived_context_bridge.render_lived_companion_context``，这里直接渲染那段会注入
user message 的上下文（不调模型、不联网），用真实 owner 命令造态：

* 出门前：两个人确实在书桌前安静并行，聊天上下文说"同屋在场 / 书桌共在"；
* 离家在途：会话仍 ``active``，但聊天上下文只说"线上联系、不是同桌共处"，
  不再注入"伴侣同屋在场"或"共在模式"；
* 到店：只有"身在:街角旧书店"，同一份上下文里不会另一处又说在家桌边；
* 刚回家、旧会话早于抵达：不自动恢复同桌，必要时说"需要一次新的确认"；
* 真实双方重新提议 / 接受后：恢复"同屋在场 / 书桌共在"，会话开始时间不重写；
* 每次渲染 100% 零写：目录字节快照全等，不迁移物件、不写用户位置。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_quiet_company_chat_while_away -v
"""

from __future__ import annotations

import hashlib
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

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v03_copresence_unifier as unifier  # noqa: E402
from components.phone import stance_containment_view as phone_sc  # noqa: E402
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

T_SIT = "2026-12-09T09:00:00+08:00"
T_ON_WAY = "2026-12-09T09:02:00+08:00"
T_STORE = "2026-12-09T10:30:00+08:00"
T_RETURN_DEPART = "2026-12-09T10:31:00+08:00"
T_HOME = "2026-12-09T11:30:00+08:00"
T_PROPOSE = "2026-12-09T11:45:00+08:00"
T_ACCEPT = "2026-12-09T11:47:00+08:00"

BOOKSTORE_ID = "bookstore"
BOOKSTORE_CN = "街角旧书店"
DECLARED_MINUTES = 300  # 09:00 + 300m = 14:00, every read stays inside the bracket

BANNED_AWAY = (
    "伴侣同屋在场",
    "书桌共在与桌面收纳",
    "正与伴侣在桌边共处一档",
    "共在模式:",
    "书桌前安静并行陪伴",
)

_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 journey commands need POSIX file locks; run under WSL"
)


def _cfg(root: Path) -> dict[str, Any]:
    return {
        "day_root": str(root),
        "memory": True,
        "memory_tool_policy": "restricted",
        "phone": {"enabled": True, "private_artifacts": True},
    }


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


def _chat(root: Path, now_iso: str) -> str:
    """Exactly what the ordinary chat entry injects as lived context."""
    return lcb.render_lived_companion_context(
        root, _cfg(root), "在吗", ephemeral_hint="", now_iso=now_iso
    )


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nya-quiet-chat-")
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

    def propose(self, now_iso: str) -> dict[str, Any]:
        """Partner re-invites to quiet company; this is not an accept."""
        return phone_sc.apply_stance_containment_action(
            self.root,
            {
                "action": "propose_copresence",
                "target_mode": "quiet_parallel",
                "declared_minutes": DECLARED_MINUTES,
            },
            now=now_iso,
            subject_view=False,
        )

    def respond_accept(self, now_iso: str) -> dict[str, Any]:
        return phone_sc.apply_stance_containment_action(
            self.root,
            {"action": "respond_copresence", "decision": "accept"},
            now=now_iso,
            subject_view=True,
        )

    def journey(self, payload: dict[str, Any], now_iso: str) -> dict[str, Any]:
        status, result, _proj = owner.apply_v04_neighborhood_command(
            self.root, payload, actor_side="subject", now_iso=now_iso
        )
        self.assertEqual(status, "applied")
        return result

    def depart(self, target: str, now_iso: str) -> dict[str, Any]:
        result = self.journey(
            {"action": "start_journey", "target_place": target}, now_iso
        )
        self.assertEqual(result["state"], "in_transit")
        return result

    def arrive(self, now_iso: str) -> dict[str, Any]:
        result = self.journey(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso,
        )
        self.assertEqual(result["state"], "arrived")
        return result

    def go_out_and_come_home(self) -> None:
        """Real trip: depart, arrive at bookstore, depart home, arrive home."""
        self.depart(BOOKSTORE_ID, T_SIT)
        self.arrive(T_STORE)
        self.depart("home", T_RETURN_DEPART)
        self.arrive(T_HOME)

    # -- read surfaces -----------------------------------------------------
    def unified(self, now_iso: str) -> dict[str, Any]:
        return unifier.read_unified_copresence_readonly(self.root, now_iso=now_iso)

    def assert_zero_write(self, now_iso: str) -> str:
        before = _snapshot(self.root)
        ctx = _chat(self.root, now_iso)
        self.assertEqual(before, _snapshot(self.root), "渲染聊天上下文必须零写")
        return ctx

    def assert_no_desk_claim(self, ctx: str) -> None:
        for banned in BANNED_AWAY:
            self.assertNotIn(banned, ctx, f"{banned!r} must not appear while away:\n{ctx}")


# ===========================================================================
# 1. Home desk: the positive case still says the same desk
# ===========================================================================


class HomeSameDeskTests(_Base):
    def test_01_home_quiet_parallel_is_still_same_desk(self) -> None:
        self.sit_quietly(T_SIT)
        ctx = self.assert_zero_write(T_SIT)

        self.assertIn("伴侣同屋在场(beside_at_desk)", ctx, ctx)
        self.assertIn("书桌共在与桌面收纳", ctx, ctx)
        self.assertIn("共在模式:安静并行各干各的", ctx, ctx)
        self.assertNotIn("普通共处：", ctx, ctx)

        unified = self.unified(T_SIT)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["copresence_locale"], "at_shared_scene")
        self.assertTrue(unified["physical_copresence"])
        self.assertEqual(unified["spatial_continuity"]["user_presence"], "unknown")
        self.assertFalse(unified["spatial_continuity"]["user_location_owner"])


# ===========================================================================
# 2. Away / arrived / just-home: no false same-desk in ordinary chat
# ===========================================================================


@_POSIX_ONLY
class QuietCompanyChatWhileAwayTests(_Base):
    def setUp(self) -> None:
        super().setUp()
        self.sit_quietly(T_SIT)

    def test_02_on_the_way_is_online_contact_not_in_room(self) -> None:
        self.depart(BOOKSTORE_ID, T_SIT)
        ctx = self.assert_zero_write(T_ON_WAY)

        self.assertIn("路上还没到", ctx, ctx)
        self.assertIn(BOOKSTORE_CN, ctx, ctx)
        self.assertIn("线上联系", ctx, ctx)
        self.assertIn("不是同桌共处", ctx, ctx)
        self.assert_no_desk_claim(ctx)

        unified = self.unified(T_ON_WAY)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["mode"], "quiet_parallel")
        self.assertEqual(unified["copresence_locale"], "remote_contact")
        self.assertFalse(unified["physical_copresence"])
        self.assertFalse(unified["in_room"])
        self.assertEqual(unified["spatial_continuity"]["user_presence"], "unknown")

    def test_03_arrived_store_never_says_home_desk(self) -> None:
        self.depart(BOOKSTORE_ID, T_SIT)
        self.arrive(T_STORE)
        ctx = self.assert_zero_write(T_STORE)

        self.assertIn(f"身在:{BOOKSTORE_CN}", ctx, ctx)
        self.assertIn(f"人已经在{BOOKSTORE_CN}", ctx, ctx)
        self.assertIn("不是同桌共处", ctx, ctx)
        self.assert_no_desk_claim(ctx)
        # 同一份上下文不得出现「在书店」与「在家桌边」两套位置。
        self.assertNotIn("在家", ctx, ctx)
        self.assertNotIn("桌边", ctx, ctx)

        unified = self.unified(T_STORE)
        self.assertEqual(unified["copresence_locale"], "remote_contact")
        self.assertFalse(unified["physical_copresence"])
        self.assertEqual(unified["character_place_id"], BOOKSTORE_ID)
        self.assertEqual(
            lcb.infer_active_scene_zero_write(self.root, active_channel="", now_iso=T_STORE),
            "outdoor_street",
        )

    def test_04_return_home_without_fresh_confirmation_is_not_the_desk(self) -> None:
        self.go_out_and_come_home()
        ctx = self.assert_zero_write(T_HOME)

        self.assertIn("已经回到家里", ctx, ctx)
        self.assertIn("新的确认", ctx, ctx)
        self.assertIn("不能据此说你们又坐回了同一张桌", ctx, ctx)
        self.assert_no_desk_claim(ctx)

        unified = self.unified(T_HOME)
        self.assertTrue(unified["active"])
        self.assertEqual(unified["mode"], "quiet_parallel")
        self.assertEqual(unified["copresence_locale"], "reunion_unconfirmed")
        self.assertFalse(unified["physical_copresence"])
        self.assertFalse(unified["reunion_confirmed"])

    def test_05_fresh_mutual_accept_restores_the_same_desk(self) -> None:
        self.go_out_and_come_home()
        started_before = self.unified(T_HOME)["stores"]["stance_containment"]["started_at"]
        self.assertEqual(started_before, T_SIT)

        self.propose(T_PROPOSE)
        self.respond_accept(T_ACCEPT)
        ctx = self.assert_zero_write(T_ACCEPT)

        self.assertIn("伴侣同屋在场(beside_at_desk)", ctx, ctx)
        self.assertIn("书桌共在与桌面收纳", ctx, ctx)
        self.assertIn("共在模式:安静并行各干各的", ctx, ctx)
        self.assertNotIn("普通共处：", ctx, ctx)
        self.assertNotIn("新的确认", ctx, ctx)

        unified = self.unified(T_ACCEPT)
        self.assertEqual(unified["copresence_locale"], "at_shared_scene")
        self.assertTrue(unified["physical_copresence"])
        self.assertTrue(unified["reunion_confirmed"])
        self.assertEqual(unified["reunion_confirmation"], "fresh_home_acceptance")
        # 会话起点不被接受时间重写。
        self.assertEqual(unified["stores"]["stance_containment"]["started_at"], T_SIT)


# ===========================================================================
# 3. Same root, full arc: one continuous real outing + fresh mutual consent
# ===========================================================================


@_POSIX_ONLY
class SameRootFullArcTests(_Base):
    def test_06_one_root_contrasts_away_store_home_and_fresh_accept(self) -> None:
        self.sit_quietly(T_SIT)

        home_ctx = _chat(self.root, T_SIT)
        self.assertIn("伴侣同屋在场(beside_at_desk)", home_ctx, home_ctx)
        self.assertIn("书桌共在与桌面收纳", home_ctx, home_ctx)

        self.depart(BOOKSTORE_ID, T_SIT)
        way_ctx = self.assert_zero_write(T_ON_WAY)
        self.assertIn("路上还没到", way_ctx, way_ctx)
        self.assertIn("不是同桌共处", way_ctx, way_ctx)
        self.assert_no_desk_claim(way_ctx)

        self.arrive(T_STORE)
        store_ctx = self.assert_zero_write(T_STORE)
        self.assertIn(f"身在:{BOOKSTORE_CN}", store_ctx, store_ctx)
        self.assert_no_desk_claim(store_ctx)
        self.assertNotIn("桌边", store_ctx, store_ctx)

        self.depart("home", T_RETURN_DEPART)
        self.arrive(T_HOME)
        home_again_ctx = self.assert_zero_write(T_HOME)
        self.assertIn("新的确认", home_again_ctx, home_again_ctx)
        self.assert_no_desk_claim(home_again_ctx)
        self.assertFalse(self.unified(T_HOME)["reunion_confirmed"])

        self.propose(T_PROPOSE)
        self.respond_accept(T_ACCEPT)
        fresh_ctx = self.assert_zero_write(T_ACCEPT)
        self.assertIn("伴侣同屋在场(beside_at_desk)", fresh_ctx, fresh_ctx)
        self.assertIn("书桌共在与桌面收纳", fresh_ctx, fresh_ctx)
        self.assertNotIn("普通共处：", fresh_ctx, fresh_ctx)

        unified = self.unified(T_ACCEPT)
        self.assertTrue(unified["physical_copresence"])
        self.assertTrue(unified["reunion_confirmed"])
        self.assertEqual(unified["stores"]["stance_containment"]["started_at"], T_SIT)
        self.assertEqual(unified["spatial_continuity"]["user_presence"], "unknown")


if __name__ == "__main__":
    unittest.main(verbosity=2)

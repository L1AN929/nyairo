#!/usr/bin/env python3
"""在途中聊天：普通聊天入口拿到的当下位置事实（在途 / 已到 / 无数据）。

真实入口是 ``chiyo_bundle.hermes_plugin`` → ``lived_context_bridge.render_lived_companion_context``，
这里直接渲染那段会注入 user message 的上下文（不调模型、不联网），用 v0.4 出行 owner 的
真实命令造出「出发 → 路上 → 到达」三段状态：

* 在途：只说出「正在往 X 去，路上还没到」，绝不提前宣称已到；
* 已到：只按 ``journey.current_place_id`` 说「在 X」，绝不沿用「往…去」；
* 无可信出行数据：保持零位置字样，且不抛异常；
* 两个独立 day_root 的出行互不串味；
* 渲染 100% 零写：前后目录字节快照全等、journey revision 不变。

Run (WSL)::

    PYTHONDONTWRITEBYTECODE=1 /root/nya-venv/bin/python -B -m unittest \\
        tests.test_chat_journey_current_place -v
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

# Bind the shared transaction guard before the bridge installs its no-op fcntl shim.
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.world.scripts import v04_neighborhood_living as owner  # noqa: E402

T_START = "2026-12-09T09:00:00+08:00"
T_ON_WAY = "2026-12-09T09:02:00+08:00"
T_ARRIVED = "2026-12-09T12:00:00+08:00"

BOOKSTORE_ID = "bookstore"
BOOKSTORE_CN = "旧书店"
BOOKSTORE_AT = "在街角旧书店"  # places["bookstore"]["name"] 尾段（「步行街区 · 街角旧书店」）
RIVERSIDE_ID = "riverside"
RIVERSIDE_CN = "河边"

# ``apply_v04_neighborhood_command`` takes a POSIX file lock via ``state_tx_guard``;
# on native Windows that falls back to a no-op shim, so lock-backed cases are
# skipped there and only the pure-dict formatter cases run.
_POSIX_ONLY = unittest.skipIf(
    os.name == "nt", "v0.4 journey commands需要 POSIX 文件锁；请在 WSL 下运行本文件"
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
            snap[rel] = (int(path.stat().st_size), hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, "dir")
    return snap


def _chat(root: Path, now_iso: str) -> str:
    """Exactly what the ordinary chat entry injects as lived context."""
    return lcb.render_lived_companion_context(root, _cfg(root), "在吗", now_iso=now_iso)


class _JourneyBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nya-chat-journey-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "day"
        (self.root / "phone").mkdir(parents=True)

    # --- owner-driven fixtures -------------------------------------------
    def _depart(self, target: str, *, root: Path | None = None, now_iso: str = T_START) -> None:
        status, result, _proj = owner.apply_v04_neighborhood_command(
            root or self.root,
            {"action": "start_journey", "target_place": target},
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(status, "applied")
        self.assertEqual(result["state"], "in_transit")

    def _arrive(self, *, root: Path | None = None, now_iso: str = T_ARRIVED) -> dict[str, Any]:
        status, result, _proj = owner.apply_v04_neighborhood_command(
            root or self.root,
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor_side="subject",
            now_iso=now_iso,
        )
        self.assertEqual(status, "applied")
        self.assertEqual(result["state"], "arrived")
        return result

    def _journey(self, *, root: Path | None = None) -> dict[str, Any]:
        state, _exists = owner.load_state_readonly(root or self.root)
        return dict(state["journey"])


class ChatOnTheWayTest(_JourneyBase):
    """出发 → 路上聊天 → 到达后再聊：三段的真实上下文文本。"""

    @_POSIX_ONLY
    def test_01_on_the_way_names_destination_without_claiming_arrival(self) -> None:
        self._depart(BOOKSTORE_ID)
        ctx = _chat(self.root, T_ON_WAY)

        self.assertIn(BOOKSTORE_CN, ctx, ctx)
        self.assertIn("路上还没到", ctx, ctx)
        # 在途不得出现「已经在了」的现地表述
        self.assertNotIn("身在:", ctx, ctx)
        self.assertNotIn("当前处境：在", ctx, ctx)
        self.assertNotIn("已到", ctx, ctx)

    @_POSIX_ONLY
    def test_02_arrived_states_current_place_and_drops_transit_wording(self) -> None:
        self._depart(BOOKSTORE_ID)
        arrived = self._arrive()
        self.assertEqual(arrived["current_place_id"], BOOKSTORE_ID)

        ctx = _chat(self.root, T_ARRIVED)

        # 当下位置来自 journey.current_place_id（places[pid].name 的短名）
        self.assertIn(BOOKSTORE_AT, ctx, ctx)
        self.assertIn(BOOKSTORE_CN, ctx, ctx)
        # 到了之后不许还写「往…去」
        self.assertNotIn("路上还没到", ctx, ctx)
        self.assertNotIn("在途往:", ctx, ctx)
        self.assertNotIn("正在往", ctx, ctx)

    @_POSIX_ONLY
    def test_03_no_trustworthy_journey_data_stays_silent(self) -> None:
        ctx = _chat(self.root, T_ON_WAY)

        for banned in ("路上还没到", "在途", "身在:", BOOKSTORE_CN, "旧书店", "河边"):
            self.assertNotIn(banned, ctx, f"{banned!r} must not appear without journey data")
        # 不抛异常即可；空渲染是允许的（calm silence）
        self.assertIsInstance(ctx, str)

    @_POSIX_ONLY
    def test_04_two_characters_never_share_each_others_place(self) -> None:
        other_tmp = tempfile.TemporaryDirectory(prefix="nya-chat-journey-b-")
        self.addCleanup(other_tmp.cleanup)
        other = Path(other_tmp.name) / "day"
        (other / "phone").mkdir(parents=True)

        self._depart(BOOKSTORE_ID)
        self._arrive()
        self._depart(RIVERSIDE_ID, root=other)
        self._arrive(root=other)

        ctx_a = _chat(self.root, T_ARRIVED)
        ctx_b = _chat(other, T_ARRIVED)

        self.assertIn(BOOKSTORE_CN, ctx_a, ctx_a)
        self.assertNotIn(RIVERSIDE_CN, ctx_a, ctx_a)
        self.assertIn(RIVERSIDE_CN, ctx_b, ctx_b)
        self.assertNotIn(BOOKSTORE_CN, ctx_b, ctx_b)

    @_POSIX_ONLY
    def test_05_render_is_zero_write_and_keeps_revision(self) -> None:
        self._depart(BOOKSTORE_ID)
        before_tree = _snapshot(self.root)
        before_journey = self._journey()

        ctx_on_way = _chat(self.root, T_ON_WAY)
        self.assertIn("路上还没到", ctx_on_way, ctx_on_way)

        self.assertEqual(_snapshot(self.root), before_tree, "在途渲染必须零写")
        self.assertEqual(self._journey(), before_journey, "渲染不得推进 journey")

        self._arrive()
        before_tree2 = _snapshot(self.root)
        before_journey2 = self._journey()
        ctx_arrived = _chat(self.root, T_ARRIVED)
        self.assertIn(BOOKSTORE_AT, ctx_arrived, ctx_arrived)

        self.assertEqual(_snapshot(self.root), before_tree2, "已到渲染必须零写")
        self.assertEqual(self._journey(), before_journey2, "渲染不得改写落地状态")
        self.assertEqual(before_journey2.get("state"), "arrived")


class CompactSituationDictTest(unittest.TestCase):
    """纯 dict 直测两个格式化器（不碰任何真实用户数据）。"""

    @staticmethod
    def _nb(state: str, current: str | None, target: str | None = None) -> dict[str, Any]:
        journey: dict[str, Any] = {"state": state}
        if current is not None:
            journey["current_place_id"] = current
        if target is not None:
            journey["target_place_id"] = target
        return {
            "journey": journey,
            "places": {
                BOOKSTORE_ID: {"place_id": BOOKSTORE_ID, "name": "步行街区 · 街角旧书店"},
                "home": {"place_id": "home", "name": "自家小屋 · 屋里"},
            },
        }

    def test_10_arrived_renders_current_place(self) -> None:
        line = lcb._format_compact_current_situation(v04_nb=self._nb("arrived", BOOKSTORE_ID))
        self.assertTrue(line.startswith("当前处境："), line)
        self.assertIn(BOOKSTORE_AT, line)
        self.assertLessEqual(len(line), 160)

    def test_11_at_place_away_from_home_renders_current_place(self) -> None:
        line = lcb._format_compact_current_situation(v04_nb=self._nb("at_place", BOOKSTORE_ID))
        self.assertIn(BOOKSTORE_AT, line)
        self.assertLessEqual(len(line), 160)

    def test_12_home_state_stays_silent(self) -> None:
        for state in ("at_place", "arrived"):
            for home_id in ("home", "porch", "yard"):
                self.assertEqual(
                    lcb._format_compact_current_situation(v04_nb=self._nb(state, home_id)),
                    "",
                    f"{state}/{home_id}",
                )

    def test_13_in_transit_keeps_transit_wording(self) -> None:
        line = lcb._format_compact_current_situation(
            v04_nb=self._nb("in_transit", None, BOOKSTORE_ID)
        )
        self.assertIn("去，路上还没到", line)
        self.assertIn(BOOKSTORE_CN, line)
        self.assertNotIn(BOOKSTORE_AT, line)
        self.assertLessEqual(len(line), 160)

    def test_14_blank_place_labels_fall_back_to_the_id(self) -> None:
        nb = {"journey": {"state": "arrived", "current_place_id": "bookstore"}}
        line = lcb._format_compact_current_situation(v04_nb=nb)
        self.assertIn("在bookstore", line)

    def test_15_v04_line_states_where_she_is(self) -> None:
        out = lcb._format_v04_neighborhood_and_elastic(
            v04_nb=self._nb("arrived", BOOKSTORE_ID), v04_ep=None
        )
        self.assertIsNotNone(out)
        assert out is not None
        self.assertIn("身在:街角旧书店", out)
        self.assertNotIn("在途往:", out)

        on_way = lcb._format_v04_neighborhood_and_elastic(
            v04_nb=self._nb("in_transit", None, BOOKSTORE_ID), v04_ep=None
        )
        self.assertIsNotNone(on_way)
        assert on_way is not None
        self.assertIn("在途往:", on_way)
        self.assertNotIn("身在:", on_way)

        for state, home_id in (("at_place", "home"), ("arrived", "home")):
            self.assertIsNone(
                lcb._format_v04_neighborhood_and_elastic(
                    v04_nb=self._nb(state, home_id), v04_ep=None
                ),
                f"{state}/{home_id}",
            )

    def test_16_malformed_journey_never_raises(self) -> None:
        for nb in (
            {"journey": "not-a-mapping"},
            {"journey": {"state": "arrived"}},
            {"journey": {"state": "arrived", "current_place_id": None}, "places": []},
            {"places": {"bookstore": "not-a-row"}, "journey": {"state": "arrived", "current_place_id": "bookstore"}},
        ):
            line = lcb._format_compact_current_situation(v04_nb=nb)
            self.assertIsInstance(line, str)
            lcb._format_v04_neighborhood_and_elastic(v04_nb=nb, v04_ep=None)


if __name__ == "__main__":
    unittest.main(verbosity=2)

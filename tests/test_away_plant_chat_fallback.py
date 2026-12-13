#!/usr/bin/env python3
"""Ch.41 §五: 在外面聊天时，兜底上下文不透视家里那盆。

Phone service down is the one path where ``lived_context_bridge`` reads
``world/v04_neighborhood_state.json`` directly instead of the owner projection.
The raw state still carries the pot's hydration/stage, so the old code could
whisper "家中盆栽刚蔫了" into a chat that happens on the street -- a fact the
body was not standing in front of.

These tests drive the real journey commands on one temp root, then render the
real turn context with the phone view switched off:

* mid-walk and while standing at the street corner, no current plant status,
  urgency, new-leaf milestone or just-watered note leaks into the context;
* the same raw state still holds the wilting fact (it is only occluded from
  *her* context, never deleted from the world);
* back home, the honest observation returns;
* public notices and other away facts are not collateral damage;
* every render is 100% zero-write.

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_away_plant_chat_fallback -v
"""

from __future__ import annotations

import hashlib
import json
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_WORLD_SCRIPTS = ROOT / "components" / "world" / "scripts"
for _p in (str(ROOT), str(ROOT / "components"), str(_WORLD_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from chiyo_bundle import lived_context_bridge as bridge  # noqa: E402

# Bind the shared transaction guard before anything installs a no-op fcntl shim
# (same rationale as the Ch.41 sister test on native Windows).
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401
from components.phone.v04_neighborhood_view import mutate_v04_neighborhood_view  # noqa: E402
from components.world.scripts import v04_neighborhood_living as engine  # noqa: E402

T_BASE = "2026-09-01T10:00:00+08:00"
T_WILTED = "2026-09-16T10:00:00+08:00"
T_WALK_END = "2026-09-16T10:06:00+08:00"
T_BACK_START = "2026-09-16T10:20:00+08:00"
T_BACK_END = "2026-09-16T10:26:00+08:00"

NOTICE_TITLE = "周末旧书交换角挪到檐下"
# Every wording the old leak could take: status, urgency, new leaf, watered.
PLANT_LEAK_MARKERS = (
    "盆栽",
    "发蔫",
    "缺水",
    "新叶",
    "浇水",
    "刚浇",
)


def _snap(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return out
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root)).replace("\\", "/")
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            out[rel] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            out[rel] = (0, int(stat.st_mtime_ns), "dir")
    return out


def _cfg(root: Path, *, base_url: str | None = None) -> dict[str, Any]:
    phone: dict[str, Any] = {"private_artifacts": True, "profile_home": str(root)}
    if base_url is None:
        phone["enabled"] = False  # the usable view is switched off -> disk fallback
    else:
        phone["enabled"] = True
        phone["base_url"] = base_url
    return {
        "day_root": str(root),
        "memory": True,
        "memory_tool_policy": "restricted",
        "phone": phone,
    }


def _closed_loopback_port() -> int:
    """A port nothing is serving: a real 'phone service unavailable' probe."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


class AwayPlantChatFallbackTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="v08-away-plant-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()
        self._make_wilting_plant()
        self._post_notice()

    # ---------------------------------------------------------------- helpers
    def _mutate(self, payload: dict[str, Any], *, actor: str, now_iso: str):
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _make_wilting_plant(self) -> None:
        self._mutate(
            {"action": "set_local_weather", "weather": "clear", "season": "autumn"},
            actor="partner",
            now_iso=T_BASE,
        )
        # Move it to the open yard, then let the real offline settlement dry it.
        self._mutate(
            {
                "action": "water_or_move_plant",
                "operation": "move",
                "target_place": "yard",
            },
            actor="subject",
            now_iso=T_BASE,
        )
        engine.advance_v04_neighborhood_processes(self.root, now_iso=T_WILTED)
        raw, exists = engine.load_state_readonly(self.root)
        self.assertTrue(exists)
        self.assertEqual(raw["potted_plant"]["stage"], "wilting_recoverable")

    def _post_notice(self) -> None:
        self._mutate(
            {
                "action": "post_public_notice",
                "title": NOTICE_TITLE,
                "body": "把交换角挪到檐下，雨天也不收摊。",
                "valid_hours": 720,
            },
            actor="partner",
            now_iso=T_WILTED,
        )

    def _walk_to_street(self) -> None:
        self._mutate(
            {"action": "start_journey", "target_place": "street_corner"},
            actor="subject",
            now_iso=T_WILTED,
        )
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor="subject",
            now_iso=T_WALK_END,
        )
        raw, _ = engine.load_state_readonly(self.root)
        self.assertEqual(raw["journey"]["state"], "arrived")
        self.assertEqual(raw["journey"]["current_place_id"], "street_corner")

    def _walk_home(self) -> None:
        self._mutate(
            {"action": "start_journey", "target_place": "home"},
            actor="subject",
            now_iso=T_BACK_START,
        )
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            actor="subject",
            now_iso=T_BACK_END,
        )
        raw, _ = engine.load_state_readonly(self.root)
        self.assertEqual(raw["journey"]["state"], "arrived")
        self.assertEqual(raw["journey"]["current_place_id"], "home")

    def _render(self, *, cfg: dict[str, Any], now_iso: str) -> tuple[str, dict[str, int]]:
        before = _snap(self.root)
        diag = bridge.measure_context_budget_breakdown(
            self.root, cfg, now_iso=now_iso
        )
        self.assertEqual(_snap(self.root), before, "context read must be zero-write")
        return diag["rendered_text"], diag["per_section_chars"]

    def _assert_no_plant_leak(self, text: str) -> None:
        for marker in PLANT_LEAK_MARKERS:
            self.assertNotIn(marker, text, f"away chat leaked plant marker {marker!r}")

    # ------------------------------------------------------------------ tests
    def test_01_away_fallback_keeps_the_world_fact_but_not_her_observation(self) -> None:
        self._walk_to_street()
        raw, _ = engine.load_state_readonly(self.root)
        self.assertEqual(raw["potted_plant"]["stage"], "wilting_recoverable")
        self.assertEqual(raw["potted_plant"]["place_id"], "yard")

        text, sections = self._render(cfg=_cfg(self.root), now_iso=T_WALK_END)
        self._assert_no_plant_leak(text)
        self.assertIn(NOTICE_TITLE, text, "public notices are elsewhere facts and must survive")
        self.assertIn("身在:", text, "she still knows where she is standing")
        self.assertGreater(sections.get("v04_line", 0), 0)

    def test_02_back_home_fallback_shows_the_real_current_plant_state(self) -> None:
        self._walk_to_street()
        self._walk_home()

        text, _ = self._render(cfg=_cfg(self.root), now_iso=T_BACK_END)
        self.assertIn("门廊盆栽偏干发蔫(浇水能缓)", text)
        self.assertIn(NOTICE_TITLE, text)

    def test_03_in_transit_fallback_does_not_anticipate_the_plant(self) -> None:
        self._mutate(
            {"action": "start_journey", "target_place": "street_corner"},
            actor="subject",
            now_iso=T_WILTED,
        )
        raw, _ = engine.load_state_readonly(self.root)
        self.assertEqual(raw["journey"]["state"], "in_transit")

        text, _ = self._render(cfg=_cfg(self.root), now_iso=T_WILTED)
        self._assert_no_plant_leak(text)

    def test_04_unreachable_phone_service_falls_back_without_leaking(self) -> None:
        self._walk_to_street()
        base_url = f"http://127.0.0.1:{_closed_loopback_port()}"
        text, _ = self._render(cfg=_cfg(self.root, base_url=base_url), now_iso=T_WALK_END)
        self._assert_no_plant_leak(text)
        self.assertIn(NOTICE_TITLE, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

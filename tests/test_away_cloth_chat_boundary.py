#!/usr/bin/env python3
"""Ch.41/43: 出门在外时，聊天背景与日常候选都不透视家里那块布。

两条会绕开「本人投影」的入口都要拉直：

* 手机服务不可用、``lived_context_bridge`` 直接读盘兜底时，旧投影形状
  （``courtyard.drying_rack``）仍带着「潮湿/晾晒中」；
* 日常桥的旧投影兜底段（``v02_v03_daily_loop_bridge`` 的
  ``courtyard.drying_rack`` 分支）不看 journey，下雨就发抢收候选。

测试先用真实 v0.4 命令走一遍「上午挂湿布 → 走到书店 → 下雨把露天布打湿」，
再把主状态换成一份旧形状、主投影读不出来的文档，分别读正式日常候选和
交给角色的聊天背景。人在书店时既不该出现抢收候选，也不该在聊天里看到家里
布巾的精确状态；真实回家后两者都恢复。天气与布的真实推进不经过这道门。

Run (WSL)::

    /root/nya-venv/bin/python -B -m unittest tests.test_away_cloth_chat_boundary -v
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for _entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
    str(ROOT / "components" / "phone"),
):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

from chiyo_bundle import lived_context_bridge as chat_bridge  # noqa: E402

# Bind the shared transaction guard before anything installs a no-op shim.
from components.life.scripts import state_tx_guard as _state_tx_guard  # noqa: E402,F401
import v02_v03_daily_loop_bridge as loop_bridge  # noqa: E402
from components.phone.v04_neighborhood_view import (  # noqa: E402
    mutate_v04_neighborhood_view,
)
from components.world.scripts import v04_neighborhood_living as engine  # noqa: E402

CLOTH_ID = "wet_cloth_main"
CLOTH_LABEL = "棉麻布巾"
T0 = "2026-10-15T10:00:00+08:00"
T_RAIN = "2026-10-15T10:20:00+08:00"
T_WET = "2026-10-15T11:20:00+08:00"
T_HOME = "2026-10-15T11:45:00+08:00"

# The words only an at-home observation may put into *her* chat background or
# daily candidates while she stands at the bookstore.
CLOTH_MARKERS = ("院里晾晒", "晾晒中", "潮湿", CLOTH_LABEL)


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


def _cfg(root: Path) -> dict[str, Any]:
    """Phone view switched off: the real disk fallback, no HTTP at all."""
    return {
        "day_root": str(root),
        "memory": True,
        "memory_tool_policy": "restricted",
        "phone": {
            "private_artifacts": True,
            "profile_home": str(root),
            "enabled": False,
        },
    }


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="away-cloth-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "phone").mkdir()

    # ---------------------------------------------------------------- helpers
    def _mutate(
        self, payload: dict[str, Any], *, now_iso: str, actor: str = "subject"
    ) -> dict[str, Any]:
        code, body = mutate_v04_neighborhood_view(
            self.root, payload, actor_side=actor, now_iso=now_iso
        )
        self.assertEqual(code, 200, body)
        return body

    def _collect(self, now_iso: str) -> dict[str, Any]:
        return loop_bridge.collect_v02_v03_loop_candidates(
            self.root, now_iso=now_iso
        )

    def _cloth_descs(self, now_iso: str) -> list[dict[str, Any]]:
        collected = self._collect(now_iso)
        return [
            dict(desc)
            for desc in (collected.get("descriptors") or {}).values()
            if str(desc.get("source_ref") or "").startswith("v04_courtyard_")
        ]

    def _render(self, *, now_iso: str) -> str:
        before = _snap(self.root)
        diag = chat_bridge.measure_context_budget_breakdown(
            self.root, _cfg(self.root), now_iso=now_iso
        )
        self.assertEqual(_snap(self.root), before, "context read must be zero-write")
        return diag["rendered_text"]

    def _assert_no_cloth_leak(self, text: str) -> None:
        for marker in CLOTH_MARKERS:
            self.assertNotIn(marker, text, f"away chat leaked cloth marker {marker!r}")

    # -- real v0.4 round trip ----------------------------------------------------
    def _build_real_away_wet_cloth(self) -> None:
        self._mutate(
            {"action": "set_local_weather", "weather": "clear", "airflow": "medium"},
            now_iso=T0,
            actor="partner",
        )
        self._mutate(
            {
                "action": "hang_or_collect_cloth",
                "operation": "hang",
                "item_id": CLOTH_ID,
                "target_support": "yard_line",
            },
            now_iso=T0,
        )
        self._mutate(
            {"action": "start_journey", "target_place": "bookstore"}, now_iso=T0
        )
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso="2026-10-15T10:15:00+08:00",
        )
        self._mutate(
            {"action": "set_local_weather", "weather": "rain"},
            now_iso=T_RAIN,
            actor="partner",
        )
        engine.advance_v04_neighborhood_processes(self.root, now_iso=T_WET)

    def _write_legacy_projection(self, *, place: str, weather: str = "rain") -> None:
        """An old-shaped, main-projection-unreadable document on the same path.

        ``engine.load_state_readonly`` refuses it (schema mismatch), so the daily
        bridge falls into its ``courtyard.drying_rack`` compatibility branch and
        the chat bridge reads it straight from disk.  The journey anchor is a real
        fact *inside this document* -- it must still close the cloth.
        """
        doc = {
            "schema": "legacy.v04.world_coherence",
            "schema_version": 0,
            "revision": 7,
            "updated_at": T_WET,
            "environment": {"weather": weather, "airflow": "medium", "season": "autumn"},
            "weather_and_ground": {"weather": weather, "airflow": "medium"},
            "journey": {
                "state": "arrived",
                "current_place_id": place,
                "target_place_id": place,
                "origin_place_id": "home",
            },
            "courtyard": {
                "drying_rack": [
                    {
                        "cloth_id": CLOTH_ID,
                        "label": CLOTH_LABEL,
                        "support_id": "yard_line",
                        "state": "wet",
                        "status": "wet",
                        "moisture": 88.0,
                    }
                ]
            },
        }
        world = self.root / "world"
        world.mkdir(parents=True, exist_ok=True)
        (world / "v04_neighborhood_state.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8"
        )

    def _write_legacy_carried_cloth(self) -> None:
        doc = {
            "schema": "legacy.v04.world_coherence",
            "schema_version": 0,
            "revision": 8,
            "environment": {"weather": "rain", "airflow": "medium"},
            "weather_and_ground": {"weather": "rain"},
            "journey": {
                "state": "arrived",
                "current_place_id": "bookstore",
                "origin_place_id": "home",
            },
            "courtyard": {
                "drying_rack": [
                    {
                        "cloth_id": CLOTH_ID,
                        "label": CLOTH_LABEL,
                        "support_id": "hand_bag",
                        "state": "damp",
                        "status": "damp",
                        "moisture": 62.0,
                    }
                ]
            },
        }
        world = self.root / "world"
        world.mkdir(parents=True, exist_ok=True)
        (world / "v04_neighborhood_state.json").write_text(
            json.dumps(doc, ensure_ascii=False), encoding="utf-8"
        )


class AwayClothChatBoundaryTest(_Base):
    def test_01_real_away_disk_fallback_does_not_leak_but_home_does(self) -> None:
        self._build_real_away_wet_cloth()
        raw, exists = engine.load_state_readonly(self.root)
        self.assertTrue(exists)
        self.assertGreater(raw["drying_items"][CLOTH_ID]["moisture"], engine.DAMP_UPPER_THRESHOLD)
        self.assertEqual(raw["journey"]["current_place_id"], "bookstore")

        # Formal daily candidates: no remote cloth action while at the bookstore.
        self.assertEqual(self._cloth_descs(T_WET), [])

        # Chat background read from disk: no precise home cloth state.
        text = self._render(now_iso=T_WET)
        self._assert_no_cloth_leak(text)

        # Back home the owner's own subject projection honestly shows it again
        # (the raw fallback document carries no band, so the canonical view is
        # the honest place to read the restored observation).
        self._mutate({"action": "start_journey", "target_place": "home"}, now_iso=T_WET)
        self._mutate(
            {"action": "advance_or_turnback_journey", "operation": "advance"},
            now_iso=T_HOME,
        )
        from components.phone.v04_neighborhood_view import (
            read_v04_neighborhood_view,
        )

        code, body = read_v04_neighborhood_view(
            self.root, has_subject_capability=True, now_iso=T_HOME
        )
        self.assertEqual(code, 200, body)
        seen = body["drying_items"][CLOTH_ID]
        self.assertTrue(seen["observable_from_here"])
        self.assertIn(seen["moisture_band"], ("wet", "damp"))

    def test_02_legacy_projection_away_closes_candidates_and_chat(self) -> None:
        self._write_legacy_projection(place="bookstore")
        with self.assertRaises(engine.V04NeighborhoodError):
            engine.load_state_readonly(self.root)

        # Formal daily candidates must not offer a remote rescue from the old shape.
        self.assertEqual(self._cloth_descs(T_WET), [])

        # The chat background still knows where she is, but not the cloth.
        text = self._render(now_iso=T_WET)
        self.assertIn("身在:", text)
        self._assert_no_cloth_leak(text)

    def test_03_legacy_projection_home_restores_honest_observation(self) -> None:
        self._write_legacy_projection(place="home")

        descs = self._cloth_descs(T_WET)
        self.assertTrue(
            [d for d in descs if d.get("source_ref") == f"v04_courtyard_cloth:{CLOTH_ID}"],
            descs,
        )
        text = self._render(now_iso=T_WET)
        self.assertIn("院里晾晒", text)
        self.assertIn(CLOTH_LABEL, text)

    def test_04_legacy_projection_without_journey_keeps_old_semantics(self) -> None:
        self._write_legacy_projection(place="")
        world = self.root / "world" / "v04_neighborhood_state.json"
        doc = json.loads(world.read_text(encoding="utf-8"))
        doc.pop("journey", None)
        world.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

        # No journey fact -> nothing is guessed; the old shape still speaks.
        self.assertTrue(
            [
                d
                for d in self._cloth_descs(T_WET)
                if d.get("source_ref") == f"v04_courtyard_cloth:{CLOTH_ID}"
            ]
        )
        self.assertIn("院里晾晒", self._render(now_iso=T_WET))

    def test_05_carried_cloth_still_travels_with_her(self) -> None:
        self._write_legacy_carried_cloth()
        text = self._render(now_iso=T_WET)
        self.assertIn("院里晾晒", text)
        self.assertIn(CLOTH_LABEL, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

#!/usr/bin/env python3
"""Ch.45 situational capability awareness inside the ordinary lived-turn context.

Proves the existing zero-write projection reaches the real
``build_lived_turn_context`` output: a known available capability and an explicit
absent/blocked one are named, unknown stays unknown, hidden/private matter is
withheld, and repeated reads write nothing.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "components" / "life" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402

TZ = timezone(timedelta(hours=8))
NOW = "2026-12-11T10:00:00+08:00"
MICRO_INTENT_SCHEMA = "chiyo.life.v02_v03_micro_intent.v1"
RLF_STATE_REL = ("governance", "v02_representation_lease_forget_state.json")


def _snap(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
    if not root.exists():
        return out
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        st = p.lstat()
        if p.is_file() and not p.is_symlink():
            out[rel] = (
                int(st.st_size),
                int(st.st_mtime_ns),
                hashlib.sha256(p.read_bytes()).hexdigest(),
            )
        else:
            out[rel] = (0, int(st.st_mtime_ns), "dir")
    return out


def _write_json(path: Path, doc: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")


def _cfg(root: Path, *, private: bool = True) -> dict:
    cfg: dict = {
        "day_root": str(root),
        "phone": {
            "enabled": False,
            "profile_home": str(root),
            "private_artifacts": bool(private),
        },
    }
    if not private:
        # Restricted memory policy + non-private artifacts is the existing
        # switch that denies the subject-private view.
        cfg["memory"] = True
        cfg["memory_tool_policy"] = "restricted"
    return cfg


class SituationalCapabilityContextTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="v08-ch45-cap-ctx-"))
        self.root = self.tmp / "day"
        self.root.mkdir()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_matter(self, objects: dict) -> None:
        _write_json(
            self.root / "world" / "v08_matter_space.json",
            {"matter_objects": objects},
        )

    def _write_cooldowns(self, rows: dict) -> None:
        _write_json(
            self.root / "life" / "v02_v03_intent_cooldowns.json",
            {"schema": MICRO_INTENT_SCHEMA, "revision": len(rows), "cooldowns": rows},
        )

    def _render(self, *, private: bool = True, incoming: str = "") -> str:
        return lcb.build_lived_turn_context(
            self.root,
            _cfg(self.root, private=private),
            incoming,
            now_iso=NOW,
        )

    def test_available_and_blocked_capability_reach_ordinary_context(self) -> None:
        self._write_matter(
            {
                "paper_01": {
                    "object_id": "paper_01",
                    "label_cn": "一叠纸",
                    "item_kind": "paper",
                    "parent_id": "home_desk",
                }
            }
        )
        expires = (datetime.fromisoformat(NOW) + timedelta(hours=3)).isoformat()
        self._write_cooldowns(
            {
                "micro:origami": {
                    "intent_key": "micro:origami",
                    "category": "ORIGAMI_FOLD_GEOMETRY",
                    "zone_id": "home",
                    "reason_code": "UNSUPPORTED_CAPABILITY",
                    "recorded_at": NOW,
                    "expires_at": expires,
                }
            }
        )

        before = _snap(self.tmp)
        ctx = self._render(incoming="你现在能做点什么？")
        self.assertEqual(before, _snap(self.tmp), "context render must stay zero-write")

        # Available capability, only as the projection phrased it.
        self.assertIn("眼下做得到", ctx)
        self.assertIn("手边有纸页，可以翻看或记两笔", ctx)
        # Explicit absent/blocked capability, from the owner-backed category.
        self.assertIn("眼下做不到", ctx)
        self.assertIn("把纸折成特定形状的几何动作", ctx)
        # Never surface the raw internal code or invent a missing action.
        self.assertNotIn("ORIGAMI_FOLD_GEOMETRY", ctx)
        self.assertNotIn("暂时做不了的", ctx)

        # A second read is still zero-write and deterministic.
        ctx_again = self._render(incoming="你现在能做点什么？")
        self.assertEqual(before, _snap(self.tmp), "repeat render must stay zero-write")
        self.assertIn("手边有纸页，可以翻看或记两笔", ctx_again)
        self.assertIn("把纸折成特定形状的几何动作", ctx_again)

    def test_no_relevant_state_yields_no_inventory(self) -> None:
        empty_ctx = self._render(incoming="你现在能做点什么？")
        self.assertNotIn("此刻能做与做不到", empty_ctx)
        self.assertNotIn("眼下做得到", empty_ctx)
        self.assertNotIn("眼下做不到", empty_ctx)

        # An expired cooldown alone is not a live blocked capability.
        expired = (datetime.fromisoformat(NOW) - timedelta(hours=1)).isoformat()
        self._write_cooldowns(
            {
                "micro:old": {
                    "intent_key": "micro:old",
                    "category": "ORIGAMI_FOLD_GEOMETRY",
                    "zone_id": "home",
                    "reason_code": "UNSUPPORTED_CAPABILITY",
                    "recorded_at": expired,
                    "expires_at": expired,
                }
            }
        )
        expired_ctx = self._render(incoming="你现在能做点什么？")
        self.assertNotIn("此刻能做与做不到", expired_ctx)
        self.assertNotIn("把纸折成特定形状的几何动作", expired_ctx)

    def test_hidden_and_private_matter_stay_withheld(self) -> None:
        self._write_matter(
            {
                "paper_01": {
                    "object_id": "paper_01",
                    "label_cn": "一叠纸",
                    "item_kind": "paper",
                    "parent_id": "home_desk",
                },
                "pen_01": {
                    "object_id": "pen_01",
                    "label_cn": "常用勾线笔",
                    "item_kind": "tool",
                    "parent_id": "home_desk",
                },
            }
        )
        # Existing Forget hold hides the pen; it must not become a capability cue.
        _write_json(
            self.root.joinpath(*RLF_STATE_REL),
            {
                "holds": {
                    "hold-pen": {
                        "status": "HOLD_PENDING_SCOPE_CLARIFICATION",
                        "read_blocked": True,
                        "scoped_source_ids": ["pen_01"],
                    }
                }
            },
        )

        ctx = self._render(incoming="桌上有什么能用的？")
        self.assertIn("手边有纸页，可以翻看或记两笔", ctx)
        self.assertNotIn("手边有笔一类的工具", ctx)

        # Restricted private-artifact policy withholds the whole view.
        private_ctx = self._render(private=False, incoming="桌上有什么能用的？")
        self.assertNotIn("此刻能做与做不到", private_ctx)
        self.assertNotIn("手边有纸页，可以翻看或记两笔", private_ctx)


if __name__ == "__main__":
    unittest.main()

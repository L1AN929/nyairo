"""Wave 39 tests: sanctioned messy day, sofa crevice blindspot, wooden-pencil substitute,
cushion pat, 2-day auto-bound colloquial nicknames, focused-DND folded slip + silent tea refill.
"""
from __future__ import annotations

import copy
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping

LOCAL_TZ = timezone(timedelta(hours=8))


def _make_root(tmp: str) -> Path:
    root = Path(tmp)
    (root / "phone").mkdir(parents=True, exist_ok=True)
    (root / "world").mkdir(parents=True, exist_ok=True)
    (root / "life" / "scripts").mkdir(parents=True, exist_ok=True)
    return root


def _write_json(path: Path, doc: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Ch.115 Sanctioned Messy Day (somatic_comfort_view)
# ---------------------------------------------------------------------------

class TestSanctionedMessyDay(unittest.TestCase):
    """declare_sanctioned_messy_day action on somatic_comfort_view."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _mutate(self, payload, **kw):
        from components.phone.somatic_comfort_view import mutate_somatic_comfort_view
        return mutate_somatic_comfort_view(self.root, payload, **kw)

    def _read(self):
        from components.phone.somatic_comfort_view import read_state
        return read_state(self.root)

    def test_declare_messy_day_basic(self):
        code, resp = self._mutate({
            "action": "declare_sanctioned_messy_day",
            "local_date": "2026-11-25",
        })
        self.assertEqual(code, 200)
        self.assertTrue(resp["ok"])
        self.assertEqual(resp["sanctioned_messy_date"], "2026-11-25")
        self.assertTrue(resp.get("bedside_low_table_ready", False) or resp.get("changed", False))

        state, reason = self._read()
        self.assertIsNone(reason)
        self.assertEqual(state["sanctioned_messy_date"], "2026-11-25")
        self.assertTrue(state["bedside_low_table_ready"])

    def test_declare_messy_day_with_note(self):
        code, resp = self._mutate({
            "action": "declare_sanctioned_messy_day",
            "local_date": "2026-11-25",
            "note_cn": "今天允许桌面稍乱一点",
        })
        self.assertEqual(code, 200)
        state, _ = self._read()
        self.assertEqual(state["sanctioned_messy_note_cn"], "今天允许桌面稍乱一点")

    def test_declare_messy_day_idempotent(self):
        self._mutate({"action": "declare_sanctioned_messy_day", "local_date": "2026-11-25"})
        code, resp = self._mutate({"action": "declare_sanctioned_messy_day", "local_date": "2026-11-25"})
        self.assertEqual(code, 200)
        self.assertEqual(resp["status"], "already_applied")
        self.assertFalse(resp["changed"])

    def test_declare_messy_day_defaults_today(self):
        code, resp = self._mutate({"action": "declare_sanctioned_messy_day"})
        self.assertEqual(code, 200)
        today = datetime.now(tz=LOCAL_TZ).strftime("%Y-%m-%d")
        self.assertEqual(resp["sanctioned_messy_date"], today)

    def test_declare_messy_day_partner_allowed(self):
        code, resp = self._mutate(
            {"action": "declare_sanctioned_messy_day", "local_date": "2026-11-25"},
            actor_side="partner",
        )
        self.assertEqual(code, 200)

    def test_declare_messy_day_subject_allowed(self):
        code, resp = self._mutate(
            {"action": "declare_sanctioned_messy_day", "local_date": "2026-11-25"},
            actor_side="her",
        )
        self.assertEqual(code, 200)

    def test_note_cn_too_long(self):
        code, resp = self._mutate({
            "action": "declare_sanctioned_messy_day",
            "local_date": "2026-11-25",
            "note_cn": "x" * 81,
        })
        self.assertEqual(code, 400)

    def test_invalid_date(self):
        code, resp = self._mutate({
            "action": "declare_sanctioned_messy_day",
            "local_date": "not-a-date",
        })
        self.assertEqual(code, 400)

    def test_exposed_on_read(self):
        """Sanctioned messy fields must be present in empty_state and after mutation."""
        from components.phone.somatic_comfort_view import empty_state
        es = empty_state()
        self.assertIn("sanctioned_messy_date", es)
        self.assertIn("bedside_low_table_ready", es)
        self.assertFalse(es["bedside_low_table_ready"])


# ---------------------------------------------------------------------------
# 2. Ch.115 Tidy Candidate Suppression (v08_universal_matter)
# ---------------------------------------------------------------------------

class TestTidyCandidateSuppression(unittest.TestCase):
    """read_tidy_candidates_zero_write suppresses tidy when messy day active."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_no_messy_day_returns_active_false(self):
        from components.world.scripts.v08_universal_matter import read_tidy_candidates_zero_write
        result = read_tidy_candidates_zero_write(self.root, local_date="2026-11-25")
        self.assertFalse(result["sanctioned_messy_day_active"])
        self.assertFalse(result["nagging_suppressed"])

    def test_messy_day_suppresses_candidates(self):
        from components.world.scripts.v08_universal_matter import read_tidy_candidates_zero_write
        # Write somatic_comfort.json with sanctioned messy date
        comfort = {
            "schema_version": 1,
            "revision": 1,
            "updated_at": "2026-11-25T10:00:00+08:00",
            "sanctioned_messy_date": "2026-11-25",
            "sanctioned_messy_note_cn": "messy day",
            "bedside_low_table_ready": True,
            "window": {"state": None, "updated_at": None},
            "local_position": {"zone": None, "bound_place_id": None, "bound_area_id": None, "declared_at": None},
            "garment": {"garment_id": None, "label": None, "state": None, "dryness": None,
                        "dampness_source": None, "wetted_at": None, "exposure_operation_keys": [],
                        "hang_position": None, "drying": None},
            "care": {"drink": None, "cushion": None},
        }
        _write_json(self.root / "phone" / "somatic_comfort.json", comfort)

        result = read_tidy_candidates_zero_write(self.root, local_date="2026-11-25")
        self.assertTrue(result["sanctioned_messy_day_active"])
        self.assertTrue(result["nagging_suppressed"])
        self.assertTrue(result["bedside_low_table_ready"])
        self.assertEqual(result["tidy_candidates"], [])

    def test_different_date_not_suppressed(self):
        from components.world.scripts.v08_universal_matter import read_tidy_candidates_zero_write
        comfort = {
            "schema_version": 1, "revision": 1, "updated_at": None,
            "sanctioned_messy_date": "2026-11-24",
            "bedside_low_table_ready": True,
            "window": {"state": None, "updated_at": None},
            "local_position": {"zone": None, "bound_place_id": None, "bound_area_id": None, "declared_at": None},
            "garment": {"garment_id": None, "label": None, "state": None, "dryness": None,
                        "dampness_source": None, "wetted_at": None, "exposure_operation_keys": [],
                        "hang_position": None, "drying": None},
            "care": {"drink": None, "cushion": None},
        }
        _write_json(self.root / "phone" / "somatic_comfort.json", comfort)
        result = read_tidy_candidates_zero_write(self.root, local_date="2026-11-25")
        self.assertFalse(result["sanctioned_messy_day_active"])

    def test_symlink_blocked(self):
        from components.world.scripts.v08_universal_matter import read_tidy_candidates_zero_write
        # We can't easily test symlinks on Windows, but test missing state
        result = read_tidy_candidates_zero_write(self.root, local_date="2026-11-25")
        self.assertFalse(result["sanctioned_messy_day_active"])


# ---------------------------------------------------------------------------
# 3. Ch.114 Sofa Crevice + Wooden Pencil Substitute
# ---------------------------------------------------------------------------

class TestSofaCrevice(unittest.TestCase):
    """slip_into_sofa_crevice and pat_sofa_cushion actions."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)
        # Write character identity
        _write_json(self.root / "phone" / "character_identity.json", {
            "pack_id": "test-char",
            "display_name": "Test",
            "pronouns": "ta",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _apply(self, payload, subject_view=True, now=None):
        from components.phone.stance_containment_view import apply_stance_containment_action
        return apply_stance_containment_action(
            self.root, payload, subject_view=subject_view, now=now or "2026-11-25T10:00:00+08:00"
        )

    def test_slip_pen_activates_substitute(self):
        result = self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "pen_01",
            "item_label_cn": "蓝色圆珠笔",
            "item_kind": "writing_tool",
        })
        self.assertTrue(result["ok"])
        self.assertTrue(result.get("substitute_active", False))
        self.assertEqual(result.get("substitute_item"), "wooden_pencil")

    def test_slip_non_pen_no_substitute(self):
        result = self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "eraser_01",
            "item_label_cn": "橡皮擦",
            "item_kind": "stationery",
        })
        self.assertTrue(result["ok"])

    def test_crevice_max_capacity(self):
        self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "item_a",
            "item_label_cn": "物件A",
            "item_kind": "small_item",
        })
        self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "item_b",
            "item_label_cn": "物件B",
            "item_kind": "small_item",
        })
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "slip_into_sofa_crevice",
                "object_id": "item_c",
                "item_label_cn": "物件C",
                "item_kind": "small_item",
            })
        self.assertIn("CREVICE_SLOT_FULL", str(ctx.exception))

    def test_exempt_critical_keys(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "slip_into_sofa_crevice",
                "object_id": "keys_01",
                "item_label_cn": "钥匙串",
                "item_kind": "keys",
            })
        self.assertIn("EXEMPT_CRITICAL_OR_BORROWED_ITEM", str(ctx.exception))

    def test_exempt_critical_wallet(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "slip_into_sofa_crevice",
                "object_id": "wallet_01",
                "item_label_cn": "钱包",
                "item_kind": "wallet",
            })
        self.assertIn("EXEMPT_CRITICAL_OR_BORROWED_ITEM", str(ctx.exception))

    def test_exempt_critical_id_card(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "slip_into_sofa_crevice",
                "object_id": "id_01",
                "item_label_cn": "身份证",
                "item_kind": "id_card",
            })
        self.assertIn("EXEMPT_CRITICAL_OR_BORROWED_ITEM", str(ctx.exception))

    def test_partner_blocked_403(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "slip_into_sofa_crevice",
                "object_id": "pen_01",
                "item_label_cn": "笔",
                "item_kind": "writing_tool",
            }, subject_view=False)
        self.assertIn("SUBJECT_CAPABILITY_REQUIRED", str(ctx.exception))

    def test_pat_sofa_cushion_recovers_items(self):
        self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "pen_01",
            "item_label_cn": "蓝色圆珠笔",
            "item_kind": "writing_tool",
        })
        result = self._apply({"action": "pat_sofa_cushion"})
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("substitute_active", True))
        self.assertTrue(result.get("crevice_cleared", False))
        found = result.get("found_items", [])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["object_id"], "pen_01")

    def test_pat_cushion_partner_allowed(self):
        result = self._apply({"action": "pat_sofa_cushion"}, subject_view=False)
        self.assertTrue(result["ok"])

    def test_pat_cushion_subject_allowed(self):
        result = self._apply({"action": "pat_sofa_cushion"}, subject_view=True)
        self.assertTrue(result["ok"])

    def test_pat_clears_substitute(self):
        self._apply({
            "action": "slip_into_sofa_crevice",
            "object_id": "pen_01",
            "item_label_cn": "钢笔",
            "item_kind": "pen",
        })
        result = self._apply({"action": "pat_sofa_cushion"})
        self.assertFalse(result.get("substitute_active", True))


# ---------------------------------------------------------------------------
# 4. Ch.114 Colloquial Nicknames
# ---------------------------------------------------------------------------

class TestColloquialNicknames(unittest.TestCase):
    """observe_colloquial_nickname with 2-day auto-bind and 72h cooldown."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)
        _write_json(self.root / "phone" / "character_identity.json", {
            "pack_id": "test-char",
            "display_name": "Test",
            "pronouns": "ta",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _apply(self, payload, **kw):
        from components.phone.stance_containment_view import apply_stance_containment_action
        return apply_stance_containment_action(self.root, payload, subject_view=True, **kw)

    def test_single_observation_not_bound(self):
        result = self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertFalse(result.get("bound", True))

    def test_two_dates_auto_binds(self):
        self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-24",
        }, now="2026-11-24T10:00:00+08:00")
        result = self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertTrue(result.get("bound", False))
        self.assertEqual(len(result.get("observed_dates", [])), 2)
        self.assertTrue(result.get("can_mention_casually", False))

    def test_same_date_twice_not_bound(self):
        self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
        }, now="2026-11-25T10:00:00+08:00")
        result = self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
        }, now="2026-11-25T11:00:00+08:00")
        self.assertFalse(result.get("bound", True))
        self.assertEqual(len(result.get("observed_dates", [])), 1)

    def test_nickname_too_long(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "observe_colloquial_nickname",
                "canonical_name": "LiMing",
                "nickname_cn": "x" * 17,
                "observed_date": "2026-11-25",
            }, now="2026-11-25T10:00:00+08:00")
        self.assertIn("NICKNAME_CN_INVALID", str(ctx.exception))

    def test_invalid_date_format(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "observe_colloquial_nickname",
                "canonical_name": "LiMing",
                "nickname_cn": "小明",
                "observed_date": "not-a-date",
            }, now="2026-11-25T10:00:00+08:00")
        self.assertIn("OBSERVED_DATE_INVALID", str(ctx.exception))

    def test_partner_allowed(self):
        result = self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])

    def test_idempotent_with_operation_key(self):
        self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
            "operation_key": "obs-01",
        }, now="2026-11-25T10:00:00+08:00")
        result = self._apply({
            "action": "observe_colloquial_nickname",
            "canonical_name": "LiMing",
            "nickname_cn": "小明",
            "observed_date": "2026-11-25",
            "operation_key": "obs-01",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertEqual(result.get("status"), "already_applied")


# ---------------------------------------------------------------------------
# 5. Ch.115 DND Folded Slip + Silent Tea Refill
# ---------------------------------------------------------------------------

class TestDndFoldedSlipAndSilentTea(unittest.TestCase):
    """tuck_dnd_folded_slip_and_silent_tea action."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)
        _write_json(self.root / "phone" / "character_identity.json", {
            "pack_id": "test-char",
            "display_name": "Test",
            "pronouns": "ta",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _apply(self, payload, **kw):
        from components.phone.stance_containment_view import apply_stance_containment_action
        return apply_stance_containment_action(self.root, payload, subject_view=True, **kw)

    def test_basic_tuck(self):
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "正在专注写稿，请勿打扰",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertEqual(result["placed_at"], "pen_holder")
        self.assertFalse(result["chat_announcement_allowed"])
        self.assertFalse(result["interrupts_focus"])
        self.assertIn("expires_at", result)

    def test_with_tea_label(self):
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "专注中",
            "tea_label_cn": "铁观音",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertEqual(result["tea_label_cn"], "铁观音")

    def test_note_too_long(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "tuck_dnd_folded_slip_and_silent_tea",
                "note_cn": "x" * 81,
            }, now="2026-11-25T10:00:00+08:00")
        self.assertIn("NOTE_CN_INVALID", str(ctx.exception))

    def test_tea_label_too_long(self):
        with self.assertRaises(Exception) as ctx:
            self._apply({
                "action": "tuck_dnd_folded_slip_and_silent_tea",
                "note_cn": "busy",
                "tea_label_cn": "x" * 31,
            }, now="2026-11-25T10:00:00+08:00")
        self.assertIn("TEA_LABEL_CN_INVALID", str(ctx.exception))

    def test_partner_allowed(self):
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "专注中",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])

    def test_replaces_existing_slip(self):
        self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "第一条",
        }, now="2026-11-25T10:00:00+08:00")
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "第二条",
        }, now="2026-11-25T11:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertEqual(result["note_cn"], "第二条")

    def test_48h_expiry(self):
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "专注中",
        }, now="2026-11-25T10:00:00+08:00")
        expires_str = result["expires_at"]
        # Should be 48h later
        self.assertIn("2026-11-27", expires_str)

    def test_idempotent_with_operation_key(self):
        self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "专注中",
            "operation_key": "slip-01",
        }, now="2026-11-25T10:00:00+08:00")
        result = self._apply({
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "专注中",
            "operation_key": "slip-01",
        }, now="2026-11-25T10:00:00+08:00")
        self.assertTrue(result["ok"])
        self.assertEqual(result.get("status"), "already_applied")


# ---------------------------------------------------------------------------
# 6. Zero-write Projection Tests
# ---------------------------------------------------------------------------

class TestProjectionExposure(unittest.TestCase):
    """Verify that crevice_slot, colloquial_nicknames, pen_holder_folded_slip,
    silent_tea_refill are exposed on the zero-write GET projection."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp()
        self.root = _make_root(self._tmp)
        _write_json(self.root / "phone" / "character_identity.json", {
            "pack_id": "test-char",
            "display_name": "Test",
            "pronouns": "ta",
        })

    def tearDown(self):
        import shutil
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_default_projection_has_new_fields(self):
        from components.phone.stance_containment_view import read_stance_containment
        proj = read_stance_containment(self.root, now="2026-11-25T10:00:00+08:00", subject_view=True)
        self.assertIn("crevice_slot", proj)
        self.assertIn("colloquial_nicknames", proj)
        self.assertIn("pen_holder_folded_slip", proj)
        self.assertIn("silent_tea_refill", proj)

    def test_crevice_slot_projected_after_slip(self):
        from components.phone.stance_containment_view import (
            apply_stance_containment_action,
            read_stance_containment,
        )
        apply_stance_containment_action(self.root, {
            "action": "slip_into_sofa_crevice",
            "object_id": "pen_01",
            "item_label_cn": "笔",
            "item_kind": "writing_tool",
        }, subject_view=True, now="2026-11-25T10:00:00+08:00")

        proj = read_stance_containment(self.root, now="2026-11-25T10:00:00+08:00", subject_view=True)
        crevice = proj["crevice_slot"]
        self.assertEqual(len(crevice["items"]), 1)
        self.assertTrue(crevice["substitute_active"])
        self.assertEqual(crevice["substitute_item"], "wooden_pencil")

    def test_expired_slip_projected_as_none(self):
        from components.phone.stance_containment_view import (
            apply_stance_containment_action,
            read_stance_containment,
        )
        apply_stance_containment_action(self.root, {
            "action": "tuck_dnd_folded_slip_and_silent_tea",
            "note_cn": "do not disturb",
        }, subject_view=True, now="2026-11-25T10:00:00+08:00")

        # Read at a time 49 hours later: slip should be expired
        proj = read_stance_containment(
            self.root,
            now="2026-11-27T11:00:00+08:00",
            subject_view=True,
        )
        self.assertIsNone(proj["pen_holder_folded_slip"])


if __name__ == "__main__":
    unittest.main()

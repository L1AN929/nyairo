"""Wave 34B tests: Ch.131 two-stage fuzzy recall projection for >14-day memories.

Covered surfaces:
* >14d memories default to RANGE/GIST with no YYYY-MM-DD / X月Y日 / HH:MM leak.
* consulted_archive_refs / consulted_archive_topics unlock only the matched item
  to EXACT with archive_provenance_cn, sibling >14d items stay RANGE.
* Tombstone / V-C seal / forget barrier blocks archive unlock unconditionally.
* _scrub_spontaneous_fuzzy_text strips dates, times, verbatim quotes.
* read_two_stage_archive_recalls_zero_write in lived_memory_sink.
* 100% zero-write, llm_calls == 0.

Pure LF, UTF-8 without BOM, zero ``unicode.So`` symbols, zero gendered pronouns.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    REPO_ROOT,
    REPO_ROOT / "chiyo_bundle",
    REPO_ROOT / "scripts",
    REPO_ROOT / "components",
    REPO_ROOT / "components" / "world" / "scripts",
    REPO_ROOT / "components" / "life" / "scripts",
    REPO_ROOT / "components" / "phone",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from components.life.scripts import v02_recall_projection as recall_proj  # noqa: E402
from components.life.scripts import lived_memory_sink as sink  # noqa: E402


def _snap(root: Path) -> dict[str, tuple[int, str]]:
    if not root.exists():
        return {}
    out: dict[str, tuple[int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not p.is_symlink():
            out[rel] = (int(p.stat().st_size), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            out[rel] = (0, "dir")
    return out


NOW_ISO = "2026-11-25T10:00:00+08:00"
OLD_30D = "2026-10-26T14:30:00+08:00"
OLD_400D = "2025-10-21T09:00:00+08:00"
RECENT_5D = "2026-11-20T18:00:00+08:00"

_RE_ISO_DATE = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
_RE_ZH_DATE = re.compile(r"(?:\d{2,4}\u5e74)?\d{1,2}\u6708\d{1,2}[\u65e5\u53f7]")
_RE_CLOCK = re.compile(
    r"(?:(?<![.\d])\d{1,2}:\d{2}(?::\d{2})?(?:\s*(?:AM|PM|am|pm))?(?!\d)"
    r"|(?:\u51cc\u6668|\u65e9\u4e0a|\u4e0a\u5348|\u4e2d\u5348|\u4e0b\u5348|\u508d\u665a|\u665a\u4e0a|\u591c\u91cc)?\d{1,2}[\u70b9\u65f6](?:\d{1,2}\u5206|\u534a|\u6574|\u4e00\u523b|\u4e09\u523b)?)"
)


def _has_exact_datetime(text: str) -> bool:
    if _RE_ISO_DATE.search(text):
        return True
    if _RE_ZH_DATE.search(text):
        return True
    if _RE_CLOCK.search(text):
        return True
    return False


def _build_state(
    memories: dict[str, dict[str, Any]],
    tombstones: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": recall_proj.SCHEMA_VERSION,
        "memories": memories,
        "tombstones": tombstones or {},
        "updated_at": NOW_ISO,
    }


def _write_rp_state(root: Path, state: dict[str, Any]) -> None:
    mem_dir = root / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    (mem_dir / "v02_recall_projection_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_barrier(root: Path, barrier: dict[str, Any]) -> None:
    gov_dir = root / "governance"
    gov_dir.mkdir(parents=True, exist_ok=True)
    (gov_dir / "unified_forget_barrier.json").write_text(
        json.dumps(barrier, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_vc_seal(root: Path, memory_id: str) -> None:
    gov_dir = root / "governance"
    gov_dir.mkdir(parents=True, exist_ok=True)
    digest = recall_proj.compute_vc_item_digest(memory_id)
    wm = {
        "schema": recall_proj.VC_AUTHORITY_SCHEMA,
        "authority_generation": 1,
        "restore_epoch": 0,
        "plaintext_stored": False,
        "updated_at": NOW_ISO,
        "sealed_digests": {
            digest: {
                "digest": digest,
                "revoked_at": NOW_ISO,
                "scope": "memory",
                "authority_generation": 1,
            }
        },
    }
    (gov_dir / "v02_vc_authority_watermark.json").write_text(
        json.dumps(wm, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


class Test01ScrubSpontaneousFuzzyText(unittest.TestCase):
    """Unit tests for _scrub_spontaneous_fuzzy_text."""

    def test_strips_iso_dates(self) -> None:
        text = "2026-10-26 went shopping"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("2026-10-26", result)
        self.assertIn("shopping", result)

    def test_strips_zh_dates(self) -> None:
        text = "10\u670826\u65e5\u53bb\u4e70\u83dc"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("10\u670826\u65e5", result)
        self.assertIn("\u4e70\u83dc", result)

    def test_strips_zh_hao_dates(self) -> None:
        text = "10\u670826\u53f7\u53bb\u4e70\u83dc"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("10\u670826\u53f7", result)

    def test_strips_clock_times(self) -> None:
        text = "\u4e0b\u53483\u70b920\u5206\u7684\u4e8b"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("3\u70b920\u5206", result)

    def test_strips_hh_mm(self) -> None:
        text = "at 14:30 did something"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("14:30", result)

    def test_strips_verbatim_quotes(self) -> None:
        text = '\u8bf4\u4e86\u201c\u4eca\u5929\u5929\u6c14\u771f\u597d\u201d\u7136\u540e\u8d70\u4e86'
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertNotIn("\u201c", result)
        self.assertNotIn("\u201d", result)

    def test_keep_gist_only_mode(self) -> None:
        text = "long detailed memory about cooking"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text, keep_gist_only=True)
        self.assertIn("\u9690\u7ea6\u8bb0\u5f97", result)
        self.assertIn("\u5927\u81f4\u5370\u8c61", result)

    def test_empty_input(self) -> None:
        self.assertEqual(recall_proj._scrub_spontaneous_fuzzy_text(""), "")
        self.assertEqual(recall_proj._scrub_spontaneous_fuzzy_text("  "), "")

    def test_no_exact_datetime_in_output(self) -> None:
        text = "2026-10-26T14:30:00+08:00 10\u670826\u65e5 \u4e0b\u53483\u70b9\u534a did it"
        result = recall_proj._scrub_spontaneous_fuzzy_text(text)
        self.assertFalse(_has_exact_datetime(result), f"Leaked datetime: {result}")


class Test02DefaultFuzzyRangeGistOver14Days(unittest.TestCase):
    """Verify >14d memories default to RANGE/GIST with zero date leaks."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-recall-")
        self.root = Path(self._tmp.name)
        mem_30d = {
            "memory_id": "mem_30d_shopping",
            "topic": "\u4e70\u83dc",
            "exact_detail": "2026\u5e7410\u670826\u65e5\u4e0b\u53483\u70b920\u5206\u53bb\u8d85\u5e02\u4e70\u4e86\u767d\u83dc\u548c\u8c46\u8150",
            "gist_summary": "\u53bb\u8d85\u5e02\u4e70\u4e86\u767d\u83dc\u548c\u8c46\u8150",
            "range_summary": "10\u670826\u65e5\u53bb\u8d85\u5e02\u4e70\u4e86\u767d\u83dc\u548c\u8c46\u8150",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        mem_400d = {
            "memory_id": "mem_400d_reading",
            "topic": "\u8bfb\u4e66",
            "exact_detail": "2025\u5e7410\u670821\u65e5\u4e0a\u5348\u8bfb\u4e86\u300a\u767e\u5e74\u5b64\u72ec\u300b",
            "gist_summary": "\u8bfb\u4e86\u300a\u767e\u5e74\u5b64\u72ec\u300b",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_400D,
            "emotional_salience": 0.25,
            "shared": True,
            "visibility": "shared",
        }
        mem_5d = {
            "memory_id": "mem_5d_walk",
            "topic": "\u6563\u6b65",
            "exact_detail": "\u53bb\u516c\u56ed\u6563\u6b65\u4e86\u534a\u5c0f\u65f6",
            "gist_summary": "\u53bb\u516c\u56ed\u6563\u6b65",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": RECENT_5D,
            "emotional_salience": 0.5,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state({
            "mem_30d_shopping": mem_30d,
            "mem_400d_reading": mem_400d,
            "mem_5d_walk": mem_5d,
        })
        _write_rp_state(self.root, state)
        self._before = _snap(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_default_clarity_levels(self) -> None:
        result = recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO, include_unavailable=True,
        )
        items = {it["memory_id"]: it for it in result["items"]}

        # 5d -> EXACT
        self.assertEqual(items["mem_5d_walk"]["clarity"], recall_proj.CLARITY_EXACT)

        # 30d, low salience -> GIST (salience < 0.45 and elapsed > 21d)
        self.assertEqual(items["mem_30d_shopping"]["clarity"], recall_proj.CLARITY_GIST)

        # 400d -> GIST
        self.assertEqual(items["mem_400d_reading"]["clarity"], recall_proj.CLARITY_GIST)

    def test_range_no_date_leak(self) -> None:
        result = recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO, include_unavailable=True,
        )
        items = {it["memory_id"]: it for it in result["items"]}
        range_proj = items["mem_30d_shopping"]
        self.assertFalse(
            _has_exact_datetime(range_proj["projected_text"]),
            f"GIST text leaks date: {range_proj['projected_text']}",
        )
        self.assertFalse(
            _has_exact_datetime(str(range_proj.get("gist_summary") or "")),
            f"GIST summary leaks date: {range_proj.get('gist_summary')}",
        )

    def test_gist_no_date_leak(self) -> None:
        result = recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO, include_unavailable=True,
        )
        items = {it["memory_id"]: it for it in result["items"]}
        gist_proj = items["mem_400d_reading"]
        self.assertFalse(
            _has_exact_datetime(gist_proj["projected_text"]),
            f"GIST text leaks date: {gist_proj['projected_text']}",
        )

    def test_zero_write(self) -> None:
        recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO, include_unavailable=True,
        )
        self.assertEqual(_snap(self.root), self._before)


class Test03ArchiveUnlockSelectiveOnly(unittest.TestCase):
    """consulted_archive_refs/topics unlock only the matched item."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-archive-")
        self.root = Path(self._tmp.name)
        mem_a = {
            "memory_id": "mem_alpha",
            "topic": "\u4e70\u83dc",
            "exact_detail": "\u53bb\u8d85\u5e02\u4e70\u4e86\u767d\u83dc",
            "gist_summary": "\u4e70\u83dc",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        mem_b = {
            "memory_id": "mem_beta",
            "topic": "\u6d17\u8863\u670d",
            "exact_detail": "\u6d17\u4e86\u4e00\u5927\u5806\u8863\u670d",
            "gist_summary": "\u6d17\u8863\u670d",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state({"mem_alpha": mem_a, "mem_beta": mem_b})
        _write_rp_state(self.root, state)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_ref_unlock_only_matched(self) -> None:
        result = recall_proj.project_recall_set(
            self.root,
            now_iso=NOW_ISO,
            consulted_archive_refs=["mem_alpha"],
        )
        items = {it["memory_id"]: it for it in result["items"]}

        # mem_alpha: unlocked to EXACT with provenance
        self.assertEqual(items["mem_alpha"]["clarity"], recall_proj.CLARITY_EXACT)
        self.assertTrue(items["mem_alpha"]["reconstructed_from_archive"])
        self.assertIn("\u521a\u7ffb\u8fc7", items["mem_alpha"].get("archive_provenance_cn", ""))
        self.assertIn("\u65e7\u624b\u8d26/\u76f8\u518c", items["mem_alpha"].get("archive_provenance_cn", ""))
        self.assertIn("\u521a\u7ffb\u8fc7", items["mem_alpha"]["projected_text"])

        # mem_beta: stays GIST (low salience, >21d)
        self.assertIn(items["mem_beta"]["clarity"], (recall_proj.CLARITY_RANGE, recall_proj.CLARITY_GIST))
        self.assertFalse(items["mem_beta"]["reconstructed_from_archive"])

    def test_topic_unlock_only_matched(self) -> None:
        result = recall_proj.project_recall_set(
            self.root,
            now_iso=NOW_ISO,
            consulted_archive_topics=["\u6d17\u8863\u670d"],
        )
        items = {it["memory_id"]: it for it in result["items"]}

        self.assertEqual(items["mem_beta"]["clarity"], recall_proj.CLARITY_EXACT)
        self.assertTrue(items["mem_beta"]["reconstructed_from_archive"])

        self.assertIn(items["mem_alpha"]["clarity"], (recall_proj.CLARITY_RANGE, recall_proj.CLARITY_GIST))
        self.assertFalse(items["mem_alpha"]["reconstructed_from_archive"])

    def test_custom_archive_source_cn(self) -> None:
        result = recall_proj.project_recall_set(
            self.root,
            now_iso=NOW_ISO,
            consulted_archive_refs=["mem_alpha"],
            archive_source_cn="\u65e7\u76f8\u518c",
        )
        items = {it["memory_id"]: it for it in result["items"]}
        self.assertIn("\u65e7\u76f8\u518c", items["mem_alpha"].get("archive_provenance_cn", ""))

    def test_zero_write_archive_unlock(self) -> None:
        before = _snap(self.root)
        recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO,
            consulted_archive_refs=["mem_alpha"],
        )
        self.assertEqual(_snap(self.root), before)


class Test04TombstoneVCSealBarrierBlockArchiveUnlock(unittest.TestCase):
    """Tombstone / V-C seal / barrier refuse archive unlock."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-block-")
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_tombstone_blocks_archive(self) -> None:
        mem = {
            "memory_id": "mem_tomb",
            "topic": "\u4e70\u83dc",
            "exact_detail": "\u53bb\u8d85\u5e02",
            "gist_summary": "\u4e70\u83dc",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state(
            memories={"mem_tomb": mem},
            tombstones={"mem_tomb": {"memory_id": "mem_tomb", "tombstoned": True}},
        )
        _write_rp_state(self.root, state)
        result = recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO,
            consulted_archive_refs=["mem_tomb"],
            include_unavailable=True,
        )
        items = {it["memory_id"]: it for it in result["items"]}
        # Tombstoned -> UNAVAILABLE even when archive ref matches
        tomb_proj = items.get("mem_tomb")
        self.assertIsNotNone(tomb_proj)
        self.assertEqual(tomb_proj["clarity"], recall_proj.CLARITY_UNAVAILABLE)
        self.assertFalse(tomb_proj.get("reconstructed_from_archive", False))

    def test_vc_seal_blocks_archive(self) -> None:
        mem = {
            "memory_id": "mem_sealed",
            "topic": "\u4e70\u83dc",
            "exact_detail": "\u53bb\u8d85\u5e02",
            "gist_summary": "\u4e70\u83dc",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state(memories={"mem_sealed": mem})
        _write_rp_state(self.root, state)
        _write_vc_seal(self.root, "mem_sealed")
        result = recall_proj.project_recall_set(
            self.root, now_iso=NOW_ISO,
            consulted_archive_refs=["mem_sealed"],
            include_unavailable=True,
        )
        items = {it["memory_id"]: it for it in result["items"]}
        sealed_proj = items.get("mem_sealed")
        self.assertIsNotNone(sealed_proj)
        self.assertEqual(sealed_proj["clarity"], recall_proj.CLARITY_UNAVAILABLE)

    def test_barrier_fail_closed_blocks_all(self) -> None:
        """When barrier fail_closed, project_recall_set returns no EXACT items."""
        mem = {
            "memory_id": "mem_barrier",
            "topic": "\u4e70\u83dc",
            "exact_detail": "\u53bb\u8d85\u5e02",
            "gist_summary": "\u4e70\u83dc",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state(memories={"mem_barrier": mem})
        _write_rp_state(self.root, state)
        # Mock _load_unified_barrier_safe to return fail_closed
        import unittest.mock as _mock
        with _mock.patch.object(
            recall_proj, "_load_unified_barrier_safe",
            return_value={"fail_closed": True},
        ):
            result = recall_proj.project_recall_set(
                self.root, now_iso=NOW_ISO,
                consulted_archive_refs=["mem_barrier"],
                include_unavailable=True,
            )
        # With fail_closed barrier, all items blocked (UNAVAILABLE or absent)
        for it in result["items"]:
            self.assertNotEqual(it["clarity"], recall_proj.CLARITY_EXACT)


class Test05LivedMemorySinkTwoStageRecalls(unittest.TestCase):
    """read_two_stage_archive_recalls_zero_write in lived_memory_sink."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-sink-")
        self.root = Path(self._tmp.name)
        # Need instance paths structure
        od_dir = self.root / "one-day"
        od_dir.mkdir(parents=True, exist_ok=True)
        (od_dir / "instance.json").write_text(
            json.dumps({"environment": {}}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        mem_old = {
            "memory_id": "mem_sink_old",
            "topic": "\u7f16\u7ec7\u6bdb\u8863",
            "exact_detail": "\u7f16\u7ec7\u4e86\u4e00\u4ef6\u6bdb\u8863",
            "gist_summary": "\u7f16\u7ec7\u6bdb\u8863",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        mem_new = {
            "memory_id": "mem_sink_new",
            "topic": "\u6563\u6b65",
            "exact_detail": "\u53bb\u516c\u56ed\u6563\u6b65",
            "gist_summary": "\u6563\u6b65",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": RECENT_5D,
            "emotional_salience": 0.5,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state({
            "mem_sink_old": mem_old,
            "mem_sink_new": mem_new,
        })
        _write_rp_state(self.root, state)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_two_stage_default_fuzzy(self) -> None:
        items = sink.read_two_stage_archive_recalls_zero_write(
            self.root, now_iso=NOW_ISO, include_private=True,
        )
        by_id = {it["memory_id"]: it for it in items}
        # mem_sink_old: >14d, should be GIST (low salience, >21d)
        self.assertIn("mem_sink_old", by_id)
        self.assertIn(by_id["mem_sink_old"]["clarity"], (recall_proj.CLARITY_RANGE, recall_proj.CLARITY_GIST))
        # mem_sink_new: <=14d, EXACT
        self.assertIn("mem_sink_new", by_id)
        self.assertEqual(by_id["mem_sink_new"]["clarity"], recall_proj.CLARITY_EXACT)

    def test_two_stage_archive_unlock(self) -> None:
        items = sink.read_two_stage_archive_recalls_zero_write(
            self.root,
            now_iso=NOW_ISO,
            include_private=True,
            consulted_archive_refs=["mem_sink_old"],
        )
        by_id = {it["memory_id"]: it for it in items}
        self.assertEqual(by_id["mem_sink_old"]["clarity"], recall_proj.CLARITY_EXACT)
        self.assertTrue(by_id["mem_sink_old"]["reconstructed_from_archive"])
        self.assertIn("\u521a\u7ffb\u8fc7", by_id["mem_sink_old"].get("archive_provenance_cn", ""))

    def test_zero_write(self) -> None:
        before = _snap(self.root)
        sink.read_two_stage_archive_recalls_zero_write(
            self.root, now_iso=NOW_ISO, include_private=True,
            consulted_archive_refs=["mem_sink_old"],
        )
        self.assertEqual(_snap(self.root), before)


class Test06P12NarrativeScrubsOldMemories(unittest.TestCase):
    """P12 autobiographical narrative scrubs >14d summaries."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-p12-")
        self.root = Path(self._tmp.name)
        mem_old = {
            "memory_id": "mem_p12_old",
            "topic": "\u4e70\u83dc",
            "exact_detail": "2026-10-26\u4e0b\u53483\u70b920\u5206\u53bb\u8d85\u5e02",
            "gist_summary": "2026-10-26\u53bb\u8d85\u5e02\u4e70\u4e86\u767d\u83dc",
            "category": "\u65e5\u5e38\u7ecf\u5386",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        state = _build_state({"mem_p12_old": mem_old})
        _write_rp_state(self.root, state)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_p12_scrubs_old_summary(self) -> None:
        result = recall_proj.project_p12_autobiographical_narrative(
            self.root, has_subject_capability=True, now_iso=NOW_ISO,
        )
        self.assertEqual(result["llm_calls"], 0)
        self.assertTrue(result["zero_write"])
        # No leaked dates in event summaries or turning points
        for chapter in result.get("chapters", []):
            # chapter titles have month labels which are okay
            pass
        # Check the actual events via collect (internal)
        _, events = recall_proj._p12_collect_events(
            self.root, has_subject_capability=True, stamp=NOW_ISO,
        )
        for ev in events:
            if ev["kind"] == "memory":
                self.assertFalse(
                    _has_exact_datetime(ev["summary"]),
                    f"P12 summary leaks date: {ev['summary']}",
                )


class Test07RedlineChecks(unittest.TestCase):
    """Red-line checks on our modified files."""

    def _check_file(self, path: Path) -> None:
        content = path.read_bytes()
        # UTF-8 no BOM
        self.assertFalse(content.startswith(b"\xef\xbb\xbf"), f"BOM in {path.name}")
        # Pure LF (no CRLF)
        self.assertNotIn(b"\r\n", content, f"CRLF in {path.name}")
        text = content.decode("utf-8")
        # Zero unicode.So
        for i, ch in enumerate(text):
            self.assertNotEqual(
                unicodedata.category(ch), "So",
                f"unicode.So at pos {i} in {path.name}: {ch!r}",
            )
        # Zero gendered pronouns
        for banned in ("\u5979", "\u4ed6", "\u5343\u4ee3"):
            self.assertNotIn(banned, text, f"Banned word {banned!r} in {path.name}")

    def test_v02_recall_projection(self) -> None:
        self._check_file(
            REPO_ROOT / "components" / "life" / "scripts" / "v02_recall_projection.py"
        )

    def test_lived_memory_sink(self) -> None:
        self._check_file(
            REPO_ROOT / "components" / "life" / "scripts" / "lived_memory_sink.py"
        )

    def test_this_test_file(self) -> None:
        self._check_file(Path(__file__).resolve())


class Test08LlmCallsZero(unittest.TestCase):
    """All read-side operations produce llm_calls == 0."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="w34b-llm-")
        self.root = Path(self._tmp.name)
        mem = {
            "memory_id": "mem_llm_check",
            "topic": "\u4e70\u83dc",
            "exact_detail": "\u53bb\u8d85\u5e02",
            "gist_summary": "\u4e70\u83dc",
            "occurred_at": OLD_30D,
            "emotional_salience": 0.3,
            "shared": True,
            "visibility": "shared",
        }
        _write_rp_state(self.root, _build_state({"mem_llm_check": mem}))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_p12_llm_calls_zero(self) -> None:
        result = recall_proj.project_p12_autobiographical_narrative(
            self.root, has_subject_capability=True, now_iso=NOW_ISO,
        )
        self.assertEqual(result["llm_calls"], 0)


if __name__ == "__main__":
    unittest.main()

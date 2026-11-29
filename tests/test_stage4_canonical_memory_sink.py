#!/usr/bin/env python3
"""Stage 4 Worker 1 verification: Canonical Lived-Memory Sink & 6-Engine Hooks.

Verifies Blueprint §4.2A with zero LLM calls (``llm_calls == 0``):
1. Real ``nyairo_day._ensure_instance`` root with initialized M0 ``evidence.db``,
   M1 ``episode.db``, S07 affect store, ``v02_recall_projection``, and
   ``v02/canonical_life.sqlite3`` receives coordinated single-call settlement.
2. Strict idempotency across all four stores on repeated calls with the same
   ``episode_key`` (including when ``now_iso`` advances).
3. Pre-write Unified Forget Barrier blocks forbidden ``episode_key``,
   ``memory_id``, and ``source_refs`` with ``FORGET_BARRIER_BLOCKED`` and
   ZERO disk writes across all four stores.
4. Pre-write Active Representation Lease (``scope="episodic_memory"``) blocks
   revoked and expired leases with ``REPRESENTATION_LEASE_BLOCKED`` and ZERO
   disk writes, while allowing active/no-lease writes.
5. Standalone uninitialized root never creates stray ``*.db`` or ``*.sqlite3``
   files, and respects the S07 salience threshold.
6. All 6 upstream engines (``v05_living_town_engine``, ``v05_home_craft_engine``,
   ``v05_dreams_desires_foreshadow``, ``v04_neighborhood_living``,
   ``v03_economy_illness_bridge``, ``v02_v03_daily_loop_bridge``) emit
   canonical lived episodes idempotently while keeping private dreams/intimate
   desires private (``shared=False``) and suppressing idle no-ops.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (
    str(REPO_ROOT),
    str(REPO_ROOT / "scripts"),
    str(REPO_ROOT / "components" / "life" / "scripts"),
    str(REPO_ROOT / "components" / "world" / "scripts"),
    str(REPO_ROOT / "components" / "native"),
    str(REPO_ROOT / "components" / "native" / "src"),
):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import instance_paths  # noqa: E402
import lived_memory_sink as sink  # noqa: E402
import s07_affect_owner as s07  # noqa: E402
import v02_crash_and_partial_reconciler as reconciler  # noqa: E402
import v02_recall_projection as recall_proj  # noqa: E402
import v02_representation_lease_forget as rlf  # noqa: E402
import v02_v03_daily_loop_bridge as daily_bridge  # noqa: E402
import v03_economy_illness_bridge as v03_eco  # noqa: E402
import v04_neighborhood_living as v04_nb  # noqa: E402
import v05_dreams_desires_foreshadow as v05_spark  # noqa: E402
import v05_home_craft_engine as v05_craft  # noqa: E402
import v05_living_town_engine as v05_town  # noqa: E402

IS_POSIX = os.name == "posix"


def _init_real_nyairo_root(base_dir: Path, name: str = "i") -> tuple[Path, instance_paths.InstancePaths, Path]:
    """Initialize a real managed instance via ``nyairo_day._ensure_instance`` + M1 episode.db."""
    import nyairo_day  # noqa: E402
    from app.m1 import EpisodeStore  # noqa: E402

    inst_root = (base_dir / name).resolve()
    auth_db = (base_dir / f"{name}-auth" / "authority.db").resolve()
    report = nyairo_day._ensure_instance(inst_root, authority=auth_db)
    assert report["ok"] is True, report
    paths = instance_paths.resolve_instance_paths(inst_root)
    assert paths.memory_evidence_db.is_file()

    # Initialize sibling M1 episode.db and v02/canonical_life.sqlite3
    episode_db = paths.memory_evidence_db.parent / "episode.db"
    EpisodeStore(episode_db)
    assert episode_db.is_file()

    init_canon = reconciler.record_live_cycle_settlement(
        inst_root,
        cycle_id="init_seed_0",
        action_kind="INIT_SEED",
        outcome_status="SETTLED",
        target_ref="init:seed",
        summary="initial ledger seed",
        now_iso="2026-11-20T08:00:00+08:00",
    )
    assert init_canon["ok"] is True
    assert reconciler.canonical_ledger_path(inst_root).is_file()
    return inst_root, paths, episode_db


def _sqlite_count(db_path: Path, table: str, where: str = "", params: tuple[Any, ...] = ()) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        sql = f"SELECT COUNT(*) FROM {table}"
        if where:
            sql += f" WHERE {where}"
        return int(conn.execute(sql, params).fetchone()[0])
    finally:
        conn.close()


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _store_snapshot_counts(inst_root: Path, paths: instance_paths.InstancePaths, episode_db: Path) -> dict[str, int]:
    s07_path = s07.affect_store_path(inst_root / "life")
    s07_cnt = len(_read_json(s07_path).get("records") or []) if s07_path.is_file() else 0
    rp_path = inst_root / "memory" / "v02_recall_projection_state.json"
    rp_cnt = len(_read_json(rp_path).get("memories") or {}) if rp_path.is_file() else 0
    canon_db = reconciler.canonical_ledger_path(inst_root)
    return {
        "m0_events": _sqlite_count(paths.memory_evidence_db, "evidence_events"),
        "m1_processed": _sqlite_count(episode_db, "processed_evidence"),
        "m1_episodes": _sqlite_count(episode_db, "episodes"),
        "s07_records": s07_cnt,
        "v02_memories": rp_cnt,
        "v02_canonical": _sqlite_count(canon_db, "live_cycle_settlements") if canon_db.is_file() else 0,
        "v02_journal": _sqlite_count(canon_db, "event_journal") if canon_db.is_file() else 0,
    }


def _find_dream_hit_seed() -> str:
    for idx in range(200):
        cand = f"stage4-dream-seed-{idx}"
        digest = hashlib.sha256(cand.encode("utf-8")).digest()
        if (int.from_bytes(digest[:4], "big") % 10000) < v05_spark.DREAM_CHANCE_BPS:
            return cand
    raise AssertionError("Failed to find deterministic dream hit seed")


class TestStage4CanonicalMemorySink(unittest.TestCase):
    def setUp(self) -> None:
        self.short_tmp = Path(tempfile.mkdtemp(prefix="s4_", dir="/tmp" if IS_POSIX else None))

    def tearDown(self) -> None:
        shutil.rmtree(self.short_tmp, ignore_errors=True)

    @unittest.skipIf(not IS_POSIX, "Native M0/M1 POSIX memory stores require Linux/WSL")
    def test_01_four_store_settlement_and_strict_idempotency(self) -> None:
        inst_root, paths, episode_db = _init_real_nyairo_root(self.short_tmp, "a")
        before = _store_snapshot_counts(inst_root, paths, episode_db)

        ev = sink.LivedEpisodeEvent(
            episode_key="v05_town:enc_lin_20261120",
            domain="v05_town",
            topic="雨夜面包铺邻里照面",
            exact_detail="傍晚下着细雨路过面包铺，林阿姨递来还带着余温的半价盐卷纸袋。",
            gist_summary="雨夜去面包铺碰到林阿姨，领了一袋温热的余粮面包。",
            occurred_at="2026-11-20T19:20:00+08:00",
            emotional_salience=0.62,
            affect_kind="mood_shift",
            affect_intensity=48,
            shared=True,
            source_refs=(("encounter_id", "enc_lin_20261120"), ("regular_id", "auntie_lin")),
        )

        first = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            ev,
            now_iso="2026-11-20T19:21:00+08:00",
        )
        self.assertIs(first["ok"], True)
        self.assertIs(first["recorded"], True)
        self.assertIs(first["deduped"], False)
        self.assertIs(first["blocked"], False)
        self.assertEqual(first["llm_calls"], 0)
        expected_mid = f"mem_{hashlib.sha256(ev.episode_key.encode('utf-8')).hexdigest()[:12]}"
        self.assertEqual(first["memory_id"], expected_mid)

        self.assertIs(first["stores"]["evidence_db"]["recorded"], True)
        self.assertIs(first["stores"]["m1_episode"]["recorded"], True)
        self.assertEqual(first["stores"]["m1_episode"]["inserted"], 1)
        self.assertIs(first["stores"]["s07_affect"]["recorded"], True)
        self.assertIs(first["stores"]["v02_recall"]["recorded"], True)
        self.assertIs(first["stores"]["v02_canonical"]["recorded"], True)

        after_first = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_first["m0_events"], before["m0_events"] + 1)
        self.assertEqual(after_first["m1_processed"], before["m1_processed"] + 1)
        self.assertGreaterEqual(after_first["m1_episodes"], before["m1_episodes"] + 1)
        self.assertEqual(after_first["s07_records"], before["s07_records"] + 1)
        self.assertEqual(after_first["v02_memories"], before["v02_memories"] + 1)
        self.assertEqual(after_first["v02_canonical"], before["v02_canonical"] + 1)
        self.assertEqual(after_first["v02_journal"], before["v02_journal"] + 1)

        from components.native.memory_runtime_v1.life_experience_port import LifeExperiencePort

        port = LifeExperiencePort(
            paths.memory_evidence_db,
            controls_db=paths.memory_controls_db,
            authority_db=paths.memory_authority_db,
            authority_min_seq=0,
        )
        recent = port.recent(limit=5)
        self.assertTrue(any(r.source_ref == ev.episode_key for r in recent))

        rp_doc = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        rec = rp_doc["memories"][expected_mid]
        self.assertEqual(rec["exact_detail"], ev.exact_detail)
        self.assertEqual(rec["gist_summary"], ev.gist_summary)
        self.assertIs(rec["shared"], True)
        self.assertAlmostEqual(float(rec["emotional_salience"]), 0.62, places=6)

        canon_db = reconciler.canonical_ledger_path(inst_root)
        self.assertFalse(Path(f"{canon_db}-wal").exists())
        self.assertFalse(Path(f"{canon_db}-shm").exists())

        second = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            ev,
            now_iso="2026-11-20T19:35:00+08:00",
        )
        self.assertIs(second["ok"], True)
        self.assertIs(second["recorded"], False)
        self.assertIs(second["deduped"], True)
        self.assertEqual(second["llm_calls"], 0)
        self.assertIs(second["stores"]["evidence_db"]["deduped"], True)
        self.assertIs(second["stores"]["m1_episode"]["deduped"], True)
        self.assertIs(second["stores"]["s07_affect"]["deduped"], True)
        self.assertIs(second["stores"]["v02_recall"]["deduped"], True)
        self.assertIs(second["stores"]["v02_canonical"]["deduped"], True)

        after_second = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_second, after_first)

    @unittest.skipIf(not IS_POSIX, "Native M0/M1 POSIX memory stores require Linux/WSL")
    def test_02_forget_barrier_blocks_episode_key_and_source_refs_zero_write(self) -> None:
        inst_root, paths, episode_db = _init_real_nyairo_root(self.short_tmp, "f")

        blocked_key = "v05_town:enc_forgotten_01"
        blocked_mid = sink.compute_episode_memory_id(blocked_key)
        rp_path = inst_root / "memory" / "v02_recall_projection_state.json"
        rp_path.parent.mkdir(parents=True, exist_ok=True)
        rp_path.write_text(
            json.dumps(
                {
                    "schema_version": "v02.recall_projection.v1",
                    "memories": {},
                    "tombstones": {blocked_mid: {"reason": "user_forget", "at": "2026-11-20T10:00:00+08:00"}},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        before_a = _store_snapshot_counts(inst_root, paths, episode_db)
        res_a = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            sink.LivedEpisodeEvent(
                episode_key=blocked_key,
                domain="v05_town",
                topic="被遗忘的小镇偶遇",
                exact_detail="此段经历已被要求遗忘，不应落盘。",
                gist_summary="应被遗忘屏障拦截",
                occurred_at="2026-11-20T10:05:00+08:00",
            ),
            now_iso="2026-11-20T10:06:00+08:00",
        )
        self.assertIs(res_a["ok"], False)
        self.assertIs(res_a["recorded"], False)
        self.assertIs(res_a["blocked"], True)
        self.assertEqual(res_a["reason"], "FORGET_BARRIER_BLOCKED")
        self.assertEqual(res_a["stores"], {})
        self.assertEqual(res_a["llm_calls"], 0)
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_a)

        blocked_ref = "enc_secret_ref_77"
        rp_doc = _read_json(rp_path)
        rp_doc["tombstones"][blocked_ref] = {"reason": "source_forget", "at": "2026-11-20T10:10:00+08:00"}
        rp_path.write_text(json.dumps(rp_doc, ensure_ascii=False), encoding="utf-8")

        before_b = _store_snapshot_counts(inst_root, paths, episode_db)
        res_b = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            sink.LivedEpisodeEvent(
                episode_key="v05_town:fresh_key_carrying_blocked_ref",
                domain="v05_town",
                topic="引用了被遗忘来源的经历",
                exact_detail="这条记录带有被封禁的 encounter_id，必须拒绝写入。",
                gist_summary="来源已被遗忘屏障封禁",
                occurred_at="2026-11-20T10:12:00+08:00",
                source_refs=(("encounter_id", blocked_ref),),
            ),
            now_iso="2026-11-20T10:12:00+08:00",
        )
        self.assertIs(res_b["ok"], False)
        self.assertIs(res_b["recorded"], False)
        self.assertIs(res_b["blocked"], True)
        self.assertEqual(res_b["reason"], "FORGET_BARRIER_BLOCKED")
        self.assertEqual(res_b["stores"], {})
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_b)

    @unittest.skipIf(not IS_POSIX, "Native M0/M1 POSIX memory stores require Linux/WSL")
    def test_03_representation_lease_blocks_revoked_and_expired_zero_write(self) -> None:
        inst_root, paths, episode_db = _init_real_nyairo_root(self.short_tmp, "l")

        rlf.upsert_or_revoke_representation_lease(
            inst_root,
            action="revoke",
            scope="episodic_memory",
            reason="暂停情景记忆表征写入",
            actor_side="partner",
            now_iso="2026-11-20T11:00:00+08:00",
        )
        before_rev = _store_snapshot_counts(inst_root, paths, episode_db)
        res_rev = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            sink.LivedEpisodeEvent(
                episode_key="v05_craft:lease_revoked_01",
                domain="v05_craft",
                topic="被吊销租约时的手作记录",
                exact_detail="租约已吊销，不得写入任何存储。",
                gist_summary="租约吊销阻断",
                occurred_at="2026-11-20T11:05:00+08:00",
            ),
            now_iso="2026-11-20T11:05:00+08:00",
        )
        self.assertIs(res_rev["ok"], False)
        self.assertIs(res_rev["recorded"], False)
        self.assertIs(res_rev["blocked"], True)
        self.assertEqual(res_rev["reason"], "REPRESENTATION_LEASE_BLOCKED")
        self.assertEqual(res_rev["lease_reason"], "REPRESENTATION_LEASE_REVOKED")
        self.assertEqual(res_rev["stores"], {})
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_rev)

        rlf.upsert_or_revoke_representation_lease(
            inst_root,
            action="issue",
            scope="episodic_memory",
            ttl_minutes=15,
            reason="15分钟临时租约",
            actor_side="subject",
            now_iso="2026-11-20T12:00:00+08:00",
        )
        before_exp = _store_snapshot_counts(inst_root, paths, episode_db)
        res_exp = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            sink.LivedEpisodeEvent(
                episode_key="v05_craft:lease_expired_01",
                domain="v05_craft",
                topic="租约过期后的手作记录",
                exact_detail="租约已过期，不得写入任何存储。",
                gist_summary="租约过期阻断",
                occurred_at="2026-11-20T12:30:00+08:00",
            ),
            now_iso="2026-11-20T12:30:00+08:00",
        )
        self.assertIs(res_exp["ok"], False)
        self.assertIs(res_exp["blocked"], True)
        self.assertEqual(res_exp["reason"], "REPRESENTATION_LEASE_BLOCKED")
        self.assertEqual(res_exp["lease_reason"], "REPRESENTATION_LEASE_EXPIRED")
        self.assertEqual(res_exp["stores"], {})
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_exp)

        res_ok = sink.record_lived_episode_to_canonical_memory(
            inst_root,
            sink.LivedEpisodeEvent(
                episode_key="v05_craft:lease_active_01",
                domain="v05_craft",
                topic="租约有效期的明信片制作",
                exact_detail="在有效租约窗口内印好了一张秋日明信片。",
                gist_summary="做好了一张秋日明信片",
                occurred_at="2026-11-20T12:05:00+08:00",
            ),
            now_iso="2026-11-20T12:05:00+08:00",
        )
        self.assertIs(res_ok["ok"], True)
        self.assertIs(res_ok["recorded"], True)
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db)["m0_events"], before_exp["m0_events"] + 1)

    def test_04_standalone_uninitialized_root_never_creates_stray_sqlite(self) -> None:
        bare_root = self.short_tmp / "bare_standalone"
        bare_root.mkdir(parents=True, exist_ok=True)

        res_low = sink.record_lived_episode_to_canonical_memory(
            bare_root,
            sink.LivedEpisodeEvent(
                episode_key="daily_round:bare_low_01",
                domain="daily_round",
                topic="随手整理桌面",
                exact_detail="把桌角的铅笔盒摆齐了一点。",
                gist_summary="顺手理了理桌角",
                occurred_at="2026-11-20T09:00:00+08:00",
                emotional_salience=0.25,
                affect_kind=None,
            ),
            now_iso="2026-11-20T09:00:00+08:00",
        )
        self.assertIs(res_low["ok"], True)
        self.assertIs(res_low["recorded"], True)
        self.assertIs(res_low["stores"]["evidence_db"]["skipped"], True)
        self.assertIs(res_low["stores"]["m1_episode"]["skipped"], True)
        self.assertIs(res_low["stores"]["v02_canonical"]["skipped"], True)
        self.assertIs(res_low["stores"]["s07_affect"]["skipped"], True)
        self.assertIs(res_low["stores"]["v02_recall"]["recorded"], True)

        self.assertEqual(list(bare_root.rglob("*.db")), [])
        self.assertEqual(list(bare_root.rglob("*.sqlite3")), [])

        res_hi = sink.record_lived_episode_to_canonical_memory(
            bare_root,
            sink.LivedEpisodeEvent(
                episode_key="daily_round:bare_hi_02",
                domain="daily_round",
                topic="傍晚窗边看雨",
                exact_detail="听着檐下雨声泡了一杯热麦茶。",
                gist_summary="雨天在窗边喝了杯热麦茶",
                occurred_at="2026-11-20T18:00:00+08:00",
                emotional_salience=0.55,
                affect_kind="affect_pulse",
                affect_intensity=42,
            ),
            now_iso="2026-11-20T18:00:00+08:00",
        )
        self.assertIs(res_hi["ok"], True)
        self.assertIs(res_hi["stores"]["s07_affect"]["recorded"], True)
        self.assertIs(res_hi["stores"]["v02_recall"]["recorded"], True)
        self.assertEqual(list(bare_root.rglob("*.db")), [])
        self.assertEqual(list(bare_root.rglob("*.sqlite3")), [])

    @unittest.skipIf(not IS_POSIX, "Native M0/M1 POSIX memory stores require Linux/WSL")
    def test_05_all_six_upstream_engines_emit_canonical_memories_idempotently(self) -> None:
        inst_root, paths, episode_db = _init_real_nyairo_root(self.short_tmp, "e")

        before_read_town = _store_snapshot_counts(inst_root, paths, episode_db)
        snap_town = v05_town.read_living_town_snapshot(inst_root, now_iso="2026-11-20T14:00:00+08:00")
        self.assertIs(snap_town["zero_write"], True)
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_read_town)

        fav_res = v05_town.log_neighbor_favor(
            inst_root,
            regular_id="auntie_lin",
            favor_kind="return_umbrella",
            note_cn="顺手把借来的晴雨伞送回面包铺",
            now_iso="2026-11-20T14:10:00+08:00",
        )
        self.assertIs(fav_res["ok"], True)
        self.assertIs(fav_res["memory_sink"]["ok"], True)
        self.assertIs(fav_res["memory_sink"]["recorded"], True)
        town_key = fav_res["memory_sink"]["episode_key"]
        self.assertTrue(town_key.startswith("v05_town:favor:"))

        notice_res = v05_town.post_bulletin_followup(
            inst_root,
            notice_id="notice_cat_bell",
            title_cn="巷口橘猫的小铜铃",
            followup_cn="今早看见小橘猫脖子上的铜铃亮闪闪的",
            now_iso="2026-11-20T14:20:00+08:00",
        )
        self.assertIs(notice_res["memory_sink"]["recorded"], True)

        spec_res = v05_town.advance_town_pulse(
            inst_root,
            elapsed_hours=1.0,
            weather_override="snow",
            now_iso="2026-11-20T21:00:00+08:00",
        )
        self.assertEqual(spec_res["rare_spectacle"]["spectacle_id"], "first_snow_hush")
        self.assertEqual(len(spec_res["memory_sinks"]), 1)
        self.assertIs(spec_res["memory_sinks"][0]["recorded"], True)
        self.assertEqual(
            spec_res["memory_sinks"][0]["episode_key"],
            "v05_town:spectacle:spectacle_first_snow_hush_2026-11-20",
        )
        spec_dup = v05_town.advance_town_pulse(
            inst_root,
            elapsed_hours=1.0,
            weather_override="snow",
            now_iso="2026-11-20T21:30:00+08:00",
        )
        self.assertIs(spec_dup["memory_sinks"][0]["deduped"], True)

        before_read_craft = _store_snapshot_counts(inst_root, paths, episode_db)
        snap_craft = v05_craft.read_home_craft_snapshot(inst_root, now_iso="2026-11-20T14:30:00+08:00")
        self.assertIs(snap_craft["zero_write"], True)
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), before_read_craft)

        pc_res = v05_craft.mint_parallel_postcard(
            inst_root,
            greeting_cn="秋风拂过檐角，寄你一张慢手绘明信片",
            author_side="subject",
            now_iso="2026-11-20T14:35:00+08:00",
        )
        self.assertIs(pc_res["ok"], True)
        self.assertIs(pc_res["memory_sink"]["recorded"], True)
        self.assertTrue(pc_res["memory_sink"]["episode_key"].startswith("v05_craft:postcard_mint:"))

        pack_res = v05_craft.pack_moving_carton(
            inst_root,
            origin_town_cn="海风旧镇",
            items=[{"label_cn": "黄铜书签", "keepsake_note_cn": "旧书店挑的"}],
            author_side="subject",
            now_iso="2026-11-20T14:40:00+08:00",
        )
        cid = pack_res["carton"]["carton_id"]
        iid = pack_res["carton"]["items"][0]["item_id"]
        unpack_res = v05_craft.unpack_carton_item(
            inst_root,
            carton_id=cid,
            item_id=iid,
            target_zone="desk",
            settle_note_cn="摆在书桌台灯边",
            author_side="subject",
            now_iso="2026-11-20T14:45:00+08:00",
        )
        self.assertIs(unpack_res["memory_sink"]["recorded"], True)
        self.assertEqual(unpack_res["memory_sink"]["episode_key"], f"v05_craft:unpack:{cid}:{iid}")

        hit_seed = _find_dream_hit_seed()
        drm_res = v05_spark.settle_morning_dream_pulse(
            inst_root,
            recent_echoes=["街角旧书店", "雨天檐下"],
            force_roll_seed=hit_seed,
            now_iso="2026-11-20T08:15:00+08:00",
            actor_side="subject",
        )
        self.assertIs(drm_res["dream_occurred"], True)
        self.assertEqual(drm_res.get("retention_scope"), "turn_only")
        drm_kept = v05_spark.keep_or_share_dream(
            inst_root,
            kept_in_notebook=True,
            now_iso="2026-11-20T08:16:00+08:00",
            actor_side="subject",
        )
        self.assertIs(drm_kept["memory_sink"]["recorded"], True)
        drm_mid = drm_kept["memory_sink"]["memory_id"]
        rp_doc = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        self.assertIs(rp_doc["memories"][drm_mid]["shared"], False)
        self.assertEqual(rp_doc["memories"][drm_mid]["visibility"], "private")

        intimate_rec = v05_spark.record_subject_desire(
            inst_root,
            layer="micro_craving",
            text="想安安静静靠近抱一会儿",
            category="intimate_warmth",
            shared=True,
            now_iso="2026-11-20T15:00:00+08:00",
            actor_side="subject",
        )
        intimate_id = intimate_rec["desire"]["desire_id"]
        intimate_ful = v05_spark.resolve_subject_desire(
            inst_root,
            desire_id=intimate_id,
            status="fulfilled",
            resolution_note="靠着暖和了一会儿",
            now_iso="2026-11-20T15:10:00+08:00",
            actor_side="subject",
        )
        self.assertIs(intimate_ful["memory_sink"]["recorded"], True)
        intimate_mid = intimate_ful["memory_sink"]["memory_id"]
        rp_doc = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        self.assertIs(rp_doc["memories"][intimate_mid]["shared"], False)
        self.assertEqual(rp_doc["memories"][intimate_mid]["visibility"], "private")

        shared_rec = v05_spark.record_subject_desire(
            inst_root,
            layer="micro_craving",
            text="想试着折一只牛皮纸小书签",
            category="craft_ambition",
            shared=True,
            now_iso="2026-11-20T15:15:00+08:00",
            actor_side="subject",
        )
        shared_id = shared_rec["desire"]["desire_id"]
        shared_ful = v05_spark.resolve_subject_desire(
            inst_root,
            desire_id=shared_id,
            status="fulfilled",
            resolution_note="折好夹进正在读的书里了",
            now_iso="2026-11-20T15:20:00+08:00",
            actor_side="subject",
        )
        self.assertIs(shared_ful["memory_sink"]["recorded"], True)
        shared_mid = shared_ful["memory_sink"]["memory_id"]
        rp_doc = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        self.assertIs(rp_doc["memories"][shared_mid]["shared"], True)

        cnt_before_dup_desire = _store_snapshot_counts(inst_root, paths, episode_db)
        shared_ful_dup = v05_spark.resolve_subject_desire(
            inst_root,
            desire_id=shared_id,
            status="fulfilled",
            resolution_note="折好夹进正在读的书里了",
            now_iso="2026-11-20T15:25:00+08:00",
            actor_side="subject",
        )
        self.assertIs(shared_ful_dup["memory_sink"]["deduped"], True)
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), cnt_before_dup_desire)

        v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {"action": "set_local_weather", "weather": "rain", "operation_key": "v04_w_rain"},
            actor_side="subject",
            now_iso="2026-11-20T16:00:00+08:00",
        )
        before_v04 = _store_snapshot_counts(inst_root, paths, episode_db)
        st1, _, _ = v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {
                "action": "start_journey",
                "target_place": "bookstore",
                "operation_key": "v04_rain_walk_01",
            },
            actor_side="subject",
            now_iso="2026-11-20T16:05:00+08:00",
        )
        self.assertEqual(st1, "applied")
        after_v04_walk = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_v04_walk["m0_events"], before_v04["m0_events"] + 1)
        self.assertEqual(after_v04_walk["v02_memories"], before_v04["v02_memories"] + 1)

        st1_dup, _, _ = v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {
                "action": "start_journey",
                "target_place": "bookstore",
                "operation_key": "v04_rain_walk_01",
            },
            actor_side="subject",
            now_iso="2026-11-20T16:06:00+08:00",
        )
        self.assertEqual(st1_dup, "already_applied")
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), after_v04_walk)

        st_cafe, _, _ = v04_nb.apply_v04_neighborhood_command(
            inst_root,
            {
                "action": "interact_cafe_resident",
                "operation": "leave_cafe_coaster_note",
                "coaster_note": "今天雨里的烘焙香很暖",
                "operation_key": "v04_cafe_note_01",
            },
            actor_side="subject",
            now_iso="2026-11-20T16:15:00+08:00",
        )
        self.assertEqual(st_cafe, "applied")
        self.assertEqual(
            _store_snapshot_counts(inst_root, paths, episode_db)["m0_events"],
            after_v04_walk["m0_events"] + 1,
        )

        before_v03 = _store_snapshot_counts(inst_root, paths, episode_db)
        v03_eco.record_strain_or_rest(
            inst_root,
            event_kind="caught_in_rain",
            intensity=1.2,
            unchanged_damp_clothes=True,
            operation_key="v03_rain_onset_01",
            now_iso="2026-11-20T17:00:00+08:00",
        )
        after_v03_onset = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_v03_onset["m0_events"], before_v03["m0_events"] + 1)
        self.assertEqual(after_v03_onset["v02_memories"], before_v03["v02_memories"] + 1)

        v03_eco.record_strain_or_rest(
            inst_root,
            event_kind="caught_in_rain",
            intensity=1.2,
            unchanged_damp_clothes=True,
            operation_key="v03_rain_onset_01",
            now_iso="2026-11-20T17:01:00+08:00",
        )
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db), after_v03_onset)

        v03_eco.advance_illness_recovery(
            inst_root,
            "2026-11-23T17:00:00+08:00",
            rest_mode="rest",
            operation_key="v03_recover_well_01",
        )
        after_v03_rec = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_v03_rec["m0_events"], after_v03_onset["m0_events"] + 1)

        v03_eco.complete_independent_work(
            inst_root,
            job_kind=v03_eco.INDEPENDENT_JOB_KINDS[0],
            work_ref="tx_stage4_01",
            amount_cents=1800,
            operation_key="v03_work_01",
            now_iso="2026-11-23T17:20:00+08:00",
        )
        after_v03_work = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_v03_work["m0_events"], after_v03_rec["m0_events"] + 1)

        before_daily = _store_snapshot_counts(inst_root, paths, episode_db)
        daily_bridge._best_effort_feed_v02_autonomous_producers(
            inst_root,
            round_event={
                "action_kind": "STRENUOUS_OUTING_WALK",
                "weather": "rain",
                "topic": "雨天街角散步",
                "summary_cn": "打伞在街角转了一圈，踩着湿漉漉的石板回家。",
                "source_ref": "round:rain_walk_01",
            },
            details={},
            slices_updated=["v04_neighborhood"],
            op_key="op_daily_rain_walk_01",
            action_kind="STRENUOUS_OUTING_WALK",
            settled_at="2026-11-23T18:00:00+08:00",
        )
        after_daily = _store_snapshot_counts(inst_root, paths, episode_db)
        self.assertEqual(after_daily["m0_events"], before_daily["m0_events"] + 1)
        self.assertEqual(after_daily["m1_processed"], before_daily["m1_processed"] + 1)
        daily_mid = sink.compute_episode_memory_id("daily_round:op_daily_rain_walk_01")
        rp_final = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        self.assertIn(daily_mid, rp_final["memories"])

        daily_bridge._best_effort_feed_v02_autonomous_producers(
            inst_root,
            round_event={
                "action_kind": "STRENUOUS_OUTING_WALK",
                "weather": "rain",
                "topic": "雨天街角散步",
                "summary_cn": "打伞在街角转了一圈，踩着湿漉漉的石板回家。",
                "source_ref": "round:rain_walk_01",
            },
            details={},
            slices_updated=["v04_neighborhood"],
            op_key="op_daily_rain_walk_01",
            action_kind="STRENUOUS_OUTING_WALK",
            settled_at="2026-11-23T18:00:00+08:00",
        )
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db)["m0_events"], after_daily["m0_events"])

        before_idle_m0 = _store_snapshot_counts(inst_root, paths, episode_db)["m0_events"]
        daily_bridge._best_effort_feed_v02_autonomous_producers(
            inst_root,
            round_event={"action_kind": "IDLE", "idle_noop": True},
            details={},
            slices_updated=[],
            op_key="op_daily_idle_noop_99",
            action_kind="IDLE",
            settled_at="2026-11-23T18:30:00+08:00",
        )
        self.assertEqual(_store_snapshot_counts(inst_root, paths, episode_db)["m0_events"], before_idle_m0)
        idle_mid = sink.compute_episode_memory_id("daily_round:op_daily_idle_noop_99")
        rp_after_idle = _read_json(inst_root / "memory" / "v02_recall_projection_state.json")
        self.assertNotIn(idle_mid, rp_after_idle["memories"])


if __name__ == "__main__":
    unittest.main()

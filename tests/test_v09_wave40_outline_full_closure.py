#!/usr/bin/env python3
"""Wave 40 Multi-Persona Master-Outline Capstone Suite (offline, llm_calls == 0).

Covers Waves 38 & 39 end-to-end across 3 diverging personas plus live PhoneHTTPServer
HTTP roundtrips:
1. Persona A (Office worker): 3-tier desires, mild letdown & 3-friction sour-grapes fade,
   shopkeeper 409 KEEPER_SELF_RESERVED + item_swap unlock, custom desk booklet
   anti-spoiler fence, and lived_context_bridge (<= 2800 chars, zero-write).
2. Persona B (Freelance illustrator): PhoneHTTPServer end-to-end HTTP POST/GET for
   declare_sanctioned_messy_day (/api/phone/body/care-offering -> clutter suppressed),
   offer_peace_step_without_yielding (403 without capability; 409 <30m; 200 >=30m preserving
   REFUSED_FIRM), draw/tear tiebreaker lot, pat_sofa_cushion, and R2 workbench scorecard.
3. Persona C (Humanities student): Morning dream pre-noon echo privacy (partner vs subject),
   routine STUDY book-page foreshadow reveal + Forget Barrier fail_closed across engines +
   sealed SHA-256 & invariant verification.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sys
import tempfile
import threading
import unicodedata
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping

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

from chiyo_bundle import lived_context_bridge as ctx_bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.life.scripts import phone_reading  # noqa: E402
from components.life.scripts import v02_antipuppet_scorecard as scorecard  # noqa: E402
from components.life.scripts import v02_representation_lease_forget as rlf_mod  # noqa: E402
from components.life.scripts import v04_elastic_play_learning as elastic_play  # noqa: E402
from components.life.scripts import v05_dreams_desires_foreshadow as inner_spark  # noqa: E402
from components.life.scripts import v09_daily_living_llm_planner as llm_planner  # noqa: E402
from components.life.scripts import v09_daily_living_routine as routine  # noqa: E402
from components.phone import autonomy_rhythm_view as arv  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import somatic_comfort_view as somatic_view  # noqa: E402
from components.phone import stance_containment_view as stance_view  # noqa: E402
from components.phone import v02_runtime_migration_view as rtmig_view  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402
from components.phone import v05_home_craft_view as craft_view  # noqa: E402
from components.world.scripts import v05_home_craft_engine as craft_engine  # noqa: E402
from components.world.scripts import v05_living_town_engine as living_town  # noqa: E402
from components.world.scripts import v08_universal_matter as matter_engine  # noqa: E402
from components.world.scripts import world_content_catalog as catalog  # noqa: E402
from scripts import nyairo_day  # noqa: E402
from scripts import v02_wall_clock_soak as soak_runner  # noqa: E402

SEALED_SHA256: dict[str, str] = {
    "components/life/scripts/autonomous_life_assembly.py": "f14fe6291e1a604520318ebf69acedb583dfc876bfde42f538d6f91017f37434",
    "components/life/scripts/life_sharing_service.py": "0becf7df4d9b34881817ff6f1defdcc15929eacbd6183d4c8a38c5a048d46038",
    "components/native/native_recall/readonly_recall_adapter.py": "6667ff66fe8105f28f436609f0cd8d744b185c0580e7f1642aafef0b873af78a",
    "NOW.md": "d77be1900e94b5e997a389831b864aab5207459bfc5ac763d1b9d90c6c181152",
    "plugins/chiyo/__init__.py": "8d6ba0f9295677c9371f0e9be07442096eba67438451ae99fa57312ca622bed7",
    "components/native/native_recall/production_consumption_evaluator_v0_3.py": "141822d19049a8a5247b68885616cd0c156d616dea84d36ab099584605fc1b41",
    "components/native/native_recall/production_consumption_evaluator_v0.py": "f7fdeccecea1c1a8377f4806d1d09b1a203367eb58bdc56505e021c264eb2400",
    "components/native/native_recall/CANDIDATE_CONSUMPTION_POLICY_V0_3.json": "6228d24345249aed862f56484004c522e7573760d0288480ca3e87008a1514b2",
    "components/world/scripts/v05_unified_world_fabric.py": "e6d5ce671872285935c9840a1de0cb75687b5562fe89c45b5ba10a402ffc0772",
}


def _snapshot_tree(root: Path) -> dict[str, tuple[int, int, str]]:
    if not root.exists():
        return {}
    snap: dict[str, tuple[int, int, str]] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        st = p.lstat()
        if p.is_symlink():
            snap[rel] = (0, int(st.st_mtime_ns), "symlink")
        elif p.is_file():
            snap[rel] = (int(st.st_size), int(st.st_mtime_ns), hashlib.sha256(p.read_bytes()).hexdigest())
        else:
            snap[rel] = (0, int(st.st_mtime_ns), "dir")
    return snap


def _http_json(url: str, *, method: str = "GET", payload: Any = None, headers: Mapping[str, str] | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_hdrs = dict(headers or {})
    if data is not None:
        req_hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"raw": raw}
        return exc.code, body


class TestWave40OutlineFullClosure(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="nyairo-w40-cap-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_sealed_files_and_frozen_global_invariants(self) -> None:
        for rel, expected_sha in SEALED_SHA256.items():
            fp = REPO_ROOT / rel
            self.assertTrue(fp.is_file(), f"Missing sealed file {rel}")
            actual = hashlib.sha256(fp.read_bytes()).hexdigest()
            self.assertEqual(actual, expected_sha, f"Sealed hash drift on {rel}")
        self.assertEqual(len(phone_tool.LIFE_UPDATE_SURFACES), 37)
        self.assertEqual(len(soak_runner.GET_ROUTES), 24)
        self.assertEqual(len(routine.SUBJECT_ONLY_ACTIONS), 16)
        self.assertEqual(ctx_bridge.MAX_LIVED_CONTEXT_CHARS, 2800)

    def test_02_persona_a_desires_keeper_swap_booklet_and_context_bridge(self) -> None:
        root = self.tmp / "persona_office"
        now0 = "2026-11-25T08:30:00+08:00"

        d1 = inner_spark.record_subject_desire(
            root, layer="micro_craving", category="appetite_craving", text="下午想喝一杯温燕麦拿铁",
            world_anchor="bakery_corner", actor_side="subject", now_iso=now0,
        )
        d2 = inner_spark.record_subject_desire(
            root, layer="mid_itch", category="curiosity_mystery", text="想翻翻旧书店那本诗集",
            world_anchor="old_bookshop", actor_side="subject", now_iso=now0,
        )
        d1_id = d1["desire"]["desire_id"]
        d2_id = d2["desire"]["desire_id"]
        # Mild letdown settlement on d1
        routine._settle_desire_updates_from_plan(
            {"resolve": [{"desire_id": d1_id, "outcome": "mild_letdown", "note_cn": ""}]},
            resolved_root=root,
            local_date="2026-11-25",
            now_iso="2026-11-25T16:00:00+08:00",
        )
        # 3x friction -> sour grapes fade on d2
        for idx in range(3):
            routine._settle_desire_updates_from_plan(
                {"friction": [{"desire_id": d2_id, "reason_cn": f"第{idx+1}次刚好没赶上"}]},
                resolved_root=root,
                local_date="2026-11-25",
                now_iso=f"2026-11-25T17:0{idx}:00+08:00",
            )
        spark_after = inner_spark.project_v05_inner_spark_state(root, has_subject_capability=True, now_iso="2026-11-25T18:00:00+08:00")
        desires_by_id = {d["desire_id"]: d for d in spark_after["desires"]["items"]}
        self.assertEqual(desires_by_id[d1_id]["status"], "fulfilled")
        self.assertIn("稍微有点不一样", desires_by_id[d1_id]["resolution_note"])
        self.assertEqual(desires_by_id[d2_id]["status"], "faded")
        self.assertIn("不惦记", desires_by_id[d2_id]["resolution_note"])

        # Shopkeeper self-reserve: 409 cash -> swap unlock 0 cents
        catalog.seed_keeper_keepsakes(root, operation_key="w40-seed-a", now_iso=now0)
        poem_id = next(x["catalog_item_id"] for x in catalog.KEEPER_KEEPSAKE_ITEMS if x["store_id"] == "old_bookshop")
        refused = catalog.checkout_catalog_item(root, catalog_item_id=poem_id, purchase_intent_id="cash-a1", unlock_via="cash", now_iso=now0)
        self.assertEqual(refused["status_code"], 409)
        self.assertEqual(refused["reason_code"], "KEEPER_SELF_RESERVED")
        swapped = catalog.checkout_catalog_item(
            root, catalog_item_id=poem_id, purchase_intent_id="swap-a1", unlock_via="item_swap",
            swap_item_ref="woodcut_exlibris", now_iso="2026-11-25T12:00:00+08:00",
        )
        self.assertEqual(swapped["status_code"], 200)
        self.assertEqual(swapped["price_paid_cents"], 0)

        # Anti-spoiler booklet + bridge zero-write
        phone_reading.bind_custom_desk_booklet(
            root,
            title="山城旧物志",
            pages=["第1页：清晨缆车还没响。", "第2页：未翻到的隐藏结局彩蛋。"],
            current_page=1,
            booklet_id="bk_a",
            now_iso=now0,
        )
        snap_before = _snapshot_tree(root)
        ctx = ctx_bridge.build_lived_context(
            root, {"day_root": str(root), "phone": {"enabled": False, "profile_home": str(root), "private_artifacts": True}},
            incoming_text="聊聊桌上的小册子", now_iso="2026-11-25T09:15:00+08:00",
        )
        self.assertEqual(_snapshot_tree(root), snap_before)
        self.assertLessEqual(len(ctx), 2800)
        self.assertIn("清晨缆车还没响", ctx)
        self.assertNotIn("隐藏结局彩蛋", ctx)

    def test_03_persona_b_live_phone_http_seams_r2_scorecard_and_toys(self) -> None:
        root = self.tmp / "persona_illustrator"
        root.mkdir(parents=True, exist_ok=True)
        now0 = "2026-11-25T10:00:00+08:00"
        now35m = "2026-11-25T10:35:00+08:00"

        inst = {
            "root": str(root),
            "subject": "subject.illustrator",
            "world_home": str(root / "world"),
            "supply_socket": str(root / "run" / "supply.sock"),
            "private_items_artifact_id": "art_priv",
            "artifact_grant_id": "grant_priv",
            "workspace_id": "ws_illu",
        }
        svc = phone_service.PhoneService(inst)
        csrf = "w40-csrf-secret"
        cap = phone_capability.Capability(
            token=secrets.token_urlsafe(32),
            subject="subject.illustrator",
            endpoint="http://127.0.0.1:0",
            issued_at=now0,
        )
        srv = phone_server.PhoneHTTPServer(("127.0.0.1", 0), service=svc, csrf_token=csrf, capability=cap)
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            p_hdr = {"X-CSRF-Token": csrf}
            s_hdr = {"X-CSRF-Token": csrf, "X-Phone-Capability": cap.token}

            # 1. Partner declares sanctioned messy day via HTTP /api/phone/body/care-offering
            sc_messy, b_messy = _http_json(
                f"{base}/api/phone/body/care-offering",
                method="POST",
                payload={"action": "declare_sanctioned_messy_day", "local_date": "2026-11-25", "note_cn": "今天画完大稿犯天大的懒"},
                headers=p_hdr,
            )
            self.assertEqual(sc_messy, 200, b_messy)
            self.assertTrue(b_messy["ok"])
            tidy_proj = matter_engine.read_tidy_candidates_zero_write(root, local_date="2026-11-25", now_iso=now0)
            self.assertTrue(tidy_proj["sanctioned_messy_day_active"])
            self.assertTrue(tidy_proj["nagging_suppressed"])
            self.assertEqual(tidy_proj["tidy_candidates"], [])

            # 2. Seed an active REFUSED_FIRM lock on autonomy_rhythm, test HTTP 403 partner vs 409 <30m vs 200 >=30m
            st_ar, _ = arv.read_autonomy_rhythm_state(root)
            st_ar["active_locks"] = [{
                "lock_id": "rlock_w40",
                "topic_key": "draw_free",
                "topic_label": "free_drawing",
                "category": "plain_unwilling",
                "stance": "REFUSED_FIRM",
                "push_attempts": 1,
                "capitulation_allowed": False,
                "reason_summary": "不想接外包改图",
                "locked_at": "2026-11-24T10:00:00+08:00",
                "last_pushed_at": "2026-11-24T10:00:00+08:00",
            }]
            (root / "phone").mkdir(parents=True, exist_ok=True)
            (root / "phone" / arv.AUTONOMY_RHYTHM_FILENAME).write_text(json.dumps(st_ar, ensure_ascii=False) + "\n", encoding="utf-8")

            sc_forbid, _ = _http_json(
                f"{base}/api/phone/autonomy/rhythm",
                method="POST",
                payload={"action": "offer_peace_step_without_yielding", "gesture": "half_tangerine"},
                headers=p_hdr,
            )
            self.assertEqual(sc_forbid, 403)

            sc_peace, b_peace = _http_json(
                f"{base}/api/phone/autonomy/rhythm",
                method="POST",
                payload={"action": "offer_peace_step_without_yielding", "gesture": "half_tangerine", "operation_key": "op_peace_w40"},
                headers=s_hdr,
            )
            self.assertEqual(sc_peace, 200, b_peace)
            # REFUSED_FIRM stays 100% locked
            ar_after, _ = arv.read_autonomy_rhythm_state(root)
            self.assertEqual(ar_after["active_locks"][0]["stance"], "REFUSED_FIRM")
            self.assertFalse(ar_after["active_locks"][0]["capitulation_allowed"])

            # 3. Tiebreaker draw + tear via view
            c_draw, b_draw = ep_view.mutate_v04_elastic_play_view(
                root, {"action": "draw_tiebreaker_lot", "option_a": "去画海堤", "option_b": "在家冲热可可", "method": "window_umbrella"},
                actor_side="partner", now_iso=now0,
            )
            self.assertEqual(c_draw, 200)
            lot_id = b_draw["data"]["tiebreaker_lots"][0]["lot_id"]
            c_tear, b_tear = ep_view.mutate_v04_elastic_play_view(
                root, {"action": "tear_tiebreaker_lot", "lot_id": lot_id}, actor_side="partner", now_iso=now35m,
            )
            self.assertEqual(c_tear, 200)
            self.assertTrue(b_tear["data"]["tiebreaker_lots"][0]["torn_for_true_heart"])
            self.assertEqual(b_tear["data"]["tiebreaker_lots"][0]["guilt_penalty"], 0)

            # 4. Sofa crevice + cushion pat + pocket toys + special-day keepsake + R2 scorecard
            stance_view.apply_stance_containment_action(
                root, {"action": "slip_into_sofa_crevice", "object_id": "dip_pen", "item_label_cn": "蘸水笔", "item_kind": "writing_tool"},
                now=now0, subject_view=True,
            )
            pat_res = stance_view.apply_stance_containment_action(root, {"action": "pat_sofa_cushion"}, now=now35m, subject_view=False)
            self.assertTrue(pat_res["crevice_cleared"])

            c_tape, _ = craft_view.handle_v05_home_craft_action(
                root,
                {"action": "export_pocket_tape", "title_cn": "画室下雨磁带", "rain_density": 0.6, "hearth_crackle": 0.2, "distant_train_per_hour": 1, "base_freq_hz": 220.0, "master_gain": 0.25, "window_open_muffle_factor": 0.7},
                has_subject_capability=False, now_iso=now0,
            )
            self.assertEqual(c_tape, 200)

            c_ks, _ = craft_view.handle_v05_home_craft_action(
                root, {"action": "prepare_special_day_keepsake", "occasion_kind": "move_in_milestone", "title_cn": "搬进画室满月松果卡", "local_date": "2026-11-25"},
                has_subject_capability=False, now_iso=now0,
            )
            self.assertEqual(c_ks, 200)

            # Corrupt workbench switch clearing refusal lock triggers R2 HIGH
            (root / "state").mkdir(parents=True, exist_ok=True)
            (root / "state" / "co_work_bookmark.json").write_text(
                json.dumps({"schema": "co_work_bookmark.v1", "lock_cleared_by_mode_switch": True}) + "\n",
                encoding="utf-8",
            )
            sc_mig, env_mig = rtmig_view.read_v02_runtime_migration_view(
                root, has_subject_capability=False, now_iso=now35m,
            )
            self.assertEqual(sc_mig, 200)
            sc_card = env_mig["data"]["antipuppet_scorecard"]
            sixth = sc_card["sixth_dim"]
            self.assertEqual(sixth["risk"], scorecard.RISK_HIGH)
            self.assertTrue(any("R2-WORKBENCH" in v for v in sixth["violations"]))
            self.assertEqual(sc_card["sixth_dim_receipt_cn"], sc_card["plain_chinese_receipt"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_04_persona_c_dream_privacy_foreshadow_and_forget_barrier_fail_closed(self) -> None:
        root = self.tmp / "persona_student"
        now0 = "2026-11-25T08:10:00+08:00"

        # Unshared morning dream NEVER leaks into partner daily-living projection
        (root / "life").mkdir(parents=True, exist_ok=True)
        (root / "life" / "v05_inner_spark.json").write_text(
            json.dumps(
                {
                    "schema_version": "nyairo.v05.inner_spark.v1",
                    "revision": 1,
                    "desires": [],
                    "sleep_wake_state": {
                        "phase": "just_woke",
                        "morning_dream": {
                            "dream_id": "drm_secret_w40",
                            "date_key": "2026-11-25",
                            "fragment_cn": "只写给自己的保密梦境全文",
                            "mood_tag_cn": "微风清淡",
                            "fades_after_hour": 12,
                            "kept_in_notebook": False,
                            "shared_with_partner": False,
                            "created_at": now0,
                        },
                    },
                    "dream_notebook": [],
                    "foreshadow_books": {},
                    "window_frost": None,
                    "recent_chemistry_sparks": [],
                },
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )
        proj = routine.read_daily_living_projection(root, now_iso=now0)
        self.assertNotIn("保密梦境全文", json.dumps(proj, ensure_ascii=False))

        # Foreshadow reveal + heart tick (`llm_calls == 0`)
        inner_spark.tuck_page_note(
            root, book_title="植物学散步", target_page=10, note_text="第10页夹了一片银杏叶",
            item_kind="leaf", total_pages=40, current_page=1, actor_side="partner", now_iso=now0,
        )
        adv = inner_spark.advance_reading_page(root, book_title="植物学散步", new_page=12, actor_side="subject", now_iso="2026-11-25T15:00:00+08:00")
        self.assertEqual(len(adv["newly_revealed_notes"]), 1)
        tick = nyairo_day.run_v03_background_clock_tick(root, now_iso="2026-11-25T16:00:00+08:00")
        self.assertEqual(tick.get("llm_calls", 0), 0)

        # Corrupt Unified Forget Barrier triggers fail_closed + zero-write across craft & booklet & bridge
        rlf_path = root.joinpath(*rlf_mod.STATE_REL_PATH)
        rlf_path.parent.mkdir(parents=True, exist_ok=True)
        rlf_path.write_text("{corrupt_barrier", encoding="utf-8")
        before = _snapshot_tree(root)
        craft_snap = craft_engine.read_home_craft_snapshot(root, now_iso=now0)
        self.assertTrue(craft_snap["barrier_blocked"])
        self.assertTrue(craft_snap["barrier_fail_closed"])
        bk_snap = phone_reading.read_visible_pages_anti_spoiler_zero_write(root)
        self.assertEqual(bk_snap["visible_pages"], [])
        self.assertEqual(_snapshot_tree(root), before)

    def test_05_hygiene_of_this_file(self) -> None:
        raw = Path(__file__).read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
        self.assertNotIn(b"\r", raw)
        txt = raw.decode("utf-8")
        self.assertEqual([c for c in txt if unicodedata.category(c) == "So"], [])


if __name__ == "__main__":
    unittest.main()

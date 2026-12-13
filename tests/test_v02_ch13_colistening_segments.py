#!/usr/bin/env python3
"""Ch.13 §3/4/7 co-listening segments & agreement lifecycle verification.

Covers:
- Partner initiation + autonomous subject accept/decline/end (anti-impersonation)
- Established copresence reuse still requires explicit audio-bound acceptance
- Real playback segment recording, same-run extension, seek/pause non-interpolation
- Out-of-order (generation, sequence) & stale run_id & idempotency
- Media replacement / source invalidation / unshared privacy isolation
- Primary activity (own writing) never paused; zero audio-understanding/auto-reply claims
- Context bridge surfacing pending invitation and active agreement honestly
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from chiyo_bundle import lived_context_bridge, phone_tool  # noqa: E402
from components.phone import colistening_segments as col_mod  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import stance_containment_view as stance_view  # noqa: E402
from components.phone import v02_crossmodal_view as cm_view  # noqa: E402

T0 = "2026-12-07T14:00:00+08:00"
T1 = "2026-12-07T14:01:00+08:00"
T2 = "2026-12-07T14:02:00+08:00"
T3 = "2026-12-07T14:05:00+08:00"


def _note_identity(note_id: str, sha256_hex: str, created_at: str) -> str:
    return hashlib.sha256(f"{note_id}\x00{sha256_hex}\x00{created_at}".encode("utf-8")).hexdigest()


class ColisteningSegmentsTest(unittest.TestCase):
    def _seed_audio_note(
        self,
        root: Path,
        *,
        title: str = "窗边细雨声",
        duration: float = 24.0,
        shared: bool = True,
        sha_seed: str = "seed-1",
    ) -> tuple[str, str, str]:
        meta_sha = hashlib.sha256(sha_seed.encode("utf-8")).hexdigest()
        code, doc = cm_view.mutate_v02_crossmodal_view(
            root,
            {
                "action": "ingest_audio_note",
                "title_cn": title,
                "duration_seconds": duration,
                "audio_format": "wav",
                "source_kind": "local_file",
                "sha256_hex": meta_sha,
                "shared": shared,
            },
            actor_side="partner" if shared else "subject",
            now_iso=T0,
        )
        self.assertEqual(code, 200, doc)
        receipt = doc["data"]["action_receipt"]
        nid = receipt["audio_note_id"]
        ident = _note_identity(nid, receipt["sha256_hex"], receipt["created_at"])
        media_sha = hashlib.sha256(f"audio-bytes-{sha_seed}".encode("utf-8")).hexdigest()
        return nid, ident, media_sha

    def _service(self, root: Path) -> phone_service.PhoneService:
        return phone_service.PhoneService(
            {
                "root": str(root),
                "subject": "chiyo",
                "world_home": str(root),
                "supply_socket": str(root / "supply.sock"),
                "private_items_artifact_id": "art_priv",
                "artifact_grant_id": "grant_1",
                "workspace_id": "ws_1",
            }
        )

    def test_01_partner_cannot_accept_own_invite_and_unaccepted_blocks_segments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha = self._seed_audio_note(root)
            svc = self._service(root)

            prop = svc.stance_containment_action(
                payload={
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "duration_seconds": 24.0,
                },
                subject_view=False,
            )
            self.assertTrue(prop["ok"], prop)
            inv_id = prop["data"]["invitation_id"]
            self.assertEqual(
                prop["data"]["shared_desk_table"]["copresence"]["colistening"]["invitation_id"],
                inv_id,
            )

            # Partner cannot confirm on subject's behalf (even if actor="subject" spoofed)
            for bad_payload in (
                {"action": "respond_colistening", "decision": "accept", "invitation_id": inv_id},
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": inv_id},
            ):
                denied = svc.stance_containment_action(payload=bad_payload, subject_view=False)
                self.assertFalse(denied["ok"])
                self.assertEqual(denied["http_status"], 403)

            # Segment write while PENDING must fail closed
            seg_fail = svc.stance_containment_action(
                payload={
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": inv_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_1",
                    "generation": 1,
                    "sequence": 1,
                    "start_seconds": 0.0,
                    "end_seconds": 2.0,
                },
                subject_view=False,
            )
            self.assertFalse(seg_fail["ok"])
            self.assertEqual(seg_fail["reason_code"], "COLISTENING_NOT_ACTIVE")

    def test_02_generic_copresence_does_not_authorize_audio_and_existing_copresence_requires_accept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha = self._seed_audio_note(root)

            # Establish generic quiet_parallel copresence first
            stance_view.apply_stance_containment_action(
                root,
                {"action": "propose_copresence", "actor": "partner", "target_mode": "quiet_parallel", "declared_minutes": 60},
                now=T0,
                subject_view=False,
            )
            acc_cp = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_copresence", "actor": "subject", "decision": "accept"},
                now=T0,
                subject_view=True,
            )
            cp_sess = acc_cp["shared_desk_table"]["copresence"]["session_id"]
            self.assertTrue(cp_sess)

            # Generic quiet_parallel alone must NOT allow recording audio segments
            with self.assertRaises(stance_view.StanceContainmentConflictError):
                stance_view.apply_stance_containment_action(
                    root,
                    {
                        "action": "record_colistening_segment",
                        "actor": "partner",
                        "agreement_id": cp_sess,
                        "audio_note_id": nid,
                        "note_identity": ident,
                        "media_sha256": media_sha,
                        "run_id": "run_1",
                        "generation": 1,
                        "sequence": 1,
                        "start_seconds": 0.0,
                        "end_seconds": 2.0,
                    },
                    now=T1,
                    subject_view=False,
                )

            # Partner attaches invitation to existing copresence -> still PENDING until subject accepts
            prop = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "duration_seconds": 24.0,
                    "use_existing_copresence": True,
                },
                now=T1,
                subject_view=False,
            )
            self.assertEqual(prop["colistening_status"], "PENDING")
            self.assertEqual(prop["shared_desk_table"]["copresence"]["session_id"], cp_sess)
            self.assertEqual(prop["shared_desk_table"]["primary_activity"]["status"], "ACTIVE")

            # Subject accepts -> binds to existing session_id and mints unique agreement_id
            # Omitting invitation_id must fail closed
            with self.assertRaises(stance_view.StanceContainmentValidationError):
                stance_view.apply_stance_containment_action(
                    root,
                    {"action": "respond_colistening", "actor": "subject", "decision": "accept"},
                    now=T1,
                    subject_view=True,
                )
            acc_cl = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": prop["invitation_id"]},
                now=T1,
                subject_view=True,
            )
            self.assertEqual(acc_cl["colistening_status"], "ACTIVE")
            self.assertEqual(acc_cl["session_id"], cp_sess)
            self.assertTrue(acc_cl["agreement_id"].startswith("colagr-"))

    def test_03_seek_pause_non_interpolation_and_primary_activity_unpaused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha = self._seed_audio_note(root)

            # Subject has an ongoing ATOMIC writing activity
            stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "set_primary_activity",
                    "activity_id": "act-write-ch13",
                    "label": "写自己的练习草稿",
                    "status": "ACTIVE",
                    "interruptibility": "ATOMIC",
                },
                now=T0,
                subject_view=True,
            )
            prop = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "duration_seconds": 24.0,
                },
                now=T0,
                subject_view=False,
            )
            acc = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": prop["invitation_id"]},
                now=T0,
                subject_view=True,
            )
            agr_id = acc["agreement_id"]

            # Writing activity stays ACTIVE (never paused for quiet_parallel co-listening)
            self.assertEqual(acc["shared_desk_table"]["primary_activity"]["status"], "ACTIVE")
            self.assertFalse(acc["shared_desk_table"]["hijacks_primary_activity"])

            # Run 1: play 0.0 -> 2.0, then extend 0.0 -> 3.4
            r1a = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_1",
                    "generation": 1,
                    "sequence": 1,
                    "start_seconds": 0.0,
                    "end_seconds": 2.0,
                    "wall_elapsed_ms": 2100,
                },
                now=T1,
                subject_view=False,
            )
            r1b = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_1",
                    "generation": 1,
                    "sequence": 2,
                    "start_seconds": 0.0,
                    "end_seconds": 3.4,
                    "wall_elapsed_ms": 1500,
                },
                now=T1,
                subject_view=False,
            )
            self.assertEqual(len(r1b["shared_desk_table"]["colistening_segments"]), 1)
            self.assertEqual(r1b["shared_desk_table"]["colistening_segments"][0]["end_seconds"], 3.4)

            # Attempting to stretch run_1 across a seek jump (3.4 -> 18.0) is rejected
            with self.assertRaises(stance_view.StanceContainmentConflictError):
                stance_view.apply_stance_containment_action(
                    root,
                    {
                        "action": "record_colistening_segment",
                        "actor": "partner",
                        "agreement_id": agr_id,
                        "audio_note_id": nid,
                        "note_identity": ident,
                        "media_sha256": media_sha,
                        "run_id": "run_1",
                        "generation": 1,
                        "sequence": 3,
                        "start_seconds": 0.0,
                        "end_seconds": 18.0,
                        "wall_elapsed_ms": 1000,
                    },
                    now=T1,
                    subject_view=False,
                )

            # After seek to 15.0, new run_2 records 15.0 -> 17.2 as a SEPARATE segment (gap 3.4..15.0 never counted)
            r2 = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_2",
                    "generation": 1,
                    "sequence": 4,
                    "start_seconds": 15.0,
                    "end_seconds": 17.2,
                    "wall_elapsed_ms": 2300,
                },
                now=T2,
                subject_view=False,
            )
            segs = r2["shared_desk_table"]["colistening_segments"]
            self.assertEqual(len(segs), 2)
            self.assertEqual((segs[0]["start_seconds"], segs[0]["end_seconds"], segs[0]["played_seconds"]), (15.0, 17.2, 2.2))
            self.assertEqual((segs[1]["start_seconds"], segs[1]["end_seconds"], segs[1]["played_seconds"]), (0.0, 3.4, 3.4))
            for s in segs:
                self.assertEqual(s["evidence_basis"], "local_playback_with_active_copresence")
                self.assertFalse(s["audio_understanding_claimed"])
                self.assertFalse(s["auto_reply_triggered"])

            # Out-of-order / stale run_1 / lower sequence requests are ignored without mutating segments
            stale_seq = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_1",
                    "generation": 1,
                    "sequence": 3,
                    "start_seconds": 0.0,
                    "end_seconds": 4.5,
                },
                now=T2,
                subject_view=False,
            )
            self.assertTrue(stale_seq.get("ignored"))

            stale_run = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr_id,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "run_id": "run_1",
                    "generation": 1,
                    "sequence": 5,
                    "start_seconds": 0.0,
                    "end_seconds": 4.5,
                    "wall_elapsed_ms": 1500,
                },
                now=T2,
                subject_view=False,
            )
            self.assertTrue(stale_run.get("ignored"))
            self.assertEqual(stale_run.get("reason_code"), "STALE_RUN_ID")

            # Subject ends colistening -> writing activity still ACTIVE; late segment rejected
            ended = stance_view.apply_stance_containment_action(
                root,
                {"action": "end_colistening", "actor": "subject", "agreement_id": agr_id},
                now=T3,
                subject_view=True,
            )
            self.assertEqual(ended["colistening_status"], "ENDED")
            self.assertEqual(ended["shared_desk_table"]["primary_activity"]["status"], "ACTIVE")

            with self.assertRaises(stance_view.StanceContainmentConflictError):
                stance_view.apply_stance_containment_action(
                    root,
                    {
                        "action": "record_colistening_segment",
                        "actor": "partner",
                        "agreement_id": agr_id,
                        "audio_note_id": nid,
                        "note_identity": ident,
                        "media_sha256": media_sha,
                        "run_id": "run_3",
                        "generation": 1,
                        "sequence": 6,
                        "start_seconds": 17.2,
                        "end_seconds": 19.0,
                    },
                    now=T3,
                    subject_view=False,
                )

    def test_04_decline_withdraw_and_media_replacement_never_resurrect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha1 = self._seed_audio_note(root, sha_seed="v1")

            # Withdraw blocks late accept
            p1 = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha1,
                    "duration_seconds": 24.0,
                },
                now=T0,
                subject_view=False,
            )
            stance_view.apply_stance_containment_action(
                root,
                {"action": "withdraw_colistening", "actor": "partner", "invitation_id": p1["invitation_id"]},
                now=T0,
                subject_view=False,
            )
            with self.assertRaises(stance_view.StanceContainmentConflictError):
                stance_view.apply_stance_containment_action(
                    root,
                    {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": p1["invitation_id"]},
                    now=T0,
                    subject_view=True,
                )

            # Decline creates no agreement
            p2 = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha1,
                    "duration_seconds": 24.0,
                },
                now=T1,
                subject_view=False,
            )
            dec = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "decline", "invitation_id": p2["invitation_id"]},
                now=T1,
                subject_view=True,
            )
            self.assertEqual(dec["colistening_status"], "DECLINED")
            self.assertEqual(dec["shared_desk_table"]["copresence"]["mode"], "off")

            # Accept v1, record one segment, then media is replaced (v2)
            p3 = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha1,
                    "duration_seconds": 24.0,
                },
                now=T1,
                subject_view=False,
            )
            acc = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": p3["invitation_id"]},
                now=T1,
                subject_view=True,
            )
            agr1 = acc["agreement_id"]
            stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "record_colistening_segment",
                    "actor": "partner",
                    "agreement_id": agr1,
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha1,
                    "run_id": "run_v1",
                    "generation": 1,
                    "sequence": 1,
                    "start_seconds": 0.0,
                    "end_seconds": 2.0,
                },
                now=T2,
                subject_view=False,
            )
            media_sha2 = hashlib.sha256(b"audio-bytes-v2").hexdigest()
            # Segment for v2 cannot piggyback on v1 agreement
            with self.assertRaises(stance_view.StanceContainmentConflictError):
                stance_view.apply_stance_containment_action(
                    root,
                    {
                        "action": "record_colistening_segment",
                        "actor": "partner",
                        "agreement_id": agr1,
                        "audio_note_id": nid,
                        "note_identity": ident,
                        "media_sha256": media_sha2,
                        "run_id": "run_v2",
                        "generation": 2,
                        "sequence": 1,
                        "start_seconds": 0.0,
                        "end_seconds": 1.5,
                    },
                    now=T2,
                    subject_view=False,
                )

            inv = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "invalidate_colistening_source",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "reason": "media_reattached",
                },
                now=T2,
                subject_view=False,
            )
            self.assertTrue(inv["source_invalidated"])
            self.assertEqual(inv["colistening_status"], "ENDED")
            # Old history remains bound to media_sha1 untouched
            segs = inv["shared_desk_table"]["colistening_segments"]
            self.assertEqual(len(segs), 1)
            self.assertEqual(segs[0]["media_sha256"], media_sha1)

    def test_05_bounded_retention_phone_tool_and_context_bridge_honesty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha = self._seed_audio_note(root, title="夜雨风铃", duration=120.0)
            prop = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "duration_seconds": 120.0,
                },
                now=T0,
                subject_view=False,
            )

            # Lived context bridge surfaces pending invitation and available subject tool action (both projected & raw disk)
            pending_proj = stance_view.read_stance_containment(root, now=T0, subject_view=True)
            now_dt = datetime.fromisoformat(T0)
            ctx_pending = lived_context_bridge._format_desk_and_containment(
                desk_http=None,
                stance_doc=pending_proj,
                now_dt=now_dt,
                day_root=root,
            ) or ""
            self.assertIn("伴侣邀请一起听「夜雨风铃」", ctx_pending)
            self.assertIn(prop["invitation_id"], ctx_pending)
            self.assertIn("respond_colistening", ctx_pending)

            # Raw disk fallback on PENDING must NOT surface unshared audio note
            raw_pending = json.loads(stance_view.stance_containment_state_path(root).read_text(encoding="utf-8"))
            cm_path = root / "phone" / "v02_crossmodal.json"
            cm_doc = json.loads(cm_path.read_text(encoding="utf-8"))
            cm_doc["audio_notes"][0]["shared"] = False
            cm_path.write_text(json.dumps(cm_doc, ensure_ascii=False), encoding="utf-8")
            ctx_unshared = lived_context_bridge._format_desk_and_containment(
                desk_http=None,
                stance_doc=raw_pending,
                now_dt=now_dt,
                day_root=root,
                include_private=False,
            ) or ""
            self.assertNotIn("夜雨风铃", ctx_unshared)
            cm_doc["audio_notes"][0]["shared"] = True
            cm_path.write_text(json.dumps(cm_doc, ensure_ascii=False), encoding="utf-8")

            # Phone tool definition exposes respond_colistening & end_colistening
            self.assertIn("respond_colistening", phone_tool._STANCE_CAPABILITY_SUBACTIONS)
            self.assertIn("end_colistening", phone_tool._STANCE_CAPABILITY_SUBACTIONS)

            acc = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": prop["invitation_id"]},
                now=T1,
                subject_view=True,
            )
            agr_id = acc["agreement_id"]

            active_proj = stance_view.read_stance_containment(root, now=T1, subject_view=True)
            ctx_active = lived_context_bridge._format_desk_and_containment(
                desk_http=None,
                stance_doc=active_proj,
                now_dt=datetime.fromisoformat(T1),
                day_root=root,
            ) or ""
            self.assertIn("已同意共听「夜雨风铃」", ctx_active)
            self.assertIn(agr_id, ctx_active)
            self.assertIn("不代表听懂音频", ctx_active)

            # Raw disk fallback past expected_end_at + 1s must NOT still claim active co-listening
            raw_active = json.loads(stance_view.stance_containment_state_path(root).read_text(encoding="utf-8"))
            exp_iso = raw_active["desk_table_domain"]["copresence"]["expected_end_at"]
            after_exp_dt = datetime.fromisoformat(exp_iso) + timedelta(seconds=1)
            ctx_expired = lived_context_bridge._format_desk_and_containment(
                desk_http=None,
                stance_doc=raw_active,
                now_dt=after_exp_dt,
                day_root=root,
            ) or ""
            self.assertNotIn("已同意共听", ctx_expired)

            # Bounded retention: 28 distinct runs keep only the latest 24 segments
            for idx in range(1, 29):
                start = float(idx)
                stance_view.apply_stance_containment_action(
                    root,
                    {
                        "action": "record_colistening_segment",
                        "actor": "partner",
                        "agreement_id": agr_id,
                        "audio_note_id": nid,
                        "note_identity": ident,
                        "media_sha256": media_sha,
                        "run_id": f"run_{idx}",
                        "generation": 1,
                        "sequence": idx,
                        "start_seconds": start,
                        "end_seconds": start + 0.5,
                        "wall_elapsed_ms": 600,
                    },
                    now=T2,
                    subject_view=False,
                )
            read_back = stance_view.read_stance_containment(root, now=T2, subject_view=False)
            segs = read_back["shared_desk_table"]["colistening_segments"]
            self.assertEqual(len(segs), col_mod.MAX_COLISTENING_SEGMENTS)
            self.assertEqual(segs[0]["run_id"], "run_28")
            self.assertEqual(segs[-1]["run_id"], "run_5")

    def test_06_backwards_compatible_legacy_state_and_exit_copresence_closes_colistening(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, media_sha = self._seed_audio_note(root)
            legacy_state = stance_view.default_stance_containment_state()
            legacy_state["desk_table_domain"]["copresence"].pop("colistening", None)
            legacy_state["desk_table_domain"].pop("colistening_segments", None)
            stance_view.write_stance_containment_state(root, legacy_state)

            read_legacy = stance_view.read_stance_containment(root, now=T0, subject_view=False)
            self.assertEqual(read_legacy["shared_desk_table"]["copresence"]["colistening"]["status"], "NONE")
            self.assertEqual(read_legacy["shared_desk_table"]["colistening_segments"], [])

            prop = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": media_sha,
                    "duration_seconds": 24.0,
                },
                now=T0,
                subject_view=False,
            )
            acc = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": prop["invitation_id"]},
                now=T1,
                subject_view=True,
            )
            self.assertEqual(acc["colistening_status"], "ACTIVE")

            exited = stance_view.apply_stance_containment_action(
                root,
                {"action": "exit_copresence", "actor": "partner", "note": "step_away"},
                now=T2,
                subject_view=False,
            )
            self.assertEqual(exited["shared_desk_table"]["copresence"]["mode"], "off")
            self.assertEqual(exited["shared_desk_table"]["copresence"]["colistening"]["status"], "ENDED")
            self.assertFalse(exited["shared_desk_table"]["copresence"]["colistening"]["effective_active"])

    def test_07_late_invalidate_old_media_sha_does_not_kill_new_agreement_and_corrupt_crossmodal_withheld(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nid, ident, sha_old = self._seed_audio_note(root)
            sha_new = "f" * 64
            # Update crossmodal note to new media version sha_new
            cross_path = root / "phone" / "v02_crossmodal.json"
            raw_cross = json.loads(cross_path.read_text(encoding="utf-8"))
            raw_cross["audio_notes"][0]["media_sha256"] = sha_new
            cross_path.write_text(json.dumps(raw_cross, ensure_ascii=False, indent=2), encoding="utf-8")

            prop = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "propose_colistening",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": sha_new,
                    "duration_seconds": 24.0,
                },
                now=T0,
                subject_view=False,
            )
            acc = stance_view.apply_stance_containment_action(
                root,
                {"action": "respond_colistening", "actor": "subject", "decision": "accept", "invitation_id": prop["invitation_id"]},
                now=T0,
                subject_view=True,
            )
            self.assertEqual(acc["colistening_status"], "ACTIVE")

            # Late invalidation carrying old sha_old must NOT end the active agreement for sha_new
            late_inv = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "invalidate_colistening_source",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": sha_old,
                    "reason": "late_old_swap",
                },
                now=T1,
                subject_view=False,
            )
            self.assertFalse(late_inv["source_invalidated"])
            self.assertEqual(late_inv["colistening_status"], "ACTIVE")

            # Matching sha_new invalidation DOES end it
            match_inv = stance_view.apply_stance_containment_action(
                root,
                {
                    "action": "invalidate_colistening_source",
                    "actor": "partner",
                    "audio_note_id": nid,
                    "note_identity": ident,
                    "media_sha256": sha_new,
                    "reason": "current_swap",
                },
                now=T2,
                subject_view=False,
            )
            self.assertTrue(match_inv["source_invalidated"])
            self.assertEqual(match_inv["colistening_status"], "ENDED")

            # Corrupt crossmodal file must fail closed on projection (withheld, not raw pass-through)
            cross_path.write_text("{corrupt-json", encoding="utf-8")
            read_subj = stance_view.read_stance_containment(root, now=T2, subject_view=True)
            cl_subj = read_subj["shared_desk_table"]["copresence"]["colistening"]
            self.assertFalse(cl_subj["effective_active"])
            self.assertEqual(cl_subj["source_status"], "crossmodal_unreadable")
            self.assertEqual(cl_subj["crossmodal_status"], "corrupt")
            read_partner = stance_view.read_stance_containment(root, now=T2, subject_view=False)
            self.assertEqual(read_partner["shared_desk_table"]["copresence"]["colistening"]["source_status"], "crossmodal_unreadable")
            self.assertEqual(read_partner["shared_desk_table"]["colistening_segments"], [])


if __name__ == "__main__":
    unittest.main()

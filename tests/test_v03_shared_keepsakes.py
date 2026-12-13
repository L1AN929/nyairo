#!/usr/bin/env python3
"""Tests for 0.3 Ch.01 Shared Keepsakes (real gift objects, provenance, bilateral consent, invalidation)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WORLD_SCRIPTS = REPO_ROOT / "components" / "world" / "scripts"
LIFE_SCRIPTS = REPO_ROOT / "components" / "life" / "scripts"
for _p in (str(REPO_ROOT), str(WORLD_SCRIPTS), str(LIFE_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from chiyo_bundle import lived_context_bridge as ctx_bridge
from chiyo_bundle import phone_tool
from components.phone import capability as phone_capability
from components.phone import server as phone_server
from components.phone import service as phone_service
from components.phone import v03_ecology_view as eco_view
from components.phone import v03_embodied_social_view as social_view
from components.world.scripts import v03_economy_illness_bridge as eco_bridge
from components.world.scripts import v08_universal_matter as matter


def _seed_day_root(day_root: Path, world_root: Path) -> None:
    day_root.mkdir(parents=True, exist_ok=True)
    world_root.mkdir(parents=True, exist_ok=True)
    (day_root / "phone").mkdir(parents=True, exist_ok=True)
    (day_root / "phone" / "character_pack_state.json").write_text(
        json.dumps({"name": "小遥", "pronouns": "她"}, ensure_ascii=False),
        encoding="utf-8",
    )


def _offer_and_accept_gift(
    day_root: Path,
    *,
    label_cn: str = "粗陶马克杯",
    item_kind: str = "keepsake",
    zone_id: str = "desk_surface",
    note: str = "下雨天在老街陶艺铺挑的",
    op_suffix: str = "1",
    now_iso: str = "2026-12-07T15:00:00+08:00",
) -> tuple[str, str]:
    code_offer, env_offer = eco_view.mutate_v03_ecology_view(
        day_root,
        {
            "action": "offer_item_gift",
            "item_label_cn": label_cn,
            "item_kind": item_kind,
            "target_zone_id": zone_id,
            "note": note,
            "operation_key": f"op-offer-{op_suffix}",
        },
        actor_side="partner",
        now_iso=now_iso,
    )
    assert code_offer == 200, env_offer
    gift_id = str(env_offer["receipt"]["gift_id"])

    code_acc, env_acc = eco_view.mutate_v03_ecology_view(
        day_root,
        {
            "action": "decide_item_gift",
            "gift_id": gift_id,
            "decision": "accept",
            "note": "谢谢，我放在顺手的位置",
            "operation_key": f"op-accept-{op_suffix}",
        },
        actor_side="subject",
        now_iso="2026-12-07T15:05:00+08:00",
    )
    assert code_acc == 200, env_acc
    object_id = str(env_acc["receipt"]["materialized_object_id"])
    return gift_id, object_id


def _write_profile(profile_root: Path, day_root: Path, port: int, cap_token: str) -> None:
    chiyo_dir = profile_root / "chiyo"
    chiyo_dir.mkdir(parents=True, exist_ok=True)
    (chiyo_dir / "config.json").write_text(
        json.dumps(
            {
                "day_root": str(day_root),
                "gateway_bindings": {"api_server": ["dm:local-owner"]},
                "phone": {
                    "enabled": True,
                    "write_enabled": True,
                    "private_artifacts": True,
                    "base_url": f"http://127.0.0.1:{port}",
                    "profile_home": str(day_root),
                    "capability": cap_token,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


class TestV03SharedKeepsakes(unittest.TestCase):
    def test_r1_zero_write_and_source_states(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_root = root / "day"
            day_root.mkdir(parents=True)

            # 1. Missing matter file -> source_missing, zero files created
            res_missing = matter.read_object_provenance_zero_write(day_root, "obj_x", actor_side="partner")
            self.assertEqual(res_missing["source_state"], "source_missing")
            self.assertFalse(res_missing["exists"])
            self.assertFalse((day_root / "world").exists())

            # 2. Corrupt matter file -> source_corrupt (not masked by default state)
            (day_root / "world").mkdir(parents=True)
            (day_root / "world" / "v08_matter_space.json").write_text("{bad json", encoding="utf-8")
            res_corrupt = matter.read_object_provenance_zero_write(day_root, "obj_x", actor_side="partner")
            self.assertEqual(res_corrupt["source_state"], "source_corrupt")
            self.assertFalse(res_corrupt["exists"])

            # 3. Private object hidden at R1 projection for partner
            (day_root / "world" / "v08_matter_space.json").unlink()
            matter.partner_bring_item(
                day_root,
                {
                    "object_id": "gift_priv_test",
                    "label_cn": "私密小盒",
                    "item_kind": "keepsake",
                    "target_parent_id": "home_staging_corner",
                    "inscribed_text_cn": "不应给伴侣看到的刻字",
                },
                now_iso="2026-12-07T15:00:00+08:00",
            )
            # Mark private in state to verify partner redaction at R1 source boundary
            raw = json.loads((day_root / "world" / "v08_matter_space.json").read_text(encoding="utf-8"))
            raw["matter_objects"]["gift_priv_test"]["visibility"] = "private"
            (day_root / "world" / "v08_matter_space.json").write_text(
                json.dumps(raw, ensure_ascii=False), encoding="utf-8"
            )
            res_partner = matter.read_object_provenance_zero_write(
                day_root, "gift_priv_test", actor_side="partner"
            )
            self.assertEqual(res_partner["source_state"], "ok")
            self.assertFalse(res_partner["visible"])
            self.assertFalse(res_partner["visible_to_partner"])
            self.assertIsNone(res_partner["label_cn"])
            self.assertIsNone(res_partner["inscribed_text_cn"])
            self.assertIsNone(res_partner["current_zone_id"])

    def test_source_eligibility_and_gift_acceptance_does_not_auto_agree(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_root = root / "day"
            _seed_day_root(day_root, root / "world")

            # Unaccepted gift cannot become a keepsake
            code_off, env_off = eco_view.mutate_v03_ecology_view(
                day_root,
                {
                    "action": "offer_item_gift",
                    "item_label_cn": "未拆封书签",
                    "item_kind": "paper",
                    "target_zone_id": "desk_surface",
                    "operation_key": "op-unaccepted",
                },
                actor_side="partner",
                now_iso="2026-12-07T15:00:00+08:00",
            )
            self.assertEqual(code_off, 200)
            unaccepted_gid = env_off["receipt"]["gift_id"]

            c_bad1, e_bad1 = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "propose_shared_keepsake",
                    "gift_id": unaccepted_gid,
                    "meaning": "想留作纪念",
                    "operation_key": "k-bad-unacc",
                },
                actor_side="partner",
            )
            self.assertEqual(c_bad1, 409)
            self.assertEqual(e_bad1["reason_code"], "SOURCE_NOT_ELIGIBLE")

            # Borrowed world object (lent_by=partner) is NOT a gift and cannot be proposed
            matter.partner_bring_item(
                day_root,
                {
                    "object_id": "lent_umbrella_1",
                    "label_cn": "借来的黑伞",
                    "item_kind": "everyday",
                    "target_parent_id": "home_staging_corner",
                    "lent_to_subject": True,
                },
                now_iso="2026-12-07T15:01:00+08:00",
            )
            c_bad2, _ = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "propose_shared_keepsake",
                    "object_id": "lent_umbrella_1",
                    "meaning": "借来的伞",
                    "operation_key": "k-bad-lent",
                },
                actor_side="partner",
            )
            self.assertEqual(c_bad2, 409)

            # Accepted gift materializes object, but DOES NOT auto-create shared keepsake
            gid, oid = _offer_and_accept_gift(day_root, op_suffix="elig")
            _, social_doc = social_view.read_v03_embodied_social_view(
                day_root, has_subject_capability=True
            )
            partner_ra = social_doc["relationship_anchors"]["partner"]
            self.assertEqual(partner_ra["shared_keepsakes"], [])
            self.assertEqual(len(partner_ra["eligible_gift_objects"]), 1)
            self.assertEqual(partner_ra["eligible_gift_objects"][0]["object_id"], oid)
            self.assertEqual(partner_ra["eligible_gift_objects"][0]["gift_id"], gid)

    def test_bilateral_consent_versioning_idempotency_and_no_receipt_leak(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_root = root / "day"
            _seed_day_root(day_root, root / "world")
            gid, oid = _offer_and_accept_gift(day_root, label_cn="海盐风铃", op_suffix="flow")

            # Partner proposes meaning
            c1, e1 = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "propose_shared_keepsake",
                    "gift_id": gid,
                    "meaning": "那天在海边避雨时一起挑的风铃",
                    "operation_key": "k-prop-1",
                },
                actor_side="partner",
                now_iso="2026-12-07T15:10:00+08:00",
            )
            self.assertEqual(c1, 200, e1)
            kid = e1["result"]["keepsake_id"]
            self.assertEqual(e1["result"]["status"], "PROPOSED")
            self.assertEqual(e1["result"]["keepsake_revision"], 1)
            # Structural receipt never embeds free text meaning
            self.assertNotIn("proposed_meaning", e1["result"])

            # Partner CANNOT accept, decline, or counter own proposal (403)
            for self_dec in ("accept", "decline", "counter"):
                bad_payload = {
                    "action": "respond_shared_keepsake",
                    "keepsake_id": kid,
                    "decision": self_dec,
                    "expected_keepsake_revision": 1,
                    "operation_key": f"k-self-{self_dec}",
                }
                if self_dec == "counter":
                    bad_payload["counter_meaning"] = "自己跟自己换个说法"
                c_self, e_self = social_view.mutate_v03_embodied_social_view(
                    day_root,
                    bad_payload,
                    actor_side="partner",
                )
                self.assertEqual(c_self, 403)
                self.assertEqual(e_self["reason_code"], "COUNTERPARTY_CONSENT_REQUIRED")

            # Subject counters with her own meaning (rev 1 -> rev 2)
            c2, e2 = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "respond_shared_keepsake",
                    "keepsake_id": kid,
                    "decision": "counter",
                    "expected_keepsake_revision": 1,
                    "counter_meaning": "对我来说是风一吹就想起那天终于安静下来的下午",
                    "note": "我想按这个意思留着",
                    "operation_key": "k-counter-1",
                },
                actor_side="subject",
                now_iso="2026-12-07T15:12:00+08:00",
            )
            self.assertEqual(c2, 200, e2)
            self.assertEqual(e2["result"]["status"], "PROPOSED")
            self.assertEqual(e2["result"]["proposed_by"], "subject")
            self.assertEqual(e2["result"]["keepsake_revision"], 2)

            # Subject cannot accept, decline, or counter her own counter-proposal (403)
            for sub_dec in ("accept", "decline", "counter"):
                bad_sub = {
                    "action": "respond_shared_keepsake",
                    "keepsake_id": kid,
                    "decision": sub_dec,
                    "expected_keepsake_revision": 2,
                    "operation_key": f"k-sub-self-{sub_dec}",
                }
                if sub_dec == "counter":
                    bad_sub["counter_meaning"] = "主体自反提议"
                c_sub_self, e_sub_self = social_view.mutate_v03_embodied_social_view(
                    day_root,
                    bad_sub,
                    actor_side="subject",
                )
                self.assertEqual(c_sub_self, 403)
                self.assertEqual(e_sub_self["reason_code"], "COUNTERPARTY_CONSENT_REQUIRED")

            # Stale revision rejected (409)
            c_stale, e_stale = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "respond_shared_keepsake",
                    "keepsake_id": kid,
                    "decision": "accept",
                    "expected_keepsake_revision": 1,
                    "operation_key": "k-stale-1",
                },
                actor_side="partner",
            )
            self.assertEqual(c_stale, 409)
            self.assertEqual(e_stale["reason_code"], "STALE_KEEPSAKE_REVISION")

            # Partner accepts subject's counter-proposal (rev 2 -> rev 3, MUTUAL)
            c3, e3 = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "respond_shared_keepsake",
                    "keepsake_id": kid,
                    "decision": "accept",
                    "expected_keepsake_revision": 2,
                    "note": "好，我也喜欢这个说法",
                    "operation_key": "k-acc-2",
                },
                actor_side="partner",
                now_iso="2026-12-07T15:14:00+08:00",
            )
            self.assertEqual(c3, 200, e3)
            self.assertEqual(e3["result"]["status"], "MUTUAL")
            self.assertEqual(set(e3["result"]["agreed_by"]), {"partner", "subject"})

            # Moving object across shared zones keeps keepsake valid and updates live zone
            move_res = matter.partner_move_shared_object(
                day_root,
                {"object_id": oid, "target_parent_id": "home_staging_corner"},
                now_iso="2026-12-07T15:16:00+08:00",
            )
            self.assertEqual(move_res["status"], "applied")
            _, after_move = social_view.read_v03_embodied_social_view(
                day_root, has_subject_capability=False
            )
            sk_moved = after_move["relationship_anchors"]["partner"]["shared_keepsakes"][0]
            self.assertEqual(sk_moved["status"], "MUTUAL")
            self.assertTrue(sk_moved["source_verified"])
            self.assertEqual(sk_moved["provenance"]["current_zone_id"], "home_staging_corner")

            # Withdraw does NOT destroy object or refund gift
            c4, e4 = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "withdraw_shared_keepsake",
                    "keepsake_id": kid,
                    "expected_keepsake_revision": 3,
                    "note": "先收回来再想想",
                    "operation_key": "k-wd-1",
                },
                actor_side="subject",
                now_iso="2026-12-07T15:18:00+08:00",
            )
            self.assertEqual(c4, 200, e4)
            self.assertEqual(e4["result"]["status"], "WITHDRAWN")
            obj_after_wd = matter.read_object_provenance_zero_write(day_root, oid, actor_side="partner")
            self.assertTrue(obj_after_wd["active"])
            gifts_after_wd, _ = eco_bridge.read_stored_ecology_zero_write(day_root)
            self.assertEqual(gifts_after_wd["economy"]["item_gift_escrow"][gid]["status"], "ACCEPTED")

            # Now subject observes it at the new spot and discards it -> duplicate operation_key replay MUST NOT leak text!
            matter.compose_open_act(
                day_root,
                {
                    "intent_cn": "查看并丢弃测试",
                    "steps": [
                        {"op": "OBSERVE_OBJECT", "object_id": oid},
                        {"op": "DISCARD_ITEM", "object_id": oid, "reason_cn": "坏掉了"},
                    ],
                },
                actor_side="subject",
                now_iso="2026-12-07T15:20:00+08:00",
            )
            c_rep, e_rep = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "propose_shared_keepsake",
                    "gift_id": gid,
                    "meaning": "那天在海边避雨时一起挑的风铃",
                    "operation_key": "k-prop-1",
                },
                actor_side="partner",
            )
            self.assertEqual(c_rep, 200)
            self.assertTrue(e_rep["already_applied"])
            self.assertEqual(e_rep["result"]["live_status"], "INVALIDATED")
            self.assertTrue(e_rep["result"]["stale_text_withheld"])
            rep_dump = json.dumps(e_rep, ensure_ascii=False)
            self.assertNotIn("海边避雨", rep_dump)
            self.assertNotIn("终于安静下来", rep_dump)
            self.assertNotIn("海盐风铃", rep_dump)

    def test_id_reuse_legacy_anchors_dissolve_and_context_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            day_root = root / "day"
            world_root = root / "world"
            profile_root = root / "profile"
            _seed_day_root(day_root, world_root)

            # Record legacy text anchor_object -> stays LEGACY_UNVERIFIED
            c_leg, _ = social_view.mutate_v03_embodied_social_view(
                day_root,
                {
                    "action": "record_relationship_anchor",
                    "anchor_category": "anchor_object",
                    "object_kind": "borrowed_umbrella",
                    "label": "旧记录的伞",
                    "story_note": "只是以前写的一行文字",
                    "operation_key": "k-leg-1",
                },
                actor_side="subject",
                now_iso="2026-12-07T14:00:00+08:00",
            )
            self.assertEqual(c_leg, 200)

            # Start real PhoneHTTPServer + phone_tool full subject chain
            inst = {
                "root": str(day_root),
                "subject": "chiyo_test",
                "world_home": str(world_root),
                "supply_socket": str(day_root / "supply.sock"),
                "private_items_artifact_id": "priv-1",
                "artifact_grant_id": "grant-1",
                "workspace_id": "ws-1",
            }
            svc = phone_service.PhoneService(inst, life_state_root=day_root)
            cap_tok = "sk-test-cap-token-0123456789abcdef"
            httpd = phone_server.PhoneHTTPServer(
                ("127.0.0.1", 0),
                service=svc,
                csrf_token="sk-csrf",
                capability=phone_capability.Capability(
                    token=cap_tok,
                    subject="chiyo_test",
                    endpoint="http://127.0.0.1:1",
                    issued_at="2026-12-07T14:00:00+08:00",
                ),
            )
            port = httpd.server_address[1]
            httpd.set_capability(
                phone_capability.Capability(
                    token=cap_tok,
                    subject="chiyo_test",
                    endpoint=f"http://127.0.0.1:{port}",
                    issued_at="2026-12-07T14:00:00+08:00",
                )
            )
            import threading

            srv_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            srv_thread.start()
            try:
                _write_profile(profile_root, day_root, port, cap_tok)
                live_now = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
                live_t0 = live_now.isoformat()
                live_t1 = (live_now + timedelta(minutes=5)).isoformat()

                # Partner offers gift via ecology
                c_off, e_off = eco_view.mutate_v03_ecology_view(
                    day_root,
                    {
                        "action": "offer_item_gift",
                        "item_label_cn": "黄铜书签",
                        "item_kind": "keepsake",
                        "target_zone_id": "desk_surface",
                        "note": "夹在共读书里用的",
                        "operation_key": "pt-offer-1",
                    },
                    actor_side="partner",
                    now_iso=live_t0,
                )
                self.assertEqual(c_off, 200)
                gid = e_off["receipt"]["gift_id"]

                # Subject tool MUST refuse partner-only offer_item_gift
                bad_tool = json.loads(
                    phone_tool.phone_handler(
                        {
                            "action": "phone_life_update",
                            "target_surface": "v03_ecology",
                            "payload": {
                                "action": "offer_item_gift",
                                "item_label_cn": "假冒礼物",
                            },
                        },
                        hermes_home=str(profile_root),
                        platform="api_server",
                        conversation_key="dm:local-owner",
                    )
                )
                self.assertFalse(bad_tool["ok"])
                self.assertEqual(bad_tool["reason_code"], "PARTNER_IMPERSONATION_REFUSED")

                # Subject tool accepts gift via phone_tool -> instantiates real world object
                acc_tool = json.loads(
                    phone_tool.phone_handler(
                        {
                            "action": "phone_life_update",
                            "target_surface": "v03_ecology",
                            "payload": {
                                "action": "decide_item_gift",
                                "gift_id": gid,
                                "decision": "accept",
                                "note": "收下了",
                            },
                        },
                        hermes_home=str(profile_root),
                        platform="api_server",
                        conversation_key="dm:local-owner",
                    )
                )
                self.assertTrue(acc_tool["ok"], acc_tool)

                # Partner proposes keepsake
                c_pr, e_pr = social_view.mutate_v03_embodied_social_view(
                    day_root,
                    {
                        "action": "propose_shared_keepsake",
                        "gift_id": gid,
                        "meaning": "一起读完那本书留下的书签",
                        "operation_key": "pt-prop-1",
                    },
                    actor_side="partner",
                    now_iso=live_t1,
                )
                self.assertEqual(c_pr, 200)
                kid = e_pr["result"]["keepsake_id"]
                oid = e_pr["result"]["object_id"]

                # Context before acceptance shows PROPOSED (not mutually agreed)
                ctx_pending = ctx_bridge.build_lived_turn_context(
                    profile_root, incoming_text="那枚黄铜书签呢"
                )
                self.assertIn("单方提议", ctx_pending)
                self.assertNotIn("双方认可意义", ctx_pending)

                # Subject accepts via phone_tool -> MUTUAL
                acc_sk = json.loads(
                    phone_tool.phone_handler(
                        {
                            "action": "phone_life_update",
                            "target_surface": "v03_embodied_social",
                            "payload": {
                                "action": "respond_shared_keepsake",
                                "keepsake_id": kid,
                                "decision": "accept",
                                "expected_keepsake_revision": 1,
                                "note": "我也觉得这是我们的纪念",
                            },
                        },
                        hermes_home=str(profile_root),
                        platform="api_server",
                        conversation_key="dm:local-owner",
                    )
                )
                self.assertTrue(acc_sk["ok"], acc_sk)

                # Context now shows MUTUAL keepsake and non-numeric boundary
                ctx_mutual = ctx_bridge.build_lived_turn_context(
                    profile_root, incoming_text="书桌上那枚黄铜书签"
                )
                self.assertIn("共同纪念物", ctx_mutual)
                self.assertIn("黄铜书签", ctx_mutual)
                self.assertIn("双方认可", ctx_mutual)
                self.assertIn("一起读完那本书留下的书签", ctx_mutual)

                # Corrupting gift source file (phone/v03_ecology.json) MUST invalidate & withhold text
                eco_path = day_root / "phone" / "v03_ecology.json"
                eco_backup = eco_path.read_text(encoding="utf-8")
                eco_path.write_text("{corrupt ecology json", encoding="utf-8")
                _, soc_eco_corrupt = social_view.read_v03_embodied_social_view(
                    day_root, has_subject_capability=False
                )
                sk_ec = soc_eco_corrupt["relationship_anchors"]["partner"]["shared_keepsakes"][0]
                self.assertEqual(sk_ec["status"], "INVALIDATED")
                self.assertEqual(sk_ec["invalidation_reason"], "source_corrupt")
                self.assertTrue(sk_ec["stale_text_withheld"])
                self.assertIsNone(sk_ec["proposed_meaning"])
                self.assertIsNone(sk_ec["provenance"])
                ctx_ec = ctx_bridge.build_lived_turn_context(
                    profile_root, incoming_text="黄铜书签纪念"
                )
                self.assertNotIn("一起读完那本书留下的书签", ctx_ec)
                self.assertNotIn("黄铜书签", ctx_ec)

                # Missing gift source file (phone/v03_ecology.json deleted) MUST also invalidate & withhold text
                eco_path.unlink()
                _, soc_eco_missing = social_view.read_v03_embodied_social_view(
                    day_root, has_subject_capability=False
                )
                sk_em = soc_eco_missing["relationship_anchors"]["partner"]["shared_keepsakes"][0]
                self.assertEqual(sk_em["status"], "INVALIDATED")
                self.assertEqual(sk_em["invalidation_reason"], "source_missing")
                self.assertTrue(sk_em["stale_text_withheld"])
                self.assertIsNone(sk_em["proposed_meaning"])
                eco_path.write_text(eco_backup, encoding="utf-8")

                # Verify legacy anchor stays LEGACY_UNVERIFIED
                _, soc_view = social_view.read_v03_embodied_social_view(day_root, has_subject_capability=False)
                legacy_list = soc_view["relationship_anchors"]["partner"]["legacy_anchor_objects"]
                self.assertEqual(len(legacy_list), 1)
                self.assertEqual(legacy_list[0]["status"], "LEGACY_UNVERIFIED")
                self.assertFalse(legacy_list[0]["verified"])

                # Simulate ID reuse on world object (same oid replaced with different label_cn)
                raw_m = json.loads((day_root / "world" / "v08_matter_space.json").read_text(encoding="utf-8"))
                raw_m["matter_objects"][oid]["label_cn"] = "另一件完全不相干的杂物"
                (day_root / "world" / "v08_matter_space.json").write_text(
                    json.dumps(raw_m, ensure_ascii=False), encoding="utf-8"
                )
                _, soc_reused = social_view.read_v03_embodied_social_view(day_root, has_subject_capability=False)
                sk_reused = soc_reused["relationship_anchors"]["partner"]["shared_keepsakes"][0]
                self.assertEqual(sk_reused["status"], "INVALIDATED")
                self.assertEqual(sk_reused["invalidation_reason"], "source_id_reused_or_mismatch")
                self.assertTrue(sk_reused["stale_text_withheld"])
                self.assertIsNone(sk_reused["proposed_meaning"])
                ctx_reused = ctx_bridge.build_lived_turn_context(
                    profile_root, incoming_text="书签纪念物"
                )
                self.assertNotIn("一起读完那本书留下的书签", ctx_reused)
                self.assertNotIn("黄铜书签", ctx_reused)

                # Restore original object label and dissolve keepsake -> object remains alive!
                raw_m["matter_objects"][oid]["label_cn"] = "黄铜书签"
                (day_root / "world" / "v08_matter_space.json").write_text(
                    json.dumps(raw_m, ensure_ascii=False), encoding="utf-8"
                )
                dis_sk = json.loads(
                    phone_tool.phone_handler(
                        {
                            "action": "phone_life_update",
                            "target_surface": "v03_embodied_social",
                            "payload": {
                                "action": "dissolve_shared_keepsake",
                                "keepsake_id": kid,
                                "expected_keepsake_revision": 2,
                                "reason": "先收起这条纪念关联",
                            },
                        },
                        hermes_home=str(profile_root),
                        platform="api_server",
                        conversation_key="dm:local-owner",
                    )
                )
                self.assertTrue(dis_sk["ok"], dis_sk)
                self.assertTrue(
                    matter.read_object_provenance_zero_write(day_root, oid, actor_side="partner")["active"]
                )
                ctx_dissolved = ctx_bridge.build_lived_turn_context(
                    profile_root, incoming_text="黄铜书签纪念"
                )
                self.assertNotIn("一起读完那本书留下的书签", ctx_dissolved)
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()

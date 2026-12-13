#!/usr/bin/env python3
"""Focused tests for 0.3 Ch.01 concrete shared-experience relationship evidence."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for entry in (
    str(ROOT),
    str(ROOT / "components"),
    str(ROOT / "components" / "life" / "scripts"),
    str(ROOT / "components" / "world" / "scripts"),
):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from chiyo_bundle import lived_context_bridge as bridge  # noqa: E402
from chiyo_bundle import phone_tool  # noqa: E402
from components.phone import capability as phone_capability  # noqa: E402
from components.phone import server as phone_server  # noqa: E402
from components.phone import service as phone_service  # noqa: E402
from components.phone import v03_embodied_social_view as social_view  # noqa: E402
from components.phone import v03_encounters_view as enc_view  # noqa: E402
from components.world.scripts import v03_embodied_npc_ecology as ecology  # noqa: E402

T0 = "2026-12-07T14:00:00+08:00"
T1 = "2026-12-07T14:15:00+08:00"
T2 = "2026-12-07T14:30:00+08:00"
T3 = "2026-12-07T15:00:00+08:00"


def _make_instance(root: Path) -> tuple[dict, Path, Path]:
    profile = root / "profile"
    day_root = root / "day"
    world_home = root / "world"
    (profile / "chiyo").mkdir(parents=True, exist_ok=True)
    day_root.mkdir(parents=True, exist_ok=True)
    world_home.mkdir(parents=True, exist_ok=True)
    inst = {
        "root": str(day_root),
        "subject": "chiyo_test",
        "world_home": str(world_home),
        "supply_socket": str(root / "supply.sock"),
        "private_items_artifact_id": "priv-art-1",
        "artifact_grant_id": "grant-1",
        "workspace_id": "ws-1",
    }
    return inst, profile, day_root


def _start_phone_http(day_root: Path, inst: dict, cap_token: str):
    svc = phone_service.PhoneService(inst, life_state_root=day_root)
    cap = phone_capability.Capability(
        token=cap_token,
        subject=inst["subject"],
        endpoint="http://127.0.0.1:1",
        issued_at=T0,
    )
    httpd = phone_server.PhoneHTTPServer(
        ("127.0.0.1", 0),
        service=svc,
        csrf_token="test-csrf-token",
        capability=cap,
    )
    port = httpd.server_address[1]
    httpd.set_capability(
        phone_capability.Capability(
            token=cap_token,
            subject=inst["subject"],
            endpoint=f"http://127.0.0.1:{port}",
            issued_at=T0,
        )
    )
    th = threading.Thread(target=httpd.serve_forever, daemon=True)
    th.start()
    return httpd, port, svc


def _write_profile_config(profile: Path, day_root: Path, port: int, cap_token: str) -> None:
    cfg = {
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
    }
    (profile / "chiyo" / "config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8"
    )


def _call_phone_tool(profile: Path, args: dict, **kwargs) -> dict:
    raw = phone_tool.phone_handler(args, hermes_home=str(profile), **kwargs)
    return json.loads(raw)


def _drop_and_open_material(
    day_root: Path,
    *,
    title: str,
    excerpt: str,
    mode: str = "open_partial",
    op_prefix: str = "mat",
) -> str:
    code_d, doc_d = enc_view.mutate_v03_encounters_view(
        day_root,
        {
            "action": "drop_shared_material",
            "title_cn": title,
            "excerpt_cn": excerpt,
            "topic_tag": "草稿",
            "page_count": 3,
            "operation_key": f"{op_prefix}-drop",
        },
        actor_side="partner",
        now_iso=T0,
    )
    assert code_d == 200, doc_d
    mid = doc_d["data"]["shared_materials"][-1]["material_id"]
    payload_open: dict = {
        "action": "open_or_use_shared_material",
        "material_id": mid,
        "mode": mode,
        "operation_key": f"{op_prefix}-open",
    }
    if mode == "open_partial":
        payload_open["opened_pages"] = [1]
        payload_open["reaction_cn"] = "翻看了第一页的细节"
    else:
        payload_open["used_in_artifact_id"] = f"work:{op_prefix}#v1"
    code_o, doc_o = enc_view.mutate_v03_encounters_view(
        day_root, payload_open, actor_side="subject", now_iso=T0
    )
    assert code_o == 200, doc_o
    return mid


class RelationshipEvidenceTest(unittest.TestCase):
    def test_01_server_basis_verification_and_unsupported_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Missing encounters source -> fail closed without creating default encounters file.
            c_miss, d_miss = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "愿意听取草稿修改建议",
                    "scope": "讨论作品草稿时",
                    "reason": "翻看了递来的修改笔记",
                    "basis": [{"kind": "shared_material", "ref_id": "mat_0001"}],
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_miss, 409)
            self.assertEqual(d_miss["reason_code"], "BASIS_SOURCE_UNAVAILABLE")
            self.assertFalse((root / "phone" / "v03_encounters.json").exists())

            # 2. Partner drops material, NOT yet opened -> sealed -> BASIS_NOT_EXPERIENCED.
            c_drop, d_drop = enc_view.mutate_v03_encounters_view(
                root,
                {
                    "action": "drop_shared_material",
                    "title_cn": "未翻开的排版笔记",
                    "excerpt_cn": "段首缩进与留白比例建议",
                    "page_count": 2,
                    "operation_key": "d-unopened",
                },
                actor_side="partner",
                now_iso=T0,
            )
            self.assertEqual(c_drop, 200)
            unopened_id = d_drop["data"]["shared_materials"][0]["material_id"]

            c_unexp, d_unexp = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "愿意听取排版建议",
                    "scope": "讨论排版时",
                    "reason": "还没看就自报见过",
                    "basis": [{"kind": "shared_material", "ref_id": unopened_id}],
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_unexp, 409)
            self.assertEqual(d_unexp["reason_code"], "BASIS_NOT_EXPERIENCED")

            # 3. Unsupported source kinds, forged summary fields, numeric scores, and domain="all".
            for bad_basis, expected_code in (
                ([{"kind": "chat_count", "ref_id": "cnt_100"}], "UNSUPPORTED_BASIS_SOURCE"),
                ([{"kind": "silence_duration", "ref_id": "sil_3d"}], "UNSUPPORTED_BASIS_SOURCE"),
                ([{"kind": "model_self_report", "ref_id": "self_1"}], "UNSUPPORTED_BASIS_SOURCE"),
                ([{"kind": "npc_hearsay", "ref_id": "hrs_1"}], "UNSUPPORTED_BASIS_SOURCE"),
                (
                    [{"kind": "shared_material", "ref_id": unopened_id, "title_cn": "客户端私造摘要"}],
                    "CLIENT_SUMMARY_NOT_AUTHORITATIVE",
                ),
                ([{"kind": "shared_material", "ref_id": "mat_9999"}], "BASIS_NOT_VERIFIED"),
            ):
                code, doc = social_view.mutate_v03_embodied_social_view(
                    root,
                    {
                        "action": "revise_relationship_claim",
                        "domain": "creative_feedback",
                        "trust_stance": "定性看法",
                        "scope": "讨论草稿时",
                        "reason": "尝试挂载无效依据",
                        "basis": bad_basis,
                    },
                    actor_side="subject",
                    now_iso=T0,
                )
                self.assertEqual(doc["reason_code"], expected_code, f"got {code} {doc}")

            # 4. Reject domain="all" and numeric score in trust_stance.
            _, doc_all = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "all",
                    "trust_stance": "全面信任",
                    "scope": "全部",
                    "reason": "一次泛化",
                    "basis": [{"kind": "shared_material", "ref_id": unopened_id}],
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(doc_all["reason_code"], "SINGLE_EVENT_GENERALIZATION_FORBIDDEN")

            _, doc_num = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": 95,
                    "scope": "全部",
                    "reason": "数值",
                    "basis": [{"kind": "shared_material", "ref_id": unopened_id}],
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(doc_num["reason_code"], "NUMERIC_TRUST_FORBIDDEN")

    def test_02_permissions_and_real_phone_tool_wiring(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst, profile, day_root = _make_instance(root)
            cap_token = "cap-secret-token-for-relationship-evidence-test-01"
            httpd, port, _svc = _start_phone_http(day_root, inst, cap_token)
            try:
                _write_profile_config(profile, day_root, port, cap_token)
                mid = _drop_and_open_material(
                    day_root,
                    title="角色稿件节奏批注",
                    excerpt="第三段转折收得太快，可以多留两行呼吸感。",
                    mode="open_partial",
                    op_prefix="m1",
                )

                # Partner cannot revise or record trust claims directly.
                c_p_rev, d_p_rev = social_view.mutate_v03_embodied_social_view(
                    day_root,
                    {
                        "action": "revise_relationship_claim",
                        "domain": "creative_feedback",
                        "trust_stance": "伪造伴侣代签",
                        "scope": "全部",
                        "reason": "越权",
                        "basis": [{"kind": "shared_material", "ref_id": mid}],
                    },
                    actor_side="partner",
                    now_iso=T0,
                )
                self.assertEqual(c_p_rev, 403)
                self.assertEqual(d_p_rev["reason_code"], "FORBIDDEN_ACTOR_SIDE")

                # Subject cannot forge partner dispute via phone_tool or direct view.
                dispute_res = _call_phone_tool(
                    profile,
                    {
                        "action": "phone_life_update",
                        "target_surface": "v03_embodied_social",
                        "payload": {
                            "action": "dispute_relationship_basis",
                            "domain": "creative_feedback",
                            "reason_note": "主体冒充用户质疑",
                        },
                    },
                    platform="api_server",
                    conversation_key="dm:local-owner",
                )
                self.assertFalse(dispute_res["ok"])
                self.assertEqual(dispute_res["reason_code"], "PARTNER_IMPERSONATION_REFUSED")

                c_s_disp, d_s_disp = social_view.mutate_v03_embodied_social_view(
                    day_root,
                    {
                        "action": "dispute_relationship_basis",
                        "domain": "creative_feedback",
                        "reason_note": "主体越权争议",
                    },
                    actor_side="subject",
                    now_iso=T0,
                )
                self.assertEqual(c_s_disp, 403)
                self.assertEqual(d_s_disp["reason_code"], "FORBIDDEN_ACTOR_SIDE")

                # Unbound/wrong capability phone_tool call fails closed.
                unbound_res = _call_phone_tool(
                    profile,
                    {
                        "action": "phone_life_update",
                        "target_surface": "v03_embodied_social",
                        "payload": {
                            "action": "revise_relationship_claim",
                            "domain": "creative_feedback",
                            "trust_stance": "在细修草稿时愿意采纳你的意见",
                            "scope": "涉及共同对照文稿细节时",
                            "reason": "你放来的《角色稿件节奏批注》已实际用进作品修改里",
                            "basis": [{"kind": "shared_material", "ref_id": mid}],
                        },
                    },
                    platform="local",
                )
                self.assertFalse(unbound_res["ok"])
                self.assertEqual(unbound_res["reason_code"], "PHONE_ENTRY_NOT_AUTHORIZED")

                # Real authorized phone_tool call succeeds through PhoneHTTPServer -> PhoneService.
                ok_res = _call_phone_tool(
                    profile,
                    {
                        "action": "phone_life_update",
                        "target_surface": "v03_embodied_social",
                        "operation_key": "op-tool-revise-1",
                        "payload": {
                            "action": "revise_relationship_claim",
                            "domain": "creative_feedback",
                            "trust_stance": "在细修草稿时愿意认真参考你的节奏建议",
                            "scope": "涉及共同对照文稿结构与节奏时",
                            "reason": "翻看并考虑过你放来的《角色稿件节奏批注》第一页",
                            "basis": [{"kind": "shared_material", "ref_id": mid}],
                        },
                    },
                    platform="api_server",
                    conversation_key="dm:local-owner",
                )
                self.assertTrue(ok_res["ok"], ok_res)
                self.assertEqual(ok_res["status"], "applied")

                # Verify persisted state & partner projection.
                _, view_after = social_view.read_v03_embodied_social_view(
                    day_root, has_subject_capability=False, now_iso=T1
                )
                claims = view_after["data"]["relationship_anchors"]["partner"]["trust_claims"]
                cf = claims["creative_feedback"]
                self.assertEqual(cf["status"], "SUPPORTED")
                self.assertEqual(cf["revision"], 1)
                self.assertTrue(cf["basis_verified"])
                self.assertEqual(cf["basis"][0]["ref_id"], mid)
                self.assertEqual(cf["basis"][0]["title_cn"], "角色稿件节奏批注")
                self.assertTrue(cf["character_perspective_only"])
                self.assertTrue(cf["does_not_prove_comprehension"])
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_03_legacy_compat_domain_isolation_dedup_and_late_revision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            mid1 = _drop_and_open_material(
                root, title="文稿节律笔记", excerpt="保留段落间停顿。", op_prefix="iso1"
            )
            mid2 = _drop_and_open_material(
                root, title="蓝染布面针脚记", excerpt="针脚收边可留半厘米余量。", op_prefix="iso2"
            )

            # 1. Default legacy strings are projected as legacy_unverified_string / UNKNOWN (never SUPPORTED).
            _, v0 = social_view.read_v03_embodied_social_view(root, has_subject_capability=False, now_iso=T0)
            claims0 = v0["data"]["relationship_anchors"]["partner"]["trust_claims"]
            self.assertEqual(claims0["daily_care"]["source_mode"], "legacy_unverified_string")
            self.assertEqual(claims0["daily_care"]["status"], "UNKNOWN")
            self.assertFalse(claims0["daily_care"]["basis_verified"])

            # Legacy record_relationship_anchor still works for non-structured domains and other categories.
            c_leg, _ = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "record_relationship_anchor",
                    "target_id": "partner",
                    "anchor_category": "trust_by_domain",
                    "domain": "errands_and_keys",
                    "trust_stance": "legacy_errand_note",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_leg, 200)

            # 2. Deduplicated basis [mid1, mid1] -> stored once; repeating identical claim is unchanged.
            c1, d1 = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "改稿时愿意参考节奏意见",
                    "scope": "讨论文字节律时",
                    "reason": "打开了文稿节律笔记",
                    "basis": [
                        {"kind": "shared_material", "ref_id": mid1},
                        {"kind": "shared_material", "ref_id": mid1},
                    ],
                    "operation_key": "op-cf-1",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c1, 200)
            self.assertEqual(d1["result"]["revision"], 1)
            self.assertEqual(len(d1["data"]["relationship_anchors"]["partner"]["trust_claims"]["creative_feedback"]["basis"]), 1)

            # Same operation_key replay -> already_applied; different payload with same operation_key -> 409 conflict.
            c_dup, d_dup = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "改稿时愿意参考节奏意见",
                    "scope": "讨论文字节律时",
                    "reason": "打开了文稿节律笔记",
                    "basis": [
                        {"kind": "shared_material", "ref_id": mid1},
                        {"kind": "shared_material", "ref_id": mid1},
                    ],
                    "operation_key": "op-cf-1",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_dup, 200)
            self.assertTrue(d_dup["already_applied"])

            c_op_conf, d_op_conf = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "换一句说法",
                    "scope": "讨论文字节律时",
                    "reason": "改口",
                    "basis": [{"kind": "shared_material", "ref_id": mid1}],
                    "expected_claim_revision": 1,
                    "operation_key": "op-cf-1",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_op_conf, 409)
            self.assertEqual(d_op_conf["reason_code"], "OPERATION_KEY_CONFLICT")

            # Legacy record_relationship_anchor cannot overwrite structured domain claim.
            c_bypass, d_bypass = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "record_relationship_anchor",
                    "target_id": "partner",
                    "anchor_category": "trust_by_domain",
                    "domain": "creative_feedback",
                    "trust_stance": "bypass_attempt",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_bypass, 409)
            self.assertEqual(d_bypass["reason_code"], "CLAIM_REVISION_REQUIRED")

            # Add independent second domain craft_exchange.
            c_craft, _ = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "craft_exchange",
                    "trust_stance": "手作缝边步骤可以互相参考",
                    "scope": "做布艺收边时",
                    "reason": "翻看了针脚记",
                    "basis": [{"kind": "shared_material", "ref_id": mid2}],
                    "operation_key": "op-craft-1",
                },
                actor_side="subject",
                now_iso=T0,
            )
            self.assertEqual(c_craft, 200)

            # Revising existing creative_feedback WITHOUT expected_claim_revision MUST fail.
            c_no_rev, d_no_rev = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "试图省略 revision",
                    "scope": "讨论文字节律时",
                    "reason": "漏传版本",
                    "basis": [{"kind": "shared_material", "ref_id": mid1}],
                },
                actor_side="subject",
                now_iso=T1,
            )
            self.assertEqual(c_no_rev, 409)
            self.assertEqual(d_no_rev["reason_code"], "CLAIM_REVISION_REQUIRED")

            # Partner disputes creative_feedback -> rev 2 CONTESTED; craft_exchange untouched.
            c_disp, d_disp = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "dispute_relationship_basis",
                    "domain": "creative_feedback",
                    "reason_note": "那页笔记其实是我照着旧草稿顺手摘的，当时条件不同",
                    "basis_ref_id": mid1,
                    "operation_key": "op-disp-1",
                },
                actor_side="partner",
                now_iso=T1,
            )
            self.assertEqual(c_disp, 200)
            self.assertEqual(d_disp["result"]["status"], "CONTESTED")
            self.assertEqual(d_disp["result"]["revision"], 2)

            # Late subject revision carrying stale expected_claim_revision=1 CANNOT overwrite user dispute!
            c_late, d_late = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "迟到的旧修订",
                    "scope": "讨论文字节律时",
                    "reason": "旧版本尝试覆盖",
                    "basis": [{"kind": "shared_material", "ref_id": mid1}],
                    "expected_claim_revision": 1,
                },
                actor_side="subject",
                now_iso=T2,
            )
            self.assertEqual(c_late, 409)
            self.assertEqual(d_late["reason_code"], "STALE_CLAIM_REVISION")

            # Subject revising at current rev=2 WITHOUT addressing dispute is refused.
            c_unack, d_unack = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "想直接恢复",
                    "scope": "讨论文字节律时",
                    "reason": "跳过争议",
                    "basis": [{"kind": "shared_material", "ref_id": mid1}],
                    "expected_claim_revision": 2,
                },
                actor_side="subject",
                now_iso=T2,
            )
            self.assertEqual(c_unack, 409)
            self.assertEqual(d_unack["reason_code"], "DISPUTE_ACKNOWLEDGEMENT_REQUIRED")

            # Subject explicitly addresses dispute at rev=2 -> rev=3 SUPPORTED, old vs new distinct.
            c_res, d_res = social_view.mutate_v03_embodied_social_view(
                root,
                {
                    "action": "revise_relationship_claim",
                    "domain": "creative_feedback",
                    "trust_stance": "只在对大纲结构而非逐句定稿时参考你的笔记",
                    "scope": "仅限初稿结构探讨，不直接套用旧稿句式",
                    "reason": "确认了背景差异并收窄适用范围",
                    "basis": [{"kind": "shared_material", "ref_id": mid1}],
                    "expected_claim_revision": 2,
                    "address_dispute": True,
                    "resolution_note": "已听取你说的旧稿背景差异，把参考范围缩窄到结构讨论",
                    "operation_key": "op-resolve-1",
                },
                actor_side="subject",
                now_iso=T3,
            )
            self.assertEqual(c_res, 200)
            claims_after = d_res["data"]["relationship_anchors"]["partner"]["trust_claims"]
            self.assertEqual(claims_after["creative_feedback"]["status"], "SUPPORTED")
            self.assertEqual(claims_after["creative_feedback"]["revision"], 3)
            self.assertEqual(claims_after["creative_feedback"]["prior_stance"], "改稿时愿意参考节奏意见")
            self.assertEqual(claims_after["craft_exchange"]["status"], "SUPPORTED")
            self.assertEqual(claims_after["craft_exchange"]["revision"], 1)
            self.assertEqual(claims_after["errands_and_keys"]["source_mode"], "legacy_unverified_string")

    def test_04_withdrawal_corrupt_missing_snapshot_reuse_and_context_consumption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inst, profile, day_root = _make_instance(root)
            cap_token = "cap-secret-token-for-relationship-evidence-test-04"
            httpd, port, _svc = _start_phone_http(day_root, inst, cap_token)
            try:
                _write_profile_config(profile, day_root, port, cap_token)
                mid_cf = _drop_and_open_material(
                    day_root,
                    title="短篇结构批注",
                    excerpt="结尾留白比解释更合适，像刚关上窗的声音。",
                    mode="open_partial",
                    op_prefix="ctx1",
                )
                mid_craft = _drop_and_open_material(
                    day_root,
                    title="陶土釉色笔记",
                    excerpt="哑光灰釉烧完后偏青。",
                    mode="open_partial",
                    op_prefix="ctx2",
                )

                for dom, stance, scope, reason, mid in (
                    (
                        "creative_feedback",
                        "改短篇结尾时愿意先听你的直觉批注",
                        "仅限短篇结构与收尾探讨",
                        "翻看并考虑过《短篇结构批注》第一页",
                        mid_cf,
                    ),
                    (
                        "craft_exchange",
                        "挑釉色时愿意对照你记的小笔记",
                        "涉及釉色参考时",
                        "翻了《陶土釉色笔记》",
                        mid_craft,
                    ),
                ):
                    res = _call_phone_tool(
                        profile,
                        {
                            "action": "phone_life_update",
                            "target_surface": "v03_embodied_social",
                            "payload": {
                                "action": "revise_relationship_claim",
                                "domain": dom,
                                "trust_stance": stance,
                                "scope": scope,
                                "reason": reason,
                                "basis": [{"kind": "shared_material", "ref_id": mid}],
                            },
                        },
                        platform="api_server",
                        conversation_key="dm:local-owner",
                    )
                    self.assertTrue(res["ok"], res)

                # 1. Later-use context snippet reads valid SUPPORTED claims & basis.
                ctx_valid = bridge.build_lived_turn_context(
                    profile,
                    incoming_text="这篇短篇草稿的结尾修改建议你现在怎么看？",
                )
                self.assertIn("改短篇结尾时愿意先听你的直觉批注", ctx_valid)
                self.assertIn("短篇结构批注", ctx_valid)

                # 2. Partner withdraws mid_cf -> UI projection & context BOTH invalidate creative_feedback;
                #    craft_exchange remains SUPPORTED!
                c_wd, _ = enc_view.mutate_v03_encounters_view(
                    day_root,
                    {"action": "withdraw_shared_material", "material_id": mid_cf, "operation_key": "wd-cf"},
                    actor_side="partner",
                    now_iso=T1,
                )
                self.assertEqual(c_wd, 200)

                _, view_wd = social_view.read_v03_embodied_social_view(
                    day_root, has_subject_capability=False, now_iso=T2
                )
                claims_wd = view_wd["data"]["relationship_anchors"]["partner"]["trust_claims"]
                cf_wd = claims_wd["creative_feedback"]
                self.assertEqual(cf_wd["status"], "UNKNOWN")
                self.assertTrue(cf_wd["stale_text_withheld"])
                self.assertIsNone(cf_wd["trust_stance"])
                self.assertIsNone(cf_wd["reason"])
                self.assertIsNone(cf_wd["basis"][0]["title_cn"])
                self.assertEqual(cf_wd["basis"][0]["state"], "source_withdrawn")
                # Even history entries referencing withdrawn mid_cf must mask text.
                self.assertTrue(all(h.get("text_withheld") for h in cf_wd["history"]))
                # Serialized projection must not leak withdrawn excerpt/stance/title.
                cf_dump = json.dumps(cf_wd, ensure_ascii=False)
                self.assertNotIn("短篇结构批注", cf_dump)
                self.assertNotIn("改短篇结尾时愿意先听你的直觉批注", cf_dump)
                self.assertNotIn("刚关上窗", cf_dump)
                self.assertNotIn("改短篇结尾", str(view_wd["data"]["relationship_anchors"]["partner"]["trust_by_domain"].get("creative_feedback")))
                # Unrelated craft_exchange stays SUPPORTED!
                self.assertEqual(claims_wd["craft_exchange"]["status"], "SUPPORTED")

                # Context via HTTP AND raw disk fallback (after shutting down server) must withhold stale text.
                ctx_after_wd = bridge.build_lived_turn_context(
                    profile,
                    incoming_text="这篇短篇草稿的结尾修改建议你现在怎么看？",
                )
                self.assertNotIn("改短篇结尾时愿意先听你的直觉批注", ctx_after_wd)
                self.assertNotIn("短篇结构批注", ctx_after_wd)
                self.assertIn("原依据已失效", ctx_after_wd)
                self.assertIn("挑釉色时愿意对照你记的小笔记", ctx_after_wd)
            finally:
                httpd.shutdown()
                httpd.server_close()

            # Restart / offline disk fallback check with brand new PhoneService instance + raw bridge disk path.
            svc_restarted = phone_service.PhoneService(inst, life_state_root=day_root)
            c_re, d_re = svc_restarted.v03_embodied_social(subject_view=False)
            self.assertEqual(c_re, 200)
            self.assertEqual(
                d_re["data"]["relationship_anchors"]["partner"]["trust_claims"]["creative_feedback"]["status"],
                "UNKNOWN",
            )
            self.assertEqual(
                d_re["data"]["relationship_anchors"]["partner"]["trust_claims"]["craft_exchange"]["status"],
                "SUPPORTED",
            )

            # Corrupt v03_encounters.json -> BOTH claims degrade to UNKNOWN; disk bridge fallback withholds text.
            enc_file = day_root / "phone" / "v03_encounters.json"
            saved_enc_bytes = enc_file.read_text(encoding="utf-8")
            enc_file.write_text("{not-valid-json", encoding="utf-8")
            _, v_corrupt = social_view.read_v03_embodied_social_view(
                day_root, has_subject_capability=False, now_iso=T3
            )
            c_corrupt = v_corrupt["data"]["relationship_anchors"]["partner"]["trust_claims"]
            self.assertEqual(c_corrupt["craft_exchange"]["status"], "UNKNOWN")
            self.assertTrue(c_corrupt["craft_exchange"]["stale_text_withheld"])
            self.assertNotIn("陶土釉色笔记", json.dumps(c_corrupt, ensure_ascii=False))

            ctx_disk_corrupt = bridge.build_lived_turn_context(
                profile,
                incoming_text="挑釉色和短篇修改建议怎么看？",
            )
            self.assertNotIn("挑釉色时愿意对照你记的小笔记", ctx_disk_corrupt)
            self.assertNotIn("陶土釉色笔记", ctx_disk_corrupt)

            # Missing v03_encounters.json -> fails closed, does NOT recreate file.
            enc_file.unlink()
            _, v_missing = social_view.read_v03_embodied_social_view(
                day_root, has_subject_capability=False, now_iso=T3
            )
            self.assertFalse(enc_file.exists())
            self.assertEqual(
                v_missing["data"]["relationship_anchors"]["partner"]["trust_claims"]["craft_exchange"]["status"],
                "UNKNOWN",
            )

            # Snapshot ID reuse / content mismatch: mat_0002 replaced with different content -> UNKNOWN!
            enc_doc = json.loads(saved_enc_bytes)
            for row in enc_doc["shared_materials"]:
                if row.get("material_id") == mid_craft:
                    row["title_cn"] = "被旧快照顶替的另一个标题"
                    row["excerpt_cn"] = "完全不同的另一段内容"
            enc_file.write_text(json.dumps(enc_doc, ensure_ascii=False), encoding="utf-8")
            _, v_mismatch = social_view.read_v03_embodied_social_view(
                day_root, has_subject_capability=False, now_iso=T3
            )
            craft_mm = v_mismatch["data"]["relationship_anchors"]["partner"]["trust_claims"]["craft_exchange"]
            self.assertEqual(craft_mm["status"], "UNKNOWN")
            self.assertEqual(craft_mm["invalidation_reason"], "source_content_mismatch")
            self.assertIsNone(craft_mm["trust_stance"])


if __name__ == "__main__":
    unittest.main()

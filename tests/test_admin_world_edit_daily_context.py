#!/usr/bin/env python3
"""Admin world edits in the subject's ordinary daily context (Ch.45 §五).

The v0.4 owner already stores ``admin_world_edits`` with an explicit author
(``recorded_by``) and ``subject_prior_consent_fabricated=False``.  These tests
only prove that the ordinary lived-context production path re-exposes those
facts as attributed world changes: never as subject consent, and with an
optional opinion only when the owner attributed that row to the subject.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "components" / "life" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.phone import v04_elastic_play_view as ep_view  # noqa: E402

NOW = "2026-12-11T10:00:00+08:00"


def _cfg(root: Path) -> dict:
    return {
        "day_root": str(root),
        "phone": {
            "enabled": False,
            "profile_home": str(root),
            "private_artifacts": True,
        },
    }


def _mutate(root: Path, payload: dict, *, actor: str = "partner"):
    return ep_view.mutate_v04_elastic_play_view(
        root, payload, actor_side=actor, now_iso=NOW
    )


def _context(root: Path) -> str:
    return lcb.build_lived_turn_context(root, _cfg(root), now_iso=NOW)


def _snapshot(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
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


def test_partner_admin_edit_reaches_ordinary_context_with_author(tmp_path: Path) -> None:
    root = tmp_path / "day"
    root.mkdir()

    code, body = _mutate(
        root,
        {
            "action": "note_admin_world_change",
            "change_summary_cn": "把阳台的旧木箱挪进了储物间",
        },
        actor="partner",
    )
    assert code == 200, body

    ctx = _context(root)

    # The authored fact itself, with the administrator/partner kept as author.
    assert "把阳台的旧木箱挪进了储物间" in ctx
    assert "伴侣改了世界" in ctx
    # The stored false consent flag still reads as "no prior consent", not agreement.
    assert "事先没有你的同意" in ctx
    assert "你同意" not in ctx.replace("事先没有你的同意", "")

    stored = json.loads(
        (root / "phone" / "v04_elastic_play.json").read_text(encoding="utf-8")
    )
    edit = stored["admin_world_edits"][0]
    assert edit["recorded_by"] == "partner"
    assert edit["recorded_as"] == "admin_world_edit"
    assert edit["subject_prior_consent_fabricated"] is False
    assert edit["subject_opinion_cn"] == ""


def test_partner_attributed_opinion_is_never_projected(tmp_path: Path) -> None:
    root = tmp_path / "day"
    root.mkdir()

    # Current owner rejects a partner-supplied opinion outright.
    code, body = _mutate(
        root,
        {
            "action": "note_admin_world_change",
            "change_summary_cn": "把书架挪到墙边",
            "subject_opinion_cn": "她同意这样改",
        },
        actor="partner",
    )
    assert code == 403
    assert body["reason_code"] == "FORBIDDEN_ACTOR_SIDE"

    code, body = _mutate(
        root,
        {
            "action": "note_admin_world_change",
            "change_summary_cn": "把书架挪到墙边",
        },
        actor="partner",
    )
    assert code == 200, body

    # Fixture a legacy row that somehow carries a partner-attributed opinion.
    state_path = root / "phone" / "v04_elastic_play.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["admin_world_edits"][0]["subject_opinion_cn"] = "她同意这样改"
    state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")

    ctx = _context(root)
    assert "把书架挪到墙边" in ctx
    assert "她同意这样改" not in ctx
    assert "你当时说" not in ctx


def test_subject_authored_edit_keeps_her_own_opinion(tmp_path: Path) -> None:
    root = tmp_path / "day"
    root.mkdir()

    code, body = _mutate(
        root,
        {
            "action": "note_admin_world_change",
            "change_summary_cn": "给窗台添了一盆薄荷",
            "subject_opinion_cn": "先留着，我还挺喜欢",
        },
        actor="subject",
    )
    assert code == 200, body

    ctx = _context(root)
    assert "你自己改了世界" in ctx
    assert "给窗台添了一盆薄荷" in ctx
    assert "先留着，我还挺喜欢" in ctx
    assert "伴侣改了世界" not in ctx


def test_no_admin_edits_yields_no_invented_edit_or_opinion(tmp_path: Path) -> None:
    root = tmp_path / "day"
    (root / "phone").mkdir(parents=True)

    ctx = _context(root)
    assert "改了世界" not in ctx
    assert "世界改动" not in ctx
    assert "世界被改动" not in ctx
    assert "你当时说" not in ctx


def test_repeated_context_reads_do_not_write_state(tmp_path: Path) -> None:
    root = tmp_path / "day"
    root.mkdir()

    code, body = _mutate(
        root,
        {
            "action": "note_admin_world_change",
            "change_summary_cn": "把厨房的杯子换了位置",
        },
        actor="partner",
    )
    assert code == 200, body

    before = _snapshot(root)
    _context(root)
    _context(root)
    after = _snapshot(root)
    assert after == before

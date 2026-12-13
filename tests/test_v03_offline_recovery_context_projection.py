"""Ordinary turn context may surface only owner-committed offline recovery."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for candidate in (str(ROOT), str(ROOT / "components" / "life" / "scripts")):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from chiyo_bundle import lived_context_bridge as lcb  # noqa: E402
from components.life.scripts import v03_clock_evaporation as clock  # noqa: E402

T0 = "2026-04-06T10:00:00+08:00"
T0_PLUS_2H = "2026-04-06T12:00:00+08:00"
T0_PLUS_6H = "2026-04-06T16:00:00+08:00"
T0_PLUS_6H_PLUS_1M = "2026-04-06T16:01:00+08:00"


def _cfg(root: Path) -> dict:
    return {
        "day_root": str(root),
        "phone": {
            "enabled": False,
            "profile_home": str(root),
            "private_artifacts": True,
        },
    }


def _tree_digest(root: Path) -> dict[str, tuple[int, int, str]]:
    out: dict[str, tuple[int, int, str]] = {}
    for path in sorted((root, *root.rglob("*"))):
        relative = "." if path == root else str(path.relative_to(root))
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            out[relative] = (
                int(stat.st_size),
                int(stat.st_mtime_ns),
                hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        else:
            out[relative] = (0, int(stat.st_mtime_ns), "directory-or-link")
    return out


def _settle_host_gap(root: Path) -> dict:
    code, envelope = clock.mutate_v03_clock_view(
        root,
        {"action": "advance_projection", "sync_v02": False},
        actor_side="system",
        now_iso=T0,
    )
    assert code == 200, envelope
    code, envelope = clock.mutate_v03_clock_view(
        root,
        {
            "action": "advance_projection",
            "sync_v02": False,
            "boundary_events": [
                {
                    "at_iso": T0_PLUS_2H,
                    "kind": "weather_shift",
                    "weather": "rain",
                    "window_state": "closed",
                    "note_cn": "雨势转急，窗户关上了",
                }
            ],
        },
        actor_side="system",
        now_iso=T0_PLUS_6H,
    )
    assert code == 200, envelope
    receipt = envelope["data"]["action_receipt"]
    assert receipt["kind"] == "HOST_GAP"
    assert receipt["host_gap_recorded"] is True
    assert receipt["offline_recovery_report"]["environmental_processes_settled"] is True
    return receipt


def test_settled_environment_reaches_ordinary_context_without_writes(tmp_path: Path) -> None:
    root = tmp_path / "day"
    root.mkdir()
    receipt = _settle_host_gap(root)

    # A later ordinary tick must not hide the last HOST_GAP receipt.
    code, short_advance = clock.mutate_v03_clock_view(
        root,
        {"action": "advance_projection", "sync_v02": False},
        actor_side="system",
        now_iso=T0_PLUS_6H_PLUS_1M,
    )
    assert code == 200, short_advance
    raw_state, _exists = clock.read_v03_clock_state(root)
    assert raw_state["world_clock"]["gap_receipts"][-1]["kind"] == "SHORT_ADVANCE"

    # The existing read projection exposes the owner receipt, while the normal
    # context builder reads the same persisted owner state and remains zero-write.
    status, projection = clock.read_v03_clock_view(
        root, has_subject_capability=False, now_iso=T0_PLUS_6H_PLUS_1M
    )
    assert status == 200
    assert any(
        row.get("kind") == "HOST_GAP"
        and row.get("offline_recovery_report") == receipt["offline_recovery_report"]
        for row in projection["data"]["clocks"]["world_clock"]["gap_receipts"]
    )

    before = _tree_digest(root)
    context = lcb.build_lived_turn_context(root, _cfg(root), now_iso=T0_PLUS_6H_PLUS_1M)
    after = _tree_digest(root)

    assert before == after
    assert "最近一次离线恢复（环境结算记录" in context
    assert receipt["offline_recovery_report"]["recovery_summary_cn"] in context
    assert "活动停在断点" in context
    assert "不代表角色亲历或记得停机期间" in context
    assert "认知回填" not in context or "没有认知回填" in context


def test_read_projection_default_report_is_not_settlement_evidence() -> None:
    # The read projection deliberately has a default report before a real gap;
    # only an actual committed receipt may authorize the new context cue.
    default_report = {
        "environmental_processes_settled": True,
        "character_activities_paused_at_breakpoint": True,
        "fabricated_offline_actions": 0,
        "recovery_summary_cn": "默认投影说明",
    }
    projected_clock = {
        "clocks": {
            "world_clock": {
                "host_gaps": [{"honest_blank": True}],
                "gap_receipts": [],
            }
        },
        "offline_recovery_report": default_report,
    }

    assert lcb._settled_offline_recovery_summary(projected_clock) is None
    assert lcb._settled_offline_recovery_summary(
        {"world_clock": {"host_gaps": [{"honest_blank": True}], "gap_receipts": []}}
    ) is None


def test_latest_invalid_host_gap_does_not_resurrect_an_older_report() -> None:
    valid = {
        "kind": "HOST_GAP",
        "host_gap_recorded": True,
        "offline_recovery_report": {
            "environmental_processes_settled": True,
            "character_activities_paused_at_breakpoint": True,
            "fabricated_offline_actions": 0,
            "recovery_summary_cn": "旧的环境结算摘要",
        },
    }
    invalid_latest = {
        "kind": "HOST_GAP",
        "host_gap_recorded": True,
        "offline_recovery_report": {
            "environmental_processes_settled": False,
            "character_activities_paused_at_breakpoint": True,
            "fabricated_offline_actions": 0,
            "recovery_summary_cn": "不可用的新摘要",
        },
    }
    clock_doc = {"clocks": {"world_clock": {"gap_receipts": [valid, invalid_latest]}}}

    assert lcb._settled_offline_recovery_summary(clock_doc) is None
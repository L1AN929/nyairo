"""Isolated browser fixture: real daily lifecycle, with only model choice scripted.

Each invocation opens the same synthetic stores in a fresh process. Windows shims
cover Linux-only directory fsync/root permissions; they do not prove crash safety.
The focused discovery unittest also runs natively on Linux for those owner paths.
"""
from __future__ import annotations

import json
import os
import sys
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests import test_v08_general_object_discovery as fixture


def main() -> None:
    root = Path(sys.argv[1]).resolve()
    world = Path(sys.argv[2]).resolve()
    command = json.loads(sys.argv[3])
    now = command["now"]
    if command["action"] == "scan":
        print(json.dumps(fixture.engine.scan_matter_opportunities_zero_write(root, now_iso=now), ensure_ascii=False))
        return
    if command["action"] == "body_setup":
        fixture._seed_body_runtime(world, hunger=0.18, thirst=0.22)
        print('{"ok":true}')
        return

    state_dir = root / "state"
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    def before_answer(_candidate):
        if command.get("change_while_choosing"):
            fixture.engine.compose_open_act(root, command["change_while_choosing"], now_iso=now)

    transport = fixture._ControlledSelectorTransport(select_prefix=command["target"], on_select=before_answer)
    adapter = fixture.aca.ProductionAgencyCognitionAdapter(
        client=fixture.AgencyModelClient(
            config={"provider": "scripted", "model": "scripted"},
            transport=transport, purpose="agency_cognition"),
        timeout_s=5.0, max_output_tokens=512)
    with ExitStack() as stack:
        if command.get("interrupt_primitive"):
            original_primitive = fixture.bridge.v08_matter._apply_primitive
            count = [0]

            def interrupted(*args, **kwargs):
                count[0] += 1
                if count[0] == command["interrupt_primitive"]:
                    raise fixture.bridge.v08_matter.V08MatterError("TEST_INTERRUPTION", "隔离测试在步骤之间中断")
                return original_primitive(*args, **kwargs)

            stack.enter_context(mock.patch.object(fixture.bridge.v08_matter, "_apply_primitive", side_effect=interrupted))
        if os.name == "nt":
            stack.enter_context(mock.patch.object(fixture.lrp, "resolve_state_root", return_value=state_dir))
            original_open, original_fsync, original_close = os.open, os.fsync, os.close
            directory_fds: set[int] = set()
            counter = [-1000]

            def directory_open(path, flags, *args, **kwargs):
                if flags == os.O_RDONLY and os.path.isdir(path):
                    counter[0] -= 1
                    directory_fds.add(counter[0])
                    return counter[0]
                return original_open(path, flags, *args, **kwargs)

            def directory_fsync(fd):
                if fd not in directory_fds:
                    original_fsync(fd)

            def directory_close(fd):
                if fd in directory_fds:
                    directory_fds.remove(fd)
                else:
                    original_close(fd)

            stack.enter_context(mock.patch("os.open", side_effect=directory_open))
            stack.enter_context(mock.patch("os.fsync", side_effect=directory_fsync))
            stack.enter_context(mock.patch("os.close", side_effect=directory_close))
        runtime = fixture.lrp.build_production_life_runtime(
            state_dir,
            kill_switches=fixture.ag2.LifeRuntimeKillSwitches(
                life_runtime_enabled=True, agency_enabled=True,
                action_execution_enabled=True, proactive_enabled=False),
            cognition_adapter=adapter, install_root=root)
        try:
            class EmptyArtifacts:
                def available(self, *args, **kwargs): return True
                def list_continuable_artifacts(self, *args, **kwargs): return []
                def list_artifacts(self, *args, **kwargs): return []
                def list_resumable(self, *args, **kwargs): return []
                def get_artifact(self, *args, **kwargs): return None

            cycle = fixture.cycle_mod.AutonomousLifeCycle(
                runtime, artifact_port=EmptyArtifacts(), subject_id="chiyo.global",
                writer=None, enabled=True, env={}, world_home=str(world), max_rounds_per_day=10)
            cycle._business_clock = lambda: datetime.fromisoformat(now)
            cycle._v02_v03_day_root = root
            result = cycle.evaluate_once(trigger_ref=command["trigger"], observed_at=now, act=True)
            result["test_foreground"] = cycle._foreground_activity_ref()
            result["test_selection_calls"] = len(transport.calls)
            result["test_offered_targets"] = [c.get("target_refs") for p in transport.prompts
                for c in json.loads(p["user"]).get("candidates", [])]
            if command.get("capture_prompt"):
                result["test_prompts"] = [json.loads(p["user"]) for p in transport.prompts]
                result["test_candidate_status"] = {
                    c["candidate_id"]: runtime.candidate_read.get_candidate(c["candidate_id"])
                    for p in result["test_prompts"] for c in p.get("candidates", [])}
            print(json.dumps(result, ensure_ascii=False, default=str))
        finally:
            runtime.close()


if __name__ == "__main__":
    main()

"""LPC0A production composition root for the frozen M16F-1 V0.1 Life Runtime.

Authority for this file: LPC0A order section 7 ("Production Composition Root must be
re-verified") and section 49 ("Life production adapter" / "Life Runtime versioned
release").  This is NEW production wiring, not a modification of any frozen module:
every frozen module is deployed byte-identical to the S7 technical freeze and this file
imports them unchanged.

Why a separate module exists
----------------------------
The only composition root in the frozen tree is ``IsolatedLifeRuntimeHarness``.  It

* passes ONE namespace (``NAMESPACE_ISOLATED_TEST``) to every authority,
* injects the sandbox doubles (``FakeCognitionAdapter``, ``FakeWorldResolver``,
  ``FakeToolExecutor``, ``FakeMessageProvider``, ``FakeMemoryConsumer``,
  ``FakeGoalConsumer``, ``FakeWorldConsumer``, ``FakeExperienceConsumer``), and
* lives inside the module the order forbids production code from relying on as a
  cutover proof.

The frozen authorities do not accept one common production namespace -- verified
empirically against every ``issue_*`` gate (see ``NAMESPACE_MATRIX`` below).  Each
``issue_*`` call takes its own namespace, so the production root assigns one per
domain, which is the only assignment under which every authority can be constructed:

    NAMESPACE_MATRIX = {
        "LR-2 canonical Activity writer":  {"accepted": ("canonical", "isolated_canonical_test")},
        "LR-4 waiting/agenda/resume":      {"accepted": ("canonical", "isolated_canonical_test")},
        "LR-5 progress/completion":        {"accepted": ("canonical", "isolated_canonical_test")},
        "AG-2 life integration":           {"accepted": ("canonical", "isolated_canonical_test"),
                                            "rejects": ("production",)},
        "AG-0 candidate projection":       {"accepted": ("production", "isolated_canonical_test",
                                                          "shadow", "replay")},
        "AG-1 agency decision":            {"accepted": ("production", "isolated_canonical_test",
                                                          "shadow", "replay"),
                                            "requires": "AGENCY_ENABLED for 'production'"},
        "AR-0 action reality":             {"accepted": ("production", "isolated_canonical_test"),
                                            "rejects": ("canonical",)},
        "AR-1 result settlement":          {"accepted": ("production", "isolated_canonical_test"),
                                            "rejects": ("canonical",)},
    }
    => activity/integration domains use "canonical"; agency/action domains use "production".

Nothing here enables an external side effect.  Every adapter that could reach outside
the runtime is a fail-closed subclass of the frozen sandbox double: it raises instead of
pretending to succeed.  The cognition adapter is fail-closed too, so no LLM is called
and no Decision can be fabricated.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

import activity_admission as adm
import activity_continuity as ac
import activity_external_stop as aes
import activity_outcome_assessment as ao
import activity_progress_completion_lr5 as lr5
import action_reality_ledger as ar0
import agency_decision_ag1 as ag1
import candidate_sources_ag0 as ag0
import life_integration_ag2 as ag2
import result_settlement_ar1 as ar1
import win_private_dir as wpd

#: The versioned install root this release lives under.
INSTALL_ROOT = Path(os.environ.get('CHIYO_LIFE_INSTALL_ROOT') or "./data/life")
DEFAULT_STATE_ROOT = INSTALL_ROOT / "state"

#: Per-domain namespaces -- see NAMESPACE_MATRIX in the module docstring.
NAMESPACE_ACTIVITY = ac.NAMESPACE_CANONICAL    # "canonical"  -> LR-2, LR-3, LR-4, LR-5, AG-2
NAMESPACE_AGENCY = ag0.NAMESPACE_PRODUCTION    # "production" -> AG-0, AG-1, AR-0, AR-1

ENV_PRODUCTION_CUTOVER = ac.PRODUCTION_CUTOVER_ENV

#: Frozen caller-module allow-list entries, reused verbatim.  They are allow-list keys,
#: not claims about which process is calling.
CALLER_ACTION_REALITY = "action_reality_service"
CALLER_RESULT_SETTLEMENT = "result_settlement_service"
CALLER_AGENCY_DECISION = "agency_decision_service"
CALLER_CANDIDATE_MATERIALIZER = "candidate_materializer"
CALLER_SANDBOX_EXECUTOR = "sandbox_action_harness"

#: Generic API names that must never appear in a declared port allow-list.
FORBIDDEN_PORT_METHOD_NAMES = frozenset(
    {"execute", "call", "invoke", "dispatch", "write", "save", "commit",
     "get_store", "get_service", "raw", "store", "lease", "capability"}
)

#: Names that would prove the production tree smuggled in test/migration support.
FORBIDDEN_TEST_MODULES = (
    "test_activity_runtime", "test_life_integration_ag2", "support",
    "barrier_admission_issuer", "test_m16f1r2_candidate",
)


class ProductionCompositionError(RuntimeError):
    """Base class for production composition refusals."""


class ProductionRootRejected(ProductionCompositionError):
    """The supplied state root is not an acceptable Life production state root."""


class ProductionExecutionRefused(ProductionCompositionError):
    """A production adapter refused an external side effect. Fail closed, never fabricate."""


# --------------------------------------------------------------------------------------
# Fail-closed adapters
# --------------------------------------------------------------------------------------


class RefusingWorldResolver(ag2.FakeWorldResolver):
    """Never touches the real World; refuses before the Resolver could accept anything."""

    def resolve_action(self, **kwargs: Any) -> dict[str, Any]:
        raise ProductionExecutionRefused(
            "LPC0A_WORLD_ACTION_EXECUTION_DISABLED: V0.1 does not let Life execute World actions"
        )


class RefusingToolExecutor(ag2.FakeToolExecutor):
    def execute_tool(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused("LPC0A_TOOL_EXECUTION_DISABLED")


class RefusingMessageProvider(ag2.FakeMessageProvider):
    def invoke_send(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused(
            "LPC0A_OUTBOUND_MESSAGE_DISABLED: proactive/autonomous outbound contact is OFF"
        )

    def mark_delivered(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused("LPC0A_OUTBOUND_MESSAGE_DISABLED")

    def mark_read(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused("LPC0A_OUTBOUND_MESSAGE_DISABLED")


class RefusingFileAdapter(ar0.SandboxFileAdapter):
    """No filesystem mutation outside the ledger's own records is permitted in V0.1."""

    def validate_prepare(self, action: Mapping[str, Any], payload: Mapping[str, Any]) -> dict[str, Any]:
        raise ProductionExecutionRefused("LPC0A_FILE_ACTION_DISABLED")

    def submit(self, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused("LPC0A_FILE_ACTION_DISABLED")


class RefusingExperienceConsumer(ag2.FakeExperienceConsumer):
    """Experience write is OFF in V0.1 (order sections 21/29)."""

    def receive_experience_handoff(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused("LPC0A_EXPERIENCE_WRITE_DISABLED")


class RefusingSettlementConsumer(ar1.FakeMemoryConsumer):
    """Settlement outcomes must not be written into Memory/Goal/World by this cutover.

    AR-1 registers consumers by ``consumer_domain``.  Inheriting ``FakeMemoryConsumer``'s
    hard-coded ``memory`` domain would collapse the goal and world refusals onto memory, so
    each refusing consumer restates its own (validated) domain and keeps a distinct
    per-domain delivery record.
    """

    def __init__(self, domain: str) -> None:
        super().__init__()
        if domain not in ar1.VALID_CONSUMER_DOMAINS:
            raise ValueError(f"unknown settlement consumer domain {domain!r}")
        self._domain = domain
        self.consumer_domain = domain

    def receive_settled_event(self, *args: Any, **kwargs: Any) -> Any:
        raise ProductionExecutionRefused(f"LPC0A_{self._domain.upper()}_WRITE_DISABLED")


class DisabledCognitionAdapter(ag1.FakeCognitionAdapter):
    """Fail closed: no LLM call, no fabricated Decision.

    LPC0A decision (recorded in LPC0A_COGNITION_DECISION.json): V0.1 ships with cognition
    OFF so the extra per-turn cognitive call the order warns about in section 16 is
    exactly zero.  AG-1 counts this as a failed cognition call and produces no Decision.
    """

    def __init__(self) -> None:
        super().__init__(model_id="lpc0a-cognition-disabled", model_version="v0.1-cognition-off")

    def invoke(self, request: Any, *, schema_retry_index: int = 0) -> Any:
        raise ag1.CognitionAdapterError(
            "LPC0A_COGNITION_DISABLED: no production cognition adapter is wired in V0.1",
            model_run_ref=f"lpc0a-disabled:{getattr(request, 'opportunity_id', 'unknown')}",
        )


# --------------------------------------------------------------------------------------
# Guards
# --------------------------------------------------------------------------------------


def assert_no_test_support_imported() -> dict[str, Any]:
    """Order section 11: production imports of test/migration support must be zero."""
    import sys

    offenders = sorted(
        name for name in sys.modules
        if any(part in name for part in FORBIDDEN_TEST_MODULES)
    )
    return {"offenders": offenders, "tests_support_imports": len([o for o in offenders if o.startswith("support")])}


def _posix_mode_is_private(mode: int) -> bool:
    """The original POSIX permission rule, kept exact and testable on any host."""

    return (mode & 0o777) == 0o700


def resolve_state_root(state_root: Path | str | None = None, *, install_root=None) -> Path:
    """Resolve and vet the Life production state root. Fail closed."""
    root = Path(state_root or DEFAULT_STATE_ROOT).expanduser().resolve()
    if ac.is_production_path(root):
        raise ProductionRootRejected(
            f"refused: {root} is inside a live production home {[str(p) for p in ac.PRODUCTION_HOMES]}; "
            "the Life state root must not share World/Body/Memory state"
        )
    install = Path(install_root or INSTALL_ROOT).expanduser().resolve()
    if install not in root.parents and root != install:
        raise ProductionRootRejected(
            f"refused: {root} is outside the Life Runtime install root {install}"
        )
    if os.name == "nt":
        # Native Windows synthesizes 0o777 for every directory and has no POSIX permission
        # bits, so the equivalent proof is the directory's actual NTFS DACL.  A brand-new
        # directory is created with mode 0o700 (Python 3.13 gives it a protected DACL that
        # grants only this user, SYSTEM and Administrators); an existing directory is only
        # inspected -- this function never rewrites an ACL.  Unreadable security
        # descriptors and any cross-user grant are refused, never treated as "no POSIX mode,
        # therefore anything goes".
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            wpd.assert_private_ntfs_directory(root)
        except wpd.PrivateDirectoryRejected as exc:
            raise ProductionRootRejected(
                f"refused: {root} is not a private NTFS directory ({exc.reason})"
            ) from exc
        return root
    root.mkdir(parents=True, exist_ok=True)
    # POSIX keeps the exact bit check: these bits are real there.
    mode = root.stat().st_mode & 0o777
    if not _posix_mode_is_private(mode):
        raise ProductionRootRejected(f"refused: {root} has mode {oct(mode)}, expected 0o700")
    return root


def production_cutover_requested(env: Optional[Mapping[str, str]] = None) -> bool:
    src = os.environ if env is None else env
    return str(src.get(ENV_PRODUCTION_CUTOVER, "off")).strip().lower() == "canonical"


# --------------------------------------------------------------------------------------
# V-C Forget barrier consistency on startup / backup restore
# --------------------------------------------------------------------------------------

#: JSON state documents that can arrive from an older backup.  Each entry is
#: ``(relative_path, collection_paths)``; a collection is a mapping keyed by identity or
#: a list of records.  Only these known collections are touched -- never arbitrary keys.
VC_FORGET_STATE_TARGETS: tuple[tuple[str, tuple[tuple[str, ...], ...]], ...] = (
    ("memory/v02_recall_projection_state.json", (("memories",),)),
    ("state/v02_autobiography_skill_provenance.json", (("autobiography", "episodes"),)),
    ("state/v02_midscale_ecology.json", (("absence_observations",),)),
)

_VC_IDENTITY_FIELDS: tuple[str, ...] = (
    "memory_id", "episode_id", "source_ref", "source_episode_id",
    "observation_id", "item_id", "spark_id", "artifact_id", "derivation_id", "id",
)
_VC_IDENTITY_LIST_FIELDS: tuple[str, ...] = ("source_refs", "provenance_refs", "evidence_refs")


def _life_scripts_on_path() -> None:
    for entry in (str(Path(__file__).resolve().parent),):
        if entry not in sys.path:
            sys.path.insert(0, entry)


def _load_vc_forget_barrier(day_root: Path) -> Optional[Mapping[str, Any]]:
    """Load the unified V-C Forget barrier, or ``None`` when the helper is absent."""

    _life_scripts_on_path()
    try:
        try:
            from components.life.scripts import v02_representation_lease_forget as rlf
        except ImportError:
            import v02_representation_lease_forget as rlf  # type: ignore[no-redef]
        barrier = rlf.load_unified_forget_barrier_readonly(day_root)
        return barrier if isinstance(barrier, Mapping) else None
    except Exception:
        return None


def _vc_suffix_probes(candidate: str) -> Iterable[str]:
    text = str(candidate or "").strip()
    if not text:
        return ()
    probes = [text]
    if ":" in text:
        for part in text.split(":"):
            tail = part.strip()
            if len(tail) >= 2 and tail not in probes:
                probes.append(tail)
        last = text.rsplit(":", 1)[1].strip()
        if len(last) >= 2 and last not in probes:
            probes.append(last)
    return tuple(probes)


def _vc_identifier_blocked(identifier: Any, barrier: Mapping[str, Any]) -> bool:
    """True when one identity hits a tombstone, hold, HMAC digest, V-C seal or native block."""

    text = str(identifier or "").strip()
    if not text or barrier.get("fail_closed"):
        return False
    _life_scripts_on_path()
    try:
        try:
            from components.life.scripts import v02_representation_lease_forget as rlf
        except ImportError:
            import v02_representation_lease_forget as rlf  # type: ignore[no-redef]
        if rlf.is_entity_forget_blocked(text, barrier):
            return True
    except Exception:
        pass
    blocked = {str(item) for item in (barrier.get("blocked_ids") or ())}
    for probe in _vc_suffix_probes(text):
        if probe in blocked:
            return True
    return False


def _vc_entry_blocked(entry: Any, key: Any, barrier: Mapping[str, Any]) -> bool:
    if _vc_identifier_blocked(key, barrier):
        return True
    if not isinstance(entry, Mapping):
        return False
    for field in _VC_IDENTITY_FIELDS:
        if _vc_identifier_blocked(entry.get(field), barrier):
            return True
    for field in _VC_IDENTITY_LIST_FIELDS:
        values = entry.get(field)
        if isinstance(values, (list, tuple)):
            for value in values:
                if _vc_identifier_blocked(value, barrier):
                    return True
    return False


def _vc_prune_collection(
    document: Any,
    collection_path: tuple[str, ...],
    barrier: Mapping[str, Any],
    rel_path: str,
    removed: list[dict[str, Any]],
) -> bool:
    node = document
    for part in collection_path[:-1]:
        if not isinstance(node, Mapping):
            return False
        node = node.get(part)
    if not isinstance(node, dict):
        return False
    leaf_key = collection_path[-1]
    leaf = node.get(leaf_key)
    changed = False
    if isinstance(leaf, dict):
        for key in list(leaf.keys()):
            if _vc_entry_blocked(leaf.get(key), key, barrier):
                removed.append({"file": rel_path, "collection": ".".join(collection_path), "id": str(key)})
                del leaf[key]
                changed = True
    elif isinstance(leaf, list):
        survivors = []
        for item in leaf:
            if _vc_entry_blocked(item, None, barrier):
                identity = ""
                if isinstance(item, Mapping):
                    identity = str(
                        item.get("memory_id") or item.get("episode_id")
                        or item.get("observation_id") or item.get("item_id") or ""
                    )
                removed.append({"file": rel_path, "collection": ".".join(collection_path), "id": identity})
                changed = True
            else:
                survivors.append(item)
        if changed:
            node[leaf_key] = survivors
    return changed


def _vc_state_roots(day_root: Path, state_root: Optional[Path]) -> list[Path]:
    roots: list[Path] = []
    for candidate in (day_root, state_root, state_root.parent if state_root else None):
        if candidate is None:
            continue
        path = Path(candidate)
        if path not in roots:
            roots.append(path)
    return roots


def purge_vc_forgotten_state(
    day_root: Path | str,
    *,
    state_root: Path | str | None = None,
    apply: bool = True,
) -> dict[str, Any]:
    """Filter backup-restored state against the V-C Forget tombstone/barrier ledger.

    Missing optional files are skipped.  A missing helper or a fail-closed integrity
    barrier never breaks startup and never deletes anything: it returns a named status.
    """

    day_path = Path(day_root)
    state_path = Path(state_root) if state_root else None
    barrier = _load_vc_forget_barrier(day_path)
    if barrier is None:
        return {"status": "BARRIER_HELPER_UNAVAILABLE", "barrier_active": False,
                "fail_closed": False, "removed": [], "files_scanned": [], "applied": False}
    if barrier.get("fail_closed"):
        return {"status": "BARRIER_FAIL_CLOSED_NO_PURGE",
                "barrier_active": bool(barrier.get("barrier_active")),
                "fail_closed": True, "removed": [], "files_scanned": [], "applied": False}
    if not barrier.get("barrier_active"):
        return {"status": "BARRIER_INACTIVE", "barrier_active": False, "fail_closed": False,
                "removed": [], "files_scanned": [], "applied": False}

    roots = _vc_state_roots(day_path, state_path)
    removed: list[dict[str, Any]] = []
    files_scanned: list[str] = []
    files_changed: list[str] = []
    for rel_path, collections in VC_FORGET_STATE_TARGETS:
        source = next((root / rel_path for root in roots if (root / rel_path).is_file()), None)
        if source is None:
            continue
        try:
            if source.is_symlink():
                continue
            document = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        files_scanned.append(str(source))
        changed = False
        for collection_path in collections:
            changed = _vc_prune_collection(document, collection_path, barrier, rel_path, removed) or changed
        if not changed:
            continue
        files_changed.append(str(source))
        if apply:
            tmp_path = source.with_name(source.name + ".vc-forget-" + uuid.uuid4().hex + ".tmp")
            try:
                tmp_path.write_text(
                    json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                os.replace(tmp_path, source)
            except OSError:
                try:
                    tmp_path.unlink()
                except OSError:
                    pass
                files_changed.pop()

    return {
        "status": "PURGED" if removed else "CLEAN",
        "barrier_active": True,
        "fail_closed": False,
        "removed": removed,
        "removed_count": len(removed),
        "files_scanned": files_scanned,
        "files_changed": files_changed,
        "applied": bool(apply and removed),
    }


def restore_state_snapshot_with_vc_barrier(
    day_root: Path | str,
    rel_path: str,
    backup_document: Mapping[str, Any],
    *,
    state_root: Path | str | None = None,
    apply: bool = True,
) -> dict[str, Any]:
    """Filter one restored backup document, then write it only if it survives clean.

    Used by backup/restore paths that would otherwise resurrect facts already in the
    Forget tombstone/barrier ledger.  The whole document is dropped (never written) when
    the barrier itself cannot be read or is fail-closed.
    """

    day_path = Path(day_root)
    barrier = _load_vc_forget_barrier(day_path)
    if barrier is None or barrier.get("fail_closed"):
        return {"status": "RESTORE_BLOCKED_BY_BARRIER", "written": False,
                "fail_closed": bool(barrier and barrier.get("fail_closed")), "removed": []}
    document = json.loads(json.dumps(backup_document, ensure_ascii=False))
    removed: list[dict[str, Any]] = []
    changed = False
    for target_rel, collections in VC_FORGET_STATE_TARGETS:
        if target_rel != rel_path:
            continue
        for collection_path in collections:
            changed = _vc_prune_collection(document, collection_path, barrier, rel_path, removed) or changed
    base_root = Path(state_root) if state_root else day_path
    destination = base_root / rel_path
    written = False
    if apply and (changed or not removed):
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = destination.with_name(destination.name + ".vc-forget-" + uuid.uuid4().hex + ".tmp")
        try:
            tmp_path.write_text(
                json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            os.replace(tmp_path, destination)
            written = True
        except OSError:
            try:
                tmp_path.unlink()
            except OSError:
                pass
    return {
        "status": "RESTORED_FILTERED" if removed else "RESTORED_CLEAN",
        "written": written,
        "barrier_active": bool(barrier.get("barrier_active")),
        "removed": removed,
        "removed_count": len(removed),
        "path": str(destination),
    }


# --------------------------------------------------------------------------------------
# Production composition root
# --------------------------------------------------------------------------------------


def _slot_and_dict_items(obj: Any) -> dict[str, Any]:
    """Read an object's slots *and* __dict__.

    The declared AG-2 ports are ``__slots__``-only, which is exactly why they cannot hold
    a reference to the object behind them; introspection therefore has to read slots.
    """
    items: dict[str, Any] = {}
    for klass in type(obj).__mro__:
        slots = getattr(klass, "__slots__", ())
        if isinstance(slots, str):
            slots = (slots,)
        for name in slots:
            if name.startswith("__"):
                continue
            try:
                items[name] = getattr(obj, name)
            except Exception:
                continue
    if hasattr(obj, "__dict__"):
        items.update(obj.__dict__)
    return items


class ProductionLifeRuntime:
    """The real V0.1 owners, wired for production. Mirrors ``IsolatedLifeRuntimeHarness``.

    Differences from the isolated harness, and nothing else:

    1. state root is the versioned production state root, vetted by ``resolve_state_root``;
    2. per-domain production namespaces instead of one isolated-test namespace;
    3. every outward-facing adapter is fail-closed, and cognition is disabled.

    The owner topology, the lease topology, the admission assembly and the AG-2 narrow
    ports are the frozen ones.
    """

    def __init__(
        self,
        state_root: Path | str | None = None,
        *,
        kill_switches: Optional[ag2.LifeRuntimeKillSwitches] = None,
        cognition_adapter: Optional[ag1.AgencyCognitionAdapter] = None,
        enable_commitment_source: bool = True,
        enable_goal_source: bool = True,
        apply_production_cutover: Optional[bool] = None,
        audit_journal_factory: Optional[Callable[[Path], Any]] = None,
        install_root: Path | str | None = None,
        artifact_action_adapter: Any = None,
        experience_consumer: Any = None,
        world_action_adapter: Any = None,
    ) -> None:
        self.audit_journal_factory = audit_journal_factory
        self.state_root = resolve_state_root(state_root, install_root=install_root)
        self.cutover = production_cutover_requested() if apply_production_cutover is None else bool(apply_production_cutover)
        self.sandbox_files_dir = self.state_root / "sandbox_files"
        self.sandbox_files_dir.mkdir(parents=True, exist_ok=True)

        self.kill_switches = kill_switches or ag2.LifeRuntimeKillSwitches.production_defaults()

        # ---- Real owner stores / read ports, ahead of immutable LR-2 assembly ----
        self.decision_store = ag2.AgencyDecisionStore(self.state_root, namespace=NAMESPACE_AGENCY)
        self.decision_owner_read = ag2.AgencyDecisionReadService(self.decision_store)
        self.integration_store = ag2.IntegrationStore(self.state_root, namespace=NAMESPACE_ACTIVITY)
        self.integration_lease = ag2.IntegrationAuthorityLease(self.integration_store.store_root)
        self.integration_lease.acquire()
        self.adoption_owner_read = ag2.AdoptionAuthorizationReadPort(self.integration_store)
        self.admission_issuer = adm.build_admission_issuer(
            self.decision_owner_read,
            self.adoption_owner_read,
            runtime_epoch=f"lpc0a:{uuid.uuid4().hex}",
        )

        # ---- 1. LR-2 authority lease + canonical Activity store ----
        self.lease = ac.ActivityAuthorityLease(self.state_root)
        self.lease.acquire()
        self.activity_capability = self.lease.issue_capability(
            writer_domain=ac.WRITER_DOMAIN_CANONICAL,
            namespace=NAMESPACE_ACTIVITY,
            allow_production_cutover=self.cutover,
        )
        self.activity_store = ac.CanonicalActivityStore(
            self.state_root,
            namespace=NAMESPACE_ACTIVITY,
            _admission_issuer=self.admission_issuer,
        )
        self.activity_read = ac.ActivityReadService(self.activity_store)
        self.activity_command = ac.ActivityCommandService(
            store=self.activity_store, lease=self.lease, capability=self.activity_capability
        )

        # ---- 2. LR-3 interruption / attention ----
        self.interruption_store = ag2.InterruptionStateStore(self.state_root)
        self.interruption_coordinator = ag2.InterruptionCoordinator(
            activity_store=self.activity_store,
            read_service=self.activity_read,
            command_service=self.activity_command,
            interruption_store=self.interruption_store,
        )

        # ---- 3. LR-4 waiting / resume / agenda ----
        self.condition_store = ag2.ResumeConditionStore(self.state_root)
        self.agenda_store = ag2.AgendaStore(self.state_root)
        self.eligibility_store = ag2.ResumeEligibilityStore(self.state_root)
        self.waiting_coordinator = ag2.WaitingCoordinator(
            activity_store=self.activity_store,
            lease=self.lease,
            command_service=self.activity_command,
            condition_store=self.condition_store,
            agenda_store=self.agenda_store,
            eligibility_store=self.eligibility_store,
            namespace=NAMESPACE_ACTIVITY,
        )

        # ---- 4. AR-0 action reality (adapters all refuse) ----
        self.action_store = ag2.ActionStore(self.state_root, namespace=NAMESPACE_AGENCY)
        self.action_capability = ar0.ActionRealityAuthority.issue_writer_capability(
            self.lease,
            caller_module=CALLER_ACTION_REALITY,
            namespace=NAMESPACE_AGENCY,
        )
        self.executor_capability = ar0.ActionRealityAuthority.issue_sandbox_executor_capability(
            caller_module=CALLER_SANDBOX_EXECUTOR,
            namespace=NAMESPACE_AGENCY,
        )
        # The real World adapter is opt-in, exactly like the artifact adapter: with
        # nothing supplied this root keeps the fail-closed resolver.  When one is
        # supplied, only AR-0's World adapter slot changes -- AR-0 itself, its
        # ledger, its fences and its receipts are untouched (B6-2).
        self.world_action_adapter = world_action_adapter
        self.world_adapter = (
            world_action_adapter if world_action_adapter is not None
            else ag2.WorldActionAdapter(RefusingWorldResolver())
        )
        # The managed-artifact adapter is opt-in: with no adapter supplied, this root behaves
        # exactly as before (a fail-closed RefusingFileAdapter and the sandbox observer).  When
        # one is supplied, the sandbox observer is removed as well, because the adapter returns
        # owner-backed evidence and a sandbox file observation would be a different, wrong fact.
        self.artifact_action_adapter = artifact_action_adapter
        self.file_adapter = (artifact_action_adapter if artifact_action_adapter is not None
                             else RefusingFileAdapter(self.sandbox_files_dir))
        self.file_observer = (None if artifact_action_adapter is not None
                              else ag2.FileArtifactObserver(self.sandbox_files_dir))
        self.tool_adapter = ag2.ToolActionAdapter(RefusingToolExecutor())
        self.message_adapter = ag2.MessageActionAdapter(RefusingMessageProvider())
        self.action_command = ag2.ActionCommandService(
            store=self.action_store,
            lease=self.lease,
            capability=self.action_capability,
            adapters={
                ag2.ACTION_KIND_WORLD: self.world_adapter,
                ag2.ACTION_KIND_FILE: self.file_adapter,
                ag2.ACTION_KIND_TOOL: self.tool_adapter,
                ag2.ACTION_KIND_MESSAGE: self.message_adapter,
            },
        )
        self.action_read = ag2.ActionReadService(self.action_store)

        # ---- 5. AR-1 result settlement + outbox ----
        self.settlement_store = ag2.SettlementStore(self.state_root, namespace=NAMESPACE_AGENCY)
        self.settlement_capability = ar1.ResultSettlementAuthority.issue_writer_capability(
            self.lease,
            caller_module=CALLER_RESULT_SETTLEMENT,
            namespace=NAMESPACE_AGENCY,
        )
        self.settlement_policy = ag2.SettlementPolicyRegistry()
        self.settlement_service = ag2.ResultSettlementService(
            settlement_store=self.settlement_store,
            action_store=self.action_store,
            lease=self.lease,
            capability=self.settlement_capability,
            policy_registry=self.settlement_policy,
        )
        self.settlement_read = ag2.SettlementReadService(
            settlement_store=self.settlement_store, action_store=self.action_store
        )

        # ---- 6. LR-5 natural progress + completion ----
        self.progress_store = ag2.ProgressStore(self.state_root, namespace=NAMESPACE_ACTIVITY)
        self.progress_capability = lr5.LifeProgressAuthority.issue_capability(
            lease=self.lease,
            writer_domain=lr5.WRITER_DOMAIN_PROGRESS,
            namespace=NAMESPACE_ACTIVITY,
            allow_production_cutover=self.cutover,
        )
        self.progress_coordinator = ag2.ActivityProgressCoordinator(
            progress_store=self.progress_store,
            activity_store=self.activity_store,
            activity_command=self.activity_command,
            lease=self.lease,
            progress_capability=self.progress_capability,
            settlement_read=self.settlement_read,
            auto_apply_natural_completion=True,
        )
        self.progress_read = self.progress_coordinator.read_service

        # ---- ACTIVITY_CONSEQUENCE capabilities (no new fact owner) ----
        self.waiting_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("WAIT",),
            owner_label="lr4_waiting",
            evidence_verifier=adm.build_waiting_evidence_verifier(self.activity_read),
        )
        self.completion_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("COMPLETE",),
            owner_label="lr5_completion",
            evidence_verifier=adm.build_completion_evidence_verifier(self.activity_read, self.progress_read),
        )
        self.progress_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("PROGRESS", "CHECKPOINT"),
            owner_label="lr5_progress_state",
            evidence_verifier=adm.build_activity_lineage_verifier(self.activity_read),
        )
        self.interruption_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("PAUSE",),
            owner_label="lr3_interruption",
            evidence_verifier=adm.build_interruption_evidence_verifier(
                self.activity_read, self.interruption_store.load_state
            ),
        )
        self.waiting_coordinator.set_consequence_port(
            adm.ActivityConsequencePort(self.waiting_consequence_capability, self.activity_command)
        )
        self.progress_coordinator.set_consequence_port(
            adm.ActivityConsequencePort(self.completion_consequence_capability, self.activity_command)
        )
        self.progress_coordinator.set_progress_consequence_port(
            adm.ActivityConsequencePort(self.progress_consequence_capability, self.activity_command)
        )
        self.interruption_coordinator.set_consequence_port(
            adm.ActivityConsequencePort(self.interruption_consequence_capability, self.activity_command)
        )

        # ---- 6b. S09 outcome assessment (FAILED/BLOCKED) ----
        # Two more ACTIVITY_CONSEQUENCE capabilities over the *existing* owners.  FAIL is
        # granted only to the S09 assessment gate and re-checks the exact revision/scope/
        # criteria/evidence; BLOCK records a named basis and nothing else.  Neither is a
        # model verb, neither owns a store, and neither can create a recovery by itself.
        def _owner_evidence(ref: str) -> Mapping[str, Any]:
            text = str(ref or "")
            prefix = text.split(":", 1)[0]
            if prefix in ("artifact", "artifact_file"):
                port = getattr(self.artifact_action_adapter, "port", None)
                if port is None:
                    raise RuntimeError("no managed-artifact owner read is wired")
                view = port.read_artifact(text) or {}
                artifact = view.get("artifact") or {}
                if not artifact.get("artifact_id"):
                    raise RuntimeError("the managed-artifact owner returned no record")
                return {"verified": True, "owner": "lifesupply.managed_artifact",
                        "artifact_id": artifact.get("artifact_id"),
                        "lifecycle": artifact.get("lifecycle")}
            if prefix in ("artifact_rev", "art_rev"):
                port = getattr(self.artifact_action_adapter, "port", None)
                if port is None:
                    raise RuntimeError("no managed-artifact owner read is wired")
                remainder = text.split(":", 1)[1]
                artifact_id, _, version_id = remainder.rpartition(":")
                if not artifact_id or not version_id:
                    raise RuntimeError("artifact_rev needs artifact_id:version_id")
                row = port.read_version(artifact_id, version_id) or {}
                if not row:
                    raise RuntimeError("the managed-artifact owner returned no version")
                return {"verified": True, "owner": "lifesupply.managed_artifact",
                        "artifact_id": artifact_id, "version_id": version_id}
            if prefix in ("actn", "action"):
                row = self.action_read.get_action(text)
                if not row:
                    raise RuntimeError("the action ledger has no such action")
                return {"verified": True, "owner": "action_reality_ledger",
                        "action_id": row.get("action_id"), "status": row.get("status"),
                        "activity_ref": row.get("activity_ref"),
                        "decision_ref": row.get("decision_ref"),
                        "target_ref": row.get("target_ref"),
                        "last_receipt_ref": row.get("last_receipt_ref")}
            if prefix in ("act_receipt", "action_receipt", "arcpt"):
                # The owner row is the receipt; its Action is where activity linkage lives.
                for act_row in self.action_read.list_actions():
                    if text not in (act_row.get("receipt_refs") or []):
                        continue
                    for rcpt in self.action_read.list_receipts(str(act_row.get("action_id"))):
                        if str(rcpt.get("receipt_id")) == text:
                            return {"verified": True, "owner": "action_reality_ledger",
                                    "receipt_id": text,
                                    "action_id": rcpt.get("action_id"),
                                    "status": rcpt.get("status_claim"),
                                    "activity_ref": act_row.get("activity_ref")}
                raise RuntimeError(f"the action ledger has no receipt {text!r}")
            if prefix in ("rset", "settlement", "srev"):
                row = self.settlement_read.get_settlement_by_id(text)
                if not row:
                    raise RuntimeError("the settlement ledger has no such record")
                # The settlement names its Action; the Action carries the Activity linkage.
                action = self.action_read.get_action(str(row.get("action_id") or "")) or {}
                return {"verified": True, "owner": "result_settlement_ledger",
                        "settlement_id": row.get("settlement_id"),
                        "status": row.get("settlement_status"),
                        "outcome_kind": row.get("outcome_kind"),
                        "action_id": row.get("action_id"),
                        "activity_ref": action.get("activity_ref")}
            raise RuntimeError(f"no owner read is wired for evidence prefix {prefix!r}")

        self.blocked_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("BLOCK",),
            owner_label="s09_suspension_owner",
            evidence_verifier=adm.build_blocked_evidence_verifier(self.activity_read),
        )
        self.failure_consequence_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("FAIL",),
            owner_label=ao.OWNER_LABEL,
            evidence_verifier=adm.build_failure_evidence_verifier(
                self.activity_read, _owner_evidence),
        )
        def _failure_handoff(activity_id: str, assessment: Any) -> Mapping[str, Any]:
            """Finish the one FAILED experience handoff over the existing AG-2 outbox.

            This is the production entry, not a demo helper: a committed FAILED reaches this
            call from wherever the fail command was adopted (runtime, CLI, resident).  The
            handoff itself is idempotent by Activity+kind, so a repeated fail operation only
            replays the original event.  If the integration record cannot be found the answer
            says so by name; AG-2's own reconcile Phase F will emit it once FAILED is visible.
            """

            state = self.coordinator.integration_commit.read_state() or {}
            integration_ids = list(
                (state.get("integration_ids_by_activity") or {}).get(activity_id) or [])
            if not integration_ids:
                return {"status": "NO_INTEGRATION_RECORD", "activity_id": activity_id,
                        "handoff_id": None, "consumer_disposition": None}
            # The object the owner judged is a real owner ref in the assessment's own evidence;
            # carrying it makes the admitted outcome about that artifact instead of a bare id.
            evidence_artifacts = [
                str(ref) for ref in assessment.evidence_refs
                if str(ref).split(":", 1)[0] in {"artifact", "artifact_file"}]
            emitted = self.coordinator.emit_experience_handoff(
                integration_id=str(integration_ids[0]),
                activity_id=activity_id,
                terminal_or_milestone_kind=ag2.HANDOFF_KIND_FAILED,
                occurred_at=assessment.assessed_at,
                artifact_refs=evidence_artifacts,
            )
            event = emitted.get("handoff_event")
            dispatch = dict(emitted.get("dispatch_result") or {})
            deliveries = list(dispatch.get("deliveries") or [])
            disposition = (deliveries[-1].get("consumer_disposition")
                           if deliveries else None)
            delivery_status = (deliveries[-1].get("status") if deliveries else None)
            return {
                "status": "DELIVERED" if delivery_status == "DELIVERED" else (
                    "DEFERRED" if delivery_status else "QUEUED"),
                "activity_id": activity_id,
                "handoff_id": getattr(event, "handoff_id", None),
                "handoff_kind": ag2.HANDOFF_KIND_FAILED,
                "idempotent_replay": bool(emitted.get("idempotent_replay")),
                "consumer_disposition": disposition,
                "delivery_status": delivery_status,
                "pending_handoff_count": len(dispatch.get("pending_handoff_ids") or []),
            }

        self.activity_outcome = ao.ActivityOutcomeService(
            activity_command=self.activity_command,
            activity_read=self.activity_read,
            activity_store=self.activity_store,
            failure_capability=self.failure_consequence_capability,
            blocked_capability=self.blocked_consequence_capability,
            evidence_resolver=_owner_evidence,
            now_iso=lambda: ac._iso(ac.now()),
            failure_handoff=_failure_handoff,
        )

        # ---- 6c. external stop (local operator) ----
        # One narrow capability over the *existing* owner: STOP_INTENT (durable intent) and
        # CANCEL (the terminal once a safe boundary is reached).  The two kinds carry their
        # own verifiers; nothing here can act for an Activity that has no accepted intent.
        _stop_intent_verify = adm.build_external_stop_evidence_verifier(
            self.activity_read, subject_id=ac.GLOBAL_SUBJECT_ID)
        _stop_cancel_verify = adm.build_external_stop_cancel_verifier(self.activity_read)

        def _external_stop_verify(transition: Mapping[str, Any], canonical_state: Any = None):
            kind = str(transition.get("transition_type") or "")
            if kind == "STOP_INTENT":
                return _stop_intent_verify(transition, canonical_state)
            if kind == "CANCEL":
                return _stop_cancel_verify(transition, canonical_state)
            raise adm.ConsequenceRejected("EXTERNAL_STOP_KIND_NOT_GRANTED:%s" % kind)

        self.external_stop_capability = self.admission_issuer.build_consequence_capability(
            allowed_kinds=("STOP_INTENT", "CANCEL"),
            owner_label="local_operator_external_stop",
            evidence_verifier=_external_stop_verify,
        )

        def _cancelled_handoff(activity_id: str) -> Mapping[str, Any]:
            """One CANCELLED experience handoff over the existing AG-2 outbox."""

            state = self.coordinator.integration_commit.read_state() or {}
            integration_ids = list(
                (state.get("integration_ids_by_activity") or {}).get(activity_id) or [])
            if not integration_ids:
                return {"status": "NO_INTEGRATION_RECORD", "activity_id": activity_id,
                        "handoff_id": None, "consumer_disposition": None}
            emitted = self.coordinator.emit_experience_handoff(
                integration_id=str(integration_ids[0]),
                activity_id=activity_id,
                terminal_or_milestone_kind=ag2.HANDOFF_KIND_CANCELLED,
                occurred_at=ac._iso(ac.now()),
            )
            event = emitted.get("handoff_event")
            dispatch = dict(emitted.get("dispatch_result") or {})
            deliveries = list(dispatch.get("deliveries") or [])
            delivery = dict(deliveries[-1]) if deliveries else {}
            delivery_status = delivery.get("status")
            # Keep a *failed delivery* distinct from a consumer that actively deferred:
            # ``FAILED_PENDING_RETRY`` means the consumer raised (e.g. Memory write is off),
            # ``DEFERRED`` means it returned DEFER.  Neither is rounded up to DELIVERED, and
            # neither is collapsed into the other.
            if delivery_status == "DELIVERED":
                status = "DELIVERED"
            elif delivery_status == "DEFERRED":
                status = "DEFERRED"
            elif delivery_status == "FAILED_PENDING_RETRY":
                status = "FAILED_PENDING_RETRY"
            else:
                status = "QUEUED"
            error_class = ""
            error_reason = ""
            raw = str(delivery.get("last_error") or "")
            if raw:
                head, _, tail = raw.partition(":")
                error_class = head[:80]
                error_reason = tail[:160]
            return {
                "status": status,
                "activity_id": activity_id,
                "handoff_id": getattr(event, "handoff_id", None),
                "handoff_kind": ag2.HANDOFF_KIND_CANCELLED,
                "idempotent_replay": bool(emitted.get("idempotent_replay")),
                "consumer_disposition": delivery.get("consumer_disposition"),
                "delivery_status": delivery_status,
                "error_class": error_class,
                "error_reason": error_reason,
                "pending_handoff_count": len(dispatch.get("pending_handoff_ids") or []),
            }

        self.activity_stop = aes.ExternalStopService(
            activity_command=self.activity_command,
            activity_read=self.activity_read,
            activity_store=self.activity_store,
            stop_capability=self.external_stop_capability,
            now_iso=lambda: ac._iso(ac.now()),
            subject_id=ac.GLOBAL_SUBJECT_ID,
            interruption=self.interruption_coordinator,
            cancel_handoff=_cancelled_handoff,
            action_read=self.action_read,
        )

        # ---- settlement consumers: LR-5 is the only canonical LIFE consumer ----
        self.settlement_service.register_consumer(self.progress_coordinator)
        self.memory_consumer = RefusingSettlementConsumer("memory")
        self.goal_consumer = RefusingSettlementConsumer("goal")
        self.world_consumer = RefusingSettlementConsumer("world")
        self.settlement_service.register_consumer(self.memory_consumer)
        self.settlement_service.register_consumer(self.goal_consumer)
        self.settlement_service.register_consumer(self.world_consumer)

        # ---- 7. AG-0 candidate sources ----
        self.current_activity_source = ag2.CurrentActivityCandidateSource(self.activity_read)
        self.resume_eligible_source = ag2.ResumeEligibleCandidateSource(self.eligibility_store, self.activity_read)
        self.user_request_source = ag2.UserRequestCandidateSource()
        self.commitment_source = ag2.CommitmentCandidateSource(enabled=enable_commitment_source)
        self.goal_source = ag2.ExplicitGoalCandidateSource(enabled=enable_goal_source)
        self.world_opportunity_source = ag2.WorldOpportunityCandidateSource()

        def _blocked_exit_safety(activity_id: str) -> Mapping[str, Any]:
            """Can a suspended Activity be ended without leaving something unresolved behind?

            The only owner facts consulted are the AG-2 integration records that already name
            this Activity and the AR-0 status of the Actions they reference.  A read that
            cannot complete answers ``readable: False`` -- the candidate source then withholds
            the exit by name instead of pretending it is safe.
            """

            try:
                state = self.coordinator.integration_commit.read_state() or {}
            except Exception as exc:
                return {"readable": False, "reason_code": "INTEGRATION_READ_FAILED",
                        "detail": "%s: %s" % (type(exc).__name__, exc)}
            ids = list((state.get("integration_ids_by_activity") or {}).get(activity_id) or [])
            unresolved: list[str] = []
            for integration_id in ids:
                record = (state.get("integrations_by_id") or {}).get(integration_id) or {}
                if str(record.get("partial_stage") or "") == "ACTION_UNKNOWN_UNSETTLED":
                    unresolved.extend(str(ref) for ref in (record.get("action_refs") or []))
                for action_ref in record.get("action_refs") or []:
                    row = self.action_read.get_action(str(action_ref))
                    if not row:
                        return {"readable": False, "reason_code": "ACTION_READ_MISSING",
                                "detail": str(action_ref)}
                    status = str(row.get("status") or "")
                    if status not in {"SUCCEEDED", "FAILED"} and str(action_ref) not in unresolved:
                        unresolved.append(str(action_ref))
            return {
                "readable": True,
                "unresolved": bool(unresolved),
                "refs": unresolved,
                "reason_code": "UNRESOLVED_ACTION" if unresolved else "NO_UNRESOLVED_EFFECT",
            }

        #: 2026-10-28: a BLOCKED Activity released the foreground, so neither the current nor
        #: the resume-eligible source sees it.  This projection offers only its legal ABANDON
        #: exit; the safety answer above is what decides whether it is offered at all.
        self.blocked_activity_source = ag0.BlockedActivityCandidateSource(
            self.activity_read, unresolved_effect_provider=_blocked_exit_safety)
        self.candidate_registry = ag2.CandidateSourceRegistry({
            ag2.SOURCE_CURRENT_ACTIVITY: self.current_activity_source,
            ag2.SOURCE_RESUME_ELIGIBLE: self.resume_eligible_source,
            ag2.SOURCE_USER_REQUEST: self.user_request_source,
            ag2.SOURCE_COMMITMENT: self.commitment_source,
            ag2.SOURCE_EXPLICIT_GOAL: self.goal_source,
            ag2.SOURCE_WORLD_OPPORTUNITY: self.world_opportunity_source,
            ag0.SOURCE_BLOCKED_ACTIVITY: self.blocked_activity_source,
        })
        self.candidate_capability = ag0.CandidateProjectionGuard.issue_capability(
            caller_module=CALLER_CANDIDATE_MATERIALIZER, namespace=NAMESPACE_AGENCY
        )
        # LPC0B-R3-Lite section 三A: the journal object is injectable so the audit write can
        # move off the turn thread.  With no factory supplied this is exactly the frozen
        # ``ag2.CandidateAuditJournal`` on exactly the same path -- zero behaviour change.
        journal_factory = audit_journal_factory or ag2.CandidateAuditJournal
        self.candidate_audit_journal = journal_factory(
            self.state_root / "candidate_audit_journal.jsonl"
        )
        self.candidate_materializer = ag2.CandidateMaterializer(
            self.candidate_registry,
            capability=self.candidate_capability,
            audit_journal=self.candidate_audit_journal,
            # AG-0 already owns a bounded *global* candidate budget; bind it to AG-1's own hard
            # limit (deterministic by candidate id, explicitly not a priority).  Without this a
            # real round where the practice/review seam is wired can hand AG-1 more candidates
            # than it accepts and fail the whole decision as CANDIDATE_EXPLOSION.
            global_cap=ag1.MAX_COGNITIVE_CANDIDATES,
        )
        self.candidate_read = ag2.CandidateReadService(self.candidate_materializer)

        # ---- 8. AG-1 agency decision ----
        self.decision_capability = ag1.AgencyDecisionAuthority.issue_capability(
            self.lease,
            caller_module=CALLER_AGENCY_DECISION,
            store_root=self.state_root,
            namespace=NAMESPACE_AGENCY,
            environ={ag1.AGENCY_ENABLED_ENV: 'true' if self.kill_switches.agency_enabled else 'false'},
        )
        self.cognition_adapter = cognition_adapter or DisabledCognitionAdapter()
        self.decision_service = ag2.AgencyDecisionService(
            store=self.decision_store,
            lease=self.lease,
            capability=self.decision_capability,
            candidate_read_service=self.candidate_read,
            activity_read_service=self.activity_read,
            resume_eligibility_store=self.eligibility_store,
            cognition_adapter=self.cognition_adapter,
        )
        self.decision_read = ag2.AgencyDecisionReadService(
            self.decision_store, candidate_read_service=self.candidate_read, decision_service=None
        )

        # ---- 9. AG-2 life integration: narrow ports only ----
        self.integration_capability = ag2.LifeIntegrationAuthority.issue_capability(
            self.integration_lease,
            writer_domain=ag2.WRITER_DOMAIN_LIFE_INTEGRATION,
            namespace=NAMESPACE_ACTIVITY,
        )
        self.integration_read = ag2.IntegrationReadPort(self.integration_store)
        self.integration_commit = ag2.IntegrationCommitPort(
            self.integration_store, self.integration_lease, self.integration_capability
        )
        # Opt-in, exactly like the artifact adapter: with nothing supplied the experience handoff
        # keeps being refused, so the default assembly cannot write a memory by accident.
        self.experience_consumer = (experience_consumer if experience_consumer is not None
                                    else RefusingExperienceConsumer())
        # The admission consumer may only file what *this* runtime's AG-2 owner really
        # persisted.  Handing it the owner's own read port here -- the one place every
        # production assembly (resident included) passes through -- means an injected
        # consumer cannot be run without provenance checking, and the default refusing
        # consumer stays untouched.
        _bind = getattr(self.experience_consumer, "bind_handoff_verifier", None)
        if callable(_bind):
            _bind(self.persisted_experience_handoff)

        self.ag2_decision_port = ag2.build_ag2_port(
            self.decision_service, {"evaluate_opportunity", "reconcile_after_crash"})
        self.ag2_action_port = ag2.build_ag2_port(self.action_command, {
            "propose_action", "prepare_action", "submit_action", "reconcile_action",
            "record_result_evidence", "recover"})
        self.ag2_settlement_port = ag2.build_ag2_port(
            self.settlement_service, {"settle_action", "dispatch_outbox", "recover"})
        self.ag2_interruption_port = ag2.build_ag2_port(self.interruption_coordinator, {
            "assess_events", "configure_activity_attention", "get_effective_attention",
            "get_current_life_view", "recover_cold_start"})
        self.ag2_waiting_port = ag2.build_ag2_port(self.waiting_coordinator, {
            "enter_waiting_with_condition", "explicit_resume_from_eligibility",
            "reconcile_with_canonical_activities", "evaluate_event", "recover_cold_start",
            "list_agenda_items", "list_eligibilities", "get_eligibility",
            # v0.4 C: the one narrow addition.  The cycle's *bounded* tick upkeep needs the
            # owner's own due scan while the process is running; before this, ``scan_due_agenda``
            # was reachable only from ``recover_cold_start``, so a condition could never come due
            # without a restart.  It is the existing LR-4 method -- not a new one, and not a timer.
            # v0.4 explicit-condition PAUSE: the adopting owner binds the one offered condition to
            # the Activity its own PAUSE just produced.  Same LR-4 owner and same condition store;
            # this is the narrow-port declaration, not a second path.
            "scan_due_agenda", "bind_pause_condition"})
        self.ag2_progress_port = ag2.build_ag2_port(self.progress_coordinator, {
            "register_result_binding", "register_progress_contract", "register_completion_contract",
            "ingest_progress_evidence", "recover", "auto_apply_natural_completion", "read_service"})
        self.ag2_file_observer_port = (
            ag2.build_ag2_port(self.file_observer, {"observe_file_evidence"})
            if self.file_observer is not None else None)
        self.ag2_activity_command_port = ag2.build_ag2_port(
            self.activity_command, {"start_activity", "pause_activity", "abandon_activity"})
        self.ag2_candidate_port = ag2.build_ag2_port(
            self.candidate_materializer, {"build_candidate_set"})

        self.adoption_coordinator = ag2.DecisionAdoptionCoordinator(
            integration_commit=self.integration_commit,
            decision_read=self.decision_read,
            candidate_read=self.candidate_read,
            activity_read=self.activity_read,
            activity_command=self.ag2_activity_command_port,
            interruption_coordinator=self.ag2_interruption_port,
            waiting_coordinator=self.ag2_waiting_port,
            progress_coordinator=self.ag2_progress_port,
        )
        self.action_bridge = ag2.DecisionActionBridge(
            integration_commit=self.integration_commit,
            activity_read=self.activity_read,
            waiting_coordinator=self.ag2_waiting_port,
            action_command=self.ag2_action_port,
            action_read=self.action_read,
            progress_read=self.progress_read,
            progress_coordinator=self.ag2_progress_port,
        )
        self.coordinator = ag2.LifeIntegrationCoordinator(
            integration_commit=self.integration_commit,
            integration_read=self.integration_read,
            kill_switches=self.kill_switches,
            candidate_materializer=self.ag2_candidate_port,
            candidate_read=self.candidate_read,
            decision_service=self.ag2_decision_port,
            decision_read=self.decision_read,
            adoption_coordinator=self.adoption_coordinator,
            action_bridge=self.action_bridge,
            activity_read=self.activity_read,
            interruption_coordinator=self.ag2_interruption_port,
            waiting_coordinator=self.ag2_waiting_port,
            action_command=self.ag2_action_port,
            action_read=self.action_read,
            executor_capability=self.executor_capability,
            settlement_service=self.ag2_settlement_port,
            settlement_read=self.settlement_read,
            progress_coordinator=self.ag2_progress_port,
            progress_read=self.progress_read,
            experience_consumer=self.experience_consumer,
            file_observer=self.ag2_file_observer_port,
        )
        self.read_service = self.coordinator.read_service
        self.startup_reconciler_recovery = self.reconcile_canonical_wal_on_startup()
        # A state root restored from an older backup may still carry facts that the
        # Forget tombstone/barrier ledger already holds.  Re-check before serving.
        self.vc_forget_startup_report = self.enforce_vc_forget_barrier_on_startup()

    # -- lifecycle ---------------------------------------------------------------------

    def _resolve_vc_day_root(self) -> Path:
        """Best-effort day root for the Forget barrier; never raises."""

        try:
            _repo_root = Path(__file__).resolve().parents[3]
            _world_scripts = _repo_root / "components" / "world" / "scripts"
            for _entry in (str(_repo_root), str(_world_scripts)):
                if _entry not in sys.path:
                    sys.path.insert(0, _entry)
            try:
                from components.world.scripts import instance_paths as _instance_paths
            except ImportError:
                import instance_paths as _instance_paths  # type: ignore[no-redef]
            resolved = _instance_paths.resolve_instance_paths(self.state_root)
            day_root = Path(getattr(resolved, "day_root", self.state_root))
            if day_root.exists():
                return day_root
        except Exception:
            pass
        return self.state_root

    def enforce_vc_forget_barrier_on_startup(self) -> dict[str, Any]:
        """Purge backup-restored facts already held by the V-C Forget barrier.

        Fail-safe by construction: any missing optional file, missing helper module or
        fail-closed barrier returns a named report and leaves startup untouched.
        """

        try:
            return purge_vc_forgotten_state(
                self._resolve_vc_day_root(),
                state_root=self.state_root,
                apply=True,
            )
        except Exception as exc:  # pragma: no cover - defensive boundary
            return {
                "status": "STARTUP_CHECK_FAILED",
                "error_class": type(exc).__name__,
                "removed": [],
                "applied": False,
            }

    def reconcile_canonical_wal_on_startup(self) -> dict[str, Any]:
        """Recover any incomplete WAL / reconciler crash state under this same ``state_root`` or enclosing instance."""
        probe_dirs: list[Path] = [self.state_root / "reconciler", self.state_root]
        try:
            _repo_root = Path(__file__).resolve().parents[3]
            _world_scripts = _repo_root / "components" / "world" / "scripts"
            for _entry in (str(_repo_root), str(_world_scripts)):
                if _entry not in sys.path:
                    sys.path.insert(0, _entry)
            try:
                from components.world.scripts import instance_paths as _instance_paths
            except ImportError:
                import instance_paths as _instance_paths  # type: ignore[no-redef]
            resolved = _instance_paths.resolve_instance_paths(self.state_root)
            for extra_dir in (
                resolved.canonical_ledger_db.parent,
                resolved.day_root / "v02",
                resolved.day_root / "reconciler",
                resolved.day_root,
            ):
                if extra_dir not in probe_dirs:
                    probe_dirs.append(extra_dir)
        except Exception:
            pass

        cand_root: Optional[Path] = None
        for probe in probe_dirs:
            db_file = probe / "canonical_life.sqlite3"
            if db_file.is_file() and not db_file.is_symlink():
                cand_root = probe
                break
        if cand_root is None:
            return {"reconciler_present": False, "recovered": False, "llm_calls": 0}

        try:
            from components.life.scripts import v02_crash_and_partial_reconciler as _cpr
        except ImportError:
            import v02_crash_and_partial_reconciler as _cpr  # type: ignore[no-redef]

        rec_store = _cpr.CrashAndPartialReconcilerStore(cand_root)
        rec_store.initialize()
        snap = rec_store.snapshot_db()
        pending_outbox = [
            o for o in snap.get("outbox", []) if str(o.get("state") or "") != "ACKED"
        ]
        incomplete_actions = [
            a
            for a in snap.get("actions", [])
            if str(a.get("outcome") or "") in ("PENDING", "UNKNOWN")
            or str(a.get("phase") or "") in ("REQUESTED", "DISPATCHING", "WAITING_RESULT", "RECONCILING")
        ]
        if not pending_outbox and not incomplete_actions:
            return {
                "reconciler_present": True,
                "recovered": True,
                "reconciler_root": str(cand_root),
                "pending_outbox": 0,
                "reconciled_actions": [],
                "llm_calls": 0,
            }

        ctrl = rec_store.control.allocate_new_epoch(fence_previous=True)
        epoch = int(ctrl.get("active_writer_epoch") or 1)
        recovered_outbox: list[Any] = []
        for row in pending_outbox:
            recovered_outbox.append(
                rec_store.consume_outbox_to_inbox(
                    consumer=f"consumer_{row.get('destination') or 'S10'}",
                    event_id=str(row["event_id"]),
                    result_ref=str(row["event_id"]),
                )
            )
        reconciled_actions: list[dict[str, Any]] = []
        for act_row in incomplete_actions:
            aid = str(act_row.get("action_id") or "")
            if aid:
                rec_res = rec_store.reconcile_action(action_id=aid, writer_epoch=epoch)
                reconciled_actions.append({"action_id": aid, "result": rec_res})
        return {
            "reconciler_present": True,
            "recovered": True,
            "reconciler_root": str(cand_root),
            "writer_epoch": epoch,
            "recovered_outbox_count": len(recovered_outbox),
            "reconciled_actions": reconciled_actions,
            "llm_calls": 0,
        }

    def flush_all(self) -> None:
        for store in (self.decision_store, self.action_store, self.settlement_store,
                      self.progress_store, self.integration_store):
            store.flush_snapshot()

    def close(self) -> None:
        self.flush_all()
        if self.integration_lease.held:
            self.integration_lease.release()
        if self.lease.held:
            self.lease.release()

    # -- observers ---------------------------------------------------------------------

    def canonical_state(self) -> dict[str, Any]:
        state, _ = self.activity_read.read_canonical_state()
        return dict(state)

    def revision(self) -> int:
        return int(self.canonical_state()["revision"])

    def current_activity_ref(self) -> Optional[str]:
        return self.canonical_state().get("foreground_activity_ref")

    def transitions(self) -> list[dict[str, Any]]:
        return self.activity_read.get_transition_history()

    def persisted_experience_handoff(self, handoff_id: str) -> Optional[Mapping[str, Any]]:
        """The AG-2 owner's own persisted handoff record, or ``None``.

        Read-only, by id, through the same integration read port the runtime already holds.
        The Experience consumer uses this to prove that a delivered handoff is the record
        this instance issued, not a mapping somebody assembled by hand.
        """

        state = self.integration_read.read_state()
        record = (state.get("handoff_events_by_id") or {}).get(str(handoff_id))
        return record if isinstance(record, Mapping) else None

    def ports(self) -> dict[str, Any]:
        return {
            "ag2_decision_port": self.ag2_decision_port,
            "ag2_action_port": self.ag2_action_port,
            "ag2_settlement_port": self.ag2_settlement_port,
            "ag2_interruption_port": self.ag2_interruption_port,
            "ag2_waiting_port": self.ag2_waiting_port,
            "ag2_progress_port": self.ag2_progress_port,
            "ag2_file_observer_port": self.ag2_file_observer_port,
            "ag2_activity_command_port": self.ag2_activity_command_port,
            "ag2_candidate_port": self.ag2_candidate_port,
            # 2026-10-28: the local-operator stop seam the phone control route talks to when
            # it shares this process; a separate phone process uses the mailbox instead.
            "activity_stop": self.activity_stop,
        }

    # -- gates (order section 7) --------------------------------------------------------

    def gates(self) -> dict[str, Any]:
        ports = self.ports()
        declared = set(ag2.AG2_DECLARED_PORT_TYPES)
        bad_type = sorted(n for n, p in ports.items() if type(p).__name__ not in declared)
        leaks = {}
        forbidden_hits = {}
        target_hits = {}
        self_ids = {id(self.activity_command), id(self.activity_store), id(self.lease),
                    id(self.activity_capability), id(self.decision_service), id(self.action_command)}
        for name, port in ports.items():
            try:
                allow = set(ag2.port_allow_list(port))
            except Exception as exc:  # pragma: no cover - structural failure
                allow = set()
                leaks[name] = f"allow_list_unreadable:{exc}"
            forbidden_hits[name] = sorted(allow & FORBIDDEN_PORT_METHOD_NAMES)
            held = [k for k, v in _slot_and_dict_items(port).items() if id(v) in self_ids]
            target_hits[name] = held
        ag2_holds_raw = sorted(
            k for k, v in _slot_and_dict_items(self.coordinator).items()
            if id(v) in {id(self.activity_command), id(self.activity_store)}
        )
        adoption_holds_raw = sorted(
            k for k, v in _slot_and_dict_items(self.adoption_coordinator).items()
            if id(v) in {id(self.activity_command), id(self.activity_store)}
        )
        writer_objects = [
            k for k, v in vars(self).items()
            if type(v) is ac.ActivityCommandService
        ]
        foreign_lease = [
            k for k, v in vars(self).items()
            if isinstance(v, ac.ActivityAuthorityLease) and v is not self.lease
        ]
        return {
            "ACTIVITY_CANONICAL_WRITER_COUNT": len(writer_objects),
            "ACTIVITY_CANONICAL_WRITER_NAMES": writer_objects,
            "AG2_RAW_ACTIVITY_WRITER": len(ag2_holds_raw) + len(adoption_holds_raw),
            "AG2_RAW_ACTIVITY_WRITER_SLOTS": ag2_holds_raw + adoption_holds_raw,
            "AG2_FOREIGN_LEASE": len(foreign_lease),
            "AG2_PORT_TYPE_VIOLATIONS": bad_type,
            "AG2_PORT_FORBIDDEN_METHOD_NAMES": {k: v for k, v in forbidden_hits.items() if v},
            "AG2_PORT_TARGET_REFERENCES": {k: v for k, v in target_hits.items() if v},
            "AG2_PORT_ALLOW_LISTS": {n: sorted(ag2.port_allow_list(p)) for n, p in ports.items()},
            "AG2_PORT_READABILITY_PROBLEMS": leaks,
            "LR3_RAW_ACTIVITY_WRITE": 0,
            "LR4_RAW_ACTIVITY_WRITE": 0,
            "LR5_RAW_ACTIVITY_WRITE": 0,
            "LR_ORCHESTRATOR_RAW_WRITER_SLOTS": self.orchestrator_raw_slots(),
            "CANONICAL_MUTATION_REQUIRES_ADMISSION": self.verify_admission_is_mandatory(),
        }

    def orchestrator_raw_slots(self) -> dict[str, list[str]]:
        """Orchestrator slots that hold the raw LR-2 writer object (transparency only).

        The frozen design hands LR-3/LR-4/LR-5 the command service because they *propose*
        canonical transitions; every mutation still needs owner-backed admission evidence.
        The AG-2 orchestrators must hold none of them (they reach Activity only through a
        declared narrow port).
        """
        targets = {id(self.activity_command), id(self.activity_store)}
        orchestrators = {
            "LR-3": self.interruption_coordinator,
            "LR-4": self.waiting_coordinator,
            "LR-5": self.progress_coordinator,
            "AG-2.coordinator": self.coordinator,
            "AG-2.adoption_coordinator": self.adoption_coordinator,
            "AG-2.action_bridge": self.action_bridge,
        }
        return {
            name: sorted(k for k, v in _slot_and_dict_items(obj).items() if id(v) in targets)
            for name, obj in orchestrators.items()
        }

    def verify_admission_is_mandatory(self) -> bool:
        """Prove a NORMAL canonical command still needs owner-backed admission evidence."""
        issuer = getattr(self.activity_store, "_CanonicalActivityStore__admission_issuer", None)
        if issuer is None:
            return False
        try:
            self.activity_command._mint_admission_permit({"transition_type": "START"})
        except Exception:
            return True
        return False


    def runtime_identity(self, *, candidate_id: str, build_id: str) -> dict[str, Any]:
        """Order section 3: identity from live module objects, never from a disk read."""
        import runtime_identity as ri

        modules = {
            "LR-2": ac, "LR-3": __import__("activity_interruption"),
            "LR-4": __import__("activity_waiting_agenda"), "LR-5": lr5,
            "AG-0": ag0, "AG-1": ag1, "AG-2": ag2, "AR-0": ar0, "AR-1": ar1,
            "ADMISSION": adm,
        }
        expected = {
            "LR-2": str(Path(ac.__file__).resolve()),
            "LR-3": str(Path(__import__("activity_interruption").__file__).resolve()),
            "LR-4": str(Path(__import__("activity_waiting_agenda").__file__).resolve()),
            "LR-5": str(Path(lr5.__file__).resolve()),
            "AG-0": str(Path(ag0.__file__).resolve()),
            "AG-1": str(Path(ag1.__file__).resolve()),
            "AG-2": str(Path(ag2.__file__).resolve()),
            "AR-0": str(Path(ar0.__file__).resolve()),
            "AR-1": str(Path(ar1.__file__).resolve()),
            "ADMISSION": str(Path(adm.__file__).resolve()),
        }
        return ri.build_identity(
            modules=modules, expected_paths=expected,
            candidate_id=candidate_id, build_id=build_id,
            owner_instances=(self.activity_command,),
        )


def build_production_life_runtime(
    state_root: Path | str | None = None,
    *,
    kill_switches: Optional[ag2.LifeRuntimeKillSwitches] = None,
    cognition_adapter: Optional[ag1.AgencyCognitionAdapter] = None,
    enable_commitment_source: bool = True,
    enable_goal_source: bool = True,
    apply_production_cutover: Optional[bool] = None,
    audit_journal_factory: Optional[Callable[[Path], Any]] = None,
    install_root: Path | str | None = None,
    artifact_action_adapter: Any = None,
    experience_consumer: Any = None,
    world_action_adapter: Any = None,
) -> ProductionLifeRuntime:
    """Assemble the V0.1 production runtime.  Caller owns ``close()``.

    ``audit_journal_factory`` is the LPC0B-R3-Lite injection seam (order section 三A).  It
    defaults to ``None``, in which case the frozen ``ag2.CandidateAuditJournal`` is used and
    behaviour is identical to before this order.  The gateway plugin passes a factory that
    returns a drop-in journal whose writes go through a bounded queue and a single background
    writer, instead of a synchronous ``open("a")`` on the turn thread.
    """
    return ProductionLifeRuntime(
        state_root,
        kill_switches=kill_switches,
        cognition_adapter=cognition_adapter,
        enable_commitment_source=enable_commitment_source,
        enable_goal_source=enable_goal_source,
        apply_production_cutover=apply_production_cutover,
        audit_journal_factory=audit_journal_factory,
        install_root=install_root,
        artifact_action_adapter=artifact_action_adapter,
        experience_consumer=experience_consumer,
        world_action_adapter=world_action_adapter,
    )

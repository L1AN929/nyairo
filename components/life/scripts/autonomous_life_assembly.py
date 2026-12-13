#!/usr/bin/env python3
"""B8-2: assemble the autonomous chain onto an *existing* Life runtime.

The problem
-----------
B7 and B8-1 built an ``AutonomousLifeCycle``, an ``AutonomousLifeRunner`` and three
event feeds, and the live plugin assembled none of them: it only built
``ProductionLifeRuntime``.  So ``run-once`` had no real handle, and the event door
had no caller in a real instance.

What this module does, and the rules it obeys
---------------------------------------------
* It **reuses the runtime that already holds the canonical owner lease**.  It never
  builds a second ``ProductionLifeRuntime`` for the same state root -- two of those
  would be two canonical writers, which is exactly what must not happen.  The lease
  the cycle uses is the one the supplied runtime already holds, so the existing
  Activity/Integration exclusivity *is* the mutual exclusion; nothing extra is
  invented unless that turns out to be insufficient.
* It resolves ``supply socket``, ``subject`` and the artifact grant from the
  instance's own configuration.  It never hardcodes one and never invents a
  permission.
* When a required piece is missing it returns ``BLOCKED`` **with the specific
  reason**.  It never returns a fake success, and it never degrades into
  ``NO_CYCLE``-as-OK.
* Autonomous execution stays **off** until the operator enables it.  Chat, Shadow
  and the read-only projection are untouched by anything here.
"""
from __future__ import annotations

import hashlib
import inspect
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

BLOCKED = "BLOCKED"
READY = "READY"

#: Accepted environment names for the three facts that must come from the profile.
#: More than one name is accepted because the plugin, the setup tool and the
#: isolated harnesses each already spell them slightly differently; accepting all
#: three is cheaper than renaming a shipped configuration.
SUPPLY_SOCKET_ENV = ("CHIYO_NATIVE_LIFE_SUPPLY_SOCKET", "LIFE_SUPPLY_SOCKET",
                     "CHIYO_LIFE_SUPPLY_SOCKET")
SUPPLY_SUBJECT_ENV = ("CHIYO_NATIVE_LIFE_SUPPLY_SUBJECT", "NYA02_SUBJECT",
                      "CHIYO_LIFE_SUPPLY_SUBJECT")
ARTIFACT_GRANT_ENV = ("CHIYO_LIFE_SUPPLY_ARTIFACT_GRANT", "NYA02_ARTIFACT_GRANT",
                      "LIFE_SUPPLY_ARTIFACT_GRANT")


def _first(environment: Mapping[str, str], names: tuple[str, ...]) -> Optional[str]:
    for name in names:
        value = str(environment.get(name) or "").strip()
        if value:
            return value
    return None


def load_model_env_file(environment: Any = None, *, path: Optional[str] = None) -> dict[str, Any]:
    """Fill ``NYA02_MODEL_*`` from a 0600 file, so the key never sits on a command line.

    A key handed over as ``env VAR=... python3`` is world-readable in ``ps``; a 0600 file the
    service identity owns is not.  A value already present in the environment wins, so an
    operator who exported one deliberately is never overridden.
    """

    env = os.environ if environment is None else environment
    target = path or str(env.get("NYA02_MODEL_ENV_FILE") or "").strip()
    if not target:
        return {}
    try:
        text = Path(target).read_text(encoding="utf-8")
    except OSError:
        return {}
    loaded: dict[str, Any] = {}
    for line in text.splitlines():
        name, _, value = line.partition("=")
        name, value = name.strip(), value.strip()
        if name.startswith("NYA02_MODEL_") and value and not env.get(name):
            env[name] = value
            loaded[name] = True
    return loaded


def resolve_supply_configuration(environment: Mapping[str, str]) -> dict[str, Any]:
    """The three facts, or a named list of what is missing."""

    socket = _first(environment, SUPPLY_SOCKET_ENV)
    subject = _first(environment, SUPPLY_SUBJECT_ENV)
    grant = _first(environment, ARTIFACT_GRANT_ENV)
    missing = []
    if not socket:
        missing.append(SUPPLY_SOCKET_ENV[0])
    if not subject:
        missing.append(SUPPLY_SUBJECT_ENV[0])
    if not grant:
        missing.append(ARTIFACT_GRANT_ENV[0])
    return {"supply_socket": socket, "subject_id": subject, "artifact_grant_id": grant,
            "missing": missing}


#: The World's own configuration names.  A profile that carries neither of these has no World
#: service, and the feed is then recorded UNAVAILABLE instead of being invented.
WORLD_SOCKET_ENV = "WORLD_BODY_SOCKET"
WORLD_BRIDGE_DIR_ENV = "NYAIRO_WORLD_BRIDGE_DIR"


#: W05R: the hard *request* ceilings.  These count every HTTP attempt -- a decision, a
#: content generation and a schema retry -- against both a UTC day and one run window.
ENV_REQUEST_UTC_DAY_MAX = "CHIYO_AUTONOMOUS_MAX_TOTAL_REQUESTS_PER_UTC_DAY"
ENV_REQUEST_RUN_WINDOW_MAX = "CHIYO_AUTONOMOUS_MAX_TOTAL_REQUESTS_PER_RUN_WINDOW"
ENV_RUN_ID = "CHIYO_AUTONOMOUS_RUN_ID"
ENV_NEW_RUN_WINDOW = "CHIYO_AUTONOMOUS_NEW_RUN_WINDOW"
#: 07 章 §四"24 调用 / 50k tokens 双上限"的 token 一侧宿主旋钮。缺省（不设）即启用
#: 设计值 ``DEFAULT_DAILY_TOKEN_BUDGET``；显式 ``0`` / ``off`` / ``none`` / ``false``
#: 关闭该维度（调用计数与 token 记账照常，只是不设 token 上限）。
ENV_REQUEST_DAILY_TOKEN_BUDGET = "CHIYO_AUTONOMOUS_DAILY_TOKEN_BUDGET"


def _int_env(environment: Mapping[str, str], name: str) -> Optional[int]:
    raw = str(environment.get(name) or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def _daily_token_budget(environment: Mapping[str, str]) -> Optional[int]:
    """07 章 §四：生产默认启用 50k 日 token 上限，宿主旋钮只做减档或关闭。

    缺省（env 未设）返回设计值 ``DEFAULT_DAILY_TOKEN_BUDGET``；``0``/``off``/``none``/
    ``false`` 显式关闭（``None``，语义与 ``utc_day_max=None`` 一致：不设该维度上限，
    记账照常）；其余非负整数按字面生效。一个解析不出的上限拒绝启动而不是静默变成
    "没上限"——那是预算边界上最不能做的替换。
    """

    from life_request_budget import DEFAULT_DAILY_TOKEN_BUDGET

    raw = str(environment.get(ENV_REQUEST_DAILY_TOKEN_BUDGET) or "").strip()
    if not raw:
        return DEFAULT_DAILY_TOKEN_BUDGET
    if raw.lower() in {"0", "off", "none", "false"}:
        return None
    try:
        value = int(raw)
    except ValueError:
        raise ValueError("%s must be a non-negative int (or 0/off to disable), got %r"
                         % (ENV_REQUEST_DAILY_TOKEN_BUDGET, raw)) from None
    if value < 0:
        raise ValueError("%s must be a non-negative int, got %r"
                         % (ENV_REQUEST_DAILY_TOKEN_BUDGET, raw))
    return value or None


def wake_ticket_est_total(day_root: Path | str) -> Optional[int]:
    """07 章 §二→§四 的接缝读数：当期 wake 票 ``est_tokens`` 合计（只读、零写入）。

    读 runtime-migration 投影的 ``wake_coalescer.wake_tickets_summary``。读不到
    （模块不在路径上、状态不存在、票账为空、内容损坏）一律 ``None``——``None`` 在
    ``reserve(est_tokens=...)`` 里恰好落到保守常数
    ``DEFAULT_CONSERVATIVE_TOKEN_RESERVATION``，绝不猜一个更大的数。
    """

    try:
        try:
            import v02_runtime_governance_migration as rm_engine
        except ImportError:
            from components.life.scripts import (
                v02_runtime_governance_migration as rm_engine)
        projection = rm_engine.project_v02_runtime_migration(Path(day_root))
        summary = ((projection.get("wake_coalescer") or {})
                   .get("wake_tickets_summary") or {})
        total = summary.get("est_tokens_total")
        if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
            return None
        return int(total)
    except Exception:
        return None


def _wake_ticket_day_root(state_root: Path | str) -> Optional[Path]:
    """wake 票账所在的实例日根（``<instance>/phone/`` 持有 ``v02_runtime_migration.json``）。

    沿用 ``v02_v03_daily_loop_bridge.resolve_day_and_life_roots`` 的两套既有布局解析；
    解析不出 ``phone/`` 目录就 ``None``——票 est 是 best-effort 增益，找不到票账就按
    保守常数计，绝不为它发明一种新布局。
    """

    try:
        try:
            import v02_v03_daily_loop_bridge as vbridge
        except ImportError:
            from components.life.scripts import v02_v03_daily_loop_bridge as vbridge
        inst_root, _life_root = vbridge.resolve_day_and_life_roots(Path(state_root))
    except Exception:
        inst_root = Path(state_root)
    if (inst_root / "phone").is_dir():
        return inst_root
    return None


class WakeTicketEstimateRequestBudget:
    """生产装配的预算出口：把当期 wake 票 est 合计喂进每一次 ``reserve``。

    07 章 §四的接线点：``BudgetedCognitionAdapter`` / ``BudgetedModelClient`` 在 HTTP
    边界调用 ``reserve(kind)``（不带 est），本包装在那同一跳把当前票账的
    ``wake_tickets_summary.est_tokens_total``（无票/读不到 → 保守常数）补进
    ``est_tokens``。除 ``reserve`` 外全部转发给内层 ``LifeRequestBudget``——包括
    属性**写**（resident 的段上限 ``requests.utc_day_max = ...`` 必须落到真实账本
    上）：视图、检查、failstop、attempt_guard 的语义零改动。
    """

    def __init__(self, inner: Any,
                 *, est_reader: Optional[Callable[[], Optional[int]]] = None) -> None:
        object.__setattr__(self, "_inner", inner)
        object.__setattr__(self, "_est_reader", est_reader)

    def reserve(self, kind: Any = None, *, est_tokens: Optional[int] = None,
                now: Any = None) -> dict[str, Any]:
        if est_tokens is None and self._est_reader is not None:
            est_tokens = self._est_reader()
        args = () if kind is None else (kind,)
        return self._inner.reserve(*args, est_tokens=est_tokens, now=now)

    def __getattr__(self, name: str) -> Any:
        return getattr(object.__getattribute__(self, "_inner"), name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
        else:
            setattr(object.__getattribute__(self, "_inner"), name, value)


def request_budget(environment: Mapping[str, str], state_root: Path | str) -> Any:
    """The persisted request budget for this instance, or ``None`` when unconfigured.

    ``None`` means "this profile sets no request ceiling at all", which is a *stated*
    configuration rather than a silent fallback: the one-day entry always writes both
    ceilings into the instance, so a real run cannot end up here by accident.

    A window is opened the first time an identity is seen, and a plain restart carrying
    the same identity continues it.  A *new* identity is refused unless the caller
    explicitly asked for a new window, so restarting cannot mint a fresh allowance.

    07 章 §四：with the call ceilings in place the returned budget also carries the
    daily token dimension -- ``daily_token_budget`` defaults to the design value 50000
    (``ENV_REQUEST_DAILY_TOKEN_BUDGET`` lowers, disables or raises it), and every
    ``reserve`` is charged the *current* wake-ticket ``est_tokens`` sum (the
    conservative constant when no tickets are readable), so a persisted wake batch's
    estimated cost lands in the same ledger the call ceiling keeps.
    """

    from life_request_budget import DEFAULT_DAILY_TOKEN_BUDGET, LifeRequestBudget

    day_max = _int_env(environment, ENV_REQUEST_UTC_DAY_MAX)
    window_max = _int_env(environment, ENV_REQUEST_RUN_WINDOW_MAX)
    if day_max is None and window_max is None:
        return None
    token_budget = _daily_token_budget(environment)
    run_id = str(environment.get(ENV_RUN_ID) or "").strip() or (
        "run:" + hashlib.sha256(str(state_root).encode("utf-8")).hexdigest()[:16])
    budget = LifeRequestBudget(Path(state_root), utc_day_max=day_max,
                               run_window_max=window_max, run_id=run_id,
                               daily_token_budget=token_budget,
                               failstop=str(environment.get("NYA02_BOUNDED_FAILSTOP") or "") == "1",
                               request_deadline=environment.get("NYA02_REQUEST_DEADLINE"))
    allow_new = str(environment.get(ENV_NEW_RUN_WINDOW) or "").strip().lower() in {
        "1", "true", "yes", "on"}
    budget.ensure_window(allow_new=allow_new)
    # 07 章 §四 生产接线：每一次 reserve 的 est 由当期票合计供给（无票 → 保守常数）。
    # 票账日根解析不出就完全跳过读数——保守常数路径与今天的行为逐字节一致。
    day_root = _wake_ticket_day_root(state_root)
    est_reader = (lambda: wake_ticket_est_total(day_root)) if day_root is not None else None
    return WakeTicketEstimateRequestBudget(budget, est_reader=est_reader)


#: D (life-v1): the explicit work binding and the World/Body read seam.  The work artifact is
#: *named*, never picked by recency: a private-items document (or any other newer artifact)
#: must never be mistaken for the work being continued.
WORK_ARTIFACT_ENV = "CHIYO_LIFE_WORK_ARTIFACT_ID"
READING_ARTIFACT_ENV = "CHIYO_LIFE_READING_ARTIFACT_ID"
PRIVATE_ITEMS_ARTIFACT_ENV = "CHIYO_LIFE_PRIVATE_ITEMS_ARTIFACT_ID"
WORLD_HOME_ENV = ("CHIYO_WORLD_HOME", "HERMES_HOME")


def resolve_artifact_bindings(environment: Mapping[str, str]) -> dict[str, Optional[str]]:
    """The three explicitly bound artifacts of this instance (work / reading / private items)."""

    def _get(name: str) -> Optional[str]:
        value = str(environment.get(name) or "").strip()
        return value or None

    return {"work_artifact_id": _get(WORK_ARTIFACT_ENV),
            "reading_artifact_id": _get(READING_ARTIFACT_ENV),
            "private_items_artifact_id": _get(PRIVATE_ITEMS_ARTIFACT_ENV)}


def resolve_work_artifact_id(environment: Mapping[str, str]) -> Optional[str]:
    """The artifact this instance continues, or ``None`` (then the port picks the newest)."""

    value = str(environment.get(WORK_ARTIFACT_ENV) or "").strip()
    return value or None


def _load_module_by_path(name: str, path: Path) -> Any:
    """Load one module from an explicit file, for the copies that are not on ``sys.path``."""

    import importlib.util

    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load %s from %s" % (name, path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def resolve_body_port(environment: Mapping[str, str]) -> dict[str, Any]:
    """The real World/Body read port, or a named reason there is none.

    ``READY`` means a real ``WorldBodyReadPort`` was built over the instance's own gateway
    socket.  Everything else returns no port plus a reason, and A's situation view then
    reports the body column UNKNOWN -- it never invents a healthy body.
    """

    env = dict(environment or {})
    socket_path = str(env.get(WORLD_SOCKET_ENV) or "").strip()
    if not socket_path:
        return {"port": None, "status": "UNAVAILABLE", "reason": "BODY_SEAM_NOT_CONFIGURED",
                "detail": "no %s in this profile" % WORLD_SOCKET_ENV}
    try:
        here = str(Path(__file__).resolve().parent)
        bridge = (str(env.get(WORLD_BRIDGE_DIR_ENV) or "").strip()
                  or str(Path(__file__).resolve().parents[2] / "world" / "service" / "bridge"))
        integration = str(Path(__file__).resolve().parents[2] / "native" / "integration")
        for entry in (here, bridge, integration):
            if entry and entry not in sys.path:
                sys.path.insert(0, entry)
        import world_body_client as wbc

        try:
            from world_body_read_port import WorldBodyReadPort
        except ImportError:
            WorldBodyReadPort = _load_module_by_path(
                "assembly_world_body_read_port",
                Path(integration) / "world_body_read_port.py").WorldBodyReadPort
        client = wbc.WorldBodyClient(socket_path=socket_path, mode=wbc.MODE_CANONICAL,
                                     read_retries=0)
    except Exception as exc:
        return {"port": None, "status": "UNAVAILABLE", "reason": "BODY_PORT_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    return {"port": WorldBodyReadPort(client), "status": "READY", "reason": "",
            "socket": socket_path}


def resolve_research_service(port: Any, environment: Mapping[str, str]) -> dict[str, Any]:
    """B's ``ResearchWorkspaceService`` over *this* instance's owner port, or a named reason.

    ``READY`` means the real service object was built by B's own factory
    (``research_from_env``) from the same environment the private-project service uses.  Every
    other answer carries no service at all, so the cycle offers no research option and creates
    nothing -- there is deliberately no stand-in store, because a local copy of the research
    library would be a second place where "her work" could live.
    """

    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import research_work_context as rwc
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE", "reason": "RESEARCH_SEAM_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    module = rwc.research_module()
    if module is None:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "RESEARCH_SERVICE_NOT_IN_TREE",
                "detail": "no research_workspace_service module on the life scripts path"}
    factory = getattr(module, "research_from_env", None)
    if not callable(factory):
        return {"service": None, "status": "UNAVAILABLE", "reason": "RESEARCH_FACTORY_MISSING",
                "detail": "research_workspace_service.research_from_env is absent"}
    env = dict(environment or {})
    # The two non-project artifacts this instance already binds.  The research workspace reads its
    # own names for them, so they are handed over here (compose only -- the meaning stays B's): the
    # reading material is listed as *read-only material* and the private-items document is never
    # scanned as either material or research.
    bindings = resolve_artifact_bindings(env)
    if bindings.get("reading_artifact_id"):
        env.setdefault("NYAIRO_LIFE_READING_ARTIFACT_ID", str(bindings["reading_artifact_id"]))
    if bindings.get("private_items_artifact_id"):
        env.setdefault("NYAIRO_LIFE_PRIVATE_ITEMS_ARTIFACT_ID",
                       str(bindings["private_items_artifact_id"]))
    try:
        # The documented signature is ``research_from_env(port, env)``; a factory that only takes
        # the environment is accepted too, so the seam never guesses wrong about the arity.
        positional = 0
        try:
            positional = len([p for p in inspect.signature(factory).parameters.values()
                              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        except (TypeError, ValueError):
            positional = 2
        service = factory(port, env) if positional >= 2 else factory(env)
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE", "reason": "RESEARCH_FROM_ENV_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, str(exc)[:160])}
    if service is None:
        return {"service": None, "status": "UNAVAILABLE", "reason": "RESEARCH_FROM_ENV_REFUSED",
                "detail": "the research factory answered with no service"}
    return {"service": service, "status": "READY", "reason": "",
            "service_type": type(service).__name__}

def resolve_practice_service(port: Any, environment: Mapping[str, str]) -> dict[str, Any]:
    """B's ``PersonalPracticeService`` over *this* instance's owner port, or a named reason.

    ``READY`` means the real service object was built by B's own factory (``practice_from_env``)
    from the same environment the private-project service uses -- which is also where A's Memory
    service comes from, so a review can only ever cite experiences this instance can recall.
    Every other answer carries no service at all: no review option is offered, no method is named
    and nothing can be written.  There is deliberately no stand-in workspace.
    """

    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import life_practice_context as lpc
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE", "reason": "PRACTICE_SEAM_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    module = lpc.practice_module()
    if module is None:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "PRACTICE_SERVICE_NOT_IN_TREE",
                "detail": "no personal_practice_service module on the life scripts path"}
    factory = getattr(module, "practice_from_env", None)
    if not callable(factory):
        return {"service": None, "status": "UNAVAILABLE", "reason": "PRACTICE_FACTORY_MISSING",
                "detail": "personal_practice_service.practice_from_env is absent"}
    env = dict(environment or {})
    try:
        # The documented signature is ``practice_from_env(port, env)``; a factory that only takes
        # the environment is accepted too, so the seam never guesses wrong about the arity.
        positional = 0
        try:
            positional = len([p for p in inspect.signature(factory).parameters.values()
                              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        except (TypeError, ValueError):
            positional = 2
        service = factory(port, env) if positional >= 2 else factory(env)
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE", "reason": "PRACTICE_FROM_ENV_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, str(exc)[:160])}
    if service is None:
        return {"service": None, "status": "UNAVAILABLE", "reason": "PRACTICE_FROM_ENV_REFUSED",
                "detail": "the practice factory answered with no service"}
    return {"service": service, "status": "READY", "reason": "",
            "service_type": type(service).__name__}



def resolve_sharing_service(environment: Mapping[str, str], *, subject_id: Any = None,
                            grant_id: Any = None) -> dict[str, Any]:
    """B's ``LifeSharingService`` (`sharing_from_env`), or a named reason there is none.

    ``READY`` means B's own factory built the service over the *same* owner bindings the
    private-project service uses, so a share is an artifact of this instance and its local inbox
    is this instance's inbox.  Every other answer carries no service at all: no draft is offered
    and nothing can be delivered, because a stand-in inbox would be a second owner.

    The three bindings (socket / workspace / subject + artifact grant) come from the environment,
    which is where the instance records them.  ``subject_id`` / ``grant_id`` are the caller's own
    facts for the same instance and only fill a spelling the environment does not carry -- the
    owner's own env names are used, never a new one.
    """

    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import life_sharing_context as lsc
    except Exception as exc:  # noqa: BLE001 - a seam that cannot be built is reported
        return {"service": None, "status": "UNAVAILABLE", "reason": "SHARING_SEAM_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    env = {str(key): str(value) for key, value in (environment or {}).items()}
    if subject_id and not any(env.get(name) for name in
                              ("NYAIRO_LIFE_SUBJECT", "CHIYO_LIFE_SUPPLY_SUBJECT",
                               "LIFE_SUPPLY_SUBJECT")):
        env["NYAIRO_LIFE_SUBJECT"] = str(subject_id)
    if grant_id and not any(env.get(name) for name in
                            ("NYAIRO_ARTIFACT_GRANT", "NYA02_ARTIFACT_GRANT",
                             "CHIYO_LIFE_SUPPLY_ARTIFACT_GRANT", "LIFE_SUPPLY_ARTIFACT_GRANT")):
        env["NYAIRO_ARTIFACT_GRANT"] = str(grant_id)
    service, reason = lsc.service_from_env(env)
    if service is None:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": reason or "SHARING_SERVICE_UNAVAILABLE", "detail": ""}
    return {"service": service, "status": "READY", "reason": "",
            "service_type": type(service).__name__}


def resolve_situation_source(environment: Mapping[str, str], *, home: Any = None) -> dict[str, Any]:
    """A's situation reader (``life_situation_view.LifeSituationView``), or a named reason.

    The subject is the *canonical* Life subject (the Body is the global subject's body); the
    Supply workspace subject is a different concept and is deliberately not passed here.
    """

    try:
        import life_situation_view as lsv
    except Exception as exc:
        return {"source": None, "status": "UNAVAILABLE", "reason": "SITUATION_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    env = dict(environment or {})
    world_home = str(home or "").strip() or str(_first(env, WORLD_HOME_ENV) or "").strip()
    if not world_home or not Path(world_home).is_dir():
        return {"source": None, "status": "UNAVAILABLE", "reason": "WORLD_HOME_NOT_BOUND",
                "detail": "no %s directory in this profile" % WORLD_HOME_ENV[0]}
    body = resolve_body_port(env)
    try:
        source = lsv.LifeSituationView(home=world_home, body_port=body["port"])
    except Exception as exc:
        return {"source": None, "status": "UNAVAILABLE", "reason": "SITUATION_WIRING_REFUSED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    return {"source": source, "status": "READY", "reason": "", "home": world_home,
            "body_seam": body["status"], "body_seam_reason": body["reason"]}


def resolve_claims_service(environment: Mapping[str, str], *,
                           subject_id: Optional[str] = None) -> dict[str, Any]:
    """The S03 current-claim aggregate, or a named reason there is none.

    Only an *explicitly bound* database is used (``CHIYO_S03_CLAIMS_DB``, written by
    a new-root prepare).  An old root has no such binding and stays exactly as it
    was: no file is created here, no empty aggregate is invented.
    """

    env = dict(environment or {})
    path = str(_first(env, ("CHIYO_S03_CLAIMS_DB", "NYAIRO_S03_CLAIMS_DB")) or "").strip()
    if not path:
        return {"service": None, "status": "UNBOUND", "reason": "S03_CLAIMS_NOT_BOUND",
                "detail": "no CHIYO_S03_CLAIMS_DB in this profile"}
    if not Path(path).exists():
        return {"service": None, "status": "UNAVAILABLE", "reason": "S03_CLAIMS_NOT_FOUND",
                "path": path}
    subject = str(subject_id or _first(env, ("NYAIRO_LIFE_SUBJECT", "NYA02_SUBJECT"))
                  or "").strip()
    if not subject:
        return {"service": None, "status": "UNAVAILABLE", "reason": "S03_SUBJECT_MISSING",
                "path": path}
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import s03_claims
        service = s03_claims.S03ClaimService(path, subject=subject)
    except Exception as exc:  # an unreadable aggregate is reported, never faked
        return {"service": None, "status": "UNAVAILABLE", "reason": "S03_CLAIMS_UNREADABLE",
                "detail": "%s: %s" % (type(exc).__name__, exc), "path": path}
    return {"service": service, "status": "READY", "reason": "", "path": path,
            "subject_id": subject}


def resolve_world_provider(environment: Mapping[str, str], *,
                           bridge_dir: Optional[str] = None,
                           clock: Any = None) -> dict[str, Any]:
    """The World observation seam, or a named reason there is none.

    ``READY`` means a real provider was built *and* the World answered a bounded status read.
    Everything else returns no provider plus a reason, so the caller records the feed as
    ``UNAVAILABLE`` rather than pretending the World was consulted.  Nothing here guesses an
    opportunity: an unreadable World yields nothing at all.
    """

    env = dict(environment or {})
    configured = bool(str(env.get(WORLD_SOCKET_ENV) or "").strip()
                      or str(env.get(WORLD_BRIDGE_DIR_ENV) or "").strip()
                      or bridge_dir)
    if not configured:
        return {"provider": None, "status": "UNAVAILABLE", "reason": "WORLD_NOT_CONFIGURED",
                "detail": "no %s and no %s in this profile"
                          % (WORLD_SOCKET_ENV, WORLD_BRIDGE_DIR_ENV)}
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        from world_action_bridge_adapter import (
            WorldBridgeResolver, discover_bridge_dir, ensure_bridge_on_sys_path,
        )
        import world_move_opportunity_source as wmos
    except Exception as exc:
        return {"provider": None, "status": "UNAVAILABLE",
                "reason": "WORLD_ADAPTER_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}

    directory = (bridge_dir or str(env.get(WORLD_BRIDGE_DIR_ENV) or "").strip()
                 or discover_bridge_dir())
    if not directory:
        return {"provider": None, "status": "UNAVAILABLE", "reason": "WORLD_BRIDGE_NOT_FOUND",
                "detail": "set %s to <repo>/components/world/service/bridge"
                          % WORLD_BRIDGE_DIR_ENV}
    text = str(directory)
    try:
        ensure_bridge_on_sys_path(directory)
        import action_intent as world_action_intent
        import world_body_client as wbc
        client = WorldBridgeResolver(environment=env, bridge_dir=directory).client
        status = client.get_status()
    except Exception as exc:
        return {"provider": None, "status": "UNAVAILABLE", "reason": "WORLD_UNREACHABLE",
                "detail": "%s: %s" % (type(exc).__name__, exc), "bridge_dir": text}

    ready = (getattr(status, "outcome", None) == wbc.OK
             and bool((getattr(status, "data", None) or {}).get("ready")))
    if not ready:
        return {"provider": None, "status": "UNAVAILABLE", "reason": "WORLD_NOT_READY",
                "detail": "status=%s" % (getattr(status, "outcome", None),),
                "bridge_dir": text}
    # ``clock`` is the round's own instant (the compressed-demo business clock, when one is
    # active).  It anchors both the opportunity validity window and the place-schedule read to
    # the same domain the Life round and the candidate set use; with ``None`` the provider keeps
    # reading the real wall clock, exactly as before.
    provider = wmos.WorldMoveOpportunityProvider(
        client=client, action_intent=world_action_intent, bridge_dir=text,
        environment=env, world_home=_first(env, WORLD_HOME_ENV),
        now=clock, observed_now=clock)
    return {"provider": provider, "status": "READY", "reason": "", "bridge_dir": text}


def _model_config(environment: Mapping[str, str]) -> Any:
    """The instance's own provider, resolved once for both the decision and the writing."""

    try:
        from profile_model_config import describe_model_config, load_configured_model_config
    except Exception:
        return None
    config = None
    base_url = str(environment.get("NYA02_MODEL_BASE_URL") or "").strip()
    model = str(environment.get("NYA02_MODEL_NAME") or "").strip()
    key = str(environment.get("NYA02_MODEL_API_KEY") or "").strip()
    if base_url and model and key:
        config = {"provider": environment.get("NYA02_MODEL_PROVIDER") or "custom",
                  "model": model, "base_url": base_url.rstrip("/"), "api_key": key,
                  "key_env": "NYA02_MODEL_API_KEY", "api_key_present": True}
    if config is None:
        try:
            config = load_configured_model_config(
                hermes_home=environment.get("NYA02_PROFILE_HOME")
                or environment.get("CHIYO_PROFILE_HOME"))
        except Exception:
            config = None
    if not config or not describe_model_config(config).get("usable"):
        return None
    return config


def pause_request_admission(state_root: Path | str, requests: Any = None) -> Any:
    """W05R-R1c: the pause send guard bound to one instance's pause bit.

    It is handed to the real transport (which holds the shared confirmation lock across the
    finite *send phase* of every decision, schema retry and content request, and releases it
    before waiting for the response) and to the transport wrappers (which require that
    capability, and refuse the send when a transport cannot provide it).
    """

    import life_pause

    guard = life_pause.RequestSendGuard(state_root)
    if requests is None or not getattr(requests, "failstop", False):
        return guard
    from contextlib import contextmanager

    class BoundedSendGuard:
        @contextmanager
        def sending(self, kind="request"):
            with guard.sending(kind) as view:
                requests.check_failstop()
                yield view

    return BoundedSendGuard()


def _model_writer(environment: Mapping[str, str], *, timeout_s: float = 30.0,
                  requests: Any = None, admission: Any = None,
                  pause_guard: Any = None) -> Any:
    """The real content writer, over the instance's own provider.

    The writer is the one place a model produces text for a work, so it is built from the
    same profile resolution the rest of the instance uses.  A profile that cannot
    be resolved yields ``None`` and the caller blocks -- it never substitutes a
    deterministic writer, because that would be fabricated content.
    """

    try:
        from profile_model_transport import OpenAICompatibleTransport
        from agency_model_client import AgencyModelClient
        from model_continuation_writer import ModelContinuationWriter
    except Exception:
        return None
    config = _model_config(environment)
    if config is None:
        return None
    transport = OpenAICompatibleTransport(
        base_url=config["base_url"], api_key=config["api_key"], model=config["model"],
        provider=config.get("provider") or "custom", timeout_s=timeout_s,
        purpose="artifact_edit", request_json_object=True, pause_guard=pause_guard)
    client = AgencyModelClient(config=config, transport=transport, purpose="artifact_edit",
                               timeout_s=timeout_s, max_output_tokens=512)
    if requests is not None:
        # W05R: the reservation happens here, at the HTTP boundary, *before* the request
        # leaves.  A refusal raises and the round is reported as a budget refusal.
        from life_request_budget import BudgetedModelClient

        client = BudgetedModelClient(client, requests, admission=admission)
    return ModelContinuationWriter(client, max_new_chars=300)


def _practice_responder(environment: Mapping[str, str], *, timeout_s: float = 30.0,
                        requests: Any = None, admission: Any = None,
                        pause_guard: Any = None) -> Any:
    """The shared-practice content responder, over the instance's own provider, or ``None``.

    A content step is a real request about private material, so it is built from the *same*
    profile resolution, the same transport (with the same pause send guard) and the same request
    ledger as the other writers: one reservation per call, at the HTTP boundary.  A profile that
    cannot be resolved yields ``None`` -- no deterministic stand-in is ever used for her words.
    """

    try:
        import shared_practice_life as spl
        from profile_model_transport import OpenAICompatibleTransport
        from agency_model_client import AgencyModelClient
    except Exception:
        return None
    config = _model_config(environment)
    if config is None:
        return None
    transport = OpenAICompatibleTransport(
        base_url=config["base_url"], api_key=config["api_key"], model=config["model"],
        provider=config.get("provider") or "custom", timeout_s=timeout_s,
        purpose="shared_practice", request_json_object=True, pause_guard=pause_guard)
    client = AgencyModelClient(config=config, transport=transport, purpose="shared_practice",
                               timeout_s=timeout_s, max_output_tokens=700)
    if requests is not None:
        from life_request_budget import BudgetedModelClient

        client = BudgetedModelClient(client, requests, admission=admission)
    return spl.ModelPracticeResponder(client, max_output_tokens=700)


def _local_reply_responder(environment: Mapping[str, str], *, timeout_s: float = 30.0,
                           client: Any = None, requests: Any = None,
                           admission: Any = None, pause_guard: Any = None) -> dict[str, Any]:
    """The ordinary-message reply responder, over the instance's own provider -- or a reason.

    An ordinary local message is answered with real words, so the answer is a real request: the
    *same* profile resolution, the same transport (with the same pause send guard) and the same
    persisted request ledger as the other writers, one reservation at the HTTP boundary.  With no
    usable provider the result is ``NOT_CONFIGURED`` with a name -- never a template, because a
    canned sentence would be a lie about what she said.

    ``client`` is the documented bottom-level injection point (a caller that already holds a
    client -- a fixture, a different transport -- hands it in); everything above it is the
    production path.
    """

    try:
        import local_message_responder as lmr
    except Exception as exc:
        return {"responder": None, "status": "NOT_CONFIGURED",
                "reason_code": "LOCAL_REPLY_MODULE_UNAVAILABLE",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    if client is None:
        config = _model_config(environment)
        if config is None:
            return {"responder": None, "status": "NOT_CONFIGURED",
                    "reason_code": "LOCAL_REPLY_MODEL_NOT_CONFIGURED",
                    "detail": "the instance profile resolves no usable model provider, so an "
                              "ordinary message is observed and not answered"}
        try:
            from profile_model_transport import OpenAICompatibleTransport
            from agency_model_client import AgencyModelClient
        except Exception as exc:
            return {"responder": None, "status": "NOT_CONFIGURED",
                    "reason_code": "LOCAL_REPLY_MODEL_UNAVAILABLE",
                    "detail": "%s: %s" % (type(exc).__name__, exc)}
        transport = OpenAICompatibleTransport(
            base_url=config["base_url"], api_key=config["api_key"], model=config["model"],
            provider=config.get("provider") or "custom", timeout_s=timeout_s,
            purpose="local_reply", request_json_object=False, pause_guard=pause_guard)
        client = AgencyModelClient(config=config, transport=transport, purpose="local_reply",
                                   timeout_s=timeout_s,
                                   max_output_tokens=lmr.DEFAULT_MAX_OUTPUT_TOKENS)
    if requests is not None:
        from life_request_budget import BudgetedModelClient

        client = BudgetedModelClient(client, requests, admission=admission)
    responder = lmr.LocalMessageResponder(client,
                                          max_output_tokens=lmr.DEFAULT_MAX_OUTPUT_TOKENS)
    return {"responder": responder, "status": "READY", "reason_code": "", "detail": "",
            "describe": responder.describe()}


def _model_reading_response(environment: Mapping[str, str], *, timeout_s: float = 30.0,
                            requests: Any = None, admission: Any = None,
                            pause_guard: Any = None) -> Any:
    """The private page-response writer (A's ``ModelReadingResponse``), or ``None``.

    It is built over the *same* profile resolution, the same transport (with the same pause send
    guard) and the same request ledger as the work writer, because a page response is a real
    model request about private material and must be admitted, bounded and budgeted exactly like
    one.  With no usable provider -- or while A's module is not present -- this returns ``None``
    and the cycle keeps its previous behaviour and reports ``NOT_CONFIGURED``: no stand-in
    answers, because an invented note would be a private work the subject never wrote.
    """

    try:
        from profile_model_transport import OpenAICompatibleTransport
        from agency_model_client import AgencyModelClient
        from subject_reading_response import ModelReadingResponse
    except Exception:
        return None
    config = _model_config(environment)
    if config is None:
        return None
    transport = OpenAICompatibleTransport(
        base_url=config["base_url"], api_key=config["api_key"], model=config["model"],
        provider=config.get("provider") or "custom", timeout_s=timeout_s,
        purpose="reading_response", request_json_object=True, pause_guard=pause_guard)
    # 512 会被推理过程吃光：同一次运行里决策调用的 reasoning 就有数千字符，读书这条
    # 输出上限太小，连着两次「reading response failed」很可能就是它。给到 2048。
    client = AgencyModelClient(config=config, transport=transport, purpose="reading_response",
                               timeout_s=timeout_s, max_output_tokens=2048)
    if requests is not None:
        from life_request_budget import BudgetedModelClient

        client = BudgetedModelClient(client, requests, admission=admission)
    return ModelReadingResponse(client)


def model_cognition(environment: Mapping[str, str], *, timeout_s: float = 30.0,
                    requests: Any = None, admission: Any = None,
                    pause_guard: Any = None, observer: Any = None) -> Any:
    """The real decision adapter over the same provider, or ``None``.

    The decision is the one place a model may speak, so it is built from the same profile
    resolution the content writer uses.  A profile with no usable provider yields ``None``
    and the caller blocks; nothing here substitutes a stand-in, because a fabricated
    decision is not a decision.

    ``observer`` is the adapter's own bounded-telemetry callback.  The default (``None``)
    keeps the previous behaviour exactly: the adapter emits nothing and the send boundary is
    not gated.  A caller that supplies one -- the resident does -- receives the same
    records the shadow worker sees, and its required send marker then faults closed.
    """

    try:
        from profile_model_transport import OpenAICompatibleTransport
        from agency_model_client import AgencyModelClient
        from agency_cognition_adapter import ProductionAgencyCognitionAdapter
    except Exception:
        return None
    config = _model_config(environment)
    if config is None:
        return None
    transport = OpenAICompatibleTransport(
        base_url=config["base_url"], api_key=config["api_key"], model=config["model"],
        provider=config.get("provider") or "custom", timeout_s=timeout_s,
        purpose="agency_cognition", request_json_object=True, pause_guard=pause_guard)
    client = AgencyModelClient(config=config, transport=transport,
                               purpose="agency_cognition", timeout_s=timeout_s,
                               max_output_tokens=512)
    adapter = ProductionAgencyCognitionAdapter(client=client, timeout_s=timeout_s,
                                               max_output_tokens=512, observer=observer)
    if requests is not None or admission is not None:
        # W05R: every cognition attempt -- the decision and each schema retry -- is
        # reserved against the persisted ledger before the HTTP request is made; W05R-R1b
        # adds the pause request-start handshake at that same boundary.
        from life_request_budget import BudgetedCognitionAdapter

        if requests is None:
            return adapter
        return BudgetedCognitionAdapter(adapter, requests, admission=admission)
    return adapter


def resolve_shared_practice(runtime: Any, *, cycle: Any, env: Mapping[str, str],
                           subject_id: Any, inbox: Any = None,
                           admission: Any = None, requests: Any = None) -> dict[str, Any]:
    """v0.4 B: A's shared-practice service over *this* instance's own owner port, or a reason.

    The two A services are built by A's own factory from the same workspace/grant/subject
    bindings the private-project service already speaks; the subject half is bound to a source
    verifier made of this instance's *own* read surfaces (A's basis kinds), so a subject-side
    write can never be bound to a source somebody made up.

    ``status="READY"`` means the real service object exists.  Anything else names what is
    missing: a half-wired content half is never presented as a working one.
    """

    try:
        import shared_practice_life as spl
        import shared_practice_service as sps
        from life_artifact_port import LifeArtifactPort
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "SHARED_PRACTICE_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    subject = str(subject_id or "").strip()
    if not subject:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "SHARED_PRACTICE_SUBJECT_REQUIRED",
                "detail": "the instance has no Supply subject, so no practice can be bound"}
    supply = resolve_supply_configuration(env)
    if supply["missing"]:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "SUPPLY_CONFIGURATION_MISSING",
                "missing": list(supply["missing"]),
                "detail": "no owner port, so no shared practice"}
    try:
        port = LifeArtifactPort(supply["supply_socket"], supply["subject_id"])
    except Exception as exc:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "SHARED_PRACTICE_PORT_REFUSED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    verifier = spl.LifeSourceVerifier(
        inbox=inbox,
        decision_reader=getattr(runtime, "decision_read", None),
        action_reader=getattr(runtime, "action_read", None),
        adoption_reader=getattr(runtime, "integration_read", None))
    # A's factory resolves its bindings *by name*.  This instance already knows all three facts
    # -- they are exactly what the Supply port was opened with -- but the one-day profile spells
    # the subject ``NYA02_SUBJECT`` / ``CHIYO_NATIVE_LIFE_SUPPLY_SUBJECT``, names A never looks
    # for.  So the owner-side facts are handed over under A's own names instead of hoping a
    # profile happens to use them: a content half that silently degrades to UNAVAILABLE on every
    # real profile is the same as having none.
    practice_env = dict(env)
    practice_env["NYAIRO_LIFE_SUBJECT"] = subject
    if supply.get("artifact_grant_id"):
        practice_env["NYAIRO_ARTIFACT_GRANT"] = str(supply["artifact_grant_id"])
    if supply.get("supply_socket"):
        practice_env["NYAIRO_LIFE_SUPPLY_SOCKET"] = str(supply["supply_socket"])
    workspace = _first(env, ("CHIYO_LIFE_SUPPLY_WORKSPACE_ID", "NYAIRO_LIFE_WORKSPACE_ID",
                             "LIFE_SUPPLY_WORKSPACE_ID"))
    if workspace:
        practice_env["NYAIRO_LIFE_WORKSPACE_ID"] = workspace
    subject_service = sps.shared_practice_service_from_env(
        port, practice_env, actor=sps.CALLER_LIFE, source_verifier=verifier)
    if subject_service is None:
        return {"service": None, "status": "UNAVAILABLE",
                "reason": "SHARED_PRACTICE_NOT_CONFIGURED",
                "detail": "the workspace / grant / subject bindings are incomplete"}
    person_service = sps.shared_practice_service_from_env(port, practice_env,
                                                          actor=sps.CALLER_USER)
    #: The content request shares the instance's *persistent* request ledger with AG-1 and the
    #: other writers (one object, one ledger), and it is admitted at the transport's send boundary:
    #: a bare request that skipped either would be a request nobody paid for.
    requests = requests if requests is not None else getattr(
        getattr(cycle, "budget", None), "requests", None)
    responder = _practice_responder(env, requests=requests, admission=admission,
                                    pause_guard=admission)
    service = spl.SharedPracticeLife(subject=subject_service, person=person_service,
                                     responder=responder)
    return {"service": service, "status": "READY", "reason": "",
            "model_ready": responder is not None,
            "person_half": person_service is not None,
            "source_verifier": verifier.describe()}


def resolve_local_contacts(runtime: Any, *, cycle: Any, state_root: Path | str, env: Mapping[str, str],
                          subject_id: Any, admission: Any = None,
                          requests: Any = None, local_reply_client: Any = None,
                          local_reply_requests: Any = None) -> dict[str, Any]:
    """v0.4 B: A's local-contact inbox, the co-presence protocol, and the resident's pass.

    All three are built from *this instance's* identity -- the Supply subject it already feeds
    FiniteCoPresence, and the home it already hands the World -- never from anything a client
    sent.  ``home_ref`` is the instance's ``CHIYO_WORLD_HOME`` when the profile has one and the
    Life state root otherwise; the inbox and the protocol are given the *same* string, because
    an invitation is only accepted when it names this home.

    A profile that cannot build the seam gets a named ``UNAVAILABLE`` record: no inbox, no
    protocol, no port.  There is deliberately no stand-in ledger.
    """
    try:
        import life_co_presence as cop
        import life_local_contact as lc
        import life_social_contacts as lsc
    except Exception as exc:
        return {"status": "UNAVAILABLE", "reason": "CONTACT_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    subject = str(subject_id or "").strip()
    if not subject:
        return {"status": "UNAVAILABLE", "reason": "CONTACT_SUBJECT_REQUIRED",
                "detail": "the instance has no Supply subject, so no local contact can be bound"}
    home = _first(env, WORLD_HOME_ENV) or str(state_root)
    try:
        inbox = lc.LocalContactInbox(state_root, subject_id=subject, home_ref=home)
    except Exception as exc:
        return {"status": "UNAVAILABLE", "reason": "CONTACT_INBOX_REFUSED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}
    protocol = cop.FiniteCoPresence(runtime, state_root=state_root, subject_id=subject,
                                    home=home, cycle=cycle)
    # v0.4 shared practice: the content half over this instance's own owner port.  It is wired
    # *before* the port so the port can hold it, and its status is reported either way.
    practice = resolve_shared_practice(runtime, cycle=cycle, env=env, subject_id=subject,
                                       inbox=inbox, admission=admission, requests=requests)
    # The ordinary-message reply: a real responder over the instance's own provider, or a named
    # reason why there is none.  It is what turns ``LOCAL_REPLY_NOT_WIRED`` into an answer that
    # is archived on the arrival and readable through the local CLI.
    reply = _local_reply_responder(env, client=local_reply_client,
                                   requests=(local_reply_requests if local_reply_requests
                                             is not None else requests),
                                   admission=admission, pause_guard=admission)
    port = lsc.SocialContactPort(runtime, state_root=state_root, subject_id=subject, home=home,
                                 inbox=inbox, protocol=protocol, cycle=cycle,
                                 practice=practice.get("service"),
                                 responder=reply.get("responder"),
                                 responder_note={"reason_code": reply.get("reason_code") or "",
                                                 "detail": reply.get("detail") or ""})
    return {"status": "READY", "inbox": inbox, "protocol": protocol, "port": port,
            "subject_id": subject, "home_ref": home,
            "shared_practice": {key: value for key, value in practice.items()
                                if key != "service"},
            "local_reply": {"status": reply.get("status"), "wired": reply.get("responder")
                            is not None, "reason_code": reply.get("reason_code") or "",
                            "describe": reply.get("describe")},
            "ledger_path": str(getattr(inbox, "path", "") or "")}


def assemble_autonomous_life(
    runtime: Any,
    *,
    environment: Optional[Mapping[str, str]] = None,
    state_root: Optional[Path | str] = None,
    experience_provider: Any = None,
    world_provider: Any = None,
    writer: Any = None,
    reading_response_writer: Any = None,
    requests: Any = None,
    pause_admission: Any = None,
    enabled: bool = False,
    situation_source: Any = None,
    continuity_source: Any = None,
    appraisal_source: Any = None,
    work_artifact_id: Optional[str] = None,
    clock: Optional[Callable[[], Any]] = None,
    local_reply_client: Any = None,
    local_reply_requests: Any = None,
) -> dict[str, Any]:
    """Build the cycle, the runner and the feed poller on top of ``runtime``.

    Returns ``{"state": READY, ...}`` or ``{"state": BLOCKED, "reason": ..., ...}``.
    Never raises for a missing configuration, and never fabricates one.
    """

    env = dict(os.environ if environment is None else environment)
    if runtime is None:
        return {"state": BLOCKED, "reason": "RUNTIME_UNAVAILABLE",
                "detail": "the Life runtime was not loaded, so nothing can be assembled"}
    lease = getattr(runtime, "lease", None)
    if lease is None or not getattr(lease, "held", False):
        # The supplied runtime must be the one holding the canonical writer lease.
        # Assembling on top of a runtime that does not hold it would create a second
        # writer for the same state root.
        return {"state": BLOCKED, "reason": "NO_CANONICAL_LEASE",
                "detail": "the runtime does not hold the canonical writer lease"}

    supply = resolve_supply_configuration(env)
    if supply["missing"]:
        return {"state": BLOCKED, "reason": "SUPPLY_CONFIGURATION_MISSING",
                "missing": list(supply["missing"]),
                "detail": "no autonomous execution is possible without the Supply "
                          "socket, the subject and a real artifact grant"}

    if state_root is not None:
        # The caller passed the Life *state* root itself (the plugin passes
        # INSTALL_ROOT/"state"); appending another "state" would nest it twice and
        # silently split the switch and the budget from the ones the CLI reads.
        root = Path(state_root)
    else:
        root = Path(env.get("CHIYO_LIFE_INSTALL_ROOT") or "./data/life") / "state"
    #: W05R-R1b: every real request attempt is admitted at its send boundary against the
    #: instance's own pause bit (the same root the operator's ``pause`` writes).
    admission = (pause_admission if pause_admission is not None
                 else pause_request_admission(root, requests))
    try:
        import sys

        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        import autonomous_life_cycle as alc
        import autonomous_life_events as events
        import autonomous_life_runner as alr
        from life_artifact_port import LifeArtifactPort
        from managed_artifact_action_adapter import SupplyManagedArtifactActionAdapter
    except Exception as exc:
        return {"state": BLOCKED, "reason": "ASSEMBLY_IMPORT_FAILED",
                "detail": "%s: %s" % (type(exc).__name__, exc)}

    if writer is None:
        writer = _model_writer(env, requests=requests, admission=admission,
                               pause_guard=admission)
    if writer is None:
        return {"state": BLOCKED, "reason": "NO_CONTENT_WRITER",
                "detail": "the profile has no usable provider for the content writer"}

    # rc1-v04: the private page response rides the same client, the same transport pause guard
    # and the same request ledger as the work writer.  ``None`` is a first-class answer: the
    # reading step then keeps its previous behaviour and reports ``NOT_CONFIGURED``.  It is
    # deliberately *not* a reason to block the assembly, because reading without an annotation
    # is still a real read.
    if reading_response_writer is None:
        reading_response_writer = _model_reading_response(
            env, requests=requests, admission=admission, pause_guard=admission)

    port = LifeArtifactPort(supply["supply_socket"], supply["subject_id"])
    artifact_adapter = SupplyManagedArtifactActionAdapter(
        port, grant_id=supply["artifact_grant_id"],
        workspace_id=env.get("CHIYO_LIFE_SUPPLY_WORKSPACE_ID"))
    # v0.4 research: B's research workspace over the *same* owner port and the same env bindings
    # the private-project service uses.  ``None`` is a first-class answer: no research option is
    # offered and nothing can be created, because a stand-in store would be a second library.
    research = resolve_research_service(port, env)
    # v0.4 C: B's practice workspace (reviews + methods) over the *same* owner port and the same
    # env bindings.  ``None`` is a first-class answer: no review option is offered, no method is
    # named and nothing can be written, because a stand-in workspace would be a second library and
    # its memory would be a second Memory.
    practice = resolve_practice_service(port, env)
    # v0.4 sharing: B's sharing service over the *same* owner bindings (or a named reason).  With
    # none, the cycle offers no draft/action at all -- and nothing pretends a share was delivered.
    sharing = resolve_sharing_service(env, subject_id=supply["subject_id"],
                                      grant_id=supply["artifact_grant_id"])
    # S03 Perception/Belief: only a new root's explicit binding is opened.  With none,
    # the cycle gets ``None``, the prompt keeps its previous shape and no claim exists.
    claims = resolve_claims_service(env, subject_id=supply["subject_id"])

    # D (life-v1): the two injected readers and the explicit work binding.
    #   * ``situation`` is A's view: the Body column comes from the instance's own gateway
    #     socket, and with no socket it is UNKNOWN rather than healthy.
    #   * ``continuity`` is C's read-only view; the resident builds it because it is the
    #     process that already holds the Memory boundary port.
    #   * the work artifact is *named* (``CHIYO_LIFE_WORK_ARTIFACT_ID``), so a private-items
    #     document cannot be selected as if it were the work.
    work_artifact = ((str(work_artifact_id).strip() if work_artifact_id else "")
                     or resolve_work_artifact_id(env) or None)
    bindings = resolve_artifact_bindings(env)
    situation = ({"source": situation_source, "status": "READY", "reason": "",
                  "detail": "supplied by the caller"}
                 if situation_source is not None
                 else resolve_situation_source(env, home=env.get("CHIYO_WORLD_HOME")))
    situation_source = situation["source"]
    situation_record = {k: v for k, v in situation.items() if k != "source"}

    # v0.4 stage A: her own "later" and the private-project seam.
    #   * ``future`` is a store in this cycle's own state root (one JSON document, atomic writes).
    #   * ``project_gateway`` is B's owner service when it is wired; with none, the gateway is
    #     *unavailable* by name, no project option is offered and nothing can be created -- there
    #     is deliberately no local stand-in library of works.
    #   * ``questions`` reads her own private ``unclear`` markers, which is the material a project
    #     option may be seeded from.  An unreadable private document simply yields no option.
    future_items = None
    project_gateway = None
    project_questions = None
    #: v0.5 “自己排今天”: her own day plan (one small Life state file) and the *read-only* view of
    #: the operator's obligations.  Both are optional; an unreadable one is reported by the round
    #: and never turns into "nothing was planned".  The target read is the same Supply port the
    #: cycle already holds -- it proves an obligation's target is executable now, nothing more.
    day_plan = None
    day_obligations = None
    try:
        import life_future_items as lfi
        import life_project_options as lpo
        import life_day_plan as ldp

        future_items = lfi.FutureItems(root, subject_id=supply["subject_id"])
        day_plan = ldp.DayPlan(root, subject_id=supply["subject_id"])
        day_obligations = ldp.DayObligations(root, subject_id=supply["subject_id"])
        project_gateway = lpo.resolve_gateway(
            environment=env, subject_id=supply["subject_id"],
            workspace_id=env.get("CHIYO_LIFE_SUPPLY_WORKSPACE_ID"))
        _items_id = bindings.get("private_items_artifact_id")
        if _items_id:
            import private_daily_items as pdi

            _store = pdi.PrivateDailyItems(port, str(_items_id))

            def project_questions(_store=_store):
                # The metadata view is deliberately text-free, so the note itself is read through
                # the document's own explicit accessor (``full_text``) -- never inferred from a
                # flag.  A question with no note is not a seed and is skipped.
                try:
                    rows: list[dict[str, Any]] = []
                    for row in _store.items(pdi.ITEM_UNCLEAR_MARKER):
                        item_id = str(row.get("item_id") or "")
                        if not item_id or not row.get("has_note"):
                            continue
                        rows.append({
                            "marker_id": item_id,
                            "source_id": str(row.get("source_id") or ""),
                            "source_revision": str(row.get("source_revision") or ""),
                            "note": _store.full_text(item_id),
                        })
                    return rows
                except Exception:
                    return []
    except Exception as exc:  # a seam that cannot be built is reported, never faked
        project_questions = None
        _seam_error = f"{type(exc).__name__}: {exc}"[:200]

    # v0.4 candidate supply: the AG-0 RESUME_ELIGIBLE source must prove an Artifact-bound
    # Activity's target is still readable before it offers the candidate.  That proof is the
    # *same* Supply read port the cycle is about to hold -- the adapter's constructor predates
    # this seam, so the assembled instance is given the existing port here.  A runtime without
    # the source (a narrow test double) is left exactly as it was.
    _resume_source = getattr(runtime, "resume_eligible_source", None)
    _attach_target_read = getattr(_resume_source, "attach_target_read", None)
    if callable(_attach_target_read):
        _attach_target_read(port)

    cycle = alc.AutonomousLifeCycle(
        runtime,
        artifact_port=port,
        subject_id=supply["subject_id"],
        workspace_id=env.get("CHIYO_LIFE_SUPPLY_WORKSPACE_ID"),
        artifact_grant_id=supply["artifact_grant_id"],
        writer=writer,
        reading_response_writer=reading_response_writer,
        experience_provider=experience_provider,
        world_opportunity_provider=world_provider,
        # The chain is *capable* once it is assembled; whether it actually runs is the
        # runner's operator switch, which is OFF by default.  Leaving the cycle's own
        # master switch off would make the persisted operator switch unable to turn
        # anything on, which is a different bug wearing the same clothes.
        enabled=True,
        env=env,
        requests=requests,
        situation_source=situation_source,
        continuity_source=continuity_source,
        appraisal_source=appraisal_source,
        work_artifact_id=work_artifact,
        reading_artifact_id=bindings["reading_artifact_id"],
        # v0.4 stage A: her own "later" store and the private-project seam (both optional).
        future_items=future_items,
        project_owner=project_gateway,
        project_questions_provider=project_questions,
        #: v0.5: today's two columns.  ``obligation_target_read`` is the existing owner read; it
        #: grants nothing and cannot start, resume or complete anything.
        day_plan=day_plan,
        day_obligations=day_obligations,
        obligation_target_read=(lambda ref: port.resume_point(str(ref))),
        private_items_artifact_id=bindings["private_items_artifact_id"],
        # v0.4 research: B's workspace over this exact owner port (or ``None``).  With none, no
        # research option exists and nothing can be created; with one, the decision and writing
        # prompts carry bounded, versioned source text and the created work is an ordinary
        # continuable artifact written through AR-0.
        research_workspace=research["service"],
        # v0.4 C: the bounded practice seam over B's workspace (or ``None``).  With one, the
        # decision prompt sees her recallable experiences and her relevant methods, a review option
        # can be created and a method draft saved, and the writer's prompt carries the methods as
        # *document* context -- never as permission, code or persona.
        practice_workspace=practice["service"],
        # v0.4 sharing: B's owner seam (or ``None``).  With one, the decision prompt carries her
        # open drafts and the sources she could share from, and one owner call settles the single
        # sharing request a Decision may make.  ``LOCAL_DELIVERED`` stays a local-inbox fact.
        sharing_service=sharing["service"],
        # S03: bounded current claims (observed / reported / inferred) as *data* in the
        # decision situation.  ``None`` keeps the previous prompt; the aggregate never
        # becomes a candidate, a permission or a World/Memory write.
        claims_service=claims["service"],
        # 显式压缩演示模式的业务时钟。``None`` 是普通真实时间路径，行为与以前一致；
        # 传入后 cycle 的业务到期/事件时间与 runner 的自然窗口都读同一个域。
        clock=clock,
    )
    # v0.4 B: the local-contact seam (A's inbox + the finite co-presence protocol).  It is built
    # on the *same* subject and home the cycle already uses, so an invitation that names another
    # instance is declined by the protocol rather than accepted by a guess.  The port is attached
    # to the cycle (bounded cognition view) and handed back as ``contact_port`` for the resident's
    contacts = resolve_local_contacts(runtime, cycle=cycle, state_root=root, env=env,
                                      subject_id=supply["subject_id"], admission=admission,
                                      requests=requests,
                                      local_reply_client=local_reply_client,
                                      local_reply_requests=local_reply_requests)
    if contacts.get("status") == "READY":
        cycle.social_contacts = contacts["port"]
        cycle.contact_inbox = contacts["inbox"]
        cycle.co_presence = contacts["protocol"]
    contacts_record = {key: value for key, value in contacts.items()
                       if key not in {"inbox", "protocol", "port"}}
    contact_port = contacts.get("port")
    # The World feed is assembled only when a real observation seam exists.  Without one the
    # cycle must not consult the World at all -- that is the behaviour every pre-B6 profile
    # keeps -- and a profile with no World service must never be handed a guessed opportunity.
    world = ({"provider": world_provider, "status": "READY", "reason": "",
              "detail": "supplied by the caller"}
             if world_provider is not None else resolve_world_provider(env, clock=clock))
    world_provider = world["provider"]

    # The artifact feed is built before the poller so the cycle can be told about its own
    # confirmed writes.  Without that, a head we just wrote looks like somebody else's change on
    # the next poll, and one autonomous write becomes the next autonomous wake.
    artifact_feed = events.ArtifactChangeFeed(port, root, subject_id=supply["subject_id"])
    cycle.own_write_recorder = artifact_feed.note_own_write
    # The record must stay serializable: the live provider is an object, so it is handed back on
    # its own key and never inside the descriptive dict.
    world_record = {k: v for k, v in world.items() if k != "provider"}

    runner = alr.AutonomousLifeRunner(cycle, state_root=root, env=env,
                                      enabled=bool(enabled), clock=clock)
    feeds = [
        events.ResumeEligibilityFeed(getattr(runtime, "waiting_coordinator", None), root)
        if getattr(runtime, "waiting_coordinator", None) is not None else None,
        artifact_feed,
    ]
    if world_provider is not None:
        feeds.append(events.WorldOpportunityFeed(world_provider, root))
    poller = events.EventFeedPoller(feeds)
    poller.feeds = [feed for feed in poller.feeds if feed is not None]
    return {
        "state": READY,
        "cycle": cycle,
        "runner": runner,
        "feed_poller": poller,
        "artifact_port": port,
        "artifact_action_adapter": artifact_adapter,
        "subject_id": supply["subject_id"],
        "artifact_grant_id": supply["artifact_grant_id"],
        "state_root": str(root),
        "enabled": runner.enabled,
        "world": world_record,
        "world_provider": world_provider,
        "feeds": [getattr(feed, "name", type(feed).__name__) for feed in poller.feeds],
        "lease_instance": getattr(lease, "instance_id", None),
        "request_budget": (requests.view() if requests is not None else None),
        # D (life-v1): what was actually wired, so a reader can tell "no body seam" from
        # "the body said nothing".  No reader object is handed back.
        "work_artifact_id": work_artifact,
        "situation": situation_record,
        "continuity_wired": continuity_source is not None,
        "appraisal_wired": appraisal_source is not None,
        # rc1-v04: whether a private page response is wired at all, said plainly, so a reader can
        # tell "the model had nothing to add" (``NO_CHANGE``) from "nothing was asking".
        "reading_response": {
            "wired": reading_response_writer is not None,
            "state": "READY" if reading_response_writer is not None else "NOT_CONFIGURED",
        },
        # v0.4 research: what was really wired, said plainly, so a reader can tell "no workspace in
        # this tree" from "the workspace had no material".  The service object itself is not handed
        # back here -- it lives on the cycle, where the seam owns it.
        "research": {key: value for key, value in research.items() if key != "service"},
        # v0.4 C: what was really wired for practices, said plainly (the service object stays on
        # the cycle, where the seam owns it).
        "sharing": {key: value for key, value in sharing.items() if key != "service"},
        "practice": {key: value for key, value in practice.items() if key != "service"},
        # S03: what was bound, said plainly.  The aggregate object stays on the cycle.
        "claims": {key: value for key, value in claims.items() if key != "service"},
        # v0.4 B: the local-contact seam, said plainly -- which identity it was bound to, whether
        # A's ledger exists yet, and the live port the resident step drives.  The inbox and the
        # protocol objects are not re-exported here; they live on the cycle, where the seam owns
        # them, and this record only describes them.
        "contacts": contacts_record,
        "contact_port": contact_port,
    }


#: 维护观察行允许出现的 feed 事件类型（固定枚举）。其它类型不原样透出。
_TRACE_EVENT_KINDS = frozenset({
    "RESUME_ELIGIBILITY_OPENED", "ARTIFACT_CHANGED", "WORLD_OPPORTUNITY",
})
_TRACE_UNKNOWN_EVENT = "UNKNOWN_EVENT_TYPE"


def _trace_count(value: Any) -> Optional[int]:
    """只接受真实计数；bool/缺失一律 None，不把「没读到」写成 0。

    ``maintain_waiting`` 的 ``satisfied`` / ``emitted_eligibilities`` 返回的是 list
    （本次满足/新发的资格逐条列出），按长度计数，空列表就是真实的 0。整数字段
    （``checked``/``changed`` 等）原样保留；字符串、dict、bool 和其它类型仍是 UNKNOWN。
    """

    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return int(value)
    if isinstance(value, list):
        return len(value)
    return None


def _trace_quiet_reason(due: Any) -> Optional[str]:
    if not isinstance(due, Mapping) or str(due.get("status") or "") != "QUIET":
        return None
    extra = due.get("extra")
    block = extra.get("reconsideration") if isinstance(extra, Mapping) else None
    reason = block.get("reason_code") if isinstance(block, Mapping) else None
    return str(reason) if isinstance(reason, str) and reason.strip() else "UNKNOWN"


def _trace_world_revision(upkeep: Any) -> tuple[str, str]:
    """World *revision* 是否真的变了。

    只有当次维护返回里同时带了真实的 ``world_revision_before`` / ``world_revision_after``
    两个值时才能比较；没有这种前后值就只能是 ``UNKNOWN``——不新增 owner 读、不额外
    poll/maintain 去猜。feed 签名事件（``world_revision_ref|target_refs``）不是 revision
    变化本身，不得写进本字段。
    """

    report = upkeep if isinstance(upkeep, Mapping) else {}
    before = report.get("world_revision_before")
    after = report.get("world_revision_after")
    if isinstance(before, str) and isinstance(after, str) and before and after:
        return ("CHANGED" if before != after else "NOT_CHANGED"), "REVISION_VALUES"
    return "UNKNOWN", "NO_REVISION_READ_PORT"


def _trace_world_signature(events: Any, feed_errors: Any, poller: Any) -> tuple[str, str]:
    """World 可达*签名*的三态（另名字段，不冒充 revision 变化）。

    ``WorldOpportunityFeed`` 的签名是 ``world_revision_ref|target_refs``，并且受去重、
    启用状态和错误影响；它变了只说明签名事件出现，不等于世界 revision 变化。稳定同理。
    没有 World feed 或该 feed 读失败时只能是 ``UNKNOWN``——不新增读取去猜。
    """

    feeds = getattr(poller, "feeds", None) or ()
    present = any(str(getattr(feed, "name", "")) == "world_opportunity" for feed in feeds)
    errored = any(isinstance(err, Mapping) and str(err.get("ref") or "") == "world_opportunity"
                  for err in (feed_errors or ()))
    if errored:
        return "UNKNOWN", "WORLD_FEED_ERROR"
    kinds = {str(item.get("kind") or "") for item in (events or ())
             if isinstance(item, Mapping)}
    if "WORLD_OPPORTUNITY" in kinds:
        return "CHANGED", "WORLD_SIGNATURE_EVENT"
    if present:
        return "NOT_CHANGED", "WORLD_SIGNATURE_STABLE"
    return "UNKNOWN", "NO_WORLD_SIGNATURE_READ_PORT"


def maintain_trace_row(*, index: int, upkeep: Any, events: Any, feed_errors: Any,
                       due: Any, poller: Any) -> dict[str, Any]:
    """一次真实 tick 的维护/事件摘要（固定字段；不读额外端口、不写产品状态）。"""

    kinds = sorted({str(item.get("kind") or "") for item in (events or ())
                    if isinstance(item, Mapping) and item.get("kind")})
    kinds = [kind if kind in _TRACE_EVENT_KINDS else _TRACE_UNKNOWN_EVENT for kind in kinds]
    revision, revision_basis = _trace_world_revision(upkeep)
    signature, signature_basis = _trace_world_signature(events, feed_errors, poller)
    waiting = upkeep if isinstance(upkeep, Mapping) else {}
    return {
        "tick": int(index),
        "observed_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "checked": _trace_count(waiting.get("checked")),
        "changed": _trace_count(waiting.get("changed")),
        "satisfied": _trace_count(waiting.get("satisfied")),
        "emitted_eligibilities": _trace_count(waiting.get("emitted_eligibilities")),
        "feed_events": kinds,
        "world_revision_changed": revision,
        "world_revision_basis": revision_basis,
        "world_signature_changed": signature,
        "world_signature_basis": signature_basis,
        "quiet_reason": _trace_quiet_reason(due),
        "status": (str(due.get("status") or "")[:40] if isinstance(due, Mapping)
                   and due.get("status") else None),
    }


def _emit_tick_trace(assembled: dict[str, Any], *, observer: Any, poller: Any,
                     result: Mapping[str, Any]) -> None:
    """把这一 tick 的维护摘要交给可选 observer；observer 出错只记类型，不改控制流。"""

    target = observer if observer is not None else assembled.get("tick_observer")
    if target is None:
        return
    try:
        index = int(assembled.get("tick_index") or 0) + 1
        try:
            assembled["tick_index"] = index
        except (TypeError, AttributeError):
            pass
        row = maintain_trace_row(index=index, upkeep=result.get("waiting"),
                                 events=result.get("events"),
                                 feed_errors=result.get("feed_errors"),
                                 due=result.get("due"), poller=poller)
        target(dict(row))
    except Exception as exc:  # 观察失败不能改变产品控制流
        errors = assembled.get("tick_observer_errors")
        if not isinstance(errors, list):
            errors = []
            try:
                assembled["tick_observer_errors"] = errors
            except (TypeError, AttributeError):
                return
        if len(errors) < 8:
            errors.append(type(exc).__name__)


def runner_tick(assembled: dict[str, Any], *, act: bool = True,
                observer: Optional[Callable[[Mapping[str, Any]], None]] = None
                ) -> dict[str, Any]:
    """One bounded step of the resident runner.

    Poll the real feeds, hand any fresh event to the runner, and run the check window
    if it is due.  It is deliberately a *step* and not a loop: this batch adds no
    scheduler and no background thread, so the host drives it (the plugin's own turn
    hook, or ``run-once`` from the CLI).

    ``observer``（缺省取 ``assembled["tick_observer"]``）在维护与 feed 完成后收到一行
    固定字段摘要。它只是读侧的旁路：不额外读端口、不写产品状态，抛错也只记类型。
    """

    if assembled.get("state") != READY:
        return {"ok": False, "reason": assembled.get("reason", BLOCKED),
                "detail": assembled.get("detail")}
    runner = assembled["runner"]
    poller = assembled.get("feed_poller")
    # v0.4 C: the bounded, zero-model upkeep runs **first, once per tick**, before anything is
    # polled.  Both reasons come from the real chain:
    #   (a) a closed window still has to re-check the dependency conditions and let LR-4 reach its
    #       own due/expired verdicts -- before this it only happened inside a wake, so a NOT_DUE
    #       tick with no event scanned nothing at all.  It costs no request and no round;
    #   (b) an eligibility LR-4 opens *in this tick* is then visible to the eligibility feed's own
    #       poll in the same tick instead of one tick later.
    # The wake below is told this tick already maintained (`maintain=False` + the report), so the
    # upkeep never runs twice for one tick, and nothing here bypasses the switch, the budget or the
    # lease: `wake` still checks all three.
    upkeep = runner.maintain()
    # v0.4 B: the local-contact pass runs **once per tick**, before the feeds are polled, so that
    #   (a) an ordinary message is merely observed (no pause, no Activity, no model call), and
    #   (b) an invitation's own Decision happens before anything this tick could adopt on its
    #       behalf -- and a joint time that just ended is visible to the eligibility feed's same
    #       tick poll.  The pass is bounded (`max_per_tick`), it claims before it works, and it
    #       records exactly one transport result per event.
    contacts = assembled.get("contact_port")
    contact_step = contacts.tick() if contacts is not None else None
    # v0.4 Ch.48 §九: the contact pass runs before the decision window, so an ordinary visit's
    # transport row is already PROCESSED when the round reads ``contact.pending``.  Hand the
    # bounded, body-free observation to the cycle so the very next decision can see that someone
    # came by this tick.  It authorizes nothing: the visit stays OBSERVATION_ONLY and only the
    # Decision can continue, set the work down or answer.
    note_contact_tick = getattr(assembled.get("cycle"), "note_contact_tick", None)
    if callable(note_contact_tick):
        note_contact_tick(contact_step)
    if contact_step and int(contact_step.get("llm_calls") or 0) > 0:
        # The invitation already used this tick's fresh decision. Leave feeds untouched so
        # their events remain available to the next normal tick, rather than asking twice.
        early = {"ok": True, "waiting": upkeep, "contacts": contact_step, "events": [],
                 "feed_errors": [], "due": {"kind": "CHECK_WINDOW", "status": "CONTACT_DECISION_HANDLED",
                                            "llm_calls": 0, "decision": None,
                                            "detail": "this tick already considered an explicit invitation"}}
        _emit_tick_trace(assembled, observer=observer, poller=poller, result=early)
        return early
    events: list[Any] = []
    if poller is not None:
        for event in poller.poll():
            events.append(runner.wake_on_event(event, act=act, maintain=False,
                                               maintained=upkeep))
    due = runner.run_due(act=act, maintain=False, maintained=upkeep)
    result = {
        "ok": True,
        "waiting": upkeep,
        "contacts": contact_step,
        "events": [record.to_dict() for record in events],
        "feed_errors": list(getattr(poller, "last_errors", []) or []),
        "due": due.to_dict(),
    }
    _emit_tick_trace(assembled, observer=observer, poller=poller, result=result)
    return result


def run_once(assembled: Mapping[str, Any], *, act: bool = True) -> dict[str, Any]:
    """The CLI's ``run-once``: one real consideration window, or a named refusal."""

    if assembled.get("state") != READY:
        return {"ok": False, "reason": assembled.get("reason", BLOCKED),
                "detail": assembled.get("detail"), "missing": assembled.get("missing")}
    record = assembled["runner"].run_due(act=act)
    return {"ok": True, "wake": record.to_dict()}


__all__ = [
    "ARTIFACT_GRANT_ENV",
    "BLOCKED",
    "READY",
    "SUPPLY_SOCKET_ENV",
    "SUPPLY_SUBJECT_ENV",
    "WORLD_BRIDGE_DIR_ENV",
    "WORLD_SOCKET_ENV",
    "assemble_autonomous_life",
    "model_cognition",
    "maintain_trace_row",
    "resolve_world_provider",
    "resolve_supply_configuration",
    "run_once",
    "runner_tick",
    "ENV_REQUEST_RUN_WINDOW_MAX",
    "ENV_REQUEST_UTC_DAY_MAX",
    "ENV_REQUEST_DAILY_TOKEN_BUDGET",
    "ENV_RUN_ID",
    "request_budget",
    "wake_ticket_est_total",
    "WakeTicketEstimateRequestBudget",
    "resolve_situation_source",
    "resolve_claims_service",
    "resolve_sharing_service",
    "resolve_shared_practice",
    "resolve_body_port",
    "resolve_work_artifact_id",
    "resolve_research_service",
    "WORK_ARTIFACT_ENV",
    "WORLD_HOME_ENV",
]

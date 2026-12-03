#!/usr/bin/env python3
"""NyAiro 日常入口：一个新人只需要记住这一条命令。

    python3 scripts/nyairo_day.py init   --root /root/nyairo-day
    python3 scripts/nyairo_day.py start  --root /root/nyairo-day
    python3 scripts/nyairo_day.py status --root /root/nyairo-day
    python3 scripts/nyairo_day.py phone  --root /root/nyairo-day
    python3 scripts/nyairo_day.py import --root /root/nyairo-day --file ./材料.txt
    python3 scripts/nyairo_day.py run-day --root /root/nyairo-day --live-model \\
        --duration-seconds 120 --max-new-requests 1
    python3 scripts/nyairo_day.py stop   --root /root/nyairo-day

它只是把**已经在用**的入口包了一层，不新造运行平台：

* ``init``      —— 既有 ``phone.demo.prepare_demo``（真实 Supply/World、全新实例）；
                   再用既有 ``phone.life.enable_instance_memory`` 给这个实例自己的 Memory，
                   删除底账必须放在实例目录之外（没有默认值，本入口把默认位置算在同级目录）。
* ``start``     —— 既有 ``phone.demo.serve_instance``：Supply/World 子进程 + 本机 HTTP。
                   **默认不发任何模型请求**；它只把服务起起来，状态里会明确写
                   “服务就绪，尚未开始自主活动”。
* ``run-day``   —— 既有 ``phone.live_day.run_segment``：一次明确、有界、会花模型额度的请求段。
                   必须显式 ``--live-model``，并且必须给出时长与新请求数；预算沿用实例自己的
                   持久账本，不重置、不换 run、不隐藏重跑。
* ``status`` / ``phone`` / ``import`` / ``stop`` —— 纯读或单次显式操作，不启动模型。

不做的事：不改默认 World 写门、不改 Memory 准入、不强迫她行动、不迁移旧实例、
不新建网页或第二个运行平台。说明见 ``docs/DAY_START.zh-CN.md``。
"""
from __future__ import annotations

import argparse
import copy
import http.client
import json
import math
import os
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Mapping, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
for _entry in (str(REPO_ROOT), str(REPO_ROOT / "components"),
               str(REPO_ROOT / "components" / "life" / "scripts"),
               str(REPO_ROOT / "components" / "world" / "scripts"),
               str(REPO_ROOT / "components" / "world" / "service"),
               str(REPO_ROOT / "scripts")):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2

# Windows 默认 charmap 可能是 cp1252/GBK，后台 serve 子进程的中文日志会因此抛
# UnicodeEncodeError；只在这个平台上收紧子进程启动环境，Linux/WSL 不受影响。
_IS_WINDOWS = os.name == "nt"

DEFAULT_PORT = 3831
SCHEMA_RECORD = "nyairo.day.service.v1"
SCHEMA_READY = "nyairo.day.ready.v1"
SCHEMA_MANAGED = "nyairo.day.managed.v1"
#: 日常自主运行（start / run-day）默认允许本地世界动作。旧版把 gate 默认关着，
#: 于是即使世界给了可达地点她也出不了门；0.7 起日常入口默认 canonical，显式
#: ``--world-gate off`` / ``--no-world-actions`` 仍然能把它关回去。实验入口
#: （fast_day / g1_real_adoption）不受影响。
DEFAULT_WORLD_GATE = "canonical"
WORLD_GATES = ("off", "shadow", "canonical")
RECORD_NAME = "nyairo-day.json"
READY_NAME = "nyairo-day.ready.json"
MANAGED_NAME = "nyairo-day.instance.json"
LOG_NAME = "nyairo-day.log"
MEMORY_OPERATION_KEY = "nyairo-day-memory-v1"
READY_TIMEOUT_SECONDS = 90.0
#: The Windows startup handshake does not rebuild the expensive business state
#: projection (``GET /api/phone/state``) on every cold start.  It proves the bound
#: endpoint itself answers with the existing lightweight static route (``HEAD /``,
#: already dispatched by ``components/phone/server.py``), after the serving process
#: has published its own ready/runtime identity.  This caps each attempt and is
#: still bounded by the total 90s budget.
WINDOWS_READY_PROBE_SECONDS = 8.0
#: A real answer from this instance's own HTTP server, with no redirect/proxy work.
READY_PROBE_PATH = "/"
#: Native Windows has no "SIGTERM" for a process without a console.  The stop
#: entry drops this request file instead; the serving child watches it while it
#: runs and shuts its owners down through the same ``finally`` as Ctrl-C.  The
#: nonce comes from this start's command line, so a stale request cannot stop a
#: later generation.
STOP_REQUEST_NAME = "nyairo-day.stop.json"
STOP_NONCE_ENV = "NYAIRO_DAY_STOP_NONCE"
DEFAULT_V03_CLOCK_INTERVAL_SECONDS = 60.0
ENV_V03_CLOCK_INTERVAL = "NYAIRO_V03_CLOCK_INTERVAL"

#: reason code -> 一句人话。没有编新规则，只是把既有失败原因转成用户能懂的句子。
HUMAN_REASONS = {
    "ROOT_NOT_ABSOLUTE": "实例目录要写绝对路径，例如 /root/nyairo-day。",
    "ROOT_NOT_A_DIRECTORY": "这个路径不是一个目录，换一个目录。",
    "ROOT_NOT_EMPTY": "这个目录里已经有文件了。为了不覆盖旧数据，请换一个还不存在的目录。",
    "ROOT_EXISTS": "这个目录已经存在。为了不覆盖，请换一个还不存在的目录。",
    "SUBJECT_MUST_BE_CHIYO": "这个实例只支持固定主体 chiyo。",
    "SUPPLY_SOCKET_TIMEOUT": "Supply owner 在等待时间内没有就绪；看实例 logs/supply.log 的最后几行。",
    "SUPPLY_NOT_READY": "Supply owner 起来了但没有应答；看实例 logs/supply.log。",
    "WORLD_STATE_MISSING": "世界状态没有生成，实例不完整；换一个新目录重试。",
    "PHONE_INSTANCE_UNREADABLE": "这个目录读不出手机实例，可能不是 NyAiro 实例，或者 instance.json 坏了。",
    "INSTANCE_SCHEMA_UNKNOWN": "实例文件的格式不认识；它可能来自别的版本。",
    "NESTED_LIFE_INSTANCE_MISSING": "这个目录缺少 Life 实例（one-day/instance.json），先运行 init。",
    "NESTED_LIFE_INSTANCE_INVALID": "这个目录的 Life 实例读不了，先检查 instance.json。",
    "LEASE_NOT_FREE": "这个实例正被另一个进程写着；先停掉它，再导入材料。",
    "LEASE_HELD": "这个实例正被另一个进程写着；先停掉它，再导入材料。",
    "MEMORY_AUTHORITY_PATH_REQUIRED": "Memory 删除底账必须放在实例目录之外；用 --memory-authority 指定。",
    "MEMORY_AUTHORITY_PATH_INSIDE_INSTANCE": "Memory 删除底账不能放在实例目录里，否则会跟实例一起被回滚；换一个实例外的路径。",
    "MEMORY_FILES_EXIST_UNBOUND": "实例里已经有 Memory 文件但没有记录启用；为免接管半套文件，先人工核对。",
    "MEMORY_BINDING_OWNER_MISMATCH": "这个实例已经绑定过另一个 Memory owner，不会改绑。",
    "NO_MODEL_PROVIDER": "模型还没有配置好，所以这次没有发任何请求。按说明填 NYA02_MODEL_* 后再试。",
    "NO_REAL_MODEL_CONFIG": "模型配置不完整，所以这次没有发任何请求。按说明填 NYA02_MODEL_* 后再试。",
    "SIGNAL_STOP_UNSUPPORTED_ON_PLATFORM": "这个平台不支持按 pid 停止；请在前台运行时用 Ctrl-C。",
    "PLATFORM_UNSUPPORTED": "这个入口在 WSL/Linux 上运行；Windows 原生没有 Life 需要的 POSIX 能力。",
    "PORT_IN_USE": "这个端口已经被别的服务占用；换一个 --port，或先停掉旧服务。",
    "SERVICE_NOT_READY": "服务没有在等待时间内就绪；原因代码和最后几行日志在下面的输出里。",
    "SERVICE_NOT_RUNNING": "服务没在运行，手机读口打不开；先运行 start。",
    "NO_SERVICE_RECORD": "没有本入口启动的服务记录；如果它在前台运行，请在那个窗口按 Ctrl-C。",
    "STOP_REFUSED": "记录里的进程不是本入口为这个目录启动的，不会去动它。",
    "STOP_TIMEOUT": "已经发出停止信号，但进程还没退出；过一会儿再看 status。",
    "LIVE_MODEL_NOT_ENABLED": "没有加 --live-model，所以一个模型请求都没有发。",
    "BOUND_REQUIRED": "run-day 必须写清楚 --duration-seconds 和 --max-new-requests。",
    "MATERIAL_UNREADABLE": "读不到这份材料文件；检查路径和编码（用 UTF-8 文本）。",
    "MATERIAL_EMPTY": "这份材料是空的，换一份有内容的文本文件。",
    "IMPORT_FAILED": "材料没有导入成功；原因代码和细节在输出里。",
    "CREATE_REFUSED": "owner 拒绝了这次建件；材料没有导入。",
    "READBACK_MISMATCH": "owner 回读的内容和导入的正文不一致；没有绑定，也没有假装成功。",
    "STATUS_READ_FAILED": "状态读不出来；先确认这个目录是完整实例。",
    "INSTANCE_NOT_CREATED_BY_THIS_ENTRY": "这个目录已经是别的实例；为了不接管旧数据，本入口不会给它新建 Memory 或改动它。换一个新目录。",
    "SERVE_FAILED": "服务进程启动失败；看实例 logs/nyairo-day.log 的最后几行。",
    "FINITE_BOUND_REQUIRED": "必须给有限的时长或 tick 上限；这个入口不会无限运行。",
    "DURATION_OUT_OF_RANGE": "时长超出既有范围；改成一个合法的秒数。",
    "REQUEST_CAP_INVALID": "新请求数必须是大于 0 的整数。",
    "MEMORY_BINDING_BROKEN": "这个实例记录了 Memory，但现在读不了；先按日志修好 Memory，再运行。",
    "CROSS_BINDING_CONFLICT": "手机实例和 Life 实例的记录互相矛盾；先停服务核对，不能强行运行。",
    "WORLD_PACKAGE_MISSING": "找不到这个街区包；写 examples/worlds 下的包名，或一个完整的包目录。",
    "WORLD_PACKAGE_UNREADABLE": "这个街区包读不了（world.json 缺失或坏了）；换一个包。",
    "NEED_NEW_ROOT_FOR_WORLD_PACKAGE": "这个实例已经绑定了一个街区；换街区要建一个新目录，不会原地迁移。",
    "NEED_NEW_ROOT_FOR_LIVED_NEEDS": "这个实例的虚拟身体档案已经定下（或从未启用）；改初始值要建一个新目录。",
    "LIVED_NEEDS_INVALID": "虚拟身体初值必须是 0 到 1 之间的数字（0 表示不渴不饿）。",
    "FOREGROUND_NEEDS_CTRL_C": "这个服务是在前台运行的；请回到那个窗口按 Ctrl-C 停止。",
    "WORLD_CLOCK_MONOTONIC_VIOLATION": "给出的时间早于世界时钟上次提交点，单调时钟拒绝回拨（未改动数据，模型调用 0 次）。",
    "NOW_ISO_INVALID": "时间格式不合法；请写带时区的 ISO-8601 时间（例如 2026-11-12T08:00:00+00:00）。",
    "V03_CLOCK_INTERVAL_INVALID": "0.3 后台时钟推进间隔必须是合法数字（<= 0 表示关闭后台线程）。",
    "ADOPT_SOURCE_NOT_ABSOLUTE": "旧档来源要写绝对路径。",
    "ADOPT_TARGET_NOT_ABSOLUTE": "新实例目标要写绝对路径。",
    "ADOPT_SOURCE_LAYOUT_UNKNOWN": "这个来源不像迁移旧档（缺少 day/one-day 目录）。",
    "ADOPT_SOURCE_MISSING": "旧档缺少必要文件；先确认离线迁移完整，不会用默认值补齐。",
    "ADOPT_SOURCE_NOT_FROZEN": "旧档里还有 -wal/-shm，说明它没有干净停机冻结；先停掉并冻结来源。",
    "ADOPT_SOURCE_MAY_BE_RUNNING": "旧档记录显示仍在运行；先停掉来源，再执行绑定。",
    "ADOPT_WORLD_ID_MISMATCH": "旧档世界状态与显式给出的街区包 ID 不一致；换正确的包，或先核对旧档。",
    "ADOPT_WORLD_LOCATION_MISSING": "旧档世界状态没有位置信息，不能确认要保留的真实地点。",
    "ADOPT_MEMORY_OWNER_INVALID": "旧档里的 Memory owner 不是合法名字；不改写，先人工核对。",
    "ADOPT_MEMORY_UNHEALTHY": "旧档的 Memory（evidence/controls/authority/floor）没有通过一致性校验，拒绝导入。",
    "ADOPT_TARGET_RUNNING": "目标目录正在运行；先停止它。",
    "ADOPT_TARGET_EXISTS": "目标已存在（或已是实例）；为不覆盖活档，请换一个不存在的新目录。",
    "ADOPT_TARGET_NOT_A_DIRECTORY": "目标路径不是目录。",
    "ADOPT_TARGET_NOT_EMPTY": "目标目录里已经有文件；为不覆盖，请换一个不存在的新目录。",
    "ADOPT_TARGET_PREPARE_FAILED": "目标实例没有准备成功（Memory 未就绪）；修好后换个新目录重试，来源未改动。",
    "ADOPT_TARGET_WORLD_MISMATCH": "目标准备出的街区与显式包不一致；拒绝绑定。",
    "ADOPT_MEMORY_OWNER_MISMATCH": "旧档与目标的 Memory owner 不同；不会改绑。",
    "ADOPT_BINDING_INCOMPLETE": "目标实例的 Memory/世界绑定不完整；不会猜路径。",
    "ADOPT_BINDING_OUTSIDE_TARGET": "目标实例记录的路径不在目标目录内；拒绝写。",
    "ADOPT_RESTORE_FAILED": "恢复原卷时失败；来源未改动，目标可能半套，换一个新目录重试。",
    "ADOPT_VERIFY_FAILED": "恢复后读回校验没有通过；来源未改动，目标不完整。",
    "ADOPT_PATH_OVERLAP": "来源和目标不能是同一路径或互相包含。",
    "FIRST_PREPARE_IN_PROGRESS": "同一个目录正在首次准备中（另一个入口还没退出）；等它完成或结束后再打开。",
    "FIRST_PREPARE_INTERRUPTED_BUSY": "上次首次准备被中断，但旧材料暂时仍被占用，不能移到保留位置；先关掉残留进程再试，目录不会被删除。",
    "FIRST_PREPARE_MARKER_FAILED": "无法记录首次准备的归属标记；为避免留下无法恢复的半成品目录，先确认父目录可写再试。",
}


def _emit(payload: Mapping[str, Any], *, as_json: bool = False,
          text: Optional[str] = None) -> None:
    if as_json:
        sys.stdout.write(json.dumps(dict(payload), ensure_ascii=False, sort_keys=True) + "\n")
    elif text is not None:
        sys.stdout.write(text.rstrip("\n") + "\n")
    else:
        sys.stdout.write(json.dumps(dict(payload), ensure_ascii=False, sort_keys=True) + "\n")
    sys.stdout.flush()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _record_path(root: Path) -> Path:
    return root / "run" / RECORD_NAME


def _ready_path(root: Path) -> Path:
    return root / "run" / READY_NAME


def _managed_path(root: Path) -> Path:
    return root / "run" / MANAGED_NAME


def _is_managed(root: Path) -> bool:
    """Did *this* entry create the instance?  A foreign instance is never adopted."""

    return _read_json(_managed_path(root)).get("schema") == SCHEMA_MANAGED


def _managed_world_gate(record: Mapping[str, Any]) -> str:
    """本实例记录的世界动作 gate；旧记录没有 ``world_gate`` 时按旧开关还原。

    新实例在创建时写 ``world_gate: canonical``（日常默认）。旧记录若只有
    ``world_actions``，保留它当时的选择（true→canonical，false→off），不在读取时
    偷偷迁移；显式 ``--world-gate`` 仍可随时覆盖。
    """

    raw = str(record.get("world_gate") or "").strip().lower()
    if raw in WORLD_GATES:
        return raw
    if "world_actions" in record:
        return "canonical" if bool(record.get("world_actions")) else "off"
    return DEFAULT_WORLD_GATE


def _managed_config(root: Path) -> dict[str, Any]:
    """The entry's own bounded config: package identity, profile, run switches."""

    record = _read_json(_managed_path(root))
    gate = _managed_world_gate(record)
    return {
        "world_package": dict(record.get("world_package") or {}),
        "lived_needs": dict(record.get("lived_needs") or {}),
        "room_living": bool(record.get("room_living")),
        "world_gate": gate,
        "world_actions": gate != "off",
        "ambient_events": bool(record.get("ambient_events")),
    }


def _normalize_lived_needs(value: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """Explicit 0..1 initial values only; ``None`` means the v1 body (no profile)."""

    if value is None:
        return None
    out: dict[str, Any] = {"enabled": True}
    for name in ("hunger", "thirst", "toilet"):
        raw = value.get(name, 0.0)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise RuntimeError("LIVED_NEEDS_INVALID:%s" % name)
        number = float(raw)
        if not (0.0 <= number <= 1.0):
            raise RuntimeError("LIVED_NEEDS_INVALID:%s" % name)
        out[name] = number
    return out


def _lived_needs_from_args(args: argparse.Namespace) -> Optional[dict[str, Any]]:
    explicit_enable = bool(getattr(args, "lived_needs", False))
    explicit_disable = bool(getattr(args, "no_lived_needs", False))
    if explicit_enable and explicit_disable:
        raise RuntimeError("LIVED_NEEDS_INVALID:cannot combine --lived-needs and --no-lived-needs")
    if not explicit_enable:
        if any(getattr(args, name, None) is not None for name in
               ("lived_needs_hunger", "lived_needs_thirst", "lived_needs_toilet")):
            # Explicit values without the enabling switch would be silently ignored.
            raise RuntimeError("LIVED_NEEDS_INVALID:add --lived-needs to enable the profile")
        return None
    value = {
        "hunger": getattr(args, "lived_needs_hunger", None) or 0.0,
        "thirst": getattr(args, "lived_needs_thirst", None) or 0.0,
        "toilet": getattr(args, "lived_needs_toilet", None) or 0.0,
    }
    return _normalize_lived_needs(value)


def _resolve_run_switch(args: argparse.Namespace, name: str, stored: Any) -> bool:
    """An explicit on/off wins; otherwise the entry's last recorded choice applies."""

    value = getattr(args, name, None)
    if value is None:
        return bool(stored)
    return bool(value)


def _resolve_world_gate(args: argparse.Namespace, stored: Any) -> str:
    """World-action gate for one run: explicit flag wins, then the recorded choice.

    ``--world-gate off|shadow|canonical`` is the direct spelling; the older
    ``--world-actions`` / ``--no-world-actions`` remain as canonical/off aliases so an
    existing command line keeps its meaning.  With neither, the entry's own daily default
    is canonical -- an unset shell environment can no longer keep her indoors.
    """

    explicit = str(getattr(args, "world_gate", None) or "").strip().lower()
    if explicit:
        if explicit not in WORLD_GATES:
            raise RuntimeError("WORLD_GATE_INVALID")
        return explicit
    legacy = getattr(args, "world_actions", None)
    if legacy is not None:
        return "canonical" if bool(legacy) else "off"
    gate = str(stored or "").strip().lower()
    return gate if gate in WORLD_GATES else DEFAULT_WORLD_GATE


def _persist_run_switches(root: Path, *, room_living: bool,
                          world_gate: Optional[str] = None,
                          world_actions: Optional[bool] = None,
                          ambient_events: bool = False) -> None:
    path = _managed_path(root)
    record = _read_json(path)
    if not record:
        return
    if world_gate is None and world_actions is not None:
        gate = "canonical" if bool(world_actions) else "off"
    else:
        gate = str(world_gate or DEFAULT_WORLD_GATE).strip().lower()
    if gate not in WORLD_GATES:
        gate = DEFAULT_WORLD_GATE
    record.update({"room_living": bool(room_living),
                   "world_gate": gate,
                   "world_actions": gate != "off",
                   "ambient_events": bool(ambient_events)})
    _write_json(path, record)


def _same_world_package(existing: Mapping[str, Any], requested: Any) -> bool:
    """Compare the package's own id, not the directory it happens to live in."""

    if not requested:
        return True
    from components.phone import demo

    identity = demo.world_package_identity(demo.resolve_world_package(str(requested)))
    return str(identity.get("world_id") or "") == str(existing.get("world_id") or "")


def _config_conflict(marker: Mapping[str, Any], *, world_package: Optional[str],
                     lived_needs: Optional[Mapping[str, Any]]) -> Optional[str]:
    if world_package and not _same_world_package(
            dict(marker.get("world_package") or {}), world_package):
        return "NEED_NEW_ROOT_FOR_WORLD_PACKAGE"
    stored_needs = dict(marker.get("lived_needs") or {})
    if lived_needs is not None:
        if not stored_needs or not stored_needs.get("enabled"):
            return "NEED_NEW_ROOT_FOR_LIVED_NEEDS"
        for name in ("hunger", "thirst", "toilet"):
            if float(stored_needs.get(name, -1.0)) != float(lived_needs.get(name, -2.0)):
                return "NEED_NEW_ROOT_FOR_LIVED_NEEDS"
    return None


def _log_path(root: Path) -> Path:
    return root / "logs" / LOG_NAME


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dict(value) if isinstance(value, Mapping) else {}


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp-%d" % os.getpid())
    tmp.write_text(json.dumps(dict(payload), ensure_ascii=False, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, path)


def _pid_alive(pid: Any) -> bool:
    try:
        value = int(pid)
    except (TypeError, ValueError):
        return False
    if value <= 0:
        return False
    if os.name == "nt":
        # ``os.kill(pid, 0)`` terminates the process on Windows.
        from win_owner_pipe import process_alive

        return process_alive(value)
    try:
        os.kill(value, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _stop_request_path(root: Path) -> Path:
    return Path(root) / "run" / STOP_REQUEST_NAME


def _stop_nonce(environment: Optional[Mapping[str, str]] = None) -> str:
    source = os.environ if environment is None else environment
    return str(source.get(STOP_NONCE_ENV) or "")


def _human(code: str, detail: str = "") -> str:
    text = HUMAN_REASONS.get(str(code))
    if text:
        return text
    if str(code).startswith("GENESIS_REFUSED"):
        return "世界经济的初始化被拒绝（%s）；实例不完整，换一个新目录重试。" % code
    if str(code).startswith("CHILD_SERVICE_TIMEOUT"):
        return "服务子进程在等待时间内没有就绪（%s）；看实例 logs/ 下的日志。" % code
    tail = ("（原因代码 %s）" % code) if code else ""
    if detail:
        tail += "：%s" % detail
    return "没有成功%s。" % tail if tail else "没有成功。"


def _reason_of(exc: BaseException) -> str:
    """The owner's own uppercase prefix, if the exception carries one."""

    text = str(exc)
    head = text.split(":", 1)[0].strip()
    if head and head.isupper():
        return head
    return type(exc).__name__


def _refuse(reason: str, detail: str = "", *, text: Optional[str] = None,
            as_json: bool = False, extra: Optional[Mapping[str, Any]] = None) -> int:
    payload: dict[str, Any] = {"ok": False, "status": "BLOCKED", "reason": reason,
                               "detail": detail, "model_called": False}
    if extra:
        payload.update(extra)
    _emit(payload, as_json=as_json, text=None if as_json else (text or _human(reason, detail)))
    return EXIT_REFUSED


# ---------------------------------------------------------------------------------------------
# instance preparation
# ---------------------------------------------------------------------------------------------


def _default_authority(root: Path) -> Path:
    """删除底账放在实例业务根之外的同级目录；不跟随实例备份一起回滚。"""

    return root.parent / (root.name + "-memory-authority") / "authority.db"


def _default_v02_control_root(root: Path) -> Path:
    """v0.2 遗忘高水位与 V-C 水印独立放在业务存档根目录外，避免回滚业务快照时一并回退。"""

    return root.parent / (root.name + "-memory-authority") / "v02-control"


def _model_configured(environment: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
    """纯读配置，不发请求；把 ``NYA02_MODEL_ENV_FILE`` 读进一份临时 env 再判断。"""

    from components.phone import life as phone_life

    env = dict(os.environ if environment is None else environment)
    try:
        from autonomous_life_assembly import load_model_env_file

        load_model_env_file(env)
    except Exception:
        pass
    try:
        return dict(phone_life.check_model(env))
    except Exception as exc:
        return {"configured": False, "detail": type(exc).__name__}


def _package_reading_material(world_package: Optional[str]) -> dict[str, Any]:
    """The selected package's own public reading material, if it declares one.

    The world package is the content source: ``content.json`` may carry a
    ``reading_material`` entry (title/author/source/content).  A new root gets
    that text as a real Supply artifact through the existing ``prepare_demo``
    path.  Nothing is fetched from the network and no material is invented here;
    a package without the entry keeps the previous behaviour (no material).
    """

    empty = {"title": "", "content": None, "source": None}
    if not world_package:
        return empty
    from components.phone import demo

    try:
        package_dir = demo.resolve_world_package(world_package)
        document = json.loads((Path(package_dir) / "content.json").read_text(
            encoding="utf-8"))
    except Exception:
        return empty
    if not isinstance(document, Mapping):
        return empty
    entries = document.get("entries")
    entry = entries.get("reading_material") if isinstance(entries, Mapping) else None
    if not isinstance(entry, Mapping):
        return empty
    title = str(entry.get("title") or "").strip()
    content = entry.get("content")
    if not title or not isinstance(content, str) or not content.strip():
        return empty
    return {
        "title": title[:200],
        "content": content,
        "source": entry.get("source") or None,
        "work": entry.get("work") or None,
        "author": entry.get("author") or None,
        "excerpt_note": entry.get("excerpt_note") or None,
    }


def _is_instance(root: Path) -> bool:
    from components.phone import service as phone_service

    try:
        phone_service.load_instance(root)
    except Exception:
        return False
    return True


def bootstrap_living_foundation_state(
    root: Path,
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Idempotently seed calm default living-foundation files ONLY when absent on disk.

    Intended strictly for managed NyAiro instances inside ``_ensure_instance(...)``.
    Never overwrites existing state files and never invokes any LLM (``llm_calls == 0``).
    """

    root_path = Path(root)
    effective_iso = str(now_iso).strip() if isinstance(now_iso, str) and now_iso.strip() else _now_iso()
    now_dt = _parse_any_iso_utc(effective_iso)
    if now_dt is None:
        effective_iso = _now_iso()
        now_dt = _parse_any_iso_utc(effective_iso) or datetime.now(timezone.utc)

    created: list[str] = []
    skipped_existing: list[str] = []

    def _seed_if_absent(rel_key: str, target_path: Path, builder: Any) -> None:
        if target_path.is_symlink() or target_path.exists():
            skipped_existing.append(rel_key)
            return
        parent = target_path.parent
        if parent.exists() and parent.is_symlink():
            skipped_existing.append(rel_key)
            return
        payload = builder()
        if not isinstance(payload, Mapping):
            return
        parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json_0600(target_path, payload)
        created.append(rel_key)

    # 1. phone/v03_clock_state.json
    def _build_v03_clock() -> dict[str, Any]:
        try:
            from components.life.scripts import v03_clock_evaporation as v03_clk
        except Exception:  # pragma: no cover
            import v03_clock_evaporation as v03_clk  # type: ignore[no-redef]
        state = v03_clk.default_v03_clock_state()
        clk_dt = v03_clk._parse_iso(effective_iso)
        state["updated_at"] = effective_iso
        state["world_clock"]["last_committed_at"] = effective_iso
        state["world_clock"]["ambient_date"] = v03_clk._to_local_business(clk_dt).strftime("%Y-%m-%d")
        return state

    _seed_if_absent(
        "phone/v03_clock_state.json",
        root_path / "phone" / "v03_clock_state.json",
        _build_v03_clock,
    )

    # 2. phone/v03_ecology.json
    def _build_v03_ecology() -> dict[str, Any]:
        try:
            from components.world.scripts import v03_economy_illness_bridge as v03_eco
        except Exception:  # pragma: no cover
            import v03_economy_illness_bridge as v03_eco  # type: ignore[no-redef]
        state = v03_eco.default_ecology_state()
        state["updated_at"] = effective_iso
        state["illness"]["phase"] = "healthy"
        rb = state.setdefault("reality_bridge", {})
        policy = rb.setdefault("outbound_policy", {})
        policy["enabled"] = True
        state["proactive_policy"] = {"enabled": True}
        return state

    _seed_if_absent(
        "phone/v03_ecology.json",
        root_path / "phone" / "v03_ecology.json",
        _build_v03_ecology,
    )

    # 3. world/v04_neighborhood_state.json
    def _build_v04_neighborhood() -> dict[str, Any]:
        try:
            from components.world.scripts import v04_neighborhood_living as v04_nb
        except Exception:  # pragma: no cover
            import v04_neighborhood_living as v04_nb  # type: ignore[no-redef]
        state = v04_nb.default_state()
        state["updated_at"] = effective_iso
        env = state.setdefault("environment", {})
        env["weather"] = "clear"
        env.setdefault("airflow", "medium")
        env["season"] = None
        env["season_explicit"] = False
        env.setdefault("weather_slot_key", None)
        env.setdefault("manual_pin_until", None)
        env["updated_at"] = None
        return state

    _seed_if_absent(
        "world/v04_neighborhood_state.json",
        root_path / "world" / "v04_neighborhood_state.json",
        _build_v04_neighborhood,
    )

    # 4. phone/autonomy_rhythm.json
    def _build_autonomy_rhythm() -> dict[str, Any]:
        from components.phone import autonomy_rhythm_view as ar_view
        state = ar_view.default_autonomy_rhythm_state()
        state["updated_at"] = effective_iso
        return state

    _seed_if_absent(
        "phone/autonomy_rhythm.json",
        root_path / "phone" / "autonomy_rhythm.json",
        _build_autonomy_rhythm,
    )

    # 5. life/everyday_desires.json
    def _build_everyday_desires() -> dict[str, Any]:
        try:
            from components.life.scripts import everyday_desire_lifecycle as edl
        except Exception:  # pragma: no cover
            import everyday_desire_lifecycle as edl  # type: ignore[no-redef]
        state = edl.default_everyday_desire_state()
        state["updated_at"] = effective_iso
        return state

    _seed_if_absent(
        "life/everyday_desires.json",
        root_path / "life" / "everyday_desires.json",
        _build_everyday_desires,
    )

    # 6. world/v05_living_town.json
    def _build_v05_living_town() -> dict[str, Any]:
        try:
            from components.world.scripts import v05_living_town_engine as v05_town
        except Exception:  # pragma: no cover
            import v05_living_town_engine as v05_town  # type: ignore[no-redef]
        town_dt = v05_town._parse_now(effective_iso)
        ctx = v05_town._extract_world_context_zero_write(root_path, town_dt)
        state = v05_town._default_state(ctx)
        state["updated_at"] = effective_iso
        state["last_pulse_at"] = effective_iso
        return state

    _seed_if_absent(
        "world/v05_living_town.json",
        root_path / "world" / "v05_living_town.json",
        _build_v05_living_town,
    )

    # 7. life/v05_inner_spark.json
    def _build_v05_inner_spark() -> dict[str, Any]:
        try:
            from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark
        except Exception:  # pragma: no cover
            import v05_dreams_desires_foreshadow as v05_spark  # type: ignore[no-redef]
        state = v05_spark._empty_state()
        state["updated_at"] = effective_iso
        return state

    _seed_if_absent(
        "life/v05_inner_spark.json",
        root_path / "life" / "v05_inner_spark.json",
        _build_v05_inner_spark,
    )

    # 8. life/v09_daily_living_state.json
    def _build_v09_daily_living() -> dict[str, Any]:
        try:
            from components.life.scripts import v09_daily_living_routine as v09_day
        except Exception:  # pragma: no cover
            import v09_daily_living_routine as v09_day  # type: ignore[no-redef]
        day_dt = v09_day._parse_now(effective_iso)
        state = v09_day._default_state(day_dt)
        state["updated_at"] = effective_iso
        return state

    _seed_if_absent(
        "life/v09_daily_living_state.json",
        root_path / "life" / "v09_daily_living_state.json",
        _build_v09_daily_living,
    )

    return {
        "ok": True,
        "root": str(root_path),
        "bootstrapped_at": effective_iso,
        "created": created,
        "skipped_existing": skipped_existing,
        "created_count": len(created),
        "llm_calls": 0,
    }


def bootstrap_extended_living_siblings(
    root: Path | str,
    *,
    now_iso: Optional[str] = None,
    enable_dynamic_catalog: bool = True,
) -> dict[str, Any]:
    """Opt-in idempotent seeding of extended v0.5/v0.9 living sibling state files.

    Kept strictly separate from ``bootstrap_living_foundation_state`` (which always
    creates its fixed 8 files). Never overwrites existing files and respects
    symlink safety.
    """

    root_path = Path(root)
    effective_iso = now_iso or _now_iso()
    if root_path.is_symlink() or not root_path.exists() or not root_path.is_dir():
        return {
            "ok": False,
            "root": str(root_path),
            "bootstrapped_at": effective_iso,
            "created": [],
            "skipped_existing": [],
            "created_count": 0,
            "llm_calls": 0,
            "reason": "ROOT_UNAVAILABLE_OR_SYMLINK",
        }

    created: list[str] = []
    skipped_existing: list[str] = []

    def _seed_sibling_if_absent(
        rel_path: str,
        target: Path,
        builder: Any,
    ) -> None:
        if target.parent.is_symlink() or target.is_symlink() or target.exists():
            skipped_existing.append(rel_path)
            return
        try:
            payload = builder()
        except Exception:
            return
        if not isinstance(payload, Mapping):
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json_0600(target, dict(payload))
        created.append(rel_path)

    # 1. phone/character_pack_state.json
    def _build_character_pack() -> dict[str, Any]:
        from components.phone import sensory_character_view as scv
        state = scv.default_character_pack_state()
        state["updated_at"] = effective_iso
        return state

    _seed_sibling_if_absent(
        "phone/character_pack_state.json",
        root_path / "phone" / "character_pack_state.json",
        _build_character_pack,
    )

    # 2. phone/emotional_tension.json
    def _build_emotional_tension() -> dict[str, Any]:
        from components.phone import emotional_tension_view as etv
        state = etv.default_emotional_tension_state(root_path)
        state["updated_at"] = effective_iso
        return state

    _seed_sibling_if_absent(
        "phone/emotional_tension.json",
        root_path / "phone" / "emotional_tension.json",
        _build_emotional_tension,
    )

    # 3. phone/adult_intimacy.json (gate closed, DRAFT seed)
    def _build_adult_intimacy() -> dict[str, Any]:
        from components.phone import adult_intimacy_view as aiv
        char_ctx = aiv._load_character_context(root_path, subject_view=True)
        state = aiv._default_state(char_ctx)
        if isinstance(state.get("gate"), dict):
            state["gate"]["adult_confirmed"] = False
        if isinstance(state.get("seed"), dict):
            state["seed"]["seed_status"] = "DRAFT"
        state["updated_at"] = effective_iso
        return state

    _seed_sibling_if_absent(
        "phone/adult_intimacy.json",
        root_path / "phone" / "adult_intimacy.json",
        _build_adult_intimacy,
    )

    # 4. life/v09_true_stance_state.json
    def _build_true_stance() -> dict[str, Any]:
        try:
            from components.life.scripts import v09_true_stance_engine as v09_ts
        except Exception:  # pragma: no cover
            import v09_true_stance_engine as v09_ts  # type: ignore[no-redef]
        state = v09_ts._empty_state()
        state["updated_at"] = effective_iso
        return state

    _seed_sibling_if_absent(
        "life/v09_true_stance_state.json",
        root_path / "life" / "v09_true_stance_state.json",
        _build_true_stance,
    )

    # 5. life/life_dwell.json
    def _build_life_dwell() -> dict[str, Any]:
        try:
            from components.life.scripts import life_dwell as ld
        except Exception:  # pragma: no cover
            import life_dwell as ld  # type: ignore[no-redef]
        state = ld.default_life_dwell_state()
        state["updated_at"] = effective_iso
        return state

    _seed_sibling_if_absent(
        "life/life_dwell.json",
        root_path / "life" / "life_dwell.json",
        _build_life_dwell,
    )

    # 6. world/dynamic_content_catalog.json (opt-in calm starter, auto_refresh_enabled=True)
    if enable_dynamic_catalog:
        def _build_dynamic_catalog() -> dict[str, Any]:
            try:
                from components.world.scripts import world_content_catalog as wcc
            except Exception:  # pragma: no cover
                import world_content_catalog as wcc  # type: ignore[no-redef]
            state = wcc._empty_state(None)
            state["auto_refresh_enabled"] = True
            state["auto_refresh_interval_hours"] = 24
            state["auto_refresh_stores"] = [
                "convenience_store",
                "bakery_corner",
                "old_bookshop",
            ]
            state["bootstrapped_at"] = effective_iso
            state["updated_at"] = None
            return state

        _seed_sibling_if_absent(
            "world/dynamic_content_catalog.json",
            root_path / "world" / "dynamic_content_catalog.json",
            _build_dynamic_catalog,
        )

    return {
        "ok": True,
        "root": str(root_path),
        "bootstrapped_at": effective_iso,
        "created": created,
        "skipped_existing": skipped_existing,
        "created_count": len(created),
        "llm_calls": 0,
    }


def _parse_starter_objects(raw_values: Any) -> list[str]:
    if not raw_values:
        return []
    items = [raw_values] if isinstance(raw_values, str) else list(raw_values)
    out: list[str] = []
    for entry in items:
        for part in str(entry or "").replace("，", ",").split(","):
            clean = " ".join(part.split()).strip()
            if clean and clean not in out:
                out.append(clean[:80])
                if len(out) >= 2:
                    return out
    return out


def _is_forget_barrier_fail_closed_zero_write(root: Path) -> bool:
    """Zero-write fail-closed check against ``v02_representation_lease_forget``."""

    if root.is_symlink():
        return True
    try:
        from components.life.scripts import v02_representation_lease_forget as _rlf
    except Exception:  # pragma: no cover
        try:
            import v02_representation_lease_forget as _rlf  # type: ignore[no-redef]
        except Exception:
            return True
    try:
        resolved = root.resolve()
        barrier = _rlf.load_unified_forget_barrier_readonly(resolved)
        return not isinstance(barrier, Mapping) or bool(barrier.get("fail_closed"))
    except Exception:
        return True


def _seed_hatched_starter_objects_to_matter(
    root: Path,
    starter_objects: list[str] | tuple[str, ...],
    *,
    now_iso: Optional[str] = None,
) -> dict[str, Any]:
    """Seed up to 2 starter objects into ``world/v08_matter_space.json`` safely."""

    if not starter_objects:
        return {"ok": True, "seeded": [], "skipped": [], "llm_calls": 0}
    if _is_forget_barrier_fail_closed_zero_write(root):
        return {
            "ok": False,
            "barrier_fail_closed": True,
            "seeded": [],
            "skipped": [],
            "llm_calls": 0,
        }

    try:
        from components.world.scripts import v08_universal_matter as _matter
    except Exception:  # pragma: no cover
        try:
            import v08_universal_matter as _matter  # type: ignore[no-redef]
        except Exception:
            return {"ok": False, "reason": "V08_MATTER_UNAVAILABLE", "seeded": [], "llm_calls": 0}

    mpath = _matter.state_path(root)
    if root.is_symlink() or mpath.parent.is_symlink() or mpath.is_symlink():
        return {"ok": False, "barrier_fail_closed": True, "seeded": [], "llm_calls": 0}

    effective_iso = now_iso or _now_iso()
    snap_state = _matter._read_state_zero_write(root)
    existing_objs = dict(snap_state.get("matter_objects") or {})

    seeded: list[dict[str, Any]] = []
    skipped: list[str] = []
    for idx, raw_name in enumerate(list(starter_objects)[:2]):
        label = str(raw_name or "").strip()[:60]
        if not label:
            continue
        object_id = f"starter_obj_{idx + 1}"
        if object_id in existing_objs:
            skipped.append(object_id)
            continue
        paper_like = any(tok in label for tok in ("本", "记", "纸", "画册", "速写", "信", "书"))
        if paper_like:
            item_kind = "paper"
        elif any(tok in label for tok in ("杯", "茶", "壶", "碗")):
            item_kind = "vessel"
        else:
            item_kind = "keepsake"

        placed_ok = False
        for target_zone in ("home_staging_corner", "dining_table", "home_desk"):
            try:
                _matter.partner_bring_item(
                    root,
                    {
                        "object_id": object_id,
                        "label_cn": label,
                        "item_kind": item_kind,
                        "target_parent_id": target_zone,
                        "paper_like": paper_like,
                    },
                    now_iso=effective_iso,
                )
                seeded.append(
                    {
                        "object_id": object_id,
                        "label_cn": label,
                        "item_kind": item_kind,
                        "target_parent_id": target_zone,
                    }
                )
                placed_ok = True
                break
            except Exception:
                continue
        if not placed_ok:
            skipped.append(object_id)

    return {"ok": True, "seeded": seeded, "skipped": skipped, "llm_calls": 0}


SCHEMA_FIRST_PREPARE = "nyairo.day.first-prepare.v1"
FIRST_PREPARE_MARKER_SUFFIX = ".nyairo-first-prepare.json"


def _first_prepare_marker_path(root: Path) -> Path:
    """The transaction marker lives beside the root, never inside it.

    ``demo.prepare_demo`` requires a brand-new root and creates it itself, so the
    ownership evidence has to be written before that call.  Keeping it adjacent
    also means a partial root is never modified just to record that it exists.
    """

    return root.parent / ("." + root.name + FIRST_PREPARE_MARKER_SUFFIX)


def _first_prepare_recovery_enabled() -> bool:
    """Interrupted-first-prepare recovery is a native Windows entry concern.

    POSIX/WSL keeps the original ``ROOT_NOT_EMPTY`` contract unchanged: an
    interrupted ``init`` still refuses an existing non-empty root.
    """

    return os.name == "nt"


def _begin_first_prepare(root: Path) -> Path:
    marker = _first_prepare_marker_path(root)
    marker.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json_0600(marker, {
        "schema": SCHEMA_FIRST_PREPARE,
        "root": str(root),
        "pid": os.getpid(),
        "created_at": _now_iso(),
        "nonce": secrets.token_hex(8),
        "stage": "prepare",
    })
    return marker


def _update_first_prepare_stage(root: Path, stage: str) -> None:
    marker = _first_prepare_marker_path(root)
    record = _read_json(marker)
    if record.get("schema") != SCHEMA_FIRST_PREPARE or record.get("root") != str(root):
        return
    record["stage"] = str(stage)
    try:
        _atomic_write_json_0600(marker, record)
    except OSError:
        pass


def _clear_first_prepare(root: Path) -> None:
    try:
        _first_prepare_marker_path(root).unlink()
    except OSError:
        pass


def _read_first_prepare(root: Path) -> dict[str, Any]:
    record = _read_json(_first_prepare_marker_path(root))
    if record.get("schema") != SCHEMA_FIRST_PREPARE or record.get("root") != str(root):
        return {}
    return record


def _quarantine_interrupted_root(root: Path, marker: Mapping[str, Any]) -> Path:
    """Rename one interrupted partial root to a unique sibling, never delete it."""

    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    nonce = (str(marker.get("nonce") or "").strip()[:8]
             or "%d" % os.getpid())
    base = root.parent / ("%s.nyairo-interrupted-%s-%s" % (root.name, stamp, nonce))
    target = base
    counter = 1
    while target.exists() or target.is_symlink():
        target = base.with_name("%s-%d" % (base.name, counter))
        counter += 1
    # Same-parent rename: keeps every file byte-for-byte as evidence.
    os.replace(root, target)
    return target


def _recover_interrupted_first_prepare(root: Path) -> Optional[Path]:
    """Recover only a root this entry itself was preparing when it was interrupted.

    The marker is the sole ownership evidence: it names this exact absolute root,
    the pid that started the first prepare, and the stage it reached.  A foreign,
    adopted, migrated or unknown non-empty root has no such marker, so it is left
    untouched and the caller keeps refusing with ``ROOT_NOT_EMPTY``.
    """

    if not _first_prepare_recovery_enabled():
        return None
    marker = _read_first_prepare(root)
    if not marker:
        return None
    pid = marker.get("pid")
    if _pid_alive(pid) and int(pid) != os.getpid():
        # Another entry is still inside its own first prepare for this same root.
        raise RuntimeError("FIRST_PREPARE_IN_PROGRESS:%s" % pid)
    try:
        target = _quarantine_interrupted_root(root, marker)
    except OSError as exc:
        # Windows may still hold a handle (an orphaned Supply, a scanner, ...).
        # Do not delete or overwrite anything; report the stage and keep the scene.
        raise RuntimeError("FIRST_PREPARE_INTERRUPTED_BUSY:%s:%s"
                           % (marker.get("stage") or "prepare", type(exc).__name__)) from exc
    _clear_first_prepare(root)
    return target


def _admit_prepare_root(root: Path) -> Optional[Path]:
    """Allow a brand-new root, or recover our own interrupted first prepare.

    Returns the quarantine path when an interrupted partial root was moved aside.
    Raises the same named reasons the old inline checks used, so callers and the
    human text stay unchanged for every non-owned directory.
    """

    if not root.is_absolute():
        raise RuntimeError("ROOT_NOT_ABSOLUTE")
    recovered: Optional[Path] = None
    if root.exists():
        if not root.is_dir():
            raise RuntimeError("ROOT_NOT_A_DIRECTORY")
        if any(root.iterdir()):
            recovered = _recover_interrupted_first_prepare(root)
            if recovered is None:
                raise RuntimeError("ROOT_NOT_EMPTY")
        else:
            # demo.prepare_demo 只接受“不存在”的新根；空目录也拒绝，避免悄悄占用别人的目录。
            raise RuntimeError("ROOT_EXISTS")
    return recovered


def _ensure_instance(root: Path, *, authority: Optional[Path] = None,
                     run_id: Optional[str] = None,
                     world_package: Optional[str] = None,
                     lived_needs: Optional[Mapping[str, Any]] = None,
                     no_lived_needs: bool = False,
                     starter_reading: bool = False,
                     opening_sentence: Optional[str] = None,
                     starter_objects: Optional[Any] = None,
                     include_extended_siblings: bool = False) -> dict[str, Any]:
    """Prepare exactly one new instance, or reuse the one already at ``root``.

    Package/profile are *creation* choices: an existing managed root accepts the
    same package/profile (no rewrite) and refuses a different one with a named
    "use a new root" reason.  Room-living / local-action switches are run-time
    choices and live in the same small marker, not in world/body data.
    """

    from components.phone import demo, life as phone_life, service as phone_service

    clean_opening = " ".join(str(opening_sentence or "").split()).strip()
    parsed_starters = _parse_starter_objects(starter_objects)

    if _is_instance(root):
        if not _is_managed(root):
            return {"ok": False, "status": "BLOCKED", "root": str(root), "created": False,
                    "reason": "INSTANCE_NOT_CREATED_BY_THIS_ENTRY",
                    "detail": "an existing instance without this entry's managed marker is "
                              "never adopted, migrated or given a new Memory"}
        marker = _managed_config(root)
        conflict = _config_conflict(marker, world_package=world_package,
                                    lived_needs=lived_needs)
        if conflict:
            return {"ok": False, "status": "BLOCKED", "root": str(root), "created": False,
                    "reason": conflict,
                    "detail": "creation choices are fixed for an existing root; "
                              "use a brand-new directory"}
        reloaded = phone_service.load_instance(root)
        memory = phone_life.enable_instance_memory(
            root, None, MEMORY_OPERATION_KEY,
            authority_path=authority or _default_authority(root))
        foundation_bootstrap = bootstrap_living_foundation_state(root)

        ring_unlock_receipt = None
        starter_matter_receipt = None
        if clean_opening or parsed_starters:
            from components.worldgen import generator as wg_gen

            ring_snap = wg_gen.read_ring_unlock_state_zero_write(root)
            if not ring_snap.get("exists") and not ring_snap.get("barrier_fail_closed"):
                legacy_gen = wg_gen.hatch_world_from_three_inputs(
                    opening_sentence_cn=(
                        clean_opening
                        or str(marker.get("opening_sentence") or "日常镇域旧档住处")
                    ),
                    starter_objects=parsed_starters,
                    is_legacy_upgrade=True,
                )
                ring_unlock_receipt = wg_gen.write_ring_unlock_state_from_generated(
                    root, legacy_gen, is_legacy_upgrade=True, now_iso=_now_iso()
                )
                starter_matter_receipt = _seed_hatched_starter_objects_to_matter(
                    root, legacy_gen.starter_objects, now_iso=_now_iso()
                )
            elif parsed_starters:
                starter_matter_receipt = _seed_hatched_starter_objects_to_matter(
                    root, parsed_starters, now_iso=_now_iso()
                )

        extended_bootstrap = (
            bootstrap_extended_living_siblings(root)
            if include_extended_siblings
            else None
        )
        out_existing: dict[str, Any] = {
            "ok": str(memory.get("status")) == "READY",
            "status": "ALREADY_PREPARED",
            "root": str(root),
            "created": False,
            "phone": dict(reloaded),
            "memory": memory,
            "living_foundation_bootstrap": foundation_bootstrap,
            "config": marker,
        }
        if ring_unlock_receipt is not None:
            out_existing["ring_unlocks"] = ring_unlock_receipt
        if starter_matter_receipt is not None:
            out_existing["starter_matter"] = starter_matter_receipt
        if extended_bootstrap is not None:
            out_existing["extended_living_siblings"] = extended_bootstrap
        return out_existing

    recovered_root = _admit_prepare_root(root)

    effective_lived_needs = lived_needs
    if effective_lived_needs is None and not no_lived_needs:
        effective_lived_needs = {"enabled": True, "hunger": 0.0, "thirst": 0.0, "toilet": 0.0}

    hatched_state = None
    tmp_hatched_base: Optional[Path] = None
    effective_world_package = world_package
    if not world_package and clean_opening:
        import shutil
        from components.worldgen import generator as wg_gen

        seed_src = f"{clean_opening}|{'|'.join(parsed_starters)}|{run_id or root.name}"
        hatched_seed = int.from_bytes(sha256(seed_src.encode("utf-8")).digest()[:4], "big") % (2**31 - 1) or 1
        hatched_state = wg_gen.hatch_world_from_three_inputs(
            opening_sentence_cn=clean_opening,
            starter_objects=parsed_starters,
            is_legacy_upgrade=False,
        )
        tmp_hatched_base = Path(tempfile.mkdtemp(prefix="nyairo-hatched-pkg-"))
        tmp_pkg_dir = tmp_hatched_base / "world_pkg"
        wg_gen.materialize_hatched_package(hatched_state, tmp_pkg_dir, seed=hatched_seed)
        effective_world_package = str(tmp_pkg_dir)

    # Record, before the first byte is written, that *this entry* owns the
    # prepare.  If the process is killed mid-prepare (the native desktop start
    # deadline), the next open sees this marker and can move the partial root
    # aside instead of refusing it forever with ROOT_NOT_EMPTY.
    try:
        _begin_first_prepare(root)
    except OSError as exc:
        raise RuntimeError("FIRST_PREPARE_MARKER_FAILED:%s" % type(exc).__name__) from exc

    try:
        reading = _package_reading_material(effective_world_package)
        # 包自带阅读材料优先；只有在明确 opt-in 且包没有声明时才用主题+seed 的本地分页读物。
        starter = bool(starter_reading) and reading["content"] is None
        prepared = demo.prepare_demo(
            root, with_world=True,
            # 阅读材料只来自所选世界包自己的 content.json；没有声明就不预置。
            # 不预置占位作品：第一件作品由自己产生，或由操作者 import 显式给。
            reading_title=reading["title"], reading_content=reading["content"],
            starter_reading=starter,
            seed_work_artifact=False,
            run_id=run_id,
            world_package=effective_world_package,
            lived_needs=effective_lived_needs)
        prepared["package_reading_material"] = reading
        _update_first_prepare_stage(root, "prepared")
    finally:
        if tmp_hatched_base is not None:
            import shutil
            shutil.rmtree(tmp_hatched_base, ignore_errors=True)

    # The instance now exists on disk (prepare_demo writes instance.json before
    # returning); from here on a retry takes the managed-instance path, so the
    # first-prepare transaction is complete.
    _clear_first_prepare(root)

    package_identity = dict(prepared.get("world_package") or {})
    body_dir = Path(str(prepared["world_home"])) / "data" / "body"
    lived_report = None
    if effective_lived_needs:
        from body_lived_needs_enable import enable_profile

        lived_report = enable_profile(
            body_dir, hunger=float(effective_lived_needs["hunger"]),
            thirst=float(effective_lived_needs["thirst"]),
            toilet=float(effective_lived_needs["toilet"]),
            note="nyairo_day explicit virtual profile; not a human measurement")
    target_authority = authority or _default_authority(root)
    managed_doc: dict[str, Any] = {
        "schema": SCHEMA_MANAGED, "created_at": _now_iso(), "root": str(root),
        "memory_authority": str(target_authority),
        "world_package": package_identity,
        "lived_needs": dict(effective_lived_needs or {}),
        "room_living": False, "world_gate": DEFAULT_WORLD_GATE,
        "world_actions": DEFAULT_WORLD_GATE != "off", "ambient_events": False,
        "note": "this instance was created by scripts/nyairo_day.py; foreign instances are never adopted",
    }
    if hatched_state is not None:
        managed_doc["opening_sentence"] = clean_opening
        managed_doc["starter_objects"] = list(hatched_state.starter_objects)
        managed_doc["hatched_world"] = {
            "terrain_base": hatched_state.terrain_base,
            "climate_bias": hatched_state.climate_bias,
            "outdoor_drying_zone": hatched_state.outdoor_drying_zone,
        }
    # 先留归管标记：即使 Memory 这一步失败，重试 start 也只修 Memory，不会重建实例、不会接管别人的根。
    _write_json(_managed_path(root), managed_doc)
    memory = phone_life.enable_instance_memory(
        root, None, MEMORY_OPERATION_KEY, authority_path=target_authority)
    foundation_bootstrap = (
        bootstrap_living_foundation_state(root)
        if _is_instance(root) and _is_managed(root)
        else None
    )

    ring_unlock_receipt = None
    starter_matter_receipt = None
    if hatched_state is not None and _is_instance(root) and _is_managed(root):
        from components.worldgen import generator as wg_gen

        ring_unlock_receipt = wg_gen.write_ring_unlock_state_from_generated(
            root, hatched_state, is_legacy_upgrade=False, now_iso=_now_iso()
        )
        starter_matter_receipt = _seed_hatched_starter_objects_to_matter(
            root, hatched_state.starter_objects, now_iso=_now_iso()
        )

    extended_bootstrap = (
        bootstrap_extended_living_siblings(root)
        if include_extended_siblings and _is_instance(root) and _is_managed(root)
        else None
    )
    out_new: dict[str, Any] = {
        "ok": str(memory.get("status")) == "READY", "status": "PREPARED", "root": str(root),
        "created": True, "prepared": prepared, "memory": memory,
        "lived_needs": lived_report,
        "living_foundation_bootstrap": foundation_bootstrap,
        "config": _managed_config(root),
        "phone": phone_service.load_instance(root),
    }
    if recovered_root is not None:
        out_new["recovered_interrupted_root"] = str(recovered_root)
    if ring_unlock_receipt is not None:
        out_new["ring_unlocks"] = ring_unlock_receipt
    if starter_matter_receipt is not None:
        out_new["starter_matter"] = starter_matter_receipt
    if extended_bootstrap is not None:
        out_new["extended_living_siblings"] = extended_bootstrap
    return out_new


# ---------------------------------------------------------------------------------------------
# explicit native adoption of one offline migrated snapshot
# ---------------------------------------------------------------------------------------------

SCHEMA_ADOPT = "nyairo.day.adopt.v1"
_MEMORY_OWNER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _adopt_day_root(source: Path) -> Path:
    """``<archive>/day`` when present, else the archive root itself if it *is* a day root."""

    if (source / "day" / "one-day").is_dir():
        return source / "day"
    if (source / "one-day").is_dir():
        return source
    raise RuntimeError("ADOPT_SOURCE_LAYOUT_UNKNOWN")


def _adopt_first(environment: Mapping[str, Any], names: tuple[str, ...]) -> Optional[str]:
    for name in names:
        value = str(environment.get(name) or "").strip()
        if value:
            return value
    return None


def _adopt_inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):
        return False


def _adopt_source_volumes(source: Path, world_package: str) -> dict[str, Any]:
    """Verify the frozen offline volumes *before* a single byte lands in the target.

    The source is read-only and its recorded WSL paths/processes/endpoints are never used:
    only the four governance files, the world state the owner actually wrote, and the owner
    name are read.  A source that is still writable (WAL/SHM) or claims to be running is
    refused rather than copied half-way.
    """

    from components.phone import demo, life as phone_life

    day = _adopt_day_root(source)
    one_day = day / "one-day"
    authority_dir = source / "day-memory-authority"
    if not authority_dir.is_dir():
        authority_dir = day.parent / "day-memory-authority"
    volumes: dict[str, Path] = {
        "evidence": one_day / "life" / "memory" / "evidence.db",
        "controls": one_day / "life" / "memory" / "controls.db",
        "authority": authority_dir / "authority.db",
        "floor": authority_dir / "authority.db.floor.json",
        "world_state": one_day / "world-home" / "data" / "world" / "world_state.json",
        "world_timeline": one_day / "world-home" / "data" / "world" / "world_timeline.json",
    }
    for label, path in volumes.items():
        if not path.is_file():
            raise RuntimeError("ADOPT_SOURCE_MISSING:%s" % label)
    for label in ("evidence", "controls", "authority"):
        for suffix in ("-wal", "-shm"):
            sidecar = Path(str(volumes[label]) + suffix)
            if sidecar.exists():
                raise RuntimeError("ADOPT_SOURCE_NOT_FROZEN:%s%s" % (label, suffix))
    record = _read_json(day / "run" / RECORD_NAME)
    if str(record.get("status") or "").strip().upper() == "RUNNING":
        raise RuntimeError("ADOPT_SOURCE_MAY_BE_RUNNING")

    try:
        package_dir = demo.resolve_world_package(world_package)
        identity = demo.world_package_identity(package_dir)
    except demo.PhoneDemoError as exc:
        raise RuntimeError(str(exc)) from exc
    state = _read_json(volumes["world_state"])
    world_id = str(identity.get("world_id") or "")
    if str(state.get("world_id") or "") != world_id:
        raise RuntimeError("ADOPT_WORLD_ID_MISMATCH:source=%s package=%s"
                           % (state.get("world_id"), world_id))
    location = state.get("location")
    if not isinstance(location, Mapping) or not str(location.get("place_id") or ""):
        raise RuntimeError("ADOPT_WORLD_LOCATION_MISSING")

    nested = _read_json(one_day / "instance.json")
    environment = nested.get("environment") if isinstance(nested, Mapping) else None
    environment = dict(environment) if isinstance(environment, Mapping) else {}
    names = phone_life.memory_env_names()
    owner = _adopt_first(environment, names["owner"]) or phone_life.MEMORY_DEFAULT_OWNER
    if not _MEMORY_OWNER_RE.match(owner):
        raise RuntimeError("ADOPT_MEMORY_OWNER_INVALID")

    probe_env = {
        names["database"][0]: str(volumes["evidence"]),
        names["controls"][0]: str(volumes["controls"]),
        names["authority"][0]: str(volumes["authority"]),
        names["authority_min_seq"][0]: "0",
        names["owner"][0]: owner,
    }
    health = phone_life.check_memory(probe_env, phone={"subject": owner})
    if str(health.get("status")) != "READY":
        raise RuntimeError("ADOPT_MEMORY_UNHEALTHY:%s"
                           % (health.get("reason") or health.get("status")))
    return {
        "day": day, "one_day": one_day, "volumes": volumes, "owner": owner,
        "package_dir": package_dir, "package_identity": dict(identity),
        "world_state": state, "health": health,
    }


def _adopt_copy(src: Path, dest: Path) -> None:
    """Atomic file replace into a target that is known not to be running."""

    import shutil

    dest.parent.mkdir(parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm"):
        sidecar = Path(str(dest) + suffix)
        if sidecar.exists():
            sidecar.unlink()
    temporary = dest.with_name(dest.name + ".adopt-%d.tmp" % os.getpid())
    shutil.copyfile(src, temporary)
    os.replace(temporary, dest)


def _adopt_snapshot(source: Path, target: Path, world_package: str,
                    authority: Optional[Path] = None, *,
                    prepare_target: Optional[Any] = None) -> dict[str, Any]:
    """Bind one already-migrated offline snapshot into a brand-new instance at ``target``.

    Steps, in this order: verify the frozen source volumes and the explicitly named world
    package; prepare a *new* root through the existing owner initialisation path
    (``_ensure_instance``); only then atomically replace the fresh empty Memory/world files
    with the verified originals and re-read the target with the same read-only probe.  The
    source is never written to, and a non-empty or running target is refused untouched.
    """

    from components.phone import life as phone_life, service as phone_service

    source = Path(source).expanduser()
    target = Path(target).expanduser()
    if not source.is_absolute():
        raise RuntimeError("ADOPT_SOURCE_NOT_ABSOLUTE")
    if not target.is_absolute():
        raise RuntimeError("ADOPT_TARGET_NOT_ABSOLUTE")
    if not source.is_dir():
        raise RuntimeError("ADOPT_SOURCE_MISSING:root")
    if target == source or source in target.parents or target in source.parents:
        raise RuntimeError("ADOPT_PATH_OVERLAP")

    snapshot = _adopt_source_volumes(source, world_package)

    # A target is only ever a path that does not exist yet: never an existing live archive,
    # never a non-empty directory, never a running root.
    if _record_running(target):
        raise RuntimeError("ADOPT_TARGET_RUNNING")
    if _is_instance(target):
        raise RuntimeError("ADOPT_TARGET_EXISTS")
    if target.exists():
        if not target.is_dir():
            raise RuntimeError("ADOPT_TARGET_NOT_A_DIRECTORY")
        if any(target.iterdir()):
            raise RuntimeError("ADOPT_TARGET_NOT_EMPTY")
        raise RuntimeError("ADOPT_TARGET_EXISTS")

    if prepare_target is None:
        def prepare_target() -> dict[str, Any]:
            return _ensure_instance(target, authority=authority,
                                    world_package=str(snapshot["package_dir"]))
    prepared = prepare_target()
    if not prepared.get("ok"):
        memory = dict(prepared.get("memory") or {})
        raise RuntimeError("ADOPT_TARGET_PREPARE_FAILED:%s"
                           % (prepared.get("reason") or memory.get("reason")
                              or memory.get("status") or "UNKNOWN"))
    if _record_running(target):
        raise RuntimeError("ADOPT_TARGET_RUNNING")

    target_instance = phone_service.load_instance(target)
    nested = _read_json(target / "one-day" / "instance.json")
    environment = nested.get("environment") if isinstance(nested, Mapping) else None
    environment = dict(environment) if isinstance(environment, Mapping) else {}
    names = phone_life.memory_env_names()
    dest_evidence = _adopt_first(environment, names["database"])
    dest_controls = _adopt_first(environment, names["controls"])
    dest_authority = _adopt_first(environment, names["authority"])
    target_owner = _adopt_first(environment, names["owner"]) or phone_life.MEMORY_DEFAULT_OWNER
    world_home = str(target_instance.get("world_home") or "").strip()
    if not (dest_evidence and dest_controls and dest_authority and world_home):
        raise RuntimeError("ADOPT_BINDING_INCOMPLETE")
    if str(target_instance.get("world_id") or "") != str(
            snapshot["package_identity"].get("world_id") or ""):
        raise RuntimeError("ADOPT_TARGET_WORLD_MISMATCH")
    if target_owner != snapshot["owner"]:
        raise RuntimeError("ADOPT_MEMORY_OWNER_MISMATCH:source=%s target=%s"
                           % (snapshot["owner"], target_owner))
    for label, value in (("database", dest_evidence), ("controls", dest_controls),
                         ("world_home", world_home)):
        if not _adopt_inside(Path(value), target):
            raise RuntimeError("ADOPT_BINDING_OUTSIDE_TARGET:%s" % label)
    # The retained deletion authority is deliberately *outside* the instance business root,
    # so it outlives a rollback of the instance; it must also not point into the read-only source.
    if (_adopt_inside(Path(dest_authority), target)
            or _adopt_inside(Path(dest_authority), source)):
        raise RuntimeError("ADOPT_BINDING_OUTSIDE_TARGET:authority")

    restored: list[str] = []

    def restore(src: Path, dest: Path) -> None:
        _adopt_copy(src, dest)
        restored.append(str(dest))

    world_dir = Path(world_home) / "data" / "world"
    try:
        restore(snapshot["volumes"]["evidence"], Path(dest_evidence))
        restore(snapshot["volumes"]["controls"], Path(dest_controls))
        restore(snapshot["volumes"]["authority"], Path(dest_authority))
        restore(snapshot["volumes"]["floor"], Path(str(dest_authority) + ".floor.json"))
        restore(snapshot["volumes"]["world_state"], world_dir / "world_state.json")
        restore(snapshot["volumes"]["world_timeline"], world_dir / "world_timeline.json")
    except OSError as exc:
        raise RuntimeError("ADOPT_RESTORE_FAILED:%s: %s" % (type(exc).__name__, exc)) from exc

    health = phone_life.check_memory(environment, phone=target_instance)
    if str(health.get("status")) != "READY":
        raise RuntimeError("ADOPT_VERIFY_FAILED:%s"
                           % (health.get("reason") or health.get("status")))
    restored_state = _read_json(world_dir / "world_state.json")
    location = restored_state.get("location") if isinstance(restored_state, Mapping) else None
    if (str(restored_state.get("world_id") or "")
            != str(snapshot["package_identity"].get("world_id") or "")
            or not isinstance(location, Mapping)
            or not str(location.get("place_id") or "")):
        raise RuntimeError("ADOPT_VERIFY_FAILED:world")

    return {
        "schema": SCHEMA_ADOPT,
        "ok": True,
        "status": "ADOPTED",
        "source": str(source),
        "target": str(target),
        "created": True,
        "llm_calls": 0,
        "package": dict(snapshot["package_identity"]),
        "world": {
            "world_id": restored_state.get("world_id"),
            "place_id": location.get("place_id"),
            "area_id": location.get("area_id"),
            "revision": restored_state.get("revision"),
            "scene_id": (restored_state.get("scene") or {}).get("scene_id")
            if isinstance(restored_state.get("scene"), Mapping) else None,
        },
        "memory": {
            "status": health.get("status"),
            "owner": health.get("owner"),
            "life_outcomes": health.get("life_outcomes"),
            "governance_healthy": health.get("governance_healthy"),
            "authority_healthy": health.get("authority_healthy"),
            "authority_seq": health.get("authority_seq"),
            "database": dest_evidence,
            "controls_database": dest_controls,
            "authority_database": dest_authority,
        },
        "restored": restored,
        "note": ("source and target are both explicit; the source is read-only and its recorded "
                 "WSL paths/processes/endpoints were not used; a new root was prepared by this "
                 "entry before the verified volumes were restored"),
    }


def _adopt_text(report: Mapping[str, Any]) -> str:
    world = dict(report.get("world") or {})
    memory = dict(report.get("memory") or {})
    return "\n".join([
        "旧档已绑定到新实例：%s" % report.get("target"),
        "来源（只读）：%s" % report.get("source"),
        "街区：%s（%s；位置 %s/%s，revision %s）"
        % (world.get("world_id"), (report.get("package") or {}).get("name"),
           world.get("area_id"), world.get("place_id"), world.get("revision")),
        "Memory：%s（owner %s，M0 记录 %s，authority seq %s）"
        % (memory.get("status"), memory.get("owner"), memory.get("life_outcomes"),
           memory.get("authority_seq")),
        "下一步：python3 scripts/nyairo_day.py start --root %s" % report.get("target"),
    ])


def _prepare_text(report: Mapping[str, Any]) -> str:
    root = str(report.get("root") or "")
    memory = dict(report.get("memory") or {})
    binding = dict(memory.get("binding") or {})
    config = dict(report.get("config") or {})
    lines = []
    if report.get("created"):
        lines.append("实例已准备好：%s" % root)
    else:
        lines.append("这个目录已经是实例：%s（没有重建、没有覆盖）" % root)
    recovered = str(report.get("recovered_interrupted_root") or "").strip()
    if recovered:
        lines.append("上次首次准备被中断，原目录已完整保留到：%s（未删除、未覆盖）" % recovered)
    package = dict(config.get("world_package") or {})
    if package.get("world_id"):
        lines.append("街区：%s（%s）" % (package.get("name") or package.get("world_id"),
                                      package.get("world_id")))
    else:
        lines.append("街区：入口生成的默认世界（没有显式选包）")
    reading = dict((report.get("prepared") or {}).get("package_reading_material") or {})
    if reading.get("title"):
        lines.append("阅读材料：%s（来自世界包内容，公版/操作者提供；给材料不等于强迫她读）"
                     % reading.get("title"))
    needs = dict(config.get("lived_needs") or {})
    if needs.get("enabled"):
        lines.append("虚拟身体：已启用（饿 %.2f / 渴 %.2f / 如厕 %.2f，0 表示不渴不饿）"
                     % (needs.get("hunger", 0.0), needs.get("thirst", 0.0),
                        needs.get("toilet", 0.0)))
    else:
        lines.append("虚拟身体：未启用（旧 v1 身体，没有饿/渴/如厕）")
    if str(memory.get("status")) == "READY":
        lines.append("Memory：已启用（owner %s）" % (memory.get("owner") or "chiyo"))
        if binding.get("authority_database"):
            lines.append("  删除底账在实例目录之外：%s" % binding.get("authority_database"))
            lines.append("  （同机换目录不等于抵抗整机回滚，这条边界如实写在这里）")
    else:
        lines.append("Memory：没有启用（%s）" % (memory.get("reason") or memory.get("status")))
    model = _model_configured()
    lines.append("模型：%s" % ("已配置，可以按需运行 run-day" if model.get("configured")
                               else "未配置（不影响启动；启动后不会自主活动、也不花额度）"))
    lines.append("")
    if str(memory.get("status")) == "READY":
        lines.append("下一步：")
        lines.append("  python3 scripts/nyairo_day.py start --root %s" % root)
    else:
        lines.append("先修好 Memory（原因见上），再运行 start；实例目录不会再重建。")
    return "\n".join(lines)


def cmd_adopt(args: argparse.Namespace) -> int:
    """Bind one explicitly named offline migrated snapshot into one brand-new root."""

    json_output = bool(getattr(args, "json", False))
    authority = (Path(args.memory_authority).expanduser()
                 if getattr(args, "memory_authority", None) else None)
    if authority is not None and not authority.is_absolute():
        return _refuse("MEMORY_AUTHORITY_PATH_REQUIRED", "删除底账要写绝对路径",
                       as_json=json_output)
    try:
        report = _adopt_snapshot(
            Path(args.source), Path(args.target), args.world_package, authority)
    except Exception as exc:
        return _refuse(_reason_of(exc), str(exc), as_json=json_output,
                       extra={"source": str(getattr(args, "source", "")),
                              "target": str(getattr(args, "target", "")),
                              "llm_calls": 0})
    _emit(report, as_json=json_output, text=None if json_output else _adopt_text(report))
    return EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    if os.name != "posix":
        return _refuse("PLATFORM_UNSUPPORTED",
                       "这个入口在 WSL/Linux 上运行；Windows 原生没有 Life 需要的 POSIX 能力。",
                       as_json=bool(getattr(args, "json", False)))
    root = Path(args.root).expanduser()
    authority = (Path(args.memory_authority).expanduser()
                 if getattr(args, "memory_authority", None) else None)
    if authority is not None and not authority.is_absolute():
        return _refuse("MEMORY_AUTHORITY_PATH_REQUIRED", "删除底账要写绝对路径",
                       as_json=bool(getattr(args, "json", False)))
    try:
        lived_needs = _lived_needs_from_args(args)
        report = _ensure_instance(
            root, authority=authority, run_id=args.run_id,
            world_package=getattr(args, "world_package", None),
            lived_needs=lived_needs,
            no_lived_needs=bool(getattr(args, "no_lived_needs", False)),
            starter_reading=bool(getattr(args, "starter_reading", False)),
            opening_sentence=getattr(args, "opening_sentence", None),
            starter_objects=getattr(args, "starter_objects", None),
            include_extended_siblings=not bool(getattr(args, "no_extended_siblings", False)))
    except Exception as exc:
        return _refuse(_reason_of(exc), str(exc), as_json=bool(getattr(args, "json", False)))
    if str(report.get("reason") or "").startswith("INSTANCE_"):
        return _refuse(str(report.get("reason")), str(report.get("detail") or ""),
                       as_json=bool(getattr(args, "json", False)))
    _emit(report, as_json=bool(getattr(args, "json", False)), text=_prepare_text(report))
    return EXIT_OK if report.get("ok") else EXIT_REFUSED


# ---------------------------------------------------------------------------------------------
# service start / stop
# ---------------------------------------------------------------------------------------------


def _http_json(port: int, path: str, timeout: float = 2.0) -> dict[str, Any]:
    url = "http://127.0.0.1:%d%s" % (int(port), path)
    request = urllib.request.Request(url, headers={"Host": "127.0.0.1:%d" % int(port)})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # A named 503 is still the server's real answer; keep its envelope instead of guessing.
        raw = exc.read()
    payload = json.loads(raw.decode("utf-8"))
    return dict(payload) if isinstance(payload, Mapping) else {}


def _port_answers(port: int, timeout: float = 1.5) -> bool:
    try:
        _http_json(port, "/api/phone/state", timeout=timeout)
    except Exception:
        return False
    return True


def _http_head_ok(port: int, path: str = READY_PROBE_PATH,
                  timeout: float = 2.0) -> bool:
    """One real HTTP ``HEAD`` answer from *this* instance's loopback endpoint.

    A raw ``HTTPConnection`` to ``127.0.0.1`` is used instead of
    ``urllib.request.urlopen`` so the probe never picks up proxy settings and
    never follows a redirect; a non-2xx answer is rejected as-is.  The reply must
    also carry the existing ``PhoneRequestHandler`` ``Server`` identity
    (``chiyo-phone/0.4``, optionally with the stdlib's trailing version token)
    so an arbitrary HTTP 200/3xx on the port is not mistaken for this instance.
    No body is read and the public HTTP contract is unchanged.
    """

    connection = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    try:
        connection.request("HEAD", path)
        response = connection.getresponse()
        server = str(response.getheader("Server") or "")
        # ``PhoneRequestHandler`` sets ``server_version="chiyo-phone/0.4"`` with an
        # empty ``sys_version``; allow only an optional trailing stdlib version.
        if server.split()[:1] != ["chiyo-phone/0.4"]:
            return False
        return 200 <= int(response.status) < 300
    except Exception:
        return False
    finally:
        connection.close()


def _ready_generation(root: Path, *, port: int, nonce: str,
                      allow_legacy_root: bool = False) -> bool:
    """Is *this* start's own generation the one that published ready?

    Both files are written by the serving process itself.  The ready file's
    ``pid`` is the real serve PID (on the Windows install the ``Popen`` handle
    may be a wrapper, so equality with it is never assumed).  The same root,
    port, nonce and live PID must appear in both files; a stale ready file, an
    empty file, or a foreign generation can never satisfy it.

    ``allow_legacy_root`` is only for ``_record_running`` reading an *existing*
    RUNNING record: an old candidate wrote ready v1 without ``root``.  The
    runtime record must still name this exact root, and both files must agree on
    schema, PID/liveness, nonce and port; an explicit conflicting ``ready.root``
    is still rejected.  A fresh ``_wait_ready`` keeps this strict (default off),
    so a new start must publish its own ``root``.
    """

    expected = str(nonce or "")
    if not expected:
        return False
    root_text = str(root)
    port_text = str(int(port))
    ready = _read_json(_ready_path(root))
    record = _read_json(_record_path(root))
    if ready.get("schema") != SCHEMA_READY or record.get("schema") != SCHEMA_RECORD:
        return False
    if str(record.get("root") or "") != root_text:
        return False
    ready_root = ready.get("root")
    if not ready_root:
        if not allow_legacy_root:
            return False
    elif str(ready_root) != root_text:
        return False
    if str(ready.get("port")) != port_text or str(record.get("port")) != port_text:
        return False
    if str(ready.get("nonce") or "") != expected:
        return False
    if str(record.get("stop_nonce") or "") != expected:
        return False
    pid = ready.get("pid")
    if str(record.get("pid")) != str(pid):
        return False
    return _pid_alive(pid)


def _port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", int(port))) == 0


def _record_running(root: Path) -> dict[str, Any]:
    record = _read_json(_record_path(root))
    if not record or not _pid_alive(record.get("pid")):
        return {}
    port = int(record.get("port") or 0)
    if _IS_WINDOWS:
        # Only a generation whose own ready file names the same root/port/pid/
        # nonce is "ours"; a stale record or a foreign service on the same port
        # is not.  An existing RUNNING record written by the previous candidate
        # may carry a ready v1 without ``root``; accept that only here, with a
        # correct runtime record root and every other identity field matching.
        if not _ready_generation(root, port=port,
                                 nonce=str(record.get("stop_nonce") or ""),
                                 allow_legacy_root=True):
            return {}
        # The static route is enough to prove the endpoint answers; the slow
        # business state projection is not rebuilt just to detect "running".
        if not _http_head_ok(port, READY_PROBE_PATH,
                             timeout=WINDOWS_READY_PROBE_SECONDS):
            return {}
    elif not _port_answers(port):
        # POSIX keeps the original short state probe unchanged.
        return {}
    return record


def _urls(port: int) -> dict[str, str]:
    base = "http://127.0.0.1:%d" % int(port)
    return {
        "手机页面": base + "/",
        "此刻": base + "/api/phone/living",
        "今天": base + "/api/phone/today",
        "安排": base + "/api/phone/today/arrangements",
        "时间线": base + "/api/phone/today/timeline",
        "作品": base + "/api/phone/projects",
        "世界": base + "/api/phone/world",
        "钱包": base + "/api/phone/wallet",
        "物品": base + "/api/phone/inventory",
        "实体店": base + "/api/phone/store",
        "身体档位（在状态里）": base + "/api/phone/state",
    }


def _body_bands(root: Path) -> Optional[dict[str, Any]]:
    """Read-only Body bands (never raw levels); ``None`` when the profile is off."""

    try:
        from components.phone import service as phone_service

        instance = phone_service.load_instance(root)
        world_home = Path(str(instance.get("world_home") or ""))
    except Exception:
        return None
    try:
        import body_lived_needs as bln
        import body_runtime as br

        state = br.BodyStore(world_home / "data" / "body").load_runtime()
        if state is None:
            return {"enabled": True, "bands": {}, "note": "profile 已写；服务启动后会生成 v2 身体"}
        bands = bln.bands(state)
        if bands is None:
            return None
        return {"enabled": True, "bands": bands}
    except Exception as exc:
        return {"enabled": True, "bands": {}, "reason": type(exc).__name__}


def _config_lines(root: Path) -> list[str]:
    config = _managed_config(root)
    package = dict(config.get("world_package") or {})
    needs = dict(config.get("lived_needs") or {})
    lines = []
    if package.get("world_id"):
        lines.append("街区：%s（%s）" % (package.get("name") or package.get("world_id"),
                                      package.get("world_id")))
    else:
        lines.append("街区：默认生成世界")
    bands = _body_bands(root)
    if needs.get("enabled"):
        bands_text = "；".join("%s=%s" % (name, band)
                               for name, band in sorted((bands or {}).get("bands", {}).items()))
        lines.append("虚拟身体：已启用%s" % (("（%s）" % bands_text) if bands_text else ""))
    else:
        lines.append("虚拟身体：未启用（v1，没有饿/渴/如厕）")
    gate = str(config.get("world_gate") or DEFAULT_WORLD_GATE)
    lines.append("本地动作：%s；房间链：%s；环境事件：%s" % (
        ("关闭（显式 gate off）" if gate == "off" else "开启（gate %s）" % gate),
        "显式开启" if config.get("room_living") else "关闭",
        "显式开启" if config.get("ambient_events") else "关闭"))
    lines.append("手机工具：chiyo_phone 的 world / store / inventory / wallet（身体档位在 world 的 body.needs）")
    return lines


def _start_text(root: Path, port: int, *, already: bool) -> str:
    lines = ["服务就绪，尚未开始自主活动。" if not already else "服务已经在运行。"]
    lines.append("  实例：%s" % root)
    for name, url in _urls(port).items():
        lines.append("  %s：%s" % (name, url))
    lines.extend(_config_lines(root))
    try:
        from components.phone import capability as phone_capability

        capability_file = phone_capability.capability_path(root)
        if capability_file.exists():
            lines.append("日记正文凭据：%s（只对本次 serve 有效，重启轮换）" % capability_file)
        else:
            lines.append("日记正文凭据：本次 serve 未发布；私人正文与主体日记写入 fail closed。")
    except Exception:
        # A probing line must never turn a healthy serve into a failed start.
        lines.append("日记正文凭据：状态未读取；私人日记按服务端实际校验。")
    try:
        from components.phone import operator_stop as phone_operator_stop

        operator_file = phone_operator_stop.credential_path(root)
        if operator_file.exists():
            # 2026-10-28: a *separate* credential.  `stop` below stops the service; this
            # stops one Activity.  The two are deliberately different acts.
            lines.append("外部叫停凭据：%s（只对本次 serve 有效，与日记凭据不通用）" % operator_file)
            lines.append("叫停某个活动：python3 scripts/activity_stop_cli.py --instance %s "
                         "--activity <actv_...> --revision <revision>" % root)
        else:
            lines.append("外部叫停凭据：本次 serve 未发布；叫停路由 fail closed（不影响其它读）。")
    except Exception:
        lines.append("外部叫停凭据：状态未读取；叫停路由按服务端实际校验。")
    lines.append("")
    lines.append("看状态：python3 scripts/nyairo_day.py status --root %s" % root)
    lines.append("给材料：python3 scripts/nyairo_day.py import --root %s --file 你的材料.txt" % root)
    lines.append("让她真的行动（会花模型额度；服务可以继续开着）：")
    lines.append("  python3 scripts/nyairo_day.py run-day --root %s --live-model "
                 "--duration-seconds 120 --max-new-requests 1" % root)
    lines.append("停止：python3 scripts/nyairo_day.py stop --root %s" % root)
    return "\n".join(lines)


def _resolve_v03_clock_interval(
    explicit: Optional[float] = None,
    environment: Optional[Mapping[str, str]] = None,
) -> float:
    """Resolve background 0.3 clock interval seconds (``<= 0`` disables the thread)."""

    if explicit is not None:
        if isinstance(explicit, bool) or not isinstance(explicit, (int, float)):
            raise RuntimeError("V03_CLOCK_INTERVAL_INVALID")
        val = float(explicit)
        if math.isnan(val) or math.isinf(val):
            raise RuntimeError("V03_CLOCK_INTERVAL_INVALID")
        return val if val > 0.0 else 0.0

    env = os.environ if environment is None else environment
    raw = str(env.get(ENV_V03_CLOCK_INTERVAL, "") or "").strip()
    if not raw:
        return DEFAULT_V03_CLOCK_INTERVAL_SECONDS
    try:
        val = float(raw)
    except ValueError:
        return DEFAULT_V03_CLOCK_INTERVAL_SECONDS
    if math.isnan(val) or math.isinf(val):
        return DEFAULT_V03_CLOCK_INTERVAL_SECONDS
    return val if val > 0.0 else 0.0


def _read_rain_neglect_signals_zero_write(
    root_path: Path,
    target_dt: datetime,
    upstream_som: Mapping[str, Any],
) -> dict[str, Any]:
    """Read damp/wet outerwear ``wetted_at`` and body warmth/cold_tendency with 0 disk writes."""
    croot = root_path
    body_candidates: list[Path] = []
    try:
        from components.world.scripts import instance_paths as _instance_paths
    except Exception:  # pragma: no cover
        try:
            import instance_paths as _instance_paths  # type: ignore[no-redef]
        except Exception:
            _instance_paths = None  # type: ignore[assignment]
    if _instance_paths is not None:
        try:
            resolved = _instance_paths.resolve_instance_paths(root_path)
            croot = resolved.day_root
            body_candidates.append(resolved.body_runtime_json)
            body_candidates.append(resolved.world_home / "data" / "body" / "runtime.json")
        except Exception:
            pass
    body_candidates.extend([
        croot / "one-day" / "world-home" / "data" / "body" / "runtime.json",
        croot / "data" / "body" / "runtime.json",
        croot / "world" / "data" / "body" / "runtime.json",
    ])

    upstream_garment = upstream_som.get("garment") if isinstance(upstream_som.get("garment"), Mapping) else {}
    garment_state = upstream_garment.get("state")
    garment_dryness = upstream_garment.get("dryness")
    wetted_at_raw: Any = upstream_garment.get("wetted_at")

    somatic_path = croot / "phone" / "somatic_comfort.json"
    if not somatic_path.is_symlink() and somatic_path.is_file():
        try:
            sdoc = json.loads(somatic_path.read_text(encoding="utf-8"))
            if isinstance(sdoc, Mapping) and isinstance(sdoc.get("garment"), Mapping):
                gdoc = sdoc["garment"]
                if gdoc.get("state") is not None:
                    garment_state = gdoc.get("state")
                if gdoc.get("dryness") is not None:
                    garment_dryness = gdoc.get("dryness")
                if gdoc.get("wetted_at") is not None:
                    wetted_at_raw = gdoc.get("wetted_at")
        except Exception:
            pass

    damp_outerwear_worn = (
        upstream_som.get("damp_outerwear_worn") is True
        or (garment_state == "wear" and garment_dryness in ("damp", "wet"))
    )

    wetted_dt = _parse_any_iso_utc(wetted_at_raw)
    target_utc = target_dt.astimezone(timezone.utc)
    wetted_elapsed_seconds: Optional[float] = None
    if wetted_dt is not None:
        wetted_elapsed_seconds = (target_utc - wetted_dt).total_seconds()

    raw_fatigue = upstream_som.get("body_fatigue")
    body_fatigue: Optional[float] = (
        float(raw_fatigue)
        if isinstance(raw_fatigue, (int, float)) and not isinstance(raw_fatigue, bool)
        else None
    )
    body_warmth: Optional[float] = None
    cold_tendency = False

    seen_paths: set[str] = set()
    for bpath in body_candidates:
        bkey = str(bpath)
        if bkey in seen_paths:
            continue
        seen_paths.add(bkey)
        if bpath.is_symlink() or not bpath.is_file():
            continue
        try:
            bdoc = json.loads(bpath.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(bdoc, Mapping):
            continue
        somatic_map = bdoc.get("somatic") if isinstance(bdoc.get("somatic"), Mapping) else {}
        if body_fatigue is None:
            cand_f = somatic_map.get("fatigue", bdoc.get("fatigue"))
            if isinstance(cand_f, (int, float)) and not isinstance(cand_f, bool):
                body_fatigue = float(cand_f)
        cand_w = somatic_map.get("warmth", bdoc.get("warmth"))
        if isinstance(cand_w, (int, float)) and not isinstance(cand_w, bool):
            body_warmth = float(cand_w)
            if body_warmth <= 0.35:
                cold_tendency = True
        latch = bdoc.get("signal_latch")
        if isinstance(latch, Mapping) and latch.get("cold_tendency") is True:
            cold_tendency = True
        raw_signals = bdoc.get("signals")
        if isinstance(raw_signals, list):
            for sig in raw_signals:
                if sig == "cold_tendency" or (
                    isinstance(sig, Mapping)
                    and str(sig.get("type") or sig.get("signal") or "") == "cold_tendency"
                ):
                    cold_tendency = True
        break

    return {
        "damp_outerwear_worn": damp_outerwear_worn,
        "garment_state": garment_state,
        "garment_dryness": garment_dryness,
        "wetted_at": wetted_at_raw if isinstance(wetted_at_raw, str) else None,
        "wetted_elapsed_seconds": wetted_elapsed_seconds,
        "body_fatigue": body_fatigue,
        "body_warmth": body_warmth,
        "cold_tendency": cold_tendency,
    }


def _maybe_tick_v03_ecology(root_path: Path, now_iso: Optional[str]) -> Optional[dict[str, Any]]:
    """Advance existing v03_ecology slow variables (illness recovery / expired DELIVERED notes).

    Never creates ``v03_ecology.json`` when absent, never touches ``UNKNOWN`` outbound records,
    and performs zero disk writes when healthy with no expired outbound notes.
    """

    fast_eco_path = root_path / "phone" / "v03_ecology.json"
    if fast_eco_path.is_symlink() or not fast_eco_path.exists() or not fast_eco_path.is_file():
        return None

    try:
        from components.world.scripts import v03_economy_illness_bridge as v03_eco
    except Exception:  # pragma: no cover
        import v03_economy_illness_bridge as v03_eco  # type: ignore[no-redef]

    eco_path = v03_eco.ecology_state_path(root_path)
    if eco_path.is_symlink() or not eco_path.exists() or not eco_path.is_file():
        return None
    eco_state, eco_reason = v03_eco.read_stored_ecology_zero_write(root_path)
    if eco_reason is not None:
        return None

    try:
        target_dt = v03_eco.parse_iso_moment(now_iso)
    except v03_eco.V03EcologyError:
        return None
    effective_iso = v03_eco.format_wall_iso(target_dt)

    ill = eco_state.get("illness") or {}
    ill_phase = str(ill.get("phase") or "healthy")
    has_illness_or_strain = (
        ill_phase != "healthy"
        or float(ill.get("strain_load") or 0.0) > 0.0
        or float(ill.get("severity") or 0.0) > 0.0
        or float(ill.get("sleep_debt_hours") or 0.0) > 0.0
    )
    last_eval_raw = ill.get("last_evaluated_at")
    last_eval_dt = None
    if isinstance(last_eval_raw, str) and last_eval_raw.strip():
        try:
            last_eval_dt = v03_eco.parse_iso_moment(last_eval_raw)
        except v03_eco.V03EcologyError:
            last_eval_dt = None
    can_advance_illness = has_illness_or_strain and (last_eval_dt is None or target_dt > last_eval_dt)

    can_record_neglect_strain = False
    neglect_intensity = 0.40
    if ill_phase in ("healthy", "prodrome"):
        upstream_som = v03_eco._read_upstream_somatic_and_body_zero_write(root_path, effective_iso)
        rain_sig = _read_rain_neglect_signals_zero_write(root_path, target_dt, upstream_som)
        damp_worn = bool(rain_sig["damp_outerwear_worn"])
        raw_fatigue = rain_sig["body_fatigue"]
        wetted_elapsed = rain_sig["wetted_elapsed_seconds"]
        garment_dryness = rain_sig["garment_dryness"]
        cold_tendency = bool(rain_sig["cold_tendency"])

        # Backward compatibility when wetted_at is absent: damp outerwear + high fatigue (>= 0.82)
        legacy_neglect = (
            damp_worn
            and wetted_elapsed is None
            and raw_fatigue is not None
            and raw_fatigue >= 0.82
        )
        # Realistic Stage 2 rain/chill neglect: damp/wet outerwear worn unchanged >= 45m (2700s)
        # AND (fatigue >= 0.55 OR cold_tendency / warmth <= 0.35 OR dryness == "wet")
        realistic_neglect = (
            damp_worn
            and wetted_elapsed is not None
            and wetted_elapsed >= 2700.0
            and (
                (raw_fatigue is not None and raw_fatigue >= 0.55)
                or cold_tendency
                or garment_dryness == "wet"
            )
        )
        neglect_active = legacy_neglect or realistic_neglect
        if neglect_active:
            neglect_intensity = 0.65 if garment_dryness == "wet" else 0.40
            latest_strain_dt: Optional[datetime] = None
            for s_ev in ill.get("strain_events") or []:
                if not isinstance(s_ev, Mapping):
                    continue
                rec_raw = s_ev.get("recorded_at")
                if isinstance(rec_raw, str) and rec_raw.strip():
                    try:
                        s_dt = v03_eco.parse_iso_moment(rec_raw)
                        if latest_strain_dt is None or s_dt > latest_strain_dt:
                            latest_strain_dt = s_dt
                    except v03_eco.V03EcologyError:
                        continue
            if latest_strain_dt is None or (target_dt - latest_strain_dt).total_seconds() >= 1800.0:
                if last_eval_dt is None or target_dt > last_eval_dt:
                    can_record_neglect_strain = True
            elif ill_phase == "healthy":
                # Cooldown active while neglect persists: avoid 60s disk-write spam.
                can_advance_illness = False

    rb = eco_state.get("reality_bridge") or {}
    has_expired_outbound = False
    for rec in rb.get("outbound_records") or []:
        if isinstance(rec, Mapping) and rec.get("status") == "DELIVERED":
            exp_raw = rec.get("expires_at")
            if isinstance(exp_raw, str) and exp_raw.strip():
                try:
                    exp_dt = v03_eco.parse_iso_moment(exp_raw)
                    if target_dt >= exp_dt:
                        has_expired_outbound = True
                        break
                except v03_eco.V03EcologyError:
                    continue

    if not can_record_neglect_strain and not can_advance_illness and not has_expired_outbound:
        return None

    illness_rcpt: Optional[dict[str, Any]] = None
    neglect_strain_recorded = False
    withdrawn_ids: list[str] = []
    try:
        if can_record_neglect_strain:
            strain_proj = v03_eco.record_strain_or_rest(
                root_path,
                event_kind="caught_in_rain",
                intensity=neglect_intensity,
                unchanged_damp_clothes=True,
                now_iso=effective_iso,
            )
            illness_rcpt = dict(
                strain_proj.get("receipt")
                or strain_proj.get("last_receipt")
                or ((strain_proj.get("data") or {}).get("illness") or {})
            )
            neglect_strain_recorded = True
        elif can_advance_illness:
            proj = v03_eco.advance_illness_recovery(root_path, effective_iso)
            illness_rcpt = dict(
                proj.get("receipt")
                or proj.get("last_receipt")
                or ((proj.get("data") or {}).get("illness") or {})
            )
        if has_expired_outbound:
            out_proj = v03_eco.apply_v03_ecology_command(
                root_path,
                {"action": "withdraw_expired_outbound"},
                actor_side="subject",
                now_iso=effective_iso,
            )
            out_rcpt = dict(out_proj.get("receipt") or out_proj.get("last_receipt") or {})
            withdrawn_ids = list(out_rcpt.get("withdrawn_ids") or [])
    except v03_eco.V03EcologyError:
        return None

    if illness_rcpt is None and not withdrawn_ids:
        return None

    prev_phase = str(illness_rcpt.get("previous_phase") or ill_phase) if illness_rcpt else ill_phase
    cur_phase = str(illness_rcpt.get("phase") or ill_phase) if illness_rcpt else ill_phase
    return {
        "illness_advanced": illness_rcpt is not None,
        "neglect_strain_recorded": neglect_strain_recorded,
        "previous_phase": prev_phase,
        "phase": cur_phase,
        "phase_changed": prev_phase != cur_phase,
        "withdrawn_expired_outbound": withdrawn_ids,
        "llm_calls": 0,
    }


def _maybe_tick_v04_neighborhood(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Advance existing v0.4 neighborhood weather & processes (cloth drying, journey, holds, notices) with 0 LLM calls.

    Strictly zero-write when ``world/v04_neighborhood_state.json`` is absent on disk.
    """

    nb_candidates = (
        root_path / "world" / "v04_neighborhood_state.json",
        root_path / "phone" / "v04_neighborhood_state.json",
    )
    if not any(p.exists() or p.is_symlink() for p in nb_candidates):
        return None

    try:
        from components.world.scripts import v04_neighborhood_living as v04_nb
    except Exception:  # pragma: no cover
        try:
            import v04_neighborhood_living as v04_nb  # type: ignore[no-redef]
        except Exception:
            return None

    effective_iso = now_iso or _now_iso()
    weather_report: Optional[dict[str, Any]] = None
    weather_changed = False
    weather_fn = getattr(v04_nb, "advance_autonomous_weather_pulse", None)
    if callable(weather_fn):
        try:
            raw_weather = weather_fn(root_path, now_iso=effective_iso)
            if isinstance(raw_weather, Mapping):
                weather_report = dict(raw_weather)
                weather_changed = bool(weather_report.get("changed"))
        except Exception:
            weather_report = None

    try:
        report = v04_nb.advance_v04_neighborhood_processes(root_path, now_iso=effective_iso)
    except Exception:
        report = None

    if not isinstance(report, Mapping):
        if weather_report is None:
            return None
        out = {
            "ok": True,
            "advanced": weather_changed,
            "changed": weather_changed,
            "settled_count": 1 if weather_changed else 0,
            "changes_count": 1 if weather_changed else 0,
            "llm_calls": 0,
        }
    else:
        out = dict(report)
        if weather_changed:
            out["changed"] = True
            out["advanced"] = True
            out["settled_count"] = int(out.get("settled_count") or 0) + 1
            out["changes_count"] = int(out.get("changes_count") or 0) + 1
    if weather_report is not None:
        out["weather_pulse"] = weather_report
    out["weather_changed"] = weather_changed
    out.setdefault("llm_calls", 0)
    return out


def _maybe_tick_v05_living_town(
    root_path: Path,
    now_iso: Optional[str],
    *,
    weather_changed: bool = False,
) -> Optional[dict[str, Any]]:
    """Advance existing ``world/v05_living_town.json`` when >=900s elapsed or weather/day changed.

    Strictly zero-write when ``world/v05_living_town.json`` is absent or not due.
    """

    town_path = root_path / "world" / "v05_living_town.json"
    if town_path.is_symlink() or not town_path.exists() or not town_path.is_file():
        return None

    effective_iso = now_iso or _now_iso()
    now_dt = _parse_any_iso_utc(effective_iso)
    if now_dt is None:
        return None

    try:
        raw_doc = json.loads(town_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw_doc, Mapping):
        return None

    anchor_raw = raw_doc.get("last_pulse_at") or raw_doc.get("updated_at")
    anchor_dt = _parse_any_iso_utc(anchor_raw)
    biz_tz = timezone(timedelta(hours=8))
    day_changed = (
        anchor_dt is not None
        and anchor_dt.astimezone(biz_tz).date() != now_dt.astimezone(biz_tz).date()
    )
    elapsed_seconds = (
        (now_dt - anchor_dt).total_seconds() if anchor_dt is not None else 900.0
    )
    if (
        anchor_dt is not None
        and elapsed_seconds < 900.0
        and not weather_changed
        and not day_changed
    ):
        return None

    try:
        from components.world.scripts import v05_living_town_engine as v05_town
    except Exception:  # pragma: no cover
        try:
            import v05_living_town_engine as v05_town  # type: ignore[no-redef]
        except Exception:
            return None

    elapsed_hours = max(1.0 / 60.0, min(48.0, max(0.0, elapsed_seconds) / 3600.0))
    try:
        report = v05_town.advance_town_pulse(
            root_path,
            elapsed_hours=elapsed_hours,
            now_iso=effective_iso,
        )
    except Exception:
        return None
    if not isinstance(report, Mapping):
        return None
    out = dict(report)
    out.setdefault("llm_calls", 0)
    return out


def _maybe_tick_v05_inner_spark(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Advance existing ``life/v05_inner_spark.json`` (daylight frost melt & real wake dream only).

    Strictly zero-write when ``life/v05_inner_spark.json`` is absent or nothing changed.
    """

    spark_path = root_path / "life" / "v05_inner_spark.json"
    if spark_path.is_symlink() or not spark_path.exists() or not spark_path.is_file():
        return None

    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark
    except Exception:  # pragma: no cover
        try:
            import v05_dreams_desires_foreshadow as v05_spark  # type: ignore[no-redef]
        except Exception:
            return None

    effective_iso = now_iso or _now_iso()
    try:
        report = v05_spark.advance_inner_spark_heartbeat(
            root_path,
            now_iso=effective_iso,
            woke_from_sleep=False,
        )
    except Exception:
        return None
    if not isinstance(report, Mapping) or not report.get("changed"):
        return None
    out = dict(report)
    out.setdefault("llm_calls", 0)
    return out


def _maybe_compact_body_transitions(root_path: Path) -> Optional[dict[str, Any]]:
    """Atomically compact ``body/transitions.jsonl`` when oversized, with 0 writes when absent or bounded."""

    try:
        from components.world.scripts import instance_paths as _instance_paths
    except Exception:  # pragma: no cover
        try:
            import instance_paths as _instance_paths  # type: ignore[no-redef]
        except Exception:
            return None

    paths = _instance_paths.resolve_instance_paths(root_path)
    tr_path = paths.body_transitions_jsonl
    if tr_path.is_symlink() or not tr_path.exists() or not tr_path.is_file():
        return None

    try:
        from components.world.scripts import body_runtime as br
    except Exception:  # pragma: no cover
        try:
            import body_runtime as br  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        report = br.BodyStore(paths.body_dir).compact_transitions_if_needed()
    except Exception:
        return None
    if not isinstance(report, Mapping) or not report.get("compacted"):
        return None
    out = dict(report)
    out.setdefault("llm_calls", 0)
    return out


def _maybe_tick_autonomy_rhythm(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Promote due or live-released ``QUEUED_ON_PHONE`` deferred replies to ``READY_TO_REPLY`` with 0 LLM calls.

    Reads live zero-write World/Body/Desk/Somatic snapshots via
    ``build_autonomy_live_snapshots_zero_write`` and passes them into
    ``tick_autonomy_rhythm_readiness``. Strictly zero-write when
    ``phone/autonomy_rhythm.json`` is absent or nothing needs promotion or sync.
    """

    rhythm_path = root_path / "phone" / "autonomy_rhythm.json"
    if rhythm_path.is_symlink() or not rhythm_path.exists() or not rhythm_path.is_file():
        return None

    try:
        from components.phone.autonomy_rhythm_view import (
            build_autonomy_live_snapshots_zero_write,
            tick_autonomy_rhythm_readiness,
        )
    except Exception:  # pragma: no cover
        return None

    try:
        snapshots = build_autonomy_live_snapshots_zero_write(
            root_path,
            now_iso=now_iso,
        )
        return tick_autonomy_rhythm_readiness(
            root_path,
            now_iso=now_iso,
            world_result=snapshots.get("world_result"),
            body_view=snapshots.get("body_view"),
            desk_result=snapshots.get("desk_result"),
            somatic_state=snapshots.get("somatic_state"),
        )
    except Exception:
        return None


def _maybe_tick_proactive_outreach(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Evaluate high-threshold lived outreach triggers ONLY on initialized roots with 0 LLM calls.

    Strictly zero-write when ``phone/v03_ecology.json`` is absent (preserving bare-dir
    ``skipped_uninitialized``) or when no high-threshold trigger enqueues an item.
    """

    eco_path = root_path / "phone" / "v03_ecology.json"
    if eco_path.is_symlink() or not eco_path.exists() or not eco_path.is_file():
        return None
    if eco_path.parent.exists() and eco_path.parent.is_symlink():
        return None

    try:
        from components.life.scripts import proactive_outreach_producer as outreach_prod
    except Exception:  # pragma: no cover
        try:
            import proactive_outreach_producer as outreach_prod  # type: ignore[no-redef]
        except Exception:
            return None

    eval_fn = getattr(outreach_prod, "evaluate_heartbeat_outreach_triggers", None)
    if not callable(eval_fn):
        return None

    try:
        report = eval_fn(root_path, now_iso=now_iso)
    except Exception:
        return None
    if not isinstance(report, Mapping):
        return None
    if int(report.get("enqueued_count") or 0) <= 0:
        return None
    out = dict(report)
    out.setdefault("llm_calls", 0)
    return out


HOST_GAP_MIN_SECONDS = 900


def _maybe_tick_host_gap_sensing(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """O(1) zero-write HOST_GAP sensing for the 60s heartbeat.

    Returns ``None`` with zero disk writes unless ``life_dwell.json`` already exists AND
    the previous dwell/heartbeat instant is strictly more than 15 minutes behind ``now``.
    """
    try:
        from components.life.scripts import life_dwell as _dwell
    except Exception:  # pragma: no cover
        try:
            import life_dwell as _dwell  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        state_path = _dwell.life_dwell_state_path(root_path)
    except Exception:
        return None
    if state_path.is_symlink() or not state_path.is_file():
        return None
    if state_path.parent.exists() and state_path.parent.is_symlink():
        return None

    effective_iso = now_iso or _now_iso()
    try:
        state, err = _dwell.read_life_dwell_state(root_path)
    except Exception:
        return None
    if err is not None:
        return None

    prev_iso = state.get("updated_at")
    if not isinstance(prev_iso, str) or not prev_iso.strip():
        gaps = state.get("host_gaps") or []
        if gaps and isinstance(gaps[-1], Mapping):
            prev_iso = gaps[-1].get("to_iso")
    if not isinstance(prev_iso, str) or not prev_iso.strip():
        return None

    try:
        report = _dwell.evaluate_host_gap(prev_iso, effective_iso)
    except Exception:
        return None
    if not isinstance(report, Mapping):
        return None
    try:
        offline_seconds = int(report.get("offline_seconds") or 0)
    except (TypeError, ValueError):
        return None
    if offline_seconds <= HOST_GAP_MIN_SECONDS:
        return None

    # ERR-10: normalize the legacy HOST_DOWN alias to the canonical HOST_GAP marker.
    raw_kind = str(report.get("kind") or "").strip().upper()
    normalized_kind = _dwell.HOST_GAP_KIND
    gap_id = str(report.get("gap_id") or "")
    payload = {
        "action": "record_host_gap",
        "from_iso": report.get("from_iso"),
        "to_iso": report.get("to_iso"),
        "kind": normalized_kind,
        "operation_key": "host_gap:%s" % (gap_id or "%s|%s" % (prev_iso, effective_iso)),
    }
    try:
        projection = _dwell.apply_life_dwell_action(root_path, payload, now_iso=effective_iso)
    except Exception:
        return None
    receipt = projection.get("action_receipt") if isinstance(projection, Mapping) else None
    gap = (receipt or {}).get("host_gap") if isinstance(receipt, Mapping) else None
    if not isinstance(gap, Mapping):
        gap = report
    return {
        "ok": True,
        "status": "already_recorded" if projection.get("replayed") else "recorded",
        "kind": normalized_kind,
        "original_kind": raw_kind if raw_kind in _dwell.HOST_GAP_LEGACY_ALIASES else normalized_kind,
        "host_gap": dict(gap),
        "offline_seconds": offline_seconds,
        "cognitive_backfill_count": 0,
        "fabricated_memories": 0,
        "llm_calls": 0,
    }


def _maybe_tick_v03_embodied_kitchen_and_npc(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """O(1) zero-write heartbeat hook for dish cooling-spoilage and NPC commitment windows.

    The probe is a strict read; the state is advanced once and idempotently only when a
    dish really spoiled or an NPC commitment window really closed by ``now``.
    """
    try:
        from components.world.scripts import v03_embodied_npc_ecology as _ecology
    except Exception:  # pragma: no cover
        try:
            import v03_embodied_npc_ecology as _ecology  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        state_path = _ecology.state_file_path(root_path)
    except Exception:
        return None
    if state_path.is_symlink() or not state_path.is_file():
        return None
    if state_path.parent.exists() and state_path.parent.is_symlink():
        return None

    effective_iso = now_iso or _now_iso()
    try:
        probe = _ecology.check_elapsed_kitchen_and_npc_due_zero_write(
            root_path, now_iso=effective_iso
        )
    except Exception:
        return None
    if not isinstance(probe, Mapping) or not probe.get("due"):
        return None

    try:
        state = _ecology.load_state_readonly(root_path)
        advance = _ecology.advance_elapsed_kitchen_and_npc(state, now_iso=effective_iso)
        if not isinstance(advance, Mapping) or not advance.get("mutated"):
            return None
        state["revision"] = int(state.get("revision") or 0) + 1
        state["updated_at"] = effective_iso
        _ecology.save_state_atomic(root_path, state)
    except Exception:
        return None
    return {
        "ok": True,
        "status": "advanced",
        "spoiled_dish_ids": list(advance.get("spoiled_dish_ids") or []),
        "missed_commitment_ids": list(advance.get("missed_commitment_ids") or []),
        "advanced_count": len(advance.get("spoiled_dish_ids") or [])
        + len(advance.get("missed_commitment_ids") or []),
        "relationship_score_mutated": False,
        "affinity_or_trust_written": False,
        "llm_calls": 0,
    }


def _maybe_tick_v03_reality_gateway(
    root_path: Path,
    now_iso: Optional[str],
    *,
    fetcher_fn: Any = None,
    resolver_fn: Any = None,
) -> Optional[dict[str, Any]]:
    """Opt-in heartbeat sync for Ch.11 weather/RSS when the gateway file exists.

    Zero-write and zero-network unless ``<root>/phone/v03_reality_gateway.json``
    already exists and has ``enabled == True``. A cooldown gate prevents hammering
    upstreams, and every failure is contained so the clock tick never crashes.
    """

    try:
        from components.world.scripts import v03_reality_gateway as _rg
    except Exception:  # pragma: no cover
        try:
            import v03_reality_gateway as _rg  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        state_path = _rg.gateway_state_path(root_path)
        if state_path.is_symlink() or not state_path.is_file():
            return None
    except Exception:
        return None

    try:
        state = _rg.project_reality_gateway_zero_write(root_path)
    except Exception:
        return None
    if not isinstance(state, Mapping) or state.get("enabled") is not True:
        return None

    try:
        now_dt = _rg._parse_iso(now_iso)
    except Exception:
        return None
    now_str = _rg._format_iso(now_dt)

    cooldown_raw = state.get("rss_cooldown_minutes", state.get("cooldown_minutes"))
    cooldown_min = (
        int(cooldown_raw)
        if isinstance(cooldown_raw, int) and not isinstance(cooldown_raw, bool)
        else 30
    )
    cooldown_min = max(1, min(720, cooldown_min))
    cooldown_seconds = cooldown_min * 60

    def _due(raw_last: Any) -> bool:
        if not isinstance(raw_last, str) or not raw_last.strip():
            return True
        try:
            last_dt = _rg._parse_iso(raw_last)
        except Exception:
            return True
        elapsed = (now_dt - last_dt).total_seconds()
        return elapsed >= cooldown_seconds or elapsed < 0

    synced: list[str] = []
    errors: list[dict[str, Any]] = []

    weather_city = str(state.get("weather_city") or "").strip()
    if weather_city and _due(state.get("weather_last_sync_at")):
        try:
            _rg.sync_live_weather(
                root_path,
                {"weather_city": weather_city},
                now_iso=now_str,
                fetcher_fn=fetcher_fn,
                resolver_fn=resolver_fn,
            )
            synced.append("weather")
        except _rg.RealityGatewayError as exc:
            errors.append({"slice": "weather", "reason_code": exc.reason_code})
        except Exception as exc:
            errors.append({"slice": "weather", "error": type(exc).__name__})

    for feed in state.get("rss_feeds") or []:
        if not isinstance(feed, Mapping):
            continue
        feed_id = str(feed.get("feed_id") or "").strip()
        if not feed_id:
            continue
        if not _due(feed.get("last_sync_at") or feed.get("last_synced_at")):
            continue
        try:
            _rg.sync_rss_feed(
                root_path,
                {"feed_id": feed_id},
                now_iso=now_str,
                fetcher_fn=fetcher_fn,
                resolver_fn=resolver_fn,
            )
            synced.append(feed_id)
        except _rg.RealityGatewayError as exc:
            errors.append({"slice": "rss_feed", "feed_id": feed_id, "reason_code": exc.reason_code})
        except Exception as exc:
            errors.append({"slice": "rss_feed", "feed_id": feed_id, "error": type(exc).__name__})

    if not synced and not errors:
        return None

    report: dict[str, Any] = {
        "ok": not (errors and not synced),
        "status": "synced" if not errors else ("partial" if synced else "error"),
        "synced_slices": synced,
        "errors": errors,
        "advanced_count": len(synced),
        "llm_calls": 0,
    }
    if errors:
        first = errors[0]
        report["error"] = first.get("reason_code") or first.get("error") or "REALITY_GATEWAY_ERROR"
    return report


def _maybe_tick_emotional_tension(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """O(1) zero-write heartbeat hook for low-mood window transitions & missing-note maturation.

    ``emotional_tension.json`` must already exist; with no genuine transition and no
    matured note, nothing is read twice and nothing is written.
    """
    try:
        from components.phone import emotional_tension_view as _et
    except Exception:  # pragma: no cover
        try:
            import emotional_tension_view as _et  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        state_path = _et.emotional_tension_state_path(root_path)
    except Exception:
        return None
    if state_path.is_symlink() or not state_path.is_file():
        return None
    if state_path.parent.exists() and state_path.parent.is_symlink():
        return None

    effective_iso = now_iso or _now_iso()
    try:
        state, err = _et.read_emotional_tension_state(root_path)
    except Exception:
        return None
    if err is not None:
        return None

    now_dt: Optional[datetime]
    raw_now = str(effective_iso).strip()
    if raw_now.endswith("Z"):
        raw_now = raw_now[:-1] + "+00:00"
    try:
        now_dt = datetime.fromisoformat(raw_now)
    except ValueError:
        now_dt = None
    if now_dt is None:
        return None
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone(timedelta(hours=8)))
    writes: list[str] = []
    matured = False
    matured_candidate: Optional[dict[str, Any]] = None

    try:
        probe = _et.mature_missing_partner_notes_for_outreach(
            root_path, now=effective_iso, mark_surfaced=False
        )
        candidate = probe.get("candidate") if isinstance(probe, Mapping) else None
        if isinstance(candidate, Mapping) and not probe.get("suppressed"):
            applied = _et.mature_missing_partner_notes_for_outreach(
                root_path, now=effective_iso, mark_surfaced=True
            )
            if isinstance(applied, Mapping) and not applied.get("zero_write", True):
                matured = True
                matured_candidate = dict(candidate)
                writes.append("matured_missing_note")
    except Exception:
        pass

    low_mood_report: Optional[dict[str, Any]] = None
    try:
        live_state, live_err = _et.read_emotional_tension_state(root_path)
    except Exception:
        live_state, live_err = None, "READ_FAILED"
    if live_err is None and isinstance(live_state, Mapping):
        changed = False
        try:
            window = _et.derive_weekly_low_mood_window(
                str(live_state.get("instance_seed") or ""), now_dt
            )
        except Exception:
            window = None
        if isinstance(window, Mapping):
            wkey = str(window.get("window_key") or "")
            start_dt = window.get("_start_dt")
            end_dt = window.get("_end_dt")
            lm_dom = live_state.setdefault("low_mood_domain", {})
            if isinstance(start_dt, datetime) and isinstance(end_dt, datetime):
                if start_dt <= now_dt < end_dt and lm_dom.get("last_seen_window_key") != wkey:
                    lm_dom["last_seen_window_key"] = wkey
                    lm_dom["last_seen_at"] = effective_iso
                    changed = True
                    writes.append("low_mood_window_entered")
                elif now_dt >= end_dt and lm_dom.get("last_settled_window_key") != wkey:
                    lm_dom["last_settled_window_key"] = wkey
                    lm_dom["last_settled_at"] = effective_iso
                    changed = True
                    writes.append("low_mood_window_settled")
            low_mood_report = {
                "window_key": wkey,
                "start_at": window.get("start_at"),
                "end_at": window.get("end_at"),
                "in_low_mood_spell": bool(
                    isinstance(start_dt, datetime)
                    and isinstance(end_dt, datetime)
                    and start_dt <= now_dt < end_dt
                ),
            }

        quarrel_dom = live_state.setdefault("quarrel_domain", {})
        frictions = quarrel_dom.setdefault("frictions", {})
        if isinstance(frictions, dict):
            for _scope, frow in sorted(frictions.items()):
                if not isinstance(frow, dict) or frow.get("ended_reason") is not None:
                    continue
                fades_dt = _parse_any_iso_utc(frow.get("fades_at"))
                if fades_dt is not None and now_dt >= fades_dt:
                    frow["ended_reason"] = "NATURAL_DISSOLUTION"
                    frow["ended_at"] = effective_iso
                    changed = True
                    writes.append("friction_dissolved")

        ruptures = quarrel_dom.setdefault("ruptures", {})
        history = quarrel_dom.setdefault("history", [])
        if isinstance(ruptures, dict):
            for rup_id, rup in sorted(ruptures.items()):
                if not isinstance(rup, dict) or rup.get("status") not in ("OPEN", "IN_REPAIR"):
                    continue
                conds = rup.get("repair_conditions") or []
                has_no_recur = any(
                    isinstance(c, Mapping) and c.get("kind") == "NO_RECURRENCE"
                    for c in conds
                )
                if not has_no_recur:
                    continue
                try:
                    conds_met = bool(_et._rupture_conditions_met(rup, now_dt))
                except Exception:
                    conds_met = False
                if conds_met:
                    rup["status"] = "RESOLVED"
                    rup["resolved_at"] = effective_iso
                    if isinstance(history, list):
                        history.append(
                            {
                                "rupture_id": rup_id,
                                "scope": rup.get("scope"),
                                "outcome": "RESOLVED_BY_NO_RECURRENCE",
                                "resolved_at": effective_iso,
                            }
                        )
                    changed = True
                    writes.append("rupture_resolved")

        try:
            sched_dom = live_state.setdefault("schedule_domain", {})
            has_schedule_opt_in = (
                (root_path / "phone" / "character_pack_state.json").is_file()
                or bool(sched_dom.get("surfaced_offer_ids"))
                or bool(sched_dom.get("offer_decisions"))
            )
            offers: list[dict[str, Any]] = []
            if has_schedule_opt_in:
                char_bundle = _et._read_character_pack_bundle(root_path)
                eff_obs = _et._effective_obligations(sched_dom, char_bundle)
                iso_year, iso_week, monday_dt = _et._week_monday_midnight(now_dt)
                offers = _et._derive_week_offers(
                    eff_obs,
                    instance_seed=str(live_state.get("instance_seed") or ""),
                    pack_id=str(char_bundle.get("pack_id") or "default"),
                    iso_year=iso_year,
                    iso_week=iso_week,
                    monday_dt=monday_dt,
                )
            offer_decisions = sched_dom.get("offer_decisions") or {}
            surfaced_offers = sched_dom.setdefault("surfaced_offer_ids", []) if offers else []
            if isinstance(surfaced_offers, list):
                for off in offers:
                    oid = str(off.get("offer_id") or "")
                    if not oid or oid in offer_decisions or oid in surfaced_offers:
                        continue
                    off_dt = off.get("_offered_dt")
                    due_dt = off.get("_due_dt")
                    if (
                        isinstance(off_dt, datetime)
                        and off_dt <= now_dt
                        and (not isinstance(due_dt, datetime) or now_dt <= due_dt)
                    ):
                        surfaced_offers.append(oid)
                        changed = True
                        if "ch39_offer_evaluated" not in writes:
                            writes.append("ch39_offer_evaluated")
                if len(surfaced_offers) > 64:
                    del surfaced_offers[:-64]
        except Exception:
            pass

        if changed:
            live_state["revision"] = int(live_state.get("revision") or 0) + 1
            live_state["updated_at"] = effective_iso
            try:
                _et.write_emotional_tension_state(root_path, live_state)
            except Exception:
                writes = ["matured_missing_note"] if matured else []

    if not writes:
        return None
    return {
        "ok": True,
        "status": "advanced",
        "writes": writes,
        "matured_missing_note": matured,
        "matured_candidate": matured_candidate,
        "low_mood": low_mood_report,
        "cognitive_backfill_count": 0,
        "llm_calls": 0,
    }


def _atomic_write_json_0600(path: Path, payload: Mapping[str, Any]) -> None:
    if path.exists() and path.is_symlink():
        raise RuntimeError("SYMLINK_FORBIDDEN")
    parent = path.parent
    if parent.exists() and parent.is_symlink():
        raise RuntimeError("SYMLINK_FORBIDDEN")
    encoded = (json.dumps(dict(payload), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(parent))
    tmp_path = Path(tmp_name)
    try:
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    finally:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _parse_any_iso_utc(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    txt = raw.strip()
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _sweep_legacy_phone_everyday_desires(
    cand: Path,
    now_dt: datetime,
    effective_iso: str,
) -> tuple[int, int, int]:
    """Sweep real ``created_at + ttl_seconds`` & optional ``expires_at`` on legacy ``phone/everyday_desires.json``."""
    try:
        raw_doc = json.loads(cand.read_text(encoding="utf-8"))
    except Exception:
        return 0, 0, 0
    if not isinstance(raw_doc, dict):
        return 0, 0, 0

    doc = json.loads(json.dumps(raw_doc))
    file_faded = 0
    file_decayed = 0

    if isinstance(doc.get("turn_only_buffer"), list):
        kept_buf: list[dict[str, Any]] = []
        buf_faded = 0
        for item in doc["turn_only_buffer"]:
            if not isinstance(item, Mapping):
                buf_faded += 1
                continue
            expired = False
            exp_dt = _parse_any_iso_utc(item.get("expires_at") or item.get("ttl_until"))
            if exp_dt is not None and now_dt >= exp_dt:
                expired = True
            if not expired:
                created_dt = _parse_any_iso_utc(item.get("created_at"))
                raw_ttl = item.get("ttl_seconds")
                ttl_sec = (
                    int(raw_ttl)
                    if isinstance(raw_ttl, int) and not isinstance(raw_ttl, bool) and raw_ttl > 0
                    else 900
                )
                if created_dt is not None and (now_dt - created_dt).total_seconds() >= ttl_sec:
                    expired = True
            if expired:
                buf_faded += 1
            else:
                kept_buf.append(dict(item))
        if buf_faded > 0:
            file_faded += buf_faded
            doc["turn_only_buffer"] = kept_buf
            doc["naturally_faded_count"] = int(doc.get("naturally_faded_count") or 0) + buf_faded

    if isinstance(doc.get("retained_concerns"), list):
        kept_ret: list[dict[str, Any]] = []
        ret_faded = 0
        for entry in doc["retained_concerns"]:
            if not isinstance(entry, Mapping):
                ret_faded += 1
                continue
            row = dict(entry)
            exp_dt = _parse_any_iso_utc(row.get("expires_at") or row.get("ttl_until"))
            if exp_dt is not None and now_dt >= exp_dt:
                ret_faded += 1
                continue
            created_dt = _parse_any_iso_utc(row.get("created_at"))
            raw_ttl = row.get("ttl_seconds")
            if (
                created_dt is not None
                and isinstance(raw_ttl, int)
                and not isinstance(raw_ttl, bool)
                and raw_ttl > 0
                and (now_dt - created_dt).total_seconds() >= raw_ttl
            ):
                ret_faded += 1
                continue
            decay_rate = row.get("decay_per_hour")
            intensity = row.get("intensity")
            if (
                isinstance(decay_rate, (int, float))
                and not isinstance(decay_rate, bool)
                and float(decay_rate) > 0.0
                and isinstance(intensity, (int, float))
                and not isinstance(intensity, bool)
            ):
                anchor_dt = _parse_any_iso_utc(
                    row.get("updated_at") or row.get("created_at") or doc.get("updated_at")
                )
                if anchor_dt is not None and now_dt > anchor_dt:
                    elapsed_h = (now_dt - anchor_dt).total_seconds() / 3600.0
                    if elapsed_h > 0.0:
                        new_int = round(max(0.0, float(intensity) - float(decay_rate) * elapsed_h), 4)
                        if new_int <= 0.08:
                            ret_faded += 1
                            continue
                        if new_int != round(float(intensity), 4):
                            row["intensity"] = new_int
                            row["updated_at"] = effective_iso
                            file_decayed += 1
            kept_ret.append(row)
        if ret_faded > 0:
            file_faded += ret_faded
            doc["retained_concerns"] = kept_ret
            doc["naturally_faded_count"] = int(doc.get("naturally_faded_count") or 0) + ret_faded
        elif file_decayed > 0:
            doc["retained_concerns"] = kept_ret

    if file_faded > 0 or file_decayed > 0:
        next_rev = int(doc.get("revision") or 0) + 1
        doc["revision"] = next_rev
        doc["updated_at"] = effective_iso
        try:
            _atomic_write_json_0600(cand, doc)
        except Exception:
            return 0, 0, 0
        return file_faded, file_decayed, next_rev
    return 0, 0, 0


def _is_spark_desire_tick_due_zero_write(
    spark_path: Path,
    now_dt: datetime,
    *,
    weather_changed: bool,
) -> bool:
    if weather_changed:
        return True
    try:
        raw_doc = json.loads(spark_path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if not isinstance(raw_doc, Mapping):
        return False
    anchor_raw = (
        raw_doc.get("last_desire_tick_at")
        or raw_doc.get("last_emerge_at")
        or raw_doc.get("updated_at")
    )
    anchor_dt = _parse_any_iso_utc(anchor_raw)
    if anchor_dt is None or (now_dt - anchor_dt).total_seconds() >= 900.0:
        return True
    for item in raw_doc.get("desires") or []:
        if not isinstance(item, Mapping) or item.get("status") != "active":
            continue
        exp_dt = _parse_any_iso_utc(item.get("expires_at") or item.get("ttl_until"))
        if exp_dt is not None and now_dt >= exp_dt:
            return True
        created_dt = _parse_any_iso_utc(item.get("created_at"))
        raw_ttl = item.get("ttl_seconds")
        if (
            created_dt is not None
            and isinstance(raw_ttl, int)
            and not isinstance(raw_ttl, bool)
            and raw_ttl > 0
            and (now_dt - created_dt).total_seconds() >= raw_ttl
        ):
            return True
        item_anchor = _parse_any_iso_utc(
            item.get("updated_at") or item.get("created_at") or raw_doc.get("updated_at")
        )
        raw_int = item.get("intensity")
        raw_rate = item.get("decay_per_hour")
        if (
            item_anchor is not None
            and now_dt > item_anchor
            and isinstance(raw_int, (int, float))
            and not isinstance(raw_int, bool)
            and isinstance(raw_rate, (int, float))
            and not isinstance(raw_rate, bool)
            and float(raw_rate) > 0.0
        ):
            elapsed_h = (now_dt - item_anchor).total_seconds() / 3600.0
            if float(raw_int) - float(raw_rate) * elapsed_h <= 0.08:
                return True
    return False


def _maybe_tick_everyday_desires(
    root_path: Path,
    now_iso: Optional[str],
    *,
    weather_changed: bool = False,
) -> Optional[dict[str, Any]]:
    """Advance real desire TTL/decay & bounded autonomous emergence ONLY when state exists & due.

    Never creates ``everyday_desires.json`` or ``v05_inner_spark.json`` on bare unbootstrapped
    directories and performs zero disk writes when nothing is due or changed.
    """

    life_desires_path = root_path / "life" / "everyday_desires.json"
    phone_desires_path = root_path / "phone" / "everyday_desires.json"
    spark_path = root_path / "life" / "v05_inner_spark.json"

    def _is_safe_file(p: Path) -> bool:
        return (
            not p.is_symlink()
            and p.exists()
            and p.is_file()
            and not (p.parent.exists() and p.parent.is_symlink())
        )

    life_exists = _is_safe_file(life_desires_path)
    phone_exists = _is_safe_file(phone_desires_path)
    spark_exists = _is_safe_file(spark_path)

    if not life_exists and not phone_exists and not spark_exists:
        return None

    effective_iso = now_iso or _now_iso()
    now_dt = _parse_any_iso_utc(effective_iso)
    if now_dt is None:
        return None

    total_faded = 0
    total_decayed = 0
    total_emerged = 0
    total_evicted = 0
    updated_paths: list[str] = []
    last_rev = 0
    spark_tick_rep: Optional[dict[str, Any]] = None
    spark_emerge_rep: Optional[dict[str, Any]] = None
    everyday_rep: Optional[dict[str, Any]] = None

    spark_due = spark_exists and _is_spark_desire_tick_due_zero_write(
        spark_path,
        now_dt,
        weather_changed=weather_changed,
    )

    if spark_due:
        try:
            from components.life.scripts import v05_dreams_desires_foreshadow as v05_spark
        except Exception:  # pragma: no cover
            try:
                import v05_dreams_desires_foreshadow as v05_spark  # type: ignore[no-redef]
            except Exception:
                v05_spark = None  # type: ignore[assignment]
        if v05_spark is not None:
            try:
                tick_res = v05_spark.tick_desire_lifecycle(root_path, now_iso=effective_iso)
                if isinstance(tick_res, Mapping) and tick_res.get("changed"):
                    spark_tick_rep = dict(tick_res)
                    total_faded += int(tick_res.get("faded_count") or 0)
                    total_decayed += int(tick_res.get("decayed_count") or 0)
                    total_evicted += int(tick_res.get("evicted_count") or 0)
                    if tick_res.get("spark_changed"):
                        updated_paths.append(str(spark_path))
                    if tick_res.get("everyday_changed") and life_exists:
                        updated_paths.append(str(life_desires_path))
                    if isinstance(tick_res.get("everyday_desires_receipt"), Mapping):
                        everyday_rep = dict(tick_res["everyday_desires_receipt"])
            except Exception:
                pass
            try:
                emerge_res = v05_spark.emerge_autonomous_desires(root_path, now_iso=effective_iso)
                if isinstance(emerge_res, Mapping) and emerge_res.get("changed"):
                    spark_emerge_rep = dict(emerge_res)
                    total_emerged += int(emerge_res.get("emerged_count") or 0)
                    total_evicted += len(emerge_res.get("evicted_desires") or [])
                    if str(spark_path) not in updated_paths:
                        updated_paths.append(str(spark_path))
                    if (
                        life_exists
                        and isinstance(emerge_res.get("everyday_sync"), Mapping)
                        and emerge_res["everyday_sync"].get("changed")
                        and str(life_desires_path) not in updated_paths
                    ):
                        updated_paths.append(str(life_desires_path))
                    if isinstance(emerge_res.get("revision"), int):
                        last_rev = max(last_rev, int(emerge_res["revision"]))
            except Exception:
                pass
    elif life_exists:
        try:
            from components.life.scripts import everyday_desire_lifecycle as edl
        except Exception:  # pragma: no cover
            try:
                import everyday_desire_lifecycle as edl  # type: ignore[no-redef]
            except Exception:
                edl = None  # type: ignore[assignment]
        if edl is not None:
            try:
                # When spark decay/emergence isn't due (<900s), only sweep real expired TTLs &
                # source-lost concerns without 60s continuous intensity float churn.
                ed_res = edl.sweep_everyday_desires_ttl_and_decay(
                    root_path,
                    now_iso=effective_iso,
                    decay_intensity=not spark_exists,
                )
                if isinstance(ed_res, Mapping) and ed_res.get("changed"):
                    everyday_rep = dict(ed_res)
                    total_faded += int(ed_res.get("faded_count") or 0)
                    total_decayed += int(ed_res.get("decayed_count") or 0)
                    updated_paths.append(str(life_desires_path))
                    if isinstance(ed_res.get("revision"), int):
                        last_rev = max(last_rev, int(ed_res["revision"]))
            except Exception:
                pass

    if phone_exists:
        pf, pd, prev = _sweep_legacy_phone_everyday_desires(
            phone_desires_path,
            now_dt,
            effective_iso,
        )
        if pf > 0 or pd > 0:
            total_faded += pf
            total_decayed += pd
            updated_paths.append(str(phone_desires_path))
            last_rev = max(last_rev, prev)

    if not updated_paths:
        return None

    out: dict[str, Any] = {
        "ok": True,
        "changed": True,
        "faded_count": total_faded,
        "decayed_count": total_decayed,
        "emerged_count": total_emerged,
        "evicted_count": total_evicted,
        "updated_paths": updated_paths,
        "revision": last_rev,
        "updated_at": effective_iso,
        "frustration_debt": 0,
        "llm_calls": 0,
    }
    if everyday_rep is not None:
        out["everyday_desires_receipt"] = everyday_rep
    if spark_tick_rep is not None:
        out["spark_tick_receipt"] = spark_tick_rep
    if spark_emerge_rep is not None:
        out["spark_emerge_receipt"] = spark_emerge_rep
    return out


def _extract_weather_from_nb_report(nb_report: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Read the current weather string from a v0.4 neighborhood tick receipt (zero-write)."""
    if not isinstance(nb_report, Mapping):
        return None
    wp = nb_report.get("weather_pulse")
    if isinstance(wp, Mapping):
        w = str(wp.get("weather") or "").strip().lower()
        if w:
            return w
    env = nb_report.get("environment")
    if isinstance(env, Mapping):
        w = str(env.get("weather") or "").strip().lower()
        if w:
            return w
    w = str(nb_report.get("weather") or "").strip().lower()
    return w or None


def _maybe_tick_v09_world_commitments(
    root_path: Path,
    now_iso: Optional[str],
    *,
    weather_changed: bool = False,
    new_weather: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """O(1) zero-spin 60s heartbeat hook for v0.9 NPC & venue commitments (Blueprint §6.2).

    Calls ``world_commitments_engine.check_heartbeat_needed_zero_write`` first and
    returns ``None`` immediately (0 disk writes, 0 ``.lock`` files, 0 LLM calls) when
    the state file is absent OR when ``now < min_next_due_at`` and weather has not
    materially affected an open weather-sensitive commitment.
    """
    try:
        from components.world.scripts import world_commitments_engine as _wce
    except Exception:  # pragma: no cover
        try:
            import world_commitments_engine as _wce  # type: ignore[no-redef]
        except Exception:
            return None

    effective_iso = now_iso or _now_iso()
    clean_weather = (
        str(new_weather).strip().lower()
        if isinstance(new_weather, str) and new_weather.strip()
        else None
    )

    try:
        if not _wce.check_heartbeat_needed_zero_write(
            root_path,
            now_iso=effective_iso,
            current_weather=clean_weather,
        ):
            return None
    except Exception:
        return None

    transitions: list[dict[str, Any]] = []
    affected_commitments: list[dict[str, Any]] = []
    notices_posted: list[dict[str, Any]] = []
    shelf_releases: list[dict[str, Any]] = []
    disk_written = False
    min_next_due_at: Optional[str] = None
    weather_receipt: Optional[dict[str, Any]] = None
    due_receipt: Optional[dict[str, Any]] = None

    if weather_changed and clean_weather:
        try:
            w_res = _wce.notify_world_condition_changed(
                root_path,
                condition_kind="weather",
                new_value=clean_weather,
                now_iso=effective_iso,
            )
            if isinstance(w_res, Mapping):
                weather_receipt = dict(w_res)
                affected_commitments.extend(list(w_res.get("affected_commitments") or []))
                notices_posted.extend(list(w_res.get("notices_posted") or []))
                if w_res.get("disk_written"):
                    disk_written = True
                if w_res.get("min_next_due_at") is not None:
                    min_next_due_at = str(w_res.get("min_next_due_at"))
        except Exception:
            weather_receipt = None

    still_needed = False
    try:
        still_needed = _wce.check_heartbeat_needed_zero_write(
            root_path,
            now_iso=effective_iso,
            current_weather=clean_weather,
        )
    except Exception:
        still_needed = False

    if still_needed:
        try:
            d_res = _wce.advance_due_commitments(
                root_path,
                now_iso=effective_iso,
                current_weather=clean_weather,
            )
            if isinstance(d_res, Mapping):
                due_receipt = dict(d_res)
                transitions.extend(list(d_res.get("transitions") or []))
                notices_posted.extend(list(d_res.get("notices_posted") or []))
                shelf_releases.extend(list(d_res.get("shelf_releases") or []))
                if d_res.get("disk_written"):
                    disk_written = True
                min_next_due_at = (
                    str(d_res.get("min_next_due_at"))
                    if d_res.get("min_next_due_at") is not None
                    else None
                )
        except Exception:
            due_receipt = None

    if not disk_written and not transitions and not affected_commitments:
        return None

    out: dict[str, Any] = {
        "ok": True,
        "status": "advanced" if (transitions or affected_commitments) else "weather_synced",
        "advanced_count": len(transitions),
        "affected_count": len(affected_commitments),
        "transitions": transitions,
        "affected_commitments": affected_commitments,
        "notices_posted": notices_posted,
        "shelf_releases": shelf_releases,
        "min_next_due_at": min_next_due_at,
        "disk_written": bool(disk_written),
        "llm_calls": 0,
    }
    if weather_receipt is not None:
        out["weather_condition_receipt"] = weather_receipt
    if due_receipt is not None:
        out["due_advance_receipt"] = due_receipt
    return out


_CANONICAL_INSTANCE_SUBDIRS: frozenset[str] = frozenset({
    "one-day",
    "world-home",
    "world",
    "life",
    "body",
    "memory",
    "state",
    "phone",
    "run",
    "chiyo",
    "data",
})


def _is_empty_existing_dir(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_dir():
            return False
        return not any(path.iterdir())
    except OSError:
        return False


def _daily_living_state_hint_exists(root_path: Path) -> bool:
    """O(1) read-only path probe so a clean root never imports the heavy modules."""

    try:
        current = Path(str(root_path))
    except Exception:
        return False
    try:
        if current.is_symlink():
            return False
    except OSError:
        return False
    if _is_empty_existing_dir(current):
        return False

    for step in range(6):
        for relative in (
            ("life", "v09_daily_living_state.json"),
            ("one-day", "life", "v09_daily_living_state.json"),
        ):
            try:
                cand = current.joinpath(*relative)
                if not cand.is_symlink() and not cand.parent.is_symlink() and cand.is_file():
                    return True
            except OSError:
                return False
        if step >= 5:
            break
        if current.name not in _CANONICAL_INSTANCE_SUBDIRS:
            break
        parent = current.parent
        if parent == current:
            break
        current = parent
    return False


def _build_active_desire_snapshot_zero_write(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Return a public/partner-safe active desire_snapshot ONLY when v06_desire_mainline.json exists on disk."""
    try:
        if root_path.is_symlink() or not root_path.is_dir():
            return None
    except OSError:
        return None
    if _is_empty_existing_dir(root_path):
        return None
    try:
        from components.world.scripts import instance_paths as _ip_ml
        resolved_root = _ip_ml.resolve_instance_paths(root_path).day_root
    except Exception:
        resolved_root = root_path
    try:
        if resolved_root.is_symlink():
            return None
        if resolved_root != root_path and not (root_path / "one-day").is_dir():
            return None
        ml_file = resolved_root / "life" / "v06_desire_mainline.json"
        if ml_file.parent.is_symlink() or ml_file.is_symlink() or not ml_file.is_file():
            return None
    except OSError:
        return None

    try:
        from components.life.scripts import v06_desire_mainline_engine as _ml_eng
    except Exception:  # pragma: no cover
        try:
            import v06_desire_mainline_engine as _ml_eng  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        proj = _ml_eng.project_desire_mainline_zero_write(
            resolved_root,
            has_subject_capability=False,
            now_iso=now_iso,
        )
    except Exception:
        return None
    if not isinstance(proj, Mapping) or not bool(proj.get("active")):
        return None
    if str(proj.get("status") or "").strip().lower() == "culminated":
        return None
    cur_season = proj.get("current_season")
    if not isinstance(cur_season, Mapping):
        return None
    if bool(cur_season.get("season_completed", False)) or str(cur_season.get("status") or "").strip().lower() == "culminated":
        return None
    act_key = str(cur_season.get("current_act") or "")
    k_link = cur_season.get("keeper_link") if isinstance(cur_season.get("keeper_link"), Mapping) else {}
    t_ledger = cur_season.get("temptation_ledger") if isinstance(cur_season.get("temptation_ledger"), Mapping) else {}
    terr = cur_season.get("territory") if isinstance(cur_season.get("territory"), Mapping) else {}
    t_mode = str(terr.get("territory_mode") or "private_nook").strip().lower()
    c_shared = bool(terr.get("corner_shared", False))
    hide_private_nook = t_mode == "private_nook" and not c_shared
    cur_season_copy = copy.deepcopy(dict(cur_season))
    if hide_private_nook and isinstance(cur_season_copy.get("territory"), dict):
        cur_season_copy["territory"]["secret_spot_id"] = None
        cur_season_copy["territory"]["private_corner_secret_cn"] = None
        cur_season_copy["territory"]["invited_peek_note_cn"] = None
        cur_season_copy["territory"]["shared_territory_note_cn"] = None
    return {
        "active": True,
        "season_index": max(1, int(cur_season.get("season_index") or proj.get("season_index") or 1)),
        "active_act": act_key or None,
        "desire_id": str(cur_season.get("season_id") or "")[:64],
        "keeper_regular_id": str(k_link.get("keeper_id") or "")[:48],
        "temptation_active": act_key in ("act_1_spark_and_temptation", "act_3_bottleneck_and_crumpled_drafts"),
        "temptation_item_cn": str(t_ledger.get("default_temptation_item_cn") or "")[:32],
        "secret_grove_active": (act_key == "act_4_secret_exploration_and_territory") and (not hide_private_nook),
        "culmination_ready": act_key == "act_5_culmination_and_new_season",
        "plaza_spot_id": "blank_grove" if hide_private_nook else (str(terr.get("secret_spot_id") or "blank_grove")[:48] or "blank_grove"),
        "current_season": cur_season_copy,
    }


def _maybe_tick_v06_desire_mainline(
    root_path: Path,
    now_iso: Optional[str],
    *,
    host_gap_report: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Opt-in zero-LLM desire_mainline passive tick + missing inner-spark anchor sync.

    100% zero-write when ``life/v06_desire_mainline.json`` is absent, dormant, or already synced.
    """
    if isinstance(host_gap_report, Mapping) and (
        str(host_gap_report.get("kind") or "") == "HOST_GAP"
        or str(host_gap_report.get("gap_policy") or "") == "HOST_GAP"
    ):
        return None
    try:
        if root_path.is_symlink() or not root_path.is_dir():
            return None
    except OSError:
        return None
    if _is_empty_existing_dir(root_path):
        return None
    try:
        from components.world.scripts import instance_paths as _ip_mlt
        resolved_root = _ip_mlt.resolve_instance_paths(root_path).day_root
    except Exception:
        resolved_root = root_path
    try:
        if resolved_root.is_symlink():
            return None
        if resolved_root != root_path and not (root_path / "one-day").is_dir():
            return None
        ml_file = resolved_root / "life" / "v06_desire_mainline.json"
        if ml_file.parent.is_symlink() or ml_file.is_symlink() or not ml_file.is_file():
            return None
    except OSError:
        return None

    try:
        from components.life.scripts import v06_desire_mainline_engine as _ml_tick
    except Exception:  # pragma: no cover
        try:
            import v06_desire_mainline_engine as _ml_tick  # type: ignore[no-redef]
        except Exception:
            return None

    effective_iso = now_iso or _now_iso()
    try:
        passive = _ml_tick.tick_desire_mainline_passive(resolved_root, now_iso=effective_iso)
    except Exception:
        return None
    if not isinstance(passive, Mapping) or not bool(passive.get("active")):
        return None
    if str(passive.get("status") or "").strip().lower() == "culminated":
        return None

    if _is_calm_gate_quiet_or_cooldown_zero_write(resolved_root, effective_iso):
        return None

    spark_file = resolved_root / "life" / "v05_inner_spark.json"
    try:
        if spark_file.is_symlink() or spark_file.parent.is_symlink():
            return None
        spark_exists = spark_file.is_file()
    except OSError:
        return None

    ml_doc = _read_json(ml_file)
    if isinstance(ml_doc, Mapping):
        if str(ml_doc.get("status") or "").strip().lower() == "culminated":
            return None
        ml_cur = ml_doc.get("current_season")
        if isinstance(ml_cur, Mapping) and (
            bool(ml_cur.get("season_completed", False))
            or str(ml_cur.get("status") or "").strip().lower() == "culminated"
        ):
            return None

    try:
        cands = _ml_tick.build_mainline_spark_candidates_zero_write(resolved_root)
    except Exception:
        cands = []
    if not cands:
        return None

    slot_desire_ids_by_anchor: dict[str, str] = {}
    slot_desire_ids_by_layer: dict[str, str] = {}
    if isinstance(ml_doc, Mapping) and isinstance(ml_doc.get("current_season"), Mapping):
        drawer = ml_doc["current_season"].get("open_drawer")
        if isinstance(drawer, Mapping):
            for lyr, sl in drawer.items():
                if isinstance(sl, Mapping):
                    s_did = str(sl.get("desire_id") or "").strip()
                    s_anc = str(sl.get("world_anchor") or "").strip()
                    if s_did:
                        slot_desire_ids_by_layer[str(lyr)] = s_did
                        if s_anc:
                            slot_desire_ids_by_anchor[s_anc] = s_did

    spark_doc = _read_json(spark_file) if spark_exists else {}
    existing_anchors: set[str] = set()
    settled_anchors: set[str] = set()
    settled_desire_ids: set[str] = set()
    raw_desires = spark_doc.get("desires")
    if isinstance(raw_desires, list):
        for row in raw_desires:
            if not isinstance(row, Mapping):
                continue
            row_st = str(row.get("status") or "active").strip().lower()
            anc = str(row.get("world_anchor") or "").strip()
            did = str(row.get("desire_id") or "").strip()
            if row_st == "active":
                if anc:
                    existing_anchors.add(anc)
            elif row_st in ("fulfilled", "faded", "evicted_by_cap"):
                if anc:
                    settled_anchors.add(anc)
                if did:
                    settled_desire_ids.add(did)

    missing: list[Mapping[str, Any]] = []
    for cand in cands:
        anc_c = str(cand.get("world_anchor") or "").strip()
        lyr_c = str(cand.get("layer") or "").strip()
        did_c = str(
            cand.get("desire_id")
            or slot_desire_ids_by_anchor.get(anc_c)
            or slot_desire_ids_by_layer.get(lyr_c)
            or ""
        ).strip()
        if anc_c in existing_anchors or anc_c in settled_anchors:
            continue
        if did_c and did_c in settled_desire_ids:
            continue
        missing.append(cand)
    if not missing:
        return None

    try:
        from components.life.scripts import v05_dreams_desires_foreshadow as _v05_sp_sync
    except Exception:  # pragma: no cover
        try:
            import v05_dreams_desires_foreshadow as _v05_sp_sync  # type: ignore[no-redef]
        except Exception:
            return None

    synced: list[str] = []
    for cand in missing:
        try:
            _v05_sp_sync.record_subject_desire(
                resolved_root,
                layer=str(cand["layer"]),
                category=str(cand.get("category") or "craft_ambition"),
                origin=str(cand.get("origin") or "self_emerged"),
                world_anchor=str(cand["world_anchor"]),
                text=str(cand["text"]),
                intensity=float(cand.get("intensity", 0.80)),
                decay_per_hour=float(cand["decay_per_hour"]),
                estimated_cost_jpy=int(cand.get("estimated_cost_jpy", 0)),
                requires_outing=bool(cand.get("requires_outing", False)),
                shared=bool(cand.get("shared", True)),
                now_iso=effective_iso,
                actor_side="subject",
            )
            synced.append(str(cand["world_anchor"]))
        except Exception:
            continue
    if not synced:
        return None
    return {
        "ok": True,
        "active": True,
        "season_index": int(passive.get("season_index") or 1),
        "current_act": passive.get("current_act"),
        "synced_spark_anchors": synced,
        "llm_calls": 0,
    }


def _maybe_tick_v05_world_director(
    root_path: Path,
    now_iso: Optional[str],
    *,
    weather_changed: bool = False,
    new_weather: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Beat-1/Morning zero-LLM WorldDirector daily sheet planner (O(1) zero-write on uninitialized/same-day roots).

    Strictly zero-write when ``root_path`` has no initialized town/daily-living/clock state or when
    today's daily sheet is already planned and weather has not changed. Always runs with ``llm_calls == 0``.
    """
    try:
        if root_path.is_symlink() or not root_path.is_dir():
            return None
    except OSError:
        return None
    if _is_empty_existing_dir(root_path):
        return None

    try:
        from components.world.scripts import instance_paths as _ip
        resolved_root = _ip.resolve_instance_paths(root_path).day_root
    except Exception:
        resolved_root = root_path

    try:
        if resolved_root.is_symlink():
            return None
        if resolved_root != root_path and not (root_path / "one-day").is_dir():
            return None
    except OSError:
        return None

    effective_iso = now_iso or _now_iso()
    desire_snap = _build_active_desire_snapshot_zero_write(root_path, effective_iso)

    # Require at least one initialized living/town state file (or active desire mainline) before planning so bare dirs stay 0-write.
    init_markers = (
        resolved_root / "world" / "v05_world_director.json",
        resolved_root / "world" / "v05_living_town.json",
        resolved_root / "life" / "v09_daily_living_state.json",
    )
    initialized = desire_snap is not None
    if not initialized:
        for m_path in init_markers:
            try:
                if m_path.parent.is_symlink() or m_path.is_symlink():
                    return None
                if m_path.is_file():
                    initialized = True
                    break
            except OSError:
                continue
    if not initialized:
        return None

    try:
        from components.world.scripts import v05_world_director as _wd
    except Exception:  # pragma: no cover
        try:
            import v05_world_director as _wd  # type: ignore[no-redef]
        except Exception:
            return None

    now_dt = _parse_any_iso_utc(effective_iso)
    if now_dt is None:
        return None
    biz_dt = now_dt.astimezone(timezone(timedelta(hours=8)))
    local_date = biz_dt.strftime("%Y-%m-%d")

    target_file = _wd.director_state_path(root_path)
    try:
        if target_file.parent.is_symlink() or target_file.is_symlink():
            return None
        if target_file.is_file():
            existing = json.loads(target_file.read_text(encoding="utf-8"))
            if isinstance(existing, Mapping):
                ds = existing.get("daily_sheet") if isinstance(existing.get("daily_sheet"), Mapping) else {}
                stored_date = str(ds.get("local_date") or "").strip()
                stored_weather = str(ds.get("weather") or "").strip().lower()
                norm_new_w = str(new_weather or "").strip().lower().replace(" ", "_")
                if stored_date == local_date and (
                    not weather_changed or not norm_new_w or stored_weather == norm_new_w
                ):
                    if desire_snap is None:
                        return None
                    wmeta = existing.get("desire_witness_meta") if isinstance(existing.get("desire_witness_meta"), Mapping) else {}
                    if (
                        str(wmeta.get("local_date") or "") == local_date
                        and str(wmeta.get("weather") or "").strip().lower() == stored_weather
                        and str(wmeta.get("active_act") or "") == str(desire_snap.get("active_act") or "")
                    ):
                        return None
                    witness_only = _wd.tick_world_director_desire_witness(
                        root_path,
                        desire_snapshot=desire_snap,
                        now_iso=effective_iso,
                        weather=stored_weather or None,
                        persist_if_active=True,
                    )
                    if not isinstance(witness_only, Mapping) or not witness_only.get("wrote_disk"):
                        return None
                    return {
                        "ok": True,
                        "status": "desire_witness_updated",
                        "local_date": local_date,
                        "smoke_knob": str(existing.get("smoke_knob") or "offline_zero"),
                        "weather": stored_weather or "clear",
                        "chalkboard_lines": list(ds.get("chalkboard_lines") or []),
                        "is_quiet_day": bool(witness_only.get("calm_gate_blocked")),
                        "weather_veto_active": bool(witness_only.get("weather_veto_active")),
                        "desire_active": True,
                        "active_act": desire_snap.get("active_act"),
                        "desire_beats_count": int(witness_only.get("beat_count") or 0),
                        "llm_calls": 0,
                    }
    except Exception:
        return None

    try:
        snap = _wd.plan_daily_world_sheet_zero_llm(
            root_path,
            now_iso=effective_iso,
            weather=new_weather if (weather_changed and new_weather) else None,
            weather_changed=bool(weather_changed),
            desire_snapshot=desire_snap,
        )
        if desire_snap is not None and isinstance(snap, Mapping) and snap.get("ok"):
            planned_w = str(((snap.get("daily_sheet") or {}).get("weather")) or "").strip().lower() or None
            _wd.tick_world_director_desire_witness(
                root_path,
                desire_snapshot=desire_snap,
                now_iso=effective_iso,
                weather=planned_w,
                persist_if_active=True,
            )
    except Exception:
        return None

    if not isinstance(snap, Mapping) or not snap.get("ok"):
        return None
    sheet = snap.get("daily_sheet") if isinstance(snap.get("daily_sheet"), Mapping) else {}
    calm = snap.get("calm_gate") if isinstance(snap.get("calm_gate"), Mapping) else {}
    veto = snap.get("weather_veto") if isinstance(snap.get("weather_veto"), Mapping) else {}
    out_wd: dict[str, Any] = {
        "ok": True,
        "status": str(snap.get("status") or "planned"),
        "local_date": str(sheet.get("local_date") or local_date),
        "smoke_knob": str(snap.get("smoke_knob") or "offline_zero"),
        "weather": str(sheet.get("weather") or "clear"),
        "chalkboard_lines": list(sheet.get("chalkboard_lines") or []),
        "is_quiet_day": bool(calm.get("is_quiet_day")),
        "weather_veto_active": bool(veto.get("active")),
        "revision": int(snap.get("revision") or 0),
        "llm_calls": 0,
    }
    if desire_snap is not None:
        out_wd["desire_active"] = True
        out_wd["active_act"] = desire_snap.get("active_act")
    return out_wd


def _maybe_tick_v09_daily_living(
    root_path: Path,
    now_iso: Optional[str],
    *,
    weather_changed: bool = False,
    new_weather: str = "",
) -> Optional[dict[str, Any]]:
    """O(1) zero-write 60s heartbeat hook for the v0.9 visible daily living routine.

    Calls ``check_daily_living_tick_needed_zero_write`` first and returns ``None``
    immediately (0 disk writes, 0 ``.lock`` files, 0 LLM calls) when the state file
    is absent OR when ``(local_date, kind, started_hm)`` already matches
    ``last_tick_marker``.
    """
    if not _daily_living_state_hint_exists(root_path):
        return None
    try:
        from components.life.scripts import v09_daily_living_routine as _routine
    except Exception:  # pragma: no cover
        try:
            import v09_daily_living_routine as _routine  # type: ignore[no-redef]
        except Exception:
            return None

    effective_iso = now_iso or _now_iso()
    try:
        tick_res: Optional[dict[str, Any]] = None
        if _routine.check_daily_living_tick_needed_zero_write(root_path, effective_iso):
            tick_res = _routine.tick_daily_living_routine(root_path, effective_iso, release_autonomy=False)
        auto_plan = None
        maybe_auto = getattr(_routine, "maybe_auto_plan_today_with_llm", None)
        if callable(maybe_auto):
            auto_plan = maybe_auto(root_path, effective_iso)
        shock_plan = None
        weather_text = str(new_weather or "").strip()
        if weather_changed and any(tok in weather_text.lower() for tok in ("rain", "雨", "storm", "shower")):
            maybe_shock = getattr(_routine, "maybe_replan_on_shock_with_llm", None)
            if callable(maybe_shock):
                shock_plan = maybe_shock(
                    root_path,
                    effective_iso,
                    shock_kind="weather_rain",
                    shock_detail_cn=weather_text,
                )
        if tick_res is not None and (auto_plan is not None or shock_plan is not None):
            out = dict(tick_res)
            if auto_plan is not None:
                out["llm_auto_plan"] = auto_plan
            if shock_plan is not None:
                out["llm_shock_plan"] = shock_plan
            return out
        return tick_res if tick_res is not None else (auto_plan if auto_plan is not None else shock_plan)
    except Exception:
        return None


def _find_dynamic_catalog_file_zero_write(root_path: Path) -> Optional[Path]:
    """O(1) zero-write check for ``<day_root>/world/dynamic_content_catalog.json`` (rejects symlinks)."""

    try:
        if root_path.is_symlink() or not root_path.is_dir():
            return None
    except OSError:
        return None

    direct = root_path / "world" / "dynamic_content_catalog.json"
    try:
        if direct.parent.is_symlink() or direct.is_symlink():
            return None
        if direct.is_file():
            return direct
    except OSError:
        return None

    try:
        from components.world.scripts import instance_paths as _ip
    except Exception:  # pragma: no cover
        try:
            import instance_paths as _ip  # type: ignore[no-redef]
        except Exception:
            return None

    try:
        canonical_root = _ip.resolve_instance_paths(root_path).day_root
        cand = canonical_root / "world" / "dynamic_content_catalog.json"
        if canonical_root.is_symlink() or cand.parent.is_symlink() or cand.is_symlink():
            return None
        return cand if cand.is_file() else None
    except Exception:
        return None


def _maybe_tick_dynamic_catalog(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Low-frequency morning refresh hook for an existing dynamic content catalog.

    Strict zero-write invariant:
    - Returns ``None`` immediately (0 disk writes, 0 ``.lock`` files, ``llm_calls == 0``)
      when ``root_path`` is uninitialized or ``world/dynamic_content_catalog.json`` is absent.
    - Returns ``None`` unless ``auto_refresh_enabled`` is explicitly ``True`` in the
      catalog file, local business time is within the morning window (06:00-09:59 +08:00),
      and ``world_content_generator.is_refresh_window_due_zero_write`` is ``True``.
    - Defaults to ``generation_mode="offline"`` (``llm_calls == 0``) unless
      ``auto_llm_refresh`` is explicitly ``True``. Any error is caught and returns
      ``None`` so other heartbeat beats are never blocked.
    """

    catalog_path = _find_dynamic_catalog_file_zero_write(root_path)
    if catalog_path is None:
        return None

    try:
        raw_doc = json.loads(catalog_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw_doc, Mapping):
        return None
    if raw_doc.get("auto_refresh_enabled") is not True:
        return None

    effective_iso = now_iso or _now_iso()
    now_dt = _parse_any_iso_utc(effective_iso)
    if now_dt is None:
        return None

    biz_tz = timezone(timedelta(hours=8))
    local_dt = now_dt.astimezone(biz_tz)
    if not (6 <= local_dt.hour < 10):
        return None

    try:
        from components.world.scripts import world_content_generator as _wcg
    except Exception:  # pragma: no cover
        try:
            import world_content_generator as _wcg  # type: ignore[no-redef]
        except Exception:
            return None

    raw_interval = raw_doc.get("auto_refresh_interval_hours")
    if isinstance(raw_interval, int) and not isinstance(raw_interval, bool):
        interval_hours = max(int(getattr(_wcg, "MIN_GENERATION_COOLDOWN_HOURS", 12)), min(168, raw_interval))
    else:
        interval_hours = 24

    store_ids: list[str] = []
    raw_stores = raw_doc.get("auto_refresh_stores")
    if isinstance(raw_stores, (list, tuple)):
        for entry in raw_stores[:6]:
            if isinstance(entry, str) and entry.strip() and entry.strip() not in store_ids:
                store_ids.append(entry.strip())
    if not store_ids:
        seen_stores: set[str] = set()
        raw_cooldowns = raw_doc.get("store_cooldowns")
        if isinstance(raw_cooldowns, Mapping):
            for sid in raw_cooldowns.keys():
                if isinstance(sid, str) and sid.strip():
                    seen_stores.add(sid.strip())
        raw_items = raw_doc.get("items")
        if isinstance(raw_items, Mapping):
            for item_row in raw_items.values():
                if isinstance(item_row, Mapping):
                    sid = str(item_row.get("store_id") or "").strip()
                    if sid:
                        seen_stores.add(sid)
        raw_events = raw_doc.get("events")
        if isinstance(raw_events, Mapping):
            for ev_row in raw_events.values():
                if isinstance(ev_row, Mapping):
                    vid = str(ev_row.get("venue_id") or "").strip()
                    if vid:
                        seen_stores.add(vid)
        store_ids = sorted(seen_stores)[:6]
    if not store_ids:
        store_ids = ["home_goods_store"]

    due_stores: list[str] = []
    for sid in store_ids:
        try:
            if _wcg.is_refresh_window_due_zero_write(
                root_path,
                sid,
                effective_iso,
                interval_hours=interval_hours,
            ):
                due_stores.append(sid)
        except Exception:
            continue

    if not due_stores:
        return None

    gen_mode = "llm" if (raw_doc.get("auto_llm_refresh") is True) else "offline"
    local_date = local_dt.strftime("%Y-%m-%d")

    refreshed_stores: list[str] = []
    store_tiers: dict[str, str] = {}
    total_items = 0
    total_events = 0
    total_llm_calls = 0
    last_revision = 0
    last_updated_at = effective_iso

    resolve_tier_fn = getattr(_wcg, "resolve_store_tier_zero_write", None)
    for sid in due_stores[:3]:
        tier = "neighborhood"
        if callable(resolve_tier_fn):
            try:
                tier = str(resolve_tier_fn(root_path, sid) or "neighborhood")
            except Exception:
                tier = "neighborhood"
        op_key = f"hb_dyn_cat:{sid}:{local_date}"[:96]
        try:
            res = _wcg.generate_world_content_batch(
                root_path,
                store_id=sid,
                trigger_reason="DAILY_MORNING_REFRESH",
                generation_mode=gen_mode,
                world_context={"store_tier": tier},
                operation_key=op_key,
                now_iso=effective_iso,
            )
        except Exception:
            continue
        if not isinstance(res, Mapping) or not res.get("ok"):
            continue
        status = str(res.get("status") or "")
        if status in ("already_applied", "noop") or res.get("idempotent_replay"):
            continue
        reg_items = list(res.get("registered_items") or [])
        reg_events = list(res.get("registered_events") or [])
        if not reg_items and not reg_events:
            continue
        refreshed_stores.append(sid)
        store_tiers[sid] = tier
        total_items += len(reg_items)
        total_events += len(reg_events)
        total_llm_calls += int(res.get("llm_calls") or 0)
        last_revision = int(res.get("revision") or last_revision)
        last_updated_at = str(res.get("updated_at") or last_updated_at)

    if not refreshed_stores:
        return None

    return {
        "ok": True,
        "status": "applied",
        "store_id": refreshed_stores[0],
        "refreshed_stores": refreshed_stores,
        "store_tiers": store_tiers,
        "generation_mode": gen_mode,
        "registered_items_count": total_items,
        "registered_events_count": total_events,
        "revision": last_revision,
        "updated_at": last_updated_at,
        "llm_calls": total_llm_calls,
    }


def _is_calm_gate_quiet_or_cooldown_zero_write(
    root_path: Path,
    now_iso: Optional[str],
) -> bool:
    """Zero-write wrapper around ``v05_world_director.is_calm_gate_quiet_or_cooldown_zero_write``."""

    try:
        from components.world.scripts import v05_world_director as _v05_wd
    except Exception:  # pragma: no cover
        try:
            import v05_world_director as _v05_wd  # type: ignore[no-redef]
        except Exception:
            return False
    try:
        return bool(_v05_wd.is_calm_gate_quiet_or_cooldown_zero_write(root_path, now_iso=now_iso))
    except Exception:
        return True


def _resolve_instance_start_dt_zero_write(root_path: Path) -> Optional[datetime]:
    candidates = [
        (root_path / "world" / "world_ring_unlocks.json", ("created_at",)),
        (root_path / "phone" / "v03_clock_state.json", ("created_at", "started_at")),
        (root_path / MANAGED_NAME, ("created_at",)),
        (root_path / "world" / "v04_neighborhood_state.json", ("created_at", "updated_at")),
    ]
    parsed_dts: list[datetime] = []
    for path, keys in candidates:
        if root_path.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
            continue
        doc = _read_json(path)
        for key in keys:
            dt = _parse_any_iso_utc(doc.get(key))
            if dt is not None:
                parsed_dts.append(dt)
        wc = (doc.get("clocks") or {}).get("wall_clock") if isinstance(doc.get("clocks"), Mapping) else None
        if isinstance(wc, Mapping):
            dt = _parse_any_iso_utc(wc.get("started_at"))
            if dt is not None:
                parsed_dts.append(dt)
    if not parsed_dts:
        return None
    return min(parsed_dts)


def _resolve_current_day_and_hour_zero_write(
    root_path: Path,
    now_iso: Optional[str],
    *,
    fallback_file: Optional[Path] = None,
) -> tuple[int, int]:
    biz_tz = timezone(timedelta(hours=8))
    now_dt = _parse_any_iso_utc(now_iso or _now_iso()) or datetime.now(tz=timezone.utc)
    local_dt = now_dt.astimezone(biz_tz)
    cur_hour = int(local_dt.hour)
    start_dt = _resolve_instance_start_dt_zero_write(root_path)
    if start_dt is not None:
        days_delta = (local_dt.date() - start_dt.astimezone(biz_tz).date()).days
        return (1 + max(0, days_delta)), cur_hour
    if fallback_file is not None and fallback_file.is_file() and not fallback_file.is_symlink():
        try:
            st = fallback_file.stat()
            file_dt = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).astimezone(biz_tz)
            days_delta = (local_dt.date() - file_dt.date()).days
            return (1 + max(0, days_delta)), cur_hour
        except OSError:
            pass
    return int(local_dt.date().toordinal()), cur_hour


def _is_heavy_rain_zero_write(
    root_path: Path,
    *,
    weather_hint: Optional[str] = None,
) -> bool:
    storm_tokens = {
        "heavy_rain",
        "downpour",
        "storm",
        "typhoon",
        "sea_gale",
        "thunder_blackout",
        "rain_heavy",
        "rainstorm",
        "大雨",
        "暴雨",
    }
    if weather_hint:
        if str(weather_hint).strip().lower() in storm_tokens:
            return True
    for rel in (
        ("world", "v04_neighborhood_state.json"),
        ("world", "v05_world_director.json"),
    ):
        cand = root_path.joinpath(*rel)
        if root_path.is_symlink() or cand.parent.is_symlink() or cand.is_symlink() or not cand.is_file():
            continue
        doc = _read_json(cand)
        env = doc.get("environment") if isinstance(doc.get("environment"), Mapping) else {}
        ds = doc.get("daily_sheet") if isinstance(doc.get("daily_sheet"), Mapping) else {}
        for raw_w in (env.get("weather"), ds.get("weather"), doc.get("weather")):
            w = str(raw_w or "").strip().lower()
            if w in storm_tokens:
                return True
    return False


def _find_world_data_home_zero_write(
    root_path: Path,
    rel_subpath: tuple[str, ...],
) -> Optional[Path]:
    if root_path.is_symlink():
        return None
    direct_path = (root_path / "data" / "world").joinpath(*rel_subpath)
    if not direct_path.is_symlink() and not direct_path.parent.is_symlink() and direct_path.is_file():
        return root_path
    try:
        from components.world.scripts import instance_paths as _ip
        resolved_home = _ip.resolve_instance_paths(root_path).world_home
        nested_path = (resolved_home / "data" / "world").joinpath(*rel_subpath)
        if (
            not resolved_home.is_symlink()
            and not nested_path.parent.is_symlink()
            and not nested_path.is_symlink()
            and nested_path.is_file()
        ):
            return resolved_home
    except Exception:
        pass
    return None


def _maybe_tick_ring_unlocks(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Advance ``world/world_ring_unlocks.json`` by days lived (zero-write when absent or unchanged)."""

    ring_path = root_path / "world" / "world_ring_unlocks.json"
    if root_path.is_symlink() or ring_path.parent.is_symlink() or ring_path.is_symlink() or not ring_path.is_file():
        return None
    try:
        from components.worldgen import generator as _wg_gen
    except Exception:  # pragma: no cover
        return None

    snap = _wg_gen.read_ring_unlock_state_zero_write(root_path)
    if not snap.get("exists") or snap.get("barrier_fail_closed"):
        return None
    if not (snap.get("locked_places") or ()):
        return None

    biz_tz = timezone(timedelta(hours=8))
    now_dt = _parse_any_iso_utc(now_iso or _now_iso()) or datetime.now(tz=timezone.utc)
    anchor_dt = _parse_any_iso_utc(snap.get("created_at")) or _resolve_instance_start_dt_zero_write(root_path)
    if anchor_dt is None:
        return None
    days_lived = max(0, (now_dt.astimezone(biz_tz).date() - anchor_dt.astimezone(biz_tz).date()).days)
    res = _wg_gen.tick_ring_unlocks_by_days(root_path, days_lived, now_iso=now_iso)
    if not isinstance(res, Mapping) or not res.get("changed"):
        return None
    return dict(res)


def _maybe_tick_companionship_stroll(
    root_path: Path,
    now_iso: Optional[str],
    *,
    rain_heavy: bool = False,
) -> Optional[dict[str, Any]]:
    """Lazy heartbeat tick for active ``world_companionship_stroll.json`` (0-write when absent)."""

    home_dir = _find_world_data_home_zero_write(root_path, ("world_companionship_stroll.json",))
    if home_dir is None:
        return None
    try:
        from components.world.scripts import world_travel_delivery as _wtd
    except Exception:  # pragma: no cover
        try:
            import world_travel_delivery as _wtd  # type: ignore[no-redef]
        except Exception:
            return None

    read_fn = getattr(_wtd, "read_companionship_stroll_zero_write", None)
    tick_fn = getattr(_wtd, "tick_companionship_stroll", None)
    if not callable(tick_fn):
        return None
    if callable(read_fn):
        try:
            snap = read_fn(home_dir)
        except Exception:
            return None
        if not isinstance(snap, Mapping) or not snap.get("active"):
            return None

    partner_closed = False
    for meta_path in (
        root_path / MANAGED_NAME,
        root_path / "one-day" / "instance.json",
    ):
        if meta_path.is_file() and not meta_path.is_symlink():
            meta = _read_json(meta_path)
            if meta.get("partner_window_closed") is True:
                partner_closed = True
                break

    try:
        res = tick_fn(
            home_dir,
            now_iso=now_iso,
            rain_heavy=bool(rain_heavy),
            partner_window_closed=partner_closed,
        )
    except Exception:
        return None
    if not isinstance(res, Mapping) or not res.get("changed"):
        return None
    return dict(res)


def _maybe_tick_entryway_parcels(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Lazy heartbeat settlement for next-day entryway parcels (0-write when absent or nothing due)."""

    home_dir = _find_world_data_home_zero_write(root_path, ("world_entryway_parcels.json",))
    if home_dir is None:
        return None
    parcel_path = home_dir / "data" / "world" / "world_entryway_parcels.json"
    doc = _read_json(parcel_path)
    deliveries = doc.get("deliveries")
    if not isinstance(deliveries, Mapping) or not any(
        isinstance(row, Mapping) and not row.get("delivered_to_entrance")
        for row in deliveries.values()
    ):
        return None

    try:
        from components.world.scripts import world_phone_shopping as _wps
    except Exception:  # pragma: no cover
        try:
            import world_phone_shopping as _wps  # type: ignore[no-redef]
        except Exception:
            return None

    cur_day, cur_hour = _resolve_current_day_and_hour_zero_write(
        root_path, now_iso, fallback_file=parcel_path
    )
    try:
        arrived = _wps.settle_arrived_entryway_parcels(
            home_dir,
            current_day=cur_day,
            current_hour=cur_hour,
        )
    except Exception:
        return None
    if not arrived:
        return None
    return {
        "ok": True,
        "arrived": list(arrived),
        "arrived_count": len(arrived),
        "current_day": cur_day,
        "current_hour": cur_hour,
        "llm_calls": 0,
    }


def _maybe_tick_consignment_sales(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Lazy heartbeat settlement for neighborhood consignment sales (0-write unless eligible)."""

    try:
        from components.world.scripts import v04_neighborhood_living as _v04_nb
    except Exception:  # pragma: no cover
        try:
            import v04_neighborhood_living as _v04_nb  # type: ignore[no-redef]
        except Exception:
            return None

    mpath_fn = getattr(_v04_nb, "v05_moments_state_path", None)
    settle_fn = getattr(_v04_nb, "settle_consignment_sales", None)
    if not callable(mpath_fn) or not callable(settle_fn):
        return None
    mpath = Path(mpath_fn(root_path))
    if root_path.is_symlink() or mpath.parent.is_symlink() or mpath.is_symlink() or not mpath.is_file():
        return None

    raw_doc = _read_json(mpath)
    consignments = raw_doc.get("consignments")
    if not isinstance(consignments, list):
        return None
    cur_day, _ = _resolve_current_day_and_hour_zero_write(
        root_path, now_iso, fallback_file=mpath
    )
    has_due = any(
        isinstance(row, Mapping)
        and row.get("status") == "CONSIGNED"
        and (cur_day - int(row.get("posted_day") or 0)) >= 2
        for row in consignments
    )
    if not has_due:
        return None

    world_seed = "seed_town"
    wp = raw_doc.get("world_seed")
    if isinstance(wp, str) and wp.strip():
        world_seed = wp.strip()
    else:
        marker = _read_json(root_path / MANAGED_NAME)
        wid = str(((marker.get("world_package") or {}) if isinstance(marker.get("world_package"), Mapping) else {}).get("world_id") or "").strip()
        if wid:
            world_seed = wid

    try:
        res = settle_fn(
            root_path,
            world_seed=world_seed,
            current_day=cur_day,
            operation_key=f"hb_consign:{cur_day}"[:96],
            now_iso=now_iso,
        )
    except Exception:
        return None
    if not isinstance(res, Mapping) or not res.get("newly_sold"):
        return None
    return dict(res)


def _maybe_tick_adult_intimacy(
    root_path: Path,
    now_iso: Optional[str],
) -> Optional[dict[str, Any]]:
    """Advance adult intimacy timers & 30m solo window ONLY when ``adult_confirmed == True``."""

    ai_path = root_path / "phone" / "adult_intimacy.json"
    if root_path.is_symlink() or ai_path.parent.is_symlink() or ai_path.is_symlink() or not ai_path.is_file():
        return None

    raw_doc = _read_json(ai_path)
    raw_gate = raw_doc.get("gate") if isinstance(raw_doc.get("gate"), Mapping) else None
    if raw_gate is None or raw_gate.get("adult_confirmed") is not True:
        return None

    if _is_forget_barrier_fail_closed_zero_write(root_path):
        return None

    try:
        from components.phone import adult_intimacy_view as _aiv
    except Exception:
        return None

    try:
        char_ctx = _aiv._load_character_context(root_path, subject_view=True)
        state, err = _aiv._read_stored_state_zero_write(root_path, char_ctx)
    except Exception:
        return None
    if err is not None or (state.get("gate") or {}).get("adult_confirmed") is not True:
        return None

    now_dt = _aiv._parse_now(now_iso)
    now_str = _aiv._to_iso(now_dt)
    biz_tz = timezone(timedelta(hours=8))
    local_dt = now_dt.astimezone(biz_tz)
    actions_taken: list[str] = []

    permits = state.get("permits") if isinstance(state.get("permits"), dict) else {}
    active_id = permits.get("active_permit_id")
    records = permits.get("records") if isinstance(permits.get("records"), dict) else {}
    rec = records.get(active_id) if active_id and isinstance(records, dict) else None
    if isinstance(rec, dict):
        p_state = str(rec.get("state") or "")
        mutated_permit = False
        if p_state == "ACTIVE":
            last_dt = _aiv._parse_stored_iso(rec.get("last_activity_at"))
            idle_sec = int(rec.get("idle_timeout_sec") or getattr(_aiv, "DEFAULT_IDLE_TIMEOUT_SEC", 600))
            if last_dt is not None and (now_dt - last_dt).total_seconds() >= idle_sec:
                ttl_sec = int(rec.get("paused_ttl_sec") or getattr(_aiv, "DEFAULT_PAUSED_DISCONNECT_TTL_SEC", 4 * 3600))
                rec["state"] = "PAUSED"
                rec["pause_reason"] = "IDLE_TIMEOUT"
                rec["paused_ttl_sec"] = ttl_sec
                rec["paused_expires_at"] = _aiv._to_iso(now_dt + timedelta(seconds=ttl_sec))
                rec["pending_widen"] = None
                rec["resume_confirms"] = []
                rec["resume_epoch"] = int(rec.get("resume_epoch") or 0) + 1
                rec["permit_revision"] = int(rec.get("permit_revision") or 1) + 1
                _aiv._sync_permit_rev(rec)
                rec["updated_at"] = now_str
                _aiv._sync_intimacy_co_presence(state, rec, now_str, root_path)
                mutated_permit = True
                actions_taken.append("idle_timeout_paused")
        elif p_state in ("PAUSED", "PAUSED_PRESENCE_UNKNOWN"):
            pexp_dt = _aiv._parse_stored_iso(rec.get("paused_expires_at"))
            if pexp_dt is None:
                base_dt = _aiv._parse_stored_iso(rec.get("updated_at"))
                ttl_sec = int(rec.get("paused_ttl_sec") or getattr(_aiv, "DEFAULT_PAUSED_DISCONNECT_TTL_SEC", 4 * 3600))
                pexp_dt = (base_dt + timedelta(seconds=ttl_sec)) if base_dt is not None else None
            if pexp_dt is not None and now_dt >= pexp_dt:
                rec["state"] = "EXPIRED"
                rec["phase"] = "ENDED"
                rec["end_reason"] = "DISCONNECT_TTL_EXPIRED"
                rec["pending_widen"] = None
                rec["permit_revision"] = int(rec.get("permit_revision") or 1) + 1
                _aiv._sync_permit_rev(rec)
                rec["updated_at"] = now_str
                permits["active_permit_id"] = None
                _aiv._sync_intimacy_co_presence(state, rec, now_str, root_path)
                mutated_permit = True
                actions_taken.append("paused_ttl_expired")

        if mutated_permit:
            state["revision"] = int(state.get("revision") or 0) + 1
            state["updated_at"] = now_str
            _aiv._atomic_write_json(ai_path, state)
            state, err = _aiv._read_stored_state_zero_write(root_path, char_ctx)
            if err is not None:
                return {
                    "ok": True,
                    "actions_taken": actions_taken,
                    "llm_calls": 0,
                }

    slot_min = 0 if local_dt.minute < 30 else 30
    slot_key = local_dt.replace(minute=slot_min, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")
    evaluated_slots = (state.get("solo") or {}).get("evaluated_slots") or {}
    if slot_key not in evaluated_slots:
        try:
            gate_proj = _aiv._evaluate_adult_gate(state, char_ctx)
            live_ov = _aiv._read_live_body_and_affect_zero_write(root_path, now_dt)
            body_proj = _aiv._derive_body_and_desire(state, now_dt, live_overlay=live_ov)
            space_proj = _aiv._derive_private_space(state)
            alone = (state.get("permits") or {}).get("active_permit_id") is None
            co_presence = "NONE" if alone else "ACTIVE"
            ineligible = _aiv._solo_ineligible_reason(
                state,
                gate_proj,
                body_proj,
                space_proj,
                co_presence=co_presence,
                alone=alone,
                busy=False,
            )
            if ineligible is None:
                _aiv.apply_adult_intimacy_action(
                    root_path,
                    {
                        "action": "evaluate_solo_window",
                        "slot_id": slot_key,
                        "co_presence": co_presence,
                        "alone": alone,
                        "busy": False,
                    },
                    now=now_str,
                    subject_view=True,
                )
                actions_taken.append("solo_window_evaluated")
        except Exception:
            pass

    if not actions_taken:
        return None
    return {
        "ok": True,
        "actions_taken": actions_taken,
        "slot_id": slot_key,
        "llm_calls": 0,
    }


# ======================= Wave 56 heartbeat closure (all strictly opt-in) =======================

W56_UNPACK_MIN_AGE_SECONDS = 600
W56_OFFER_STRESS_DECLINE = 0.65
W56_OFFER_SLEEP_DEBT_DECLINE = 3.0
W56_KEEPSAKE_MILESTONE_DAYS: tuple[int, ...] = (30, 100, 365)
W56_KEEPSAKE_GRACE_DAYS = 3
W56_KEEPSAKE_DAY_START_HOUR = 9
W56_KEEPSAKE_DAY_END_HOUR = 20
_W56_BJT = timezone(timedelta(hours=8))


def _w56_regular_nonsymlink(path: Path) -> bool:
    try:
        for cand in (path, path.parent):
            if cand.is_symlink():
                return False
        return path.is_file()
    except OSError:
        return False


def _w56_managed_created_dt(root_path: Path) -> Optional[datetime]:
    """``created_at`` of the managed instance marker (never created or touched here)."""
    for cand in (
        _managed_path(root_path),
        root_path / MANAGED_NAME,
        root_path / ".nyairo_day_managed.json",
    ):
        if not _w56_regular_nonsymlink(cand):
            continue
        try:
            doc = json.loads(cand.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        if isinstance(doc, Mapping):
            dt = _parse_any_iso_utc(doc.get("created_at"))
            if dt is not None:
                return dt
    return None


def _maybe_tick_v04_elastic_play_maintenance(
    root_path: Path,
    now_iso: Optional[str],
    *,
    host_gap_detected: bool = False,
) -> Optional[dict[str, Any]]:
    """Ch.49/53: rollover / offline-pause / stale-game maintenance; ``None`` (zero-write) otherwise."""
    if not _w56_regular_nonsymlink(root_path / "phone" / "v04_elastic_play.json"):
        return None
    try:
        from components.life.scripts import v04_elastic_play_learning as _v04_ep_mt
        report = _v04_ep_mt.tick_v04_elastic_play_maintenance(
            root_path, now_iso=now_iso, host_gap_detected=bool(host_gap_detected),
        )
    except Exception:
        return None
    if not isinstance(report, Mapping) or not report.get("changed"):
        return None
    return dict(report)


def _maybe_settle_starter_unpacking(root_path: Path, now_iso: Optional[str]) -> Optional[dict[str, Any]]:
    """Ch.91: calmly move unmoved ``starter_obj_*`` out of ``home_staging_corner`` after >= 10 min."""
    created_dt = _w56_managed_created_dt(root_path)
    if created_dt is None:
        return None
    now_dt = _parse_any_iso_utc(now_iso or _now_iso())
    if now_dt is None or (now_dt - created_dt).total_seconds() < W56_UNPACK_MIN_AGE_SECONDS:
        return None
    mpath = root_path / "world" / "v08_matter_space.json"
    if root_path.is_symlink() or not _w56_regular_nonsymlink(mpath):
        return None
    try:
        doc = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    objs = doc.get("matter_objects") if isinstance(doc, Mapping) else None
    if not isinstance(objs, Mapping):
        return None
    waiting = sorted(
        str(oid)
        for oid, row in objs.items()
        if str(oid).startswith("starter_obj_")
        and isinstance(row, Mapping)
        and str(row.get("parent_id") or "") == "home_staging_corner"
        and not row.get("discarded")
    )
    if not waiting or _is_forget_barrier_fail_closed_zero_write(root_path):
        return None
    try:
        from components.world.scripts import v08_universal_matter as _um_unpack
    except Exception:
        return None
    moved: list[dict[str, str]] = []
    zones = doc.get("zones") if isinstance(doc.get("zones"), Mapping) else {}
    occupancy: dict[str, int] = {}
    for row in objs.values():
        if isinstance(row, Mapping):
            pid = str(row.get("parent_id") or "")
            occupancy[pid] = occupancy.get(pid, 0) + 1

    def _has_room(zone_id: str) -> bool:
        zrow = zones.get(zone_id)
        if not isinstance(zrow, Mapping):
            return False
        try:
            cap = int(zrow.get("capacity_slots") or 0)
        except (TypeError, ValueError):
            cap = 0
        if cap <= 0:
            return True
        if zone_id == "dining_table":
            return occupancy.get(zone_id, 0) + 3 < cap
        if zone_id == "kitchen_counter":
            return occupancy.get(zone_id, 0) + 1 < cap
        return occupancy.get(zone_id, 0) < cap

    for oid in waiting[:2]:
        row = objs.get(oid) if isinstance(objs.get(oid), Mapping) else {}
        kind = str(row.get("item_kind") or "")
        preferred = ("home_desk", "window_sill", "window_side", "windowsill") if kind in ("paper", "tool") else (
            "window_sill", "window_side", "windowsill", "home_desk"
        )
        targets = [z for z in (*preferred, "kitchen_counter", "home_fridge_door", "dining_table") if _has_room(z)]
        for target in targets:
            try:
                _um_unpack.apply_matter_action(
                    root_path,
                    {"action": "MOVE_OBJECT", "object_id": oid, "target_parent_id": target},
                    actor_side="subject",
                    operation_key=f"w56_unpack:{oid}",
                    now_iso=now_iso,
                )
            except Exception:
                continue
            occupancy[target] = occupancy.get(target, 0) + 1
            moved.append({"object_id": oid, "target_parent_id": target})
            break
    if not moved:
        return None
    return {
        "ok": True,
        "status": "advanced",
        "moved": moved,
        "moved_count": len(moved),
        "cognitive_backfill_count": 0,
        "llm_calls": 0,
    }


def _w56_find_number(node: Any, key: str, depth: int = 0) -> Optional[float]:
    if depth > 4:
        return None
    if isinstance(node, Mapping):
        val = node.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        for sub in node.values():
            found = _w56_find_number(sub, key, depth + 1)
            if found is not None:
                return found
    return None


def _maybe_settle_schedule_offers(root_path: Path, now_iso: Optional[str]) -> Optional[dict[str, Any]]:
    """Ch.39: deterministically answer already-surfaced, still-undecided offers (opt-in only)."""
    if not _w56_regular_nonsymlink(root_path / "phone" / "emotional_tension.json"):
        return None
    try:
        from components.phone import emotional_tension_view as _et_off
        state, err = _et_off.read_emotional_tension_state(root_path)
    except Exception:
        return None
    if err is not None or not isinstance(state, Mapping):
        return None
    sched = state.get("schedule_domain") if isinstance(state.get("schedule_domain"), Mapping) else {}
    has_schedule_opt_in = (
        (root_path / "phone" / "character_pack_state.json").is_file()
        or bool(sched.get("surfaced_offer_ids"))
        or bool(sched.get("offer_decisions"))
    )
    if not has_schedule_opt_in:
        return None
    decisions = sched.get("offer_decisions") if isinstance(sched.get("offer_decisions"), Mapping) else {}
    undecided = [
        oid for oid in (sched.get("surfaced_offer_ids") or [])
        if isinstance(oid, str) and oid and oid not in decisions
    ]
    if not undecided:
        return None
    ctx = state.get("context") if isinstance(state.get("context"), Mapping) else {}
    try:
        sleep_debt = float(ctx.get("sleep_debt_hours") or 0.0)
    except (TypeError, ValueError):
        sleep_debt = 0.0
    stress = 0.0
    try:
        view = _et_off.read_emotional_tension(root_path, now=now_iso, subject_view=True)
        found = _w56_find_number(view, "stress_index")
        stress = float(found) if found is not None else 0.0
    except Exception:
        stress = 0.0
    decision = (
        "DECLINE"
        if stress >= W56_OFFER_STRESS_DECLINE or sleep_debt >= W56_OFFER_SLEEP_DEBT_DECLINE
        else "ACCEPT"
    )
    settled: list[dict[str, str]] = []
    for oid in undecided[:4]:
        safe_oid = re.sub(r"[^A-Za-z0-9_.:-]+", "_", oid)[:64]
        try:
            _et_off.apply_emotional_tension_action(
                root_path,
                {
                    "action": "respond_offer",
                    "offer_id": oid,
                    "decision": decision,
                    "operation_key": f"w56_offer:{safe_oid}",
                },
                now=now_iso,
                subject_view=True,
            )
        except Exception:
            continue
        settled.append({"offer_id": oid, "decision": decision})
    if not settled:
        return None
    return {
        "ok": True,
        "status": "advanced",
        "settled_offers": settled,
        "stress_index": round(stress, 4),
        "sleep_debt_hours": round(sleep_debt, 2),
        "cognitive_backfill_count": 0,
        "llm_calls": 0,
    }


def _w56_declared_birthday_mmdd(root_path: Path, hc_doc: Mapping[str, Any]) -> str:
    """Only an explicitly declared MM-DD counts; a birthday is never guessed."""
    cands: list[Any] = [hc_doc.get("declared_birthday_mmdd")]
    sd = hc_doc.get("special_days")
    if isinstance(sd, Mapping):
        cands.append(sd.get("declared_birthday_mmdd"))
    for row in hc_doc.get("special_day_keepsakes") or []:
        if isinstance(row, Mapping) and str(row.get("occasion_kind") or "") == "declared_birthday":
            cands.append(row.get("declared_birthday_mmdd"))
    for cand in cands:
        txt = str(cand or "").strip()
        if re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", txt):
            return txt
    return ""


def _maybe_tick_special_day_keepsakes(root_path: Path, now_iso: Optional[str]) -> Optional[dict[str, Any]]:
    """Ch.92/96: daytime-only (09:00-20:00) keepsake on a declared birthday or 30/100/365-day mark."""
    hc_path = root_path / "world" / "v05_home_craft.json"
    if not _w56_regular_nonsymlink(hc_path):
        return None
    now_dt = _parse_any_iso_utc(now_iso or _now_iso())
    if now_dt is None:
        return None
    local_dt = now_dt.astimezone(_W56_BJT)
    if not (W56_KEEPSAKE_DAY_START_HOUR <= local_dt.hour < W56_KEEPSAKE_DAY_END_HOUR):
        return None
    try:
        hc_doc = json.loads(hc_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not isinstance(hc_doc, Mapping):
        return None
    local_date = local_dt.date().isoformat()
    existing = [r for r in (hc_doc.get("special_day_keepsakes") or []) if isinstance(r, Mapping)]
    due: Optional[tuple[str, str, Optional[str], str]] = None
    mmdd = _w56_declared_birthday_mmdd(root_path, hc_doc)
    if mmdd and local_dt.strftime("%m-%d") == mmdd:
        if not any(
            str(r.get("occasion_kind") or "") == "declared_birthday" and str(r.get("local_date") or "") == local_date
            for r in existing
        ):
            due = ("declared_birthday", "生日这天桌上的小卡片", mmdd, f"birthday_{local_date}")
    if due is None:
        created_dt = _w56_managed_created_dt(root_path)
        if created_dt is not None:
            days = (local_dt.date() - created_dt.astimezone(_W56_BJT).date()).days
            for mark in sorted(W56_KEEPSAKE_MILESTONE_DAYS, reverse=True):
                if mark <= days < mark + W56_KEEPSAKE_GRACE_DAYS:
                    title = f"住进来第{mark}天的小纪念卡"
                    if not any(str(r.get("title_cn") or "") == title for r in existing):
                        due = ("move_in_milestone", title, None, f"milestone_{mark}")
                    break
    if due is None or _is_forget_barrier_fail_closed_zero_write(root_path):
        return None
    occasion, title, bday, op_tok = due
    try:
        from components.world.scripts import v05_home_craft_engine as _hc_keep
        receipt = _hc_keep.prepare_special_day_keepsake(
            root_path,
            occasion_kind=occasion,
            title_cn=title,
            declared_birthday_mmdd=bday,
            local_date=local_date,
            author_side="subject",
            operation_key=f"w56_keepsake_{op_tok}",
            now_iso=now_iso,
        )
    except Exception:
        return None
    if not isinstance(receipt, Mapping) or not receipt.get("ok") or receipt.get("idempotent_replay"):
        return None
    return {
        "ok": True,
        "status": "advanced",
        "occasion_kind": occasion,
        "title_cn": title,
        "keepsake_id": receipt.get("keepsake_id"),
        "midnight_push": False,
        "cognitive_backfill_count": 0,
        "llm_calls": 0,
    }


def _w56_run_heartbeat_closure(
    root_path: Path,
    now_iso: Optional[str],
    *,
    host_gap_report: Optional[Mapping[str, Any]],
) -> list[tuple[str, dict[str, Any]]]:
    """Run the 4 Wave 56 opt-in hooks; each returns ``None`` (zero-write) unless something is due."""
    host_gap_detected = isinstance(host_gap_report, Mapping) and (
        str(host_gap_report.get("kind") or "") == "HOST_GAP"
        or str(host_gap_report.get("gap_policy") or "") == "HOST_GAP"
    )
    out: list[tuple[str, dict[str, Any]]] = []
    for name, fn in (
        ("v04_elastic_play_maintenance", lambda: _maybe_tick_v04_elastic_play_maintenance(
            root_path, now_iso, host_gap_detected=host_gap_detected)),
        ("starter_unpacking", lambda: _maybe_settle_starter_unpacking(root_path, now_iso)),
        ("schedule_offers", lambda: _maybe_settle_schedule_offers(root_path, now_iso)),
        ("special_day_keepsakes", lambda: _maybe_tick_special_day_keepsakes(root_path, now_iso)),
    ):
        try:
            rep = fn()
        except Exception:
            rep = None
        if isinstance(rep, Mapping):
            out.append((name, dict(rep)))
    return out


def run_v03_background_clock_tick(
    root: Path,
    *,
    now_iso: Optional[str] = None,
    force_init: bool = False,
) -> dict[str, Any]:
    """Advance 0.3/v0.4 deterministic world clock & slow variables with ``llm_calls == 0``.

    When ``force_init=False`` and ``v03_clock_state.json`` is absent on disk, no new
    JSON state file is created so clean/uninitialized directories remain 100% zero-write.
    """

    try:
        from components.life.scripts.v03_clock_evaporation import (
            mutate_v03_clock_view,
            v03_clock_state_path,
        )
    except Exception:  # pragma: no cover
        from v03_clock_evaporation import (  # type: ignore[no-redef]
            mutate_v03_clock_view,
            v03_clock_state_path,
        )

    root_path = Path(root)
    clock_path = v03_clock_state_path(root_path)
    clock_exists = clock_path.exists() or clock_path.is_symlink()

    if not force_init and not clock_exists:
        # ============================= 4-Beat Heartbeat Spine =============================
        # Pre-initialised path: no clock file exists and one is never created here, so
        # Beat 1 has no clock mutation but still settles downtime/environment.
        #
        # Beat 1 -- Clock, Downtime & Environment
        host_gap_report = _maybe_tick_host_gap_sensing(root_path, now_iso)
        nb_report = _maybe_tick_v04_neighborhood(root_path, now_iso)
        nb_weather_changed = bool((nb_report or {}).get("weather_changed"))
        nb_new_weather = _extract_weather_from_nb_report(nb_report)
        world_director_report = _maybe_tick_v05_world_director(
            root_path,
            now_iso,
            weather_changed=nb_weather_changed,
            new_weather=nb_new_weather,
        )
        reality_report = _maybe_tick_v03_reality_gateway(root_path, now_iso)
        # Beat 2 -- Schedule & World Commitments
        v09_commitments_report = _maybe_tick_v09_world_commitments(
            root_path,
            now_iso,
            weather_changed=nb_weather_changed,
            new_weather=nb_new_weather,
        )
        daily_living_report = _maybe_tick_v09_daily_living(
            root_path,
            now_iso,
            weather_changed=nb_weather_changed,
            new_weather=nb_new_weather,
        )
        # Beat 3 -- Autonomy Readiness & Outreach
        rhythm_report = _maybe_tick_autonomy_rhythm(root_path, now_iso)
        outreach_report = _maybe_tick_proactive_outreach(root_path, now_iso)
        # Wave 56 heartbeat closure (opt-in only; every hook returns None on idle roots)
        w56_reports = _w56_run_heartbeat_closure(root_path, now_iso, host_gap_report=host_gap_report)
        # Beat 4 -- Slow Decay, Kitchen/Mood & Sparks
        eco_report = _maybe_tick_v03_ecology(root_path, now_iso)
        embodied_report = _maybe_tick_v03_embodied_kitchen_and_npc(root_path, now_iso)
        tension_report = _maybe_tick_emotional_tension(root_path, now_iso)
        v06_mainline_report = _maybe_tick_v06_desire_mainline(
            root_path,
            now_iso,
            host_gap_report=host_gap_report,
        )
        desire_report = _maybe_tick_everyday_desires(
            root_path,
            now_iso,
            weather_changed=nb_weather_changed,
        )
        town_report = _maybe_tick_v05_living_town(
            root_path,
            now_iso,
            weather_changed=nb_weather_changed,
        )
        spark_report = _maybe_tick_v05_inner_spark(root_path, now_iso)
        # --- W38: desire lifecycle tick + morning dream pulse (skip HOST_GAP & uninitialized roots) ---
        v05_desire_tick_report = None
        v05_dream_pulse_report = None
        spark_file_pre = root_path / "life" / "v05_inner_spark.json"
        if (
            (host_gap_report or {}).get("gap_policy") != "HOST_GAP"
            and spark_file_pre.is_file()
            and not spark_file_pre.is_symlink()
        ):
            _now_dt_pre = _parse_any_iso_utc(now_iso or _now_iso())
            if (
                desire_report is None
                and _now_dt_pre is not None
                and _is_spark_desire_tick_due_zero_write(
                    spark_file_pre,
                    _now_dt_pre,
                    weather_changed=nb_weather_changed,
                )
            ):
                try:
                    from components.life.scripts import v05_dreams_desires_foreshadow as _v05_dtick
                    v05_desire_tick_report = _v05_dtick.tick_desire_lifecycle(root_path, now_iso=now_iso)
                except Exception:
                    pass
            try:
                spark_doc_pre = _read_json(spark_file_pre)
                sw_pre = spark_doc_pre.get("sleep_wake_state") if isinstance(spark_doc_pre.get("sleep_wake_state"), Mapping) else {}
                if str(sw_pre.get("phase") or "").strip().lower() == "just_woke":
                    from components.life.scripts import v05_dreams_desires_foreshadow as _v05_dpulse
                    calm_quiet_pre = _is_calm_gate_quiet_or_cooldown_zero_write(root_path, now_iso)
                    v05_dream_pulse_report = _v05_dpulse.settle_morning_dream_pulse(
                        root_path, now_iso=now_iso, actor_side="subject", phase="just_woke",
                        calm_quiet=calm_quiet_pre,
                    )
            except Exception:
                pass
        dynamic_catalog_report = _maybe_tick_dynamic_catalog(root_path, now_iso)
        ring_unlock_report = _maybe_tick_ring_unlocks(root_path, now_iso)
        stroll_report = _maybe_tick_companionship_stroll(
            root_path,
            now_iso,
            rain_heavy=_is_heavy_rain_zero_write(root_path, weather_hint=nb_new_weather),
        )
        parcel_report = _maybe_tick_entryway_parcels(root_path, now_iso)
        consignment_report = _maybe_tick_consignment_sales(root_path, now_iso)
        adult_intimacy_report = _maybe_tick_adult_intimacy(root_path, now_iso)
        compact_report = _maybe_compact_body_transitions(root_path)
        desire_lifecycle_changed = bool(
            isinstance(v05_desire_tick_report, Mapping) and v05_desire_tick_report.get("changed")
        )
        dream_pulse_occurred = bool(
            isinstance(v05_dream_pulse_report, Mapping) and v05_dream_pulse_report.get("dream_occurred")
        )
        if (
            nb_report is None
            and town_report is None
            and spark_report is None
            and dynamic_catalog_report is None
            and ring_unlock_report is None
            and stroll_report is None
            and parcel_report is None
            and consignment_report is None
            and adult_intimacy_report is None
            and eco_report is None
            and rhythm_report is None
            and desire_report is None
            and outreach_report is None
            and v09_commitments_report is None
            and compact_report is None
            and host_gap_report is None
            and embodied_report is None
            and tension_report is None
            and daily_living_report is None
            and reality_report is None
            and world_director_report is None
            and v06_mainline_report is None
            and not desire_lifecycle_changed
            and not dream_pulse_occurred
            and not w56_reports
        ):
            return {
                "ok": True,
                "status": "skipped_uninitialized",
                "root": str(root_path),
                "llm_calls": 0,
                "model_called": False,
                "slices_ticked": [],
                "settled_slow_vars": 0,
                "evaporated_count": 0,
                "faded_missing_notes": 0,
                "unknown_actions_guessed": 0,
                "cognitive_backfill_count": 0,
            }
        ticked_only: list[str] = []
        settled_only = 0
        if nb_report is not None:
            ticked_only.append("v04_neighborhood")
            settled_only += int(nb_report.get("settled_count") or nb_report.get("changes_count") or (1 if nb_report.get("changed") else 0))
        if town_report is not None:
            ticked_only.append("v05_living_town")
            settled_only += 1
        if spark_report is not None:
            ticked_only.append("v05_inner_spark")
            settled_only += (
                (1 if spark_report.get("frost_updated") else 0)
                + (1 if spark_report.get("morning_dream_settled") else 0)
            )
        if isinstance(v05_desire_tick_report, Mapping) and v05_desire_tick_report.get("changed"):
            ticked_only.append("v05_desire_lifecycle")
            settled_only += int(
                (v05_desire_tick_report.get("faded_count") or 0)
                + (v05_desire_tick_report.get("decayed_count") or 0)
            ) or 1
        if isinstance(v05_dream_pulse_report, Mapping) and v05_dream_pulse_report.get("dream_occurred"):
            ticked_only.append("v05_morning_dream_pulse")
            settled_only += 1
        if dynamic_catalog_report is not None:
            ticked_only.append("dynamic_catalog")
            settled_only += int(
                (dynamic_catalog_report.get("registered_items_count") or 0)
                + (dynamic_catalog_report.get("registered_events_count") or 0)
            ) or 1
        if ring_unlock_report is not None:
            ticked_only.append("world_ring_unlocks")
            settled_only += len(ring_unlock_report.get("newly_unlocked") or []) or 1
        if stroll_report is not None:
            ticked_only.append("companionship_stroll")
            settled_only += 1
        if parcel_report is not None:
            ticked_only.append("entryway_parcels")
            settled_only += int(parcel_report.get("arrived_count") or 1)
        if consignment_report is not None:
            ticked_only.append("consignment_sales")
            settled_only += len(consignment_report.get("newly_sold") or []) or 1
        if adult_intimacy_report is not None:
            ticked_only.append("adult_intimacy")
            settled_only += len(adult_intimacy_report.get("actions_taken") or []) or 1
        if eco_report is not None:
            ticked_only.append("v03_ecology")
            settled_only += (
                (1 if (eco_report.get("phase_changed") or eco_report.get("neglect_strain_recorded")) else 0)
                + len(eco_report.get("withdrawn_expired_outbound") or [])
            )
        if rhythm_report is not None:
            ticked_only.append("autonomy_rhythm")
            settled_only += int(rhythm_report.get("promoted_count") or 1)
        if desire_report is not None:
            ticked_only.append("everyday_desires")
            settled_only += int(
                (desire_report.get("faded_count") or 0)
                + (desire_report.get("decayed_count") or 0)
                + (desire_report.get("emerged_count") or 0)
            ) or 1
        if outreach_report is not None:
            ticked_only.append("proactive_outreach")
            settled_only += int(outreach_report.get("enqueued_count") or 1)
        if v09_commitments_report is not None:
            ticked_only.append("v09_world_commitments")
            settled_only += int(
                (v09_commitments_report.get("advanced_count") or 0)
                + (v09_commitments_report.get("affected_count") or 0)
            ) or 1
        if compact_report is not None:
            ticked_only.append("body_transitions_compaction")
        if host_gap_report is not None:
            ticked_only.append("host_gap_sensing")
            settled_only += 1
        if embodied_report is not None:
            ticked_only.append("v03_embodied_kitchen_and_npc")
            settled_only += int(embodied_report.get("advanced_count") or 0) or 1
        if tension_report is not None:
            ticked_only.append("emotional_tension")
            settled_only += 1
        if daily_living_report is not None:
            ticked_only.append("v09_daily_living")
            settled_only += 1
        if reality_report is not None:
            ticked_only.append("v03_reality_gateway")
            settled_only += int(reality_report.get("advanced_count") or 0) or 1
        if world_director_report is not None:
            ticked_only.append("v05_world_director")
            settled_only += 1
        if v06_mainline_report is not None:
            ticked_only.append("v06_desire_mainline")
            settled_only += len(v06_mainline_report.get("synced_spark_anchors") or []) or 1
        for w56_name, w56_rep in w56_reports:
            ticked_only.append(w56_name)
            settled_only += 1
        partial_llm_calls = int((dynamic_catalog_report or {}).get("llm_calls") or 0)
        partial_out: dict[str, Any] = {
            "ok": True,
            "status": "ticked",
            "http_status": 200,
            "root": str(root_path),
            "at": now_iso or _now_iso(),
            "llm_calls": partial_llm_calls,
            "model_called": partial_llm_calls > 0,
            "slices_ticked": ticked_only,
            "settled_slow_vars": settled_only,
            "evaporated_count": 0,
            "faded_missing_notes": 0,
            "unknown_actions_guessed": 0,
            "cognitive_backfill_count": 0,
        }
        if nb_report is not None:
            partial_out["v04_neighborhood_receipt"] = nb_report
        if town_report is not None:
            partial_out["v05_living_town_receipt"] = town_report
        if spark_report is not None:
            partial_out["v05_inner_spark_receipt"] = spark_report
        if dynamic_catalog_report is not None:
            partial_out["dynamic_catalog_receipt"] = dynamic_catalog_report
        if ring_unlock_report is not None:
            partial_out["world_ring_unlocks_receipt"] = ring_unlock_report
        if stroll_report is not None:
            partial_out["companionship_stroll_receipt"] = stroll_report
        if parcel_report is not None:
            partial_out["entryway_parcels_receipt"] = parcel_report
        if consignment_report is not None:
            partial_out["consignment_sales_receipt"] = consignment_report
        if adult_intimacy_report is not None:
            partial_out["adult_intimacy_receipt"] = adult_intimacy_report
        if eco_report is not None:
            partial_out["ecology_receipt"] = eco_report
        if rhythm_report is not None:
            partial_out["autonomy_rhythm_receipt"] = rhythm_report
        if desire_report is not None:
            partial_out["everyday_desires_receipt"] = desire_report
        if outreach_report is not None:
            partial_out["proactive_outreach_receipt"] = outreach_report
        if v09_commitments_report is not None:
            partial_out["v09_world_commitments_receipt"] = v09_commitments_report
        if compact_report is not None:
            partial_out["body_transitions_compaction_receipt"] = compact_report
        if host_gap_report is not None:
            partial_out["host_gap_receipt"] = host_gap_report
        if embodied_report is not None:
            partial_out["v03_embodied_kitchen_and_npc_receipt"] = embodied_report
        if tension_report is not None:
            partial_out["emotional_tension_receipt"] = tension_report
        if daily_living_report is not None:
            partial_out["v09_daily_living_receipt"] = daily_living_report
        if reality_report is not None:
            partial_out["v03_reality_gateway_receipt"] = reality_report
        if world_director_report is not None:
            partial_out["v05_world_director_receipt"] = world_director_report
        if v06_mainline_report is not None:
            partial_out["v06_desire_mainline_receipt"] = v06_mainline_report
        for w56_name, w56_rep in w56_reports:
            partial_out[f"{w56_name}_receipt"] = w56_rep
        return partial_out

    http_status, clock_envelope = mutate_v03_clock_view(
        root_path,
        {"action": "advance_projection", "sync_v02": True},
        actor_side="subject",
        now_iso=now_iso,
    )
    if not clock_envelope.get("ok"):
        reason_code = str(clock_envelope.get("reason_code") or "CLOCK_TICK_REJECTED")
        return {
            "ok": False,
            "status": str(clock_envelope.get("status") or "rejected"),
            "http_status": int(http_status),
            "reason_code": reason_code,
            "reason": reason_code,
            "root": str(root_path),
            "llm_calls": 0,
            "model_called": False,
            "slices_ticked": [],
            "settled_slow_vars": 0,
            "evaporated_count": 0,
            "faded_missing_notes": 0,
            "unknown_actions_guessed": 0,
            "cognitive_backfill_count": 0,
        }

    clock_data = dict(clock_envelope.get("data") or {})
    action_receipt = dict(clock_data.get("action_receipt") or {})
    committed_at = str(
        action_receipt.get("to_at")
        or ((clock_data.get("clocks") or {}).get("wall_clock") or {}).get("now_iso")
        or now_iso
        or _now_iso()
    )
    slices_ticked = ["v03_clock"]
    settled_slow_vars = int(action_receipt.get("settled_slow_vars") or 0)

    # =============================== 4-Beat Heartbeat Spine ===============================
    # Beat 1 -- Clock, Downtime & Environment
    # (the clock was already advanced above by ``mutate_v03_clock_view`` -> ``committed_at``)
    host_gap_report = _maybe_tick_host_gap_sensing(root_path, committed_at)
    if host_gap_report is not None:
        slices_ticked.append("host_gap_sensing")
        settled_slow_vars += 1

    nb_report = _maybe_tick_v04_neighborhood(root_path, committed_at)
    nb_weather_changed = bool((nb_report or {}).get("weather_changed"))
    nb_new_weather = _extract_weather_from_nb_report(nb_report)
    if nb_report is not None:
        slices_ticked.append("v04_neighborhood")
        settled_slow_vars += int(
            nb_report.get("settled_count")
            or nb_report.get("changes_count")
            or (1 if nb_report.get("changed") else 0)
        )

    world_director_report = _maybe_tick_v05_world_director(
        root_path,
        committed_at,
        weather_changed=nb_weather_changed,
        new_weather=nb_new_weather,
    )
    if world_director_report is not None:
        slices_ticked.append("v05_world_director")
        settled_slow_vars += 1

    reality_report = _maybe_tick_v03_reality_gateway(root_path, committed_at)
    if reality_report is not None:
        slices_ticked.append("v03_reality_gateway")
        settled_slow_vars += int(reality_report.get("advanced_count") or 0) or 1

    # Beat 2 -- Schedule & World Commitments
    v09_commitments_report = _maybe_tick_v09_world_commitments(
        root_path,
        committed_at,
        weather_changed=nb_weather_changed,
        new_weather=nb_new_weather,
    )
    if v09_commitments_report is not None:
        slices_ticked.append("v09_world_commitments")
        settled_slow_vars += int(
            (v09_commitments_report.get("advanced_count") or 0)
            + (v09_commitments_report.get("affected_count") or 0)
        ) or 1

    daily_living_report = _maybe_tick_v09_daily_living(
        root_path,
        committed_at,
        weather_changed=nb_weather_changed,
        new_weather=nb_new_weather,
    )
    if daily_living_report is not None:
        slices_ticked.append("v09_daily_living")
        settled_slow_vars += 1

    # Beat 3 -- Autonomy Readiness & Outreach
    rhythm_report = _maybe_tick_autonomy_rhythm(root_path, committed_at)
    if rhythm_report is not None:
        slices_ticked.append("autonomy_rhythm")
        settled_slow_vars += int(rhythm_report.get("promoted_count") or 1)

    outreach_report = _maybe_tick_proactive_outreach(root_path, committed_at)
    if outreach_report is not None:
        slices_ticked.append("proactive_outreach")
        settled_slow_vars += int(outreach_report.get("enqueued_count") or 1)

    # Wave 56 heartbeat closure (opt-in only; every hook returns None on idle roots)
    w56_reports_ce = _w56_run_heartbeat_closure(root_path, committed_at, host_gap_report=host_gap_report)
    for w56_name_ce, _w56_rep_ce in w56_reports_ce:
        slices_ticked.append(w56_name_ce)
        settled_slow_vars += 1

    # Beat 4 -- Slow Decay, Kitchen/Mood & Sparks
    eco_report = _maybe_tick_v03_ecology(root_path, committed_at)
    if eco_report is not None:
        slices_ticked.append("v03_ecology")
        settled_slow_vars += (
            (1 if (eco_report.get("phase_changed") or eco_report.get("neglect_strain_recorded")) else 0)
            + len(eco_report.get("withdrawn_expired_outbound") or [])
        )

    embodied_report = _maybe_tick_v03_embodied_kitchen_and_npc(root_path, committed_at)
    if embodied_report is not None:
        slices_ticked.append("v03_embodied_kitchen_and_npc")
        settled_slow_vars += int(embodied_report.get("advanced_count") or 0) or 1

    tension_report = _maybe_tick_emotional_tension(root_path, committed_at)
    if tension_report is not None:
        slices_ticked.append("emotional_tension")
        settled_slow_vars += 1

    v06_mainline_report_ce = _maybe_tick_v06_desire_mainline(
        root_path,
        committed_at,
        host_gap_report=host_gap_report,
    )
    if v06_mainline_report_ce is not None:
        slices_ticked.append("v06_desire_mainline")
        settled_slow_vars += len(v06_mainline_report_ce.get("synced_spark_anchors") or []) or 1

    desire_report = _maybe_tick_everyday_desires(
        root_path,
        committed_at,
        weather_changed=nb_weather_changed,
    )
    if desire_report is not None:
        slices_ticked.append("everyday_desires")
        settled_slow_vars += int(
            (desire_report.get("faded_count") or 0)
            + (desire_report.get("decayed_count") or 0)
            + (desire_report.get("emerged_count") or 0)
        ) or 1

    town_report = _maybe_tick_v05_living_town(
        root_path,
        committed_at,
        weather_changed=nb_weather_changed,
    )
    if town_report is not None:
        slices_ticked.append("v05_living_town")
        settled_slow_vars += 1

    spark_report = _maybe_tick_v05_inner_spark(root_path, committed_at)
    if spark_report is not None:
        slices_ticked.append("v05_inner_spark")
        settled_slow_vars += (
            (1 if spark_report.get("frost_updated") else 0)
            + (1 if spark_report.get("morning_dream_settled") else 0)
        )

    # --- W38: desire lifecycle tick + morning dream pulse (clock-exists, skip HOST_GAP) ---
    v05_desire_tick_report_ce = None
    v05_dream_pulse_report_ce = None
    spark_file_ce = root_path / "life" / "v05_inner_spark.json"
    if (
        (host_gap_report or {}).get("gap_policy") != "HOST_GAP"
        and spark_file_ce.is_file()
        and not spark_file_ce.is_symlink()
    ):
        _now_dt_ce = _parse_any_iso_utc(committed_at)
        if (
            desire_report is None
            and _now_dt_ce is not None
            and _is_spark_desire_tick_due_zero_write(
                spark_file_ce,
                _now_dt_ce,
                weather_changed=nb_weather_changed,
            )
        ):
            try:
                from components.life.scripts import v05_dreams_desires_foreshadow as _v05_dtick_ce
                v05_desire_tick_report_ce = _v05_dtick_ce.tick_desire_lifecycle(root_path, now_iso=committed_at)
            except Exception:
                pass
        try:
            spark_doc_ce = _read_json(spark_file_ce)
            sw_ce = spark_doc_ce.get("sleep_wake_state") if isinstance(spark_doc_ce.get("sleep_wake_state"), Mapping) else {}
            if str(sw_ce.get("phase") or "").strip().lower() == "just_woke":
                from components.life.scripts import v05_dreams_desires_foreshadow as _v05_dpulse_ce
                calm_quiet_ce = _is_calm_gate_quiet_or_cooldown_zero_write(root_path, committed_at)
                v05_dream_pulse_report_ce = _v05_dpulse_ce.settle_morning_dream_pulse(
                    root_path, now_iso=committed_at, actor_side="subject", phase="just_woke",
                    calm_quiet=calm_quiet_ce,
                )
        except Exception:
            pass
    if v05_desire_tick_report_ce is not None and isinstance(v05_desire_tick_report_ce, Mapping) and v05_desire_tick_report_ce.get("changed"):
        slices_ticked.append("v05_desire_lifecycle")
        settled_slow_vars += int(
            (v05_desire_tick_report_ce.get("faded_count") or 0)
            + (v05_desire_tick_report_ce.get("decayed_count") or 0)
        ) or 1
    if v05_dream_pulse_report_ce is not None and isinstance(v05_dream_pulse_report_ce, Mapping) and v05_dream_pulse_report_ce.get("dream_occurred"):
        slices_ticked.append("v05_morning_dream_pulse")
        settled_slow_vars += 1

    dynamic_catalog_report = _maybe_tick_dynamic_catalog(root_path, committed_at)
    if dynamic_catalog_report is not None:
        slices_ticked.append("dynamic_catalog")
        settled_slow_vars += int(
            (dynamic_catalog_report.get("registered_items_count") or 0)
            + (dynamic_catalog_report.get("registered_events_count") or 0)
        ) or 1

    ring_unlock_report = _maybe_tick_ring_unlocks(root_path, committed_at)
    if ring_unlock_report is not None:
        slices_ticked.append("world_ring_unlocks")
        settled_slow_vars += len(ring_unlock_report.get("newly_unlocked") or []) or 1

    stroll_report = _maybe_tick_companionship_stroll(
        root_path,
        committed_at,
        rain_heavy=_is_heavy_rain_zero_write(root_path, weather_hint=nb_new_weather),
    )
    if stroll_report is not None:
        slices_ticked.append("companionship_stroll")
        settled_slow_vars += 1

    parcel_report = _maybe_tick_entryway_parcels(root_path, committed_at)
    if parcel_report is not None:
        slices_ticked.append("entryway_parcels")
        settled_slow_vars += int(parcel_report.get("arrived_count") or 1)

    consignment_report = _maybe_tick_consignment_sales(root_path, committed_at)
    if consignment_report is not None:
        slices_ticked.append("consignment_sales")
        settled_slow_vars += len(consignment_report.get("newly_sold") or []) or 1

    adult_intimacy_report = _maybe_tick_adult_intimacy(root_path, committed_at)
    if adult_intimacy_report is not None:
        slices_ticked.append("adult_intimacy")
        settled_slow_vars += len(adult_intimacy_report.get("actions_taken") or []) or 1

    compact_report = _maybe_compact_body_transitions(root_path)
    if compact_report is not None:
        slices_ticked.append("body_transitions_compaction")

    out_llm_calls = int((dynamic_catalog_report or {}).get("llm_calls") or 0)
    out: dict[str, Any] = {
        "ok": True,
        "status": "ticked",
        "http_status": int(http_status),
        "root": str(root_path),
        "at": committed_at,
        "revision": int(clock_data.get("revision") or 0),
        "llm_calls": out_llm_calls,
        "model_called": out_llm_calls > 0,
        "slices_ticked": slices_ticked,
        "elapsed_seconds": int(action_receipt.get("elapsed_seconds") or 0),
        "settled_slow_vars": settled_slow_vars,
        "evaporated_count": int(action_receipt.get("evaporated_count") or 0),
        "faded_missing_notes": int(action_receipt.get("faded_missing_notes") or 0),
        "ambient_date_switched": bool(action_receipt.get("ambient_date_switched", False)),
        "unknown_actions_guessed": 0,
        "cognitive_backfill_count": 0,
        "cognitive_backfill_forbidden": True,
        "pending_unknown_count": len(
            ((clock_data.get("iron_laws") or {}).get("pending_unknown_actions") or [])
        ),
        "v02_synced_slices": list(
            ((action_receipt.get("v02_sync") or {}).get("synced_slices") or [])
        ),
        "clock_receipt": action_receipt,
    }
    if nb_report is not None:
        out["v04_neighborhood_receipt"] = nb_report
    if town_report is not None:
        out["v05_living_town_receipt"] = town_report
    if spark_report is not None:
        out["v05_inner_spark_receipt"] = spark_report
    if dynamic_catalog_report is not None:
        out["dynamic_catalog_receipt"] = dynamic_catalog_report
    if ring_unlock_report is not None:
        out["world_ring_unlocks_receipt"] = ring_unlock_report
    if stroll_report is not None:
        out["companionship_stroll_receipt"] = stroll_report
    if parcel_report is not None:
        out["entryway_parcels_receipt"] = parcel_report
    if consignment_report is not None:
        out["consignment_sales_receipt"] = consignment_report
    if adult_intimacy_report is not None:
        out["adult_intimacy_receipt"] = adult_intimacy_report
    if eco_report is not None:
        out["ecology_receipt"] = eco_report
    if rhythm_report is not None:
        out["autonomy_rhythm_receipt"] = rhythm_report
    if desire_report is not None:
        out["everyday_desires_receipt"] = desire_report
    if outreach_report is not None:
        out["proactive_outreach_receipt"] = outreach_report
    if v09_commitments_report is not None:
        out["v09_world_commitments_receipt"] = v09_commitments_report
    if compact_report is not None:
        out["body_transitions_compaction_receipt"] = compact_report
    if host_gap_report is not None:
        out["host_gap_receipt"] = host_gap_report
    if embodied_report is not None:
        out["v03_embodied_kitchen_and_npc_receipt"] = embodied_report
    if tension_report is not None:
        out["emotional_tension_receipt"] = tension_report
    if daily_living_report is not None:
        out["v09_daily_living_receipt"] = daily_living_report
    if reality_report is not None:
        out["v03_reality_gateway_receipt"] = reality_report
    if world_director_report is not None:
        out["v05_world_director_receipt"] = world_director_report
    if v06_mainline_report_ce is not None:
        out["v06_desire_mainline_receipt"] = v06_mainline_report_ce
    for w56_name_ce, w56_rep_ce in w56_reports_ce:
        out[f"{w56_name_ce}_receipt"] = w56_rep_ce
    return out


def _start_v03_clock_heartbeat(
    root: Path,
    stop: threading.Event,
    interval_seconds: Optional[float] = None,
) -> Optional[threading.Thread]:
    """Start a lightweight zero-LLM background daemon thread gated on ``stop.wait(interval)``."""

    interval = _resolve_v03_clock_interval(interval_seconds)
    if interval <= 0.0 or stop.is_set():
        return None

    root_path = Path(root)

    def _loop() -> None:
        while not stop.wait(interval):
            if stop.is_set():
                break
            try:
                run_v03_background_clock_tick(root_path, force_init=False)
            except Exception:
                pass

    worker = threading.Thread(
        target=_loop,
        name="nyairo-v03-clock-heartbeat",
        daemon=True,
    )
    worker.start()
    return worker


def _watch_stop_request(root: Path, stop: threading.Event, nonce: str) -> None:
    """Stop this serve when *its own* stop request (same pid + nonce) appears."""

    path = _stop_request_path(root)
    while not stop.is_set():
        record = _read_json(path)
        if (record and str(record.get("pid")) == str(os.getpid())
                and str(record.get("nonce")) == nonce):
            stop.set()
            return
        time.sleep(0.2)


def _serve_forever(root: Path, port: int, *, room_living: bool = False,
                   world_gate: str = DEFAULT_WORLD_GATE,
                   ambient_events: bool = False,
                   v03_clock_interval: Optional[float] = None) -> int:
    """The child process: the existing ``demo.serve_instance`` plus a clean stop event."""

    from components.phone import demo

    stop = threading.Event()

    def _on_signal(_signum: int, _frame: Any) -> None:
        stop.set()

    for name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, name):
            try:
                signal.signal(getattr(signal, name), _on_signal)
            except (OSError, ValueError):
                pass

    stop_nonce = _stop_nonce()
    if os.name == "nt" and stop_nonce:
        threading.Thread(target=_watch_stop_request, args=(root, stop, stop_nonce),
                         daemon=True).start()

    def _on_ready(announcement: Mapping[str, Any]) -> None:
        _write_json(_ready_path(root), {
            "schema": SCHEMA_READY, "root": str(root), "pid": os.getpid(),
            "port": int(announcement["port"]),
            "url": announcement.get("url"), "ready_at": _now_iso(),
            "nonce": stop_nonce,
        })
        # The foreground process owns the same bounded service record as the
        # background one, so status can see it and a later stop can close it
        # out cleanly (the process itself is stopped by Ctrl-C/SIGTERM).
        _write_json(_record_path(root), {
            "schema": SCHEMA_RECORD, "pid": os.getpid(), "port": int(announcement["port"]),
            "root": str(root), "started_at": _now_iso(), "status": "RUNNING",
            "ready_at": _now_iso(), "url": announcement.get("url"),
            "model_enabled": False, "room_living": bool(room_living),
            "world_gate": str(world_gate), "world_actions": str(world_gate) != "off",
            "ambient_events": bool(ambient_events),
            "foreground": True,
            "stop_nonce": stop_nonce,
            "log": str(_log_path(root)),
        })
        sys.stdout.write("服务就绪，尚未开始自主活动。\n")
        sys.stdout.flush()

    _prev_v02_ctrl_root = os.environ.get("NYAIRO_V02_CONTROL_ROOT")
    os.environ.setdefault("NYAIRO_V02_CONTROL_ROOT", str(_default_v02_control_root(root)))

    gate = str(world_gate or DEFAULT_WORLD_GATE).strip().lower()
    if gate not in WORLD_GATES:
        gate = DEFAULT_WORLD_GATE
    heartbeat_thread: Optional[threading.Thread] = None
    try:
        heartbeat_thread = _start_v03_clock_heartbeat(
            root, stop, interval_seconds=v03_clock_interval
        )
        demo.serve_instance(root, port=int(port), stop_event=stop, on_ready=_on_ready,
                            room_living=bool(room_living),
                            ambient_events=bool(ambient_events),
                            # 日常入口按自己的 gate 对**本进程树**开启本地世界动作；显式
                            # off 会作为 off 传给子进程，不被外部环境或旧实例特征改回去。
                            world_intent_gate=gate,
                            # 用户入口允许“停止后立刻重新打开同一端口”：只放过 TIME_WAIT，
                            # 不会让第二个活着的服务抢同一端口。旧调用方默认仍是不复用。
                            reuse_address=True)
    except demo.PhoneDemoError as exc:
        sys.stdout.write(json.dumps({"ok": False, "reason_code": str(exc),
                                     "error_type": "PhoneDemoError"}, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return EXIT_REFUSED
    except Exception as exc:
        sys.stdout.write(json.dumps({"ok": False, "reason_code": "SERVE_FAILED",
                                     "error_type": type(exc).__name__,
                                     "detail": str(exc)[:300]}, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        return EXIT_REFUSED
    finally:
        stop.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=1.0)
        ready = _read_json(_ready_path(root))
        if str(ready.get("pid")) == str(os.getpid()):
            try:
                _ready_path(root).unlink()
            except OSError:
                pass
        record = _read_json(_record_path(root))
        if str(record.get("pid")) == str(os.getpid()):
            record.update({"stopped_at": _now_iso(), "status": "STOPPED"})
            try:
                _write_json(_record_path(root), record)
            except OSError:
                pass
        if _prev_v02_ctrl_root is None:
            os.environ.pop("NYAIRO_V02_CONTROL_ROOT", None)
        else:
            os.environ["NYAIRO_V02_CONTROL_ROOT"] = _prev_v02_ctrl_root
    return EXIT_OK


def _background_environment(base: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """后台 serve 子进程的启动环境；Windows 上强制 UTF-8 模式。

    父入口由调用方用 ``-X utf8`` 启动，但那个命令行开关不会传给这里拉起的
    后台子进程。英文 Windows 的默认 charmap（cp1252/GBK）会让子进程打印中文
    日志时抛 ``UnicodeEncodeError``，日志停在 ``{"ok": true}`` 之后、端口起不来。
    这里覆盖继承来的 ``PYTHONUTF8``（即便父环境设成 ``0``），只影响这一个后台
    子进程；Linux/WSL、父进程和普通系统环境保持原样。
    """
    child_env = dict(os.environ if base is None else base)
    if _IS_WINDOWS:
        # 两个都设：PYTHONUTF8 关掉 locale 回退，PYTHONIOENCODING 盖过任何从父进程
        # 继承来的旧 IO 编码（它优先于 PYTHONUTF8，实测 cp1252 会再次压回 charmap）。
        child_env["PYTHONUTF8"] = "1"
        child_env["PYTHONIOENCODING"] = "utf-8"
    return child_env


def _spawn_background(root: Path, port: int, *, room_living: bool = False,
                      world_gate: str = DEFAULT_WORLD_GATE,
                      ambient_events: bool = False,
                      v03_clock_interval: Optional[float] = None
                      ) -> tuple[Optional[subprocess.Popen], str]:
    log_path = _log_path(root)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = log_path.open("a", encoding="utf-8")
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "_serve",
               "--root", str(root), "--port", str(port),
               "--world-gate", str(world_gate)]
    if room_living:
        command.append("--room-living")
    if ambient_events:
        command.append("--ambient-events")
    if v03_clock_interval is not None:
        command.extend(["--v03-clock-interval", str(float(v03_clock_interval))])
    child_env = _background_environment()
    child_env.setdefault("NYAIRO_V02_CONTROL_ROOT", str(_default_v02_control_root(root)))
    try:
        child = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL, stdout=handle, stderr=subprocess.STDOUT,
            cwd=str(REPO_ROOT), env=child_env, start_new_session=True, close_fds=True)
    finally:
        handle.close()
    _write_json(_record_path(root), {
        "schema": SCHEMA_RECORD, "pid": child.pid, "port": int(port), "root": str(root),
        "started_at": _now_iso(), "status": "STARTING", "model_enabled": False,
        "room_living": bool(room_living), "world_gate": str(world_gate),
        "world_actions": str(world_gate) != "off",
        "ambient_events": bool(ambient_events),
        "stop_nonce": _stop_nonce(child_env),
        "log": str(log_path),
    })
    return child, str(log_path)


def _wait_ready(child: Optional[subprocess.Popen], root: Path, port: int,
                nonce: Optional[str] = None) -> bool:
    """Wait (bounded) for *this* start to become ready.

    POSIX keeps the existing short state probe.  Native Windows uses the
    identity handshake instead: the serving process must have published its own
    ready/runtime record for this root, port and per-start nonce with a live
    serve PID, *and* the bound loopback endpoint must answer one real
    lightweight HTTP request.  An open port, an empty file, a stale nonce or a
    foreign HTTP service therefore cannot pass.
    """

    expected = _stop_nonce() if nonce is None else str(nonce or "")
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if _IS_WINDOWS:
            if (child is None or child.poll() is None) and _ready_generation(
                    root, port=port, nonce=expected):
                # Identity is not enough: prove the endpoint really answers.
                probe_timeout = min(WINDOWS_READY_PROBE_SECONDS,
                                    deadline - time.monotonic())
                if probe_timeout > 0 and _http_head_ok(
                        port, READY_PROBE_PATH, timeout=probe_timeout):
                    # A handshake that only wins because the spawned child just
                    # exited is a race, not readiness.
                    if child is not None and child.poll() is not None:
                        return False
                    return True
        elif _port_answers(port, timeout=1.5):
            return True
        if child is not None and child.poll() is not None:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(0.5, remaining))
    return False


def _log_tail(path: str, lines: int = 4) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(text[-lines:])


_SUPPLY_SERVE_SOCK_RE = re.compile(r"^supply-serve-(?:.*-)?(\d+)\.sock$")


def _unix_socket_has_listener(sock_path: Path) -> bool:
    """Return True if an active listener responds to connect() on this UNIX socket."""
    if not hasattr(socket, "AF_UNIX"):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(0.2)
            probe.connect(str(sock_path))
        return True
    except OSError:
        return False


def _cleanup_stale_supply_sockets(root: Path) -> list[str]:
    """Safely unlink orphan ``supply-serve-*.sock`` files under ``<root>/run/``.

    Never unlinks a symlink, a non-socket file, the live recorded daemon's active
    ``supply_socket``, a socket whose embedded PID is still alive, or a socket with
    an active listener.
    """
    run_dir = Path(root) / "run"
    if not run_dir.is_dir() or run_dir.is_symlink():
        return []

    protected_paths: set[str] = set()
    record = _read_json(_record_path(Path(root)))
    if _pid_alive(record.get("pid")):
        inst = _read_json(Path(root) / "instance.json")
        active_sock = str(inst.get("supply_socket") or "").strip()
        if active_sock:
            try:
                protected_paths.add(str(Path(active_sock).resolve()))
            except OSError:
                protected_paths.add(active_sock)

    removed: list[str] = []
    try:
        entries = list(run_dir.iterdir())
    except OSError:
        return removed

    for entry in entries:
        match = _SUPPLY_SERVE_SOCK_RE.match(entry.name)
        if not match:
            continue
        try:
            st = entry.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISSOCK(st.st_mode):
            continue
        try:
            resolved_entry = str(entry.resolve())
        except OSError:
            resolved_entry = str(entry)
        if resolved_entry in protected_paths or str(entry) in protected_paths:
            continue
        embedded_pid = int(match.group(1))
        if embedded_pid <= 0 or _pid_alive(embedded_pid):
            continue
        if _unix_socket_has_listener(entry):
            continue
        try:
            entry.unlink()
            removed.append(entry.name)
        except OSError:
            pass
    return removed


def _windows_supply_available() -> tuple[bool, str]:
    """Whether the Life Supply owner can even be imported on this platform.

    The day service starts Supply before World/Body.  Checking the real import
    keeps a missing owner dependency as a named refusal and leaves the directory
    untouched.  With the Windows fencing/pipe port in place this precheck passes;
    if a future change breaks the owner's import it still refuses before preparing.
    """

    supply_root = REPO_ROOT / "components" / "supply"
    if str(supply_root) not in sys.path:
        sys.path.insert(0, str(supply_root))
    try:
        import lifesupply.fencing  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - any import failure is the refusal
        return False, "%s: %s" % (type(exc).__name__, exc)
    return True, ""


def cmd_start(args: argparse.Namespace) -> int:
    if os.name not in ("posix", "nt"):
        return _refuse("PLATFORM_UNSUPPORTED",
                       "这个入口在 WSL/Linux 或 Windows 原生上运行。")
    if os.name == "nt":
        available, detail = _windows_supply_available()
        if not available:
            return _refuse(
                "PLATFORM_UNSUPPORTED",
                "Life Supply owner 仍依赖 POSIX（%s）；日常服务在原生 Windows 上先停在 Supply。"
                % detail,
                text="这个入口在 WSL/Linux 上运行；Windows 原生没有 Life 需要的 POSIX 能力"
                     "（Life Supply：%s）。" % detail)
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    # One bounded stop credential per start.  Native Windows uses it instead of a
    # signal; POSIX ignores it.
    os.environ[STOP_NONCE_ENV] = secrets.token_hex(16)
    running = _record_running(root)
    if running:
        _emit(running, as_json=json_output,
              text=_start_text(root, int(running["port"]), already=True))
        return EXIT_OK

    # 一条命令就能开工：目录不存在时先按同一个入口准备实例；已存在时只做幂等的
    # Memory 检查。不是本入口创建的旧实例一律拒绝，绝不接管/迁移/替它新建 Memory。
    authority = (Path(args.memory_authority).expanduser()
                 if getattr(args, "memory_authority", None) else None)
    try:
        lived_needs = _lived_needs_from_args(args)
        prepared = _ensure_instance(
            root, authority=authority,
            world_package=getattr(args, "world_package", None),
            lived_needs=lived_needs,
            no_lived_needs=bool(getattr(args, "no_lived_needs", False)))
    except Exception as exc:
        return _refuse(_reason_of(exc), str(exc), as_json=json_output)
    if prepared.get("created"):
        sys.stdout.write(_prepare_text(prepared) + "\n\n")
        sys.stdout.flush()
    if not prepared.get("ok"):
        memory = dict(prepared.get("memory") or {})
        reason = str(prepared.get("reason") or memory.get("reason") or "MEMORY_NOT_READY")
        text = None
        if reason.startswith("NEED_NEW_ROOT"):
            text = _human(reason)
        elif not reason.startswith("INSTANCE_"):
            text = ("实例目录已经建好，但 Memory 没有启用；先按上面的原因修好，"
                    "可以换一个实例外的底账路径：start --memory-authority /绝对/路径")
        return _refuse(reason, str(prepared.get("detail") or memory.get("detail") or ""),
                       as_json=json_output, text=text)

    config = dict(prepared.get("config") or _managed_config(root))
    room_living = _resolve_run_switch(args, "room_living", config.get("room_living"))
    try:
        world_gate = _resolve_world_gate(args, config.get("world_gate"))
        v03_clock_interval = getattr(args, "v03_clock_interval", None)
        if v03_clock_interval is not None:
            _resolve_v03_clock_interval(v03_clock_interval)
    except RuntimeError as exc:
        return _refuse(_reason_of(exc), str(exc), as_json=json_output)
    ambient_events = _resolve_run_switch(args, "ambient_events", config.get("ambient_events"))

    port = int(getattr(args, "port", None) or DEFAULT_PORT)
    if _port_open(port):
        return _refuse("PORT_IN_USE",
                       "端口 %d 已经被另一个服务占用；换一个 --port，或先停掉旧服务。" % port,
                       as_json=json_output)
    # The run switches are this entry's own small preference: record them before
    # serving so a same-root restart (including foreground Ctrl-C) keeps them.
    _persist_run_switches(root, room_living=room_living, world_gate=world_gate,
                          ambient_events=ambient_events)
    _cleanup_stale_supply_sockets(root)

    if getattr(args, "foreground", False):
        sys.stdout.write("正在启动（前台；Ctrl-C 停止）…\n")
        sys.stdout.flush()
        return _serve_forever(root, port, room_living=room_living,
                              world_gate=world_gate,
                              ambient_events=ambient_events,
                              v03_clock_interval=v03_clock_interval)

    child, log_path = _spawn_background(root, port, room_living=room_living,
                                        world_gate=world_gate,
                                        ambient_events=ambient_events,
                                        v03_clock_interval=v03_clock_interval)
    if not _wait_ready(child, root, port):
        tail = _log_tail(log_path)
        record = _read_json(_record_path(root))
        reason = "SERVICE_NOT_READY"
        if tail:
            try:
                last = json.loads(tail.splitlines()[-1])
                reason = str(last.get("reason_code") or reason)
            except (ValueError, IndexError):
                pass
        # 先收掉这次没等到就绪的子进程，绝不把半启动的服务留在后台。
        if child.poll() is None:
            try:
                child.terminate()
                child.wait(timeout=20)
            except Exception:
                pass
        _write_json(_record_path(root), {**record, "status": "FAILED", "stopped_at": _now_iso()})
        return _refuse(reason, "日志：%s\n%s" % (log_path, tail), as_json=json_output,
                       extra={"log": log_path})
    record = _read_json(_record_path(root))
    record.update({"status": "RUNNING", "ready_at": _now_iso(),
                   "url": _urls(port)["手机页面"], "model_enabled": False,
                   "room_living": bool(room_living),
                   "world_gate": str(world_gate), "world_actions": str(world_gate) != "off",
                   "ambient_events": bool(ambient_events)})
    _write_json(_record_path(root), record)
    _emit(record, as_json=json_output, text=_start_text(root, port, already=False))
    return EXIT_OK


def _own_service(pid: Any, root: Path) -> bool:
    """Only signal a process whose own argv proves it is this entry serving this root."""

    try:
        raw = Path("/proc/%d/cmdline" % int(pid)).read_bytes()
    except (OSError, ValueError):
        return False
    parts = [part.decode("utf-8", "replace") for part in raw.split(b"\x00") if part]
    text = " ".join(parts)
    return "nyairo_day.py" in text and "_serve" in text and str(root) in text


def _stop_windows(root: Path, record: Mapping[str, Any], pid: int, *,
                  json_output: bool) -> int:
    """Ask this generation's serve to stop through its own nonce, never by killing a pid.

    The ready file is written by the serving process itself; a matching pid + nonce
    proves the record still names *our* live serve.  Anything else refuses instead
    of guessing (pid reuse, an old record, a foreign process).
    """

    nonce = str(record.get("stop_nonce") or "")
    ready = _read_json(_ready_path(root))
    if (not nonce or str(ready.get("pid")) != str(pid)
            or str(ready.get("nonce") or "") != nonce):
        return _refuse("STOP_REFUSED",
                       "记录里的进程不是本入口为这个目录启动的，不会去动它。",
                       as_json=json_output)
    _write_json(_stop_request_path(root), {
        "schema": "nyairo.day.stop.v1", "pid": int(pid), "nonce": nonce,
        "requested_at": _now_iso(),
    })
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline and _pid_alive(pid):
        time.sleep(0.3)
    alive = _pid_alive(pid)
    record = dict(record)
    record.update({"status": "STOP_REQUESTED" if alive else "STOPPED",
                   "stopped_at": _now_iso()})
    _write_json(_record_path(root), record)
    try:
        _stop_request_path(root).unlink()
    except OSError:
        pass
    if alive:
        return _refuse("STOP_TIMEOUT",
                       "已经发出停止请求，但进程 30 秒内还没退出；过一会儿再看 status。",
                       as_json=json_output)
    _cleanup_stale_supply_sockets(root)
    _emit(record, as_json=json_output,
          text="已停止。材料和记录都在，不会重置。\n"
               "下次继续：python3 scripts/nyairo_day.py start --root %s" % root)
    return EXIT_OK


def cmd_stop(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    record = _read_json(_record_path(root))
    pid = record.get("pid")
    if not record or not pid:
        return _refuse("NO_SERVICE_RECORD",
                       "没有本入口启动的服务记录。如果它在前台运行，请在那个窗口按 Ctrl-C。",
                       as_json=json_output)
    if not _pid_alive(pid):
        record.update({"status": "STOPPED", "stopped_at": _now_iso()})
        _write_json(_record_path(root), record)
        _cleanup_stale_supply_sockets(root)
        _emit(record, as_json=json_output,
              text="服务已经不在了。下次继续：python3 scripts/nyairo_day.py start --root %s" % root)
        return EXIT_OK
    if os.name == "nt":
        return _stop_windows(root, record, int(pid), json_output=json_output)
    if record.get("foreground") and not _own_service(pid, root):
        return _refuse("FOREGROUND_NEEDS_CTRL_C",
                       "the recorded service runs in the foreground",
                       as_json=json_output)
    if os.name != "posix" or not _own_service(pid, root):
        return _refuse("STOP_REFUSED",
                       "记录里的进程不是本入口为这个目录启动的，不会去动它。",
                       as_json=json_output)
    try:
        os.kill(int(pid), signal.SIGTERM)
    except OSError as exc:
        return _refuse("SIGNAL_FAILED", type(exc).__name__, as_json=json_output)
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline and _pid_alive(pid):
        time.sleep(0.3)
    alive = _pid_alive(pid)
    record.update({"status": "STOP_REQUESTED" if alive else "STOPPED",
                   "stopped_at": _now_iso()})
    _write_json(_record_path(root), record)
    if alive:
        return _refuse("STOP_TIMEOUT",
                       "已经发出停止信号，但进程 30 秒内还没退出；不要强行杀，过一会儿再看 status。",
                       as_json=json_output)
    _cleanup_stale_supply_sockets(root)
    _emit(record, as_json=json_output,
          text="已停止。材料和记录都在，不会重置。\n"
               "下次继续：python3 scripts/nyairo_day.py start --root %s" % root)
    return EXIT_OK


# ---------------------------------------------------------------------------------------------
# status / phone
# ---------------------------------------------------------------------------------------------


def _safe_living(root: Path, *, live: bool = False) -> dict[str, Any]:
    from components.phone import living

    return living.living_view(root, live=bool(live))


def _reading_summary(root: Path, port: Optional[int],
                     view: Mapping[str, Any]) -> dict[str, Any]:
    """Bound material title/page, from the real owner when the service is up."""

    block = dict(view.get("reading") or {})
    if block.get("title"):
        return {"bound": True, "title": block.get("title"), "page": block.get("page"),
                "pages": block.get("pages"), "source": "living_view"}
    try:
        from components.phone import service as phone_service

        instance = phone_service.load_instance(root)
    except Exception as exc:
        return {"bound": None, "reason": type(exc).__name__}
    artifact_id = str(instance.get("reading_artifact_id") or "")
    if not artifact_id:
        return {"bound": False}
    if port:
        try:
            answer = _http_json(port, "/api/phone/reading/material", timeout=10.0)
            data = dict(answer.get("data") or {})
            if answer.get("ok") and data.get("title"):
                return {"bound": True, "title": data.get("title"), "page": data.get("page"),
                        "pages": data.get("pages"), "artifact_id": artifact_id,
                        "source": "owner_live"}
            return {"bound": True, "artifact_id": artifact_id, "title": None,
                    "reason": answer.get("reason_code") or "OWNER_UNREADABLE"}
        except Exception as exc:
            return {"bound": True, "artifact_id": artifact_id, "title": None,
                    "reason": type(exc).__name__}
    return {"bound": True, "artifact_id": artifact_id, "title": None,
            "reason": "SERVICE_NOT_RUNNING"}


def _today_read(root: Path, port: Optional[int]) -> dict[str, Any]:
    if port:
        try:
            return _http_json(port, "/api/phone/today")
        except Exception:
            pass
    try:
        from components.phone import service as phone_service

        return phone_service.PhoneService(phone_service.load_instance(root)).today()
    except Exception as exc:
        return {"ok": False, "reason_code": "TODAY_READ_FAILED",
                "detail": type(exc).__name__}


def _arrangements_read(root: Path, port: Optional[int]) -> dict[str, Any]:
    if port:
        try:
            return _http_json(port, "/api/phone/today/arrangements")
        except Exception:
            pass
    try:
        from components.phone import service as phone_service

        return phone_service.PhoneService(phone_service.load_instance(root)).today_arrangements()
    except Exception as exc:
        return {"ok": False, "reason_code": "ARRANGEMENTS_READ_FAILED",
                "detail": type(exc).__name__}


def _timeline_read(root: Path, port: Optional[int]) -> dict[str, Any]:
    """She today's recorded timeline: HTTP when the service is up, otherwise a direct pure read."""

    if port:
        try:
            return _http_json(port, "/api/phone/today/timeline")
        except Exception:
            pass
    try:
        from components.phone import service as phone_service

        return phone_service.PhoneService(phone_service.load_instance(root)).day_timeline()
    except Exception as exc:
        return {"ok": False, "reason_code": "TIMELINE_READ_FAILED",
                "detail": type(exc).__name__}


def _projects_read(root: Path, port: Optional[int]) -> dict[str, Any]:
    if port:
        try:
            return _http_json(port, "/api/phone/projects")
        except Exception:
            pass
    try:
        from components.phone import service as phone_service

        return phone_service.PhoneService(phone_service.load_instance(root)).projects()
    except Exception as exc:
        return {"ok": False, "reason_code": "PROJECTS_READ_FAILED",
                "detail": type(exc).__name__}


def _persisted_budget(view: Mapping[str, Any]) -> dict[str, Any]:
    """The persisted request ledger, preferring a view that actually carries the counts."""

    window = dict((view.get("run") or {}).get("window") or {})
    candidates = [
        dict(view.get("budget") or {}),
        dict(window.get("ledger") or {}),
        dict((window.get("windows") or {}).get("ledger") or {}),
    ]
    for candidate in candidates:
        if candidate.get("utc_day_calls") is not None \
                or candidate.get("run_window_calls") is not None:
            return candidate
    return next((candidate for candidate in candidates if candidate), {})


def _ledger_lines(view: Mapping[str, Any]) -> list[str]:
    budget = _persisted_budget(view)
    if not budget:
        return []
    day_calls, day_max = budget.get("utc_day_calls"), budget.get("utc_day_max")
    run_calls, run_max = budget.get("run_window_calls"), budget.get("run_window_max")
    if day_calls is None and run_calls is None:
        return []
    run_text = ("%s/%s" % (run_calls, run_max) if run_calls is not None
                else "0/%s（这个 run 还没有窗口记录）" % run_max)
    run_id = str(budget.get("run_id") or "")
    suffix = ("；运行窗口 %s" % run_id) if run_id else ""
    return ["预算：今天 %s/%s；本窗口 %s%s（持久账本，重启不重置）"
            % (day_calls if day_calls is not None else 0, day_max, run_text, suffix)]


def _status_text(root: Path, view: Mapping[str, Any], today: Mapping[str, Any],
                 arrangements: Mapping[str, Any], projects: Mapping[str, Any],
                 running: Mapping[str, Any], reading: Optional[Mapping[str, Any]] = None) -> str:
    lines: list[str] = []
    if running:
        lines.append("服务：已启动（pid %s，端口 %s）" % (running.get("pid"), running.get("port")))
        lines.append("手机页面：%s" % _urls(int(running["port"]))["手机页面"])
    else:
        lines.append("服务：未启动。先运行 start；下面是她上次留下的真实状态。")
    lines.append("此刻：%s" % (view.get("sentence") or "读不到她的当前状态。"))

    where = dict(view.get("where") or {})
    unknowns = list(where.get("unknowns") or [])
    if where.get("status") == "READY":
        lines.append("位置：%s" % (where.get("place_name") or where.get("place_id")))
    elif unknowns and unknowns != ["NOT_REQUESTED"]:
        lines.append("位置：未知（%s）" % ",".join(unknowns))
    elif where:
        lines.append("位置：这次没有向 World 查询（start 后由手机页面实时读）")

    stop = dict(view.get("work") or {})
    if stop.get("title"):
        lines.append("作品停点：《%s》%s" % (stop.get("title"), stop.get("head_version_id") or ""))
    reading = dict(reading if reading is not None else (view.get("reading") or {}))
    if reading.get("title"):
        lines.append("阅读：《%s》 第 %s/%s 页" % (reading.get("title"), reading.get("page"),
                                              reading.get("pages")))
    elif reading.get("bound"):
        reason = str(reading.get("reason") or "UNKNOWN")
        if reason == "SERVICE_NOT_RUNNING":
            lines.append("阅读：已绑定一份材料（服务没在运行；start 后能读到标题）")
        else:
            lines.append("阅读：已绑定一份材料（owner 此刻读不到标题：%s）" % reason)
    else:
        lines.append("阅读：还没有绑定材料（用 import 给一份；给材料不等于强迫她读）")

    if today.get("ok"):
        data = dict(today.get("data") or {})
        lines.append("今天（%s）：活动 %s 件，作品版本 %s 件" % (
            data.get("day"), data.get("activity_count"), data.get("work_count")))
    else:
        lines.append("今天：读不到（%s），不把它当成什么都没做" % (
            today.get("reason_code") or today.get("reason") or "UNKNOWN"))
        calls = _persisted_budget(view).get("utc_day_calls")
        if (str(today.get("reason_code") or today.get("reason")) == "CANONICAL_STATE_ABSENT"
                and calls == 0):
            lines.append("说明：她还没有开始自主活动（活动记录尚未产生，账本 0 次模型请求）。")
    if arrangements.get("ok"):
        data = dict(arrangements.get("data") or {})
        plan = dict(data.get("plan") or {})
        obligations = dict(data.get("obligations") or {})
        lines.append("安排：自己排的 %s 条，外部义务 %s 条" % (
            plan.get("count"), obligations.get("count")))
    else:
        lines.append("安排：读不到（%s）" % (
            arrangements.get("reason_code") or arrangements.get("reason") or "UNKNOWN"))
    if projects.get("ok"):
        rows = list(projects.get("projects") or [])
        names = "、".join(str(row.get("title") or "") for row in rows[:3] if row.get("title"))
        lines.append("作品：%d 件%s" % (len(rows), ("（%s）" % names) if names else ""))
    else:
        lines.append("作品：读不到（%s）" % (
            projects.get("reason_code") or projects.get("reason") or "UNKNOWN"))

    memory = dict(view.get("memory") or {})
    if memory.get("binding_status"):
        lines.append("Memory：%s（recall_ready=%s，经历 %s 条）" % (
            memory.get("binding_status"), memory.get("recall_ready"),
            memory.get("experience_count")))
    lines.extend(_config_lines(root))
    lines.extend(_ledger_lines(view))
    next_at = (view.get("next") or {}).get("check_window_at")
    if next_at:
        lines.append("下一次自然窗口：%s" % next_at)

    model = _model_configured()
    if not model.get("configured"):
        if running:
            lines.append("模型：本终端没有读到配置；服务启动时是否读到，以 run-day 的实际结果为准。")
        else:
            lines.append("模型：未配置。start 不会花额度；要她真的行动，先按说明配置，再用 run-day。")
    return "\n".join(lines)


def _read_antipuppet_sixth_dim_zero_write(root: Path) -> tuple[Optional[dict[str, Any]], Optional[str]]:
    """Purely zero-write evaluation of the v0.5 sixth antipuppet scorecard dimension."""

    try:
        from components.phone import v02_runtime_migration_view as _mig
        sixth_dim, receipt_cn = _mig._build_sixth_dim_and_receipt_zero_write(root)
        if isinstance(sixth_dim, Mapping):
            return dict(sixth_dim), str(receipt_cn or "")
    except Exception:
        pass
    try:
        from components.life.scripts import v02_antipuppet_scorecard as _scorecard
    except Exception:  # pragma: no cover
        try:
            import v02_antipuppet_scorecard as _scorecard  # type: ignore[no-redef]
        except Exception:
            return None, None
    try:
        sixth_dim = _scorecard.evaluate_v05_antipuppet_sixth_dim()
        receipt_cn = _scorecard.format_plain_chinese_scorecard_receipt(sixth_dim)
        return dict(sixth_dim), str(receipt_cn or "")
    except Exception:
        return None, None


def cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    if not _is_instance(root):
        return _refuse("PHONE_INSTANCE_UNREADABLE", "这个目录还不是实例；先运行 init 或 start。",
                       as_json=json_output)
    running = _record_running(root)
    port = int(running["port"]) if running else None
    try:
        view = _safe_living(root, live=bool(running))
    except Exception as exc:
        return _refuse("STATUS_READ_FAILED", type(exc).__name__, as_json=json_output)
    today = _today_read(root, port)
    arrangements = _arrangements_read(root, port)
    projects = _projects_read(root, port)
    reading = _reading_summary(root, port, view)
    text = _status_text(root, view, today, arrangements, projects, running, reading)
    sixth_dim, sixth_dim_receipt = _read_antipuppet_sixth_dim_zero_write(root)
    if sixth_dim_receipt and (bool(getattr(args, "verbose", False)) or bool(sixth_dim_receipt.strip())):
        text = text + "\n" + sixth_dim_receipt
    payload = {"ok": True, "status": "RUNNING" if running else "STOPPED",
               "root": str(root), "service": running or None,
               "view": view, "today": today, "arrangements": arrangements,
               "projects": projects, "reading": reading,
               "config": _managed_config(root), "body": _body_bands(root),
               "antipuppet_sixth_dim": sixth_dim,
               "antipuppet_receipt": sixth_dim_receipt,
               "model_configured": _model_configured().get("configured"),
               "model_called": False}
    _emit(payload, as_json=json_output, text=None if json_output else text)
    return EXIT_OK


def _phone_text(root: Path, port: int, today: Mapping[str, Any],
                arrangements: Mapping[str, Any], projects: Mapping[str, Any],
                state: Optional[Mapping[str, Any]] = None,
                timeline: Optional[Mapping[str, Any]] = None) -> str:
    lines = ["AI 手机读口（都是只读，打开不会让她行动）："]
    for name, url in _urls(port).items():
        lines.append("  %s：%s" % (name, url))
    apps = dict((state or {}).get("apps") or {})
    world_app = dict(apps.get("world") or {})
    world_data = dict(world_app.get("data") or {})
    location = dict(world_data.get("location") or {})
    if world_data:
        lines.append("世界：%s（%s；%s）" % (
            location.get("name") or location.get("place_id") or "读不到位置",
            world_data.get("world_id") or "unknown world",
            world_app.get("status") or "unknown"))
    body_app = dict(apps.get("body") or {})
    body_data = dict(body_app.get("data") or {})
    needs = body_data.get("needs")
    if isinstance(needs, Mapping) and needs:
        lines.append("身体档位：%s" % "；".join("%s=%s" % (name, band)
                                              for name, band in sorted(needs.items())))
    elif body_app:
        lines.append("身体档位：%s" % ("未启用（v1）" if body_app.get("status") == "available"
                                     else "读不到（%s）" % (body_app.get("status") or "unknown")))
    if today.get("ok"):
        data = dict(today.get("data") or {})
        lines.append("今天：%s，活动 %s 件，作品版本 %s 件" % (
            data.get("day"), data.get("activity_count"), data.get("work_count")))
    else:
        reason = str(today.get("reason_code") or "UNKNOWN")
        lines.append("今天：读不到（%s）%s" % (
            reason, "。她还没有开始过一天：活动记录尚未产生，这不等于今天什么都没做"
                    if reason == "CANONICAL_STATE_ABSENT" else ""))
    if arrangements.get("ok"):
        data = dict(arrangements.get("data") or {})
        lines.append("安排：计划 %s 条，义务 %s 条" % (
            (data.get("plan") or {}).get("count"),
            (data.get("obligations") or {}).get("count")))
    else:
        reason = str(arrangements.get("reason_code") or "UNKNOWN")
        lines.append("安排：读不到（%s）%s" % (
            reason, "（还没开始过一天时也会这样）" if reason == "CANONICAL_STATE_ABSENT" else ""))
    if projects.get("ok"):
        rows = list(projects.get("projects") or [])
        names = "、".join(str(row.get("title") or "") for row in rows[:5] if row.get("title"))
        lines.append("作品：%d 件%s" % (len(rows), ("（%s）" % names) if names else ""))
    else:
        lines.append("作品：读不到（%s）" % (projects.get("reason_code") or "UNKNOWN"))
    if isinstance(timeline, Mapping):
        if timeline.get("ok"):
            data = dict(timeline.get("data") or {})
            ordering = dict(data.get("ordering") or {})
            lines.append("时间线：%s 条（%s；%s）" % (
                data.get("count"),
                "同域可比较" if ordering.get("comparable") else "多时域，按域分组",
                "只有骨架" if data.get("skeleton_only") else "含原入口引用"))
        else:
            lines.append("时间线：读不到（%s）" % (timeline.get("reason_code") or "UNKNOWN"))
    lines.extend(_config_lines(root))
    return "\n".join(lines)


def cmd_phone(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    running = _record_running(root)
    if not running:
        return _refuse("SERVICE_NOT_RUNNING",
                       "服务没在运行，读口打不开。先运行 start，再运行 phone。",
                       as_json=json_output,
                       extra={"urls": _urls(int(getattr(args, "port", None) or DEFAULT_PORT))})
    port = int(running["port"])
    today = _today_read(root, port)
    arrangements = _arrangements_read(root, port)
    projects = _projects_read(root, port)
    timeline = _timeline_read(root, port)
    try:
        state = _http_json(port, "/api/phone/state", timeout=10.0)
        # The CSRF token is for the page, not for an operator readout.
        state.pop("csrf_token", None)
    except Exception:
        state = {}
    payload = {"ok": True, "root": str(root), "port": port, "urls": _urls(port),
               "today": today, "arrangements": arrangements, "projects": projects,
               "timeline": timeline, "state": state, "config": _managed_config(root),
               "model_called": False}
    _emit(payload, as_json=json_output,
          text=None if json_output else _phone_text(root, port, today, arrangements, projects,
                                                    state, timeline))
    return EXIT_OK


# ---------------------------------------------------------------------------------------------
# one explicit material import
# ---------------------------------------------------------------------------------------------


def _import_material(root: Path, *, title: str, content: str) -> dict[str, Any]:
    """Create one artifact through the real owner, read it back, then bind it as reading."""

    import day_reading_material as drm
    from components.phone import life as phone_life
    from life_artifact_port import LifeArtifactPort, operation_key_for

    phone, nested = drm._load_instance(root)
    _directory, _instance_file, state_root = drm._nested_paths(root, nested)
    lease = phone_life.check_single_lease(state_root)
    if str(lease.get("status")) == "HELD":
        return {"ok": False, "status": "BLOCKED", "reason": "LEASE_HELD",
                "detail": "another live process holds this instance's writer lease"}

    subject = str(phone.get("subject") or nested.get("subject_id") or "")
    workspace_id = str(phone.get("workspace_id") or nested.get("workspace_id") or "")
    environment = dict(nested.get("environment") or {})
    grant_id = str(phone.get("artifact_grant_id")
                   or environment.get("NYA02_ARTIFACT_GRANT")
                   or environment.get("CHIYO_LIFE_SUPPLY_ARTIFACT_GRANT") or "")
    if not subject or not workspace_id or not grant_id:
        return {"ok": False, "status": "BLOCKED", "reason": "INSTANCE_BINDING_INCOMPLETE",
                "detail": "subject/workspace/artifact grant is missing"}

    content_sha = sha256(content.encode("utf-8")).hexdigest()
    key = operation_key_for("nyairo-day-import", "v1", title, content_sha,
                            subject, workspace_id, content_sha)
    session = None
    try:
        session = drm._open_owner(root, phone)
        port = LifeArtifactPort(session.socket_path, subject)
        outcome = port.create_artifact(workspace_id=workspace_id, title=title,
                                       content=content, grant_id=grant_id,
                                       operation_key=key)
        if not outcome.applied:
            return {"ok": False, "status": "BLOCKED", "reason": "CREATE_REFUSED",
                    "detail": "owner_status=%s" % outcome.status}
        artifact_id = str(outcome.artifact_id or "")
        if not artifact_id:
            return {"ok": False, "status": "BLOCKED", "reason": "CREATE_WITHOUT_ARTIFACT_ID",
                    "detail": "owner answered OK without an id"}
        facts = drm._read_material(port, artifact_id)
        if (str(facts.get("title") or "") != title
                or str(facts.get("content_sha256") or "") != content_sha):
            return {"ok": False, "status": "BLOCKED", "reason": "READBACK_MISMATCH",
                    "detail": "the owner's own readback does not match the imported text"}
    finally:
        if session is not None:
            session.stop()

    before = drm._bindings_view(phone, nested)
    changes = drm._binding_changes(before, artifact_id)
    written = drm._write_bindings(root, phone=phone, nested=nested,
                                  new_id=artifact_id, changes=changes)
    return {"ok": True, "status": "IMPORTED", "artifact_id": artifact_id,
            "title": facts.get("title"), "version_id": facts.get("version_id"),
            "version_number": facts.get("version_number"),
            "content_chars": facts.get("content_chars"),
            "binding_written": bool(written.get("nested_written") or written.get("phone_written")),
            "model_called": False, "request_sent": False}


def cmd_import(args: argparse.Namespace) -> int:
    if os.name != "posix":
        return _refuse("PLATFORM_UNSUPPORTED",
                       "这个入口在 WSL/Linux 上运行；Windows 原生没有 Life 需要的 POSIX 能力。")
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    if not _is_instance(root):
        return _refuse("PHONE_INSTANCE_UNREADABLE", "这个目录还不是实例；先运行 init。",
                       as_json=json_output)
    source = Path(args.file).expanduser()
    try:
        content = source.read_text(encoding="utf-8")
    except OSError as exc:
        return _refuse("MATERIAL_UNREADABLE", "%s: %s" % (source, type(exc).__name__),
                       text="读不到这份材料：%s" % source, as_json=json_output)
    if not content.strip():
        return _refuse("MATERIAL_EMPTY", "the file is empty",
                       text="这份材料是空的，换一份有内容的文本文件。", as_json=json_output)
    title = str(getattr(args, "title", None) or source.stem or "一份材料").strip()
    try:
        result = _import_material(root, title=title, content=content)
    except Exception as exc:
        return _refuse("IMPORT_FAILED", "%s: %s" % (type(exc).__name__, exc),
                       as_json=json_output)
    if not result.get("ok"):
        return _refuse(str(result.get("reason")), str(result.get("detail") or ""),
                       as_json=json_output)
    if _record_running(root):
        tail = "正在运行的服务要下次 start 后才会用上新绑定。"
    else:
        tail = "下次 start 后她会看到这份材料。"
    text = ("已导入《%s》：%s 字，owner 回读版本 %s。\n%s\n"
            "给材料不等于强迫她读；她是否读、什么时候读，仍由她自己的选择决定。"
            % (result.get("title"), result.get("content_chars"),
               result.get("version_number"), tail))
    _emit(result, as_json=json_output, text=None if json_output else text)
    return EXIT_OK


# ---------------------------------------------------------------------------------------------
# one explicit, bounded model run
# ---------------------------------------------------------------------------------------------


def cmd_run_day(args: argparse.Namespace) -> int:
    # Native Windows is a supported runtime for this one explicit, bounded segment: the same
    # ``live_day.run_segment`` chain that passed the native timeline/memory smoke runs here.
    # Every other guard stays exactly where it was (explicit --live-model, instance, both
    # bounds, provider configuration, the persisted switch/ceiling).  Only the blanket
    # POSIX-only refusal is narrowed; POSIX behaviour is unchanged.
    if os.name not in ("posix", "nt"):
        return _refuse("PLATFORM_UNSUPPORTED",
                       "这个入口在 WSL/Linux 或 Windows 原生上运行。")
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    if not getattr(args, "live_model", False):
        return _refuse("LIVE_MODEL_NOT_ENABLED",
                       "add --live-model to allow real model requests",
                       text="没有加 --live-model，所以一个模型请求都没有发。\n"
                            "想让她真的行动，加上 --live-model，并给定时长与新请求数。",
                       as_json=json_output)
    if not _is_instance(root):
        return _refuse("PHONE_INSTANCE_UNREADABLE", "这个目录还不是实例；先运行 init。",
                       as_json=json_output)
    duration = getattr(args, "duration_seconds", None)
    requests = getattr(args, "max_new_requests", None)
    if not duration or not requests:
        return _refuse("BOUND_REQUIRED",
                       "--duration-seconds and --max-new-requests are required",
                       text="run-day 必须写清楚 --duration-seconds 和 --max-new-requests；"
                            "没有边界就不会开始。",
                       as_json=json_output)

    config = _managed_config(root) if _is_managed(root) else {}
    ambient_events = _resolve_run_switch(args, "ambient_events", config.get("ambient_events"))
    try:
        world_gate = _resolve_world_gate(args, config.get("world_gate"))
    except RuntimeError as exc:
        return _refuse(_reason_of(exc), str(exc), as_json=json_output)
    if _is_managed(root) and (getattr(args, "ambient_events", None) is not None
                              or getattr(args, "world_gate", None) is not None
                              or getattr(args, "world_actions", None) is not None):
        _persist_run_switches(root,
                              room_living=bool(config.get("room_living")),
                              world_gate=world_gate,
                              ambient_events=ambient_events)

    from components.phone import live_day

    sys.stdout.write(
        "准备真实模型运行（会花模型额度）：最长 %s 秒，最多 %s 次新请求；"
        "模型没配置好就不会发出任何请求。\n"
        "这些请求从本实例自己的持久账本继续扣，不重置、不换 run；失败也不退款。\n"
        % (duration, requests))
    sys.stdout.flush()
    try:
        # 显式 gate 值总传给真实的 serve/resident 环境：默认 canonical 让日常能出门，
        # 显式 off 也必须真的覆盖，而不是只改父进程后又被实例特征改回去。
        _run_overrides = {
            "WORLD_BODY_INTENT_MUTATION_GATE": world_gate,
            "NYAIRO_V02_CONTROL_ROOT": str(_default_v02_control_root(root)),
        }
        report = live_day.run_segment(
            root, duration_seconds=int(duration), max_new_requests=int(requests),
            poll_seconds=2, act=True, start_services=live_day.SERVICE_AUTO,
            room_living=bool(config.get("room_living")),
            ambient_events=ambient_events,
            feature_overrides=_run_overrides)
    except Exception as exc:
        return _refuse("RUN_DAY_FAILED", type(exc).__name__, as_json=json_output)
    calls = report.get("model_calls")
    lines = ["这一段：%s，本段请求 %s 次。" % (report.get("status"),
                                          calls if calls is not None else 0)]
    if report.get("reason"):
        lines.append("原因：%s" % _human(str(report.get("reason")), str(report.get("detail") or "")))
    try:
        lines.extend(_ledger_lines(_safe_living(root)))
    except Exception:
        pass
    lines.append("看状态：python3 scripts/nyairo_day.py status --root %s" % root)
    _emit(report, as_json=json_output, text=None if json_output else "\n".join(lines))
    return int(report.get("exit_code") or EXIT_REFUSED)


# ---------------------------------------------------------------------------------------------
# one offline / manual deterministic 0.3 clock tick (zero LLM calls)
# ---------------------------------------------------------------------------------------------


def _clock_tick_text(report: Mapping[str, Any]) -> str:
    if report.get("status") == "skipped_uninitialized":
        return (
            "0.3 时钟状态尚未初始化（磁盘上没有 v03_clock_state.json，本次未写入任何文件，模型调用 0 次）。\n"
            "如果需要显式初始化并推进，请加上 --force-init。"
        )
    slices = ",".join(str(s) for s in (report.get("slices_ticked") or [])) or "none"
    return (
        "0.3 确定性时钟已推进至 %s（切片：%s）：结算慢变量 %s 项，自然蒸发闪念 %s 条，"
        "未决动作猜测 %s 项（模型调用 0 次）。"
        % (
            report.get("at") or "-",
            slices,
            report.get("settled_slow_vars", 0),
            report.get("evaporated_count", 0),
            report.get("unknown_actions_guessed", 0),
        )
    )


def cmd_clock_tick(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser()
    json_output = bool(getattr(args, "json", False))
    if not root.is_absolute():
        return _refuse("ROOT_NOT_ABSOLUTE", "实例目录要写绝对路径",
                       as_json=json_output, extra={"llm_calls": 0})
    if root.exists() and not root.is_dir():
        return _refuse("ROOT_NOT_A_DIRECTORY", "这个路径不是目录",
                       as_json=json_output, extra={"llm_calls": 0})
    report = run_v03_background_clock_tick(
        root,
        now_iso=getattr(args, "now", None),
        force_init=bool(getattr(args, "force_init", False)),
    )
    if not report.get("ok"):
        reason = str(report.get("reason_code") or report.get("reason") or "CLOCK_TICK_REJECTED")
        _emit(report, as_json=json_output, text=None if json_output else _human(reason))
        return EXIT_REFUSED
    _emit(report, as_json=json_output, text=None if json_output else _clock_tick_text(report))
    return EXIT_OK


# ---------------------------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------------------------


def _add_creation_options(parser: argparse.ArgumentParser) -> None:
    """Choices that are baked into a *new* instance (an existing root refuses changes)."""

    parser.add_argument("--world-package", default=None, dest="world_package",
                        help="explicit world package: a name under examples/worlds "
                             "(e.g. daily_neighborhood_v1) or a package directory")
    parser.add_argument("--lived-needs", action="store_true", dest="lived_needs",
                        help="enable the optional virtual hunger/thirst/toilet profile")
    parser.add_argument("--no-lived-needs", action="store_true", dest="no_lived_needs",
                        help="disable the default virtual hunger/thirst/toilet profile on a new instance")
    parser.add_argument("--lived-needs-hunger", type=float, default=None,
                        dest="lived_needs_hunger", help="explicit initial hunger 0..1 (default 0)")
    parser.add_argument("--lived-needs-thirst", type=float, default=None,
                        dest="lived_needs_thirst", help="explicit initial thirst 0..1 (default 0)")
    parser.add_argument("--lived-needs-toilet", type=float, default=None,
                        dest="lived_needs_toilet", help="explicit initial toilet 0..1 (default 0)")
    parser.add_argument("--starter-reading", action="store_true", dest="starter_reading",
                        help="when the package declares no reading material, give the new root "
                             "a deterministic theme+seed starter reading (explicit opt-in)")
    parser.add_argument("--opening-sentence", default=None, dest="opening_sentence",
                        help="three-input genesis opening sentence (used when --world-package is omitted)")
    parser.add_argument("--starter-object", action="append", default=None, dest="starter_objects",
                        help="starter object name (repeatable or comma-separated; up to 2)")
    parser.add_argument("--no-extended-siblings", action="store_true", dest="no_extended_siblings",
                        help="skip opt-in seeding of extended v0.5/v0.9 living sibling state files on init")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nyairo_day.py",
        description="NyAiro 日常入口：准备、启动、看状态、给材料、停止。")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="准备一个全新的实例（含 Supply/World/这个实例自己的 Memory）")
    init.add_argument("--root", required=True, help="全新的实例目录（绝对路径）")
    init.add_argument("--memory-authority", default=None, dest="memory_authority",
                      help="Memory 删除底账文件；必须在该实例目录之外（默认在同级目录）")
    init.add_argument("--run-id", default=None, dest="run_id",
                      help="可选的 run 名字；默认沿用实例自己的 run:<目录名>")
    _add_creation_options(init)
    init.add_argument("--json", action="store_true")
    init.set_defaults(handler=cmd_init)

    adopt = sub.add_parser(
        "adopt",
        help="把一个明确的离线迁移旧档绑定进一个全新的本入口实例（源与目标必须显式给出）")
    adopt.add_argument("--source", required=True,
                       help="只读的离线迁移旧档根（含 day/one-day 与 day-memory-authority）")
    adopt.add_argument("--target", required=True,
                       help="全新的实例目录（必须不存在；不会覆盖任何既有实例）")
    adopt.add_argument("--world-package", required=True, dest="world_package",
                       help="显式给出的世界包目录或包名；其 world_id 必须与旧档世界状态一致")
    adopt.add_argument("--memory-authority", default=None, dest="memory_authority",
                       help="可选的 Memory 删除底账路径；必须在目标实例目录之外（默认在同级目录）")
    adopt.add_argument("--json", action="store_true")
    adopt.set_defaults(handler=cmd_adopt)

    start = sub.add_parser("start", help="启动手机与 Supply/World 服务（默认不发模型请求）")
    start.add_argument("--root", required=True)
    start.add_argument("--port", type=int, default=DEFAULT_PORT)
    start.add_argument("--memory-authority", default=None, dest="memory_authority",
                       help="只在 start 自动准备新实例时使用；必须在该实例目录之外")
    _add_creation_options(start)
    start.add_argument("--room-living", action="store_true", dest="room_living", default=None,
                       help="显式开启房间链（实体店/交付/布置/灯）；默认沿用本实例上次选择")
    start.add_argument("--no-room-living", action="store_false", dest="room_living",
                       help="显式关闭房间链")
    start.add_argument("--ambient-events", action="store_true", dest="ambient_events",
                       default=None,
                       help="显式开启世界环境事件（同步传入 World/Phone 与后续 run-day）；默认沿用本实例上次选择")
    start.add_argument("--no-ambient-events", action="store_false", dest="ambient_events",
                       help="显式关闭世界环境事件")
    start.add_argument("--world-gate", choices=WORLD_GATES, default=None, dest="world_gate",
                       help="本地世界动作 gate（日常默认 canonical；off 显式关闭）")
    start.add_argument("--world-actions", action="store_true", dest="world_actions", default=None,
                       help="旧写法：等同于 --world-gate canonical")
    start.add_argument("--no-world-actions", action="store_false", dest="world_actions",
                       help="旧写法：等同于 --world-gate off")
    start.add_argument("--v03-clock-interval", type=float, default=None,
                       dest="v03_clock_interval",
                       help="0.3 后台确定性时钟推进间隔秒数（默认读 NYAIRO_V03_CLOCK_INTERVAL 或 60 秒；<=0 不启线程）")
    start.add_argument("--foreground", action="store_true", help="前台运行，Ctrl-C 停止")
    start.add_argument("--json", action="store_true")
    start.set_defaults(handler=cmd_start)

    status = sub.add_parser("status", help="用中文看她在做什么、今天/作品/安排/预算")
    status.add_argument("--root", required=True)
    status.add_argument("--verbose", action="store_true")
    status.add_argument("--json", action="store_true")
    status.set_defaults(handler=cmd_status)

    phone = sub.add_parser("phone", help="读出 AI 手机的 today / arrangements / 作品入口")
    phone.add_argument("--root", required=True)
    phone.add_argument("--port", type=int, default=None)
    phone.add_argument("--json", action="store_true")
    phone.set_defaults(handler=cmd_phone)

    imp = sub.add_parser("import", help="导入一份文本材料，绑定为她的阅读材料")
    imp.add_argument("--root", required=True)
    imp.add_argument("--file", required=True)
    imp.add_argument("--title", default=None)
    imp.add_argument("--json", action="store_true")
    imp.set_defaults(handler=cmd_import)

    run = sub.add_parser("run-day", help="一次明确、有界、会花模型额度的日常运行")
    run.add_argument("--root", required=True)
    run.add_argument("--live-model", action="store_true", dest="live_model",
                     help="必须显式给出，才会允许真实模型请求")
    run.add_argument("--duration-seconds", type=int, default=None, dest="duration_seconds")
    run.add_argument("--max-new-requests", type=int, default=None, dest="max_new_requests")
    run.add_argument("--ambient-events", action="store_true", dest="ambient_events",
                     default=None,
                     help="显式为本次运行开启世界环境事件；不写时沿用本实例上次 start/run-day 的选择（默认关闭）")
    run.add_argument("--no-ambient-events", action="store_false", dest="ambient_events",
                     help="显式关闭世界环境事件")
    run.add_argument("--world-gate", choices=WORLD_GATES, default=None, dest="world_gate",
                     help="本次日常运行的世界动作 gate（默认 canonical）")
    run.add_argument("--world-actions", action="store_true", dest="world_actions", default=None,
                     help="旧写法：等同于 --world-gate canonical")
    run.add_argument("--no-world-actions", action="store_false", dest="world_actions",
                     help="旧写法：等同于 --world-gate off")
    run.add_argument("--json", action="store_true")
    run.set_defaults(handler=cmd_run_day)

    stop = sub.add_parser("stop", help="停止本入口启动的服务")
    stop.add_argument("--root", required=True)
    stop.add_argument("--json", action="store_true")
    stop.set_defaults(handler=cmd_stop)

    clock_tick = sub.add_parser("clock-tick",
                                help="单步推进一次 0.3 零模型调用确定性时钟（默认只推进已有状态文件）")
    clock_tick.add_argument("--root", required=True)
    clock_tick.add_argument("--now", default=None, dest="now",
                            help="可选的带时区 ISO-8601 时间戳（默认当前 UTC 时间）")
    clock_tick.add_argument("--force-init", action="store_true", dest="force_init",
                            help="磁盘尚无 v03_clock_state.json 时显式初始化并推进")
    clock_tick.add_argument("--json", action="store_true")
    clock_tick.set_defaults(handler=cmd_clock_tick)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "_serve":
        # 内部子进程入口：不出现在用户帮助里，只由 start 自己调用。
        internal = argparse.ArgumentParser(prog="nyairo_day.py _serve")
        internal.add_argument("--root", required=True)
        internal.add_argument("--port", type=int, required=True)
        internal.add_argument("--room-living", action="store_true", dest="room_living")
        internal.add_argument("--world-gate", choices=WORLD_GATES, default=DEFAULT_WORLD_GATE,
                              dest="world_gate")
        internal.add_argument("--ambient-events", action="store_true", dest="ambient_events")
        internal.add_argument("--v03-clock-interval", type=float, default=None,
                              dest="v03_clock_interval")
        parsed = internal.parse_args(arguments[1:])
        return _serve_forever(Path(parsed.root).expanduser(), int(parsed.port),
                              room_living=bool(parsed.room_living),
                              world_gate=str(parsed.world_gate),
                              ambient_events=bool(parsed.ambient_events),
                              v03_clock_interval=parsed.v03_clock_interval)
    parser = build_parser()
    try:
        args = parser.parse_args(arguments)
    except SystemExit as exc:
        return int(exc.code or 0)
    try:
        return int(args.handler(args))
    except ModuleNotFoundError as exc:
        sys.stderr.write("缺少运行依赖：%s。按 README 建好 venv 再运行；本入口不会自动安装。\n"
                         % (exc.name or exc))
        return EXIT_REFUSED
    except Exception as exc:  # keep the real reason, but say it in one line
        sys.stderr.write("这条命令没有完成：%s: %s\n" % (type(exc).__name__, str(exc)[:240]))
        return EXIT_REFUSED


if __name__ == "__main__":
    sys.exit(main())

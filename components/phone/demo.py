#!/usr/bin/env python3
"""v0.4 手机 demo：显式一次真实 World + 真实 Supply + 一次真实 genesis。

两条命令（都只做自己声明的事）：

* ``prepare_demo(root, ...)`` —— 在**新根**里创建一次真实实例：真实 Life Supply owner 走它
  自己的命令建 workspace/artifact/私人事项文档，真 worldgen + 真 world home，真经济 genesis
  （10000 JPY 一次性 move-in grant），真世界声明（``consumable_catalog``）。已存在就拒绝，
  绝不覆盖、绝不重置、绝不每天补发。
* ``serve_instance(root, ...)`` —— 起自己的两个子进程（Supply owner、WorldBodyService 且
  显式 ``CHIYO_WORLD_LOCAL_OWNER_PHONE=chiyo``），再绑定 loopback HTTP。退出只停**自己的**
  pid；socket/数据/日志都留在根里。

物理文件从不删除（不做 ``rmtree``/``unlink`` 清理）；临时写盘用 ``.tmp`` + ``os.replace``。
"""
from __future__ import annotations

import calendar
import json
import math
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from . import service as phone_service

REPO_ROOT = phone_service.REPO_ROOT
CLI_SCRIPT = REPO_ROOT / "scripts" / "phone.py"

# The World/Body owner endpoint is a named pipe on native Windows; the same module
# projects the local-owner identity used by the binding documents.
_WORLD_SERVICE = REPO_ROOT / "components" / "world" / "service"
if str(_WORLD_SERVICE) not in sys.path:
    sys.path.insert(0, str(_WORLD_SERVICE))
import win_owner_pipe  # noqa: E402

# Native-Windows process evidence (argv / owner SID / creation time / handle-bound stop).
# POSIX keeps proving ownership with ``/proc``; this module is only exercised on Windows.
from . import win_process  # noqa: E402

SUBJECT = "chiyo"
DEFAULT_SEED = 929711
DEFAULT_THEME = "coastal_town"
DEFAULT_READING_TITLE = "她自己的阅读材料"
DEFAULT_READING_CONTENT = (
    "第一页：桌上摊着一本簿子，字是她自己写的。\n%%PAGE%%\n"
    "第二页：窗外有风，纸角翻了一下。\n%%PAGE%%\n"
    "第三页：天色渐暗，灯还没开。\n"
)
PRIVATE_ITEMS_TITLE = "她的私人日常事项"
WORK_TITLE = "她自己的日常记录"

SUPPLY_DATA_RELATIVE = ("supply", "data")
ONE_DAY_DIRNAME = "one-day"

CHILD_READY_TIMEOUT = 60.0
CHILD_STOP_TIMEOUT = 15.0

#: The ``--with-world`` demonstration generates real interiors for these places (the ones the
#: coastal-town package actually ships).  Missing names are skipped, never invented.
DEFAULT_WORLD_LOCATIONS = ("home", "cafe")
#: The demo's own World/Body owner tick.  Arrivals and recovery advance only in a tick, so the
#: demo asks its child for a short interval; the *simulated* walk time is never shortened
#: (indoor moves stay the world's real ``AREA_MOVE_SECONDS``).
DEFAULT_WORLD_TICK_SECONDS = 5.0

#: ``--with-room-living``: the one explicit switch a ``serve`` invocation can give.  It flips
#: exactly these two owner flags on *both* sides of the process boundary (the phone facade and
#: the World/Body child it starts) so the physical store and the room light agree.  Prices,
#: opening hours, timezone and the 7200s / instant delivery mode are the owner's own values and
#: are not touched here.
ROOM_LIVING_FEATURES: dict[str, str] = {
    "CHIYO_WORLD_DAILY_RHYTHM_ENABLED": "1",
    "CHIYO_WORLD_ROOM_ENVIRONMENT_ENABLED": "1",
}

#: ``--ambient-events``: explicit run-time switch so World, Phone and Life read the same
#: ambient event projection for this run without editing ``instance.json`` or global defaults.
AMBIENT_EVENTS_FEATURES: dict[str, str] = {
    "CHIYO_WORLD_AMBIENT_EVENTS_ENABLED": "1",
}

#: Optional virtual lived-needs relief declared through the *existing* instance
#: capability document (``state/world_object_capabilities.json``).  The package
#: format has no consumable/facility schema, so this is the formal instance
#: config path the Body owner already reads -- not a demo-only runtime patch.
LIVED_NEEDS_CONSUMABLES: dict[str, dict[str, Any]] = {
    "water_bottle_home": {
        "consumable": True, "free_to_consume": True,
        "lived_need_effects": {"thirst": 0.8},
        "label": "家里的水瓶",
    },
    "rice_ball_home": {
        "consumable": True, "free_to_consume": True,
        "lived_need_effects": {"hunger": 0.65},
        "label": "家里的饭团",
    },
}
LIVED_NEEDS_FACILITIES: dict[str, dict[str, Any]] = {
    "home_toilet": {
        "facility_kind": "toilet", "location_id": "home",
        "lived_need_effects": {"toilet": 0.9},
        "label": "家里的洗手间",
    },
}
LIVED_NEEDS_HOME_AREA = "bedroom"

#: Gate values the World owner accepts for explicit local tool actions.
WORLD_INTENT_GATES = ("off", "shadow", "canonical")


def effective_features(instance: Mapping[str, Any], *, room_living: bool = False,
                       ambient_events: bool = False) -> dict[str, str]:
    """The switches one ``serve`` runs with: the instance's recorded ``features`` + override.

    ``serve`` must not persist this: an old root keeps whatever it recorded, and the override
    lives only in this process and in the environment of the child it starts.
    """

    features = {str(k): str(v) for k, v in (instance.get("features") or {}).items()}
    if room_living:
        features.update(ROOM_LIVING_FEATURES)
    if ambient_events:
        features.update(AMBIENT_EVENTS_FEATURES)
    return features


def _serve_feature_overrides(*, room_living: bool = False,
                             ambient_events: bool = False) -> Optional[dict[str, str]]:
    overrides: dict[str, str] = {}
    if room_living:
        overrides.update(ROOM_LIVING_FEATURES)
    if ambient_events:
        overrides.update(AMBIENT_EVENTS_FEATURES)
    return overrides or None


class PhoneDemoError(RuntimeError):
    """The demo command refused.  Nothing is faked and nothing is overwritten."""


_SAFE_REASON_TOKEN = re.compile(r"[A-Z][A-Z0-9_]{1,48}")


def safe_reason_codes(detail: Any, *, limit: int = 4) -> list[str]:
    """Only the uppercase reason tokens of a message.

    A startup message may contain a home path, a socket path or a command line.  None of that
    belongs in the entry point's JSON output, so every caller that prints a failure passes the
    exception through here first.  Order is preserved and duplicates are dropped.
    """

    found: list[str] = []
    for token in _SAFE_REASON_TOKEN.findall(str(detail or "")):
        if token not in found:
            found.append(token)
        if len(found) >= limit:
            break
    return found


def _log_reason(log_path: Path, child_name: str) -> list[str]:
    """The child's own last startup reason, as tokens only (never its command line)."""

    try:
        text = Path(log_path).read_bytes()[-8192:].decode("utf-8", "replace")
    except OSError:
        return []
    marker = "=== %s start" % child_name
    start = text.rfind(marker)
    if start >= 0:
        text = text[start:]
    return safe_reason_codes(text, limit=4)


# ---------------------------------------------------------------------------------------------
# child processes (serve owns only what it started)
# ---------------------------------------------------------------------------------------------


def _set_parent_death_signal() -> None:
    """``prctl(PR_SET_PDEATHSIG, SIGTERM)`` in the child, before it execs.  Best effort."""

    try:
        import ctypes

        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(1, int(signal.SIGTERM))  # PR_SET_PDEATHSIG
    except Exception:  # pragma: no cover - platform without prctl
        pass


class ChildService:
    """One real child process with its own log file.  Only its own pid is ever stopped."""

    def __init__(self, name: str, command: list[str], log_path: Path,
                 environment: Mapping[str, str]) -> None:
        self.name = name
        self.command = list(command)
        self.log_path = Path(log_path)
        self.environment = {str(k): str(v) for k, v in environment.items()}
        self.process: Optional[subprocess.Popen] = None
        self.log_handle = None
        self.socket_path: Optional[Path] = None

    def start(self) -> "ChildService":
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_handle = self.log_path.open("a", encoding="utf-8")
        self.log_handle.write("\n=== %s start %s ===\n" % (self.name, time.strftime("%FT%TZ", time.gmtime())))
        self.log_handle.write("$ %s\n" % " ".join(self.command))
        self.log_handle.flush()
        self.process = subprocess.Popen(
            self.command,
            stdout=self.log_handle,
            stderr=subprocess.STDOUT,
            env=self.environment,
            cwd=str(REPO_ROOT),
            start_new_session=True,
            # A killed serve must not leave its owners holding the World authority / Supply
            # fence forever.  Linux delivers this signal to the child when this process dies.
            preexec_fn=_set_parent_death_signal if sys.platform.startswith("linux") else None,
        )
        return self

    @property
    def pid(self) -> Optional[int]:
        return None if self.process is None else self.process.pid

    def exited_code(self) -> Optional[int]:
        return None if self.process is None else self.process.poll()

    def wait_ready(self, socket_path: Path | str, *, timeout: float = CHILD_READY_TIMEOUT,
                   probe: str = "supply") -> bool:
        """Wait for readiness, but stop waiting the moment this child has exited.

        The owners refuse *fast* when another live writer holds their authority (``FenceHeld``
        / ``DUPLICATE_AUTHORITY``).  Waiting the whole ready timeout after that hides the reason
        and makes every failed restart look like a one-minute timeout.
        """

        check = phone_service.supply_ready if probe == "supply" else phone_service.gateway_ready
        deadline = time.monotonic() + float(timeout)
        while time.monotonic() < deadline:
            if check(socket_path):
                return True
            exit_code = self.exited_code()
            if exit_code is not None:
                reasons = _log_reason(self.log_path, self.name)
                raise PhoneDemoError("CHILD_EXITED:%s:%s:%s"
                                     % (self.name, exit_code,
                                        ",".join(reasons) or "NO_REASON_LOGGED"))
            time.sleep(0.05)
        return False

    def stop(self, timeout: float = CHILD_STOP_TIMEOUT) -> dict[str, Any]:
        """SIGTERM the pid we started, then bounded wait, then SIGKILL.  Never touches sockets."""

        report: dict[str, Any] = {"name": self.name, "pid": self.pid}
        process = self.process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
            deadline = time.monotonic() + float(timeout)
            while time.monotonic() < deadline and process.poll() is None:
                time.sleep(0.05)
            if process.poll() is None:
                try:
                    process.kill()
                except OSError:
                    pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        report["exit_code"] = None if process is None else process.poll()
        if self.log_handle is not None:
            try:
                self.log_handle.write("=== %s stop exit=%s ===\n"
                                      % (self.name, report["exit_code"]))
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        return report


def _child_environment(extra: Mapping[str, str]) -> dict[str, str]:
    environment = dict(os.environ)
    environment.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    environment.setdefault("PYTHONUNBUFFERED", "1")
    environment.update({str(k): str(v) for k, v in extra.items()})
    return environment


def supply_socket_for(root: Path, generation: str) -> Path:
    """One socket path per serve generation.

    A restart must not need to remove (or steal) the previous run's socket: a new generation gets
    a brand-new name under the same data root, and the old socket file stays exactly where it is.
    """

    if not generation or not re.match(r"^[A-Za-z0-9._-]{1,64}$", generation):
        raise PhoneDemoError("SUPPLY_GENERATION_INVALID")
    return root / "run" / ("supply-%s.sock" % generation)


def _supply_child(root: Path, *, writer_instance: str, generation: str) -> ChildService:
    socket_path = supply_socket_for(root, generation)
    data_root = root.joinpath(*SUPPLY_DATA_RELATIVE)
    uid = str(win_owner_pipe.local_owner_uid())
    environment = _child_environment({
        "LIFE_SUPPLY_SOCKET": str(socket_path),
        "LIFE_SUPPLY_DATA_ROOT": str(data_root),
        "LIFE_SUPPLY_OPERATOR_UIDS": uid,
        "LIFE_SUPPLY_SERVICE_UIDS": uid,
        # The owner's own switches.  A demo is a single-user local sandbox, so the
        # dedicated-non-root UID requirement is explicitly declared off here; a multi-user
        # deployment must keep it ON (and then run with dedicated UIDs).
        "LIFE_SUPPLY_REQUIRE_NON_ROOT": "OFF",
        "LIFE_SUPPLY_SWITCH_WORKSPACE_PROVISION": "ON",
        "LIFE_SUPPLY_SWITCH_ARTIFACT_EXTERNAL_ACTION": "ON",
        "LIFE_SUPPLY_WRITER_INSTANCE": writer_instance,
    })
    child = ChildService(
        "supply",
        [sys.executable, str(CLI_SCRIPT), "owner-supply",
         "--data-root", str(data_root), "--socket", str(socket_path),
         "--writer-instance", writer_instance],
        root / "logs" / "supply.log",
        environment,
    )
    child.socket_path = socket_path
    return child


def retire_socket(path: Path, generation: str) -> Optional[Path]:
    """Retire one pre-existing socket by *renaming* it; never delete, never steal a live one.

    This is the narrow retention hook P owns: a previous generation's ``gateway.sock`` /
    ``control.sock`` is moved aside to a unique retained name before the World service binds, so
    neither P nor W needs to unlink anything.  Anything that is not a socket refuses the start.
    """

    if not path.exists() and not path.is_symlink():
        return None
    try:
        info = path.lstat()
    except OSError as exc:
        raise PhoneDemoError("SOCKET_RETIRE_UNREADABLE:%s" % path.name) from exc
    if not stat.S_ISSOCK(info.st_mode):
        # Never rename or delete a non-socket: a wrong path is a hard refusal.
        raise PhoneDemoError("REFUSING_TO_REPLACE_NON_SOCKET:%s" % path.name)
    target = path.with_name("%s.retired-%s" % (path.name, generation))
    counter = 1
    while target.exists() or target.is_symlink():
        target = path.with_name("%s.retired-%s-%d" % (path.name, generation, counter))
        counter += 1
    os.rename(path, target)
    return target


def _proc_argv(pid: Any) -> list[str]:
    if win_process.IS_WINDOWS:
        return win_process.process_command_line(pid) or []
    try:
        raw = Path("/proc/%d/cmdline" % int(pid)).read_bytes()
    except (OSError, TypeError, ValueError):
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def _proc_uid(pid: Any) -> Optional[int]:
    if win_process.IS_WINDOWS:
        return win_process.process_owner_uid(pid)
    try:
        return int(Path("/proc/%d" % int(pid)).stat().st_uid)
    except (OSError, TypeError, ValueError):
        return None


def _pid_alive(pid: Any) -> bool:
    try:
        value = int(pid)
    except (TypeError, ValueError):
        return False
    if value <= 0:
        return False
    if win_owner_pipe.IS_WINDOWS:
        # ``os.kill(pid, 0)`` would terminate the process on Windows.
        return win_owner_pipe.process_alive(value)
    try:
        # A zombie still answers ``kill(pid, 0)`` but holds no lock and can do no work.
        # ``/proc/<pid>/stat`` says so explicitly; the fallback below is for non-Linux.
        state = Path("/proc/%d/stat" % value).read_text().rsplit(")", 1)[1].split()[0]
        return state != "Z"
    except (OSError, IndexError):
        pass
    try:
        os.kill(value, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _argv_option(argv: list[str], option: str, value: str,
                 *, normalize_path: bool = False) -> bool:
    if not value:
        return False
    def _same(item: str) -> bool:
        if item == value:
            return True
        if not normalize_path:
            return False
        try:
            return (os.path.normcase(os.path.abspath(item))
                    == os.path.normcase(os.path.abspath(value)))
        except (OSError, ValueError):
            return False
    return any(argv[index] == option and _same(argv[index + 1])
               for index in range(len(argv) - 1))


_SERVE_SCRIPTS = ("usable_day.py", "nyairo_day.py", "phone.py")


def _argv_is_our_serve(argv: list[str], root: Path) -> bool:
    """Whether *argv* is one of the real serve entrypoints for *root*.

    Recognises ``usable_day.py serve``, ``nyairo_day.py _serve`` and ``phone.py serve``.  On
    Windows the recorded root and the ``--root``/``--instance`` argument are compared as
    normalised absolute paths, since the marker and the child's own serialisation can differ in
    case / separators.
    """

    if not argv:
        return False
    is_serve = (("serve" in argv) or ("_serve" in argv)) and any(
        str(part).endswith(_SERVE_SCRIPTS) for part in argv)
    if not is_serve:
        return False
    text_root = str(root)
    normalize = win_process.IS_WINDOWS
    return (_argv_option(argv, "--root", text_root, normalize_path=normalize)
            or _argv_option(argv, "--instance", text_root, normalize_path=normalize))


def _pid_is_our_serve(pid: Any, root: Path) -> bool:
    """Whether *pid* is a live serve entry for *root* (a marker's ``pid`` that is still up)."""

    return _argv_is_our_serve(_proc_argv(pid), root)


def _parse_started_at(value: Any) -> Optional[float]:
    """``phone.serve.json`` ``started_at`` -> unix seconds, or ``None`` if unusable."""

    try:
        return float(calendar.timegm(time.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ")))
    except (TypeError, ValueError, OverflowError):
        return None


def _created_no_later_than_marker(created_at: Optional[float],
                                  started_at_second: Optional[float]) -> bool:
    """Whether ``created_at`` is consistent with a child created *before* this marker.

    ``phone.serve.json`` stores ``started_at`` truncated to the whole second and is written
    only *after* both owners are ready, so a legitimate child was created strictly before the
    write and its creation time floors to at most the marker's second:
    ``floor(created_at) <= started_at_second``.  Comparing at that same whole-second precision
    has no false negatives and excludes a pid reused in any *later* second (a newer
    same-root/role instance) -- with no arbitrary padding.
    """

    if created_at is None or started_at_second is None:
        return False
    return math.floor(float(created_at)) <= int(started_at_second)


def _reclaim_windows_child(name: str, pid: Any, kind: str, option: str, value: str,
                           *, started_at: Optional[float]) -> Optional[dict[str, Any]]:
    """Prove custody of one recorded Windows child, then stop it through the *same* handle.

    Custody is: exact role token in its argv, the exact normalised socket / world-home path,
    the same user SID, and a creation time no later than the generation marker's second -- the
    last is the pid-reuse guard (a pid reused in a later second fails it).  A child that is
    still *alive* but cannot be read/opened is refused by name, never treated as gone; only an
    OS-confirmed exited pid is skipped.
    """

    status, evidence = win_process.probe_process(pid)
    if status == win_process.PROBE_GONE:
        # The OS says no live process owns this pid: nothing left to reclaim.
        return None
    if status != win_process.PROBE_ALIVE or evidence is None:
        # A process may own this pid but could not be opened/verified (access denied, another
        # user, a protected process).  That is *unknown*, not gone: refuse, and leave it running.
        raise PhoneDemoError("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED:%s" % name)
    try:
        argv = evidence.command_line
        verified = (
            argv is not None
            and kind in argv
            and _argv_option(argv, option, value, normalize_path=True)
            and bool(evidence.owner_sid)
            and evidence.owner_sid == win_owner_pipe.current_user_sid_string()
            and _created_no_later_than_marker(evidence.created_at, started_at)
        )
        if not verified:
            raise PhoneDemoError("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED:%s" % name)
        if not evidence.terminate_and_wait(CHILD_STOP_TIMEOUT):
            # Never escalate or re-resolve by pid for a process this generation did not start.
            raise PhoneDemoError("PREVIOUS_CHILD_STILL_ALIVE:%s" % name)
    finally:
        evidence.close()
    return {"child": name, "pid": int(pid),
            "how": "TERMINATE_VERIFIED_PREVIOUS_SERVE_GENERATION"}


def _windows_previous_serve_state(pid: Any, root: Path) -> str:
    """Classify the marker's recorded serve pid: ``running`` / ``gone`` / ``unverified`` / ``other``.

    A live previous serve must stop the restart; a serve whose pid is alive but *unreadable* is
    unknown and must also stop it (an unknown live serve is never a safe reclaim precondition).
    Only an OS-confirmed exit (``gone``) or a readable, different process (``other``, a reused
    pid) lets the restart proceed to reclaim the recorded children.
    """

    status, evidence = win_process.probe_process(
        pid, access=win_process.PROCESS_QUERY_LIMITED_INFORMATION)
    if status == win_process.PROBE_GONE:
        return "gone"
    if status != win_process.PROBE_ALIVE or evidence is None:
        return "unverified"
    try:
        argv = evidence.command_line
    finally:
        evidence.close()
    if argv is None:
        # Alive, but its command line could not be read: cannot rule out that it is our serve.
        return "unverified"
    return "running" if _argv_is_our_serve(argv, root) else "other"


def _reclaim_previous_generation(root: Path, instance: Mapping[str, Any]
                                 ) -> list[dict[str, Any]]:
    """Stop only the *recorded* children of a previous serve of this same root.

    A serve that is killed hard (not via its own ``finally``) leaves its two owners holding
    kernel locks: the Supply ``Governance`` writer fence and the World body authority lease.
    A new serve then cannot start until those exact processes are gone.

    Custody is proven before any signal: the marker was written by this entry, the recorded
    serve pid must be dead, the child pid must be alive, owned by this uid, and its *own*
    command line must name this instance's socket / world home.  Anything less is a refusal --
    never a guess, never a kill.
    """

    marker_path = root / "run" / "phone.serve.json"
    try:
        record = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(record, Mapping) or str(record.get("instance") or "") != str(root):
        return []
    previous_pid = record.get("pid")
    if win_process.IS_WINDOWS:
        # An unknown-but-live previous serve is not a safe reclaim precondition: a serve we can
        # read and that is *our* serve, or one we could not read at all, both stop the restart.
        state = _windows_previous_serve_state(previous_pid, root)
        if state == "running":
            raise PhoneDemoError("PREVIOUS_SERVE_STILL_RUNNING")
        if state == "unverified":
            raise PhoneDemoError("PREVIOUS_SERVE_UNVERIFIED")
    elif _pid_alive(previous_pid) and _pid_is_our_serve(previous_pid, root):
        raise PhoneDemoError("PREVIOUS_SERVE_STILL_RUNNING")

    expected = {
        "supply": ("owner-supply", "--socket", str(record.get("supply_socket") or "")),
        "world": ("owner-world", "--world-home", str(instance.get("world_home") or "")),
    }
    children = record.get("children")
    children = children if isinstance(children, Mapping) else {}
    if win_process.IS_WINDOWS:
        # The marker's ``started_at`` is the only pid-reuse bound an already-produced record
        # carries; without it a still-alive child is refused explicitly (bounded, no signal).
        started_at = _parse_started_at(record.get("started_at"))
        reclaimed_windows: list[dict[str, Any]] = []
        for name in ("supply", "world"):
            kind, option, value = expected[name]
            row = _reclaim_windows_child(name, children.get(name), kind, option, value,
                                         started_at=started_at)
            if row is not None:
                reclaimed_windows.append(row)
        return reclaimed_windows
    reclaimed: list[dict[str, Any]] = []
    for name in ("supply", "world"):
        pid = children.get(name)
        if not _pid_alive(pid):
            continue
        kind, option, value = expected[name]
        argv = _proc_argv(pid)
        verified = (kind in argv and _argv_option(argv, option, value)
                    and _proc_uid(pid) == os.geteuid())
        if not verified:
            raise PhoneDemoError("PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED:%s" % name)
        try:
            os.kill(int(pid), signal.SIGTERM)
        except OSError as exc:
            raise PhoneDemoError("PREVIOUS_CHILD_STOP_FAILED:%s" % name) from exc
        deadline = time.monotonic() + CHILD_STOP_TIMEOUT
        while time.monotonic() < deadline and _pid_alive(pid):
            time.sleep(0.05)
        if _pid_alive(pid):
            # Never escalate to SIGKILL for a process this generation did not start.
            raise PhoneDemoError("PREVIOUS_CHILD_STILL_ALIVE:%s" % name)
        reclaimed.append({"child": name, "pid": int(pid),
                          "how": "SIGTERM_VERIFIED_PREVIOUS_SERVE_GENERATION"})
    return reclaimed


def _world_child(root: Path, instance: Mapping[str, Any], *,
                 tick_seconds: float = DEFAULT_WORLD_TICK_SECONDS,
                 room_living: bool = False,
                 ambient_events: bool = False,
                 world_intent_gate: Optional[str] = None,
                 business_clock: Optional[Path | str] = None,
                 clock_domain: Optional[str] = None,
                 clock_run_id: Optional[str] = None) -> ChildService:
    world_home = Path(str(instance["world_home"]))
    package = str(instance.get("world_package") or "")
    # The child reads the *same* effective switches the phone facade reads (instance ``features``
    # plus the serve-time override).  Without that, an old root's recorded
    # ``CHIYO_WORLD_DAILY_RHYTHM_ENABLED=0`` would be honoured by the phone while this hardcoded
    # "0" told the child the opposite -- the physical store could never be enabled consistently.
    features = effective_features(instance, room_living=room_living,
                                  ambient_events=ambient_events)
    extra = {
        "CHIYO_WORLD_HOME": str(world_home),
        "HERMES_HOME": str(world_home),
        "CHIYO_WORLD_PACKAGE": package,
        "CHIYO_WORLD_ID": str(instance.get("world_id") or ""),
        "CHIYO_WORLD_RUNTIME": str(REPO_ROOT / "components" / "world"),
        "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "1",
        "CHIYO_WORLD_PROPERTY_ECONOMY_ENABLED": "1",
        "CHIYO_WORLD_DAILY_RHYTHM_ENABLED": features.get("CHIYO_WORLD_DAILY_RHYTHM_ENABLED", "0"),
        "CHIYO_WORLD_TRAVEL_TIME_ENABLED": "1",
        # The explicit, server-side local-owner (phone) binding.  Nothing a client sends can
        # substitute for this: the World/Body service reads it from its own environment.
        "CHIYO_WORLD_LOCAL_OWNER_PHONE": str(instance.get("subject") or SUBJECT),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    room_flag = features.get("CHIYO_WORLD_ROOM_ENVIRONMENT_ENABLED")
    if room_flag is not None:
        # Only a declared switch is passed explicitly: an undeclared one keeps inheriting the
        # operator's environment exactly as before (old default unchanged).
        extra["CHIYO_WORLD_ROOM_ENVIRONMENT_ENABLED"] = room_flag
    ambient_flag = features.get("CHIYO_WORLD_AMBIENT_EVENTS_ENABLED")
    if ambient_flag is not None:
        extra["CHIYO_WORLD_AMBIENT_EVENTS_ENABLED"] = ambient_flag
    if world_intent_gate is not None:
        gate = str(world_intent_gate).strip().lower()
        if gate not in WORLD_INTENT_GATES:
            raise PhoneDemoError("WORLD_INTENT_GATE_INVALID")
        # Explicit local tool actions for *this* process tree only; the operator's
        # environment is never edited and the default gate stays off.
        extra["WORLD_BODY_INTENT_MUTATION_GATE"] = gate
    environment = _child_environment(extra)
    command = [sys.executable, str(CLI_SCRIPT), "owner-world",
               "--world-home", str(world_home), "--package", package,
               "--tick-seconds", ("%g" % float(tick_seconds))]
    if str(business_clock or "").strip():
        # 显式压缩演示模式：World/Body 的旅程/恢复/暴露读同一个业务域；真实安全时间
        # （lease、receipt、权限）仍由那个进程自己读系统墙钟。
        command += ["--business-clock", str(business_clock),
                    "--clock-domain", str(clock_domain or ""),
                    "--clock-run-id", str(clock_run_id or "")]
    child = ChildService("world", command, root / "logs" / "world.log", environment)
    child.socket_path = world_home / "run" / "gateway.sock"
    child.tick_seconds = float(tick_seconds)
    return child


def owner_children(root: Path | str, *, generation: str, writer_instance: str,
                   tick_seconds: float = DEFAULT_WORLD_TICK_SECONDS,
                   room_living: bool = False,
                   ambient_events: bool = False,
                   world_intent_gate: Optional[str] = None,
                   business_clock: Optional[Path | str] = None,
                   clock_domain: Optional[str] = None,
                   clock_run_id: Optional[str] = None) -> dict[str, ChildService]:
    """This root's own Supply + World children, **without** binding loopback HTTP.

    ``serve_instance`` is the operator's entry and always binds a server; the explicit
    compressed-day mode only needs the two local owners (same construction, same logs,
    same custody rules).  Callers start/wait/stop exactly these objects.
    """

    root_path = Path(str(root)).expanduser().resolve()
    instance = phone_service.load_instance(root_path)
    supply = _supply_child(root_path, writer_instance=writer_instance, generation=generation)
    world = _world_child(root_path, instance, tick_seconds=float(tick_seconds),
                         room_living=bool(room_living),
                         ambient_events=bool(ambient_events),
                         world_intent_gate=world_intent_gate,
                         business_clock=business_clock,
                         clock_domain=clock_domain, clock_run_id=clock_run_id)
    return {"supply": supply, "world": world}


# ---------------------------------------------------------------------------------------------
# prepare
# ---------------------------------------------------------------------------------------------


def _root_is_usable(root: Path) -> None:
    if not root.is_absolute():
        raise PhoneDemoError("ROOT_NOT_ABSOLUTE")
    if root.exists():
        if not root.is_dir():
            raise PhoneDemoError("ROOT_NOT_A_DIRECTORY")
        if any(root.iterdir()):
            raise PhoneDemoError("ROOT_NOT_EMPTY")


def _write_capabilities(world_home: Path, *, package_dir: Optional[Path] = None
                        ) -> dict[str, Any]:
    """Declare the phone store's one consumable, and (``--with-world``) the package's own
    object capabilities.

    An object is declared takeable only when the *world package itself* says so
    (``portable: true`` in ``scene.json`` **and** the ``pick_up`` action); everything else is
    declared fixed.  No label/name is ever pattern-matched into a capability.
    """

    path = world_home / "state" / "world_object_capabilities.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    document: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PhoneDemoError("CAPABILITIES_UNREADABLE") from exc
        if isinstance(loaded, dict):
            document = loaded
    document.setdefault("schema_version", "world.object.capabilities.v1")
    document.setdefault("objects", {})
    document.setdefault("consumables", {})
    catalog = document.get("consumable_catalog")
    if not isinstance(catalog, dict):
        catalog = {}
    catalog.setdefault("virtual_snack_wafer", {
        "consumable": True, "free_to_consume": False, "consumption_permit": "owned_purchase",
    })
    document["consumable_catalog"] = catalog
    objects = document.get("objects")
    if not isinstance(objects, dict):
        objects = {}
    if package_dir is not None:
        declarations, _facts = _package_capabilities(Path(package_dir))
        for object_id, capability in declarations.items():
            objects.setdefault(object_id, capability)
    document["objects"] = objects
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2),
                   encoding="utf-8")
    os.replace(tmp, path)
    return document


def _entrance_area(navigation: Mapping[str, Any], place_id: str) -> str:
    nav = navigation.get(place_id) if isinstance(navigation, Mapping) else None
    if isinstance(nav, Mapping):
        entrance = nav.get("entrance")
        if isinstance(entrance, str) and entrance:
            return entrance
    return str(place_id)


def _package_objects(package_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The world package's own object declarations, joined with its own scene placements."""

    try:
        objects_doc = json.loads((Path(package_dir) / "objects.json").read_text(
            encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PhoneDemoError("WORLD_PACKAGE_UNREADABLE") from exc
    placements: dict[str, Any] = {}
    navigation: dict[str, Any] = {}
    scene_path = Path(package_dir) / "scene.json"
    if scene_path.exists():
        try:
            scene_doc = json.loads(scene_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PhoneDemoError("WORLD_PACKAGE_UNREADABLE") from exc
        if isinstance(scene_doc, dict):
            raw = scene_doc.get("placements")
            placements = raw if isinstance(raw, dict) else {}
            raw_nav = scene_doc.get("navigation")
            navigation = raw_nav if isinstance(raw_nav, dict) else {}
    area_of: dict[str, str] = {}
    for _place, nav in navigation.items():
        if not isinstance(nav, Mapping):
            continue
        for area_id, members in (nav.get("furniture_map") or {}).items():
            for object_id in members or []:
                area_of[str(object_id)] = str(area_id)
    rows: list[dict[str, Any]] = []
    for row in objects_doc.get("objects") or []:
        if not isinstance(row, Mapping):
            continue
        object_id = str(row.get("object_id") or "")
        location_id = str(row.get("location_id") or "")
        if not object_id or not location_id:
            continue
        placement = placements.get(object_id)
        placement = placement if isinstance(placement, Mapping) else {}
        rows.append({
            "object_id": object_id,
            "name": str(row.get("name") or object_id),
            "location_id": location_id,
            "area_id": area_of.get(object_id) or _entrance_area(navigation, location_id),
            "portable": placement.get("portable") is True,
            "actions": [str(action) for action in placement.get("actions") or []],
        })
    return rows, navigation


def _package_capabilities(package_dir: Path) -> tuple[dict[str, dict[str, Any]],
                                                      list[dict[str, Any]]]:
    """Capability declarations read off the package's own facts (never off a name)."""

    rows, _navigation = _package_objects(package_dir)
    declarations: dict[str, dict[str, Any]] = {}
    for row in rows:
        handheld = row["portable"] and "pick_up" in row["actions"]
        declarations[row["object_id"]] = (
            {"takeable": True, "portable": True, "placeable": True, "fixed": False}
            if handheld else
            {"takeable": False, "portable": False, "placeable": True, "fixed": True})
    return declarations, rows


def resolve_world_package(value: str | Path) -> Path:
    """A package name under ``examples/worlds`` or an explicit package directory."""

    raw = Path(str(value)).expanduser()
    candidates = [raw]
    if not raw.is_absolute():
        candidates.append(REPO_ROOT / "examples" / "worlds" / raw)
    for candidate in candidates:
        if candidate.is_dir():
            return candidate.resolve()
    raise PhoneDemoError("WORLD_PACKAGE_MISSING:%s" % str(value))


def world_package_identity(package_dir: Path) -> dict[str, Any]:
    """The package's own ``world.json`` identity (bounded, no invention)."""

    try:
        doc = json.loads((Path(package_dir) / "world.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PhoneDemoError("WORLD_PACKAGE_UNREADABLE") from exc
    if not isinstance(doc, Mapping):
        raise PhoneDemoError("WORLD_PACKAGE_UNREADABLE")
    world_id = str(doc.get("world_id") or "")
    if not world_id:
        raise PhoneDemoError("WORLD_PACKAGE_ID_MISSING")
    return {"world_id": world_id, "name": str(doc.get("name") or world_id),
            "package_schema": "worldgen.package.v1"}


def _write_lived_needs_supplies(world_home: Path) -> dict[str, Any]:
    """Declare a small, fixed set of home relief through the existing capability document.

    The world-package format has no consumable/facility block, so widening it
    would be a new schema.  This writes the *existing* instance config the Body
    owner already reads (``consumables`` + ``lived_need_facilities``) and places
    the two consumable instances with the substrate owner's own writer.  A cup
    is never treated as water: only the declared bottle/food/ facility has an
    effect.
    """

    import world_body_substrate as substrate

    path = world_home / "state" / "world_object_capabilities.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    document: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise PhoneDemoError("CAPABILITIES_UNREADABLE") from exc
        if isinstance(loaded, dict):
            document = loaded
    document.setdefault("schema_version", "world.object.capabilities.v1")
    consumables = document.get("consumables")
    consumables = dict(consumables) if isinstance(consumables, Mapping) else {}
    for object_id, declaration in LIVED_NEEDS_CONSUMABLES.items():
        consumables.setdefault(object_id, dict(declaration))
    document["consumables"] = consumables
    facilities = document.get("lived_need_facilities")
    facilities = dict(facilities) if isinstance(facilities, Mapping) else {}
    for facility_id, declaration in LIVED_NEEDS_FACILITIES.items():
        facilities.setdefault(facility_id, dict(declaration))
    document["lived_need_facilities"] = facilities
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2),
                   encoding="utf-8")
    os.replace(tmp, path)

    placed: list[dict[str, Any]] = []
    store = substrate.SubstrateStore(substrate.substrate_path(world_home))
    live = store.load()
    if live is not None:
        target = {"kind": "room", "location_id": "home",
                  "area_id": LIVED_NEEDS_HOME_AREA}
        state = live
        base_revision = int(state.get("revision") or 0)
        for object_id in sorted(LIVED_NEEDS_CONSUMABLES):
            state = substrate.place_object(state, object_id, target)
            placed.append({"object_id": object_id, "placement": target})
        store.save(state, expected_revision=base_revision)
    return {
        "consumables": sorted(LIVED_NEEDS_CONSUMABLES),
        "facilities": sorted(LIVED_NEEDS_FACILITIES),
        "placed": placed,
        "note": "declared in the existing instance capability document; no new schema",
    }


def _interior_locations(package_dir: Path) -> list[str]:
    try:
        from components.worldgen.loader import load as load_package

        known = set(load_package(Path(package_dir)).locations)
    except Exception as exc:  # an unreadable package is a refusal, not an empty world
        raise PhoneDemoError("WORLD_PACKAGE_UNREADABLE:%s" % type(exc).__name__) from exc
    locations = [name for name in DEFAULT_WORLD_LOCATIONS if name in known]
    if not locations:
        raise PhoneDemoError("WORLD_INTERIOR_LOCATION_MISSING")
    return locations


def _prepare_world(world_home: Path, package_dir: Path, *, world_id: str) -> dict[str, Any]:
    """``--with-world``: real interiors, real capability declarations, one honest placement pass.

    Order matters and nothing is invented:

    1. ``worldgen.apply_interiors_to_package`` writes the package's own ``scene.json`` /
       ``objects.json`` / ``MANIFEST.json`` (rooms, areas, furniture, portable flags);
    2. capability declarations are read off those facts (``portable: true`` *and* ``pick_up``);
    3. the substrate owner's own writer (``initial_substrate`` + ``place_object`` +
       ``SubstrateStore.save``) places those declared objects in this **brand-new** root, and
       places the package's own rest furniture as the declared rest surface.  An existing
       substrate is never touched.
    """

    package_path = Path(str(package_dir))
    if not package_path.is_dir():
        raise PhoneDemoError("WORLD_PACKAGE_MISSING")
    try:
        from components.worldgen.interior import InteriorError, apply_interiors_to_package
    except Exception as exc:
        raise PhoneDemoError("WORLDGEN_UNAVAILABLE:%s" % type(exc).__name__) from exc
    locations = _interior_locations(package_path)
    try:
        receipt = apply_interiors_to_package(package_path, locations=locations)
    except InteriorError as exc:
        raise PhoneDemoError("WORLD_INTERIOR_FAILED:%s" % str(exc)[:120]) from exc
    except Exception as exc:
        raise PhoneDemoError("WORLD_INTERIOR_FAILED:%s" % type(exc).__name__) from exc

    rows, _navigation = _package_objects(package_path)
    portable = [row for row in rows if row["portable"] and "pick_up" in row["actions"]]
    rest = [row for row in rows if "rest" in row["actions"]]
    if not portable:
        # A world with nothing to pick up says so; it is not padded with a made-up object.
        raise PhoneDemoError("WORLD_HAS_NO_TAKEABLE_OBJECT")
    if not rest:
        raise PhoneDemoError("WORLD_HAS_NO_REST_FURNITURE")

    import world_body_substrate as substrate

    path = substrate.substrate_path(world_home)
    surfaces = sorted(getattr(substrate, "SURFACES", {}) or {})
    if not surfaces:
        raise PhoneDemoError("WORLD_HAS_NO_REST_SURFACE")
    surface_id = surfaces[0]

    store = substrate.SubstrateStore(path)
    try:
        live = store.load()
    except substrate.BodySubstrateError as exc:
        raise PhoneDemoError("SUBSTRATE_STATE_ERROR") from exc
    except OSError as exc:
        raise PhoneDemoError("SUBSTRATE_UNREADABLE") from exc
    if live is None:
        state = substrate.initial_substrate(world_id=world_id)
        state["pose"] = "standing"
        state["orientation"] = "south"
    else:
        # ``one_day_life.prepare`` already created this root's empty substrate.  Only a pristine
        # one (no placement, revision 0, same world) may be populated here; an instance that has
        # any physical history is left exactly as it is.
        if live.get("placements") or int(live.get("revision") or 0) != 0:
            raise PhoneDemoError("SUBSTRATE_NOT_PRISTINE")
        if str(live.get("world_id") or "") != str(world_id):
            raise PhoneDemoError("SUBSTRATE_WORLD_MISMATCH")
        state = live
    base_revision = int(state.get("revision") or 0)
    placed: list[dict[str, Any]] = []
    try:
        for row in portable:
            target = {"kind": "room", "location_id": row["location_id"],
                      "area_id": row["area_id"]}
            state = substrate.place_object(state, row["object_id"], target)
            placed.append({"object_id": row["object_id"], "placement": target})
        bed = rest[0]
        target = {"kind": "surface", "location_id": bed["location_id"],
                  "surface_id": surface_id}
        state = substrate.place_object(state, bed["object_id"], target)
        placed.append({"object_id": bed["object_id"], "placement": target})
        saved = store.save(state, expected_revision=base_revision)
    except substrate.BodySubstrateError as exc:
        raise PhoneDemoError("SUBSTRATE_REJECTED:%s" % str(exc)[:120]) from exc
    except OSError as exc:
        raise PhoneDemoError("SUBSTRATE_UNWRITABLE") from exc

    return {
        "interiors": receipt.get("interiors") or [],
        "scene_locations": receipt.get("scene_locations") or [],
        "scene_placements": receipt.get("scene_placements"),
        "takeable": [{key: row[key] for key in
                      ("object_id", "name", "location_id", "area_id")} for row in portable],
        "rest_furniture": {key: rest[0][key] for key in
                           ("object_id", "name", "location_id", "area_id")},
        "rest_surface": surface_id,
        "substrate": {"path": str(path), "revision": saved.get("revision"),
                      "placements": placed},
        "notes": [
            "室内/场景/manifest 来自 worldgen.apply_interiors_to_package，没有手写房间或家具",
            "可拿物件只按世界包自己的 portable + pick_up 声明，不按名字猜",
            "substrate 只在全新根里由它自己的 writer 初始化一次；既有实例不碰",
            "室内移动是真实 30 秒路线（AREA_MOVE_SECONDS），不缩短模拟时间",
        ],
    }


def prepare_demo(
    root: Path | str,
    *,
    subject: str = SUBJECT,
    seed: int = DEFAULT_SEED,
    theme: str = DEFAULT_THEME,
    reading_title: str = DEFAULT_READING_TITLE,
    reading_content: Optional[str] = DEFAULT_READING_CONTENT,
    starter_reading: bool = False,
    with_world: bool = False,
    run_id: Optional[str] = None,
    seed_work_artifact: bool = True,
    request_utc_day_max: Optional[int] = None,
    request_run_window_max: Optional[int] = None,
    max_cognition_calls_per_day: Optional[int] = None,
    world_package: Optional[str | Path] = None,
    lived_needs: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Create one real phone instance in a brand-new root.  Never overwrites, never resets.

    ``run_id`` is the instance's own persisted ``CHIYO_AUTONOMOUS_RUN_ID``; ``None`` keeps the
    existing convention (``run:<root name>``).  ``seed_work_artifact=False`` skips the demo's
    placeholder work artifact, so an operator can prepare a real room + public-domain reading
    without presenting synthetic seed text as her history.  Both default to the old behaviour.

    ``world_package`` explicitly selects an existing package (a name under
    ``examples/worlds`` or a directory); it is copied into this new root so the
    source package is never rewritten.  ``lived_needs`` (when given) declares the
    small home relief set in the instance's existing capability document.  Both
    default to the old generated-world / v1-body behaviour.
    """

    root_path = Path(str(root)).expanduser()
    _root_is_usable(root_path)
    if subject != SUBJECT:
        raise PhoneDemoError("SUBJECT_MUST_BE_CHIYO")
    root_path.mkdir(parents=True, exist_ok=False)
    for relative in ("run", "logs", "phone", "supply"):
        (root_path / relative).mkdir(parents=True, exist_ok=True)

    package_copy: Optional[Path] = None
    package_identity: Optional[dict[str, Any]] = None
    if world_package is not None:
        source = resolve_world_package(world_package)
        package_identity = world_package_identity(source)
        package_copy = root_path / "world-package"
        shutil.copytree(source, package_copy)

    generation = "prepare-%d-%d" % (int(time.time()), os.getpid())
    supply = _supply_child(root_path, writer_instance="phone-demo-prepare:%d" % os.getpid(),
                           generation=generation)
    socket_path = supply.socket_path
    supply.start()
    try:
        if not phone_service.wait_for_socket(socket_path, timeout=CHILD_READY_TIMEOUT):
            raise PhoneDemoError("SUPPLY_SOCKET_TIMEOUT")
        if not phone_service.supply_ready(socket_path):
            raise PhoneDemoError("SUPPLY_NOT_READY")
        prepared = _prepare_owners(root_path, socket_path, subject=subject, seed=seed,
                                   theme=theme, reading_title=reading_title,
                                   reading_content=reading_content,
                                   starter_reading=starter_reading, with_world=with_world,
                                   run_id=run_id,
                                   seed_work_artifact=seed_work_artifact,
                                   request_utc_day_max=request_utc_day_max,
                                   request_run_window_max=request_run_window_max,
                                   max_cognition_calls_per_day=max_cognition_calls_per_day,
                                   world_package=package_copy,
                                   lived_needs=lived_needs)
    finally:
        supply.stop()

    # The prepare socket file is *kept* on disk as evidence; serve binds its own generation.
    instance = _instance_payload(root_path, prepared, supply_socket=socket_path,
                                 generation=generation)
    phone_service.write_instance(root_path, instance)
    return {
        "ok": True,
        "root": str(root_path),
        "instance_file": str(phone_service.instance_path(root_path)),
        "subject": instance["subject"],
        "world_home": instance["world_home"],
        "world_id": instance["world_id"],
        "supply_socket": instance["supply_socket"],
        "supply_generation": instance["supply_generation"],
        "private_items_artifact_id": instance["private_items_artifact_id"],
        "reading_artifact_id": instance.get("reading_artifact_id"),
        "work_artifact_id": instance["work_artifact_id"],
        "workspace_id": instance["workspace_id"],
        "economy_state": instance["economy_state"],
        "genesis": prepared["genesis"],
        "prepared": prepared["summary"],
        "world": prepared.get("world") or {},
        "world_package": package_identity,
        "lived_needs": prepared.get("lived_needs"),
    }


def _prepare_owners(root: Path, socket_path: Path, *, subject: str, seed: int, theme: str,
                    reading_title: str, reading_content: Optional[str],
                    starter_reading: bool = False,
                    with_world: bool = False, run_id: Optional[str] = None,
                    seed_work_artifact: bool = True,
                    request_utc_day_max: Optional[int] = None,
                    request_run_window_max: Optional[int] = None,
                    max_cognition_calls_per_day: Optional[int] = None,
                    world_package: Optional[Path] = None,
                    lived_needs: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """The owners' own commands: Supply artifacts + a real generated World."""

    import importlib

    life_scripts = str(REPO_ROOT / "components" / "life" / "scripts")
    if life_scripts not in sys.path:
        sys.path.insert(0, life_scripts)
    odl = importlib.import_module("one_day_life")

    instance_dir = root / ONE_DAY_DIRNAME

    # 显式额度只在本实例 `prepare` 时写入；None 保持 one_day_life 的 96/96/96 默认。
    limits: dict[str, int] = {}
    if request_utc_day_max is not None:
        limits["request_utc_day_max"] = int(request_utc_day_max)
    if request_run_window_max is not None:
        limits["request_run_window_max"] = int(request_run_window_max)
    if max_cognition_calls_per_day is not None:
        limits["max_cognition_calls_per_day"] = int(max_cognition_calls_per_day)

    report = odl.prepare(
        instance=instance_dir,
        supply_socket=str(socket_path),
        governance_socket=str(socket_path),
        subject=subject,
        title=WORK_TITLE,
        seed_content=None,
        world_package=str(world_package) if world_package is not None else None,
        world_seed=int(seed),
        world_theme=str(theme),
        reading_title=reading_title,
        reading_content=reading_content,
        starter_reading=starter_reading,
        private_items_title=PRIVATE_ITEMS_TITLE,
        create_private_items=True,
        run_id=run_id,
        create_work_artifact=seed_work_artifact,
        **limits,
    )
    data = odl.read_instance(instance_dir)
    world_home = Path(str(data["world_home"]))
    if not (world_home / "data" / "world" / "world_state.json").exists():
        raise PhoneDemoError("WORLD_STATE_MISSING")

    import world_property_economy as economy

    environment = dict(os.environ)
    environment["CHIYO_WORLD_PROPERTY_ECONOMY_ENABLED"] = "1"
    genesis = economy.initialize_genesis(hermes_home=world_home, environment=environment)
    if genesis.get("status") not in ("created", "already_initialized"):
        raise PhoneDemoError("GENESIS_REFUSED:%s" % genesis.get("status"))

    world_package = Path(str(data.get("world_package") or ""))
    world_extra: dict[str, Any] = {}
    if with_world:
        # Interiors first (they rewrite this package's own objects), then declarations, then the
        # one substrate placement pass.  A failure here leaves nothing claimed as prepared.
        world_extra = _prepare_world(world_home, world_package,
                                     world_id=str(data.get("world_id") or ""))
    capabilities = _write_capabilities(
        world_home, package_dir=data.get("world_package") if with_world else None)
    lived_supplies = None
    if lived_needs:
        lived_supplies = _write_lived_needs_supplies(world_home)
    return {
        "data": data,
        "genesis": genesis,
        "capabilities": capabilities,
        "world": world_extra,
        "lived_needs": lived_supplies,
        "economy_state": str(economy.state_path(world_home)),
        "summary": {"steps": report.get("steps"), "world_id": data.get("world_id"),
                    "room_objects": report.get("room_objects"),
                    "with_world": bool(with_world),
                    "world_package": str(data.get("world_package") or "")
                    if with_world else None},
    }


def _instance_payload(root: Path, prepared: Mapping[str, Any], *,
                      supply_socket: Path, generation: str) -> dict[str, Any]:
    data = dict(prepared["data"])
    world_home = Path(str(data["world_home"]))
    return {
        "schema_version": phone_service.SCHEMA_INSTANCE,
        "kind": phone_service.KIND_INSTANCE,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "name": root.name,
        "mode": "local_owner",
        "subject": str(data["subject_id"]),
        "local_owner_uid": int(win_owner_pipe.local_owner_uid()),
        "profile_home": str(root),
        "root": str(root),
        "world_home": str(world_home),
        "world_id": str(data.get("world_id") or ""),
        "world_package": str(data.get("world_package") or ""),
        "supply_socket": str(supply_socket),
        "supply_generation": str(generation),
        "supply_data_root": str(root.joinpath(*SUPPLY_DATA_RELATIVE)),
        "workspace_id": str(data["workspace_id"]),
        "artifact_grant_id": str(data["artifact_grant_id"]),
        "private_items_artifact_id": str(data.get("private_items_artifact_id") or ""),
        # S03 Perception/Belief: written by this root's own prepare.  An old instance has
        # no such binding: the phone then answers a named CLAIMS_UNBOUND instead of
        # creating a second store on read.
        "s03_claims_db": str(data.get("s03_claims_db") or ""),
        "s03_claims_subject": str(data.get("subject_id") or ""),
        "reading_artifact_id": data.get("reading_artifact_id"),
        "work_artifact_id": str(data.get("work_artifact_id") or ""),
        "world_body_socket": str(world_home / "run" / "gateway.sock"),
        "economy_state": str(prepared.get("economy_state")
                             or world_home / "state" / "world_property_economy.json"),
        "capabilities": str(world_home / "state" / "world_object_capabilities.json"),
        "features": {
            "CHIYO_WORLD_PROPERTY_ECONOMY_ENABLED": "1",
            "CHIYO_WORLD_LIVING_SKELETON_ENABLED": "1",
            "CHIYO_WORLD_DAILY_RHYTHM_ENABLED": "0",
            # The phone process reads the same World switches it starts its owner child with, so
            # C's facade and the service agree (timed travel on; no simulated acceleration).
            "CHIYO_WORLD_TRAVEL_TIME_ENABLED": "1",
            "CHIYO_WORLD_RUNTIME": str(REPO_ROOT / "components" / "world"),
            "CHIYO_WORLD_PACKAGE": str(data.get("world_package") or ""),
            "CHIYO_WORLD_ID": str(data.get("world_id") or ""),
        },
    }


# ---------------------------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------------------------


def serve_instance(
    root: Path | str,
    *,
    port: int = 0,
    ready_timeout: float = CHILD_READY_TIMEOUT,
    on_ready: Optional[Any] = None,
    tick_seconds: float = DEFAULT_WORLD_TICK_SECONDS,
    room_living: bool = False,
    ambient_events: bool = False,
    world_intent_gate: Optional[str] = None,
    #: Explicit compressed-day business clock (a ``demo_business_clock`` file).  The World
    #: child and the phone's World/economy facades read the same file; ``None`` keeps the
    #: production wall clock for both.  The file is read on every call, so an operator can
    #: move the demo's logical moment; real safety/timeouts never use it.
    business_clock: Optional[Path | str] = None,
    clock_domain: Optional[str] = None,
    clock_run_id: Optional[str] = None,
    stop_event: Optional[threading.Event] = None,
    announce: bool = True,
    supervisor: Optional[Any] = None,
    reuse_address: bool = False,
    #: 2026-10-28: the live Life runtime's external-stop service when this serve shares a
    #: process with it (the zero-model demo).  Normal production passes ``None``: the route
    #: mails the request to the resident's Life state root instead.
    activity_stop: Optional[Any] = None,
) -> dict[str, Any]:
    """Start the two child owners, bind loopback HTTP, serve until a stop signal.

    ``room_living=True`` (``scripts/phone.py serve --with-room-living``) is the only explicit way
    to turn RC1's room chain on: the same two flags reach the World/Body child's environment and
    this process's ``PhoneService``.  ``world_intent_gate`` is likewise explicit and per process
    tree: ``canonical`` (or ``shadow``) is passed to the World child only when a caller asks for
    local tool actions; the operator's environment and the default-off gate are untouched.
    Nothing here is written back to ``instance.json``.
    """

    from .server import create_server

    root_path = Path(str(root)).expanduser().resolve()
    instance = phone_service.load_instance(root_path)
    if int(instance.get("local_owner_uid", -1)) != int(win_owner_pipe.local_owner_uid()):
        raise PhoneDemoError("LOCAL_OWNER_UID_MISMATCH")

    # A previous serve that was killed hard can leave its two owners alive.  They hold the
    # kernel locks the new generation needs, so they are reclaimed first -- but only the exact
    # pids this root's own marker records, and only after their own argv proves custody.
    reclaimed = _reclaim_previous_generation(root_path, instance)

    generation = "serve-%d-%d" % (int(time.time()), os.getpid())
    supply = _supply_child(root_path, writer_instance="phone-serve:%d" % os.getpid(),
                           generation=generation)
    world = _world_child(root_path, instance, tick_seconds=float(tick_seconds),
                         room_living=bool(room_living),
                         ambient_events=bool(ambient_events),
                         world_intent_gate=world_intent_gate,
                         business_clock=business_clock,
                         clock_domain=clock_domain,
                         clock_run_id=clock_run_id)
    world_clock = None
    if str(business_clock or "").strip():
        life_scripts = str(REPO_ROOT / "components" / "life" / "scripts")
        if life_scripts not in sys.path:
            sys.path.insert(0, life_scripts)
        import demo_business_clock as dbc

        client = dbc.BusinessClockClient(
            business_clock,
            expected_domain=(str(clock_domain or "").strip() or None),
            expected_run_id=(str(clock_run_id or "").strip() or None))
        client.load()
        world_clock = client.now
    world_home = Path(str(instance["world_home"]))
    children: list[ChildService] = [supply, world]
    server = None
    thread = None
    retired: list[str] = []
    capability = None
    capability_lock = None
    operator_stop = None
    operator_stop_lock = None
    event = stop_event or threading.Event()
    try:
        # Narrow retention: a previous generation's sockets are *renamed* aside (never deleted),
        # so the World service binds a fresh path without P/W unlinking anything.
        for name in ("gateway.sock", "control.sock"):
            moved = retire_socket(world_home / "run" / name, generation)
            if moved is not None:
                retired.append(str(moved))
        supply.start()
        world.start()
        socket_path = Path(str(supply.socket_path))
        gateway = Path(str(instance.get("world_body_socket")
                           or world_home / "run" / "gateway.sock"))
        if not supply.wait_ready(socket_path, timeout=ready_timeout, probe="supply"):
            raise PhoneDemoError("CHILD_SERVICE_TIMEOUT:supply")
        if not world.wait_ready(gateway, timeout=ready_timeout, probe="gateway"):
            raise PhoneDemoError("CHILD_SERVICE_TIMEOUT:world")

        # The live binding is part of the instance file (data untouched): a restart changes only
        # which socket this generation answers on.  ``features`` are copied as recorded -- the
        # ``--with-room-living`` override is passed to the service in memory and never written.
        live_instance = dict(instance)
        live_instance["supply_socket"] = str(socket_path)
        live_instance["supply_generation"] = generation
        phone_service.write_instance(root_path, live_instance)

        # Same effective switches as the child above: the facade and the owner it started cannot
        # disagree about the physical store or the room light.
        service = phone_service.PhoneService(
            live_instance,
            feature_overrides=_serve_feature_overrides(
                room_living=bool(room_living),
                ambient_events=bool(ambient_events),
            ),
            world_clock=world_clock,
            activity_stop=activity_stop,
        )
        csrf_token = secrets.token_hex(32)
        server = create_server(service, csrf_token=csrf_token, port=port,
                               log_path=root_path / "logs" / "serve.log",
                               supervisor=supervisor, reuse_address=bool(reuse_address))
        bound_port = int(server.server_address[1])
        # The private diary credential is minted only after the real loopback endpoint exists.
        # It is bound to this serve's subject + actual endpoint, written owner-only under the
        # instance's own ``run`` directory, and rotated on every serve.  If it cannot be stored
        # privately (or another serve owns this root's credential), the server keeps ``None``
        # and only the private diary fails closed; the rest of the phone stays available.
        capability = None
        capability_file: Optional[str] = None
        capability_status = "UNAVAILABLE"
        capability_lock = None
        try:
            from . import capability as phone_capability

            capability_lock = phone_capability.acquire_lock(root_path)
            if capability_lock is None:
                capability_status = "UNAVAILABLE_LOCK_HELD"
            else:
                endpoint = "http://127.0.0.1:%d" % bound_port
                issued_path, capability = phone_capability.issue(
                    root_path, subject=str(live_instance.get("subject") or ""),
                    endpoint=endpoint)
                server.set_capability(capability)
                capability_file = str(issued_path)
                capability_status = "READY"
        except Exception as exc:
            # A typed capability refusal never contains the token; keep the reason code only.
            reason = getattr(exc, "reason_code", None) or type(exc).__name__
            capability_status = "UNAVAILABLE_%s" % str(reason)[:80]
            if capability is not None:
                try:
                    phone_capability.discard(root_path, capability)
                except Exception:
                    pass
            capability = None
            server.set_capability(None)
        # The local-operator stop credential is a *separate* file and lock: the diary token
        # must never authorize a stop, and this token must never read her diary.  Failure to
        # store it privately only closes the stop route; the rest of the phone is untouched.
        operator_stop = None
        operator_stop_file: Optional[str] = None
        operator_stop_status = "UNAVAILABLE"
        operator_stop_lock = None
        try:
            from . import operator_stop as phone_operator_stop

            operator_stop_lock = phone_operator_stop.acquire_lock(root_path)
            # The stop credential is bound to the Life subject the canonical state really
            # has.  Without a readable canonical state there is no scope to bind, so the stop
            # route stays closed instead of issuing a token with a guessed subject.
            life_subject = phone_service.canonical_life_subject(root_path / "life" / "state")
            if operator_stop_lock is None:
                operator_stop_status = "UNAVAILABLE_LOCK_HELD"
            elif not life_subject:
                operator_stop_status = "UNAVAILABLE_NO_LIFE_SUBJECT"
            else:
                issued_path, operator_stop = phone_operator_stop.issue(
                    root_path, subject=str(live_instance.get("subject") or ""),
                    life_subject=life_subject,
                    endpoint="http://127.0.0.1:%d" % bound_port)
                server.set_operator_stop(operator_stop)
                operator_stop_file = str(issued_path)
                operator_stop_status = "READY"
        except Exception as exc:
            reason = getattr(exc, "reason_code", None) or type(exc).__name__
            operator_stop_status = "UNAVAILABLE_%s" % str(reason)[:80]
            if operator_stop is not None:
                try:
                    phone_operator_stop.discard(root_path, operator_stop)
                except Exception:
                    pass
            operator_stop = None
            server.set_operator_stop(None)

        announcement = {
            "ok": True,
            "url": "http://127.0.0.1:%d/" % bound_port,
            "port": bound_port,
            "instance": str(root_path),
            "pid": os.getpid(),
            "supply_generation": generation,
            "supply_socket": str(socket_path),
            "children": {"supply": supply.pid, "world": world.pid},
            "world_tick_seconds": float(tick_seconds),
            # Evidence of what this generation actually runs with (the flags below are the
            # effective ones; nothing here is written back into the instance's features).
            "room_living": bool(room_living),
            "ambient_events": bool(ambient_events),
            "world_intent_gate": world_intent_gate,
            "business_clock": str(business_clock) if business_clock else None,
            "clock_domain": str(clock_domain) if clock_domain else None,
            # The path is public; the token is never in the announcement.
            "capability_file": capability_file,
            "capability_status": capability_status,
            # Path only; the operator stop token is never in the announcement or the log.
            "operator_stop_file": operator_stop_file,
            "operator_stop_status": operator_stop_status,
        }
        if retired:
            announcement["retired_sockets"] = retired
        if reclaimed:
            announcement["reclaimed_children"] = reclaimed
        _write_serve_marker(root_path, announcement)
        if announce:
            sys.stdout.write(json.dumps(announcement, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2},
                                  daemon=True)
        thread.start()
        if on_ready is not None:
            on_ready(announcement)
        _wait_for_stop(event)
        return announcement
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=5)
        for child in reversed(children):
            child.stop()
        # Invalidate this serve's credential on a clean stop.  A crashed process leaves the
        # file behind, but the next serve rotates it under the same lock and only the new
        # in-memory token is accepted.
        try:
            if capability is not None:
                from . import capability as phone_capability
                phone_capability.discard(root_path, capability)
            if operator_stop is not None:
                from . import operator_stop as phone_operator_stop
                phone_operator_stop.discard(root_path, operator_stop)
        finally:
            if capability_lock is not None:
                capability_lock.release()
            if operator_stop_lock is not None:
                operator_stop_lock.release()


def _wait_for_stop(event: threading.Event) -> None:
    """Block until SIGTERM/SIGINT or the caller's own event is set."""

    previous: dict[int, Any] = {}

    def handle(signum: int, _frame: Any) -> None:
        event.set()

    for signum in (signal.SIGTERM, signal.SIGINT):
        try:
            previous[signum] = signal.signal(signum, handle)
        except (ValueError, OSError):  # not the main thread
            pass
    try:
        while not event.wait(0.5):
            pass
    finally:
        for signum, handler in previous.items():
            try:
                signal.signal(signum, handler)
            except (ValueError, OSError):
                pass


def _write_serve_marker(root: Path, announcement: Mapping[str, Any]) -> None:
    path = root / "run" / "phone.serve.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    payload = dict(announcement)
    payload["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2),
                   encoding="utf-8")
    os.replace(tmp, path)


__all__ = [
    "AMBIENT_EVENTS_FEATURES",
    "CHILD_READY_TIMEOUT",
    "ChildService",
    "DEFAULT_WORLD_LOCATIONS",
    "DEFAULT_WORLD_TICK_SECONDS",
    "PhoneDemoError",
    "ROOM_LIVING_FEATURES",
    "SUBJECT",
    "effective_features",
    "prepare_demo",
    "retire_socket",
    "serve_instance",
    "supply_socket_for",
]

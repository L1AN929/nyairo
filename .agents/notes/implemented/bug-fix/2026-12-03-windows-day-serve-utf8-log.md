# 2026-12-03 · Windows 独立 Day 后台 serve 的 UTF-8 日志

## Problem

无 WSL 的英文 Win11 IoT LTSC x64 客体上，父级用
`venv\Scripts\python.exe -X utf8 scripts\nyairo_day.py start ...` 启动，快捷日志先打印
`{"ok":true,...}`，随后后台 serve 打印中文时按系统 charmap（cp1252）编码，抛
`UnicodeEncodeError`，进程退出，HTTP 000、端口关闭。`ISOLATED_DAY_RESULT=S=71 ... CLI_REASON=SERVE_FAILED`。

根因：`-X utf8` 是父进程的命令行开关，不会传给 `_spawn_background` 用
`sys.executable -B ... _serve` 拉起的子进程；子进程只继承 `os.environ`，英文 Windows 上既无
`PYTHONUTF8` 也无 `PYTHONIOENCODING`，stdio 回退到 ANSI charmap。父进程自己中文输出正常，所以
故障只在后台子进程。

## Decision

新增 `_background_environment()`，仅在 `os.name == "nt"` 时给后台 serve 子进程的启动环境
强制 `PYTHONUTF8=1` 和 `PYTHONIOENCODING=utf-8`，覆盖继承值（含父环境的 `0`/`cp1252`）。
`_spawn_background` 改用它构造 `child_env`。Linux/WSL、父入口、普通系统环境、HTTP、文件编码与
监督 PID/nonce/stop 语义均不动。

## Alternatives considered

- **只给子进程命令行加 `-X utf8`**：能开 UTF-8 模式，但实测 `PYTHONIOENCODING` 优先于
  `PYTHONUTF8`，一个从父进程继承来的旧 IO 编码仍会把 stdio 压回 charmap；且要求“在启动环境里
  保证”更贴合环境变量；否决。
- **只设 `PYTHONUTF8=1`**：覆盖了英文 Windows 的默认场景，但实测 `PYTHONIOENCODING=cp1252`
  时会重新失败，不能“保证 stdout/stderr 是 UTF-8”；否决。
- **在 `os.environ` 上全局 `setdefault`**：会漏到父进程和 Linux，且 `setdefault` 无法压过
  继承来的 `0`；否决。
- **静默 `errors="replace"` 或截断中文**：违反“不丢中文、不截断错误”；否决。

## Consequences

后台 serve 子进程在 Windows 上 stdio 固定为 UTF-8，日志文件保持合法 UTF-8 且中文完整。
用安装版 venv（`../native update smoke/.../hermes/.venv/Scripts/python.exe`）在独有临时根实测：
`start -X utf8` 就绪，`GET /api/phone/state` 200、日志中文行正常，`stop` 后端口回收。最小反例
（旧 cp1252 stdio）从 `UnicodeEncodeError` 翻转为 rc=0 且中文原样输出。关联
[[2026-12-02-windows-native-day-adopt]]、[[2026-12-03-windows-native-day-first-start-recovery]]。

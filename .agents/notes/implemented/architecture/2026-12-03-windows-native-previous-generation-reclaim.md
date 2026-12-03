# 原生 Windows 上一代 serve 遗留 owner 的归属核验与回收（2026-12-03）

## Problem

`phone.demo.serve_instance` 正常退出时会 `finally` 停掉自己的 Supply/World 子进程；被硬杀
（未走 `finally`）时，这两个 owner 会带着内核锁（Supply 的 Governance writer fence、World 的
body authority lease）留在原地。下一次同根 `serve` 必须先停掉它们，否则新 owner 起不来。

`_reclaim_previous_generation` 用 `/proc/<pid>/cmdline`、`/proc/<pid>` 的 `st_uid` 和
`os.geteuid()` 证明“这个 pid 确实是本代的子进程”。原生 Windows 三样都没有：
`_proc_argv` 返回空、`_proc_uid` 为 `None`、`os.geteuid` 不存在。实测未装 WSL 的客体上，
Day 在 81 秒监听后以 `SERVICE_NOT_READY` 退出、留下旧代 owner，续启直接命中
`PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED:supply`，永远起不来。这是
`2026-12-02-windows-native-life-day-runtime-guards.md` 末尾记录的缺口。

第一版（`windows-native-owner-retry` 单）补上了 Windows 归属核验，但留下三个缺陷，且在真实
安装版 venv 上测试失败：

1. **“打不开”被当成“已消失”**。`open_process_evidence` 在 `OpenProcess` 被拒（如
   `ERROR_ACCESS_DENIED`，另一个用户/受保护进程）时返回 `None`，回收分支把 `None` 解释成
   “探活与打开之间已退出”，直接跳过——一个仍活着、只是读不到的持锁 owner 会被静默放过。
2. **上一代 serve 未知仍活时仍继续回收**。旧检查是
   `if _pid_alive(prev) and _pid_is_our_serve(...)`：pid 活着但 argv 读不到时，`_pid_is_our_serve`
   返回 `False`，于是“未知但仍活的 serve”被当作可安全回收的前提。实际不应如此。
3. **时间守卫多给 5 秒**。`created_at <= started_at + 5.0`；World 的 `--world-home` 跨代相同，
   于是 marker 之后几秒内新建的**同根同角色** World owner 会被纳入并杀掉。
4. **测试错误假定 launcher 与真正服务同 PID**。安装版 venv 的 `Scripts/python.exe` 是 launcher，
   `Popen.pid` 是 launcher，marker 记的是真正 serve（launcher 的直接子进程），二者不同。旧用例
   `assertEqual(marker["pid"], first.pid)` 必失败；断言触发后 `finally` 只杀 launcher，留下本测试
   自己起的 Supply/World。父级已核对两条角色与同一绝对根后清理了两棵树。

实测层（安装版 venv）：Supply wrapper 44376 带真正进程 31556，World wrapper 53432 带真正进程
52880；marker 记录的 owner pid 是 wrapper，真正持锁进程是它的直接子进程。

## Decision

只动 Windows 分支与测试，POSIX 路径逐字不变。

- **`win_process.probe_process(pid, *, access=RECLAIM_ACCESS)`** 返回
  `(status, evidence)`，status ∈ `PROBE_GONE / PROBE_UNVERIFIED / PROBE_ALIVE`：
  - `GONE`：系统证据表明该 pid 不再是活进程——`OpenProcess` 失败于
    `ERROR_INVALID_PARAMETER(87)`（pid 不存在），或打开后 `GetExitCodeProcess` 非
    `STILL_ACTIVE`。调用者可跳过。
  - `UNVERIFIED`：`OpenProcess` 以其它错误失败（主要是 `ERROR_ACCESS_DENIED(5)`，另一个用户/
    受保护进程），或探测中途异常。**可能仍在活**，调用者必须具名拒绝，不得当作已消失。
  - `ALIVE`：已打开，返回 `ProcessEvidence`（同一句柄上取 argv/owner SID/创建时间，并可
    `TerminateProcess`+`WaitForSingleObject`）。
  `open_process_evidence` 保留为“仅 ALIVE 才返回 evidence”的薄封装；`process_command_line` /
  `process_owner_uid` 改用 `PROCESS_QUERY_LIMITED_INFORMATION`（只读）访问，读不到才 `None`。
- **`_reclaim_windows_child`**：先 `probe_process(pid)`；`GONE` 才跳过；`UNVERIFIED` 即抛
  `PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED:<name>`（不猜、不发信号）；`ALIVE` 时四项证据全中才在
  **同一句柄**上终止——精确角色 token（`owner-supply`/`owner-world` 作为独立 argv 元素）、
  规范化绝对路径的精确 `--socket` / `--world-home`、同一用户 SID、创建时间不晚于 marker 的整秒。
  `argv` 或创建时间读不到同样具名拒绝。
- **`_windows_previous_serve_state(pid, root)`** 返回 `running / gone / unverified / other`，
  用只读访问探测 marker 记的上一代 serve pid：
  - `running`（可读且是本根 serve）→ `PREVIOUS_SERVE_STILL_RUNNING`；
  - `gone`（系统证据表明已退）→ 继续；
  - `unverified`（活着但打不开，或 argv 读不到）→ 新增 `PREVIOUS_SERVE_UNVERIFIED`，继续拒绝；
  - `other`（可读、活着、但不是本根 serve，pid 已被复用）→ 继续。
  即“未知仍活的上一代 serve”不再是安全回收前提。
- **时间守卫按 marker 真实精度比较**：`_created_no_later_than_marker` 用
  `floor(created_at) <= started_at_second`。marker 的 `started_at` 是整秒且在两 owner 就绪后
  才写，合法子进程 `created_at < 写入时刻`，故 `floor(created_at) <= floor(写入时刻) = marker 秒`
  恒成立（零误杀）；任何**更晚一秒**新建的进程被判为外来。**删除**了 5 秒余量。
- **记录 pid 即权威**：安装版 venv 上 marker 记的是每个 owner 的 launcher，真正持锁进程是它的
  直接子进程；终止 launcher 会连带终止它对照的真正 owner（实测），内核锁随之释放。因此
  “在记录 pid 的同一句柄上证明+终止”这条链无需对 wrapper 特判；系统 Python 上记录 pid 就是
  真进程，同一路径直接终止。POSIX 原样。
- **测试收紧**（`tests/test_usable_day.py`）：
  - `WindowsOrphanReclaimTest` 不再假定 `marker["pid"] == Popen.pid`；改为硬杀**记录的真正
    serve**（`os.kill(SIGTERM)`＝TerminateProcess，不跑 `finally`），并用 Toolhelp 列举 launcher
    的直接子进程，证明“至少一个真正的持锁进程活过自身 serve 被硬结束”；重启后断言旧/新
    wrapper 与真正 owner 全部退出；`finally` 只停本测试记录、已核验的 pid（含 wrapper 与真正的
    子进程），断言失败也照停，绝不碰其它进程。
  - 新增阴性对照：**活着但读不到的子进程**（`probe_process` 返回 `UNVERIFIED`）与**读不到的上一代
    serve** 均具名拒绝且进程保持存活；**更晚一秒的同根同角色 owner** 被判外来、保持存活。

**兼容已出候选记录**：旧记录只有 pid 整数和 `started_at`（`_write_serve_marker` 一直写
`started_at`），新逻辑正是用 `started_at` 做复用边界，不需要新字段，旧根/旧 marker 原样可用；
`children` 仍是 `{name: pid}`，格式不变。真正证据不足（`started_at` 缺失/损坏）时有界、具名失败。

不新增第三方运行依赖；不改 HTTP/域数据格式、不改服务端契约、不改 WSL/VM、不改 Timeout/Hermes、不改其他服务。

## Alternatives considered

- **保留 5 秒时间余量**：最强理由是“系统墙钟与 marker 同源，边界秒内抖动别误杀”。否决：marker
  是整秒且在所有子进程就绪后才写，合法子进程的 `floor(created_at)` 必然 ≤ marker 秒，不存在
  需要的余量；加余量反而把 marker 后几秒内新建的同根同角色 owner（World 的 home 跨代相同）纳入。
- **`probe` 失败一律当“已消失”跳过**（前版行为）：最强理由是“单一返回值、代码最短”。否决：
  `ERROR_ACCESS_DENIED` 是“存在但读不到”，不是“已退出”；静默跳过会让仍持锁的活 owner 卡住续启，
  且没有任何具名原因。改为三态 + 具名拒绝。
- **上一代 serve 读不到就继续回收**：最强理由是“读不到 = 大概没在跑”。否决：读不到 ≠ 没在跑；
  若旧 serve 真活着，会把它还需要的子进程抢走。未知仍活一律拒绝（`PREVIOUS_SERVE_UNVERIFIED`）。
- **给 marker 增加每个子进程的创建 FILETIME，或记录本实例 named-pipe server PID / 唯一代 token**
  （仅对新记录）：最强理由是“边界最精确、消除同秒歧义”。否决（本次不做）：会扩大落盘格式、需要
  新的读取合同；而“记录 pid + 精确角色/路径/SID + 整秒创建界”已足以安全回收，且 wrapper 实测
  表明终止记录 pid 就能停掉它对照的真正 owner。保留旧记录兼容与相同结构，是不加字段的决定性理由。
- **列举并直接终止真正子进程（而非 launcher）**：最强理由是“直接打真正的持锁者”。否决：终止记录
  的 launcher 已能连带停掉其真正 owner（实测），直接打子进程反而要对子进程再做一遍身份证明，
  多一次 pid 复用竞态窗口；继续在记录 pid 的同一句柄上证明+终止。
- **用 `wmic` / PowerShell `Get-CimInstance` / `psutil`**：最强理由是“标准做法、跨平台、代码短”。
  否决：`wmic` 已弃用、CIM 要起外部 PowerShell 扫表且慢；`psutil` 是第三方新依赖，任务禁止。
- **用 `CTRL_BREAK` 优雅停子进程**：最强理由是“像 POSIX 的 SIGTERM，让子进程跑 `finally`”。
  否决：子进程不是独立 console 进程组，`CTRL_BREAK` 会送到自己这组，Python 在 Windows 上仅在
  有 console 时映射 SIGBREAK；这些是被硬杀后遗留的孤儿，内核锁随进程终止释放即可，对已核验
  handle 做 `TerminateProcess` 等效且可靠。

## Consequences

- 原生 Windows 同根重启能回收**只属于自己上一代、且证据完整**的遗留 owner，然后正常起新的
  Supply/World 并绑定 HTTP；用户看到的 `PREVIOUS_CHILD_OWNERSHIP_UNVERIFIED` 不再挡住续启。
- 未知 pid、路径不符、角色 token 不符、异用户、**读不到（权限拒绝/受保护）**、marker 之后更晚
  一秒新建的 pid，一律具名拒绝且进程保持存活——不按名字/子串/整树扫描/未绑定 pid 杀任何进程。
- **安装版 venv 实测（3 连跑）**：硬杀 serve 后两棵 owner 树都存活；重启凭证据终止记录的 wrapper
  pid 后，新 Supply/World 出新健康态，且此时旧**真正** owner 已不在；正常关闭后旧/新 wrapper 与
  真正 owner 全部退出，无残留。系统 Python（无 launcher）与安装版 venv 两套解释器各跑 9 条用例
  均绿；整模块 23 条 OK（4 条既有 linux-only `/proc` 用例跳过）。
- POSIX 的 `/proc` + `geteuid` 证明与 SIGTERM/SIGKILL 升级语义逐字未变；Windows 分支只在
  `os.name == "nt"` 时加载 `ctypes` Win32 入口，POSIX 不引入运行依赖。
- 只停 marker 记录的两个 owner（及其 launcher 对照的真正子进程）；不清理、不移动旧根/旧 marker/
  socket，保留为诊断证据。
- 已知边界（事实记录）：判据按 marker 的整秒精度比较，**同一秒内** pid 被复用的极小竞态仍在
  理论边界内（秒精度本身无法区分），但任何更晚一秒的新建进程都被排除；这是“按真实精度比较、
  不加余量”的最小合理判据。`started_at` 缺失（损坏记录）时 Windows 上按具名失败处理，不回收。
- `2026-12-02-windows-native-life-day-runtime-guards.md` 末尾“`_reclaim_previous_generation`
  在原生 Windows 拒绝”的缺口由本笔记关闭。
- readiness 超时本身（客体上 159/179s 的慢 CPU）不在本笔记范围：本改动没有放宽任何超时，也没有
  动 `nyairo_day` 的 ready/生命周期或随版 Hermes。

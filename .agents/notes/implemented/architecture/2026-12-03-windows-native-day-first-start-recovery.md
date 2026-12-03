# Windows 原生首次启动超时与首次准备中断恢复（2026-12-03）

## Problem

v0.9.2 候选在干净 Win11 x64（WSL 关闭）上首次进街区会永久起不来。桌面原生支路
对 `nyairo_day.py start` 用固定 45s deadline，而核心自己的准备流程允许：
Supply `CHILD_READY_TIMEOUT=60s`，serve `READY_TIMEOUT_SECONDS=90s`，之后还有
World/Body。慢盘上 45s 先杀掉 `start`，此时实例目录已经有
`logs/phone/run/world-package/supply`，但没有 `instance.json`；下一次
`_ensure_instance` 见到非空目录只回 `ROOT_NOT_EMPTY`，于是永远拒绝，街区再也打不开。

同时 `exec.CommandContext` 到期只杀直接子进程。`start` 已经 detach 出去的
Supply/serve 继续占着新实例目录和端点，变成孤儿，即使手工重试也会撞锁。

## Decision

两处最小修复，契约只加“本入口自己的半成品可恢复”，不放宽任何来源判定。

1. **桌面有界等待与整树回收**（`v05.go` / `native.go`）
   - `nativeDayStartTimeout(firstStart)`：首次 5 分钟，已存在实例的常规启动 2 分钟；
     覆盖 Supply 60s + serve 90s + World/Body 准备，并明显长于被替代的 45s。
   - 新增 `runNativePythonBounded`：直接 argv 调原生解释器，每 200ms 观察 abort，
     超时/关窗时用既有 `nativeKillProcessTree`（`taskkill /T /F /PID`）收掉整棵
     进程树，包括已 detach 的 owner。
   - 关键点：把 `cmd.Cancel` 置为 no-op、`cmd.WaitDelay=0`。否则 `CommandContext`
     在 ctx 到期时先杀父进程，`taskkill /T` 再按已死的 PID 找不到子进程，孙进程
     就被留成孤儿（回归测试实测复现过）。
   - start 失败/超时后的同根认领逻辑不变：启动前已有的同代 record+ready 属于外部
     入口时，本进程不认领、退出也不停它（`pre` / `preOK` / `nativeSameDayGeneration`）。

2. **核心首次准备事务标记与隔离**（`scripts/nyairo_day.py`）
   - 在 `<root>.nyairo-first-prepare.json`（root 同级的兄弟文件）记录
     `schema/root/pid/nonce/created_at/stage`；`demo.prepare_demo` 之前写入，
     完成准备后 stage 记为 `prepared`，成功后删除。
   - `_admit_prepare_root` 只在 Windows（`os.name == "nt"`）启用恢复；root 非空时
     读标记：标记必须属于该 root；记录 pid 仍活着 → `FIRST_PREPARE_IN_PROGRESS`；
     pid 已死 → 用 `os.replace` 把整棵目录原地移到唯一的同级
     `<name>.nyairo-interrupted-<UTC时间>-<nonce前8位>`，不删除、不覆盖、不逐字节
     改写；随后清除标记并允许重新准备。移动失败 → `FIRST_PREPARE_INTERRUPTED_BUSY`；
     连标记都写不下 → `FIRST_PREPARE_MARKER_FAILED`（宁可不准备，也不留无标记半成品）。
   - **没有标记的非空目录仍然 `ROOT_NOT_EMPTY`**，已有、外部、迁入、未知目录一律
     原样拒绝；恢复只认本入口显式写下的标记，不根据 `instance.json` 缺失或固定
     文件名推断来源。POSIX/WSL 分支不启用，旧契约不变。
   - 成功接手时输出里明确写出保留位置（“上次首次准备被中断，原目录已完整保留到：…”）。

## Alternatives considered

1. **保留 45s，遇到 `ROOT_NOT_EMPTY` 就清理目录**。最强理由：一处改动、用户无感。
   否决原因：核心无法区分“自己昨天被杀的半成品”和用户的真实目录；自动清理/覆盖
   会删掉不该删的东西，正是任务明令禁止的行为。
2. **只把等待调长，不做标记**。最强理由：改动更小。否决原因：进程仍可能被断电、
   任务管理器或关窗打断；没有所有权记录时，下一次只能永久拒绝，问题没解决。
3. **用固定文件名特征推断半成品来源**（缺 `instance.json` + 有 logs/supply 等）。
   最强理由：无需新文件。否决原因：任务明确禁止“只凭固定文件名推断来源”；
   恰恰是来源不明的目录最需要保护。
4. **原地清理/重置半成品目录**。最强理由：空间干净。否决原因：会销毁失败现场和
   用户材料；移到同级保留位置既让新实例继续，又保留原始日志供排查。
5. **超时后只杀直接子进程（现状）或让 `CommandContext` 处理**。最强理由：零新增。
   否决原因：实测会遗留 detach 的 Supply/serve，占住目录与端口，重试仍红。
6. **用 Job Object 统一管理子进程树**。最强理由：OS 级归属，回收最可靠。否决原因：
   需要额外创建/配置 job 与句柄继承，超出本次最小修复；既有 `taskkill /T /F`
   已被回归测试证明能收掉孙进程。
7. **桌面把内部预算传给核心（例如限制 Supply 等待）**。最强理由：从源头缩短。
   否决原因：那是在改核心的运行预算与 WSL 共用契约，超出“桌面启动等待”边界。

## Consequences

- 首次启动的等待上限与核心内部预算一致：首次 5 分钟、常规 2 分钟；关窗中止在
  200ms 轮询内返回（实测 <10s），并收掉整棵树，不把 detached owner 留成孤儿。
- 只有本入口写下标记、且标记进程已死的首次准备目录会被移开并重试；其余非空目录
  行为与以前一致（`ROOT_NOT_EMPTY`，内容不动）。被移开的目录保留在同级，不会自动
  清理，排查完需要手动删除。
- 代价：首次准备多一次兄弟标记文件写盘；中断恢复只在 Windows 原生入口启用。
  WSL/CLI 路径、`adopt`、迁移与网关逻辑未改。
- 已验证：桌面目标 Go 套件通过（`go test -run 'TestNative.*(Day|EarlyClose|Gateway)|TestV05Native|…'`）；
  核心 `tests/test_native_day_first_prepare_recovery.py` + `tests/test_nyairo_day_entry.py`
  19 passed；真实原生 Python 首次启动返回 `RUNNING`、`http=200`、`stop` 后端口关闭；
  注入“被中断的首次准备”后重试成功、原目录内容逐文件一致地出现在
  `day.nyairo-interrupted-*`；无标记非空目录仍 `ROOT_NOT_EMPTY` 且内容完全一致。
- 未验证：真实安装器整包在干净机上的首启；真实“准备中途被外部杀死”的时序复现
  （恢复路径用注入状态验证）；网关 120s 重试未改，也没有日志证明它属于同一预算问题。

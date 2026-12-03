# 原生 Windows World Owner 文件锁适配（2026-12-02）

## Problem

世界引擎（World/Body）的单写者语义此前只依赖 POSIX `flock`：

- `chiyo_bundle/world_journey.py` 的 `_lock`（旅程/暂停控制的状态锁）；
- `chiyo_bundle/world_runner.py` 的 `run_lease` / `probe_lease`（每 world_home 一个 run lease）；
- `components/world/scripts/world_living_skeleton.py` 的 `_world_lock`（`world_state.json.move.lock`）；
- `components/world/scripts/world_travel_delivery.py` 的 `_lock` / `_world_lock`（出行与投递状态）。

原生 Windows 上 `fcntl` 不存在，这些入口在 import 时把 `fcntl` 置为 `None`，实际走到
`raise ... lock unavailable`。结果：`chiyo_bundle.world_move_tool.move_handler` 的即时移动
（以及旅程 observe/advance）无法在 Windows 完成，世界状态无法被正式 owner 路径写入。

## Decision

在上述四个文件内各加一个最小本地 shim，保留 POSIX 分支不变，Windows 分支用
`msvcrt.locking` 对**同一锁文件的同一个字节**加排它锁：

- POSIX：`fcntl.flock(fd, LOCK_EX)`，与原行为一致。
- Windows：锁文件以 `"a+b"` 打开；若为空先写一个 `\0` 字节（`state_tx_guard.py` 既有做法），
  `seek(0)` 后 `msvcrt.locking(fd, LK_LOCK, 1)`。`LK_LOCK` 自身几十秒后会放弃，外层循环
  重试以得到真正的阻塞语义。释放用 `seek(0)` + `LK_UNLCK`。
- `world_runner` 的 lease 是**非阻塞**获取（`LOCK_EX|LOCK_NB` / `LK_NBLCK`），已被占用立即
  `RUN_LEASE_HELD`，不等待。`probe_lease` 在 Windows 上用可写句柄；若锁文件为空则判 `free`
  且不写盘，保持“只读探测不创建/不修改”的既有契约。

锁文件名、锁序（journey → world → travel）、单写者语义、同用户访问边界均未改变；没有新增
依赖，也没有降级权限。

## Alternatives considered

1. **抽一个跨包共享的锁模块**（例如放进 `chiyo_bundle/` 供 components 脚本 import）。
   最强理由：消除四份重复 shim。否决原因：components/world/scripts 既有“扁平脚本导入”回退，
   反向依赖 `chiyo_bundle` 会引入新的导入耦合与部署假设；仓库已有先例
   （`state_tx_guard.py`、`life_local_contact.py`）就是各文件自带双后端实现，跟随现状风险最低。
2. **用一个假的 `fcntl` 兼容层统一注入**。最强理由：调用点零改动。否决原因：会掩盖两个后端
   在可重入、阻塞/超时和句柄生命周期上的真实差异，容易把“拿不到锁”误当成成功。
3. **把 World/Body owner socket 也一并迁到 Windows**（TCP + 放弃 peer 凭证）。最强理由：能直连
   桌面现有的 owner/HTTP 读取路径。否决原因：本机 Python 3.13 实测 `socket.AF_UNIX` 与
   `socket.SO_PEERCRED` 均不存在（`hasattr` 为 False），`world_body_service` 还直接调用
   `os.geteuid()`；换成 TCP 等于改变同用户授权语义，属于需监工/用户拍板的授权设计决定，
   本次不做。

## Consequences

- 原生 Windows 已验证：`world_read_service.initialize` 建世界 → `world_move_tool.move_handler`
  即时移动到 `convenience_store`（走 `nearby_street`，revision 1→3）→ 新进程重启后读回仍在
  便利店；`run_lease` 跨进程表现为 held → 第二个 writer 被拒 → 释放后 free → 可重新获取。
- POSIX 分支代码与锁文件命名未变，Windows 句柄级字节锁像 `flock` 在不同 fd 上一样**非重入**，
  现有“journey → world → travel 不递归取同锁”的锁序约束仍然成立。
- 后续进展：World/Body owner 的读取服务已用本机命名管道 + SID 校验在原生 Windows 打通，
  手机/日常 HTTP 仍停在 Life Supply 的 POSIX 依赖上。见
  `2026-12-02-windows-native-day-owner-ipc.md`。
- 复跑入口：`tests/test_windows_world_locks.py`（锁 + 真实移动持久化）；
  冒烟脚本与档案在父目录 `work/nyairo-windows-smoke/`（`world_smoke.py`、`run_lease.sh`）。

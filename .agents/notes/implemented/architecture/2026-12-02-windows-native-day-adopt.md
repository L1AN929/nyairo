# 原生 Windows Day 旧档导入绑定入口（2026-12-02）

## Problem

v0.9.2 的日常实例在 WSL 里已经跑出了真实旧档：M0 证据、controls、外部删除授权
（authority + floor）和 world_state 都在，位置停在 cafe（吧台区）。迁移到原生 Windows 后，
这些目录只能作为**离线快照**存在：

- `nyairo_day.py start` 只接受空的、或本入口自己管理的根；普通非空目录一律 `ROOT_NOT_EMPTY`，
  不会去接管一个来源不明的旧根。
- 旧快照里的 `one-day/instance.json` 还记着 WSL 绝对路径（`/tmp/nyairo-wsl/...`），
  进程、端点、授权都只对旧环境成立，不能直接拿来启动。
- 已有的 `_ensure_instance` 能初始化一个全新的本入口实例（`demo.prepare_demo` +
  `phone_life.enable_instance_memory`），但没有“把已验证旧档灌进这个新实例”的显式入口。

结果是：原生 Windows 日常服务没有一条**明确授权、可复核**的路，把旧 cafe 位置和记忆治理链
接续到一个全新的原生实例上。

## Decision

`scripts/nyairo_day.py` 增加一个显式 CLI 子命令 `adopt`：

```bash
nyairo_day.py adopt --source <已冻结旧档根> --target <全新目标根> \
  --world-package <世界包目录> [--memory-authority <authority.db>] --json
```

源、目标、世界包三项都必填，不做默认猜测。落地事实：

1. **先验源，后写目标**。`_adopt_source_volumes` 把快照当只读证据检查：
   - 必需卷：evidence.db、controls.db、authority.db、`authority.db.floor.json`、
     world_state.json、world_timeline.json；缺一即 `ADOPT_SOURCE_MISSING:<label>`。
   - 任一 DB 旁出现 `-wal`/`-shm` → `ADOPT_SOURCE_NOT_FROZEN:<label><suffix>`。
   - 源根还有 `run/nyairo-day.json` 且状态 RUNNING → `ADOPT_SOURCE_MAY_BE_RUNNING`。
   - `--world-package` 经 `demo.resolve_world_package` + `demo.world_package_identity` 解析，
     `world_id` 必须与源 `world_state.world_id` 一致，否则 `ADOPT_WORLD_ID_MISMATCH`；
     源缺 `location.place_id` → `ADOPT_WORLD_LOCATION_MISSING`。
   - owner 从源 `one-day/instance.json` 的 `NYA02_MEMORY_SUBJECT` 读出（默认 `chiyo`），
     非法则 `ADOPT_MEMORY_OWNER_INVALID`。
   - 用 `phone_life.check_memory`（只读、`mode=ro&immutable=1`）对源卷做完整校验：
     DB 完整性、M0 表、`life_outcomes`、controls 投影、authority 链与 floor；
     非 READY → `ADOPT_MEMORY_UNHEALTHY:<reason>`。
2. **目标必须是全新的**。运行中 → `ADOPT_TARGET_RUNNING`；已是本入口实例 →
   `ADOPT_TARGET_EXISTS`；非空 → `ADOPT_TARGET_NOT_EMPTY`；存在但不是目录 →
   `ADOPT_TARGET_NOT_A_DIRECTORY`。通过后才调用既有 `_ensure_instance` 准备目标
   （显式传入同一个 world package，`authority` 可显式指定），失败 →
   `ADOPT_TARGET_PREPARE_FAILED`。
3. **只信目标自己的绑定**。准备完成后重新读目标 `one-day/instance.json` 的 environment，
   要求 DB / controls / authority / world_home 齐全；目标 world_id 与包一致
   （`ADOPT_TARGET_WORLD_MISMATCH`），owner 与源一致（`ADOPT_MEMORY_OWNER_MISMATCH`）。
   路径安全：evidence/controls/world_home 必须在目标内，authority（及 floor）必须在
   目标外、也在源外；否则 `ADOPT_BINDING_OUTSIDE_TARGET:<label>`。
4. **按目标自己的路径恢复原卷**。把已验证的 evidence、controls、authority、floor、
   world_state、world_timeline 复制到目标绑定位置（先写 `.adopt-<pid>.tmp` 再
   `os.replace`；目标侧 `-wal`/`-shm` 先清掉），失败 → `ADOPT_RESTORE_FAILED`。
5. **恢复后复验**。再次对目标 environment 跑 `phone_life.check_memory`，必须 READY，
   否则 `ADOPT_VERIFY_FAILED:<reason>`；并重读目标 world_state，核对 world_id 与
   `location.place_id`。成功返回 `schema=nyairo.day.adopt.v1`、`status=ADOPTED`、
   `llm_calls=0` 和恢复清单。
6. **不产生兼容层**：不新增持久化格式，不改 `start`/请求协议/安全语义，不改 Linux 行为；
   旧 WSL 的绝对路径、进程、端点、授权一律不进入目标绑定。源目录只读，失败/中断时
   源保持原样（目标已存在的实际实例也不会被覆盖）。

验收实跑（`../nyairo-native-adopt-smoke/`）：`../nyairo-parent-wsl-ready` →
`profile-01`，读回 `place_id=cafe / area_id=bar / revision=5`；M0 1 行（R7 文本）、
controls 2 表、authority seq 0 + GENESIS digest、floor 与 head 一致；
`/api/phone/memory` 为 `READY/BOUND_READY_READONLY_VERIFIED`、`recall_ready=true`、
owner chiyo；`/api/phone/memory/experiences` 返回 1 条旧记忆。正常 `stop` 后重启，以上
全部保持。重复导入返回 `ADOPT_TARGET_EXISTS`，66 个文件的清单不变。普通非空未知根
`start` 仍返回 `ROOT_NOT_EMPTY`，文件原位未动。

同一交付里修掉了父级复验稳定复现的生命周期红：`OwnerSupplyProcessTests
.test_start_stop_restart_same_root` 在 Windows 上因 `Popen.terminate()`
（`TerminateProcess`）后子进程句柄尚未释放，`TemporaryDirectory.cleanup()` 偶发
`WinError 32`。判定为**测试夹具收尾时序**，不是生产锁泄漏（下一进程已能拿到 epoch 2）。
在 `tests/test_windows_supply_pipe.py` 增加 `_cleanup_temporary_directory`：有限时间
（15s）内重试清理，超时仍抛 `PermissionError`，不吞异常、不跳过测试。

## Alternatives considered

1. **给 `start` 加“识别旧根并原地接管”**。最强理由：用户不学新命令，旧根直接可用。
   否决原因：那会把普通启动变成隐式迁移，来源不明的非空根也可能被接管，违背
   “不猜默认、不覆盖现有实例”的安全语义；显式 `adopt` 才能把授权和边界说清。
2. **复制整个旧根，再在副本里改 WSL 绝对路径**。最强理由：最接近原样保留。
   否决原因：副本里会带入旧进程/端点/密钥配置，且需要在原地改写绑定文件，失败时
   语义不清；本方案只恢复六个已验证卷，其余目标绑定由本入口自己生成。
3. **新增一份“迁移清单/中间格式”记录来源与校验和**。最强理由：便于审计和回滚。
   否决原因：任务明确不新增持久化格式；`adopt` 的 JSON 报告和既有 `check_memory`
   已能证明来源、目标与治理链状态。
4. **世界包不填，沿用源 world_state 的 world_id 自动找包**。最强理由：少一个参数。
   否决原因：世界包是“显式给出”的授权项；自动按 id 猜包会在同名/多包时静默选错，
   本入口要求 `--world-package` 必填并核对 world_id。
5. **测试里捕获并忽略 `WinError 32`，或把该用例标记 skip**。最强理由：立刻变绿。
   否决原因：任务明令禁止吞 `WinError` 或跳过测试；那会把真实的孩子进程回收问题
   藏起来。有限重试 + 超时再抛，既面对时序事实，也不会把锁泄漏伪装成偶发。
6. **延长 `terminate()` 后的固定 `sleep`**。最强理由：改动最小。否决原因：固定等待
   在慢机器上仍可能不够、在快机器上白等；轮询到可清理为止更贴合“句柄何时释放”的事实。

## Consequences

- 旧档接续变成一条可复核的命令：先验源、再建新目标、按目标路径恢复、恢复后复验；
  任何一步不满足都带具名 reason 拒绝，不写目标、不碰源。
- 目标绑定完全由本入口生成，旧 WSL 路径/进程/授权不会生效；普通 `start` 的行为不变。
- 代价：`adopt` 要求源是冻结快照（不能有 `-wal`/`-shm`、不能记录 RUNNING），
  在线热迁移不在本入口范围内。
- 记忆**召回层**（真实模型召回一轮）未在本交付实跑；已验证的是只读治理链
  （`check_memory`）与 `/api/phone/memory/experiences` 的投影读回。
- 测试夹具的清理窗口从“立即”变成“最长 15s 轮询”，只影响 Windows 下硬停子进程的
  临时目录收尾；生产锁/停服逻辑未改。

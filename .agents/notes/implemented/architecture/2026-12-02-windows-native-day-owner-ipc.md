# 原生 Windows 日常服务与同用户 owner IPC（2026-12-02）

## Problem

桌面 `/api/phone/*` 读 World/Body 与日常状态，最终都落到本机 owner 端点上。POSIX 上这些端点是
`AF_UNIX` socket，同用户授权靠 `SO_PEERCRED`，进程身份靠 `os.geteuid()`；原生 Windows 这三样
都没有。实测的失败顺序是：

1. `scripts/nyairo_day.py start` 先在 `PLATFORM_UNSUPPORTED` 平台门拒绝；
2. 放开平台门后，`components/phone/demo.py` 的 `_supply_child` / `_instance_payload` /
   `serve_instance` 直接调用 `os.geteuid()`，抛 `AttributeError`；
3. `world_body_service` 在 import 时求值 `GATEWAY_ALLOWED_PEER_UID = os.geteuid()`，同样抛错；
4. 实际的 World/Body 链路还会 import `fcntl`（`world_body_authority`、`world_action_resolver`、
   `world_body_substrate`、`world_execution_ledger`、registry/lifecycle、`body_runtime` 等）；
5. 再往后，真正拦住日常服务的是 Life Supply：`lifesupply/fencing.py` 无条件 `import fcntl`，
   且其 socket server 用 `SO_PEERCRED` + uid 做调用者认证。

要求是：同用户、单写者、关闭/故障默认拒绝、不引入 TCP fallback、不放宽授权、不改 HTTP/域数据格式、
不改服务端契约。请求体里的身份字段一律不可信。

## Decision

### 1. Windows owner transport = 本机命名管道

新增 `components/world/service/win_owner_pipe.py`，把同一个 socket 路径确定性地投影成管道名：

```
name = "\\\\.\\pipe\\nyairo-" + sha256(normcase(abspath(path)))[:32]
```

配置里仍保存 `gateway.sock` / `control.sock` 路径，schema 不变；服务端与所有客户端用同一函数
推导管道名。安全属性：

- DACL 只授予**当前进程用户 SID** 的 `GENERIC_READ | GENERIC_WRITE`，不授予 Everyone /
  ANONYMOUS / NETWORK；
- 管道模式带 `PIPE_REJECT_REMOTE_CLIENTS`，远程客户端无法连接；
- 首个实例用 `FILE_FLAG_FIRST_PIPE_INSTANCE`（`0x00080000`，pywin32 未导出该常量），
  第二个写者由内核直接拒绝（`PipeAlreadyLive`）；
- 服务端先从管道读**有上限的一帧**，再 `ImpersonateNamedPipeClient`，用
  `OpenThreadToken(TokenUser)` 取 SID 与本进程 SID 比较，`finally` 一律 `RevertToSelf`。
  读失败、拿不到 token、SID 不一致都是拒绝；请求体从不参与身份判定；
- framing 与 POSIX 相同：UTF-8 + 换行，请求上限 64 KiB；超限返回明确的
  `{"ok": false, "error": "request_too_large"}`。

`WorldBodyService.serve()` 在 `os.name == "nt"` 时走 `_serve_windows`，admin/gateway 两个
surface 各起一个 accept 线程，dispatch 仍复用 `_dispatch_raw`。同步 `ConnectNamedPipe` 无法
靠“从别的线程 CloseHandle”取消，停止时用一次本机客户端连接唤醒 accept 线程，再关闭实例；
已连接的排队实例由服务端统一关闭。

`WorldBodyClient`、`phone/service.py::_one_line`、`world_phone_world` / `world_phone_shopping`
的 `_gateway_call` 在 Windows 分支改走 `win_owner_pipe.call`；POSIX 分支原样保留。

### 2. 本地身份与绑定文档

`win_owner_pipe.local_owner_uid()`：POSIX 返回 `os.getuid()`；Windows 返回当前用户 SID 的
SHA-256 前 4 字节（高位清零，保证非 0）。它是稳定的整数投影，同一用户的所有进程相同，不同用户
不同，binding 文档类型不变。`demo._instance_payload`、`serve_instance` 的 owner 校验、
`world_body_service` 的 local-owner binding 都用它。

### 3. 日常入口的 Windows 进程语义

- `cmd_start` 的平台门改为接受 `posix` / `nt`；
- `_pid_alive` 在 Windows 用 `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` +
  `GetExitCodeProcess == STILL_ACTIVE`，**不使用** `os.kill(pid, 0)`（Windows 上那是
  `TerminateProcess`）；
- 停止不再按 pid 发信号：每次 start 生成随机 nonce，写入服务记录并传给子进程；
  `cmd_stop` 先核对 ready 文件里的 pid + nonce，再写 `run/nyairo-day.stop.json`；
  serve 进程内的 watcher 看到匹配的 pid + nonce 才 `stop.set()`，走与 Ctrl-C 相同的
  `finally`（关 HTTP、停子 owner）。旧记录、pid 复用、外来进程都只得到 `STOP_REFUSED`。
  POSIX 的 SIGTERM 路径未改。

### 4. 最小文件锁适配

给真正命中的 World/Body 模块加与既有 `world_runner` 相同的双后端 shim：POSIX 保持
`fcntl.flock`，Windows 用 `msvcrt.locking`。锁文件为空时写 `\0`。涉及：
`world_body_authority`、`world_action_resolver`、`world_body_substrate`、
`world_execution_ledger`、`world_action_authorization`（service 与 bridge 两份）、
`bridge/world_action_lifecycle`、`body_runtime`、`body_consequence`、`body_observation`；
`bridge/world_self_maintenance` 的未使用 `import fcntl` 删除。锁名、锁序、单写者语义不变。

Windows 的字节范围锁是**强制锁**，因此“锁数据文件本身”这一步在实测中站不住：
`AuthorizationRegistry._Lock` 锁住 registry 的字节 0 后，同一进程/其它进程的
`read_text()` 立刻 `PermissionError`；且锁句柄打开期间 `os.replace(tmp, registry)` 在
Windows 上直接 `WinError 5`，两者叠加使真实街区动作报
`AUTHORIZATION_REGISTRY_UNAVAILABLE`。落地方案：Windows 上把 `_Lock` 的目标改成同目录的
`<registry>.json.lock`，数据文件本身不再被锁；POSIX 继续锁 registry 本身（advisory，不影响
并发读）。两份 `world_action_authorization.py`（service / bridge）同一处理。这两个副本共享
同一个 sibling 锁文件，所以即使进程内 `import` 解析到 bridge 副本，issue 与 consume 仍在同一把
锁上串行。Life Supply 的 `WriterFence` 反过来必须锁**数据文件**（fence 状态要能被对端读），
所以它把 Windows 锁放在 1 MiB 偏移，避开 JSON 内容。

### 5. Life Supply 的同用户服务端与全部客户端

Supply 仍是独立 owner、独立 SQLite 库、三个 `WriterFence`；只换传输与身份投影，不换授权：

- `lifesupply/win_transport.py`：迟加载 `components/world/service/win_owner_pipe.py`，对 Supply
  暴露 `transport()` 与 `local_owner_uid()`，不让 Supply 包依赖 phone/world 的 import 布局。
- `lifesupply/service/win_pipe_server.py`：`LifeSupplyPipeServer` 与 socket server 同契约
  （`serve_forever` / `server_close` / `drain` / `inflight_requests`）。每个连接先读一帧
  （`read_request`，64 KiB 上限），再 `verify_client_identity` 核验模拟令牌 SID；`peer_uid`
  只来自 `local_owner_uid()`。请求体中的 `actor_uid`/`uid` 仍按原语义拒绝。
- `life_supply.py` 把解码/分派提取为模块级 `answer_wire_request(...)`，socket handler 与
  pipe server 共用同一载荷上限和拒绝语义（含 album 8 MiB 例外）。Windows 上
  `socketserver.ThreadingUnixStreamServer` 不存在，`LifeSupplySocketServer` 用占位基类在实例化
  时明确抛 `AF_UNIX_UNAVAILABLE`，POSIX 行为不变。
- 客户端全部按 `os.name == "nt"` 分支走 `win_transport().call(...)`，POSIX 保留原 `AF_UNIX`
  代码：`one_day_life.supply_call`、`life_artifact_port`、`phone/album.py`、
  `life_supply_candidate_source`、`lifesupply/service/cli.py`。绝对路径校验在 Windows 接受
  `os.path.isabs`（`D:/...`），POSIX 仍要求 `/` 前缀。
- `scripts/phone.py cmd_owner_supply` 在 Windows 启动 `LifeSupplyPipeServer`，跳过“socket 路径
  已存在”的拒绝（管道由内核命名）；`phone/service.py` 的健康检查改看“端点是否存在”
  （socket 文件或命名管道），不再只 `Path.exists()`。

配套平台垫片：`components/life/scripts/win_file_lock.py`（四个 Life 模块的 `flock` 调用点）、
`components/native/src/app/file_lock.py`（Memory `evidence.py` / `session.py`），POSIX 仍用
`fcntl.flock`；Windows 用 `msvcrt.locking`，共享锁按独占处理（更严，不更松），竞争映射为
`OSError(EACCES)`。`session.py` 的目录 fsync 仅在 `os.O_DIRECTORY` 存在时执行。

## Alternatives considered

1. **Windows 上回退到 TCP loopback，身份放 JSON 字段**。最强理由：改动最小、跨平台调试方便，
   现有 HTTP 服务也能直接连。否决原因：任何本机进程都能连，身份来自请求体，等于换了同用户授权
   语义；任务明令禁止 TCP fallback 与信任 JSON 身份。
2. **继续用 `socket.AF_UNIX` + 自建 peer 认证**。最强理由：代码路径最接近 POSIX。否决原因：
   本机 Python 3.13 实测 `AF_UNIX` 可用但 `SO_PEERCRED` 不存在，Windows 的 AF_UNIX 也不提供
   对端 token；只能再发明一套认证，等于同一件事做得更差。
3. **把 `win_owner_pipe.py` 抽成公共包，或把管道代码复制进 Supply**。最强理由：前者避免
   Supply 依赖 `components/world/service`，后者连 import 布局都不用管。否决原因：抽公共包要动
   上一波已验证的模块与所有 import 点，复制则会出现两份安全关键代码；最终用
   `lifesupply/win_transport.py` 迟加载原模块，只做路径桥接，密码学与 DACL 逻辑仍只有一份。
4. **Supply 继续走 `AF_UNIX`，由 Windows 侧另起 WSL/桥接进程**。最强理由：`SO_PEERCRED`
   语义原样保留。否决原因：等于在用户机器上再引入一个运行平台和跨系统转发，日常入口不再是
   单进程树；且任务要求原生 Windows，不引入新服务。**具名阻碍**：本机 Python 3.13
   `socket.AF_UNIX` 为 False，`socketserver.ThreadingUnixStreamServer` 直接不存在。
5. **用 `CancelIoEx` / `CancelSynchronousIo` 取消监听中的 `ConnectNamedPipe`**。最强理由：
   不需要伪造一次客户端连接。否决原因：pywin32 未导出 `CancelIoEx`；`CancelIoEx` 只取消异步
   I/O，而这里是同步 `ConnectNamedPipe`，需要 `CancelSynchronousIo` 按线程取消，复杂且依赖
   线程原生 id。唤醒客户端只用现有 `CreateFile`，更小且可验证。

## Consequences

- 原生 Windows 已验证真实 World/Body owner：`WorldBodyService.startup()` → `serve()`（命名
  管道）→ 真实 `WorldBodyClient.get_status()` / `get_body_signals()` 成功；停止后同一管道名可
  被重新绑定（重启恢复）。同 SID 往返、SID 不匹配拒绝、身份获取失败拒绝、64 KiB 超限请求、
  第二写者拒绝均有测试覆盖。见 `tests/test_windows_owner_pipe.py`（7 条全绿）。
- Supply 移植后，原生 Windows 的完整日常链已实测打通（隔离根
  `work/nyairo-native-supply-smoke/profile-01`）：`nyairo_day.py start` 返回 `RUNNING`；
  Supply、World 两个子进程与 phone HTTP 同进程树；`/api/phone/state` 的 body/world/wallet
  均为 `available`；`GET /api/phone/world` 读出真实地点（`home/bedroom` → `home` →
  `street_1` 浪打道）；带 CSRF 的 `POST /api/phone/world/actions` 合法 MOVE 依次返回
  `applied`，travel 由 owner tick 结算到 `street_1`；停止后 3 个 pid 全部退出、3831 端口释放；
  同一档案重启后 `GET /api/phone/world` 仍在 `street_1`（revision 3），并再次接受 MOVE
  `street_2`（`applied`）。`status` 显示 `RUNNING`，`stop` 返回 `STOPPED` 且 `exit=0`。
- `tests/test_windows_supply_pipe.py` 新增 6 条真实 Windows 回归：单写者 fence 且状态可读、
  health 往返、请求体身份字段被拒、线路上限由 `answer_wire_request` 统一执行、干净停止释放
  管道与两把 fence、真实 `scripts/phone.py owner-supply` 子进程启动/停止/重启（epoch 2）。
  与既有 19 条 Windows 用例一起复跑全绿。POSIX 侧在 WSL（`Nyairo092-Upgrade`）用
  `PYTHONPATH=components/supply` 跑了 `test_service_socket` + `test_recovery_and_fencing`
  （18 条）全绿，确认 `answer_wire_request` 重构与 fence 后端选择没有改坏 Unix 路径。
- POSIX 分支只增加了 `fcntl`/`msvcrt` 选择与 `os.name` 判断；`flock` 的加锁点、锁文件、锁序
  未变。Linux 路径本轮未执行。
- Windows 上 serve 进程被外部强杀时，`demo.ChildService.stop()` 仍走 `TerminateProcess`；
  World/Body 服务自身的 `shutdown()`（释放 authority lease、落 Body 状态）只在正常停止路径
  执行。这一差异在 Supply 打通后还需用真实日常服务复验。
- 仍明确未移植、保持 fail-closed 的 Windows 面：`phone/capability.py` 与
  `phone/operator_stop.py` 的凭据锁仍 `os.name == "nt" → None`，serve 记录如实写
  `UNAVAILABLE_LOCK_HELD`（私有日记与 operator-stop 凭据在 Windows 不可用，不放宽）；
  `experience_continuity` 仍要求 `fcntl`（当前 MOVE/日常链未命中）；`bridge/world_action_lifecycle`
  的数据文件锁尚未按 registry 的方式迁到 sibling 锁（单用户顺序流未命中，并发读者仍有
  Windows 强制锁风险）。这三项需另开任务或授权后再做。
- 复跑入口：`python -X utf8 -m unittest tests.test_windows_owner_pipe
  tests.test_windows_runtime tests.test_windows_world_locks tests.test_windows_supply_pipe`；
  真实日常链命令与输出在父目录 `work/nyairo-native-supply-smoke/`（`01`–`07` 的
  start/stop 记录），`git diff --check` 通过。

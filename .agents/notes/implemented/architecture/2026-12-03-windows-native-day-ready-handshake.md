# Windows 原生 Day 启动握手（ready/record 身份 + 轻量真实 HTTP）

## Problem

v0.9.2 候选包在干净 Win11 客体上，Day 首次启动和同根重启都曾出现：Supply / World
owner 已起、子进程日志已写 on_ready、端口也在监听，但 `start` 的等待探测没有返回，
随后桌面按 2 分钟上限回收进程。根因是 Windows 的就绪判断只轮询
`GET /api/phone/state`：冷启动第一次 `state` 实测 3.25s，开机/桌面业务并发时 8s 也
可能拿不到，而 `_wait_ready` 的每次探测上限就是 8s。更一般地，仅凭“端口能连”“ready
文件存在”也无法证明是**本次**启动的服务：空文件、旧 nonce、端口上别的 HTTP 服务都会
被误判成就绪。

## Decision

核心 `scripts/nyairo_day.py` 的 Windows 启动握手改为“身份 + 轻量真实应答”两段：

1. **身份**：`_on_ready` 写 ready 时补上 `root`（其余已有 `schema/pid/port/nonce`）。
   新增 `_ready_generation(root, port, nonce)`：ready 与 runtime record 必须同为本次
   `schema`、同 root、同 port、同 nonce，且两文件里的 `pid` 一致、该 PID 是活进程。
   Windows 安装版 venv 记录的是实际 serve PID，`Popen` 句柄可能是启动器，因此一律以
   ready/record 里的真实 serve PID 判活，不假定与 `Popen.pid` 相等，也不以文件存在
   代替活身份。
2. **真实应答**：新增 `_http_head_ok(port, "/")`，用既有静态路由 `HEAD /`
   （`components/phone/server.py` 的 `STATIC_FILES` + `HEAD` 分发，已支持）向本机
   取一次真实 HTTP 2xx。实现用裸 `http.client.HTTPConnection` 直连 `127.0.0.1`，
   **不读代理设置、不跟随跳转**（`urllib.request.urlopen` 默认会跟随 3xx 且取代理），
   不读正文。除 2xx 外还要求响应头 `Server` 以既有 `PhoneRequestHandler` 身份
   `chiyo-phone/0.4` 开头（允许后随 Python 默认版本），否则同端口任意 HTTP 200/3xx
   仍会被拒；公开 HTTP 契约未改。

`_wait_ready` 的 Windows 分支只在这两项同时成立时返回就绪；每次 `HEAD` 仍受
`WINDOWS_READY_PROBE_SECONDS` 与总 `READY_TIMEOUT_SECONDS=90s` 双重约束。它坚持本次
启动的 nonce，且 ready 必须带本次 `root`；若被拉起的子进程已退出，即便握手碰巧通过
也不算就绪（避免 race）。POSIX 分支和 `_record_running` 的 POSIX 路径恢复原样：
仍是 record 活 PID + 1.5s `/state` 探测，不依赖 ready 文件。`_record_running`（start/
status 识别“已在运行”）只在 Windows 上改用同一身份 + `HEAD /`，避免把旧 record 或同
端口的别的服务认成本代。

旧候选写下的 ready v1 没有 `root`。仅 `_record_running` 这条读取入口接纳缺少
`ready.root`，且前提是 runtime record 的 root 正确、两文件 schema/PID/活性/nonce/port
严格相符、`HEAD` 合法；`ready.root` 明确不同仍拒绝。`_wait_ready` 不接纳缺 root
的 ready（新启动必须写自己的 root）。不升级持久格式、不做迁移。

桌面侧无需改：`native.go` 的 `nativeDayReadyOwned` / `nativeSameDayGeneration` 已用
record(pid, stop_nonce) + ready(pid, nonce) 核对代次，`ensureNativeDayStart` 在启动前
记 `pre`、启动后同代则判定为外部入口并“不认领、退出也不停”，`nativeDayRecordAlive`
也明确按 record 的 root 而不是解释器映像判断。实测同根重启 5s、首次 6s，远低于既有
2 分钟（常规）/ 5 分钟（首次）上限，没有证明需要调整桌面总期限。

## Alternatives considered

1. **只把 `/state` 的单次探测再加长（例如 15s/30s）**。最强理由：一处常量、改动最小，
   且 3.25s 的实测确实能被覆盖。否决原因：每次启动仍要重建昂贵业务状态投影，开机
   并发时没有上界；而且它只证明“有个服务答话了”，不证明是本次启动的那一代。
2. **以 ready 文件存在即视为就绪**。最强理由：最简单，不碰 HTTP。否决原因：任务明确
   要求空文件、旧 nonce、别的 HTTP 服务都不能误报；文件存在既不能证明活进程，也不能
   证明端口属于本实例。
3. **新增一个专用健康路由（如 `/api/day/ready`）**。最强理由：语义最直接、可带 token。
   否决原因：那是在改对外 HTTP 契约；任务要求保持既有公开接口，而 `HEAD /` 已经存在、
   由同一 handler 分发，正好满足“轻量真实应答”。
4. **让桌面按 venv 解释器路径独立匹配 serve 进程**。最强理由：桌面自己就能确认进程
   归属。否决原因：Windows 的 venv `python.exe` 是启动器，真正的 serve 映像可能是基础
   解释器路径，按 venv 路径比对会永远失败；桌面现有代码已按 record 的 root + nonce
   判断，核心现在又自己核对真实 serve PID，重复且更脆。
5. **缩短桌面 2 分钟重启上限来“逼”启动更快**。最强理由：用户等待更短。否决原因：
   没有证据表明握手本身吃掉了这个预算；相反新握手比旧的 8s `/state` 更快（实测 5–6s
   就绪），缩短只会把慢盘上的合法启动误杀。

## Consequences

- Windows 冷启动/同根重启不再依赖慢的 `/state` 投影；本机实测首次 6s、同根重启 5s
  返回 `服务就绪`，随后 `GET /api/phone/state` 真实 200。`stop` 后端口关闭、ready 文件
  被本进程移除。
- 阴性覆盖：stale nonce、root/port/pid 不一致、ready/record 不可读、PID 已死、
  “端口能连但不是有效 HTTP”、外来 `Server` 的 200、以及 302 指向的跳转目标（不被请求）
  都不会判定就绪；旧 ready v1 缺 `root` 只被 `_record_running` 接纳、`_wait_ready`
  仍严格，POSIX `_record_running` 不依赖 ready；这些写进了
  `tests/test_nyairo_day_entry.py` 的小回归。
- 每次启动多读两个小 JSON、发一次 `HEAD /`；不再为就绪判断重建业务状态。POSIX/WSL、
  状态 API、profile 契约、迁移与既有 HTTP 公开接口未改。
- 未验证：真实安装器整包在干净客体上的首启（父级另做无 WSL 实体基线）；关窗恰好落在
  `_on_ready` 写盘与 `HEAD` 之间的极窄时序（由桌面的 `waitNativeDayReady` 与 2/5 分钟
  有界回收兜底）。

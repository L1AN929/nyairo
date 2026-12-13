# 共享架借物：延期请求与明确回应

借用方通过既有 `shared_shelf_loan / request_extension`（包括 matter 的 `request_loan_extension` 入口）只提交请求。原 loan 行内的 `extension_request` 保存 request ID、loan ID、原期限、申请时刻、理由和小时数；`pending` 不改变期限、extension count、实物 custody 或好感。旧记录不需要迁移，缺字段投影为 `not_requested`。

出借方经同一个 neighborhood action 提交 `operation=respond_extension`、`request_id` 和 `response=accept|decline`，可信 `actor_side=partner` 才能回应主体的活跃借物。接受按 `max(原期限, 回应时刻) + 申请小时数` 更新同一 loan 一次；拒绝只记录 `declined`，不改期限。既有 operation key 重放不写；不同 key 的二次回应、旧 request ID、已归还/重借或期限发生变化的请求均拒绝。借还和物件归属仍走原交接机制。

普通日常候选对 12 小时内到期（含已过期）、尚无请求的主体借物提供一个可选申请，统一申请 24 小时。只收集、运行 tick、构造选择事件都不会提交；只有选中并结算才落账。已回应后不自动再催问，显式入口仍可提出下一次请求。候选绑定 loan identity，不按名称、类别或特定 ID 分支。

手机世界屏共用既有 neighborhood GET，显示申请状态、原/当前归还时间、理由和申请时长；只有有效出借方视角且可写时显示同意/拒绝按钮，点击沿既有 POST、CSRF 和 operation key 路径提交。读取和渲染不写，也不替借用方提出申请。

期限只由 v0.4 loan owner 持有。matter 对同一活跃 loan 的 `loan_meta` 只读对齐期限、count 和状态，不增加 request ledger，不为请求或回应重写实物文件。磁盘上的旧 matter metadata 是历史快照；正式 matter 读取/扫描从 owner 得到当前事实。这样避免两个文件的期限提交窗口及相反的跨 owner 锁顺序；不是对任意旧物理账本失配做迁移或修复。

## 验证与限制

指定 Python 链使用临时隔离实例、真实 owner/phone/daily entry、受控选择和新的 Python interpreter 重建；`folding_gauge`（量规）与 `clip_bundle`（夹子）配置沿同一路径验证，前者接受、后者拒绝。包含请求/tick/纯读不写、pending 跨重建、custody/affect 不变、重复/陈旧回应、归还再借、legacy 与 matter 请求入口。Node 定向测试用真实视图/渲染/点击函数和传输替身检查两件物品，不启动浏览器或服务。

最终验收结果见同批[决策笔记](../../.agents/notes/implemented/feature/2026-12-12-shared-loan-extension-negotiation.md)。测试明确控制主体选择和出借方回答，不证明自然模型会申请或自主回应；不覆盖真实服务并发、kill/crash、浏览器、产品实例或真实模型。

# 0005 · 确立零业务硬编码的「原生通知唤醒 + 一屏通用拍板器 + 时间线自学习 + 手机虚拟屏执行」架构

- 状态：proposed（待维护者批准 Spec 并完成服务端闸门、一屏拍板器快应用与真机虚拟屏闭环验收后转 accepted）
- 日期：2026-12-12
- 关联条款：OBJ-001～OBJ-004、LRN-001～LRN-003、NTF-001～NTF-004、VIS-001～VIS-004、INT-001～INT-003、HLT-001～HLT-002、LNK-001～LNK-003、SEC-001～SEC-003、TST-001～TST-003
- supersedes：部分取代 [0001](0001-dual-layer-watchface-and-quickapp.md)（退役 Lua 表盘，保留单屏快应用与原生通知协同）、部分取代 [0002](0002-unified-character-and-glass-ui.md)（保留 `432×514` 星夜瓷白与统一角色立绘，裁剪 2×2 健康卡与固定双键）、取代 [0003](0003-light-care-and-shortcut-boundaries.md)（以零硬编码通用拍板器取代固定“饿了/提醒”按钮与提醒列表）、部分取代 [0004](0004-network-topology-and-plugin-contracts.md)（保留 `:2237` Tailnet 窄端点与 `mi_health` 公开契约，升级为中立的 `/pad` + `/decide` 协议）
- superseded by：[0006](0006-cyber-symbiote-four-screen-living-world.md)（拟议部分扩展：拍板绝对优先、原生通知五道闸门、零硬编码工具与锁屏虚拟屏执行不变；空闲陪伴层升级为 3 屏赛博共生体与宿主边缘只读同频网关）

## 背景

在 [0001](0001-dual-layer-watchface-and-quickapp.md)～[0004](0004-network-topology-and-plugin-contracts.md) 与内网 `ntfy` 通知桥（[07 内网 ntfy 通知桥](../design/07-intranet-ntfy-notification-bridge.md)）落地后，进一步梳理真实日常场景，明确了三项新目标与硬件边界：

1. **希望 Akashic 真正自主了解用户，而不是靠写死的提示词机械执行**：用户期望系统从日常行为（作息、饮食、听歌、位置与体征）中自行归纳习惯与偏好，在合适时机主动推来提议（例如要不要点份外卖、要不要放首歌）；同时对齐 Akashic 主仓 `watch` 的设计哲学（`0154`、`0158`、`0164`、`0165`），禁止在插件源码、快应用 UI 或固定提示词里硬编码具体场景规则。
2. **手腕点「确认」后，自动驱动锁屏手机后台虚拟屏幕执行**：用户希望在手表上点一次确认后，即使手机正黑屏锁屏揣在兜里，服务端也能通过 `phone-use` 的 UID 2000 独立后台虚拟屏幕（`VirtualDisplay` + `PARTIAL_WAKE_LOCK`）静默完成操作（如比价加购或打开音乐 App 播放）。
3. **双通道硬件物理约束决定“原生通知唤醒 + 一屏极简拍板器”分工**：
   - REDMI Watch 6 原生系统通知（经小米运动健康蓝牙转发）自带 1 秒震表与通知中心留存，但**不支持**向服务端回传自定义 `[确认]` / `[不用]` 按钮；
   - Vela 第三方快应用退后台即冻结，无法自行震表；而一旦保留极简快应用专门负责「点确认」，因为远程控制手机 `VirtualDisplay` 本就要求手机 Tailscale 在线，快应用直接沿用已真机跑通的 `:2237`（`@system.fetch`）即可与服务端通信，无需改动 `akashic-android-shell` APK 或维护复杂的 `@system.interconnect` 三仓分支。

## 决定

确立**「零业务硬编码 · 原生通知唤醒 + 一屏通用拍板器 + 时间线自学习 + 锁屏手机虚拟屏执行」**架构：

1. **端侧形态极简收敛**：
   - 退役归档 `watchface/` 与 `watchface-probe/`（归还原生系统表盘自由），以及未合入的 `v0.5.0` `interconnect` 三仓实验分支；
   - 将 `watch-app/`（`com.akashic.wrist`）重构为**零业务逻辑的一屏通用「拍板器」**：仅两种画面——有未过期提议时全屏展示标题、摘要与服务端下发的 `[reject] / [approve]` 双大按钮；空闲时展示时间、小啾啾陪伴立绘与 `0～2` 个服务端动态挂载的 `quick_slots`。砍掉第 2 屏、2×2 健康面板与快应用内提醒历史列表。
2. **零场景提示词硬编码，依托 `watch` 时间线与拍板反馈闭环自学习**：
   - 彻底移除 `wrist` 插件与快应用中的 `"hungry_order"` 等写死业务词；
   - 通过 `phone-use` 补齐 `media-playback`（`watch_state=true`）等生活状态进入 `watch/timeline/YYYY-MM.md`，并将手腕拍板结果（`approved` / `rejected` / `expired`）作为 `wrist.feedback`（`state=True`）写回时间线与当前状态；
   - 由 `watch` 每日复盘（`_REVIEW`）和记忆整理（`_DREAM`）自主从时间线发现重复模式、更新 `memory/topics/user-current.md`、自定试探嘱托，并在连续被拒或无人接话时按 `0154` 自动拆掉收敛。
3. **中立原子工具与锁屏手机后台虚拟屏直连执行**：
   - `wrist`（目标 `v0.6.0`，基于线上 `v0.4.2` 演进）仅暴露 3 个中立原语：`wrist_notify`（单向通知）、`wrist_propose`（挂起待点头提议并震表）与 `wrist_slots_set`（动态更新 `0～2` 个空闲快捷槽），并保留 `WRIST_CONTROL`（`nudge_posture`）。
   - 用户点击确认后，`wrist` 通过 `programmatic.v1` 秒级拉起独立后台会话执行该提议绑定的中立 `action_goal`，驱动锁屏手机的 `phone-use` UID 2000 后台 `VirtualDisplay` 静默执行（资金/不可逆提交严格停在确认前）。
4. **服务端智能通知闸门与手机原生体验保护**：
   - 保留五道确定性闸门：**手机亮屏使用中抑制普通提醒与普通提议震表；手机锁屏才震表；取餐码/取件码等强凭证（`category="credential"`）无条件穿透且标题置顶核心码**；
   - 手机端 `akashic-android-shell` **零代码改动，不自动清理手机通知栏中的 `ntfy` 通知**；`device-context` 切换为 `delivery="realtime"` 且保持 `emit_watch=false`（供亮屏闸门秒查而不污染 `watch/timeline`）。
5. **`mi_health` 被动体征稳态固化**：
   - 固化线上 `v0.1.5` 已验证的 `daily_report` 步数去重、在腕新鲜心率校验、单调姿态序号与睡眠四重防抖，并将 60 分钟本地轻震升级为“手机亮屏抑制时不锁死边沿、锁屏后自动补震”的两阶段协同（目标 `v0.2.0`）。

## 理由

- 仅靠原生通知无法把用户的「确认」回传给手机虚拟屏，仅靠快应用又无法在后台主动震表；「`:2238 ntfy` 唤醒 + `:2237` 一屏通用拍板器」各司其职、结构最简。
- 把所有业务词从端侧与 `wrist` 插件彻底剥离后，今天能用来提议点外卖、放歌，明天 `watch` 从时间线里学出新的生活规律（如查快递、查天气或审批长任务），无需重编手表 `.rpk` 或改 `wrist` 源码即可直接推上腕拍板。
- 复用 `:2237`（`@system.fetch`）避免了重签名与三仓蓝牙 `interconnect` 维护成本；同时保留一次性侧载后的零打扰原生表盘体验。

## 未选方案

- **纯原生通知彻底卸载快应用**：无法在手腕上点确认并触发手机后台虚拟屏执行任务，不符合核心诉求。
- **在 `WATCH.md` 或插件里硬编码“11:30 问外卖 / 回宿舍问点歌”提示词规则**：机械死板，违背 Akashic `0158`“提示词不认识具体状态”的自学习设计原则。
- **三仓蓝牙 `@system.interconnect` 改造与手机通知栏自动划销**：需改造并重编 Android Shell APK，且会破坏用户希望保留手机通知栏完整记录的体验。

## 代价与重议前提

- **代价**：保留了单屏快应用，仍需一次 AstroBox 侧载更新 `watch-app/`（后续因快应用通用零业务化，基本无需再改端侧）；快应用与后台虚拟屏执行均依赖手机端 Tailscale 保持在线。
- **重议前提**：若未来手表原生系统支持自定义通知快捷操作按钮回调，或更换为支持后台常驻的穿戴系统，可再评估移除独立快应用层。

## 影响与验收

- **影响范围**：[projectneed.md](../projectneed.md)、[INDEX.md](../INDEX.md)、[WORKFLOW.md](../WORKFLOW.md)、[NOW.md](../NOW.md)、[08 一屏通用拍板器与时间线自学习规格](../design/08-minimal-decision-pad-and-autonomous-learning-spec.md)，以及 `docs/design/01`～`07` 状态标注。
- **验收标准**：严格按 [08 规格 · 端到端验收矩阵](../design/08-minimal-decision-pad-and-autonomous-learning-spec.md#8-端到端验收矩阵tst-001) 完成手机亮屏避让、锁屏震表、强凭证穿透、手腕拍板驱动锁屏手机后台虚拟屏执行、`wrist.feedback` 回写时间线、手机通知栏不自动清理、`GET /pad` 不泄露 `action_goal` 及 60 分钟久坐延迟补震验收后，本决策方可由 `proposed` 转为 `accepted`。

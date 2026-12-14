# 0004 · 采用 Tailnet IPv4 独立窄端点、双速投影与公开插件契约

- 状态：accepted（`SG-1` 网络与端侧工具链基线于 2026-12-07 真机实测通过；`SG-2` 国行小米健康云实测于 2026-12-08 完成并回填 `stale_after = 45 分钟` 与 `sit_alert_minutes = 60 分钟` 后正式转正）
- 日期：2026-12-08
- 关联条款：HLT-001、HLT-002、LNK-001、LNK-002、SEC-001、SEC-002、SEC-003、TST-001～TST-003
- supersedes：无
- superseded by：[0005](0005-minimal-decision-pad-and-autonomous-learning.md)（拟议部分取代：保留 :2237 Tailnet 窄端点与 mi_health 公开契约，升级为中立的 /pad + /decide 协议）

## 背景

REDMI Watch 6 需要与运行在 Windows WSL 内的 Akashic 实例实现双向联动（`watch` 插件给手表推送轻提醒与状态语，手表向 `userinformation` / `watch` 提供身体信息并触发快捷动作），同时满足三个硬约束：
1. 国行「小米运动健康」未开放 Google Health Connect，但手表蓝牙同步后会将睡眠、心率与步数上传至小米健康云（`hlth.io.mi.com`）；Vela 第三方快应用灭屏挂起，无法后台常驻采集传感器。
2. 严禁为手腕功能改动正式 `akashic-core` 容器编排或暴露全局 Web 管理 API（`SEC-001`、`SEC-003`）。
3. `SG-1` 真机实测发现：REDMI Watch 6（固件 `3.100.043`）经手机蓝牙 TUN 联网时，DNS 请求直发公网 DNS 而非 Tailscale MagicDNS，访问 `*.ts.net` 返回 `NXDOMAIN`（`@system.fetch` 报 `code=300`），但直连 Tailnet IPv4 的 TCP 流量经手机 WireGuard 隧道 `tun1` 加密可达。

## 决定

1. **独立窄端点与已验证网络拓扑（`SEC-001`）**：
   - `wrist` 插件在共享运行时目录监听独立 Unix Domain Socket（`wrist.sock`，权限 `0600`）或本地受限回环端口，经宿主极简 TCP→UDS 转发（`127.0.0.1:12237 -> wrist.sock`）接入 Windows `tailscale.exe serve --bg --tcp=2237 tcp://127.0.0.1:12237`（`tailnet only`）。
   - 手表端固定请求 Tailnet IPv4 入口（如 `http://100.98.48.39:2237`），所有业务接口强制校验 `Authorization: Bearer <wrist_token>`（独立 `0600` 令牌，仅公开无敏感信息的 `GET /healthz`）。
2. **三层正交插件职责与单一 Owner（`HLT-001`、`HLT-002`、`LNK-002`）**：
   - **`mi_health` 插件**：独占 `mi_health.sqlite3` 与 `0600` 只读凭据（支持官方 `longPolling/loginUrl` 扫码授权免密落盘与 `passToken` 自动续期）；周期增量拉取心率（10 分钟桶）、步数（1 分钟细粒度桶用于久坐计算 + `daily_report` 聚合步数用于手表/手机双 `sid` 官方去重）与睡眠日报告；按实测延迟确定 `stale_after = 45 分钟`、`sit_alert_minutes = 60 分钟`，向 `USER_INFORMATION`（`userinformation.providers.v1`）注册带时效标注的只读体征视图，并按边沿向 `WATCH_EVENTS`（`watch.events.v1`）发射事件（睡眠使用 `source="mi_health.sleep"`、姿态/久坐使用 `source="mi_health.posture"`，互不覆盖；鉴权失效用 `state=False` 按日去重 `key`）。
   - **Akashic 陪伴心智（`watch` 值班 + 主 Agent）**：结合体征事件、手机上下文与待办提醒，在恰当时机调用 `wrist` 工具异步更新手腕状态快照与轻提醒列表，并在需要时经 `message_push` 向主会话/手机发通知。
   - **`wrist` 插件**：独占 `sprite_state.json`（含最近轻提醒与动作幂等表）与 `wrist_token`；经 `USER_INFORMATION_READ`（`userinformation.read.v1`）只读合入体征摘要，提供 `GET /sprite`（`< 2 KiB`、禁止调模型）与 `POST /action`（按 `action_id` 幂等，首次接纳 `hungry_order` 时经 `programmatic.v1` 秒级直连派发独立后台会话执行外卖比价，并向 `WATCH_EVENTS.emit("wrist.action", key=action_id, ...)` 写只记 `log` 审计事件，禁止向主会话伪造用户消息）。
3. **双速投影与自动回退（`LNK-001`）**：
   - `GET /sprite` 响应时间受本地快照与内存聚合约束，不阻塞等待模型。
   - Agent 写入的情境语与心情带有 `expires_at`；到期或未设置时，`wrist` 按实时体征状态自动回退为基础陪伴态（数据过期 → 温和提示；入睡 → 晚安守护；久坐 → 伸懒腰关心；正常 → 日常陪伴）。
4. **Vela 5.0 工具链铁律（`TST-003`）**：
   - 锁定 `aiot-toolkit@1.1.4` + `manifest.json` 中 `debug: false`（已实测规避 `2.0.5` 渲染卡死问题）；端侧文字与颜文字避开 MiSans 缺字字符。

## 理由

- 独立窄端点彻底把手表凭据的风险半径锁死在“读手腕卡片 + 交快捷动作”，对正式核心实例零侵入。
- Tailnet IPv4 方案已在 `SG-1` 真机实测稳定跑通（2026-12-07 23:24 命中 `GET /healthz` 200 与 `POST /sprite/ping` 200 Bearer 验权落盘），避免在不支持 MagicDNS 的手表蓝牙链路里反复踩坑。
- 双速投影保证抬腕即开，彻底消除等待模型回复的延迟与无效 token 消耗。

## 未选方案

- **复用全局 Web `/api/*` 与用户主会话 Cookie**：违背最小权限原则，且引入容器编排改动风险。
- **改造 Android 手机 Shell APK 走 `@system.interconnect`**：需改签名重装 APK 并破坏已有手机无线调试授权，维护成本高。
- **手表快应用后台定时拉取传感器**：Vela 灭屏挂起机制导致后台不可靠且显著耗电。

## 代价与重议前提

- **代价**：体征同步依赖小米运动健康蓝牙上云，存在分钟级延迟；非官方云接口存在凭据过期或上游变更风险，需提供 `auth_expired` 降级与人工换凭据路径；AstroBox 侧载后会占用手表蓝牙，每次侧载后需手动退出 AstroBox 以恢复联网。
- **重议前提**：若 `SG-2` 实测发现小米健康云同步延迟过大（如超过 30 分钟无法支撑久坐关心），需另立决策评估补充端侧前台传感器或轻量手机桥接方案。

## 影响与验收

- 影响范围：[03 端云协议](../design/03-watch-server-protocol.md)、[04 Akashic 插件联动](../design/04-akashic-plugin-integration.md)、[05 硬件与验证](../design/05-hardware-toolchain-and-verification.md)。
- 验收标准：`SG-1`（2026-12-07）与 `SG-2`（2026-12-08，心率上云延迟 8.9 分钟 / 10 分钟桶、步数上云延迟 11.9 分钟 / 1 分钟桶、睡眠日报告晨起完整产出）均已真端实测通过，`stale_after = 45 分钟` 与 `sit_alert_minutes = 60 分钟` 已定稿，本决策正式转为 `accepted`。

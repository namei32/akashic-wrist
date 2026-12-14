# 03 · 手表与服务端窄端点通信协议

> **演进说明**：本文保留 `:2237` Tailnet IPv4 + `wrist.sock` (`0600`) + `Bearer <wrist_token>` 窄端点拓扑；原 `GET /sprite` 与 `POST /action` 业务协议已随 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 升级为中立的 `GET /pad` + `POST /decide`（`schema_version: 2`），详见 [08 一屏通用拍板器与时间线自学习规格](08-minimal-decision-pad-and-autonomous-learning-spec.md)。

- 对应决策：[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联条款：INT-001、INT-003、LNK-001、SEC-001、SEC-002

## 1. 网络拓扑与鉴权（SG-1 已验证基础通路）

```text
REDMI Watch 6 (.rpk @system.fetch)
   │  蓝牙 TUN ──► 手机 WireGuard tun1（直连 Tailnet IPv4，不走 *.ts.net DNS）
   ▼
Windows Tailscale Serve (`tailscale serve --bg --tcp=2237 tcp://127.0.0.1:12237`, tailnet only)
   ▼
WSL 宿主轻量转发 (`127.0.0.1:12237` ──► `wrist.sock` 0600)
   ▼
Akashic `wrist` 插件独立窄 HTTP 服务（隔离于全局 Web `/api/*`）
```

- **已实测事实（2026-12-07 `SG-1`）**：
  - 手机蓝牙 TUN 对 `*.ts.net` 发公网 DNS 报 `NXDOMAIN`（`@system.fetch` 错误码 `300`）；直连 Tailnet IPv4（实测地址 `http://100.98.48.39:2237`）可稳定完成 `GET` 与带 `Authorization: Bearer` 的 `POST` 请求。
- **鉴权规则（`SEC-001`）**：
  - 除 `GET /healthz` 外，所有请求必须携带 `Authorization: Bearer <wrist_token>`。
  - 令牌缺失或不匹配一律返回 HTTP `401`，响应体不含敏感路径或调试堆栈；校验使用常量时间比较。
  - `wrist_token` 仅存储于宿主/插件私有目录（权限 `0600`）与构建时注入的本地忽略文件（`local_secret.js`），严禁入库（`SEC-002`）。

## 2. 接口定义

### 2.1 `GET /healthz`（免鉴权探活）

- 用途：端侧开发与运维验证连通性，不返回任何用户数据或内部路径。
- 响应 `200 OK`：
```json
{ "ok": true, "service": "akashic-wrist", "schema_version": 1 }
```

### 2.2 `GET /sprite`（抬腕状态投影，`< 2 KiB`）

- 语义约束（`LNK-001`）：只读合并内存/本地 `sprite_state.json` 与 `USER_INFORMATION_READ` 体征摘要，**禁止同步调用大模型或阻塞等待外部云拉取**。
- 响应 `200 OK` 示例：
```json
{
  "schema_version": 1,
  "generated_at": "2026-12-08T11:34:00+08:00",
  "source": "agent",
  "mood": "daily_accompany",
  "greet": "午安呀，记得喝口水",
  "mood_label": "开心啦",
  "face": "(*^_^*)",
  "expires_at": "2026-12-08T12:15:00+08:00",
  "metrics": {
    "hr_bpm": 72,
    "steps": 4820,
    "sit_minutes": 42,
    "vitality_pct": 85,
    "sleep_min": 410,
    "observed_at": "2026-12-08T11:28:00+08:00",
    "age_seconds": 360,
    "status": "fresh"
  },
  "unread_count": 1,
  "reminders": [
    {
      "id": "rem_20261208_01",
      "title": "午饭时间快到啦",
      "summary": "饿了直接点左边的饿了按钮，我帮你挑清淡的",
      "at": "11:30"
    }
  ]
}
```
- **字段上限与降级规则**：
  - `greet` 建议 `<= 14` 字；`mood_label` `<= 6` 字；`reminders` 最多返回 3 条，单条 `summary <= 36` 字，确保总响应 JSON 严格 `< 2 KiB`。
  - 当 `metrics` 缺失或 `status != "fresh"` 时，缺失数值填 `null`，端侧显示 `--`，绝不伪造实时数字（`HLT-001`）。
  - 当 Agent 写入的状态超过 `expires_at` 后，`source` 自动切回 `"fallback"`，按最新 `metrics` 自动推导 `mood` / `greet` / `mood_label`。

### 2.3 `POST /action`（快捷键与已读回执，严格幂等）

- 请求体：
```json
{
  "action_id": "eat_1765164840123_a9f2",
  "action": "hungry_order",
  "client_ts": 1765164840123,
  "payload": {}
}
```
- 支持的 `action` 白名单（MVP 封闭集合，其余返回 `400`）：
  - `"hungry_order"`：点击右下「饿了」快捷键，触发外卖比价流程。
  - `"ack_reminders"`：点击「提醒」弹层标记已知晓，`payload` 可带 `{"reminder_ids": ["..."]}`。
- 响应 `200 OK`：
```json
{
  "ok": true,
  "duplicate": false,
  "action_id": "eat_1765164840123_a9f2",
  "ack_title": "收到，这就去挑饭",
  "ack_line": "正在帮你跨平台比价选清淡的，选好加购物车叫你"
}
```
- **幂等与并发规则（`INT-003`）**：
  - 服务端按 `action_id` 持久化去重表（保留最近 200 条或 7 天窗口）。
  - 同一 `action_id` 重复到达时，返回 `duplicate: true` 与首次保存的回执文本，**严禁重复发射 `WATCH_EVENTS` 或重复触发外卖技能**。
  - 针对 `"hungry_order"` 额外设置服务端 120 秒业务冷却窗：若冷却窗内收到不同 `action_id` 的连续误触，直接返回正在处理中的友好回执，避免同一顿饭触发多次比价任务。

## 3. 错误码与端侧退避

| HTTP 状态 | 含义 | 手表端处理策略 |
|---|---|---|
| `200` | 正常 | 刷新缓存与展示 |
| `401` | 令牌失效或不匹配 | 端侧静默保持本地缓存，不弹窗轰炸，不循环重试 |
| `400` | 非法动作或载荷格式错误 | 终止本次请求，不重试 |
| `5xx` / 网络超时 (`3000ms`) | 服务端忙或蓝牙弱网 | `GET /sprite` 静默回退缓存；`POST /action` 允许带同一 `action_id` 自动重试 1 次后结束 |

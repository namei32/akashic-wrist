# 08 · 原生通知唤醒 + 一屏通用拍板器 + 时间线自学习 + 手机虚拟屏执行规格（Spec）

- 对应决策：[0005 一屏通用拍板器与时间线自学习架构](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md)、[0004 网络与插件契约（部分沿用）](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联条款：`OBJ-001`～`OBJ-004`、`LRN-001`～`LRN-003`、`NTF-001`～`NTF-004`、`VIS-001`～`VIS-004`、`INT-001`～`INT-003`、`HLT-001`～`HLT-002`、`LNK-001`～`LNK-003`、`SEC-001`～`SEC-003`、`TST-001`～`TST-003`
- 作用范围：服务端 `wrist` 插件（目标 `v0.6.0`）、`mi_health` 插件（目标 `v0.2.0`）、`phone-use` 订阅规则配置、`watch-app/`（目标 `v0.5.0`）、WSL 内网 `ntfy` 与 `:2237` 窄桥，以及退役 `watchface/` 与 `interconnect` 实验工作树

---

## 1. 问题与用户意图

在确认“手表仅接收原生通知”过于被动后，用户进一步明确了理想的人机协作闭环：

1. **拒绝死板提示词，让 Agent 自主学习用户**：不在插件代码、快应用 UI 或固定提示词里写死“11:30 问外卖”“回宿舍问点歌”等规则，而是沿用 Akashic `watch` 的时间线（`watch/timeline/YYYY-MM.md`）、每日复盘（`_REVIEW`）与记忆整理（`_DREAM`）自学习用户真实作息与偏好，由 Agent 自主判断何时值得向手腕发起提议。
2. **一屏极简通用「拍板器」**：当 Agent 发起提议时，借内网 `ntfy` 震表唤醒；用户打开置顶的一屏快应用，首屏直接展示“要不要替你办某件事”与双大按钮，**点一次「确认」后，手机即使处于黑屏锁屏状态，也由后台自动调起 UID 2000 独立虚拟屏幕（`VirtualDisplay`）静默执行**（如外卖比价加购、打开音乐 App 放歌等）；平时无提议时，空闲屏展示小啾啾立绘与最多 2 个由 Agent 按需动态挂载的快捷槽。
3. **保留高防骚扰红线与原生体验**：
   - 退役自定义 Lua 表盘，归还原生系统表盘自由；
   - 保留**手机亮屏避让普通提醒与普通提议、手机锁屏才震表、强凭证（取餐码/取件码）无条件穿透**；
   - 手机端 `akashic-android-shell` **零代码改动，不自动清理手机通知栏中的 `ntfy` 通知**；
   - 腕上文案极致蒸馏、`mi_health` 体征稳态无误报。

---

## 2. 当前真实调用链、线上版本基线与状态 Owner

### 2.1 宿主机真实运行盘点（截至 2026-12-12 实测）

| 组件 / 路径 | 当前真实状态与版本 | 当前唯一 Owner |
|---|---|---|
| 线上 `wrist` 插件（`plugin-src/wrist`） | **`wrist@local v0.4.2`**（提交 `1efa827`）：含 `WRIST_CONTROL` (`wrist.control.v1` `nudge_posture`)、`ntfy_client.py` 与 `:2237` `wrist.sock` HTTP 监听 | `wrist@local` |
| 线上 `mi_health` 插件（`plugin-src/mi_health`） | **`mi_health@local v0.1.5`**（提交 `f9d2c47`）：含睡眠双轮无增长稳态防抖（`sleep_settle_candidate`）、`daily_report` 步数去重与 60 分钟本地轻震分流 | `mi_health@local` |
| `phone-use` 订阅规则（`plugin-data/phone-use-release/rules.json`） | `rules_version=9`：**`device-context` 当前 `delivery="batch"`、`emit_watch=false`；`media-playback` 当前 `watch_state=false`**；UID 2000 `VirtualDisplay` + `PARTIAL_WAKE_LOCK` 锁屏后台执行在线可用 | `phone-use@release` |
| `watch` 自学习底座（`watch@release`） | 已上线 `watch/timeline/YYYY-MM.md`、`watch/journal/`、`memory/topics/user-current.md` 与 `_REVIEW` / `_DREAM` 每日自学习循环；只有 `state=True` 的事件才会写入 `timeline` 情形标注 | `watch@release` |
| 宿主双通道转发 | `akashic-wrist-bridge.service`（`:2237 -> runtime/wrist.sock` `0600`）与 `akashic-wrist-ntfy.service`（`:2238 -> runtime/ntfy.sock` `0600`）均处于 `active (running)` | WSL systemd user |
| 端侧快应用（`watch-app/` `main`） | 当前仍为 `v0.4.0`（带 2×2 健康卡、固定「饿了/提醒」双键与第 2 屏打卡开关），需瘦身重构为通用拍板器 `v0.5.0` | `watch-app/` |

> **关键基线防坑警告**：`/home/namei/akashic-worktrees/wrist-plugins` 中的 `codex/wrist-plugins` 分支是从更早的 `v0.4.1` / `mi_health v0.1.4` 演化出未提交 `v0.5.0` 的实验工作树，**缺失线上 `wrist v0.4.2`（`wrist.control.v1` `nudge_posture`）与 `mi_health v0.1.5`（睡眠双轮稳态确认与 60 分钟轻震分流）两项关键提交**。后续编码实现 `wrist v0.6.0` 与 `mi_health v0.2.0` 时，**严禁**以 `wrist-plugins` 工作树覆盖线上插件，必须以线上 `plugin-src` 的 `wrist@local v0.4.2` 与 `mi_health@local v0.1.5` 为唯一演进起点。

---

## 3. 已实测事实、推断与未知边界

### 3.1 已实测事实

1. **端云 `:2237` 与内网 `:2238` 双通道实测可用（2026-12-07～09）**：
   - `SG-1` / `v0.3.0` 真机实证 `com.akashic.wrist`（`aiot-toolkit@1.1.4`、`debug: false`）经手机 Tailscale 访问 `http://100.98.48.39:2237` 可稳定完成 `GET` 与带 `Bearer <wrist_token>` 的 `POST` 交互；
   - `design/07` 阶段 D 真机实证手机 F-Droid `ntfy` 切至 **WebSockets** 模式经 `:2238` 在线，配合小米运动健康单 App 白名单可在 1 秒内震表弹窗。
2. **`SG-2` 小米健康云体征实测（2026-12-08）**：国行 `hlth.io.mi.com` 心率间隔中位 10 分钟（延迟 8.9 分钟）、步数 1 分钟细桶（延迟 11.9 分钟）、双 `sid` 步数须走 `daily_report` 官方去重，定稿 `stale_after = 45 分钟`。
3. **锁屏后台虚拟屏执行与屏幕事件采集源码核验（2026-12-12）**：
   - `akashic-android-shell` 的 `PhoneBridgeController` 在 UID 2000 无线调试助手在线时，收到服务端 `observe` / `action` 请求会持 `PARTIAL_WAKE_LOCK` 并在**独立后台 `VirtualDisplay`** 上执行启动应用、点击、输入与滚动，**不依赖主屏解锁，也不会点亮物理主屏**（仅当目标 App 在锁屏前恰停留在物理主屏最前台时，才会按保护规则拒绝抢占并返回 `PHONE_APP_IN_USE`）；
   - `DeviceEventBroker` 常驻监听 `ACTION_USER_PRESENT`（`screen_unlock`）与 `ACTION_SCREEN_OFF`（`screen_off`）；目前 `device-context` 为 `delivery="batch"` 导致纯息屏不能实时到达服务端，且 `PhoneEventStore.device_state` 仅保留单个 `slot="device"`，会被 `charging_on` / `network_changed` 覆盖掉屏幕状态；
   - `watch/runtime.py` 的 `_timeline` 只抽取 `event.state == True` 的状态事件写入 `watch/timeline/YYYY-MM.md` 作为“用户行为此前半小时的情形标签”。

### 3.2 推断

- 开启 `media-playback` 的 `watch_state=true`（`cooldown_s: 30`）并将手腕拍板正负反馈 `wrist.feedback` 以 `state=True` 写入 `WATCH_EVENTS`，同时保持 `device-context` 的 `emit_watch=false`、`delivery="realtime"`，即可在**零提示词硬编码、零时间线刷屏污染**的前提下，既让 `phone_screen_gate` 秒级识别手机亮屏/锁屏，又让 `watch` 每日复盘与 `_DREAM` 自己学出用户的点歌、点餐等生活节律与喜好边界。
- 因为快应用仅作“展示脱敏拍板卡 + 提交投票”，不包含业务词，端侧 `v0.5.0` 一次性侧载定稿后几乎无需再碰 AstroBox 蓝牙侧载。

### 3.3 未知边界（待实现联调后实测确认）

1. **锁屏下后台 `VirtualDisplay` 播放音频与耳机路由（待真机实测）**：手机息屏锁屏且连接蓝牙耳机时，通过 UID 2000 `VirtualDisplay` 启动音乐 App 点击播放的音频焦点获取、蓝牙耳机出声稳定性以及目标 App 锁屏前恰好处于主屏前台（`PHONE_APP_IN_USE`）时的友好回退体验，须在 `SG-4` 真机实测确认。
2. **强凭证弹窗首行折行上限（待真机实测）**：REDMI Watch 6 原生通知弹窗对 `【取餐 8642】南门12号保温柜` 标题首行不折行的精确字数上限，须在阶段 2 真机测试通知中确认。

---

## 4. 目标架构与四层协同规格

### 4.1 端云四层协同拓扑

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                    1. 事实采集与时间线输入层                             │
│                                                                         │
│  REDMI Watch 6 (原生表盘) ──► 小米健康云 ──► mi_health v0.2.0           │
│     ├─► USER_INFORMATION / WATCH_EVENTS (105m 久坐、稳态睡眠、凭据告警) │
│     └─► WRIST_CONTROL (60m 久坐轻震，支持亮屏抑制后锁屏自动补震)         │
│                                                                         │
│  Android 手机 (现有 Shell 零改动) ──► phone-use@release                 │
│     ├─► device-context (realtime, emit_watch=false) ──► recent_events   │
│     ├─► media-playback (watch_state=true) ──► watch/timeline            │
│     └─► location / delivery / shopping / job ──► WATCH_EVENTS           │
└───────────────────────────────┬──────────────────────────┬──────────────┘
                                │                          │
                                ▼                          ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             2. 自主学习与中立决策层 (watch@release + wrist v0.6.0)       │
│                                                                         │
│  watch (_REVIEW / _DREAM / WATCH.md 自定试探)                           │
│     ├─ 仅提醒/凭证 ──► wrist_notify(title, summary, category, ...)       │
│     ├─ 需点头办的事 ─► wrist_propose(title, summary, action_goal, ...)   │
│     └─ 高频直达槽 ──► wrist_slots_set(slots[0..2])                       │
│                                                                         │
│  wrist 五道确定性通知闸门 (开关 → 静音 → 去重 → 手机亮屏避让 → 文案蒸馏) │
└──────────────┬───────────────────────────────────────────┬──────────────┘
               │ :2238 ntfy (单向震表唤醒，不清理手机栏)     │ :2237 HTTPS/Tailnet
               ▼                                           ▼
┌─────────────────────────────────────┐     ┌─────────────────────────────┐
│ 3A. REDMI Watch 6 原生通知中心       │     │ 3B. 一屏通用「拍板器」快应用 │
│ · 强凭证穿透置顶码 (【取餐 8642】...)│     │ · 有提议：全屏 [不用]/[好呀]│
│ · 锁屏收通知与提议提醒，亮屏自动避让 │     │ · 无提议：啾啾 + 0..2 动态槽│
└─────────────────────────────────────┘     └──────────────┬──────────────┘
                                                           │ POST /decide
                                                           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│             4. 后台虚拟屏执行与正负反馈闭环层                             │
│                                                                         │
│  wrist 确认 request_id 幂等 & 未过期 ──► 两件事同步落定：                │
│   ├─ [A] programmatic.v1 拉起独立后台会话执行 action_goal               │
│   │       └─► phone-use 驱动锁屏手机 UID 2000 后台 VirtualDisplay       │
│   │           (资金/不可逆提交停在结算前，结果经 wrist_notify / 主会话报)│
│   └─ [B] WATCH_EVENTS.emit("wrist.feedback", state=True) 写入时间线      │
│           └─► approved 强化 / rejected 或已震表 expired 触发自消退       │
└─────────────────────────────────────────────────────────────────────────┘
```

---

### 4.2 零提示词硬编码的自主学习闭环（`LRN-001`～`LRN-003`）

1. **禁止写死场景规则**：`wrist` 插件源码、`watch-app/` 源码以及系统固定文件均不得写死具体业务指令（例如不得把“11:30 问外卖”“回宿舍问点歌”或“饿了/喝水”硬编码进任何代码或默认槽位）。
2. **`phone-use` 状态流精细配置**（通过 `device_subscribe` 调整 `rules.json`）：
   - `media-playback`：将 `actions.watch_state` 设为 `true`（`cooldown_s: 30`），让活跃播放曲目/App 状态以 `state=True` 进入 `watch/timeline`，供 `_DREAM` 自主发现用户在何种时间/地点喜欢听什么歌；
   - `device-context`：将 `actions.delivery` 设为 `"realtime"`（保持 `cooldown_s: 5`、**`emit_watch: false`**），使手机锁屏/亮屏可被 `phone_screen_gate` 秒级查询，同时绝不把每天几十次亮灭屏灌进 `watch/timeline`；
   - `location-context`、`delivery-notifications`、`shopping-notifications`、`job-hunt-notifications` 维持现行配置。
3. **三态反馈闭环（`wrist.feedback`，`state=True`）**：
   - 用户在手表点击确认 → `WATCH_EVENTS.emit("wrist.feedback", title=f"已点头确认：{title}", text=f"提议 {proposal_id} 已按用户腕上确认派发执行。", state=True, key=f"{proposal_id}:approved")`；
   - 用户在手表点击拒绝 → `WATCH_EVENTS.emit("wrist.feedback", title=f"已婉拒提议：{title}", text=f"提议 {proposal_id} 被用户在腕上拒绝。", state=True, key=f"{proposal_id}:rejected")`；
   - 提议**曾实际通过闸门震表送达（`notified=True`）**但超过 `expires_ts` 未操作 → 后台到期扫描协程发射 `WATCH_EVENTS.emit("wrist.feedback", title=f"提议超时未响应：{title}", text=f"提议 {proposal_id} 已震表送达但过期未处理。", state=True, key=f"{proposal_id}:expired")`；
   - **防假负反馈铁律**：若 `wrist_propose` 触发时被静音或手机亮屏闸门拦截（`notify_status` 非 `"sent"`），默认**不挂起无效提议卡**并直接向调用方返回 `proposed=False, notify_status="suppressed_..."`，**绝不**写入 `expired` 假冷落事件，避免误导 Agent 认为用户拒绝了该提议。

---

### 4.3 `wrist v0.6.0` 中立契约与五道通知闸门（基于线上 `v0.4.2`）

#### A. 3 个中立 Agent 工具 + 1 个公开服务契约
- 移除原有 `wrist_sprite_set` 工具与写死的 `"hungry_order"` 外卖 prompt。
- 注册以下中立工具（并保留 `wrist_reminder_push` 别名指向 `wrist_notify` 保证过渡兼容）：
  1. **`wrist_notify(title, summary, category="routine", reminder_id="", priority=None, notify=True)`**
     - `category`: `"credential"`（强凭证，穿透亮屏，标题置顶码且不加 `啾啾 · ` 前缀）/ `"urgent"`（高优提醒，默认 `priority="high"`）/ `"routine"`（普通提醒，默认 `priority="default"`）。
  2. **`wrist_propose(title, summary, action_goal, approve_label="好呀去办", reject_label="不用啦", proposal_id="", ttl_minutes=25)`**
     - `title`（`<= 14` 字展示标题）、`summary`（`<= 36` 字展示摘要）、`action_goal`（**仅存于服务端状态文件，绝不下发手表端**，供确认后由独立 `programmatic.v1` 会话执行，可明确委托后台优先调 `phone-use` 在锁屏手机后台 `VirtualDisplay` 执行）；
     - 内部先经过五道通知闸门向 `:2238` `ntfy` 发送轻量震表提示（标题 `<= 12` 字、正文 `<= 36` 字）；**仅当 `notify_status == "sent"` 时才将提议置为活跃态**并供 `:2237` `/pad` 展示，否则返回抑制原因给 Agent。
  3. **`wrist_slots_set(slots)`**
     - 由 Agent 按自己学到的最高频需求动态挂载或清空空闲屏快捷槽（`len(slots) <= 2`，每项含 `slot_id`、`label` `<= 6` 字、`action_goal`、`confirm: bool = True`）。
- 保留 `WRIST_CONTROL = ServiceKey[WristControl]("wrist.control.v1")` 的 `nudge_posture(*, today: str, sit_minutes: int) -> str`，内部以 `category="routine"`、`reminder_id=f"sit_{today}_{hour // 2}"` 走五道闸门。

#### B. 五道代码级确定性通知闸门（按序短路）
1. **显式开关闸门**：`notify=False` → `skipped_flag`；`ntfy_config.json` 缺失或未启用 → `disabled`。
2. **作息与免打扰硬静音**：北京时间 `23:00–08:30` → `suppressed_night`；`dnd_until_ts > now_ts` → `suppressed_dnd`；组会静默窗（当配置开启且 `category == "routine"`）→ `suppressed_meeting`。
3. **业务 ID 去重**：`reminder_id` / `proposal_id` 在 `notified_ids`（保留 7 天、上限 300 条）中已存在 → `deduped`。**铁律：仅 `ntfy` 发送返回 `"sent"` 后写入 `notified_ids`；被第 4 道抑制时不写入**。
4. **手机亮屏避让与强凭证穿透（`phone_screen_gate`）**：
   - `category == "credential"` 直接穿透放行；
   - `category != "credential"` 时经 `USER_INFORMATION_READ` 查询 `phone-use` `recent_events(adapter="device", since_hours=12.0, limit=20)`（绕开 `device_state` 单槽位覆盖问题），取倒序首条 `event_type in ("screen_unlock", "screen_off")`：
     - 为 `"screen_unlock"` 且 `age_seconds <= 10800`（3 小时）→ 返回 `suppressed_phone_active`；
     - 为 `"screen_off"` 或无记录/超时/查询失败 → Fail-Open 放行。
5. **文案极致蒸馏（`distill_copy`）**：折叠空白换行为单空格，去首尾寒暄；`credential` 不拼 `啾啾 · ` 前缀、标题置顶码且硬限 `<= 16` 字（严禁截断开头 `【...】`）、正文 `<= 36` 字；非 `credential` 标题 `<= 12` 字（由 `NtfyUdsClient` 拼 `啾啾 · <标题>`）、正文 `<= 36` 字。

#### C. `:2237` `wrist.sock` 窄 HTTP 协议（`schema_version: 2`）
所有业务接口强制校验 `Authorization: Bearer <wrist_token>`（仅 `GET /healthz` 免鉴权）：
- **`GET /healthz`** → `{"ok": true, "service": "akashic-wrist", "schema_version": 2}`。
- **`GET /pad`**（`< 1 KiB`，严禁调模型，**严禁返回 `action_goal`**）：
  ```json
  {
    "schema_version": 2,
    "server_ts": 1797060000,
    "companion_line": "在陪着你呀",
    "proposal": {
      "proposal_id": "prop_1797060000_a1b2",
      "title": "帮你先挑好午饭加购？",
      "summary": "挑好清淡款放进购物车等你",
      "approve_label": "好呀去办",
      "reject_label": "不用啦",
      "expires_ts": 1797061500
    },
    "quick_slots": [
      { "slot_id": "slot_1", "label": "挑顿饭", "confirm": true }
    ]
  }
  ```
- **`POST /decide`**（按 `request_id` 严格幂等）：
  - 请求体：`{"request_id": "...", "kind": "proposal" | "slot", "target_id": "...", "decision": "approve" | "reject" | "trigger"}`。
  - 校验与副作用：
    - 若 `request_id` 已处理，直接返回首次结果且 `duplicate: true`；
    - 若 `kind == "proposal"` 且提议已过期，返回 `{"ok": false, "expired": true, "ack_line": "这个提议刚刚过期啦"}`；
    - 若 `decision == "approve"` 或 `kind == "slot"`（且不在 60s 槽位冷却期内）：立即以 `PROGRAMMATIC` 拉起 `programmatic:wrist-<safe_id>` 独立后台会话，向模型提供已获用户腕上确认的 `action_goal` 与默认通道信息（`phone-use` 锁屏后台 `VirtualDisplay` 可用提示、不可逆付款停在结算前红线、完成或遇到阻碍时用 `wrist_notify` / `message_push` 交代），同时向 `WATCH_EVENTS` 发射 `wrist.feedback`（`approved`）；
    - 若 `decision == "reject"`：关闭提议，发射 `wrist.feedback`（`rejected`）。

---

### 4.4 手表端「一屏极简拍板器」快应用规格（`watch-app/` 目标 `v0.5.0`）

- **工具链与包身份**：继续锁定 `aiot-toolkit@1.1.4`、`manifest.json` `debug: false`、包名 `com.akashic.wrist`、Tailnet IPv4 `http://100.98.48.39:2237` + `Bearer <wrist_token>`（`local_secret.js` 在 `.gitignore`）。
- **单页二态架构（`432×514` 满屏，遵循 `VIS-001`～`VIS-004` 与 `INT-001`～`INT-003`）**：
  ```text
  [态 1：有未过期 proposal]                [态 2：空闲陪伴态 (无提议或本地校验已过期)]
  ┌─────────────────────────────────┐      ┌─────────────────────────────────┐
  │  ╭───╮  啾啾想问你     12:04    │      │  ╭───╮  在陪着你呀     12:04    │
  │  ╰───╯                          │      │  ╰───╯                          │
  │ ┌─────────────────────────────┐ │      │         ┌───────────────┐       │
  │ │ title (<=14字 粗体大字)      │ │      │         │ 小啾啾角色立绘 │       │
  │ │                             │ │      │         │ (本地点戳彩蛋) │       │
  │ │ summary (<=36字 高对比)      │ │      │         └───────────────┘       │
  │ └─────────────────────────────┘ │      │   [动态槽 0]      [动态槽 1]    │
  │ ┌──────────────┐ ┌────────────┐ │      │  (服务端 0~2 个 quick_slots)    │
  │ │ reject_label │ │approve_lab │ │      │  (无槽时仅留纯陪伴小啾啾)       │
  │ └──────────────┘ └────────────┘ │      └─────────────────────────────────┘
  └─────────────────────────────────┘
  ```
- **端侧硬边界**：
  1. `onShow` 秒读 `@system.storage`（`akashic_pad_cache_v1`），并立即用 `Date.now() / 1000 >= proposal.expires_ts` 校验，过期提议不闪烁展示；
  2. 异步请求 `GET /pad`（`3000ms` 超时），失败静默保留缓存与本地时钟（`VIS-003` 不显示断连技术条）；
  3. 点击 `[approve]` / `[reject]` 或动态槽（`confirm=true` 时弹一行瓷白轻确认，防误触）立即短震，展示 0ms 本地收妥反馈，并携带唯一 `request_id` 提交 `POST /decide`（弱网超时同 ID 最多自动重试 1 次）。

---

### 4.5 `mi_health v0.2.0` 与手机端零改动

- **`mi_health v0.2.0`**（基于线上 `v0.1.5`）：将 `should_nudge_wrist_posture` 拆分为 `evaluate_wrist_posture` + `commit_wrist_posture`——当 `WRIST_CONTROL.nudge_posture` 返回 `"suppressed_phone_active"` 或 `"failed"` 时**不提交** `"sedentary"`，保留边沿待下轮同步且手机锁屏后自动补震；完整保留双源步数去重、在腕心率护栏、单调姿态序号与睡眠四重防抖。
- **手机端 `akashic-android-shell`**：**零代码修改**，保留通知栏全部 `ntfy` 通知，不自动清理；继续保持 UID 2000 无线调试助手、Tailscale、`ntfy`（WebSockets）与小米运动健康单 App 白名单保活。

---

## 5. 持久化状态与规则生命周期表

| 对象与路径 | 单一写入方 | 正常新增与原位更新 | 逻辑失效方式 | 物理删除条件与授权者 | 恢复证据 |
|---|---|---|---|---|---|
| `plugin-data/mi_health-local/mi_health.sqlite3` | `mi_health@local` | 增量 upsert 样本；更新 `sync_meta` | 样本按 `observed_at` + `stale_after=45m` 判 `stale` | 当前不得自动删除历史健康记录；仅由用户手动清理插件目录 | 小米健康云重新拉取近期窗口重建 |
| `plugin-data/mi_health-local/mi_health_cred.json` (`0600`) | 人工授权工具 | 重新扫码授权时原子替换 | 上游鉴权失效置 `auth_status="auth_expired"` | 当前不得自动删除；仅由用户手动撤销 | 人工重新扫码导入 |
| `plugin-data/wrist-local/wrist_pad_state.json` | `wrist@local` (`v0.6.0`) | 原子写 `active_proposal`、`quick_slots`、`notified_ids`、`decisions`（`request_id` 幂等表）与 `dnd_until_ts`；首次启动从旧 `sprite_state.json` 只读迁移 `notified_ids` 与 `dnd_until_ts` | `active_proposal` 超 `expires_ts` 由后台协程结算并清退（若 `notified=True` 写 `expired` 反馈）；`notified_ids` 超 7 天剔除 | `notified_ids` 最多 300 条、`decisions` 最多 200 条滚动淘汰；禁止自动删整库 | 丢失后回退空拍板器状态，不影响历史与时间线 |
| `plugin-data/wrist-local/wrist_token` & `ntfy_config.json` (`0600`) | 初始化脚本 / 用户 | 轮换令牌或调配置时原子替换 | 轮换后旧令牌立即返回 `401` | 当前不得自动删除 | 轮换后重签 `.rpk` 或更新客户端 |
| `plugin-data/wrist-local/ntfy-data/{cache.db,user.db}` | WSL `ntfy` 服务 | 缓存 `15m` 待投递通知；保存 `deny-all` 令牌 | `cache.db` 超 `15m` 自动过期清除 | `cache.db` 按 `15m` 自动过期；`user.db` 当前不得自动删除 | `cache.db` 重建即恢复空缓存 |
| `plugin-data/phone-use-release/rules.json` | `phone-use@release` (`device_subscribe`) | 更新 `device-context`（`delivery="realtime"`, `emit_watch=false`）与 `media-playback`（`watch_state=true`） | 可随时切回原规则值 | 当前不得自动删除；保留备份 | 备份还原并重连 SSE |
| `workspace/watch/timeline/YYYY-MM.md` | `watch@release` | 按月只追加用户原话、`media` / `mi_health` / `wrist.feedback` 状态事件 | 只追加不失效 | 当前不得自动删除（遵循主仓 `0164`） | 从账本与事件日志回溯 |
| 端侧 `@system.storage` (`akashic_pad_cache_v1`) | `watch-app/` | 每次 `GET /pad` 成功后原位覆盖 | `expires_ts` 到期后渲染层直接忽略过期提议回退空闲态 | 当前不得自动删除，卸载应用时由系统回收 | 联网下次 `GET /pad` 自动覆盖 |

---

## 6. 失败、取消、并发、迁移与回滚

1. **网络与通道故障隔离**：`ntfy` 保持 `2.5s` 硬超时（失败返回 `notify_status="failed"`，不阻断主会话）；`phone_screen_gate` 查询超时 `1.5s` 内 Fail-Open 放行；手表 `:2237` `GET /pad` `3000ms` 超时静默保留本地缓存，仅在过期的提议上强制收起防止误点旧提议。
2. **手机虚拟屏执行冲突与并发防护**：
   - 若锁屏前用户把目标 App 停留在物理主屏最前台导致 `PhoneBridgeController` 返回 `PHONE_APP_IN_USE`，后台 `programmatic.v1` 会话安全停止抢占，并通过 `wrist_notify` / `message_push` 简短告知用户；
   - 同一 `proposal_id` 经 `asyncio.Lock` 保护，只允许被 `approve` 或 `reject` 消费一次，并发双击返回 `duplicate` / `already_settled`，绝不拉起两次 `VirtualDisplay`；
   - 到期扫描协程同样在锁内原子检查 `status == "pending"` 后再结算 `expired`，避免在用户刚点确认的同一毫秒误发超时事件。
3. **平滑迁移与遗产清理（获实现授权后执行）**：
   - `wrist` 与 `mi_health` 从线上 `plugin-src`（`v0.4.2` / `v0.1.5`）演进，先保留 `sprite_state.json` 只读迁移 `notified_ids`；
   - 清理 `watch/WATCH.md` 中已退役的 `wrist.sleep_intent` / `wrist.posture_ack` / `wrist.action` 与固定“更新手表门面”条目（严禁补入任何写死点餐/点歌的场景规则）；
   - 归档移除 `watchface/`、`watchface-probe/`，并将三个未合入的 `interconnect` 实验工作树（`wrist-quickapp`、`android-shell-wrist`、`wrist-plugins`）通过 `git diff` 导出补丁备份后再按授权清理。
4. **一键回滚**：保留线上 `wrist@local v0.4.2`（`1efa827`）与 `mi_health@local v0.1.5`（`f9d2c47`）提交记录，以及旧端侧包 `com.akashic.wrist.release.0.4.0.rpk`；异常时可热切回对应 commit 与恢复 `rules.json` 备份，严禁重启 `akashic-core`（`SEC-003`）。

---

## 7. 分阶段实施方案（待维护者批准本 Spec 后依次执行）

1. **阶段 1 · 数据流对齐与服务端 `wrist v0.6.0` + `mi_health v0.2.0`**：
   - 调整 `phone-use` 规则（`device-context` 切 `realtime` + `emit_watch=false`；`media-playback` 设 `watch_state=true`）；
   - 基于线上 `plugin-src`（`v0.4.2` / `v0.1.5`）实现 `wrist v0.6.0`（中立 `wrist_notify` / `wrist_propose` / `wrist_slots_set`、五道闸门、`/pad` + `/decide`、`wrist.feedback` 到期扫描与 `programmatic.v1` 虚拟屏委托）与 `mi_health v0.2.0`（两阶段久坐补震），先在隔离环境验证。
2. **阶段 2 · 重构「一屏通用拍板器」`watch-app v0.5.0` 并模拟器看图定稿**：
   - 锁定 `aiot-toolkit@1.1.4` + `debug: false` 编出 `com.akashic.wrist.release.0.5.0.rpk`（无业务词、单页二态），通过 `Vela_Miwear5` 无头模拟器验收拍板态、空闲态与过期回退。
3. **阶段 3 · 热激活上线、清理旧端侧与一次性真机联合验收**：
   - 热刷激活 `wrist@local v0.6.0` 与 `mi_health@local v0.2.0`，更新 `watch/WATCH.md`；
   - 经 AstroBox 一次性覆盖升级手表 `com.akashic.wrist v0.5.0`（立即停止 AstroBox 核实蓝牙联网恢复），按第 8 节跑完真机端到端验收（含锁屏后台 `VirtualDisplay` 实际执行），随后归档 `watchface/` 与三个旧实验 worktree。
4. **阶段 4 · 转正合入 `namei32/akashic-plugins` 发版**：
   - 实际佩戴稳定 2～3 天并观察到 `_REVIEW` / `_DREAM` 自主形成一条真实提议闭环后，按授权将 `wrist` 与 `mi_health` 合入 `namei32/akashic-plugins` 发布 `@release`，并将 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 转为 `accepted`。

---

## 8. 端到端验收矩阵（`TST-001`）

1. **手机亮屏避让与锁屏补发（`NTF-003`）**：手机解锁亮屏产生 `screen_unlock` 后，调用 `wrist_notify(..., category="routine")` 或 `wrist_propose(...)`，核实返回 `suppressed_phone_active`、手表不震且不写入 `notified_ids`（也不误记 `expired`）；手机锁屏产生 `screen_off` 后同 ID 重发返回 `sent`，手表 1～2 秒震动弹窗，且**手机通知栏中的 `ntfy` 通知不被自动划掉**（`OBJ-003`）。
2. **强凭证穿透与标题置顶格式（`NTF-003` / `NTF-004`）**：手机亮屏使用中调用 `wrist_notify(title="【取餐 8642】南门12号柜", summary="外卖已放南门保温柜", category="credential")`，穿透亮屏返回 `sent`；手表弹窗标题不含多余 `啾啾 · ` 前缀、核心码 `8642` 首行清晰可见。
3. **`device_state` 槽位覆盖免疫（实测回归）**：手机锁屏（`screen_off`）后立即插入充电器产生 `charging_on`（覆盖 `device_state` 单槽位），再发 `category="routine"` 通知，核实 `phone_screen_gate` 从 `recent_events` 仍识别最近屏幕事件为 `screen_off` 而放行。
4. **腕上拍板点「确认」驱动锁屏手机后台 `VirtualDisplay`（`LNK-003`）**：构造一条提议经 `wrist_propose` 震表；将手机熄屏锁屏揣好；在手表打开 `com.akashic.wrist` 首屏看到该提议并点击确认按钮——核实 `POST /decide` 返回成功、主屏**保持黑屏锁屏**而 `phone-use` 在独立后台 `VirtualDisplay` 启动目标应用执行（如播放音乐或加购，不可逆付款停在结算前），且完成结果经 `wrist_notify` / 主会话回传。
5. **正负反馈写回 `watch/timeline` 闭环（`LRN-002` / `LRN-003`）**：分别验证腕上点击确认（`approved`）、点击拒绝（`rejected`）与已震表提议超时到期（`expired`）均向 `WATCH_EVENTS` 写入 `wrist.feedback`（`state=True`）并正确追加进 `watch/timeline/YYYY-MM.md`；核对 `media-playback` 状态入时间线而 `device-context` 不污染时间线。
6. **`:2237` `/pad` 安全与载荷上限（`LNK-001` / `SEC-001`）**：核实 `GET /pad` 响应 `< 1 KiB`、无 Bearer Token 返回 `401`、响应体绝不含 `action_goal` 字段；端侧离线/断网秒开缓存且本地时间超过 `expires_ts` 后自动收起过期提议不误显。
7. **幂等与防连点（`INT-003`）**：同一 `request_id` 重复提交 `POST /decide` 返回 `duplicate: true` 且仅拉起 1 次 `programmatic` 会话；提议被结算或过期后再次提交 `approve` 不得执行任务。
8. **60 分钟久坐延迟补震协同（`HLT-002`）**：`mi_health` 达到 60 分钟久坐时若手机正亮屏，核实不提前提交 `last_wrist_posture_state="sedentary"`；下一轮同步且手机锁屏后自动补震成功再提交边沿态。

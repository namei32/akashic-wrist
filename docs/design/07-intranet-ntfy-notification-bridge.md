# 07 · 三层协同与 WSL 内网 ntfy 原生通知桥设计

> **演进说明**：本文验证的内网 `ntfy`（`:2238` WebSockets + 小米运动健康单 App 白名单）继续承担下行唤醒与强凭证震表；随 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 退役 Layer 1 Lua 表盘并将 Layer 2 收敛为「一屏通用拍板器」，现行双通道完整规格见 [08 一屏通用拍板器与时间线自学习规格](08-minimal-decision-pad-and-autonomous-learning-spec.md)。

- 对应需求：`OBJ-001`～`OBJ-004`、`INT-001`～`INT-003`、`LNK-001`～`LNK-003`、`SEC-001`～`SEC-003`、`TST-001`
- 对应决策：[0001 双层形态](../decisions/0001-dual-layer-watchface-and-quickapp.md)、[0003 轻关心与快捷键边界](../decisions/0003-light-care-and-shortcut-boundaries.md)、[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联施工图：[04 Akashic 插件联动](04-akashic-plugin-integration.md)、[05 硬件与验证](05-hardware-toolchain-and-verification.md)、[06 主动陪伴与双向联动](06-akashic-companion-linkage.md)

---

## 1. 问题与用户意图

经 REDMI Watch 6（固件 `3.100.043`）真机与 Vela 5.0 镜像实测，表盘与快应用存在两道固件硬约束：
1. Lua 表盘无联网能力，仅能读取系统 `dataman` 与快应用落盘的 `sprite_state.json`，且无 Lua API 或原生表盘小组件枚举能直接拉起第三方快应用；
2. 第三方 Vela 快应用退至后台后会被系统冻结回收，不手动打开快应用时表盘不会自动刷新服务端新提醒。

用户明确希望：
- **保留现有表盘与快应用全部能力**（抬腕见小啾啾、本地体征、「饿了」秒触外卖比价、左滑第 2 屏轻状态上报）；
- 补齐「**不打开快应用也能在手腕实时收到 Akashic 高优提醒**」的通道；
- **纯内网传输**（走 WSL + Tailnet，不经公网第三方推送服务器）；
- 与电脑/手机网页版日常聊天、以及其他手机 App 通知彻底隔离，绝不互相串扰。

---

## 2. 当前真实调用链与状态 Owner

| 职责 | 当前唯一 Owner | 当前状态 |
|---|---|---|
| 表盘门面展示（本地时间/心率/步数 + `sprite_state.json` 复用） | `watchface/src/chiu_face.lua`（Layer 1） | 终稿已真机验收，本轮零改动 |
| 手表主动交互（点饭、提醒列表、第 2 屏轻状态上报） | `watch-app/src/pages/index/index.ux`（Layer 2，`v0.4.0`） | 已升级至 `v7` 真机验收，本轮零改动 |
| 手腕状态投影、提醒队列、动作幂等、晚安免打扰时间戳 | `wrist@local`（`sprite_state.json`） | `v0.3.0` 运行中，待升级 `v0.4.0` 接入内网通知转发 |
| 主动触发源（饭点/周报、久坐/睡眠、外卖取餐码、高优事件） | `scheduler@release`、`watch@release` | 全部统一经 `wrist_reminder_push` 上腕 |
| 官方蓝牙通道与手表原生系统通知弹窗 | 手机端「小米运动健康」（`com.mi.health`） | 已运行，待开启仅放行 `ntfy` 的单 App 白名单 |

---

## 3. 已实测事实、推断与未知边界

### 3.1 已实测事实
1. **固件跳转与小组件边界**：核对 Vela 5.0 镜像全部 `WidgetSubType_*` 枚举与 9 个 Lua 扩展库，无任何第三方快应用跳转或小组件注册入口；手表本机下键设置存在 `persist.downkey.pkgname`（`page_down_key.c`）。
2. **小米运动健康设置核实（2026-12-09 实测）**：手机端「设备 → 系统设置」无按键配置项，但「应用顺序管理」已列出侧载的「啾啾手表」并支持拖至第一位；设备页提供「开启设备消息通知」入口。
3. **社区后台刷表盘方案代价**：`miguelavh/Watchdrip-Xiaomi` 需卸载官方「小米运动健康」换装第三方魔改 APK，且不支持国行 REDMI Watch 6；`Gadgetbridge` 会取代官方同步导致 `mi_health` 断流。二者均不可取。
4. **内网共享边界**：`akashic-core` 容器与 WSL 宿主共享 `/home/namei/.akashic/workspace/runtime/` 与 `plugin-data/wrist-local/`，现行 `wrist.sock` + `akashic-wrist-bridge.service` + Tailscale serve `100.98.48.39:2237` 稳定运行。

### 3.2 推断
- 手机端安装开源 `ntfy` Android 客户端连接 Tailnet `http://100.98.48.39:2238` 并开启小米运动健康单 App 白名单后，可在 1～2 秒内经官方蓝牙协议把短提醒震动弹窗至 REDMI Watch 6。

### 3.3 未知边界（待手机真机实测确认）
1. 手机切 Clash 代理期间 Tailscale VPN 槽位暂时断开，通知将由 WSL 侧 `ntfy` 缓存至 15 分钟 TTL 内待重连投递，超时自动丢弃；重连后的实际投递延迟与小米系统后台保活表现需在真机实测确认。
2. 小米运动健康通知弹窗对中文标题与 36 字正文的折行截断字数，需在首条真机测试通知上确认。

---

## 4. 目标三层协同结构与权限边界

### 4.1 三层职责分工

1. **Layer 1 · Lua 表盘（抬腕陪伴门面）**：全天常驻、零联网耗电，负责时间/电量/心率/步数实时显示、小啾啾立绘陪伴与 AOD 息屏，不承担后台收推送职责。
2. **Layer 2 · Vela 快应用（主动双向控制台）**：用户主动发起动作（点「饿了」秒触外卖比价、看未读列表并标已读、左滑第 2 屏点「准备睡了 / 去动动了 / 喝水 +1」）时使用，顺带刷新表盘 `sprite_state.json`。通过手表下键（若固件允许）或小米运动健康「应用顺序管理」置顶第一位快速进入。
3. **Layer 3 · WSL 内网 `ntfy` 通知桥（啾啾主动实时触达）**：服务端所有高优 `wrist_reminder_push` 同步转发至内网 `ntfy`，手机弹出专属系统通知并经官方蓝牙 1 秒直推手表震动弹窗，表盘上滑通知中心随时可翻。

### 4.2 内网零暴露通信拓扑

```text
Watch / Scheduler / 外卖比价回调
  └─► wrist@local v0.4.0 :: wrist_reminder_push(title, summary, reminder_id, notify=True, priority)
        ├─► [1] 原子写入 sprite_state.json（供快应用 & 表盘消费）
        └─► [2] 经静音与防重闸门检查后，通过容器共享 UDS 发起本地 HTTP POST
              │   /home/namei/.akashic/workspace/runtime/ntfy.sock (mode 0600)
              ▼
    WSL 宿主 ntfy v2.38.4 服务（systemd --user: akashic-wrist-ntfy.service，由 scripts/setup_intranet_ntfy.py 初始化）
        │   · 原生双监听：127.0.0.1:12238（不监听 0.0.0.0）+ runtime/ntfy.sock（mode 0600）
        │   · auth-default-access: deny-all，强随机 Bearer token + 随机私有 topic
        │   · cache-duration: 15m（防断网重连后过期提醒连环轰炸）
        ▼
    Windows Tailscale serve（tcp://100.98.48.39:2238 -> 127.0.0.1:12238，tailnet only）
        ▼
    手机端开源 ntfy Android App（仅订阅该私有 topic）
        ▼
    小米运动健康「设备消息通知」（白名单仅勾 ntfy，隔离电脑聊天与杂项 App）
        ▼
    REDMI Watch 6 原生震动弹窗 + 通知中心留存
```

### 4.3 通知分级与安全隔离边界

| 类别 | `notify` 默认值 | 行为 |
|---|---|---|
| 外卖送达 / 取餐码（`phone.delivery`） | `True`（`high`） | 震表弹窗 + 写 `/sprite` |
| 饭点提醒（11:30 / 17:30）、每周周报（周日 20:00） | `True`（`default`） | 震表弹窗 + 写 `/sprite` |
| 白天久坐关心（`>=90m`、非游戏、非摘表、`>=3h` 冷却） | `True`（`default`） | 震表弹窗 + 写 `/sprite` |
| 高优外部事件（Antigravity 申诉回信、GPT 新模型、LOL/Apex 大更新） | `True`（`high` / `default`） | 震表弹窗 + 写 `/sprite` |
| 晨间睡眠报告汇总（默认克制不震表） | `False` | 仅主会话发送 + 静默更新 `/sprite` |
| 23:30 静默晚安门面切换 | `False` | 仅 `wrist_sprite_set`，绝不震表 |
| 电脑/手机网页日常聊天、Tibo 常规追踪、牛客日常面经、体征例行同步 | 不调用 | 完全不经过 `wrist` 链路 |

### 4.4 三道硬保护红线（代码级执行，不依赖模型自觉）
1. **深夜与晚安硬静音**：北京时间 `23:00–08:30` 或快应用第 2 屏触发的 `dnd_until_ts > now_ts` 生效期间，`wrist@local` 直接抑制 `ntfy` 发送，仅更新 `/sprite`，返回 `notify_status="suppressed_night"` 或 `"suppressed_dnd"`。
2. **同 `reminder_id` 防重震**：持久化记录已震表过的 `reminder_id`；同 ID 在有效期内原地更新（如定时任务重跑或状态覆写）时更新 `/sprite` 文案但不重复推 `ntfy`，返回 `notify_status="deduped"`。
3. **凭据最小权限（`SEC-001`）**：`ntfy` 配置与访问令牌以 `0600` 保存在 `/home/namei/.akashic/workspace/plugin-data/wrist-local/ntfy_config.json`，严禁写入仓库或日志。

---

## 5. 失败、取消、并发、迁移与回滚

1. **故障完全隔离**：`ntfy` 发送采用 `2.5s` 硬超时；若 UDS 不存在、服务未启、鉴权失败或超时，仅记 warning 并返回 `notify_status="failed"`，**绝不抛异常、绝不阻断 `/sprite` 落盘、绝不触发上层重发主会话消息**。
2. **切网离线退化**：手机切 Clash 期间 Tailscale 断开，消息在 WSL 侧 `ntfy` 最多保留 `15m`（`cache-duration: 15m`），超过 15 分钟自动过期清理；15 分钟内切回即补收，超时则仅留主会话记录，彻底杜绝过期消息连环震表。
3. **取消与一键静默**：
   - 临时静默整晚：在快应用第 2 屏点「准备睡了」，立即可将 `ntfy` 静音至次日 08:30；
   - 彻底关闭通道：将 `ntfy_config.json` 中 `enabled` 设为 `false`，或停用 `akashic-wrist-ntfy.service`，零影响 Layer 1/Layer 2 运行。
4. **平滑迁移与回滚**：
   - `wrist_reminder_push` 新增的 `notify`、`priority` 字段均有向后兼容默认值（`notify=True`、`priority="default"`），既有 `scheduler` 与 `WATCH.md` 无需修改即可直接生效；
   - `sprite_state.json` 新增 `notified_ids` 字典，旧文件缺省自动补空字典，无需迁移脚本；
   - 异常时通过 `plugin_install` 热切回 `wrist@local v0.3.0`（commit `d193ec9d4475d5acc1429ff80575f627cb91413f`），严禁触碰正式 `akashic-core` 容器启停（`SEC-003`）。

---

## 6. 持久化状态与规则生命周期表

| 对象与路径 | 单一写入方 | 正常新增与原位更新 | 逻辑失效方式 | 物理删除条件与授权者 | 恢复证据 |
|---|---|---|---|---|---|
| `plugin-data/wrist-local/ntfy_config.json`（`0600`） | 部署脚本 / 用户 | 存放 `enabled`、`socket_path`、`topic`、`token`、`title_prefix`、`timeout_seconds` | `enabled=false` 停发 | 仅用户决定撤销内网通知桥时手动删除 | 缺失时降级为 `disabled` 不报错 |
| `plugin-data/wrist-local/sprite_state.json` (`notified_ids`) | `wrist@local` | 首次向 `ntfy` 发送某 `reminder_id` 成功后写入时间戳 | 超过 7 天在下次写入时裁剪 | 最多保留最新 200 条，随滚动裁剪淘汰 | 丢失仅影响历史去重，不影响投影 |
| `plugin-data/wrist-local/ntfy-data/cache.db` | WSL `ntfy` 服务 | 缓存最近 15 分钟内待投递的短提醒 | 超过 `15m` 由 `ntfy` 自动过期清除 | `ntfy` 按 `cache-duration: 15m` 自动清理过期消息 | 重建即恢复空缓存 |
| `plugin-data/wrist-local/ntfy-data/user.db` | WSL `ntfy` 管理员 CLI | 存储单一内网读写账号及随机 Bearer token | 轮换 token 时撤销旧 token | 仅用户停用服务时手动清理 | 重新创建用户与 token 即可 |

---

## 7. 分阶段实施方案与端到端验收矩阵（TST-001）

### 7.1 分阶段实施
1. **阶段 A · WSL 内网 `ntfy` 服务与 UDS/Tailnet 桥接**：安装开源 `ntfy` Linux amd64 二进制，配置 `deny-all` 鉴权 + 随机私有 topic + `15m` 缓存，启动 `akashic-wrist-ntfy.service`（及 UDS 桥），配置 Tailscale `100.98.48.39:2238 -> 127.0.0.1:12238`。
2. **阶段 B · `wrist@local v0.4.0` 代码实现与单测**：实现 `ntfy_client.py`（纯标准库异步 UDS HTTP POST）、升级 `state.py`（静音与去重闸门）与 `plugin.py`（`wrist_reminder_push` 集成），同步 `wrist-plugins` worktree 并跑通全套单测。
3. **阶段 C · 热刷激活与内网联调**：热激活 `wrist@local v0.4.0`，在宿主机通过 Tailnet `http://100.98.48.39:2238/<topic>/json` 实测收到 `wrist_reminder_push` 触发的真实消息，并验证静音、防重与故障隔离。
4. **阶段 D · 手机端接通真机震表（2026-12-09 实测打通）**：
   - 手机安装开源 F-Droid 正式版 `ntfy-1.25.2-fdroid-release.apk`（不依赖 Google FCM），授予 `POST_NOTIFICATIONS` 与电池优化白名单；
   - **实测陷阱**：默认 HTTP 流模式在 Tailnet TCP 端口下会触发「连接错误 / 正在重新连接」，在 `ntfy` 客户端切至 **WebSockets** 模式后立即稳定在线；
   - 已静默授予「小米运动健康」通知使用权（`com.mi.health/com.xiaomi.fitness.notify.NotifySyncService`），切换至「自定义消息通知」白名单并开启 `ntfy`；
   - 2026-12-09 14:26 CST 实测调用 `wrist_reminder_push` 返回 `notify_status="sent"`（同 ID 二次调用返回 `deduped`），手机 `dumpsys notification` 1 秒内弹出 `io.heckel.ntfy`（`ntfy-high` 通道，标题「啾啾 · 啾啾内网连通」，中文正文无乱码）并交由小米运动健康转发上腕。

### 7.2 验收标准
1. **安全与隔离验证**：`127.0.0.1:12238` 未绑定 `0.0.0.0`；无鉴权访问返回 `403`；带正确 Bearer token 可经 Tailnet `http://100.98.48.39:2238` 订阅。
2. **三道硬保护验证（单测 + 实测）**：
   - `23:00–08:30` 调用 `wrist_reminder_push` 返回 `suppressed_night` 且 `ntfy` 不收包；
   - `dnd_until_ts` 生效时返回 `suppressed_dnd` 且 `ntfy` 不收包；
   - 同 `reminder_id` 二次更新返回 `deduped` 且 `ntfy` 只收 1 包；
   - `notify=False` 返回 `skipped_flag` 且 `ntfy` 不收包；
   - 关闭 UDS 时 `wrist_reminder_push` 依然 `ok=True` 写盘成功并返回 `notify_status="failed"`。
3. **端到端内网链路验证**：经 `wrist@local v0.4.0` 发起测试推送（或在白天窗口验证），容器经 `runtime/ntfy.sock` 成功送达 WSL `ntfy`，Tailnet 订阅端实时收到含正确标题「啾啾 · …」与正文的 JSON 事件。

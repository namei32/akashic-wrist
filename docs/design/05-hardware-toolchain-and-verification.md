# 05 · 硬件实测基线、工具链铁律与验证计划

> **演进说明**：本文保留 REDMI Watch 6 工具链铁律（`aiot-toolkit@1.1.4`、`debug: false`、AstroBox 防掉 Bond 红线）、Tailnet IPv4 `:2237` 与 `SG-2` 小米健康云实测基线；随 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 退役 Lua 表盘及 [0006](../decisions/0006-cyber-symbiote-four-screen-living-world.md) 升级为拍板优先 + 3 屏赛博共生体后，现行端到端验收矩阵见 [08 一屏通用拍板器与时间线自学习规格](08-minimal-decision-pad-and-autonomous-learning-spec.md) 与 [09 赛博共生体规格](09-cyber-symbiote-living-world-spec.md)。

- 对应决策：[0001 双层形态](../decisions/0001-dual-layer-watchface-and-quickapp.md)、[0002 统一角色与视觉规范](../decisions/0002-unified-character-and-glass-ui.md)、[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)、[0005 拍板与自学习](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md)、[0006 3 屏赛博共生体](../decisions/0006-cyber-symbiote-four-screen-living-world.md)
- 关联条款：WBK-003、TST-001～TST-003

## 1. 事实状态矩阵（已实测 / 外部线索 / 未知边界）

### A. 已实测事实（本仓库亲测验证）

| 项目 | 实测结论 | 验证日期与证据来源 |
|---|---|---|
| 目标真机与满屏可视区 | REDMI Watch 6，Xiaomi Vela OS，固件 `3.100.043`，**物理真机无模拟器底部 48px 导航黑条，快应用为完整 `432 × 514 px` 满屏**；官方 `Vela_Miwear5` 模拟器底部 `y=466..513` 存在 48px 虚拟导航黑条，自动化验收图须拼补底边与 R=66 表壳圆角预览 | 2026-12-08，`SG-3` 真机实拍（`v0.1.1 → v0.2.1`） |
| 构建与模拟器工具链隔离 | 编译必须锁定 `aiot-toolkit@1.1.4`（输出 `component: false`）且 `manifest.json` 设 `debug: false`；`aiot-toolkit@2.0.5` 默认 `component: true` 在 Vela 5.0 模拟器与真机均会卡死 `wait render_.sem`。`@aiot-toolkit/emulator@2.0.5` 与 `@miwt/adb` 物理隔离在 `watch-app/.emu-tools/`，经 `ship_rpk.sh` 实现无人值守编包、推包、模拟点击与 gRPC 抓屏 | 2026-12-07～08，`SG-1` / `SG-3`（提交 `0e37498`） |
| 清晰度与图标基线对齐 | 24-bit 真彩预烘焙（严禁 5-bit 减色）+ 深星夜高对比底 + 瓷白硬边卡 + 2.2px 角色贴纸白边真机清晰度过关；真机 MiSans 与模拟器存在 2–3px 垂直基线差，将 2×2 健康图标改为独立 `18×18` RGBA PNG + Flex `align-items: center` 可彻底根治错位 | 2026-12-08，`SG-3` 真机实拍与 `v0.2.1` / `v0.2.2`（提交 `13423d2`） |
| 真机网络通路 | 手表经手机蓝牙 TUN 联网时，访问 `*.ts.net` 会走手机公网 DNS 得 `NXDOMAIN`（`@system.fetch` 报 `code=300`）；改走 Tailnet IPv4 `http://100.98.48.39:2237` + Windows `tailscale serve --tcp=2237`（`tailnet only`）经 WireGuard `tun1` 加密可达 | 2026-12-07 23:24，`SG-1` 真机 `0.1.2.rpk` 命中 `GET /healthz` 200 与 `POST /sprite/ping` 200 |
| 米坛「小程序表盘」能力边界 | 常驻桌面的「小程序表盘」实为 NuttX + LVGL + Lua 表盘（`app/lua/main.lua`），**无 HTTP / Socket / `@system.fetch` / BLE 联网 API**，仅可读系统 `dataman` 与本地文件；Watchdrip（`main.lua` 文件读取实现）与《Shell++》实证 Lua 可用 `io.open("//data/quickapp/files/<pkg>/...", "r")` 读取快应用本地 JSON | 2026-12-08，米坛 14 款表盘与 4 个开源 Lua 仓源码实证 |
| 侧载蓝牙互斥与防掉 Bond 红线 | AstroBox 与「小米运动健康」互斥抢占手表蓝牙；**十几分钟内连续多次 `pm disable-user` / `enable com.mi.health` 并在 AstroBox 间反复抢占经典蓝牙通道会导致 Link Key 失效（`bondState=10`）、触发系统蓝牙配对弹窗且重连报 `Gatt Connection Lmp Timeout`**。必须先在本地模拟器出图定稿，再一次性真机侧载；且 AstroBox 须在首页点「重新连接 REDMI Watch 6」（勿在切换设备抽屉点已配对卡片），装完立即 `am force-stop moe.astralsight.astrobox` 并 `pm enable com.mi.health` 核实恢复 | 2026-12-08，`SG-3` 多轮真机侧载排障实证 |
| 模拟器 `battery.getStatus` 边界 | `Vela_Miwear5` 模拟器调用 `battery.getStatus` 可能返回 `-1`，端侧渲染须加 `level >= 0` 防护 | 2026-12-08，`v0.2.1`（提交 `1314a8f`） |
| 端云双向真机联调与即时触发 | 真机 `v0.3.0` 经手机 Tailscale → `100.98.48.39:2237` → WSL `akashic-wrist-bridge.service` → 容器 UDS `wrist.sock` → `wrist@local` 双向打通：`GET /sprite` 同步门面与未读提醒，`POST /action`（`hungry_order` / `ack_reminders`）全部秒到；`wrist@local v0.2.0` 经 `programmatic.v1` 实现 0 秒直连后台拉起外卖比价 | 2026-12-08，`v0.3.0` + `wrist@local v0.2.0` 真机实测（`eat_1796716845447_6844` / `ack_1796716869687_5240`） |
| Lua 表盘跨层读取与固件扩展库边界（`SG-3B`） | 使用 EasyFace 4.23（`DeviceType=565`、`432×514`）编译的探针与正式「啾啾星夜门面」表盘在 REDMI Watch 6 固件 `3.100.043` 真机实证：**`FS: OK`**（可直接 `io.open` 读取 `com.akashic.wrist` 落盘的 `sprite_state.json`）。同时对照 Vela 5.0 官方 `nuttx` 镜像（`nuttx_linit.c` `g_loadedlibs`）实锤全部 9 个 Lua 扩展库：`lvgl`、`dataman`、`activity`（仅含 `APPID` 与 `isShown`）、`animengine`、`topic`、`miwear`、`screen`、`navigator`（仅含 `finish`）、`vibrator`（含 `start`/`cancel`）；**固件无 Lua 拉起第三方快应用接口** | 2026-12-08，`SG-3B` 真机实测 + Vela 5.0 镜像核验 |
| 小米健康云延迟与分桶实测（`SG-2`） | 国行 `hlth.io.mi.com`（`sid=miothealth`，官方 `longPolling` 扫码免密授权 `0600` 落盘）48 小时实测：**`heart_rate` 144 条**（间隔中位 600s / 10 分钟、最大 2400s，最新上云延迟 **8.9 分钟**）；**`steps` 179 条**（粒度 **60s / 1 分钟**，最新上云延迟 **11.9 分钟**，存在手表 `22***39` 与手机 `hl***31` 双 `sid` 源，必须采用 `daily_report` 聚合步数官方去重防翻倍，1 分钟细粒度桶用于久坐计算）；**`sleep_daily_report` & `sleep_segments`** 晨起完整产出（总时长 323 分钟、深睡 91 / 浅睡 232 / 清醒 3、评分 60、均心率 60）。据此定稿 **`stale_after = 45 分钟`**、**`sit_alert_minutes = 60 分钟`** | 2026-12-08 17:08 CST，`SG-2` 实测（`spikes/mi_health_probe.py` + `mi_health@local`） |
| 无线 ADB + AstroBox 无人值守侧载与跨 WSL2 mDNS 寻址（`SG-7`） | Xiaomi 14（HyperOS / `23127PN0CC`）+ REDMI Watch 6 真机实证：① 手机开 Clash/VPN 时无线调试设置页会显示虚拟 TUN IP（如 `172.19.0.1`），实连走局域网真实 IP（如 `192.168.31.110`）；配对后持久化手机序列号指纹（`paired_adb_serial`），每次连接端口漂移时借道 Windows 宿主机网卡发起 RFC 6762 `_adb-tls-connect._tcp.local` DNS-SD 组播查询即可自动寻址重连；② 先冷启并轮询 AstroBox 首页 UI 就绪（约 4–6 秒），再单次 `pm disable-user --user 0 com.mi.health` 并等待 `[ACL BR/EDR:N LE:N]` 释放，随后点 AstroBox 首页「重新连接 REDMI Watch 6」；③ UIAutomator 驱动「安装快应用 → 浏览 → 下载 → 选中 `.rpk` → 确定」并监听 `LiveActivity` logcat 至 `100%` + `removed successfully`（`2.27 MiB` 实测约 20 秒装完）；④ **严禁在手表快应用处于前台运行时热覆盖 `.rpk`**（内存中的旧进程访问被删改资源会触发 Vela/NuttX 复位），侧载前须校验网关近 35 秒无手表请求（`--require-watch-idle-sec 35`）；⑤ `finally` 无条件强退 AstroBox、`pm enable com.mi.health` 并拉起，8 秒内 `[ACL BR/EDR:Y LE:N]` 无损回连且 Bond 完整 | 2026-12-16 `SG-7` 真机实测（`v0.17.1` / `v0.18.0` / `v0.19.0` 无线侧载 + 提交 `d081f18` mDNS 自动寻址） |
| Vela NuttX 原生加速度计回调重入红线（`SG-4`） | REDMI Watch 6 固件 `3.100.043` 上 `@system.sensor` `subscribeAccelerometer` 实测单位为 **`m/s²`**（静止基线 `9.801–9.855`，`interval: 'ui'` 约 `15.8 Hz`）；**但在 `callback(ret)` 原生 C 调用栈内同步调用 `sensor.unsubscribeAccelerometer()` 会因 NuttX 扁平无 MMU 地址空间下的 `uORB` 监听结构体重入释放（Use-After-Free）直接触发硬件看门狗黑屏复位**（约 23 秒静默重启）。因此生产默认**停用硬件加速度计**（`tuneAccelEnabled: false`，久坐起雾改为触屏轻点两下擦散），且任何诊断订阅退订必须经 `setTimeout(..., 50)` 异步脱离原生 C 回调栈 | 2026-12-16 16:55 & 22:04 真机遥测与蓝牙链路复位排查（`v0.19.1` 提交 `1516bf1`） |

### B. 外部参考线索（来自 `kllss/redmi-watch-6-vela-input`，待本机复核）

- 触屏点击可用；旋转表冠仅间接产生约 `3.1 px / scroll` 事件；加速度计约 `11 Hz` 可用；振动仅 `short` / `long` 两档；实体返回键 `onBackPress` 四轮测试未触发；无陀螺仪。
- 施工影响：所有弹层必须在屏内提供明确可点的关闭按钮，不依赖硬件返回键。

### C. 未知边界（进入 Spike Gates，未实测前禁止凭假设写死）

- MVP 阶段的 4 个硬件/云端未知边界（`SG-1`、`SG-2`、`SG-3`、`SG-3B`）均已完成真机或固件镜像实证；
- 随 [0006](../decisions/0006-cyber-symbiote-four-screen-living-world.md) 与 [09 赛博共生体规格](09-cyber-symbiote-living-world-spec.md) 引入体感甩腕与 3 屏实时同频，新增 3 项**待真机佩戴采样回填**门禁（`v0.17.1` 已于 2026-12-16 覆盖装机并带 `POST /debug/telemetry` + `tuning` 热调参）：
  - **`SG-4`（待真机实测）**：REDMI Watch 6 固件 `3.100.043` 上 `@system.sensor` `subscribeAccelerometer` 的实际单位（`m/s²` vs `g`）、回调频率、甩腕两下峰值范围与 `onHide()` 退订后无残留唤醒（当前已以自适应 EMA 基线 + 45s 自动退订 + 3 连点擦雾兜底，且可经 `wrist_diag_service.py diag-on --sensor` 采集 15s 单次样本并通过 `tuning` 热调参）。
  - **`SG-5`（待真机实测）**：第 1 屏同时运行静态底图 + 环境/音符覆层 + 角色律动 + 最多 3 枚星砂球 + 瞬态烟花的真机帧率与内存表现。
  - **`SG-6`（待真机实测）**：3 屏 `<swiper>` 切屏流畅度、前台 10 秒轮询 `/world` 及听歌态 5 分钟常亮滚歌词在日常佩戴下的实际续航表现（以及锁屏下后台 `VirtualDisplay` 音频焦点与蓝牙耳机出声表现）。

## 2. Spike Gates 验证计划与状态

### `SG-1`：端云网络通路与工具链验证 — **已通过（2026-12-07）**
- 结论已全部入表（锁定 `aiot-toolkit@1.1.4`、`debug: false`、Tailnet IPv4 `100.98.48.39:2237`）。

### `SG-3`：真机满屏星夜瓷白视觉与独立图标验收 — **视觉部分已通过（2026-12-08，`v0.2.2`）**
- 已交付自动化编包截屏流水线 `watch-app/scripts/ship_rpk.sh`，真机实拍确认清晰度过关并完成 2×2 独立图标 Flex 对齐修复。

### `SG-3B`：Lua 表盘跨层文件互通与入口实测 — **已通过（2026-12-08）**
- 最小探针 `akashic-probe-rw6.bin` 真机实证 `FS: OK` 与 `require("activity")`，[0001](../decisions/0001-dual-layer-watchface-and-quickapp.md) 已转正为 `accepted`。

### `SG-2`：小米健康云体征实测 — **已通过（2026-12-08）**
- 通过官方扫码通道（`spikes/mi_health_qr_auth.py`）免密落盘 `0600` 只读凭据，运行 `spikes/mi_health_probe.py --hours 48` 完成真云端采样，确认 8.9–11.9 分钟上云延迟、1 分钟步数桶、双 `sid` 须走 `daily_report` 聚合去重与完整睡眠日报告；`mi_health@local` 已热激活并接通 `USER_INFORMATION` 与 `wrist@local /sprite`，[0004](../decisions/0004-network-topology-and-plugin-contracts.md) 已转正为 `accepted`。

### `SG-7`：无线 ADB + AstroBox 零人工安全侧载闭环 — **已通过（2026-12-16，`v0.17.1`）**
- 在 Xiaomi 14 + REDMI Watch 6 上完整跑通零人工无线刷表：WSL2 `@miwt/adb` 推包至 `/sdcard/Download/akashic-wrist/` → 单次 `pm disable-user --user 0 com.mi.health` 并等 `[ACL BR/EDR:N LE:N]` 释放 → AstroBox 首页点「重新连接 REDMI Watch 6」→ UIAutomator 驱动「安装快应用 → 浏览 → 下载 → 选中 `.rpk` → 确定」→ 监听 AstroBox `LiveActivity` logcat 至 `100%` 且 `removed successfully`（~20s）→ `finally` 强退 AstroBox、`pm enable com.mi.health` 并拉起，8s 内 `[ACL BR/EDR:Y LE:N]` 无损回连且 Bond 完整。整套状态机与 4 小时冷却锁已固化至 `scripts/auto_sideload_watch.py`。

### `SG-4` / `SG-5` / `SG-6`：真机遥测、60fps 流畅度重构与 NuttX 稳定性收口 — **已实测收口（2026-12-16，`v0.17.1` → `v0.19.2`）**
- **`SG-4` 加速度计基线与 NuttX 回调安全策略**：REDMI Watch 6 固件 `3.100.043` 回调单位确认为 **`m/s²`**（静止基线 `9.801–9.855`），`interval: 'ui'` 实测采样率 **`15.8–15.9 Hz`**，轻晃 `max_delta=2.423`，甩腕 `max_delta=8.318`。真机进一步发现 Vela NuttX 在传感器 C 回调内同步执行 `unsubscribeAccelerometer()` 会触发硬复位，已在 `v0.19.1+` 默认停用硬件加速度计（`accel_enabled: false`），改以零功耗触屏轻点两下擦雾为主路径，并对可选诊断回调强制 `setTimeout` 异步解耦。
- **`SG-5` / `SG-6` 60fps 实色快路径与会话功耗**：真机前台实测 `4.4 分钟` 电量 `97% → 97%`、`world_err=0`、`world_rtt=641–692ms`、`mind_rtt=168–631ms`；针对首版 `216×257 → 432×514` 2× 软件放大与半透明叠绘导致的掉帧，已在 `v0.18.0+` 完成全量 41 张 PNG 1:1 物理像素烘焙、第 2/3 屏零背景位图 + 100% 实色不透明卡片、起雾期互斥卸载天气粒子层（省 `888 KB` RGBA 显存）与常态静止策略（`.rpk` `2.27 MiB`）。

## 3. MVP 端到端验收清单（TST-001）

所有阶段合并交付前，必须按真实行为逐项实测通过（记录日期与实测结果）：

1. **视觉与离线首帧**：断开手机网络或关闭服务端，打开手表快应用仍能在 1 秒内渲染完整星夜瓷白满屏界面、本地时间与最近缓存态，不白屏、不出现任何“手机未连接”技术栏。
2. **双速投影与体征回退**：联网打开快应用，命中 `GET /sprite`（`< 2 KiB`、响应 `< 500ms`）；验证 Agent 写入的问候语正常显示，到期后自动回退为基础体征陪伴态；模拟体征陈旧时数字与文案正确降级。
3. **鉴权与幂等防重**：无令牌或错令牌访问 `/sprite` 与 `/action` 返回 `401`；重复发送同一 `action_id` 的 `"hungry_order"` 请求，第二次返回 `duplicate: true` 且 `WATCH_EVENTS` 仅收到 1 条事件。
4. **“饿了”与“提醒”真闭环**：在 REDMI Watch 6 真机点击「饿了」，手表 200ms 内弹本地轻确认层，服务端触发外卖比价（只加购物车不付款）并把短结果回推至主会话与手表「提醒」角标；点击「提醒」查看摘要并标已读后角标清零。
5. **原生功能保护**：使用快应用并退出后，手表系统通知、下滑控制中心、计步/心率与侧键均正常可用。

# 05 · 硬件实测基线、工具链铁律与验证计划

- 对应决策：[0001 双层形态](../decisions/0001-dual-layer-watchface-and-quickapp.md)、[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联条款：WBK-003、TST-001～TST-003

## 1. 事实状态矩阵（已实测 / 外部线索 / 未知边界）

### A. 已实测事实（本仓库亲测验证）

| 项目 | 实测结论 | 验证日期与证据来源 |
|---|---|---|
| 目标真机与屏幕 | REDMI Watch 6，Xiaomi Vela OS，固件 `3.100.043`，屏幕 `432 × 514 px` | 2026-12-07，`SG-1` 真机实测 |
| 构建工具链锁定 | 必须锁定 `aiot-toolkit@1.1.4`（输出 `component: false`）且 `manifest.json` 设 `debug: false`；`aiot-toolkit@2.0.5` 默认 `component: true` 在 Vela 5.0 模拟器与真机均会卡死 `wait render_.sem` 不出画面 | 2026-12-07，`SG-1` `spikes/watch-ping/` |
| 模拟器探针 | 官方模拟器 `vela-miwear-watch-5.0`（`redmi_watch` 432×514）`onReady()` 自动双探针通过：`GET` 200（307ms）、`Bearer POST` 200（101ms），纯 ASCII 颜文字无缺字 | 2026-12-07，`SG-1` |
| 真机网络通路 | 手表经手机蓝牙 TUN 联网时，访问 `*.ts.net` 会走手机公网 DNS 得 `NXDOMAIN`（`@system.fetch` 报 `code=300`）；改走 Tailnet IPv4 `http://100.98.48.39:2237` + Windows `tailscale serve --tcp=2237`（`tailnet only`）经 WireGuard `tun1` 加密可达 | 2026-12-07 23:24，`SG-1` 真机 `com.akashic.wrist.probe.release.0.1.2.rpk`（8.6 KB）命中 `GET /healthz` 200 与 `POST /sprite/ping` 200（Bearer 验权落盘 `bytes=67`） |
| 侧载蓝牙互斥 | 经 AstroBox 侧载 `.rpk` 后，AstroBox 会抢占手表蓝牙通道导致「小米运动健康」报 `errorCode: 2011` 断网；退出 AstroBox 后台进程待「小米运动健康」重连后恢复正常 | 2026-12-07，`SG-1` 真机排障 |
| 模拟器可视高度与自动截屏 | 官方 `vela-miwear-watch-5.0` 镜像屏幕底部 `y=466..513` 保留 48px 系统导航区，快应用安全可视高度为 `432 × 466 px`；经隔离 `.emu-tools`（`@aiot-toolkit/emulator@2.0.5`）可全自动启动、推包、模拟点击并 gRPC 抓屏；物理真机固件不支持蓝牙远程抓屏 | 2026-12-08，`SG-3` 模拟器实测（`sg3_home.png` / `sg3_eat_modal.png`） |

### B. 外部参考线索（来自 `kllss/redmi-watch-6-vela-input`，待本机复核）

- 触屏点击可用；旋转表冠仅间接产生约 `3.1 px / scroll` 事件；加速度计约 `11 Hz` 可用；振动仅 `short` / `long` 两档；实体返回键 `onBackPress` 四轮测试未触发；无陀螺仪。
- 施工影响：所有弹层必须在屏内提供明确可点的关闭按钮，不依赖硬件返回键。

### C. 未知边界（进入 Spike Gates，未实测前禁止凭假设写死）

1. **`SG-2` 待测**：国行「小米运动健康」后台将 REDMI Watch 6 步数、心率、睡眠同步到 `hlth.io.mi.com` 的真实延迟、时间桶粒度及久坐判定精度。
2. **`SG-3` 待测**：
   - Vela 5.0 渲染引擎是否支持 `backdrop-filter`，以及预烘焙半透明 PNG 玻璃底图 + 破框叠层在真机上的实际清晰度与内存占用；
   - 常用非 ASCII 颜文字在真机 MiSans 上的缺字情况；
   - 原生表盘快捷组件跳转至第三方 `.rpk` 快应用的真实路径与切入耗时。

## 2. Spike Gates 验证计划

### `SG-2`：小米健康云体征实测
- **执行工具**：`spikes/mi_health_probe.py` + 本地 `0600` 只读账号凭据。
- **采集样本**：
  1. 正常佩戴静止 40+ 分钟后起身走动 3 分钟，每隔 5 分钟轮询一次云端心率与步数接口，记录手表数据真正出现在云端的最大/中位延迟与时间桶粒度；
  2. 读取最近一晚完整睡眠分期记录，确认次日晨起报告可见时机。
- **产出决策输入**：确定 `HLT-001` 的 `stale_after` 分钟数与 `HLT-002` 的久坐连续静坐窗口；完成后回填本表并将 [0004](../decisions/0004-network-topology-and-plugin-contracts.md) 转为 `accepted`。

### `SG-3`：真机优香风玻璃视觉与入口实测
- **执行步骤**：
  1. 将 [01 视觉规范](01-visual-and-asset-spec.md) 的预烘焙底图、破框人物与文本层打包进 `aiot-toolkit@1.1.4` 最小 `.rpk`；
  2. 先在官方模拟器核对 `432×514` 布局无裁切，再经 AstroBox 侧载至 REDMI Watch 6 真机（侧载后立即退出 AstroBox）；
  3. 实拍核对屏弧边距、时间对比度、毛玻璃通透度、字体无缺字，并记录从手表表盘/快捷入口打开快应用的耗时与返回系统手势是否正常。
- **产出决策输入**：确认是否采用纯预烘焙切图 + 数字切图，以及第一阶段入口方案，并将 [0001](../decisions/0001-dual-layer-watchface-and-quickapp.md) 转为 `accepted`。

## 3. MVP 端到端验收清单（TST-001）

所有阶段合并交付前，必须按真实行为逐项实测通过（记录日期与实测结果）：

1. **视觉与离线首帧**：断开手机网络或关闭服务端，打开手表快应用仍能在 1 秒内渲染完整优香风玻璃界面、本地时间与最近缓存态，不白屏、不出现任何“手机未连接”技术栏。
2. **双速投影与体征回退**：联网打开快应用，命中 `GET /sprite`（`< 2 KiB`、响应 `< 500ms`）；验证 Agent 写入的问候语正常显示，到期后自动回退为基础体征陪伴态；模拟体征陈旧时数字与文案正确降级。
3. **鉴权与幂等防重**：无令牌或错令牌访问 `/sprite` 与 `/action` 返回 `401`；重复发送同一 `action_id` 的 `"hungry_order"` 请求，第二次返回 `duplicate: true` 且 `WATCH_EVENTS` 仅收到 1 条事件。
4. **“饿了”与“提醒”真闭环**：在 REDMI Watch 6 真机点击「饿了」，手表 200ms 内弹本地轻确认层，服务端触发外卖比价（只加购物车不付款）并把短结果回推至主会话与手表「提醒」角标；点击「提醒」查看摘要并标已读后角标清零。
5. **原生功能保护**：使用快应用并退出后，手表系统通知、下滑控制中心、计步/心率与侧键均正常可用。

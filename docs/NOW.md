# 当前活跃工作（NOW）

本文件只记录当前尚未完成或受阻的事项；一项工作完成并验收后立即删除，不保留“已完成”流水账。

## 1. `SG-3B`：Lua 表盘跨层读取与入口实测（阻塞 `0001` 双层方案转正）

- **背景**：`SG-3` 快应用视觉与清晰度已于 2026-12-08 在 REDMI Watch 6 真机完成多轮精修并验收通过（`v0.2.2`，满屏 `432×514` 深星夜高对比 + 瓷白硬边 + 独立健康图标 Flex 对齐）；同期调研证实米坛「小程序表盘」本质为 NuttX + LVGL + Lua 表盘，**不可直接联网**，需走「Lua 表盘 + 快应用」双层方案。
- **目标**：构建最小 Lua 表盘探针（`.bin`/`.face`）安装到 REDMI Watch 6 固件 `3.100.043`，实测两项关键能力：
  1. Lua 表盘能否通过 `io.open("//data/quickapp/files/com.akashic.wrist/...", "r")` 读取快应用写入的本地状态 JSON；
  2. 表盘触摸交互能否直接拉起 `com.akashic.wrist` 快应用，并记录真实切入耗时与返回系统手势体验。
- **验收边界**：将实测结论回填至 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md) 与 [0001 双层形态](decisions/0001-dual-layer-watchface-and-quickapp.md)，并将 `0001` 转为 `accepted`。

## 2. `SG-2`：小米健康云体征延迟与分桶粒度实测（阻塞 `mi_health` 阈值定稿）

- **目标**：导入国行小米账号只读凭据，在日常佩戴下运行 `spikes/mi_health_probe.py`，实测 REDMI Watch 6 同步至 `hlth.io.mi.com` 的真实延迟、心率/步数时间桶粒度及睡眠报告产出时机。
- **验收边界**：
  - 拿到连续观测样本（至少覆盖一次静坐→起身、一次步数增长与一次睡眠记录查询），明确 `stale_after` 分钟数与久坐判定窗口。
  - 将实测数据回填至 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md) 与 [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md)，并将 `0004` 中待验证项转正。
- **接手限制**：需要用户提供或协助提取本机小米健康账号只读凭据（本地 `0600` 存放，严禁入库）。

## 3. `wrist` 与 `mi_health` 服务端插件 MVP 实现（可与 `SG-3B` 并行启动，阈值待 `SG-2` 定稿）

- **目标**：在 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）按 [03 端云协议](design/03-watch-server-protocol.md) 与 [04 Akashic 插件联动](design/04-akashic-plugin-integration.md) 实现双插件、本地 UDS 窄监听入口及“饿了”快捷触发闭环，并接入 `watch-app` 真机 `@system.fetch` 联调。
- **验收边界**：隔离实例下通过 `GET /healthz`、`GET /sprite`（含到期回退与 `< 2 KiB` 载荷检查）、`POST /action`（含幂等去重与 401 鉴权拦截），并真机联调触发一次外卖比价（只加购物车）。

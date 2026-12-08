# 当前活跃工作（NOW）

本文件只记录当前尚未完成或受阻的事项；一项工作完成并验收后立即删除，不保留“已完成”流水账。

## 1. Layer 1 正式 Lua 门面表盘 + `activity` 一键直拉快应用 + 白线稿 AOD

- **背景**：2026-12-08 已在 REDMI Watch 6 真机连续打通：`v0.3.0` 快应用与 `wrist@local v0.2.0`（`programmatic.v1` 即时触发）双向端云联调、以及 `SG-3B` Lua 表盘跨层读取 `sprite_state.json`（`FS: OK` + 探测到原生 `require("activity")` 模块）；[0001 双层形态](decisions/0001-dual-layer-watchface-and-quickapp.md) 已转正为 `accepted`。
- **目标**：
  1. 在 Lua 表盘中按 [01 视觉规范](design/01-visual-and-asset-spec.md) 1:1 落地正式星夜瓷白优香风门面（直读 `com.akashic.wrist` 落盘的 `sprite_state.json` 展示动态问候、心情、表情切图与未读提醒角标，同时用 `dataman` 实时显示真机心率/步数/电量/时间）；
  2. 验证 `require("activity")` 导出方法，实现点击门面快捷区一键拉起 `com.akashic.wrist` 快应用；
  3. 配套纯黑底淡紫白线稿低功耗息屏（AOD）。
- **验收边界**：真机抬腕秒显同步状态、原生左右滑/下滑通知/上滑控制中心完好、点快捷区顺畅进入快应用且息屏 AOD 正常显示。

## 2. `SG-2`：小米健康云体征延迟与分桶粒度实测 & `mi_health` 插件实现（阻塞 `0004` 健康阈值转正）

- **目标**：导入国行小米账号只读凭据，运行 `spikes/mi_health_probe.py` 实测 REDMI Watch 6 同步至 `hlth.io.mi.com` 的延迟、时间桶粒度与睡眠报告产出时机；随后在 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）实现 `mi_health` 插件并注册 `USER_INFORMATION`，接入 `wrist@local` 展示真实体征。
- **验收边界**：
  - 确定 `stale_after` 分钟数与久坐判定窗口，回填 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md) 与 [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md) 并转正 `0004`；
  - `wrist@local` 经 `USER_INFORMATION_READ` 拉到新鲜体征并在手表 2×2 健康卡显示真实心率/步数/久坐/活力。
- **接手限制**：需要用户提供或协助提取本机小米健康账号只读凭据（本地 `0600` 存放，严禁入库）。

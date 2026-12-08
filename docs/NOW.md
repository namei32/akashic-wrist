# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · 手表端终稿收口与一次性侧载（`design/06` 阶段 4）

- 服务端阶段 1～3（`mi_health v0.1.2` 单调序号防撞键与摘表防护、`scheduler` 午饭/晚饭/周报分级上腕、`WATCH.md` 融合久坐/睡眠/23:30 晚安/外卖取餐码/高优事件上腕）已落地；剩余端侧收口待攒齐一次性经 AstroBox 侧载：
  1. 清理 Layer 1 表盘「啾啾星夜门面」（`watchface/src/chiu_face.lua`）底边 `ACT:` 调试黑条，补齐快捷区中文轻提示与戳小人 `vibrator` 轻震动；
  2. （可选，按 [`2026-12-08 多维联动构想`](spark/2026-12-08-wrist-akashic-linkage-ideas.md) 评估后决定）Layer 2 快应用左滑二屏轻状态卡（「准备睡了」一键晚安开关 / 「去动动了 / 喝水 +1」）。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版

- 当前 `wrist@local`（`v0.2.1`）与 `mi_health@local`（`v0.1.2`）运行在本地热装态，源码位于 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）。
- 待联动实际佩戴稳定两三天后，按授权将两款插件提 PR 合入 `namei32/akashic-plugins` 并发布为 `@release` 正式包。

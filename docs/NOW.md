# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · Akashic 主动陪伴与手表双向联动落地（`design/06`）

- 按 [`06 主动陪伴与双向联动`](design/06-akashic-companion-linkage.md) 分 4 阶段实施并逐项实测验收：
  1. 修复 `mi_health@local` 中 `mi_health.posture` 同日第二次回落 `active` 撞键被 Watch 去重丢弃的缺陷（引入持久化 `posture_transition_seq`，升至 `v0.1.2` 并热刷验证）；
  2. 为 `scheduler@release` 的「午饭提醒」「晚饭提醒」「每周周报提醒」补齐分级上腕回写（保持「Tibo 追踪」不上腕），落实失败隔离与高优情境保护；
  3. 在 `workspace/watch/WATCH.md` 补齐 `[每天 23:30][长期]` 静默晚安门面点检与高优外部事件（Gmail 申诉 / GPT 发布 / LOL·Apex 大更新）上腕短摘要；
  4. 收口 Layer 1 表盘「啾啾星夜门面」终稿（删底边 `ACT:` 调试黑条、补快捷区中文提示与戳小人 `vibrator` 轻震动），一次性经 AstroBox 侧载真机复验。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版

- 当前 `wrist@local`（`v0.2.1`）与 `mi_health@local`（`v0.1.1`）运行在本地热装态，源码位于 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）。
- 待 `design/06` 联动稳定佩戴验证后，按授权将两款插件提 PR 合入 `namei32/akashic-plugins` 并发布为 `@release` 正式包。

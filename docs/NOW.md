# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · `v0.19.2` 真机无线覆装与日常佩戴观察

- 宿主网关 `akashic-wrist-bridge.service` 已上线 `GET /pad` 过期 `companion_line` 自动净化、`phone.job` 营销假星砂过滤与第 3 屏「懂你也在替你盯」（`schema_version: 3`）数据合成；待手机亮屏解锁且手表停留在系统表盘时，运行 `python3 scripts/auto_sideload_watch.py --rpk watch-app/dist/com.akashic.wrist.release.0.19.2.rpk` 完成真机覆装并清理临时 `wrist_tuning.json` 覆写。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版与决策转正

- 待整套链路在实际佩戴中稳定运行并观测到 `watch` 自主学习提议与「啾啾想懂你 → 她眼中的你」夜间记忆印证闭环后，按授权将线上 `wrist`（`v0.7.0`）与 `mi_health`（`v0.2.0`）提 PR 合入 `namei32/akashic-plugins` 发布为 `@release` 正式包（同步在 `wrist` 插件侧为 `wrist_express` 衍生的 `companion_line` 补齐原生过期回收），并将 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 与 [0006](decisions/0006-cyber-symbiote-four-screen-living-world.md) 转为 `accepted`。

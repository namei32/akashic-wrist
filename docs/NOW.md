# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · `v0.18.0` 流畅度重构版待冷却窗覆装与日常佩戴复测

- `v0.17.1` 已于 2026-12-16 真机实测拿回 `SG-4` 加速度计基线（`m/s²`、`9.801`、`15.8 Hz`）与会话 RTT/功耗基线，并已热下发 `poll_ms=20000` / `accel_auto_stop_ms=15000` / `accel_alpha=0.06` / `accel_ratio=0.45` 减负；针对实测反馈的界面发卡，已完成 `v0.18.0` 全量 1:1 零缩放、2/3 屏零大图实色快路径、常态零无限动画与强峰冻结基线 EMA 重构并通过无头 Vela 模拟器验收。
- 待 4 小时蓝牙防掉 Bond 冷却窗过后，运行 `auto_sideload_watch.py` 一键无线覆装 `com.akashic.wrist.release.0.18.0.rpk`，验证真机 60fps 切屏/点击手感、甩腕擦雾触发率与日常佩戴续航，结论回填 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md)。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版与决策转正

- 待整套链路在实际佩戴中稳定运行并观测到 `watch` 自主学习提议与「啾啾想懂你」夜间记忆印证闭环后，按授权将线上 `wrist`（`v0.7.0`）与 `mi_health`（`v0.2.0`）提 PR 合入 `namei32/akashic-plugins` 发布为 `@release` 正式包，并将 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 与 [0006](decisions/0006-cyber-symbiote-four-screen-living-world.md) 转为 `accepted`。

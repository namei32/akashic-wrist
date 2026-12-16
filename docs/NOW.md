# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · `v0.17.1` 日常佩戴实测与 `SG-4`/`SG-5`/`SG-6` 遥测回填

- `com.akashic.wrist.release.0.17.1.rpk`（含 `v0.16.0` 3 屏闭环 + `v0.17.0` 暮光星云视效 + `v0.17.1` 服务端 `tuning` 热调参与按需遥测 `POST /debug/telemetry`）已于 2026-12-16 经无线 ADB + AstroBox UIAutomator 零人工覆盖安装至 REDMI Watch 6，并已无损恢复小米运动健康蓝牙连接（`[ACL BR/EDR:Y LE:N]`）；WSL2 端已开启 15 分钟诊断与加速度计采样窗口（`wrist_diag_service.py diag-on --minutes 15 --sensor`）。
- 手机切回 Tailscale 在线并打开手表端 Akashic 后，采集并回填 `SG-4`（加速度计单位、采样频率、甩腕峰值阈值）、`SG-5`（3 屏同频真机帧率与内存）、`SG-6`（Apple Music 滚歌词续航与锁屏后台 `VirtualDisplay` 音频焦点表现）及第 2 屏夜间记忆印证闭环至 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md)，必要时直接通过 `wrist_diag_service.py set` 零刷表热调参。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版与决策转正

- 待整套链路在实际佩戴中稳定运行并观测到 `watch` 自主学习提议与「啾啾想懂你」夜间记忆印证闭环后，按授权将线上 `wrist`（`v0.7.0`）与 `mi_health`（`v0.2.0`）提 PR 合入 `namei32/akashic-plugins` 发布为 `@release` 正式包，并将 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 与 [0006](decisions/0006-cyber-symbiote-four-screen-living-world.md) 转为 `accepted`。

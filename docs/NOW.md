# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · `v0.16.0` 一次性真机覆盖侧载与日常佩戴实测

- 在方便切换手表蓝牙的时机，将已通过模拟器 3 屏 5 态验收的 `com.akashic.wrist.release.0.16.0.rpk`（3 屏闭环：① 实时生活同频 + `hero_study`/`hero_cold` → ② 啾啾想懂你 `不是/不清楚/是的` 动态问答 → ③ 她眼中的你成长手账）经 AstroBox 一次性覆盖安装至 REDMI Watch 6，装完立即强退 AstroBox 并确认小米运动健康与手机 `ntfy` 恢复在线。
- 在日常佩戴中持续观察实测：第 2 屏问答夜间复盘/Dream 吸收进 `user-current.md`/`MEMORY.md`/`symbiote-diary.json` 与次日续题闭环、Apple Music 双行同步滚歌词续航、`SG-4` 久坐起雾后的真机甩腕唤醒手感（结论回填 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md)），以及锁屏下后台 `VirtualDisplay` 音频焦点与蓝牙耳机出声表现。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版与决策转正

- 待整套链路在实际佩戴中稳定运行并观测到 `watch` 自主学习提议与「啾啾想懂你」夜间记忆印证闭环后，按授权将线上 `wrist`（`v0.7.0`）与 `mi_health`（`v0.2.0`）提 PR 合入 `namei32/akashic-plugins` 发布为 `@release` 正式包，并将 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 与 [0006](decisions/0006-cyber-symbiote-four-screen-living-world.md) 转为 `accepted`。

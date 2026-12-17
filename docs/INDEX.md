# Akashic Wrist 项目阅读索引

本项目为 REDMI Watch 6（Xiaomi Vela OS，`432×514`）打造**零业务硬编码**的 Akashic 伴生手腕体验：归还原生表盘自由，以**「`:2238` 内网原生通知唤醒 + `:2237` 拍板绝对优先 & 3 屏赛博共生体（实时生活同频 / 啾啾想懂你问答 / 她眼中的你手账）+ `watch` 时间线自学习 + 锁屏手机后台 `VirtualDisplay` 执行」**形成完整闭环，同时保留手机通知栏不自动清理、全静音零外放与被动体征感知。

每个新会话先读本文件，再按任务边界沿下表读取需求、有效决策与技术设计。索引只负责路由，不复制需求正文。

## 1. 固定入口

1. 任何任务先读 [设计原则](projectneed.md#设计原则每个任务必读)，明确项目允许改动与禁止越界的红线。
2. 改动代码或真机验证任务读 [WORKFLOW.md](WORKFLOW.md)；非简单任务读 [NOW.md](NOW.md)，仅带入相关的未完成事项。
3. 在 [决策索引](decisions/README.md) 按涉及的行为、数据对象和 owner 查找有效决策，跟随 `supersedes` / `superseded by` 勘误链。
4. 涉及真实硬件能力、通知通路或 Akashic 插件契约时，核对实际代码与 [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)、[05 硬件与验证](design/05-hardware-toolchain-and-verification.md)，不以推测代替真机证据。

`projectneed.md` 定义长期语义，`accepted` 决策记录不可变推理与取舍（`proposed` 决策注明待评审/验证门禁），`design/` 记录现行施工图，`NOW.md` 仅保存尚未完成且可继续接手的项目事项。发现文档与真机或代码冲突时，先指出冲突与影响，不自行改写规格。

## 2. 文档各自回答什么

| 入口 | 回答什么 |
|---|---|
| [projectneed.md](projectneed.md) | 设计原则、稳定条款 ID、受保护状态与禁止事项 |
| [WORKFLOW.md](WORKFLOW.md) | 接手任务、插件基线、端侧工具链铁律与验证顺序 |
| [NOW.md](NOW.md) | 当前尚未完成的工作与接手限制（对齐 Akashic 主仓，完成即删） |
| [writing-rules.md](writing-rules.md) | 文档分区、条款写法与修改联动纪律 |
| [decisions/README.md](decisions/README.md) | 为什么这样做、为什么不选另一方案、重议前提 |
| [design/](design/) | 一屏拍板器、通知闸门、时间线自学习、虚拟屏联动与历史归档 |
| [spark/](spark/) | 尚未拍板的探索性构想与多维联动灵感草案（成熟项再转正进 `design/`） |
| [templates/](templates/) | 跨 AI 上下文交接骨架（按需使用，不是每次必填表） |

## 3. 按行为选择阅读路径

| 涉及的行为或状态 | 需求与决策入口 | 施工图与实现入口 |
|---|---|---|
| 一屏通用拍板器、`/pad` + `/decide`、锁屏手机 `VirtualDisplay` 执行 | OBJ-001～OBJ-004、VIS-001～VIS-004、INT-001～INT-003、LNK-001～LNK-003 → [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) | [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)、[01 视觉规范](design/01-visual-and-asset-spec.md)、`watch-app/` |
| 零提示词硬编码、时间线自学习与 `wrist.feedback` 正负反馈闭环 | LRN-001～LRN-003 → [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) | [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)、`phone-use` `rules.json`、`watch` 时间线 |
| 原生通知智能闸门（手机亮屏避让、强凭证穿透、文案蒸馏、不清理手机栏） | NTF-001～NTF-004、SEC-001 → [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) | [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)、[07 内网 ntfy 通知桥](design/07-intranet-ntfy-notification-bridge.md)、`scripts/setup_intranet_ntfy.py` |
| `mi_health` 体征同步、双源步数去重、久坐延迟补震与睡眠防抖 | HLT-001～HLT-002、LNK-002 → [0004](decisions/0004-network-topology-and-plugin-contracts.md)、[0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) | [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)、线上 `plugin-src/mi_health`（`v0.2.0` 基线） |
| REDMI Watch 6 工具链铁律、Tailnet `:2237` 与 `SG-2` 实测基线 | TST-001～TST-003 → [0004](decisions/0004-network-topology-and-plugin-contracts.md)、[0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) | [05 硬件与验证](design/05-hardware-toolchain-and-verification.md)、[03 端云协议](design/03-watch-server-protocol.md) |
| 赛博共生体 3 屏活世界（实时听歌同步滚歌词、气象/专注立绘、星砂养成、久坐起雾轻点擦雾、「啾啾想懂你」是/不清楚/否问答印证与第 3 屏「懂你也在替你盯」真实记忆/嘱托/守夜足迹） | OBJ-004、VIS-001～004、INT-002、HLT-001、LNK-001、SEC-001 → [0006](decisions/0006-cyber-symbiote-four-screen-living-world.md) | [09 赛博共生体真实人生养成规格](design/09-cyber-symbiote-living-world-spec.md)、`scripts/wrist_*.py`、`watch-app/` |
| 历史归档（已退役）：一期 Lua 表盘、2×2 健康面板与固定双键交互 | [0001](decisions/0001-dual-layer-watchface-and-quickapp.md)、[0002](decisions/0002-unified-character-and-glass-ui.md)、[0003](decisions/0003-light-care-and-shortcut-boundaries.md) | [02](design/02-watch-app-state-and-interaction.md)、[04](design/04-akashic-plugin-integration.md)、[06](design/06-akashic-companion-linkage.md)、`watchface/` |

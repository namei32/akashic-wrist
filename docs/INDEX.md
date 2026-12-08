# Akashic Wrist 项目阅读索引

本项目为 REDMI Watch 6（Xiaomi Vela OS，`432×514`）打造 Akashic 伴生手腕体验：抬腕见统一二次元角色、轻量身体关心、高优事情提醒，以及一键快捷键（如“饿了”触发外卖比价技能），复杂派活留在手机端 Akashic。

每个新会话先读本文件，再按任务边界沿下表读取需求、有效决策与技术设计。索引只负责路由，不复制需求正文。

## 1. 固定入口

1. 任何任务先读 [设计原则](projectneed.md#设计原则每个任务必读)，明确项目允许改动与禁止越界的红线。
2. 改动代码或真机验证任务读 [WORKFLOW.md](WORKFLOW.md)；非简单任务读 [NOW.md](NOW.md)，仅带入相关的未完成事项。
3. 在 [决策索引](decisions/README.md) 按涉及的行为、数据对象和 owner 查找有效决策，跟随 `supersedes` / `superseded by` 勘误链。
4. 涉及真实硬件能力、Vela 工具链或 Akashic 插件契约时，核对实际代码与 [实测基线](design/05-hardware-toolchain-and-verification.md)，不以推测代替真机证据。

`projectneed.md` 定义长期语义，`accepted` 决策记录不可变推理与取舍（`proposed` 决策注明待验证门禁），`design/` 记录现行施工图，`NOW.md` 仅保存尚未完成且可继续接手的项目事项。发现文档与真机或代码冲突时，先指出冲突与影响，不自行改写规格。

## 2. 文档各自回答什么

| 入口 | 回答什么 |
|---|---|
| [projectneed.md](projectneed.md) | 设计原则、稳定条款 ID、受保护状态与禁止事项 |
| [WORKFLOW.md](WORKFLOW.md) | 接手任务、工具链约束、真机验证与交付顺序 |
| [NOW.md](NOW.md) | 当前尚未完成的工作与接手限制（对齐 Akashic 主仓，完成即删） |
| [writing-rules.md](writing-rules.md) | 文档分区、条款写法与修改联动纪律 |
| [decisions/README.md](decisions/README.md) | 为什么这样做、为什么不选另一方案、重议前提 |
| [design/](design/) | 像素规范、状态机、通信契约、插件集成、主动联动与验证计划 |
| [spark/](spark/) | 尚未拍板的探索性构想与多维联动灵感草案（成熟项再转正进 `design/`） |
| [templates/](templates/) | 跨 AI 上下文交接骨架（按需使用，不是每次必填表） |

## 3. 按行为选择阅读路径

| 涉及的行为或状态 | 需求与决策入口 | 施工图与实现入口 |
|---|---|---|
| 表盘/快应用形态、原有手表功能保留 | OBJ-001、OBJ-003 → [0001 双层形态](decisions/0001-dual-layer-watchface-and-quickapp.md) | [02 状态与交互](design/02-watch-app-state-and-interaction.md)、`watch-app/`、`watchface/` |
| 432×514 视觉规范、配色、破框玻璃、素材与息屏 | VIS-001～VIS-004 → [0002 统一角色与玻璃视觉](decisions/0002-unified-character-and-glass-ui.md) | [01 视觉与切图规范](design/01-visual-and-asset-spec.md) |
| 抬腕状态、身体关心、轻提醒与“饿了/提醒”快捷键 | OBJ-002、INT-001～INT-003 → [0003 轻关心与快捷键边界](decisions/0003-light-care-and-shortcut-boundaries.md) | [02 状态与交互](design/02-watch-app-state-and-interaction.md) |
| 窄端点网络、Tailnet IPv4、鉴权、`/sprite` 与 `/action` | LNK-001、SEC-001～SEC-002 → [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md) | [03 端云协议](design/03-watch-server-protocol.md)、`scripts/wrist_uds_bridge.py` |
| `mi_health` 体征同步、`wrist` 插件与公开契约边界 | HLT-001～HLT-002、LNK-002～LNK-003 → [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md) | [04 Akashic 插件联动](design/04-akashic-plugin-integration.md)、`/home/namei/akashic-worktrees/wrist-plugins` |
| Akashic 主动陪伴联动（久坐/睡眠/晚安、定时提醒、高优 Watch 上腕） | OBJ-002、HLT-001～HLT-002、LNK-001～LNK-003 → [0003](decisions/0003-light-care-and-shortcut-boundaries.md)、[0004](decisions/0004-network-topology-and-plugin-contracts.md) | [06 主动陪伴与双向联动](design/06-akashic-companion-linkage.md) |
| 三层协同与 WSL 内网 `ntfy` 原生通知桥（实时震表弹窗与防骚扰） | OBJ-002、LNK-001、SEC-001～SEC-003 → [0003](decisions/0003-light-care-and-shortcut-boundaries.md)、[0004](decisions/0004-network-topology-and-plugin-contracts.md) | [07 内网 ntfy 通知桥](design/07-intranet-ntfy-notification-bridge.md)、`scripts/setup_intranet_ntfy.py` |
| REDMI Watch 6 工具链铁律、SG-1～SG-3B 实测证据与验收 | TST-001～TST-003 → [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md) | [05 硬件与验证](design/05-hardware-toolchain-and-verification.md)、`spikes/` |

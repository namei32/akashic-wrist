# 架构与产品决策索引

本目录保存不可变决策账本（ADR）。需要修改已生效决策时，不删除原文件，而是新增编号记录并在双方互标 `supersedes` / `superseded by`。

| 编号 | 状态 | 日期 | 摘要 | 关联条款 |
|---|---|---|---|---|
| [0001](0001-dual-layer-watchface-and-quickapp.md) | accepted（拟议由 [0005](0005-minimal-decision-pad-and-autonomous-learning.md) 部分取代） | 2026-12-08 | 采用“二次元 Lua 门面表盘 + 联网 Vela 快应用”双层形态并保留手表原生系统功能（`SG-3B` 实证 `FS: OK`，Vela 5.0 镜像实锤无 Lua 拉起第三方快应用接口） | OBJ-001、OBJ-003 |
| [0002](0002-unified-character-and-glass-ui.md) | accepted（拟议由 [0005](0005-minimal-decision-pad-and-autonomous-learning.md)、[0006](0006-cyber-symbiote-four-screen-living-world.md) 部分取代） | 2026-12-08 | 统一采用本地 Gemini 二创角色与 `432×514` 满屏深星夜瓷白硬边视觉规范，不展示手机联动状态 | VIS-001～VIS-004 |
| [0003](0003-light-care-and-shortcut-boundaries.md) | accepted（拟议由 [0005](0005-minimal-decision-pad-and-autonomous-learning.md) 取代） | 2026-12-08 | 手腕端聚焦身体关心、轻提醒与“饿了/提醒”双快捷键，复杂派活与审批留给手机端 Akashic | OBJ-002、OBJ-004、INT-001～INT-003、LNK-003 |
| [0004](0004-network-topology-and-plugin-contracts.md) | accepted（拟议由 [0005](0005-minimal-decision-pad-and-autonomous-learning.md) 部分取代） | 2026-12-08 | 采用 `mi_health` + `wrist` 独立窄端点（Tailnet IPv4 + 双速投影 + `programmatic.v1` 即时触发）与公开契约双向联动（`SG-1`/`SG-2` 实测定稿 `stale_after=45m`） | HLT-001～HLT-002、LNK-001～LNK-002、SEC-001～SEC-003、TST-001～TST-003 |
| [0005](0005-minimal-decision-pad-and-autonomous-learning.md) | proposed（拟议由 [0006](0006-cyber-symbiote-four-screen-living-world.md) 部分扩展） | 2026-12-12 | 确立零业务硬编码的「原生通知唤醒 + 一屏通用拍板器 + 时间线自学习 + 手机后台虚拟屏执行」架构 | OBJ-001～OBJ-004、LRN-001～LRN-003、NTF-001～NTF-004、VIS-001～VIS-004、INT-001～INT-003、HLT-001～HLT-002、LNK-001～LNK-003、SEC-001～SEC-003、TST-001～TST-003 |
| [0006](0006-cyber-symbiote-four-screen-living-world.md) | proposed | 2026-12-15 | 在拍板绝对优先前提下升级为「3 屏赛博共生体 · 实时生活同频 × 啾啾想懂你（是/不清楚/否）× 成长手账」架构 | OBJ-001～OBJ-004、LRN-001～LRN-003、VIS-001～VIS-004、INT-001～INT-003、HLT-001、LNK-001～LNK-003、SEC-001～SEC-003、TST-001～TST-003 |

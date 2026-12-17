# 0006 · 在拍板绝对优先前提下升级为「3 屏赛博共生体 · 实时生活同频 × 啾啾想懂你 × 成长手账」架构

- 状态：proposed（`v0.16.0`～`v0.19.2` 已通过 `Vela_Miwear5` 无头模拟器 3 屏全状态实拍、`92/92` 回归套件与 `11/11` 异步网关单测验收，并在 REDMI Watch 6 真机完成无线侧载与佩戴调优；待服务端插件并入 `akashic-plugins` 后与 [0005](0005-minimal-decision-pad-and-autonomous-learning.md) 一并转 accepted）
- 日期：2026-12-15
- 关联条款：OBJ-001～OBJ-004、LRN-001～LRN-003、VIS-001～VIS-004、INT-001～INT-003、HLT-001、LNK-001～LNK-003、SEC-001～SEC-003、TST-001～TST-003
- supersedes：部分扩展与修订 [0005](0005-minimal-decision-pad-and-autonomous-learning.md)（完整保留原生通知五道硬闸门、`wrist` 零业务硬编码工具、`/pad` + `/decide` 拍板抢占与锁屏手机后台 `VirtualDisplay` 执行；将无提议时的空闲陪伴层升级为 3 屏赛博共生体与「啾啾想懂你」问答印证闭环）、部分取代 [0002](0002-unified-character-and-glass-ui.md)（保留 `432×514` 深星夜高对比与 `memes-bili-gemini64` 统一角色体系，升级为无框满屏大立绘与 11 套情境立绘 + 1:1 抗锯齿问答头像）
- superseded by：无

## 背景

在 [0005](0005-minimal-decision-pad-and-autonomous-learning.md) 的一屏拍板器（`v0.7.0`）与早期 4 屏探索原型（`v0.11`～`v0.15`）演进评审中，维护者明确了三项核心体验取向：

1. **第 1 屏「实时生活同频 + 拍板抢占」体验成立**：听歌时戴耳机同步滚双行歌词、写笔记时切极客眼镜陪写并掉星砂、雪天切怕冷抱臂、久坐起雾甩腕唤醒，真正做到了“她活在手表里和我过同一刻”。
2. **砍掉偏运维感的“挡噪数字漏斗”与“RSS 资讯刷卡”，把第 2 屏聚焦为「让啾啾问我问题（是 / 不清楚 / 不是）以更了解我」**：
   - 对照 Akashic 主仓 `0165`（见闻与 `dream` 整理记忆），后台每天从时间线归纳 `memory/topics/user-current.md` 时会产生许多**“只有一处依据、尚未经本人印证的猜测”**以及尚未观察到的日常偏好盲区（如外卖忌口、清晨边界、专注听歌习惯）；
   - 在主对话追问会打断用户且需要打字，而把这些小好奇静默放进手表第 2 屏，让用户在等电梯或散步时花 1.5 秒点一下 **`[不是] / [不清楚] / [是的]`**，既零打扰，又能把猜测直接转化为高置信度的个人记忆。
3. **公共场合零外放**：彻底移除 `@system.audio` 手表扬声器播报，全面采用静音视觉动效、实时同步歌词与轻柔贴肤振动。

## 决定

在严格保持 **`akashic-core` 正式容器零侵入（`SEC-003`）** 与 **未过期 `proposal` 全屏拍板绝对优先** 的前提下，确立 **`v0.16.0` 三屏赛博共生体闭环架构**：

1. **拍板绝对优先 + 空闲 3 屏 `<swiper>` 闭环（`OBJ-004`、`INT-002`）**：
   - 一旦 `/pad` 存在未过期 `proposal`，端侧立即切回第 1 屏全屏拍板态并锁定左右滑屏（`enableswipe="false"`），暂停星砂与加速度计；
   - 无未过期提议时，仅保留职责高度纯粹的 **3 屏**（砍掉原值班挡噪数字漏斗屏与 RSS 资讯刷卡屏，彻底移除 `@system.audio`）：
     - **第 1 屏（实时生活同频主屏）**：按严格优先级投影真实生活状态——`music`（戴耳机摇摆 + 音符层 + **双行实时同步 LRC 滚歌词** + 5 分钟常亮）> `watching`（陪刷视频）> `delivery`（盯外卖）> `focus`（`hero_study` 专注陪写）> `sedentary_fog`（久坐起雾 + 触屏轻点两下擦雾回血；默认关闭加速度计以防 Vela NuttX `uORB` 回调重入硬复位）> `ambient_life`（`hero_cold` 寒冷抱臂等实时气象/地点底座；网关对 `GET /pad` 已过期的餐点/送达 `companion_line` 自动净化防跨天滞留），四角安全轨悬浮最多 3 枚可点收「星砂球」（自动排除 `watch/log` 已判噪的推广推送），底部兼容 `0～2` 个动态快捷槽。
     - **第 2 屏（啾啾想懂你 · 零打字三选一好奇问答）**：采用零背景位图 + 100% 纯实色暮光快路径，由 1:1 预抗锯齿 `64×64` 情境头像 + 话题标签 + 观察来源说明 + 气泡问题卡 + **`[不是（记偏啦）]` / `[不清楚（看情况）]` / `[是的（猜对啦）]`** 三枚大热区按钮组成；答完即切下一题、奖 `+5★` 星砂并即时乐观同步至第 3 屏「腕上印证」，全部答完展示 `128×128` 开心休息态，**全程静默躺在第 2 屏绝不震表催答**。
     - **第 3 屏（她眼中的你 · 方案 1「懂你也在替你盯」）**：采用 100% 纯实色三段式卡片深度打通 `watch` 真实认知资产——顶部主卡可翻阅 `watch/symbiote-diary.json`、`watch/log` 今日 `记忆改动：+`（`[今日新记]`，自动过滤压缩重排旧行与隐私号段）、`wrist-answers.jsonl`（`[腕上印证]`）与 `memory/topics/user-current.md` Dream 近况画像；中部「正替你盯着」轮换展示 `watch/WATCH.md` 活跃嘱托与分寸统计；底部守夜条汇总今日巡守轮数、挡噪率与 `watch/trail.md` 后台行动足迹。
2. **零硬编码动态出题与零额外耗费夜间吸收飞轮（`LRN-001`、`LRN-003`）**：
   - 端侧与桥接脚本**零硬编码题库**；问题由 `watch` 每日复盘与 `dream` 整理记忆基于近期时间线中的「未印证猜测」及生活盲区动态写入 `watch/wrist-questions.json`；
   - 用户点击回答经 `POST /qa/answer` 按 `question_id` 严格幂等追加至 `watch/wrist-answers.jsonl`（不实时唤醒额外后台模型回合，零额外 Token 消耗）；
   - 每晚既有的复盘与 `dream` 读取新回答：`yes` / `no` 转化为本人印证事实更新 `MEMORY.md`、`memory/topics/user-current.md` 或 `WATCH.md` 并同步 `symbiote-diary.json`；`unsure` 标为“看情况/非固定规律”防止过度归纳死规矩。
3. **宿主边缘只读合成网关与单一 Owner 隔离（`LNK-001`、`SEC-001`）**：
   - 宿主用户态 `akashic-wrist-bridge.service`（`:12237`）对 `/healthz`、`/pad`、`/decide` 保持 100% 字节透传至容器 `wrist.sock`；
   - 本地 Bearer 鉴权承载 `GET /world`（`< 2.0 KiB`）、`GET /mind`（单接口同时返回第 2 屏 `qa` 与第 3 屏 `memory`，减少一半蓝牙请求）、`POST /qa/answer`、`POST /world/collect` 与 `POST /world/wake`（同时保留 `/sentinel*` 兼容线上未升级旧包）；
   - 对 `watch/` 认知档案（含 `wrist-questions.json`）与 `mi_health.sqlite3` 严格只读，仅只追加写 `watch/wrist-answers.jsonl` 并独占原子写 `0600` `wrist_world_state.json` 与 `lyrics_cache/`。

## 理由

- 相比展示冰冷的拦截条数或让用户在小表盘上刷外部 RSS 新闻标题，“啾啾带着具体生活观察问你一句、你花 1 秒点是/否/不清楚”直击个人伴生 AI 最核心的记忆印证痛点，且天然契合手表 2 秒碎片交互场景。
- 从 4 屏收敛为 **3 屏**（此刻同频 → 懂你问答 → 成长手账），叙事主线完全围绕“我和她的共同生活与默契养成”，并且左滑只需拉取单次 `/mind`，进一步降低蓝牙 TUN 并发与端侧内存占用。

## 未选方案

- **在手表或后端写死固定性格测试/生活习惯题库**：机械生硬且很快答腻，违背 `LRN-001` 零硬编码自演进原则。
- **每次出新问题主动震表叫用户答题，或每答一题立即唤醒后台大模型改记忆**：前者制造新的通知打扰，后者浪费模型额度；“静默待翻牌 + 夜间既有复盘/Dream 顺手吸收”体验最克制。
- **保留 4 屏（继续塞入值班挡噪数字漏斗与 RSS 判例刷卡）**：运维监控感过重，稀释伴生角色温度。

## 代价与重议前提

- **代价**：回答结果在当晚复盘与 `dream` 运行后才会正式改写 `MEMORY.md` / `user-current.md` 并在次日第 3 屏手账中浮现（非秒级改写记忆文件）；`.rpk` 包体约 `2.1 MiB`（充裕低于 `2.6 MB` 上限）。
- **重议前提**：若未来用户希望在主对话中也能随时调出同一份待印证问题清单，可由主会话 Skill 共享只读 `watch/wrist-questions.json` 与追加 `watch/wrist-answers.jsonl`（须先确认多写者锁边界）。

## 影响与验收

- **影响范围**：[projectneed.md](../projectneed.md)、[INDEX.md](../INDEX.md)、[WORKFLOW.md](../WORKFLOW.md)、[NOW.md](../NOW.md)、[09 赛博共生体规格书](../design/09-cyber-symbiote-living-world-spec.md)、`scripts/wrist_*`、`watch-app/` 与 `workspace/watch/WATCH.md`。
- **验收标准**：
  1. `tests/wrist_v070/run_suite.py` `92/92` 回归套件全部通过；
  2. `tests/wrist_v070/emu_replay_v0160.js` 在 `Vela_Miwear5` 无头模拟器通过 3 屏 5 态（主屏滚歌词、第 2 屏题 1/题 2 切换、`是/不清楚/不是` 落盘 `wrist-answers.jsonl`、答完休息态、第 3 屏显示 `已懂 N 题` 与重复提交幂等不重奖）实拍验收；
  3. 经 AstroBox 一次性侧载 `v0.16.0` 至 REDMI Watch 6 真机并观测一轮夜间复盘吸收闭环后转为 `accepted`。

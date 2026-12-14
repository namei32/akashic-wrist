# 06 · Akashic 主动陪伴与手表双向联动设计

> **演进说明**：本文保留 `mi_health` 姿态/睡眠边沿防重规则；其中 Lua 表盘、第 2 屏打卡与 `wrist_sprite_set` 门面切换已随 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 退役，现行零硬编码时间线自学习、手机亮屏避让与拍板驱动手机虚拟屏规格见 [08 一屏通用拍板器与时间线自学习规格](08-minimal-decision-pad-and-autonomous-learning-spec.md)。

- 对应决策：[0003 轻关心与快捷键边界](../decisions/0003-light-care-and-shortcut-boundaries.md)、[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联条款：OBJ-002、OBJ-004、HLT-001、HLT-002、LNK-001～LNK-003、SEC-001、TST-001
- 作用范围：Akashic `watch@release` 值班规则、`scheduler@release` 日常提醒、`mi_health@local` 边沿状态机、`wrist@local` 投影与回执、以及 REDMI Watch 6 端侧最终收口

## 1. 事实基线与已知约束

按写作规则，显式区分当前联动设计所依赖的已实测事实、推断与边界：

### A. 已实测事实（截至 2026-12-08 20:59 CST）
1. **端云底座在线**：`mi_health@local v0.1.1`（`active`）、`wrist@local v0.2.1`（`active`）、`akashic-wrist-bridge.service`（`active`）与 Tailnet `100.98.48.39:2237` 均持续运行；`mi_health` 后台已完成 25 轮自动云端同步（`daily_report` 步数官方去重、10 分钟心率桶、1 分钟步数细桶）。
2. **体征事件已进入 Watch**：`watch@release` 实时状态已验证收到 `mi_health.posture` 与 `mi_health.sleep`。
3. **端侧物理刷新边界**：REDMI Watch 6（固件 `3.100.043`）Lua 表盘无联网接口，仅在亮屏/定时轮询时读取快应用落盘的 `sprite_state.json`；新推送的问候语与未读角标在用户打开一次 Layer 2 快应用 `com.akashic.wrist` 命中 `GET /sprite` 后同步落盘到表盘。
4. **实测暴露的状态机缺陷**：2026-12-08 `17:09` 上报 `active`、`19:21` 上报 `sedentary`（静坐 105 分钟）后，`20:50` 实际静坐已降至 6 分钟，但 `watch@release` 的 `mi_health.posture` 仍停留在 `19:21`——根因是 `emit_edge_events()` 使用按日固定 `key = f"posture_{new_posture}_{today}"`，当日第二次回到 `active` 时与 `17:09` 的 `key` 撞车被 Watch 去重丢弃。
5. **现有日常调度清单**：`scheduler@release` 当前运行 4 个 `isolated` 周期任务——「午饭提醒」（11:30）、「晚饭提醒」（17:30）、「每周周报提醒」（周日 20:00）、「Tibo 公开动态追踪」（09:00），目前全部只调 `message_push` 推主会话，尚未回写手表。

### B. 设计约束与不做范围
- 严格遵守 `OBJ-002`、`OBJ-004`：手表只承载**身体关心、高优事情摘要、极简一键快捷动作**，绝不把长回复、闲聊流、B 站/音乐兴趣流水或常规技术资讯刷进手表。
- 严格遵守 `LNK-001`：所有主动决策与文案生成都在 Akashic 后台异步完成并写入 `wrist@local` 快照，`GET /sprite` 路径永不触发大模型。
- **静音红线**：深夜 `23:00–08:30` 不向主会话推送久坐或普通健康提醒；晚安关心只静默写入手表门面态，不弹窗吵人。

## 2. 总体联动拓扑（4 条闭环）

```text
┌───────────────────────────┐       ┌──────────────────────────────┐
│  1. 体征边沿 (mi_health)   │       │  2. 定时节律 (scheduler)      │
│  · posture (久坐/起身)     │       │  · 11:30 午饭 / 17:30 晚饭   │
│  · sleep   (晨起睡眠报告)  │       │  · 周日 20:00 周报           │
│  · auth    (凭据失效按日)  │       │  · (不含 09:00 Tibo 资讯)    │
└─────────────┬─────────────┘       └──────────────┬───────────────┘
              │ watch.events.v1                     │ isolated run
              ▼                                     ▼
┌──────────────────────────────────────────────────────────────────┐
│            Akashic 陪伴心智（watch 值班 + 主/后台 Agent）          │
│  · 结合最新体征、phone.device 亮屏状态、时间窗与打扰预算统一决策   │
│  · 3. 高优 Watch 命中（Gmail 申诉 / GPT 新模型 / 游戏大更新）      │
│  · 4. 后台长任务完工回执（外卖加购 / Codex / Gemini CLI 完成）     │
└─────────────┬────────────────────────────────────┬───────────────┘
              │ message_push（必要时）              │ wrist_sprite_set /
              ▼                                    │ wrist_reminder_push
┌───────────────────────────┐                      ▼
│   主会话「啾啾」(手机/Web) │       ┌──────────────────────────────┐
│   完整自然口语与深入交互   │       │  wrist@local (sprite_state)  │
└───────────────────────────┘       │  · 情境心情/问候 (带 TTL)     │
                                    │  · 最多 3 条高优轻提醒 (<=36字)│
                                    └──────────────┬───────────────┘
                                                   │ GET /sprite (<2KB)
                                                   ▼
                                    ┌──────────────────────────────┐
                                    │ REDMI Watch 6 快应用 → 表盘  │
                                    │ · 点「饿了」→ programmatic   │
                                    │   秒级直连外卖比价并双端回执 │
                                    └──────────────────────────────┘
```

## 3. 四类联动契约细则

### 3.1 健康体征闭环（`mi_health@local` → `watch@release` → `wrist@local`）

#### A. 修复 `mi_health.posture` 边沿回落去重缺陷
- **改变什么**：将 `mi_health/plugin.py` 中 `mi_health.posture` 的事件去重键由 `posture_{state}_{YYYY-MM-DD}` 改为带单调递增转换序号 `posture_{state}_{YYYY-MM-DD}_{transition_seq}`（`transition_seq` 持久化在 `mi_health.sqlite3` 的 `sync_meta` 中，仅在 `new_posture != prev_posture` 时递增）。
- **保持什么**：同一状态持续期间不重复发射（依然严格边沿触发），`mi_health.auth` 仍保留按日去重 `auth_expired_{YYYY-MM-DD}` 防故障刷屏。
- **产生结果**：一天内多次「静坐 → 起身 → 再静坐 → 再起身」均可准确更新 `watch@release` 当前姿态状态，不再因第二次回到 `active` 撞键而卡死在旧的「已连续静坐」。

#### B. 久坐 / 起身 / 睡眠 / 晚安路由矩阵

| 事件 / 时段 | 触发源与前置复核 | 手表动作（`wrist@local`） | 主会话动作（`message_push`） | 冷却与边界 |
|---|---|---|---|---|
| 白天久坐（`09:00–22:30`） | `mi_health.posture` 边沿 `sedentary`；醒后须复核 `latest_metrics.status == "fresh"` 且 `sit_minutes >= 60` | `wrist_sprite_set(mood="stretch", greet="坐挺久啦，起来伸个懒腰", ttl_minutes=45)` + `wrist_reminder_push("起身活动一下", "已连续静坐约N分钟，起来喝口水吧", ttl_minutes=90)` | 仅当 `sit_minutes >= 90` 且距上次主会话久坐关心 `>= 3h` 时发 1 句自然口语；60–89 分钟只静默写手表 | `23:00–08:30` 一律 `log` 不触发 |
| 起身回落 | `mi_health.posture` 边沿 `active` | 若当前手表 `mood == "stretch"`，待 TTL 自然回退或下次更新切回 `daily_accompany`（不单独为起身叫醒模型） | 不打扰，一律只记 `log` | 零多余 token 消耗 |
| 晨起睡眠（`08:00–12:00`） | `mi_health.sleep` 当日首次新睡眠报告；复核 `sleep_summary` | `< 390` 分钟（6.5h）：`mood="care"` + 轻提醒「昨晚只睡了 X 时 Y 分，今天别太拼」；`>= 390` 分钟：`mood="happy"` + 晨安短语（`ttl_minutes=120`） | 仅 `< 390` 分钟时发 1 句轻松关心；充足时不发主会话避免早间噪音 | 每日最多触发 1 次 |
| 晚安轻护（`23:30` 定时点检） | `WATCH.md` 带时间嘱托 `[每天 23:30][长期]`：仅当 `phone.device` 近期亮屏或 `mi_health` 新鲜心率表明尚未入睡时执行 | 静默 `wrist_sprite_set(mood="care", greet="夜深啦，早点歇着呀", ttl_minutes=90)`（不挂红点角标） | 不发主会话消息（除非用户近期在聊且无睡意），零深夜打扰 | 严格静默，仅改门面氛围 |
| 凭据失效 | `mi_health.auth`（`state=False`） | 不在手表展示技术报错（遵守 `VIS-003`） | 主会话简明提示需重新扫码续期 | 每日最多 1 次 |

### 3.2 日常定时提醒同步上腕（`scheduler@release` → 主会话 + `wrist@local`）

对现有 4 个周期任务实行**分级上腕**（只同步生活节律与强待办，不同步纯资讯）：

| 定时任务 | 是否上腕 | 同步到手表的内容与参数 |
|---|---|---|
| 「午饭提醒」（每天 11:30） | **是** | 主会话发自然口语后，调用 `wrist_sprite_set(mood="hungry", greet="午饭到点啦，要我挑饭吗", mood_label="饭点到", face="(^q^)", ttl_minutes=60)` + `wrist_reminder_push(title="午饭时间到", summary="11:30 啦，点饿了可以直接四端比价挑饭", reminder_id="meal_lunch_<YYYYMMDD>", ttl_minutes=90)` |
| 「晚饭提醒」（每天 17:30） | **是** | 同上逻辑：`mood="hungry"`、`greet="晚饭到点啦，吃点清淡的"`、`reminder_id="meal_dinner_<YYYYMMDD>"`、`ttl_minutes=90` |
| 「每周周报提醒」（周日 20:00） | **是** | 主会话提醒后，调用 `wrist_reminder_push(title="本周周报别忘啦", summary="周日 20:00 啦，记得把本周周报交一下", reminder_id="weekly_report_<YYYYMMDD>", ttl_minutes=180)` |
| 「Tibo 公开动态追踪」（每天 09:00） | **否** | 属于行业资讯阅读，留在主会话，不占用手表轻提醒名额 |

> 说明：每次调用 `wrist_reminder_push` 使用带日期的稳定 `reminder_id`（如 `meal_lunch_20261209`），避免同日重复堆叠多条饭点提醒。

### 3.3 Watch 高优外部事件同步上腕（`watch/WATCH.md`）

仅限以下高优事件在通过 `message_push` 通知主会话后，顺手补一条 `<= 36` 字的 `wrist_reminder_push`（`ttl_minutes=240`）：
1. **Gmail 申诉回信（`honeysandip358`）**：例如 `title="Antigravity 申诉有回信"`, `summary="刚收到 Google 申诉回复，快看手机详情"`；
2. **GPT 新模型正式发布**：例如 `title="新 GPT 模型发布"`, `summary="OpenAI 刚发了新模型，摘要已发手机"`；
3. **LOL / Apex 重大版本或通行证截止公告**：仅大版本/通行证截止日同步短摘要，小活动不上腕。

不进手表的来源明确排除：`phone.media`、`phone-taste`（B 站/音乐静默采集）、牛客面经与技术博客长文（适合手机/电脑阅读）。

### 3.4 后台长任务完工回执上腕（已打通 + 规范化）

- **「饿了」外卖比价**（已上线于 `wrist@local v0.2.1`）：手表点「饿了」→ `programmatic.v1` 秒级拉起独立后台会话跑 `waimai-compare` → 主会话汇报详情 + `wrist_reminder_push` 回写加购摘要。
- **一般后台长任务约定**：后续在主会话委托 Codex / Gemini CLI 或耗时后台脚本时，完工汇报可按需附带一条 `wrist_reminder_push`（`<= 36` 字），仅用于用户明确在等的交付，不对普通短问答滥用。

## 4. 端侧体验最终收口（与联动配套）

为配合上述联动，手表端仅需做一次干净的终稿收口（攒齐一次性侧载，避免高频切蓝牙）：
1. **Layer 1 表盘「啾啾星夜门面」（`watchface/src/chiu_face.lua`）**：
   - 删除底边排查遗留的 `ACT:appid:t,ishown:f` 英文调试黑条；
   - 点击右下角快捷区时显示简短中文轻提示（如「按表冠点啾啾即可点饭/看提醒」，3 秒自动消失）；
   - 点击中间小人互动时接入固件已核实的 `require("vibrator")` 轻震动反馈（安全 `pcall` 包裹，确保异常不崩表盘）。
2. **Layer 2 快应用 `com.akashic.wrist`**：保持 `v0.3.0` 不动（`GET /sprite`、`POST /action`、本地落盘 `sprite_state.json` 均已真机验证稳定）。

## 5. 失败、取消、并发、迁移与回滚

1. **失败隔离（禁止级联重复打扰）**：
   - 定时任务与高优 Watch 通知必须把「主会话 `message_push`」与「手表 `wrist_sprite_set` / `wrist_reminder_push`」解耦执行；手表插件不可用或返回错误时，仅记日志并正常结束本次任务，**不得**因写手表失败而重试整个任务导致主会话重复发消息。
   - `mi_health@local` 拉取小米健康云超时或遇网络抖动时，保留 SQLite 既有历史记录，靠 `observed_at` + `stale_after` 自然降级为 `stale`，不覆盖旧样本，不伪造心率/步数。
2. **并发与情境优先级（防止多源互相覆盖门面）**：
   - `sprite_state.json` 的并发写入由 `wrist@local` 通过同目录临时文件 + `os.replace` 保证原子性。
   - 同一时间窗口内多个主动源（如 17:30 晚饭 `hungry`、久坐 `stretch`、晚安 `care`）触发门面更新时，遵循**高优情境保护**：若当前已有未过期且 `source == "agent"` 的 `hungry` 或 `care` 情境，低优久坐提醒仅调用 `wrist_reminder_push` 补一条轻提醒角标，不直接覆盖正在生效的高优表情；若需强覆盖仅限同级或更高优先级场景。
   - 相同语义的定时提醒（如午饭/晚饭/周报）必须使用带日期的稳定 `reminder_id`（如 `meal_lunch_20261209`），同日重复执行时原地覆盖，不占用多条未读名额。
3. **取消与静默边界**：
   - 用户明确叫停某类主动关心（如久坐或晚安）时，优先在 `watch/WATCH.md` 中将对应规则移至 `## 留意` 改记 `log` 或删除该行，不关闭 `mi_health@local` 底层体征采集，以免破坏 `USER_INFORMATION` 查询与历史连续性。
4. **平滑迁移**：
   - `mi_health.sqlite3` 新增 `sync_meta.posture_transition_seq` 键时，旧库无此键默认按 `0` 初始化并在下次姿态边沿翻转时写入，无需停机迁移或重建表。
   - `scheduler@release` 既有 3 个任务的升级采用「先读取原任务完整指令 → `cancel_schedule` → 立即 `schedule` 重建」方式，核对下次触发时间与原周期一致。
5. **一键回滚**：
   - 规则层回滚：删掉或注释 `watch/WATCH.md` 新增行即可在下一个值班周期内停止主动关心，零数据损失。
   - 插件层回滚：`mi_health@local` 与 `wrist@local` 均保留 Git 历史提交，任一版本异常时可通过 `plugin_install` 指定上一已验证 commit 热切回退，严禁触碰正式 `akashic-core` 容器启停（`SEC-003`）。

## 6. 分阶段实施方案

每一阶段交付后均可独立验收；任一阶段暂停都不会影响已有线上功能：

1. **阶段 1 · 修复 `mi_health` 姿态边沿去重（`v0.1.2`）**：
   - 在 `mi_health/plugin.py` 接入 `posture_transition_seq` 持久化序号，同步 `wrist-plugins` worktree 并热刷激活；独立验收多轮 `active ↔ sedentary` 边沿翻转后 `watch@release` 状态正确回落。
2. **阶段 2 · 定时提醒分级上腕（`scheduler@release`）**：
   - 按 3.2 节更新「午饭提醒」「晚饭提醒」「每周周报提醒」三项周期任务指令（保持「Tibo 追踪」不上腕）；用 `list_schedules` 核对下次触发时间并演练一次 `wrist_sprite_set` + `wrist_reminder_push` 核验 `/sprite` 载荷 `< 2 KiB`。
3. **阶段 3 · 补齐 `watch/WATCH.md` 晚安点检与高优外部事件上腕**：
   - 在 `WATCH.md` 中补入 `[每天 23:30][长期]` 静默晚安门面点检，并在既有 Gmail 申诉、GPT 发布、LOL/Apex 大更新嘱托末尾补入 `<= 36` 字 `wrist_reminder_push` 同步要求。
4. **阶段 4 · 端侧双包终稿收口、快应用左滑二屏与一次性侧载（已完成）**：
   - **Layer 1 表盘终稿**（`watchface/src/chiu_face.lua`）：清理底边 `ACT:` 调试黑条，快捷区改为中文轻提示，并接入 `vibrator` 轻震动，编出 `akashic-chiu-rw6.bin`（`face_id=979825268002`）。
   - **Layer 2 快应用 `v0.4.0`**（`versionCode: 7`，`watch-app/src/pages/index/index.ux`）：新增左滑 / 底部翻页点进入第 2 屏「轻状态」（「准备睡了」「去动动了」「喝水 +1」+ 显式 `< 返回` 按钮 + Toast），通过 Vela 5.0 官方模拟器无头鼠标左滑截屏看图验收后编出 `com.akashic.wrist.release.0.4.0.rpk`。
   - **服务端 `wrist@local v0.3.0`**：新增 `sleep_intent`、`stretch_done`、`water_log` 动作、幂等去重、`water_day`/`water_count`/`stretch_snooze_until_ts`/`dnd_until_ts` 持久化以及 `wrist.sleep_intent` / `wrist.posture_ack` 状态事件上报，经 Tailnet `/sprite`（`< 2 KiB`）与 `/action` 实测验收通过。
   - **一次性双包侧载**：经 AstroBox 零弹窗一次性双包侧载上 REDMI Watch 6（快应用核验升级至 `v7`，终稿表盘覆盖安装完成），立即停止 AstroBox 并恢复启用 `com.mi.health` 后台同步。

## 7. 持久化状态与规则生命周期表

| 对象与路径 | 单一写入方 | 正常新增与原位更新 | 逻辑失效方式 | 物理删除条件与授权者 | 恢复证据 |
|---|---|---|---|---|---|
| `mi_health.sqlite3` (`sync_meta.posture_transition_seq`) | `mi_health@local` | 每次 `posture` 状态边沿翻转时原子 `+1` | 不失效，仅用于生成不撞键的事件 `key` | 当前不得自动删除历史健康记录；仅由用户手动清理插件目录 | 丢失后从 0 重新递增，不影响历史样本 |
| `sprite_state.json` | `wrist@local` | `wrist_sprite_set` / `wrist_reminder_push` / `ack_reminders` / `water_log` / `stretch_done` / `sleep_intent` 原子替换 | 情境态超 `expires_at` 自动回退；提醒超 `ttl` 或 `ack` 隐去；`water_count` 跨日按 `water_day` 自动归零；`stretch_snooze_until_ts` 与 `dnd_until_ts` 到点失效 | 最多保留最新 3 条活跃提醒，旧项在下次原子写自然淘汰 | 丢失后回退默认陪伴态 |
| `workspace/watch/WATCH.md` | Akashic Agent / 用户 | 按行增删改嘱托，带 `[到 YYYY-MM-DD]` 与 `[长期]` | 到期未续自动移入 `archive.md` | 仅用户叫停或不再需要时删除对应行 | `watch/archive.md` 与 Git/备份留痕 |
| `scheduler@release` 任务定义 | `scheduler@release` | 通过 `cancel_schedule` + `schedule` 原位升级任务指令 | 周期任务长期有效直至取消 | 仅用户明确取消时移除 | `list_schedules` 实时回读核对 |

## 8. 端到端行为验收矩阵（TST-001）

所有改动落地后，必须按真实行为逐项实测通过：

1. **久坐→起身双边沿回归**：在 `mi_health` 单元测试及运行实例中连续构造 `active -> sedentary -> active -> sedentary -> active` 序列，核实每次翻转产生不同 `key` 且 `watch@release` 当前状态最终准确回落为「已起身活动」。
2. **定时任务指令核验**：通过 `list_schedules` 确认「午饭提醒」「晚饭提醒」「每周周报提醒」已包含 `wrist_sprite_set` / `wrist_reminder_push` 调用要求与带日期 `reminder_id`，而「Tibo 追踪」保持不上腕；触发一次模拟工具调用核实 `/sprite` 正确切换为 `mood="hungry"` 与对应轻提醒且载荷 `< 2 KiB`。
3. **高优 Watch 嘱托核验**：回读 `watch/WATCH.md`，确认久坐、睡眠、晚安（23:30 静默）、凭据失效与高优事件上腕规则边界清晰、深夜无打扰规则完整且无冲突。
4. **表盘终稿真机复验**：编译并一次性经 AstroBox 侧载终稿 `akashic-chiu-rw6.bin` 后，恢复 `com.mi.health` 同步；真机核实无 `ACT:` 调试黑条、点小人有轻震动、点快捷区显示中文轻提示、打开一次快应用后表盘实时同步显示服务端推送的问候与未读红点。

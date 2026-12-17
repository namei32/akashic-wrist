# 09 · 赛博共生体：现实生活同频 × 值班认知成长规格说明书（Project Symbiote v2.0）

- **文档状态**：`已实现并真机运行 v0.19.2`（对应决策 [0006](../decisions/0006-cyber-symbiote-four-screen-living-world.md) 与 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md)；已完成真机无线侧载、1:1 零缩放 60fps 快路径重构、第 3 屏「懂你也在替你盯」真实 `watch` 数据打通、NuttX 加速度计回调安全收口与第 1 屏过期 `companion_line` 自动净化）
- **实装版本演进**：`v0.11`～`v0.15`（实时生活同频、双源 LRC 实时滚歌词、星砂养成、11 套立绘）→ `v0.16.0`（收敛 3 屏闭环与第 2 屏「啾啾想懂你」问答印证）→ `v0.17.1`～`v0.18.0`（热调参遥测、SG-7 无线刷表、全量 1:1 零缩放与 2/3 屏纯实色 60fps 快路径）→ `v0.19.0`～`v0.19.2`（第 3 屏升级为「懂你也在替你盯」、跨 WSL2 mDNS 无线 ADB 寻址、默认停用加速度计防 NuttX 复位、主屏过期轻语与推广假星砂净化）
- **适用硬件**：REDMI Watch 6（Xiaomi Vela OS，`432 × 514 px`，`R = 66` 圆角，无麦克风，**彻底移除手表扬声器外放**）
- **关联条款**：OBJ-001～OBJ-004、LRN-001～LRN-003、VIS-001～VIS-004、INT-001～INT-003、HLT-001～HLT-002、LNK-001～LNK-003、SEC-001～SEC-003、TST-001～TST-003

---

## 1. 问题与产品愿景

### 1.1 为什么从“手表工具”升级为“活体共生窗口”

既有 `v0.10.0` 验证了端云通路、多屏滑切与事件读取，但仍停留在“运维卡片 / 按钮面板”的形态。本规格面向用户更深层的核心诉求，将手表升级为连接现实人生与 Akashic 大脑的**双重活体窗口**：

1. **实时生活同频（Live Life Mirror — “她真的活在手表里，和我过着同一刻”）**：
   - 你在手机上放 Apple Music 听《红豆》或《Ref:rain》，手表里的啾啾就**戴上耳机闭眼摇摆、四周飘起发光音符**，轻声说正在陪你听这首歌；
   - 你在刷 B 站或抖音，她跟着探头看剧；你刚点完外卖骑手接单，她馋嘴帮你盯着送达；你改了 Obsidian 笔记或推了代码，她切换专注陪伴态并掉出可收集的星砂；合肥外面下小雪，她头顶的星海就跟着飘雪；你连坐太久，表盘玻璃渐渐起雾，**甩两下手腕或起身走动**就能放烟花回满元气。
2. **透过啾啾可视化看见值班大脑的成长（Visible Watch Mind — “看见她怎么一步步认识我、学会替我挡住外部世界”）**：
   - Akashic 的 `watch` 每天都在后台默默为你过滤几十条外部信号、记录地点与品味、从每次纠错中沉淀 `cases.md` 与 `WATCH.md`，但这一切过去藏在黑盒文件里；
   - 本规格将 `watch` 真实的判断现场、过滤漏斗与进化记忆**透过啾啾的第一人称视角呈现在手腕上**：一眼看见今天她替你挡掉了多少噪音、刚刚为什么放过或拦下一条外卖/资讯、这二十多天她往小本本里记下了哪些关于你的生活习惯——并让你在手腕上用 2 秒共学卡片亲手教她，**第二天就能在手账里亲眼看到她把你教的规矩写进了记忆**。

### 1.2 核心架构原则（复杂体验，克制实现）

1. **零编造，全部真源直驱**：音乐播放、地点切换、天气、外卖进度、笔记改动、久坐体征、每日过滤统计、最新推理理由与进化里程碑，**100% 源自宿主已有的真实文件与事件流**，数据过期或缺失时坦诚降级，绝不造假演出；
2. **零外放社死，全静音触觉交互**：彻底移除 `@system.audio` 与手表扬声器外放；所有互动仅靠视觉动画与轻柔贴肤振动；
3. **零 `<canvas>` 粒子与零息屏耗电**：雪花、音符、雨丝、雾气、烟花全部预烘焙为轻量透明 RGBA PNG（单张 `6~18 KB`）交由 Vela 原生合成器执行 CSS `@keyframes`；前台 10 秒轮询与加速度计仅在 `onShow` 亮屏时激活，`onHide` 立即停止；
4. **拍板绝对优先 & 核心容器零侵入**：收到未过期 `proposal` 立即抢占全屏拍板态并锁定滑动；所有新能力全部运行在宿主用户态 `akashic-wrist-bridge.service`，**绝不重启或修改 `akashic-core` 正式容器**（`SEC-003`）。

---

## 2. 真实数据源盘点与状态 Owner 边界

以下全部数据文件已于 2026-12-15 在执行主机实测核验存在且持续产流：

### 2.1 系统架构与数据流图

```text
┌──────────────────────────────────────────────────────────────────────────────────┐
│                     WSL2 宿主（对 akashic-core 正式容器零侵入）                    │
│                                                                                  │
│  [实时生活流（只读）]                        [值班大脑记忆（只读）]                │
│  • watch/events/YYYY-MM-DD.jsonl            • watch/log/YYYY-MM-DD.md           │
│    ├─ phone.media (Apple Music/B站/抖音)      (每条 → log / inbox / wake + 理由)  │
│    ├─ phone.location (【创客空间】【安大宿舍】)• watch/cases.md (11 条进化判例)    │
│    ├─ ambient-today (合肥实时天气/温差)       • watch/WATCH.md (34 条嘱托/习惯)    │
│    ├─ local-workspace (Obsidian/代码更新)    • watch/places.md / journal/        │
│    └─ phone.delivery / phone.job            • watch/sources/phone-taste.jsonl   │
│  • mi_health-local/mi_health.sqlite3        • watch/trail.md / notes.md         │
│  • wrist-local/wrist_pad_state.json         • watch/wrist-questions.json        │
│                                             • watch/symbiote-diary.json (可选)   │
│                 │                                          │                     │
│                 └──────────────────┬───────────────────────┘                     │
│                                    ▼                                             │
│       scripts/wrist_world_engine.py & wrist_mind_engine.py (asyncio.to_thread)   │
│                      │                                       ▲                   │
│                      │ 原子读写 0600 (线程+协程双锁)           │ 幂等只追加写入       │
│                      ▼                                       │                   │
│           wrist_world_state.json                  watch/wrist-answers.jsonl      │
│                                    │                                             │
│                                    ▼                                             │
│                      scripts/wrist_uds_bridge.py (:12237)                        │
│              ├─ 本地鉴权路由：/world /world/collect /world/wake /mind /qa/answer  │
│              ├─ 旧包兼容路由：/brief* /sentinel*                                  │
│              └─ 100% 透传：/healthz /pad /decide ──▶ runtime/wrist.sock          │
└────────────────────────────────────┬─────────────────────────────────────────────┘
                                     │ Tailscale TCP :2237 (IPv4, Bearer 鉴权)
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│                    小米 14 (Tailscale tun1 + 蓝牙网络共享)                         │
└────────────────────────────────────┬─────────────────────────────────────────────┘
                                     │ 蓝牙 TUN
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│              REDMI Watch 6 (Xiaomi Vela 5.0 · 432×514 px · 3 屏星海)              │
│     Screen 1: 实时生活同频 & 拍板 | Screen 2: 啾啾想懂你 (是/不清楚/否) | Screen 3: 她眼中的你   │
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 状态 Owner 矩阵（单一写入方原则）

| 状态对象 | 路径 | 唯一写入方 | 本项目权限 |
|---|---|---|---|
| 拍板与轻语状态 | `plugin-data/wrist-local/wrist_pad_state.json` | `wrist@local`（容器内） | 桥接层**严格只读** |
| 小米健康数据库 | `plugin-data/mi_health-local/mi_health.sqlite3` | `mi_health@local`（容器内） | 桥接层**严格只读** |
| Watch 全部认知档案与待问队列 | `workspace/watch/{events,log,journal,cases.md,WATCH.md,places.md,trail.md,notes.md,wrist-questions.json,sources/phone-taste.jsonl}` | `watch` 调度器（每日复盘 / `dream`） | 桥接层**严格只读** |
| 可选夜间润色日记 | `workspace/watch/symbiote-diary.json` | `watch` 每日复盘回合 | 桥接层**只读**（缺失则自动回退 `cases.md` 快路径） |
| **腕上好奇回答记录（新增）** | `workspace/watch/wrist-answers.jsonl` | `wrist_uds_bridge.py`（经 `wrist_mind_engine.py`） | **按 `question_id` 幂等追加 + `fsync`**，供 `watch` 每晚吸收 |
| **共生世界养成态（新增）** | `plugin-data/wrist-local/wrist_world_state.json` | `wrist_uds_bridge.py`（经 `wrist_world_engine.py`） | **原子写（tmp + `fsync` + `os.replace`）** |
| 端侧断网缓存 | Watch `@system.storage`（`akashic_world_cache_v2` / `akashic_mind_cache_v2`） | `com.akashic.wrist` | 离线秒开缓存，不作真源 |

---

## 3. 事实边界与前置 Spike Gates（已实测 / 推断 / 未知边界）

### A. 已实测事实（本仓库已验证）

| 能力项 | 实测结论 | 验证证据 |
|---|---|---|
| 实时听歌/看视频信号 | `watch/events/*.jsonl` 已实测包含近实时 `phone.media` 边沿，例如 `Apple Music [playing] 红豆`（`红豆 · 王菲`）、`Ref:rain · Aimer`、`当冬夜渐暖 · 孙燕姿`、`Apple Music [paused]` 与 `哔哩哔哩 [playing/paused]`（延迟 1～3 秒） | 2026-12-15 实采 `events/2026-12-13.jsonl` 与 `2026-12-15.jsonl` |
| 实时地点命名 | `phone.location` 已自动按 `watch/places.md` 300m 围栏打标 `【创客空间】` 与 `【安大宿舍】` | 2026-12-15 实采 `events/2026-12-15.jsonl` |
| 值班判决与中文推理 | `watch/log/YYYY-MM-DD.md` 逐条记录 `#eXXXX [source] 标题 → log / inbox / wake｜中文理由（模型名）`，如 `16:54 #e4962 [phone.delivery] 美团外卖 · 骑手已接单 → log｜美团外卖骑手已接单属于常规配送过程流水...` | 2026-12-15 实采 `watch/log/2026-12-15.md` |
| 成长历史与共学落盘 | `watch/journal/` 存有 2026-11-24 起共 20 天复盘手记，`watch/cases.md` 有 11 条带日期判例，`watch/WATCH.md` 有 34 条嘱托，`watch/wrist-reviews.jsonl` 已收到真机 REDMI Watch 6 实点写入 | 2026-12-15 实查主机 `watch/` 目录 |
| 动画复位与安全区 | 物理真机满屏 `432×514`（`R=66`）；底部页码点须 `<= 448px`；一次性全屏动画必须 `show="{{fxVisible}}"` + `1240ms` 强制复位防 Vela 5.0 末帧滞留 | `v0.8.0`～`v0.10.0` 模拟器与真机实证 |
| `@system.sensor` 能力 | `aiot-toolkit@1.1.4` 打包器与 Vela 官方文档确认支持 `subscribeAccelerometer({ interval: 'ui' })` 与 `unsubscribeAccelerometer()` | 2026-12-15 SDK 与文档核验 |

### B. 未知边界（进入 Spike Gates，未实测前不凭假设写死）

| 编号 | 未知边界 | 实测门禁 | 失败兜底 |
|---|---|---|---|
| **`SG-4`** | REDMI Watch 6 固件 `3.100.043` 上 `subscribeAccelerometer` 的实际单位（`m/s²` 还是 `g`）、回调频率（社区线索 ~11Hz）与甩腕两下峰值范围 | 最小探针实测静止基线、甩腕峰值与 `onHide()` 退订后无残留唤醒，结论回填 `05-hardware` | 自适应 EMA 基线归一化（兼容两种单位）+ 起雾时 3 连点角色手动擦雾 |
| **`SG-5`** | Screen 1 同时运行「静态底图 + 1 层动效覆层（音符/飘雪）+ 角色律动/浮游 + 最多 3 枚星砂球 + 瞬态烟花」的真机帧率与内存 | Vela 5.0 模拟器与真机连续 60 秒互动 + 10 次点爆压测 | 星砂球切为静态微光，严守同屏仅 1 层无限循环全屏覆层 |
| **`SG-6`** | 3 屏 `<swiper>`（Screen 2～3 复用静态暗色底图、零常驻 PNG 动画，v0.16.0 已收敛为 3 屏）+ 前台 10 秒轮询 `/world` + 5 分钟听歌滚歌词常亮在真机的滑屏流畅度与续航 | 真机滑动 20 次切屏测内存/卡顿与日常听歌续航，确认 `onHide` 立即停掉 10s 轮询定时器；仅 Screen 1 激活时运行动效 | 若内存或续航吃紧，把 Screen 1 前台轮询从 10s 放宽到 15s，并在离屏（`pageIdx !== 0`）通过 `if`/`show` 暂停 Screen 1 覆层动画 |

---

## 4. 三屏闭环交互与视觉设计（零表格感、零打字、零外放）

```text
┌────────────────────────────┐   ┌────────────────────────────┐   ┌────────────────────────────┐
│ 第 1 屏：实时生活同频主屏    │   │ 第 2 屏：啾啾想懂你          │   │ 第 3 屏：她眼中的你          │
├────────────────────────────┤   ├────────────────────────────┤   ├────────────────────────────┤
│ •86%   [红豆 · 王菲]  12/15 │   │ 啾啾想懂你        ● 待问 3 题│   │ 她眼中的你     ● 相识第 22 天│
│           22:11            │   │                            │   │                            │
│  ♪(音符)          ✦(好梦)  │   │ [啾啾64×64] [作息猜测]  1/3 │   │ Lv.1 星尘初遇    ★ 40 / 100 │
│        ┌────────┐          │   │             观察：01:00后睡 │   │ ████████░░░░░░░░░░░░░░░░░░ │
│        │  啾啾   │  ♪      │   │ ┌────────────────────────┐ │   │ 31条默契 · 11个判例 · 已懂3题│
│        │(戴耳机) │         │   │ │ 最近常熬到凌晨一点后才  │ │   │ 记得你：创客空间 · 爱听孙燕姿│
│        └────────┘          │   │ │ 歇下，主要是因为求职复  │ │   │ ┌────────────────────────┐ │
│                            │   │ │ 习和项目冲刺叠在一起吗？│ │   │ │ [12/15] [印证新知] 1/5>│ │
│ 还没跟你牵着手 走过荒芜沙丘 │   │ └────────────────────────┘ │   │ │ 这阵子晚睡是因为冲刺， │ │
│ 可能从此以后 学会珍惜天长… │   │ [ 不是 ]  [不清楚]  [ 是的 ] │   │ │ 早十点前安静等你自然醒~│ │
│           ● ○ ○            │   │ 随手点一下 +5★ · 静默不催答 │   │ └────────────────────────┘ │
└────────────────────────────┘   │           ○ ● ○            │   │ 心率79·4520步 / 徽章 3/12  │
                                 └────────────────────────────┘   │           ○ ○ ●            │
                                                                  └────────────────────────────┘
 ※ 一旦有未过期 proposal：自动切回第 1 屏全屏拍板态，锁定滑屏、暂停动效与星砂；拍板完成后无缝回到同频世界。
```

### 4.1 第 1 屏：实时生活同频状态机（Live Activity Priority Engine）

由宿主 `wrist_world_engine.py` 根据真实时间线按**严格优先级**仲裁当前「此刻她正和你同步做什么」（端侧零业务硬编码）：

| 优先级 | `activity` 模式 | 真实判定条件（宿主只读解析） | 啾啾立绘与专属动效 | 覆层 FX | 无框轻语示例 |
|---|---|---|---|---|---|
| **P0** | `proposal` | `/pad` 存在未过期 `proposal` | 拍板立绘（全屏拍板态，锁滑屏） | 无 | 服务端拍板标题与摘要 |
| **P1** | `music`（一起听歌） | `phone.media`（及 `phone-use` `events.sqlite3` 实时流）最近状态为音乐 App 的 `[playing]` 且距今 `<= 30 min` | `hero_music.png`（戴耳机闭眼陶醉）+ CSS **`musicSway` 左右轻摇打拍** + `brightness.setKeepScreenOn` 5 分钟听歌常亮 | `fx_music_notes.png`（发光音符覆层） | **双行实时同步 LRC 滚歌词**（由 `scripts/wrist_lyrics_engine.py` 经网易云 + LRCLIB 双源拉取并缓存至 `lyrics_cache/`，无歌词时回退 `陪你听《歌名》· 歌手`） |
| **P2** | `watching`（一起看剧） | `phone.media` 最近状态为视频 App（B 站 / 抖音 / YouTube / 小红书）的 `[playing]` 且距今 `<= 12 min` | `hero_care.png`（好奇陪看）+ 柔和浮游 | 当前气象覆层 | `在看「视频标题」呀~` / `陪你刷B站呀，别看太晚咯~` |
| **P3** | `delivery`（盯外卖） | `phone.delivery` 最近 `35 min` 内有「骑手已接单 / 配送中」且尚未送达 | `hero_hungry.png`（馋嘴期待）+ 轻快跳动 | 当前气象覆层 | `外卖在路上啦，送到第一时间叫你~` |
| **P4** | `focus`（陪写代码/笔记） | `local-workspace` 最近 `25 min` 内有 Obsidian / 代码实质更新 | `hero_study.png`（`62_极客学霸` 眼镜专注态，旧端自动兼容映射 `salute`）+ 沉稳微浮 | 当前气象覆层 + 掉落 `craft` 星砂 | `刚推进了Akashic笔记，继续冲呀~` |
| **P5** | `sedentary_fog`（久坐起雾） | `mi_health` `fresh` 且 `sit_minutes >= 60` 且距上次唤醒 `>= 45 min` | `hero_sleepy.png`（犯困打盹） | `fx_fog_light/heavy.png`（玻璃起雾）；甩腕或 3 连点清雾放烟花 | `连坐90分钟玻璃起雾啦，甩甩手腕叫醒我？` |
| **P6** | `ambient_life`（现实气象+地点底座） | 上述瞬时态均未命中时的自然底座 | 若 `weather=snow` 或 `temp<=4°C` 用 `hero_cold.png`（`51_冷到结冰` 雪天怕冷态，旧端自动兼容映射 `care`）；深夜 `23:00–06:00` 用 `hero_sleepy.png`；其余按自然情绪流转 | `fx_weather_snow` / `rain` / `sun` / `stars` | `外面小雪才 1°C，手别冻僵啦~` |

**音乐媒体解析细节（防卡死、防空标题）**：
- Android 媒体广播常先发一条 `Apple Music [playing]`（`text="com.apple.android.music"`），几毫秒后再发 `Apple Music [playing] 红豆`（`text="红豆 · 王菲"`）；
- 解析器按 App 维护最新 `(state, track, artist, ts)`：遇到包名壳事件时继承同 App 30 秒内最近曲名；一旦收到同 App 的 `[paused]` / `[stopped]`（或超过 15 分钟无新事件），立即丝滑退出 `music` 态，绝不出现“早停歌了她还戴着耳机”的假状态！

**现实人生掉落「星砂球」（最多 3 枚，悬浮于四角安全轨绝不挡脸）**：
- 只要非 `proposal` 态，今日尚未收集的真实人生里程碑（`local-workspace` 笔记/代码 `+15✦`、`mi_health.sleep >= 7h` 好梦 `+20✦`、`mi_health.posture` 起身活动 `+15✦`、`phone.job` 真人进展 `+25✦`、`phone.delivery` 送达 `+10✦`）会作为发光星砂球悬浮于边缘轨道（左上 `36,132` / 右上 `340,132` / 左中 `26,264` / 右中 `350,264`）；
- 点破即爆星芒粒子 + 短震 + 底部无框轻语 + 幂等计入羁绊等级；未收集 24 小时自然消散（零待办负担）。

### 4.2 第 2 屏：啾啾想懂你（零打字「不是 / 不清楚 / 是的」生活好奇印证）

按维护者评审去掉偏运维的挡噪数字漏斗与 RSS 刷卡后，第 2 屏专注服务于**让啾啾更懂你**，与 Akashic `0165`（见闻与 `dream` 整理记忆）形成闭环：

1. **动态问题来源（零机械硬编码题库）**：
   - 由 `watch` 每日复盘与 `dream` 整理记忆基于近期时间线中的**未印证猜测**（如 `memory/topics/user-current.md` 中“只有一处依据”的推断）以及尚未了解的日常偏好盲区（外卖忌口、清晨免扰边界、写码听歌习惯等）生成 3～5 道简短自然的二元小好奇，落盘至 `watch/wrist-questions.json`，**静默躺在第 2 屏绝不震表催答**。
2. **界面组成（1:1 预抗锯齿小头像 + 气泡卡片 + 三选一大热区）**：
   - 顶部：`啾啾想懂你` + 状态胶囊（`待问 N 题` / `已聊完 · 累计 N`）；
   - 角色头栏：预烘焙 `64×64` 1:1 抗锯齿情境头像（`qa_sleepy` / `qa_hungry` / `qa_care` / `qa_study` / `qa_music` / `qa_shy`，规避 Vela 5.0 最近邻缩放锯齿）+ 话题色标胶囊 + 进度 `1 / N` + 一句话好奇来源（如 `观察：近两周多在 01:00 前后入睡`）；
   - 问题气泡：`21px` 高对比大字问题正文，垂直居中；
   - 底部三选一按钮：**`[不是（记偏啦）]`** / **`[不清楚（看情况）]`** / **`[是的（猜对啦）]`**；点击 0 延迟切下一题并奖 `+5★` 星砂；
   - 全部答完时切换为 `128×128` `qa_rest_happy.png` 开心休息态（`今天的小好奇都聊完啦~`）。
3. **夜间零额外耗费吸收飞轮**：
   - 点击经 `POST /qa/answer` 按 `question_id` 幂等追加至 `watch/wrist-answers.jsonl`（不实时拉起后台大模型，零额外额度开销）；
   - 每晚既有的复盘与 `dream` 统一吸收：`yes` / `no` 转化为本人印证事实更新 `MEMORY.md`、`user-current.md` 或 `WATCH.md` 并同步 `symbiote-diary.json`；`unsure` 标记为“看情况/非固定规律”防过度归纳死规矩。

### 4.3 第 3 屏：她眼中的你 · 方案 1「懂你也在替你盯」（`schema_version: 3`）

采用零背景位图 + 100% 纯实色暮光三段式卡片（`#241c58` 底色 + `#3b2e7e` / `#342970` / `#2c2262` 宝石卡片），只读聚合自 `watch/log/`、`watch/wrist-answers.jsonl`、`memory/topics/user-current.md`、`watch/WATCH.md`、`watch/trail.md` 及可选 `watch/symbiote-diary.json`：

1. **顶部头栏**：`她眼中的你` + 右侧状态胶囊 `{{status_pill}}`（如 `05:06 已整理记忆`，点击触发全局刷新）。
2. **顶部认知画像主卡（可点翻页，`1 / 5`）**：按优先级组装 `symbiote-diary.json` 夜间润色手账、`watch/log` 当日新增 `记忆改动：+`（`[今日新记]`，过滤 `MEMORY.md` 压缩重排旧行并脱敏邮箱/手机号）、`wrist-answers.jsonl`（`[腕上印证]`，第 2 屏作答后乐观即时插入）与 `user-current.md` Dream 画像切片（`[作息节律]` / `[近期主线]` / `[相处分寸]`）。
3. **中部「正替你盯着」卡（可点轮换双行嘱托）**：解析 `watch/WATCH.md` `## 叫醒我` 与 `## 留意` 统计（如 `7 项嘱托 · 24 条分寸 >`），双行展示当前在盯事项与来源胶囊（如 `25 家已投岗位 · 等 HR 真人回复 [BOSS]`、`明晚雨雪或降温 · 睡前提醒 [天气]`）。
4. **底部守夜与后台足迹条（可点轮换近 3 条足迹）**：第一行汇总当日巡守轮数与挡噪率（如 `今日巡守 37 轮 · 挡掉 88% 噪音`），第二行提炼 `watch/trail.md` 最近高价值后台行动（如 `后台足迹：10:09 趁手机在线补投传音控股已送达`）。

---

## 5. 久坐擦雾交互与 Vela NuttX 传感器安全边界

- **生产默认触屏轻点两下擦雾（零传感器功耗、零内核重入风险）**：2026-12-16 真机实测发现 Vela OS（基于无 MMU 进程隔离的 NuttX RTOS）在 `sensor.subscribeAccelerometer` 原生 C `uORB` 回调栈内同步调用 `unsubscribeAccelerometer()` 会触发悬空指针硬件复位；因此 `v0.19.1+` 默认关闭加速度计订阅（`tuneAccelEnabled: false`），起雾期间自动互斥卸载天气粒子叠层（节省 `888 KB` RGBA 显存），在主屏 3.5 秒内**轻点两下啾啾**即平滑清雾 45 分钟并错峰 `140ms` 上报 `POST /world/wake`（满 30 分钟冷却奖 `+10★`）。
- **可选诊断探针异步解耦**：仅当通过 `wrist_diag_service.py` 显式下发 `accel_enabled: true` 或 `diag_sensor: true` 时才启用 `interval: 'normal'` 采样（强峰冻结基线 EMA + 15~20s 硬超时退订），且回调命中后仅置位 `shakeDisarmed = true`，强制经 `setTimeout(..., 50)` 脱离原生 C 回调栈后再执行退订。

---

## 6. 端云接口契约（严格沿用 `:2237` Bearer 窄口）

全部由 `wrist_uds_bridge.py` 本地响应（校验 `0600` `wrist_token`，未授权一律 `401`，单请求短连接 `Connection: close`），按职责拆为两个轻量读端点，避免单包过大拖慢蓝牙 TUN：

### 6.1 `GET /world`（第 1 屏高频同步，前台 10s 轮询，响应硬限 `< 2.0 KiB`）

```json
{
  "schema_version": 2,
  "server_ts": 1797325260,
  "activity": {
    "mode": "music",
    "mood": "music",
    "motion": "sway",
    "fx": "music_notes",
    "title": "Ref:rain",
    "subtitle": "Aimer",
    "whisper": "♪ 陪你听《Ref:rain》· Aimer",
    "since_hm": "16:58"
  },
  "environment": {
    "place": "创客空间",
    "weather_fx": "snow",
    "badge": "创客空间 · 小雪 1°C",
    "temp_c": 1.0,
    "day_phase": "day",
    "bg_key": "world_music"
  },
  "vitality": {
    "status": "fresh",
    "fog_level": 0,
    "hr_bpm": 83,
    "sit_minutes": 12,
    "steps": 3607,
    "sleep_label": "9h33m"
  },
  "orbs": [
    {
      "id": "e4943",
      "kind": "craft",
      "slot": 0,
      "reward": 15,
      "label": "笔记",
      "pop_text": "刚改了 Akashic 笔记！专注 +15✦"
    }
  ],
  "growth": {
    "days_together": 22,
    "stardust_total": 340,
    "bond_level": 4,
    "bond_title": "默契共生"
  }
}
```

### 6.2 `GET /mind`（第 2、3 屏低频同步，左滑或 60s 刷新，响应硬限 `< 3.6 KiB`）

> 说明：`v0.16.0` 三屏端侧消费 `qa`（第 2 屏「啾啾想懂你」）与 `memory`（第 3 屏「她眼中的你」）；为兼容线上尚未覆盖升级的旧版 4 屏快应用，当前响应仍暂留只读兼容字段 `funnel` 与 `decisions`（最多 3 条），待真机全量切至 `v0.16.0` 后再行裁剪。

```json
{
  "schema_version": 2,
  "server_ts": 1797325260,
  "log_day": "2026-12-15",
  "qa": {
    "pending_count": 3,
    "answered_today": 1,
    "answered_total": 4,
    "questions": [
      {
        "id": "q_20261215_sleep",
        "tag": "作息猜测",
        "mood": "sleepy",
        "tone": "life",
        "question": "最近常熬到凌晨一点后才歇下，主要是因为求职复习和项目冲刺叠在一起吗？",
        "context": "观察：近两周多在 01:00 前后入睡"
      }
    ]
  },
  "memory": {
    "days_together": 22,
    "rules_count": 34,
    "wake_rules": 12,
    "care_rules": 22,
    "cases_count": 11,
    "places_count": 2,
    "reviews_total": 6,
    "qa_answered_total": 4,
    "taste_line": "创客空间/宿舍 · 爱听孙燕姿/Aimer · AI与游戏",
    "dream_note": "今晨 05:12 已复盘沉淀新记忆",
    "milestones": [
      {
        "date": "12-15",
        "tag": "印证新知",
        "text": "这阵子晚睡是因为冲刺，早十点前安静等你自然醒~"
      },
      {
        "date": "12-14",
        "tag": "纠错成长",
        "text": "上次模型断线漏了拼多多签收，我牢记恢复后绝不能吞掉积压快递！"
      }
    ]
  },
  "funnel": {
    "captured": 62,
    "silenced": 56,
    "inbox": 4,
    "nudged": 2,
    "sources_count": 8,
    "quiet_pct": 90,
    "last_patrol_hm": "16:54",
    "note": "帮你把 90% 噪音安静挡在门外~"
  },
  "decisions": [
    {
      "id": "e4962",
      "hm": "16:54",
      "source": "外卖动态",
      "action": "log",
      "action_label": "已挡噪",
      "tone": "job",
      "title": "美团外卖 · 骑手已接单",
      "thought": "骑手刚接单只是配送流水，等真正送达或出取餐码再叫你~"
    }
  ]
}
```

### 6.3 写接口（全部幂等）
- **`POST /qa/answer`**：`{question_id, answer: "yes"|"no"|"unsure", question, tag, context, request_id}` → 按 `question_id` 幂等追加 `watch/wrist-answers.jsonl`，首次回答联动奖励 `+5★` 星砂；
- **`POST /world/collect`**：`{event_id, request_id}` → 幂等收集星砂球、写 `wrist_world_state.json`；
- **`POST /world/wake`**：`{method: "shake"|"rub_tap", request_id}` → 清雾 45 分钟并按 30 分钟冷却奖 `+10★`；
- **`POST /sentinel/review`**（保留兼容未升级旧包）：原子追加 `watch/wrist-reviews.jsonl`。

---

## 7. 持久化治理、故障退化与回滚边界

### 7.1 持久化契约（`wrist_world_state.json`，权限 `0600`）
- **唯一写入者**：`wrist_uds_bridge.py` 进程内的 `wrist_world_engine.py`（所有阻塞磁盘/SQLite/歌词读取经 `asyncio.to_thread` 离事件循环执行，状态写回经每事件循环 `asyncio.Lock` + 线程级 `_WORLD_STATE_IO_LOCK` 串行化 + tmp `fsync` + `os.replace` 原子写；`GET /world` 触发被动徽章解锁时在线程锁内重载最新状态并仅合并新增徽章，防止覆盖并发星砂或收集记录）；
- **允许的原位更新**：`stardust_total`、`bond_level`、`unlocked_badges`、`collected_event_ids`、`last_motion_wake_ts`、`daily_stats`；
- **逻辑失效方式**：未收集星砂超过 24 小时自动不再投影；`collected_event_ids` 按 7 天窗口滚动清理防膨胀；`last_motion_wake_ts` 超过 45 分钟自然失效；
- **物理删除红线**：**当前不得自动物理删除**用户的累计星砂、默契等级与徽章记录；仅允许用户在明确授权重置时由维护者手工备份后移除；
- **损坏恢复证据**：文件损坏时打印 `WARNING`、保留现场副本 `.corrupt.<ts>` 并以初始态平滑重建，绝不阻塞 `/pad`、`/world` 或 `/mind`。

### 7.2 失败、并发与离线处理
- **断网 / Tailscale 暂断**：手表端读 `@system.storage` 缓存 1 秒内秒开，隐藏技术断连条（`VIS-003`）；
- **音乐状态断报防卡死**：若手机断联未发 `[paused]`，超过 15 分钟自动回落到气象/地点底座，不让啾啾永远卡在听歌态；
- **任何 watch 日志缺失/坏行**：逐行容错跳过，`thoughts` 为空时优雅展示 `今天很安静，外部暂无需要操心的事~`；
- **回滚路径**：完整保留既有 `/pad`、`/decide`、`/brief`、`/sentinel` 接口与 `v0.10.0.rpk` 备份，随时可一键回滚且 `akashic-core` 全程零变更。

---

## 8. 资产流水线与 `.rpk` 体积预算

严守 `VIS-001` 统一画风（Gemini 二创小啾啾 + 2.2px 柔边）与 24-bit 真彩预烘焙，总包体预算红线 **`<= 2.6 MB`**（手表剩余空间 `254 MB`）：

| 阶段 | 资产明细 | 体积增量 |
|---|---|---|
| 现有基线（`v0.10.0`） | 8 套立绘 + 5 套星海底图 + 基础光波与暗角 | `1.50 MB` |
| **Phase 1 程序化烘焙（`bake_assets.py`）** | `fx_music_notes.png`（音符）、`fx_weather_snow.png`（飘雪）、`fx_weather_rain.png`（斜雨）、`fx_weather_sun.png`（晴光）、`fx_fog_light/heavy.png`（起雾）、`fx_firework.png`（烟花）、4× `orb_*.png`（`56×56` 星砂球） | `+0.13 MB` |
| **Phase 2/3 专属新立绘（`256×256` RGBA）** | `hero_music.png`（戴耳机闭眼听歌）、`hero_study.png`（`62_极客学霸` 眼镜专注陪写）、`hero_cold.png`（`51_冷到结冰` 雪天怕冷） | `+0.40 MB` |
| **实测构建产物（`v0.16.0`）** | 11 套 `256×256` 立绘 + 7 张 `1:1` 抗锯齿问答头像 + 完整同频覆层（烘焙资产共 `2147.8 KB`） | **`.rpk` 实测 `2.14 MiB`**（充裕低于 `2.6 MB` 上限） |

---

## 9. 分阶段实施路线与验收标准（TST-001）

为了把如此丰满的系统稳稳落地、每步都能在真机上立刻玩到爽，拆为 **4 个可独立验收的切片**：

### Phase 0 · 去外放 + Spike Gates（`SG-4` / `SG-5` / `SG-6`，0.5 天）
- 移除 `@system.audio` 与外放按钮；
- 完成 4 屏 `<swiper>` 内存/滑屏压测（`SG-6`）、多层动效帧率测试（`SG-5`）与 REDMI Watch 6 加速度计单位/阈值探针（`SG-4`），结论回填 `05-hardware-toolchain-and-verification.md`。

### Phase 1 · 「实时生活同频」核心上线（`v0.11.0`，1～2 天）
- **交付**：
  - 后端实现 `scripts/wrist_world_engine.py`（完整实时活动优先级状态机：`music` / `watching` / `delivery` / `focus` / `sedentary_fog` / `ambient_life` + 星砂掉落 + `wrist_world_state.json` 原子持久化）并挂载 `GET /world`、`POST /world/collect`、`POST /world/wake`；
  - 优先生成核心新立绘 **`hero_music.png`**（戴星光耳机闭眼听歌！）+ `bake_assets.py` 烘焙音符/飘雪/落雨/起雾/烟花/星砂覆层；
  - 手表端第 1 屏升级为实时同频主屏（前台 10s 轮询，支持 Apple Music 播放时秒变戴耳机摇摆 + 飘音符、合肥小雪飘雪、点击星砂球爆裂收集、拍板绝对优先）。
- **验收标准**：
  1. 手机打开 Apple Music 放一首歌，10～15 秒内手表第 1 屏切入 `hero_music` 戴耳机摇摆 + 飘音符 + 显示真实歌名歌手；点暂停后 15 秒内平滑退回现实天气/地点态；
  2. 存在 `local-workspace` 笔记更新时，主屏边缘出现紫晶星砂球，点破爆裂并幂等写入隔离 `wrist_world_state.json`（重放同 `event_id` 返回 `duplicate: true`）；
  3. 收到未过期 `proposal` 立即切全屏拍板态并锁滑屏；断网 1 秒内秒开缓存；`92/92` 回归测试全通。

### Phase 2 · 「透过啾啾看值班大脑与成长」上线（`v0.12.0`，1～2 天）
- **交付**：
  - 后端扩展 `GET /mind`：实时解析 `watch/log/YYYY-MM-DD.md` 生成「今日守护过滤漏斗」+「最近 5 条带中文理由的思考气泡」；聚合 `watch/cases.md`、`WATCH.md`、`places.md`、`journal/`、`phone-taste.jsonl`、`wrist-reviews.jsonl` 生成「认知四维」+「可翻页成长手账」；
  - 手表端上线完整 4 屏（第 2 屏守护滤网 + 第 3 屏成长手账 + 第 4 屏共学小课堂，共学打分同步 `+5✦`）；
  - 在 `watch/WATCH.md` 每日复盘补充可选维护 `watch/symbiote-diary.json` 约定（让值班每晚把新学到的判例用啾啾第一人称润色写进小本本，缺省自动回退确定性解析）。
- **验收标准**：
  1. 第 2 屏过滤漏斗三类计数（`log` / `inbox` / `wake`）与当日 `watch/log/YYYY-MM-DD.md` 真实条数一致，轻点思考气泡可顺畅轮播 5 条真实判决与中文理由；
  2. 第 3 屏准确显示相识天数、常去地点、嘱托/判例数，点击成长卡片可逐条翻看 `cases.md` 里的历史成长印记；
  3. 第 4 屏点「不用管 / 记住它 / 帮我查」原子落盘 `watch/wrist-reviews.jsonl` 并联动星砂计数增加。

### Phase 3 · 体感甩腕破雾 + 剩余新立绘精修 + 真机佩戴验收（`v0.13.0`，1 天）
- **交付**：
  - 接入按 `SG-4` 标定的 `@system.sensor` 甩腕破雾（配 45 秒自动休眠 + 3 连点擦雾兜底）；
  - 补齐 `hero_study.png`（小本本陪写代码）与 `hero_cold.png`（围巾雪天怕冷）并统一 2.2px 柔边烘焙；
  - AstroBox 一次性覆盖安装真机 REDMI Watch 6，恢复小米运动健康与 `NotifySyncService`，完成 24 小时真机佩戴（听歌同频 + 久坐甩腕 + 续航 + `ntfy` 通知）全量验收。

---

## 10. `v0.16.0` 落地验收证据与真机转正门禁

1. **已完成实测证据（2026-12-15）**：
   - **真机 `v0.14.0` 在线闭环**：REDMI Watch 6 真机已在线跑通主屏同频、双源 LRC 同步滚歌词（`lyrics_cache/` 已缓存 8 首实测曲目）与星砂收集（`wrist_world_state.json` 累计 `160★`、解锁 3 枚徽章）；
   - **`v0.16.0` 三屏问答闭环模拟器与回归套件验收**：锁定 `aiot-toolkit@1.1.4`（`component: false`、`debug: false`）产出签名包 `com.akashic.wrist.release.0.16.0.rpk`（`2.14 MiB`）；`tests/wrist_v070/run_suite.py` **92/92 全绿**；`tests/wrist_v070/emu_replay_v0160.js` 在无头 `Vela_Miwear5` 模拟器通过 3 屏 5 态（主屏滚歌词、第 2 屏「啾啾想懂你」多题切换、`是 / 不清楚 / 不是` 落盘 `wrist-answers.jsonl`、答完开心休息态、第 3 屏「她眼中的你」同步 `已懂 3 题` 与重复提交幂等不重奖）实拍验收；宿主 `akashic-wrist-bridge.service` 与 `watch/WATCH.md` 夜间出题吸收规则均已上线。
2. **转正 [0006](../decisions/0006-cyber-symbiote-four-screen-living-world.md) 的剩余真机门禁**：
   - 经 AstroBox 一次性覆盖侧载 `v0.16.0.rpk` 至 REDMI Watch 6 并恢复小米运动健康蓝牙连接；
   - 在日常佩戴中观测一轮夜间复盘/Dream 对 `wrist-answers.jsonl` 的记忆印证吸收与 `SG-4` 久坐甩腕破雾表现，回填 [05 硬件与验证](05-hardware-toolchain-and-verification.md)。

# Akashic Wrist — REDMI Watch 6 无骚扰拍板与 3 屏赛博共生体终端

**多端生态仓库**：[Core (`akashic`)](https://github.com/namei32/akashic) · [Plugins (`akashic-plugins`)](https://github.com/namei32/akashic-plugins) · [Android (`akashic-android-shell`)](https://github.com/namei32/akashic-android-shell) · **Watch (`akashic-wrist`)**

**Akashic Wrist** 是 [Akashic 个人 AI 系统](https://github.com/namei32/akashic) 在 **REDMI Watch 6（Xiaomi Vela OS 5.0）** 上的穿戴协同与活体陪伴终端。它坚持零打字、零外放、不抢原生表盘：当你锁屏放下手机，AI 准备好一件事轻震问你，**抬腕 3 秒点一下「好呀去办」，兜里的锁屏手机就会在后台虚拟屏安静办完**；平时没有提议时，手表化作连接现实生活与 `watch` 大脑的 **3 屏赛博共生体**——第 1 屏陪你戴耳机同步滚歌词、写笔记掉星砂、雪天怕冷抱臂、久坐起雾甩腕放烟花；第 2 屏由小啾啾带着真实生活观察静默问你小好奇，你随手点一下**「不是 / 不清楚 / 是的」**帮她印证记忆；第 3 屏次日就能在「她眼中的你」手账里看到新沉淀的默契。

---

## 一、10 秒看懂一次完整交互体验

1. **AI 自己学会何时该问你（零写死提示词）**
   - 服务端 `watch` 从你的日常时间线（作息、位置、听歌、体征）和历史反馈里自主学习习惯，而不是在代码里写死“11:30 问外卖”。当它觉得眼下值得帮你办某件事，就会调用中立工具 `wrist_propose` 发起一条提议。
2. **五道硬闸门帮你挡掉所有骚扰**
   - 发出震动前，服务端会按顺序做确定性拦截：深夜 23:00–08:30 或免打扰直接静音 → 7 天内推过的同 ID 绝不重震 → **检查手机是不是正在解锁亮屏使用**（亮屏就静默避让，锁屏才震表；唯有**取餐码 / 取件码**等强凭证无条件穿透，且把核心码直接置顶在弹窗第一行）。
3. **抬腕打开「拍板优先 + 3 屏共生」快应用，3 秒内做决定**
   - 收到轻震后打开手表快应用（`v0.16.0`，`.rpk` `2.14 MiB`，充裕低于 `2.6 MB` 预算）：有未过期提议时自动切回第 1 屏全屏抢占展示标题、一句话摘要与 `[不用啦]` / `[好呀去办]` 两个大按钮并锁定滑屏；没提议时无缝回到 **3 屏静音赛博共生体**（① 实时生活同频 + `0～2` 个动态快捷槽 → ② 啾啾想懂你「不是 / 不清楚 / 是的」零打字问答 → ③ 她眼中的你成长手账）。
4. **锁屏手机后台静默办理 + 反馈回流越学越准**
   - 点击「好呀去办」后，服务端通过 `programmatic.v1` 拉起独立后台会话，直接驱动 [Android Shell](https://github.com/namei32/akashic-android-shell) 在**锁屏手机的独立后台虚拟屏**里把事办完（资金支付前强制停下交给人确认）；同时无论你点确认、点拒绝，还是震表后超时没理，都会以状态事件写回 `watch` 时间线，让 AI 自己记住你喜欢或讨厌哪类主动提议。

---

## 二、为什么刻意做减法？（三个关键产品与工程取舍）

在做完早期双层架构与 4 屏探索实验后，我们在 [ADR-0005](docs/decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 与 [ADR-0006](docs/decisions/0006-cyber-symbiote-four-screen-living-world.md) 中做了两次关键收敛：

| 刻意放弃的做法 | 现在的方案与原因 |
|---|---|
| ❌ **自定义 Lua 表盘 + 2×2 信息墙 + 运维漏斗/RSS 刷卡 + 扬声器外放** | 归还系统原生表盘的美观与省电，移除扬声器外放与冰冷的运维监控感；手表聚焦“**锁屏关键提醒 + 3 秒拍板绝对优先 + 空闲 3 屏生活同频与三选一记忆印证**”（`v0.16.0`，`2.14 MiB`）。 |
| ❌ **在手表按钮或提示词里写死固定场景** | 写死“饿了/喝水/11:30 点餐”按钮很快就会过时且显得机械；端侧与插件层彻底做到**零业务词硬编码**，具体想问什么、空闲屏挂什么快捷槽，全部由后端自学习系统动态决定。 |
| ❌ **在手机端写代码自动划掉 `ntfy` 通知栏** | 保留手机原生通知留痕，避免误清关键取餐码/取件码，同时让手机端 `akashic-android-shell` 保持**零代码耦合改动**。 |

---

## 三、端云四层协同架构

```mermaid
flowchart TB
    subgraph S1["1. 低功耗感知层"]
        M["小米健康云 → mi_health v0.2.0\n睡眠双轮稳态防抖 · 60 分钟两阶段延迟补震"]
        P["Android 手机 → phone-use@release\n亮灭屏实时感知（不污染时间线）· 媒体播放入时间线"]
    end

    subgraph S2["2. 自主学习与五道防骚扰闸门 (watch + wrist v0.7.0)"]
        B["watch 时间线与每日复盘 / Dream\n自主调用 wrist_notify / wrist_propose / wrist_slots_set，并维护 wrist-questions.json"]
        G["五道确定性通知闸门\n开关 → 深夜/免打扰 → 7天去重 → 亮屏避让/强凭证穿透 → 文案蒸馏"]
    end

    subgraph S3["3. 双通道极窄端云连接"]
        DOWN["下行震表通道 (:2238)\nWSL 内网 deny-all ntfy (WebSockets) → 原生通知弹窗"]
        UP["上行拍板与同频通道 (:2237)\nTailnet 窄桥（/pad·/decide 透传 + /world·/mind·/qa/answer 非阻塞合成）"]
    end

    subgraph S4["4. 锁屏手机后台执行与正负反馈闭环"]
        ACT["POST /decide (request_id 幂等 + 429 模型自动降级)\n→ 驱动锁屏手机后台 VirtualDisplay 静默执行（付款前强停）"]
        LOOP["三态反馈 wrist.feedback (approved / rejected / expired)\n写回 watch/timeline，强化喜欢、自动淘汰打扰"]
    end

    S1 --> B --> G
    G --> DOWN
    B --> UP
    UP --> ACT
    ACT --> LOOP --> B
```

---

## 四、四个核心工程难题与解法

1. **手机刚锁屏就插上充电器，怎么避免“亮屏检测”被充电事件覆盖误判？**
   - 实测发现端侧设备状态表是单槽位覆盖，`charging_on` / `network_changed` 会顶掉上一条 `screen_off`。因此 `wrist v0.7.0` 绕开单槽表，直接回溯 `recent_events(adapter="device")` 查找最新一条 `screen_unlock` / `screen_off`（超过 3 小时或查询超 `1.5s` 自动 Fail-Open 放行），彻底免疫状态覆盖。
2. **手机正亮屏拦下了一条提议，怎么避免被误判成“用户冷落拒绝”？**
   - 建立**防假负反馈铁律**：`wrist_propose` 只有在五道闸门全部放行且 `ntfy` 真实返回 `sent` 后，才会挂起拍板卡并写入 7 天去重表；被亮屏抑制时直接把原因返回给模型，不挂无效卡，绝不写入 `expired` 假负反馈。同理，`mi_health v0.2.0` 的 60 分钟久坐轻震也拆成两阶段提交——亮屏被拦时不锁死久坐状态，下轮锁屏后自动补震。
3. **手表屏幕小、蓝牙弱网抖动，怎么防误触、防连点双单、防泄露执行指令？**
   - **安全隔离**：`GET /pad` 强制 Bearer Token 鉴权、载荷硬限 `< 1 KiB` 且**绝不下发服务端真实执行目标 `action_goal`**；
   - **0ms 缓存与过期自清**：手表打开瞬间秒读 `@system.storage` 缓存，同时按本地时钟校验 `expires_ts`，已过期的提议绝不闪烁展示；
   - **严格幂等 + 429 自动降级**：`POST /decide` 在 `asyncio.Lock` 内按 `request_id` 幂等落盘，弱网超时同 ID 重试绝不拉起两次 `VirtualDisplay`；若默认模型偶发 429/503 限流，服务端后台协程自动平滑回退到 `wrist_config.json` 中的备用模型链完成执行。
4. **嵌入式手表端怎样做可重复的自动化图形验证？**
   - 锁定 `aiot-toolkit@1.1.4`、`component: false`、`debug: false` 构建签名 `.rpk`，并通过 `Vela_Miwear5`（432×514）无头模拟器脚本一键安装、点按并抓取高清 PNG 截图做视觉回归；真机侧载明确了 AstroBox 与小米运动健康的蓝牙连接隔离红线，防止反复切蓝牙掉配对。

---

## 五、仓库结构、快速构建与文档入口

```text
akashic-wrist/
├── watch-app/          # REDMI Watch 6 拍板优先 + 3 屏赛博共生体快应用 (v0.16.0)
│   ├── src/            # manifest.json (debug: false) 与零业务硬编码 index.ux
│   └── scripts/        # bake_assets.py 11 套立绘与 1:1 头像烘焙、emu_test_and_shot.js、ship_rpk.sh
├── scripts/            # 宿主边缘网关 (wrist_uds_bridge / world / mind / lyrics / brief) 与内网 ntfy 桥
├── tests/              # 92 条端云回归套件 (wrist_v070/)、Vela 3 屏回放脚本与网关异步回归测试 (test_wrist_gateway_async.py)
├── spikes/             # 小米健康云与硬件调试探针（敏感配置已 .gitignore 排除）
└── docs/               # 完整项目需求、架构决策账本 (0001～0006) 与设计规格 (01～09)
```

### 一键烘焙资产、签名打包并在无头模拟器截屏预览

```bash
cd watch-app
bash scripts/ship_rpk.sh
```

### 设计文档导航

| 主题 | 文档入口 |
|---|---|
| 全仓文档总索引 | [docs/INDEX.md](docs/INDEX.md) |
| 设计原则与长期需求条款 | [docs/projectneed.md](docs/projectneed.md) |
| 现行架构决策与完整实现规格 | [ADR-0005 通用拍板与自学习](docs/decisions/0005-minimal-decision-pad-and-autonomous-learning.md) · [ADR-0006 3 屏赛博共生体与问答印证](docs/decisions/0006-cyber-symbiote-four-screen-living-world.md) · [design/08 拍板闭环 Spec](docs/design/08-minimal-decision-pad-and-autonomous-learning-spec.md) · [design/09 赛博共生体 Spec](docs/design/09-cyber-symbiote-living-world-spec.md) |
| 硬件工具链、蓝牙红线与内网通知桥 | [design/05 硬件与验证基线](docs/design/05-hardware-toolchain-and-verification.md) · [design/07 内网 ntfy 通知桥](docs/design/07-intranet-ntfy-notification-bridge.md) |
| 当前待办与交接状态 | [docs/NOW.md](docs/NOW.md) |

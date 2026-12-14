# 04 · Akashic 服务端插件架构与持久化设计

> **演进说明**：本文中的 `wrist_sprite_set` 与写死外卖的 `hungry_order` 触发链已随 [0005](../decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 退役；现行权威服务端插件规格（中立 `wrist_notify` / `wrist_propose` / `wrist_slots_set` + 五道通知闸门 + `mi_health v0.2.0`）请以 [08 一屏通用拍板器与时间线自学习规格](08-minimal-decision-pad-and-autonomous-learning-spec.md) 为准。`mi_health` 公开契约与 `SG-2` 基线继续有效。

- 对应决策：[0004 网络与插件契约](../decisions/0004-network-topology-and-plugin-contracts.md)
- 关联条款：HLT-001、HLT-002、LNK-001～LNK-003、SEC-001～SEC-003
- 目标工作树：`/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）

## 1. 模块分工与公开契约调用链

所有跨插件协作严格通过已核实的 Akashic 公开 `ServiceKey` 进行，不直接访问其他插件内部表结构（`LNK-002`）：

```text
小米健康云 (hlth.io.mi.com)
   │ 10 分钟增量同步 (SG-2 已实测)
   ▼
[mi_health 插件] ──► 注册 USER_INFORMATION ("userinformation.providers.v1")
   │                 (带 observed_at / age_seconds / status)
   │ 边沿变化时 emit
   ▼
WATCH_EVENTS ("watch.events.v1")
   ├── source="mi_health.sleep"   (state=True，独立防覆盖)
   ├── source="mi_health.posture" (state=True，久坐/起身边沿)
   ├── source="mi_health.auth"    (state=False，按日 key 去重告警)
   └── source="wrist.action"      (key=action_id，来自手表快捷动作)
   │
   ▼
Akashic Watch 值班 & 主 Agent（上下文决策 + 外卖比价技能）
   ├── 调用 wrist 工具 sprite_set / reminder_push ──► 写 sprite_state.json
   └── 必要时经 message_push 送达主会话「啾啾」
   │
   ▼
[wrist 插件] ◄── 只读查询 USER_INFORMATION_READ ("userinformation.read.v1")
   │ 暴露独立窄 UDS/HTTP：GET /healthz、GET /sprite、POST /action
   ▼
REDMI Watch 6 快应用
```

### 已核实公开符号（源自 Akashic 源码）
- `WATCH_EVENTS = ServiceKey[WatchEvents]("watch.events.v1")`：`emit(source, *, title="", text="", url="", at=None, state=False, key="") -> str`
- `USER_INFORMATION = ServiceKey[InformationProviders]("userinformation.providers.v1")`
- `USER_INFORMATION_READ = ServiceKey[InformationRead]("userinformation.read.v1")`
- `message_push`：`PushInput(target_channel, target_chat_id, message, file, image)`

## 2. `wrist` 插件对外提供的 Agent 工具

为让主 Agent 和 Watch 后台任务能够自然驱动手表门面，而不暴露底层文件操作，`wrist` 插件向 Agent 注册两个窄工具：

1. **`wrist_sprite_set(mood, greet, mood_label="", face="", ttl_minutes=45)`**
   - 写入当前情境态与过期时间 `expires_at`；校验 `greet` 与 `mood_label` 长度和纯 ASCII/白名单颜文字，防止端侧溢字或乱码。
2. **`wrist_reminder_push(title, summary, reminder_id="", ttl_minutes=180)`**
   - 向手腕轻提醒队列写入一条高优提醒（自动截断/校验 `<= 36` 字），最多保留最新 3 条未读活跃提醒，并更新 `unread_count`。

## 3. “饿了”快捷键端到端触发链路（LNK-003）

1. 手表提交 `POST /action`（`action="hungry_order"`, `action_id=...`）。
2. `wrist` 核对 `action_id` 未处理且不在 120 秒业务冷却窗内后，通过 `PROGRAMMATIC`（`programmatic.v1`）**即时**拉起独立后台会话（`programmatic:wrist-<action_id>`）执行 `waimai-compare` 技能（不等待 Watch 10 分钟批处理周期），并同步向 `WATCH_EVENTS`（`source="wrist.action"`, `state=False`, `key=action_id`）写入审计日志（`WATCH.md` 约定只记 `log` 防止重复触发），再持久化记录该 `action_id`。
3. 严禁 `wrist` 直接向主聊天账本注入伪造的用户消息；一切在独立 `programmatic:` 后台会话内执行，结束后：
   - 向主会话「啾啾」汇报选品与已加购物车信息；
   - 调用 `wrist_reminder_push` 把结果压缩成一句短提醒推回手表（如“已加购 xx 套餐 13.8 元，去手机结算”）。

## 4. 持久化状态生命周期表

按写作规则，明确每个持久化对象的单一写入方、更新、失效、删除与恢复策略：

| 对象与路径（插件数据目录内） | 单一写入方 | 正常增加与原位更新 | 逻辑失效方式 | 物理删除条件与授权者 | 恢复证据 |
|---|---|---|---|---|---|
| `mi_health.sqlite3` | `mi_health` | 增量同步按时间戳主键 upsert 睡眠、心率与步数记录 | 通过 `observed_at` 与 `stale_after` 判定 `stale`，不改写历史采样值 | 当前不得自动删除历史健康记录；仅由用户手动清理插件数据目录 | 可由小米健康云重新拉取近期历史窗口重建 |
| `mi_health_cred.json` (`0600`) | 用户/初始化工具 | 人工更新凭据时原子覆盖 | 接口返回鉴权错误时在内存与状态标记 `auth_expired` | 当前不得自动删除；仅由用户手动撤销或替换 | 人工重新导入凭据 |
| `sprite_state.json` | `wrist` | `wrist_sprite_set` / `wrist_reminder_push` / `ack_reminders` 原子写入（写临时文件再 `rename`） | 情境态随 `expires_at` 自动逻辑失效并回退；提醒随 `ack` 标记已读或超 `ttl` 隐去 | 仅保留最新状态与最多 3 条活跃提醒，过期提醒在下次原子写入时自然淘汰；动作幂等表仅保留最近 200 条或 7 天内 `action_id` | 丢失后自动以默认陪伴态初始化，不影响核心历史 |
| `wrist_token` (`0600`) | 初始化脚本/用户 | 仅在用户主动轮换令牌时原子替换 | 轮换后旧令牌立即返回 `401` | 当前不得自动删除 | 轮换后同步更新手表构建配置并重装 `.rpk` |

## 5. 失败、并发与部署安全边界

- **原子写保护**：`sprite_state.json` 写入必须使用同目录临时文件 + `os.replace`，防止并发 `GET /sprite` 读到半截 JSON。
- **Watch 未就绪降级**：若调用 `WATCH_EVENTS.emit` 时 Watch 依赖暂不可用，`POST /action` 必须明确返回 `503`（且不将该 `action_id` 记为成功），允许手表端按规则重试。
- **正式容器红线（`SEC-003`）**：开发与验证阶段只使用独立隔离实例与临时 workspace；严禁直接对正式 `akashic-core` 容器执行重启/停止操作。

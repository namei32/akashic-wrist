# Akashic Wrist 开发与验证工作流

本文档规定从接手任务、核对边界、开发验证到提交交付的固定顺序。具体产品语义见 [projectneed.md](projectneed.md)，当前尚未完成的项目事项见 [NOW.md](NOW.md)。

```text
┌──────────────────────────┐
│ 1. 读 INDEX 与相关决策    │  先明确改什么、保什么、依据哪条条款
└────────────┬─────────────┘
             ▼
┌──────────────────────────┐
│ 2. 核对真实代码与线上基线 │  先查线上 plugin-src 与实测硬件基线
└────────────┬─────────────┘
             ▼
┌──────────────────────────┐
│ 3. 隔离修改 + 真机行为验收│  先模拟器/隔离插件，再 Watch 6+手机真机
└────────────┬─────────────┘
             ▼
┌──────────────────────────┐
│ 4. 更新 NOW / 决策并提交  │  中文提交说明，验证只写实测结果
└──────────────────────────┘
```

## 1. 动手前先对齐边界

1. 按 [INDEX.md](INDEX.md) 读完受影响的需求条款（`projectneed.md`）、有效决策（`decisions/`）与现行施工图（`design/08-minimal-decision-pad-and-autonomous-learning-spec.md` 等）。
2. 涉及持久状态、网络接口、跨插件契约或手表硬件交互时，在修改前明确四件事：
   - **改变什么**（目标插件、规则或端侧视图）
   - **保持什么**（受保护数据、已实测基线、手表与手机原生体验）
   - **依据哪条条款/决策**（引用条款 ID 与 `decisions/NNNN`）
   - **如何独立验证**（具体命令、接口请求或真机步骤）
3. 若发现目标实现需要改变已有 `accepted` 决策或放宽 `SEC-*` / `OBJ-*` / `LRN-*` / `NTF-*` 边界，先向维护者提出方案与代价，获准后再新建勘误决策，不以代码反改规格。

## 2. 仓库与插件基线分工

- **手腕主仓库**：`/home/namei/akashic-wrist`（开发工作树 `/Users/namei/idea/akashic-wrist`）—— 承载单一文档真源 `docs/`、Vela 拍板与赛博共生体快应用 `watch-app/`（`v0.19.2`）、宿主边缘网关与自动化 CI/侧载编排脚本 `scripts/`（含 `auto_ci_watch.sh` 与 `auto_sideload_watch.py`）、自动化回归与模拟器回放套件 `tests/`（含 `tests/wrist_v070/` 与 `tests/test_wrist_gateway_async.py`）及探针 `spikes/`；一期自定义 Lua 表盘工程已随 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 退役归档。
- **服务端插件真实演进基线（重要）**：正式实例当前热装运行 `/home/namei/.akashic/workspace/plugin-src/wrist`（`v0.7.0`，commit `13984c2`）与 `/home/namei/.akashic/workspace/plugin-src/mi_health`（`v0.2.0`，commit `5dc4298`），宿主用户态守护进程 `akashic-wrist-bridge.service` 直接运行本仓 `scripts/wrist_uds_bridge.py`。后续演进 `wrist` / `mi_health` 时，必须以线上 `plugin-src` 最新提交为唯一起点，**严禁**以历史旧工作树覆盖。
- **手机端 `akashic-android-shell`**：按 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 保持零代码改动，不自动清理手机通知栏，通过既有的 `phone-use` 规则与 UID 2000 后台 `VirtualDisplay` 协作。
- **提交规范**：遵循中文提交说明，标题格式为 `类型（范围）：具体动作`（如 `文档（规格）：确立一屏通用拍板器与时间线自学习架构`、`新增（watch-app）：瘦身为一屏通用拍板器 v0.5.0`）；正文按需交代实测验证操作与结果。

## 3. 端侧构建、内网双通道与真机联调铁律

执行 Vela 快应用开发或端云联调时，强制遵守以下已实测铁律（详见 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md) 与 [08 一屏通用拍板器与时间线自学习规格](design/08-minimal-decision-pad-and-autonomous-learning-spec.md)）：

1. **工具链锁定（`TST-003`）**：编译 `.rpk` 必须使用 `aiot-toolkit@1.1.4` 且 `manifest.json` 中 `debug: false`（`aiot-toolkit@2.0.5` 默认 `component: true` 会导致 Vela 5.0 渲染线程卡死无画面）。
2. **双通道内网访问**：
   - `:2237`（快应用 `/pad`、`/decide` 透传 + `/world`、`/mind`、`/qa/answer`、`/sentinel` 宿主边缘非阻塞网关）：手表经手机蓝牙 TUN 联网时，禁止使用 `*.ts.net` 域名（公网 DNS 返回 `NXDOMAIN`），统一使用 Tailnet IPv4（如 `http://100.98.48.39:2237`）+ `tailscale serve --tcp=2237`（`tailnet only`）。
   - `:2238`（原生通知唤醒）：WSL `ntfy`（`127.0.0.1:12238` + `runtime/ntfy.sock` `0600`）+ 手机 `ntfy` 客户端切至 **WebSockets** 模式 + 小米运动健康单 App 白名单（仅勾 `io.heckel.ntfy`）。
3. **侧载防前台热覆盖与蓝牙立即释放**：先通过 `scripts/auto_ci_watch.sh` 在本地 `Vela_Miwear5` 模拟器完成视觉与状态机验收，再经 `scripts/auto_sideload_watch.py`（自动执行跨 WSL2 局域网 mDNS `_adb-tls-connect._tcp.local` 端口寻址与 `--require-watch-idle-sec 35` 前台活跃拦截，严禁手表快应用在前台运行时热覆盖 `.rpk` 防 Vela 复位）一次性侧载；脚本在 `finally` 中自动停止 AstroBox、恢复 `com.mi.health` 并核验 `[ACL BR/EDR:Y]` 蓝牙回连（切忌高频反复抢占导致掉配对 Bond）。
4. **凭据与安全红线（`SEC-002` / `SEC-003`）**：任何包含 `wrist_token`、`local_secret.js`、签名证书、`ntfy_config.json` 或 `mi_health_cred.json` 的文件不得离开 `.gitignore` 覆盖范围或 `0600` 私有目录；严禁对正式容器 `akashic-core` 执行重启或停止。

## 4. 验证与文档回填

- 按 `TST-001`～`TST-003` 执行最小可证伪验证：
  - 纯文档变更：校验所有内部 Markdown 相对链接无断链，核对术语、持久化生命周期表与条款 ID 一致。
  - 前端视觉/拍板器变更：先在浏览器或 `Vela_Miwear5` 模拟器确认无裁切、无业务硬编码、过期提议自动收起，再一次性推真机核对。
  - 协议与端云联调：按 [08 规格 · 端到端验收矩阵](design/08-minimal-decision-pad-and-autonomous-learning-spec.md#8-端到端验收矩阵tst-001) 验证手机亮屏避让、锁屏震表、强凭证穿透、拍板确认唤醒锁屏手机后台 `VirtualDisplay` 执行、`wrist.feedback` 写回时间线、手机通知栏不自动清理与 60 分钟久坐补震。
- 实测结论回填：
  - 拿到新实测数据或完成阶段切换后，及时回填对应 `design/` 文档与 [0005](decisions/0005-minimal-decision-pad-and-autonomous-learning.md) 状态；
  - 已完成的项目级事项立即从 [NOW.md](NOW.md) 删除，不保留流水账。

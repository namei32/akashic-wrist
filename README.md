# akashic-wrist

Akashic Agent 穿戴端侧工程仓库（面向 REDMI Watch 6 / Xiaomi Vela OS），与服务端扩展仓库 `namei32/akashic-plugins`（插件 `mi_health`、`wrist`）配套。

## 目录结构

- `docs/`：端云架构、状态 owner、通信协议与分阶段验收规范
- `spikes/`：开发期一次性硬件与外部接口探针（敏感输出与本地凭据由 `.gitignore` 排除）
- `watch-app/`：Xiaomi Vela 快应用（`.ux` / JS）源码，构建产物为 `.rpk`

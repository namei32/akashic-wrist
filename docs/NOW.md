# NOW

这份文件只保存 Akashic Wrist 当前仍未完成的工作。事项完成后删除，不保留“已完成”记录。

## P1 · 手机端接入内网 `ntfy` 并完成真机震表验收（`design/07` 阶段 D）

- 服务端 WSL 内网 `ntfy`、Tailnet `:2238` 暴露、`runtime/ntfy.sock` 桥接与 `wrist@local v0.4.0` 就绪后，待手机侧完成最后两步：
  1. 手机安装开源 `ntfy` Android 客户端，接入 Tailnet `http://100.98.48.39:2238` 订阅私有 topic；
  2. 在「小米运动健康 → 通知设置」开启通知使用权且仅白名单勾选 `ntfy`，实测真机 1 秒震表弹窗；顺手将「啾啾手表」拖至「应用顺序管理」第一位。

## P2 · 服务端插件并入 `namei32/akashic-plugins` 发版

- 当前 `wrist@local`（`v0.4.0`）与 `mi_health@local`（`v0.1.2`）运行在本地热装态，源码位于 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）。
- 待联动实际佩戴稳定两三天后，按授权将两款插件提 PR 合入 `namei32/akashic-plugins` 并发布为 `@release` 正式包。

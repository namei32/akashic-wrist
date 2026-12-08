# 当前活跃工作（NOW）

本文件只记录当前尚未完成或受阻的事项；一项工作完成并验收后立即删除，不保留“已完成”流水账。

## 1. `SG-2`：小米健康云体征延迟与分桶粒度实测（阻塞 `mi_health` 阈值定稿）

- **目标**：导入国行小米账号只读凭据，在日常佩戴下运行 `spikes/mi_health_probe.py`，实测 REDMI Watch 6 同步至 `hlth.io.mi.com` 的真实延迟、心率/步数时间桶粒度及睡眠报告产出时机。
- **验收边界**：
  - 拿到连续观测样本（至少覆盖一次静坐→起身、一次步数增长与一次睡眠记录查询），明确 `stale_after` 分钟数与久坐判定窗口。
  - 将实测数据回填至 [05 硬件与验证](design/05-hardware-toolchain-and-verification.md) 与 [0004 网络与插件契约](decisions/0004-network-topology-and-plugin-contracts.md)，并将 `0004` 中待验证项转正。
- **接手限制**：需要用户提供或协助提取本机小米健康账号只读凭据（本地 `0600` 存放，严禁入库）。

## 2. `SG-3`：Vela 真机预烘焙玻璃视觉与门面入口实测（阻塞 `watch-app` 正式开写）

- **目标**：依据 [01 视觉与切图规范](design/01-visual-and-asset-spec.md)，把定稿的优香风 `432×514` 玻璃破框主屏导出为预烘焙切图 + Vela `.ux` 最小页面，打包 `.rpk` 装上 REDMI Watch 6 真机验收。
- **验收边界**：
  - 确认预烘焙半透明毛玻璃卡 + 纯白细边在真机 AMOLED 屏上的通透度、字体渲染（含颜文字无缺字）与破框叠层无裁切异常。
  - 确认从手表原生入口（表盘自定义跳转组件或快捷列表）进入快应用的真实耗时与返回体验，决定第一阶段门面表盘打包方式。


## 3. `wrist` 与 `mi_health` 服务端插件 MVP 实现（待 `SG-2` 后启动）

- **目标**：在 `/home/namei/akashic-worktrees/wrist-plugins`（分支 `codex/wrist-plugins`）按 [03 端云协议](design/03-watch-server-protocol.md) 与 [04 Akashic 插件联动](design/04-akashic-plugin-integration.md) 实现双插件、本地 UDS 窄监听入口及“饿了”快捷触发闭环。
- **验收边界**：隔离实例下通过 `GET /healthz`、`GET /sprite`（含到期回退与 `< 2 KiB` 载荷检查）、`POST /action`（含幂等去重与 401 鉴权拦截），并真机联调触发一次外卖比价（只加购物车）。

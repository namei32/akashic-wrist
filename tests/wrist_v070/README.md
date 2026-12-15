# Akashic Wrist v0.7.0 端云功能测试集与自动化回归套件

本目录包含面向 `wrist@local v0.7.0`（`/home/namei/.akashic/workspace/plugin-src/wrist/`）的结构化 JSONL 测试集与数据驱动自动化测试脚本。所有用例均在隔离临时目录中针对真实插件源码运行，**零修改线上数据目录、零重启 `akashic-core`、零包含真实密钥**。

## 数据集清单（共 89 条结构化用例 + UDS/权限基础校验）

| 数据集文件 | 用例数 | 覆盖范围 |
| --- | ---: | --- |
| `datasets/01_copy_distillation.jsonl` | 15 | 强凭证 `【取餐/取件】` 括号置顶码保真、客套语叠加剥离、品牌前缀去重、12/16/36 字截断边界与空白折叠 |
| `datasets/02_notification_gates.jsonl` | 22 | 五道确定性闸门全链路：`notify=false`、ntfy 禁用/残缺配置、深夜硬静音 `23:00–08:30 CST`（含 UTC 时区换算）、组会静音类别矩阵、DND、7 天 `reminder_id` 去重与失败不烧 ID、手机亮屏避让 + 3h 窗 + 强凭证穿透 + Provider 回退/超时 fail-open、`WRIST_CONTROL.nudge_posture` 贪睡与 2h 档位去重 |
| `datasets/03_pad_and_tools.jsonl` | 18 | 5 个工具全覆盖（`wrist_notify`、`wrist_reminder_push`、`wrist_express`、`wrist_propose`、`wrist_slots_set`）、提议被闸门拦截绝不挂卡铁律、`/pad` `< 1 KiB` 载荷压测与 `action_goal` 零泄露、`/sprite` v1 过渡投影优先级、旧 `sprite_state.json` 只读迁移 |
| `datasets/04_decide_idempotency_and_feedback.jsonl` | 18 | `/healthz` 无鉴权、Bearer 401 鉴权矩阵、`/decide` 畸形载荷 400、提议批准/拒绝、`request_id` 严格幂等重放、快捷槽 60s 冷却与满窗重触发、后台派发异常隔离、`sweep_expired_proposal` 仅对 `notified=True` 写回超时、重启持久化恢复、真实 `apply()` 的 `programmatic` 派发契约与 429/503 重试判定 |
| `datasets/05_schema_validation_negatives.jsonl` | 16 | 5 个工具的 Pydantic `strict=True, extra="forbid"` 负例（未知字段、类型强转拒绝、非法枚举、越界长度与超 2 槽位） |

## 运行方式

### 1. 一键运行（自动探测 Akashic Python 依赖环境，支持 JSON 报告与按集过滤）

```bash
python3 tests/wrist_v070/run_suite.py
python3 tests/wrist_v070/run_suite.py --dataset 02_notification_gates
python3 tests/wrist_v070/run_suite.py --json-report /tmp/wrist_v070_report.json
```

### 2. 直接使用 `pytest` 或 `unittest` 运行

```bash
PYTHONPATH=/home/namei/.akashic/workspace/plugin-src:/var/lib/akashic-native-release/runtime-sources/d61604fa00ef28fb902baaf46d4963a9826405be \
  pytest -v tests/wrist_v070/test_wrist_v070_suite.py

PYTHONPATH=/home/namei/.akashic/workspace/plugin-src:/var/lib/akashic-native-release/runtime-sources/d61604fa00ef28fb902baaf46d4963a9826405be \
  /var/lib/akashic-native-release/bridge-venvs/d61604fa00ef28fb902baaf46d4963a9826405be/bin/python \
  -m unittest -v tests/wrist_v070/test_wrist_v070_suite.py
```

### 环境变量覆写（可选）

- `WRIST_PLUGIN_PARENT`: 指向包含 `wrist/` 目录的父路径（默认 `/home/namei/.akashic/workspace/plugin-src`）
- `AKASHIC_RUNTIME_ROOT`: 指向包含 `agent/` 与 `plugins/` 的 Akashic 源码根目录（默认自动探测 `/var/lib/akashic-native-release/runtime-sources/*` 或 `/home/namei/akashic`）

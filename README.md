# sftGenerator

面向小模型（~50M）的多提供商、无气泡 SFT 纯聊天数据蒸馏框架。

核心目标：绕开 9B 教师模型的 RLHF “助手说教”反射，生成**有情绪价值、会聊天、会抬杠、诚实说不知道/不会、且不编造对话外个人事件**的高多样性多轮对话数据。

## 架构与目录

- **`engine/` — 生产级无气泡多提供商调度引擎**（零外部依赖，纯 Python 3.12 标准库）
  - `endpoint.py`：`EndpointState` — AIMD 自适应并发（`429`/超时减半、连续成功递增）、`Retry-After` 指数退避 + jitter、全局冷却窗、三态熔断器（`closed → open → half_open`）、EWMA 延迟与 `tok/s` 遥测。
  - `scheduler.py`：`MultiTokenScheduler` — 支持多 key（逗号分隔环境变量 `SF_API_KEYS` / `SN_API_KEYS`）与多提供商加权最小在途负载均衡、角色路由（默认全端点 `["A", "B"]` 随机均衡）、零阻塞 failover。
  - `pipeline.py`：`AsyncDistillPipeline` — 事件驱动 `PriorityQueue` + `ThreadPoolExecutor` 流水线（消灭 wave 气泡、单家限流/变慢绝不阻塞其他对话）、增量 `fsync` 落盘与 `seed_id` 断点续跑、优雅停机。
  - 内置 **v5 零幻觉对话规则**：
    - A 侧（用户）：完全自由编日常、吐槽、讲故事、扔难题。
    - B 侧（模型）：无实体纯线上聊天搭子——有情绪温度、会站队吐槽、会抬杠追问，**严禁编造对话外的线下经历/饭点/老板/宠物/计划**，并挂有 B 单侧 `has_fake_life_hallucination` 正则拦截重抽。
    - 概率三档长度（`short 30% / medium 45% / fuller 25%`）、第 2 轮淡出 `anchor`、滑窗 4-gram echo 拦截、带冷却 `loop_pivot` watchdog、跨语种乱跳词过滤、孤立开头冒号清洗。
  - `config.example.json`：示例多提供商配置（**仅存环境变量名，绝不落盘明文 key**）。
  - `run_prod.py`：生产 CLI 入口（支持 `--mock` 零成本演练）。
  - `test_engine.py`：故障注入自动化单测（AIMD、熔断、failover、慢节点隔离、断点续跑、v4/v5 护栏）。
- **零例句组合池（防万级塌缩）**
  - `teacher_chat_pool_v1.json`：B 侧 35 意图（5 桶×6 + 5 公共）× 18 状态 × 10 节奏 × 10 口吻 = **63,000 核心组合**（含可选维 **18,522,000 总组合**）。
  - `user_chat_pool_v1.json`：A 侧对称组合池（`chat 35% / banter_discuss 25% / vent 20% / ask_or_task 20%`）。
- **实验与对比工具**
  - `provider.py`：带退避/jitter/冷却窗/多 `thinking_mode` 的 OpenAI-compatible 单端点客户端 + `clean_script_reply`。
  - `prompts.py`（`S0`–`S8`）、`metrics.py`、`run_exp.py`、`stress_test.py`、`symmetric_demo.py`、`v4_long_test.py`、`v5_grounded_test.py`、`test_set.jsonl`。
- **`runs/`**：`round1`–`round12` 全部对照报告（含 Qwen3-8B / GLM-4-9B-0414 / Qwen3.5-9B / SenseNova 6.8 Flash Lite 实测）。

## 快速开始

### 1. 运行故障注入单测 & mock 演练（零 API 消耗）
```bash
python3 engine/test_engine.py
python3 engine/run_prod.py --mock --limit 10 --rounds 9 --out /tmp/mock_out.jsonl
```

### 2. 真实多提供商混跑
```bash
export SF_API_KEYS="key1,key2"   # 或单 key 用 SF_API_KEY
export SN_API_KEY="sensenova_key"
python3 -u engine/run_prod.py \
  --config engine/config.example.json \
  --seeds test_set.jsonl \
  --out output/chat_prod.jsonl
```

### 3. 各端点关思考参数备忘
- 硅基流动（Qwen3 / Qwen3.5 / GLM-4-9B-0414）：`thinking_mode: "enable_thinking"`（`enable_thinking: false`）
- SenseNova 6.8 Flash Lite：`thinking_mode: "reasoning_effort"`（`reasoning_effort: "none"`）

## 实测里程碑（摘录）
| 轮次 | 内容 | 关键指标 |
|---|---|---|
| `round1`–`round3` | S0 助手 → S6 零例句微信续写（Qwen3-8B） | 中位 153→16 字、助手味 15%→0%、`Distinct-4 = 0.988` |
| `round7` | `S8_scaled_combo`（Qwen3.5-9B） | 中位 27 字、助手味 0%、`Distinct-4 = 0.998`、双向 4 轮 `echo_retries=0` |
| `round8` | `S8_scaled_combo`（GLM-4-9B-0414） | 中位 11 字、助手味 0%、`Distinct-4 = 0.996`、首3字不重 100% |
| `round9` | v4 抗车轱辘 9 轮（Qwen3-8B × GLM-4-9B） | 9 轮中位 ~438 tok（密度较 20 轮版翻倍）、echo/glitch 失败 0/54 |
| `round10` | SenseNova 6.8 Flash Lite | 中位 24 字、助手味 0%、`Distinct-4 = 0.998`、单路 ~32 tok/s（低并发稳） |
| `round11` | 三端点无气泡混跑（8 条 × 6 轮） | 28.2s 完成 8/8、`82.9 tok/s` 聚合有效吞吐、AIMD/退避零阻塞 |
| `round12` | v5 零幻觉 B 侧 × 自由 A 侧 | 假生活拦截 0 次、最终残余 `0/18`、助手味 `0/18` |

## 安全说明
- 仓库不含任何 API key、全量种子数据或生产台账；所有密钥仅通过环境变量注入。

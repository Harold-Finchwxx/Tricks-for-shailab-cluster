# Codex CLI 接入智谱 GLM Coding Plan

官方文档（会更新）：

- 快速开始：<https://docs.bigmodel.cn/cn/coding-plan/quick-start>
- Codex：<https://docs.bigmodel.cn/cn/coding-plan/tool/codex>
- 切换模型：<https://docs.bigmodel.cn/cn/coding-plan/latest-model>

## 现在怎么接（2026-09）

GLM Coding Plan **已经原生支持 Codex 用的 Responses API**。`base_url` 指向
`https://open.bigmodel.cn/api/v1`，`wire_api = "responses"`。

```text
Codex CLI  --Responses API-->  https://open.bigmodel.cn/api/v1
                                 Authorization: Bearer $ZHIPU_CODING_API_KEY
```

当前套餐直接可选模型：

| slug | 说明 | 上下文 |
|------|------|--------|
| `glm-5.4` | 最新旗舰（多模态），Max & Pro & Lite 全量可用 | 1M（官方建议客户端窗口 512K） |
| `glm-5.3` | 旗舰 | 1M |
| `glm-5.3-flash` | 多模态快模型，额度约为 5.3 的 3 倍 | 1M |

历史 ID：`glm-5.2` / `glm-5.1` → `glm-5.3`；`glm-5-turbo` / `glm-4.7` → `glm-5.3-flash`。

**不要**跑 `npx @z_ai/coding-helper`。官方助手会改写默认 `~/.codex/config.toml`，
把 GPT 订阅入口和 DeepSeek catalog 盖掉。本集群已把等价配置拆到 profile。

Coding Plan 的 Key **必须**在「个人编程套餐 / 团队编程套餐」里新建，
与 BigModel 按量 `ZHIPUAI_API_KEY` **不通用**。配错 Key 或配错 Base URL
会扣账号余额或报 1113。

| 协议 | Base URL | 用途 |
|------|----------|------|
| OpenAI Responses | `https://open.bigmodel.cn/api/v1` | `codex --profile glm-coding`（推荐） |
| OpenAI Chat Completions | `https://open.bigmodel.cn/api/coding/paas/v4` | `codex-cn` 混选时的 8791 桥 |
| Anthropic Messages | `https://open.bigmodel.cn/api/anthropic` | Claude Code，不是 Codex |

---

## 一、拿套餐 Key

1. 打开 [智谱开放平台](https://open.bigmodel.cn/) 登录。
2. 个人版：个人编程套餐 → 套餐概览 → 新建 API Key。  
   团队版：团队编程套餐 → 我的套餐 → 获取 API Key。
3. 写入 `~/.domestic_models_env`（不要写进 toml）：

```bash
cp ~/.domestic_models_env.example ~/.domestic_models_env
# 编辑：
export ZHIPU_CODING_API_KEY="..."
source ~/.bashrc
```

---

## 二、本机已落地的 Codex 配置

### 共享 provider（`~/.codex/config.toml`）

```toml
[model_providers.glm_coding]
name = "GLM Coding Plan"
base_url = "https://open.bigmodel.cn/api/v1"
env_key = "ZHIPU_CODING_API_KEY"
wire_api = "responses"
```

官方示例用 `experimental_bearer_token` 和 `model_providers.ZAI`。
本机用 `env_key`，避免 Key 进仓库/配置备份。

**不要**把 `model_catalog_json = "~/.codex/glm-coding-models.json"` 写进默认
`config.toml`，否则 `/model` 里 GPT / DeepSeek catalog 会被藏掉。

### Profile

| 命令 | 文件 | 说明 |
|------|------|------|
| `codex --profile glm-coding` | `glm-coding.config.toml` | 默认 `glm-5.3`，原生 Responses |
| `codex --profile glm-5.3` | `glm-5.3.config.toml` | 旗舰 |
| `codex --profile glm-5.3-flash` | `glm-5.3-flash.config.toml` | Flash |
| `codex --profile glm-flash` | `glm-flash.config.toml` | 旧名字，现指向 Flash |

`codex-cn`（`--profile domestic`）的 `/model` 里也能选 `glm-5.4` / `glm-5.3` / `glm-5.3-flash`，
那条路径走 8786 → 8791 Chat Completions 桥。要官方原生链路，用上表 profile。

shell 包装会 `domestic_proxy_on`（Authentik），**不要**再开 CloseAI。

---

## 三、日常使用

```bash
codex --profile glm-coding              # glm-5.3
codex --profile glm-5.3-flash

# 非交互
codex --profile glm-coding exec "只回复：pong"
```

启动横幅应类似 `model: glm-5.3`。换 profile 后 **新开会话**。

或：`codex-cn`，TUI 里 `/model` 选 GLM-5.3。

---

## 四、验证

```bash
python3 -c 'import os; k=os.environ.get("ZHIPU_CODING_API_KEY",""); print("set" if k and "your-" not in k else "missing")'

codex --profile glm-coding exec "只回复：pong"
```

---

## 五、常见问题

| 现象 | 处理 |
|------|------|
| 官方 helper 改坏了 GPT `codex` | 不要跑 `npx @z_ai/coding-helper`；从备份恢复默认 config |
| `1113` / 扣账号余额 | 用了按量 Key 或配了 `open.bigmodel.cn/api/paas/v4`；改用套餐 Key + 上表 endpoint |
| `ETIMEDOUT` | Authentik 未开；用 `codex --profile glm-coding`（包装会 `proxy_on`） |
| `401` | Key 错误或未 source；检查 `~/.domestic_models_env` |

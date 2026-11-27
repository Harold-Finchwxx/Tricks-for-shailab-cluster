# Codex CLI 接入 DeepSeek 官方 API

官方文档（会更新）：<https://api-docs.deepseek.com/zh-cn/quick_start/agent_integrations/codex/>  
英文：<https://api-docs.deepseek.com/quick_start/agent_integrations/codex/>

## 现在怎么接（2026-09 起）

DeepSeek **已经原生支持 Codex 用的 Responses API**。`base_url` 直接指向
`https://api.deepseek.com/`，`wire_api = "responses"` 即可。

```text
Codex CLI  --Responses API-->  https://api.deepseek.com
                                 Authorization: Bearer $DEEPSEEK_API_KEY
```

**不要**在本机再对 `deepseek-flash` / `deepseek-v4-flash` 走 8787 Chat Completions 桥，
除非原生 Responses 对该模型返回 400。官方当前默认模型 ID 是 `deepseek-flash`（V4.1-Flash）。
`deepseek-v4-flash` 仍是别名；`deepseek-v4-pro` 已停更，请求按 V4.1-Flash 承接。

官方一键脚本会改写默认的 `~/.codex/config.toml`，把 GPT 订阅入口盖掉。
本集群 **不要跑** `bash <(curl .../codex-deepseek-setup-en.sh)`。
等价配置已经拆到 profile 文件里，默认 `codex` 仍走 GPT / CloseAI。

官方 catalog 已写入 `~/.codex/models.json`（含 flash / pro）。
`supports_search_tool` 在本机改为 `false`，避免 Codex 把 MCP 工具藏起来。

---

## 集群出站

计算节点通常不能直连 `api.deepseek.com`。`codex --profile deepseek*` 的 shell
包装会 `domestic_proxy_on`（Authentik / `PROXY_URL`），**不要**再开 CloseAI。

```bash
# 网络通、仅缺 Key 时一般为 401
proxy_on
python3 -c "import urllib.request; print(urllib.request.urlopen('https://api.deepseek.com/', timeout=30).status)"
```

---

## 一、API Key

```bash
# 推荐（仅 DeepSeek）
cp ~/.deepseek_env.example ~/.deepseek_env   # 若还没有
# 编辑：export DEEPSEEK_API_KEY="sk-..."

# 或多模型统一文件
cp ~/.domestic_models_env.example ~/.domestic_models_env
```

`~/.bashrc` 会自动 source 这两个文件。Key **不要**写进 `config.toml`
（官方示例用 `experimental_bearer_token`；本机用 `env_key = "DEEPSEEK_API_KEY"`）。

---

## 二、本机已落地的 Codex 配置

### 共享 provider（`~/.codex/config.toml`）

```toml
[model_providers.deepseek]
name = "DeepSeek"
base_url = "https://api.deepseek.com/"
env_key = "DEEPSEEK_API_KEY"
wire_api = "responses"
```

**不要**把 `model_catalog_json = "~/.codex/models.json"` 写进默认 `config.toml`，
否则 `/model` 里 GPT 订阅模型会被藏掉。catalog 只放在 DeepSeek profile 里。

### Profile（Codex 会叠加 `$CODEX_HOME/<name>.config.toml`）

| 命令 | 文件 | 说明 |
|------|------|------|
| `codex --profile deepseek` | `deepseek.config.toml` | 官方默认：`deepseek-flash`（V4.1） |
| `codex --profile deepseek-flash` | `deepseek-flash.config.toml` | V4.1 Flash |
| `codex --profile deepseek-v4-flash` | `deepseek-v4-flash.config.toml` | 旧 slug，现为 V4.1 别名 |
| `codex --profile deepseek-v4-pro` | `deepseek-v4-pro.config.toml` | pro，现已走原生 Responses |
| `codex --profile deepseek_bridge` | `deepseek_bridge.config.toml` | 仅回退：本地 8787 翻译器 |

`codex-cn`（`--profile domestic`）是多模型网关（8786），DeepSeek 在那里仍可能
经 8787 桥。要官方原生链路，用上表 DeepSeek profile，不要用 `codex-cn`。

---

## 三、日常使用

```bash
codex --profile deepseek              # = deepseek-flash（V4.1）
codex --profile deepseek-flash
codex --profile deepseek-v4-flash     # 旧 slug

# 非交互
codex --profile deepseek exec "用一句话介绍你自己"
```

启动横幅应类似 `model: deepseek-flash`。换 profile 后 **新开会话**。

TUI 里 `/model` 可在 catalog 的 `deepseek-flash` / `deepseek-v4-flash` / `deepseek-v4-pro` 之间切换。

---

## 四、验证

```bash
# Key 已加载
python3 -c 'import os; k=os.environ.get("DEEPSEEK_API_KEY",""); print("set" if k.startswith("sk-") else "missing")'

codex --profile deepseek exec "只回复：pong"
```

---

## 五、常见问题

| 现象 | 处理 |
|------|------|
| 官方一键脚本改坏了 GPT `codex` | 从 `~/.codex/backup-deepseek/` 恢复，或把 `model` / `model_provider` / `model_catalog_json` 从默认 config 挪回 DeepSeek profile |
| `ETIMEDOUT` | Authentik 未开；用 `codex --profile deepseek`（包装会 `proxy_on`） |
| `401` | Key 错误或未 source；检查 `~/.deepseek_env` |
| MCP 工具消失 | catalog 里该模型 `supports_search_tool` 必须为 `false` |
| 会话列表空了 | Codex 按登录方式分组；GPT 订阅会话和 API Key 会话是两套，换回 GPT 配置会再看到旧会话 |
| pro 返回 400 / 不支持 Responses | `codex --profile deepseek_bridge`（会拉 8787） |

---

## 相关文档

- [codex_domestic_models_setup.md](codex_domestic_models_setup.md) — `codex-cn` 多模型（Qwen / GLM / Kimi + 网关）
- [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md) — CloseAI、中文输入
- 官方：[Integrate with Codex](https://api-docs.deepseek.com/quick_start/agent_integrations/codex/)

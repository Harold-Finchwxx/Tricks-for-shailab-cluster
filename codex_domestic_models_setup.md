# Codex CLI 接入国产模型（DeepSeek / Qwen / GLM Coding Plan / Kimi）

在 T 集群上，Codex 与国产模型都使用统一代理 `http://proxy.pjlab.org.cn:23128`（`proxy_on` / `PROXY_URL`）。

- **只用 DeepSeek**：走官方原生 Responses（见 [codex_deepseek_setup.md](codex_deepseek_setup.md)），`codex --profile deepseek`。
- **只用 GLM Coding Plan**：走官方原生 Responses（见 [codex_glm_coding_setup.md](codex_glm_coding_setup.md)），`codex --profile glm-coding`。
- **`codex-cn` 多模型**：Authentik 出站 + 本地 8786 网关，按 `/model` 把 Qwen / GLM Coding Plan / Kimi（以及仍走桥的 DeepSeek）转到各 878x 翻译器。

## 架构

```text
codex-cn  →  127.0.0.1:8786 (统一网关)  →  按 model 路由  →  127.0.0.1:878x 桥接  →  官方 Chat Completions API
     ↑              ↑                              ↑
 Codex CLI    domestic_models_gateway         deepseek-responses-proxy
                                                    ↑
                                              PROXY_URL (Authentik)
```

在 TUI 内输入 **`/model`** 即可在同一会话中切换 DeepSeek / Qwen / GLM / Kimi，无需多个启动命令。

| Provider | 本地端口 | 上游 API | 环境变量 | 模型 slug 示例 |
|----------|----------|----------|----------|----------------|
| DeepSeek | 8787 | `https://api.deepseek.com` | `DEEPSEEK_API_KEY` | `deepseek-flash`（V4.1；`deepseek-v4-flash` 仍是别名） |
| Qwen | 8788 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `DASHSCOPE_API_KEY` | `qwen3-coder-plus`, `qwen3-coder-next`, `qwen3-coder-flash` |
| GLM BigModel | 8789 | `https://open.bigmodel.cn/api/paas/v4` | `ZHIPUAI_API_KEY` | 按量 API；套餐请用下一行 |
| GLM Coding Plan | 8791 | `https://open.bigmodel.cn/api/coding/paas/v4` | `ZHIPU_CODING_API_KEY` | `glm-5.4`, `glm-5.3`, `glm-5.3-flash` |
| Kimi | 8790 | `https://api.moonshot.cn/v1` | `MOONSHOT_API_KEY` | `kimi-k3`, `kimi-k2.7-code` |

统一网关端口：**8786**（`domestic_models_gateway.py`）。模型路由表：`tricks-for-cluster/domestic_model_routes.conf`。

配置文件：`tricks-for-cluster/domestic_models.conf`（增删 provider 改此文件）。

---

## 一、安装桥接工具（一次性）

```bash
proxy_on
git clone --depth 1 https://github.com/holo-q/deepseek-responses-proxy.git /tmp/deepseek-responses-proxy
pip3 install --user --ignore-requires-python /tmp/deepseek-responses-proxy
```

---

## 二、配置 API Key

```bash
cp ~/.domestic_models_env.example ~/.domestic_models_env
# 编辑 ~/.domestic_models_env，填入你要用的平台 Key（不必全填）
source ~/.bashrc
```

| 平台 | 控制台 | 环境变量 |
|------|--------|----------|
| DeepSeek | https://platform.deepseek.com/ | `DEEPSEEK_API_KEY` |
| Qwen 百炼 | https://bailian.console.aliyun.com/ | `DASHSCOPE_API_KEY` |
| 智谱 GLM 按量 | https://open.bigmodel.cn/ | `ZHIPUAI_API_KEY` |
| **GLM Coding Plan** | 个人/团队编程套餐里新建 Key | `ZHIPU_CODING_API_KEY` |
| Kimi | https://platform.moonshot.cn/ | `MOONSHOT_API_KEY` |

旧文件 `~/.deepseek_env` 仍兼容；建议迁移到 `~/.domestic_models_env`。

---

## 三、启动桥接

```bash
# 启动所有已配置 Key 的 provider + 统一网关 (8786)
bash ~/tricks-for-cluster/start_domestic_proxies.sh

# 或只启动某一个（不启动网关，适合旧版单 provider profile）
bash ~/tricks-for-cluster/start_domestic_proxies.sh qwen

# 单独重启网关（需各 provider 桥接已在运行）
bash ~/tricks-for-cluster/start_domestic_gateway.sh
```

日志：`~/.codex/proxy-logs/<provider>.log`、`domestic-gateway.log`

---

## 四、使用 Codex

| 命令 | 说明 |
|------|------|
| `codex` | GPT-5.5（统一代理） |
| **`codex-cn`** | 国产模型统一入口；启动后在 TUI 输入 **`/model`** 切换模型 |

`codex-cn` 等价于 `codex --profile domestic`，默认模型为 `deepseek-flash`（DeepSeek-V4.1-Flash）。
可选模型见 `~/.codex/domestic-models-catalog.json`。

若只要官方 DeepSeek、不要 8786 网关，请用 `codex --profile deepseek`，不要用 `codex-cn`。

运行 `codex-cn` 时会自动：`proxy_on` 出站 + 启动全部已配置 Key 的桥接 + 统一网关。

### 中文 prompt（Cursor SSH 终端打不出字时）

Cursor 集成终端经 SSH 使用中文 IME 常失效（与模型无关）。推荐：

- **Windows 用微软拼音（或 Rime），不要用搜狗/百度**（已验证：聊天框正常时，只换输入法即可在远端终端打中文）
- 交互 TUI 内 **粘贴** 中文（`Ctrl+Shift+V`）
- 非交互：

```bash
# 非交互，直接发中文（等同 codex-cn + exec）
codex-cn-ask "你的中文问题"
codex-cn-ask -f prompt.txt
```

完整说明见 [openai_claude_proxy_notes.md — SSH / Cursor 终端无法输入中文](openai_claude_proxy_notes.md#ssh--cursor-终端无法输入中文ime)。

Codex **回复**默认简体中文（`~/.codex/AGENTS.md`），见同文档「Codex 默认中文回复」一节。

---

## 五、Coding Plan / 订阅 vs API

| 类型 | 说明 | Codex 接入方式 |
|------|------|----------------|
| **按量 API** | 各平台控制台创建 API Key | 填入 `~/.domestic_models_env`，按本文配置即可 |
| **GLM Coding Plan** | 智谱编程套餐，专用 Key + 专用 endpoint | 见 [codex_glm_coding_setup.md](codex_glm_coding_setup.md)。`codex --profile glm-coding` 走原生 Responses；`codex-cn` 混选走 8791 |
| **其他 Coding Plan** | 如 Kimi Code 月付 | 若提供 **OpenAI 兼容 API Key + base_url**，填 env 并改 `domestic_models.conf`；若仅 `ANTHROPIC_BASE_URL`，请用 **Claude Code** |
| **聚合网关** | OpenRouter、AIHubMix 等一家 Key 多模型 | 在 `domestic_models.conf` 增加一行，指向上游 `base_url`，`env_key` 填网关 Key |

---

## 六、给 `codex-cn` 增加 API / 模型

分两种：**已有平台再加一个模型 ID**，或 **接入一个全新平台**。

### A. 已有平台（DeepSeek / Qwen / GLM / Kimi）只加模型

1. 把 API Key 放进 `~/.domestic_models_env`（或 DeepSeek 用 `~/.deepseek_env`）。
2. `~/.codex/domestic-models-catalog.json` 增加一条，至少包含：
   `slug`、`display_name`、`context_window`、`supported_in_api: true`。
3. `tricks-for-cluster/domestic_model_routes.conf` 增加：`模型slug|provider_id`。
4. `bash ~/tricks-for-cluster/start_domestic_proxies.sh`
5. 新开 `codex-cn`，`/model` 选新 slug。

### B. 接入全新平台（OpenAI 兼容 Chat Completions）

1. 在 `~/.domestic_models_env` 增加 `export NEWVENDOR_API_KEY=...`
2. `tricks-for-cluster/domestic_models.conf` 增加一行：
   `provider_id|未占用端口|upstream_base_url|API_KEY_ENV|备注`  
   例：`minimax|8791|https://api.minimax.chat/v1|MINIMAX_API_KEY|MiniMax`
3. 按 A 的 2–4 步加 catalog + 路由并重启。
4. 本机已有 `[model_providers.*]` 时，8786 网关会用 `codex-local-<provider_id>` 打到对应 878x 桥；一般不必再改 `config.toml`。

### C. 该平台已经原生支持 Responses（像现在的 DeepSeek / GLM Coding Plan）

不要把专用 profile 的 `model_catalog_json` 写进默认 config。按
[codex_deepseek_setup.md](codex_deepseek_setup.md) 或
[codex_glm_coding_setup.md](codex_glm_coding_setup.md)：

1. 在 `~/.codex/config.toml` 增加 `[model_providers.NAME]`：`base_url`、`wire_api = "responses"`、`env_key`。
2. 写 `$HOME/.codex/NAME.config.toml`（`model` / `model_provider` / `model_catalog_json`）。
3. 用 `codex --profile NAME` 启动。shell 包装会为该 profile 走统一代理，并按需拉起本地桥。

使用 `codex-cn` 时无需为每个桥接模型单独建 profile；TUI 内 `/model` 会从 domestic catalog 列出。

---

## 七、常见问题

| 现象 | 处理 |
|------|------|
| 终端 / TUI 无法输入中文 | Windows 换 **微软拼音**（勿用搜狗）；或 **`codex-cn-ask`** / 粘贴；见 [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md#ssh--cursor-终端无法输入中文ime) |
| 长时间 Working | 检查 `proxy-logs/*.log` 是否 timeout；确认 `proxy_on` 出站可用 |
| 401 invalid key | 检查对应 `*_API_KEY` 是否正确；改 Key 后重启桥接 |
| 404 | 模型 ID 错误或 upstream base_url 不对 |
| 仅 DeepSeek 可用 | 其他 Key 未填会被 `start_domestic_proxies.sh` 跳过 |

---


## 用量查询

已配置套餐 Key 后，在终端查询剩余额度（走 Authentik 出站，不改 Codex TUI）：

```bash
codex-cn-usage              # GLM Coding Plan + Kimi Code（有 Key 才查）
codex-cn-usage glm
codex-cn-usage kimi
codex-cn-usage --watch 60   # 每 60 秒刷新
```

GLM 用官方 ` /api/monitor/usage/quota/limit `；Kimi Code 用 `/coding/v1/usages`（本集群 `api.kimi.com` 常超时，脚本会自动改走 `api.kimi.ai`）。
DeepSeek 按量若配置了 `DEEPSEEK_API_KEY` 会顺带查余额。

## 相关文档

- [codex_deepseek_setup.md](codex_deepseek_setup.md) — DeepSeek 专项说明
- [codex_glm_coding_setup.md](codex_glm_coding_setup.md) — GLM Coding Plan 专项说明
- [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md) — 统一代理、**Codex 中文回复与中文输入（IME）**

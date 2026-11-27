# Codex + Humanize-Qoder 插件（集群）

在 T 集群上使用 [humanize-codex-qoder](https://github.com/HaoyiZhu/humanize-codex-qoder)：**Codex 实现代码，qoderclicn 独立 review**（RLCR 循环）。

---

## 架构

```text
humanize-rlcr  →  Codex 按 plan 实现  →  Stop hook 触发  →  qoderclicn review
                      ↑                                      ↑
                 codex / codex-cn                      ~/.codex/hooks.json
```

| 组件 | 路径 / 命令 |
|------|-------------|
| 插件 marketplace | `git@github.com:HaoyiZhu/humanize-codex-qoder.git`（**私有 repo**，需 SSH） |
| 用户 skills + runtime | `~/.agents/skills/`、`~/.agents/skills/humanize/` |
| Stop hook | `~/.codex/hooks.json` |
| Review CLI | `qoderclicn`（`~/.local/bin/qoderclicn`） |
| 实现 CLI | `codex`（GPT + CloseAI）或 `codex-cn`（国产模型，见 [codex_domestic_models_setup.md](codex_domestic_models_setup.md)） |

---

## 一、前置条件

1. **Codex CLI** 已安装（见 [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md)）
2. **GitHub SSH 密钥** 已加到**你的** GitHub 账号（私有 repo 协作者身份）
3. **qoderclicn** 已安装并登录（review 端；实现端用 Codex 即可）

```bash
ssh -T git@github.com          # 应看到 Hi <username>!
command -v qoderclicn
command -v codex
```

## 当前部署基线（2026-08-26）

| 安装位置 | 当前版本 | 更新命令 |
|----------|----------|----------|
| root：`/root/node/node-v22/bin/codex` | `0.149.1` | `npm install -g @openai/codex@0.149.1` |
| 个人 PVC：`/wangxuanxu/node/node-v22/bin/codex` | `0.149.1` | `npm install -g --prefix /wangxuanxu/node/node-v22 @openai/codex@0.149.1` |

当前交互式 shell 的 PATH 优先命中 root 安装。Humanize 与 Humanize24 均通过 PATH
调用 `codex`，不固定 CLI 版本；更新前应分别运行两套 `humanize24 doctor`，确认
`hooks`、`qoderclicn`、Stop hook 与代理检查通过。

2026-08-26 更新前的可执行回滚备份位于：

```text
/wangxuanxu/codex-backups/20260826-pre-0.149.1/root-codex-0.147.0
/wangxuanxu/codex-backups/20260826-pre-0.149.1/personal-codex-0.142.3
```

---

## 二、安装插件 marketplace

`codex plugin marketplace add` 会通过 git clone 拉仓库。**私有 repo 必须用 SSH**，且 clone 时不要走 CloseAI（对 GitHub 会 403）：

```bash
openai_off    # 或确保未 export http_proxy
codex plugin marketplace add git@github.com:HaoyiZhu/humanize-codex-qoder.git --ref main
codex plugin add humanize-codex-qoder@humanize-codex-qoder
codex plugin list   # 期望: installed, enabled
```

若尚未配置 SSH，见 [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md) 同目录下集群惯例：在 `~/.ssh/` 生成 `id_ed25519` 并把公钥加到 GitHub → Settings → SSH keys。

---

## 三、完整安装（skills + hooks）

插件 marketplace **只装技能包**；RLCR 循环还需要 **用户级 skills/runtime + Stop hook**。

**不要用** `./install.sh`（CentOS 7 / bash 4.2 下无参数运行会报 `ORIGINAL_ARGS[@]: unbound variable`）。请用：

```bash
bash ~/.codex/.tmp/marketplaces/humanize-codex-qoder/scripts/install-skills-codex.sh --target codex
```

安装结果：

| 内容 | 位置 |
|------|------|
| Skills | `~/.agents/skills/humanize-*`、`ask-codex` 等 |
| Runtime | `~/.agents/skills/humanize/{hooks,scripts,prompt-template,...}` |
| Stop hook | 合并进 `~/.codex/hooks.json` |
| Feature | `[features] hooks = true` in `~/.codex/config.toml` |

### qoderclicn 默认中文回复

```bash
# 二进制损坏时先: curl -fsSL https://qoder.com.cn/install | bash -s -- --force
bash ~/tricks-for-cluster/setup_qoderclicn_zh.sh
```

为 `qoderclicn` 安装 wrapper（须先 `rm` 旧 symlink 再写脚本，勿覆盖真实二进制）。Humanize review / `ask-codex` 默认输出简体中文。详见 [codex_humanize_usage_zh.md](codex_humanize_usage_zh.md)。

---

## 四、Codex 0.142.3 时代的兼容性修正

Humanize 安装脚本与插件缓存中的 hooks 配置含 **`description` 字段**（Claude Code 格式），Codex 0.142.x **只接受** `{ "hooks": { ... } }`，否则会报警且 **Stop hook 不生效**。

### 症状

```text
failed to parse hooks config .../hooks.json: unknown field `description`, expected `hooks`
failed to parse plugin hooks config .../plugins/cache/.../hooks/hooks.json: ...
[features].codex_hooks is deprecated. Use [features].hooks instead.
```

### 一键修复

```bash
bash ~/tricks-for-cluster/fix_humanize_codex_hooks.sh
```

脚本会：

1. 从 `~/.codex/hooks.json` 去掉 `description`（保留 `hooks` 结构）
2. 将 `config.toml` 中 `codex_hooks` 改为 `hooks = true`
3. 将插件缓存里 Claude 格式的 `hooks/hooks.json` 改名为 `.bak`

**插件升级后**若警告复现，再跑一次上述脚本即可。

### 手动修复（参考）

```bash
# 1. hooks.json 仅保留 hooks 键（无 description）
# 2. config.toml
#    [features]
#    hooks = true
# 3. 插件缓存
mv ~/.codex/plugins/cache/humanize-codex-qoder/humanize-codex-qoder/*/hooks/hooks.json \
   ~/.codex/plugins/cache/humanize-codex-qoder/humanize-codex-qoder/*/hooks/hooks.json.bak
```

---

## 五、使用（概要）

完整中文使用说明见 **[codex_humanize_usage_zh.md](codex_humanize_usage_zh.md)**（命令、参数、RLCR 流程、配置、监控、FAQ）。

### 快速开始

```bash
codex-cn                    # 或 codex；新开 Codex 会话
# TUI: /skills → humanize-codex-qoder:humanize-gen-plan / humanize-rlcr 等

humanize-gen-plan --input draft.md --output docs/plan.md
humanize-refine-plan --input docs/plan.md    # 可选
humanize-rlcr docs/plan.md
```

| 技能 / 命令 | 用途 |
|-------------|------|
| `humanize-gen-plan` | 草稿 → 结构化 plan |
| `humanize-refine-plan` | 处理 plan 批注 |
| `humanize-rlcr` | 启动 RLCR 主循环 |
| `humanize-cancel-rlcr-loop` | 取消循环 |
| `ask-codex` | 一次性 qoder 咨询 |

常用参数：`--yolo`（流程全自动）、`--skip-quiz`（跳过计划测验）、`--max N`（最大轮数）。

**7×24 无人值守**（避免 Codex/qoder 权限询问打断）：见 [codex_humanize_usage_zh.md](codex_humanize_usage_zh.md) **§4.5**（`--yolo` + Qoder bypass + Codex `approval_policy=never` / `sandbox_mode=danger-full-access`）。

---

## 六、常见问题

| 现象 | 处理 |
|------|------|
| `Permission denied (publickey)` clone 失败 | 配置 GitHub SSH；确认是**协作者账号**的 key |
| CloseAI 代理下 clone GitHub 403 | 先 `openai_off` 再 `marketplace add` |
| `failed to parse ... description` | 运行 `fix_humanize_codex_hooks.sh` |
| `install.sh: ORIGINAL_ARGS unbound` | 改用 `install-skills-codex.sh --target codex` |
| bubblewrap 警告 | 可忽略，Codex 使用 bundled bubblewrap |
| RLCR 不触发 review | 检查 `~/.codex/hooks.json` 无 `description` 且 `[features] hooks = true` |
| qoder review 失败 | 确认 `qoderclicn` 可用且已登录；H 集群代理由插件脚本自动处理。若反复 `Not logged in` / hook 后凭据消失，见 **[codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md)**（HOME 错位、Authentik 403、`automatic_auth_rejection`） |

---

## 七、升级与维护

### Codex CLI

升级前先检查是否有活动 RLCR；暂停状态适合更新。固定版本更新并验证：

```bash
npm install -g @openai/codex@0.149.1
npm install -g --prefix /wangxuanxu/node/node-v22 @openai/codex@0.149.1

/root/node/node-v22/bin/codex --version
/wangxuanxu/node/node-v22/bin/codex --version
PATH="/root/node/node-v22/bin:$PATH" humanize24 doctor --project <root>
PATH="/wangxuanxu/node/node-v22/bin:$PATH" humanize24 doctor --project <root>
```

root 安装属于系统侧内容，更新后须提醒保存开发机镜像；个人 PVC 安装与回滚备份
不依赖系统镜像。恢复旧版时优先用 npm 安装明确旧版本；网络不可用时再从上述备份恢复。

### Humanize 插件

```bash
openai_off
codex plugin marketplace upgrade humanize-codex-qoder
bash ~/.codex/.tmp/marketplaces/humanize-codex-qoder/scripts/install-skills-codex.sh --target codex
bash ~/tricks-for-cluster/fix_humanize_codex_hooks.sh
```

### Humanize 代码回推约定（重要）

对本机 `~/.agents/skills/humanize` 的修改，**默认只推送到个人仓库**：

- 推送目标：[`Harold-Finchwxx/humanize-codex-qoder`](https://github.com/Harold-Finchwxx/humanize-codex-qoder)  
  (`git@github.com:Harold-Finchwxx/humanize-codex-qoder.git`)
- **不要**默认直推合作者师兄仓库 [`HaoyiZhu/humanize-codex-qoder`](https://github.com/HaoyiZhu/humanize-codex-qoder)
- 需要合入上游时：从个人 fork 开 PR，或与仓库维护者另行协商

安装 / marketplace 仍可继续跟踪上游 `HaoyiZhu/humanize-codex-qoder`（见上文安装步骤）。

---

## 相关文档

- **[codex_humanize_usage_zh.md](codex_humanize_usage_zh.md)** — **使用说明（中文）**：命令、RLCR 流程、配置、监控
- **[codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md)** — qoder 登录失败 / Stop hook 审查失败：原因、修复与成功判定
- **[codex_humanize_kubebrain_incident_log_2026-08.md](codex_humanize_kubebrain_incident_log_2026-08.md)** — 2026-08 问题与解决方案总表
- [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md) — Codex / CloseAI 代理、中文回复与输入
- [codex_domestic_models_setup.md](codex_domestic_models_setup.md) — `codex-cn` 国产模型
- 上游英文：`~/.codex/.tmp/marketplaces/humanize-codex-qoder/docs/usage.md`

## 方法论阶段（Codex+qoder，非 Claude Opus）

Claude 时代 Humanize 在退出前会要求 spawn **Opus** 做脱敏方法论分析。当前 **Codex + qoderclicn** 运行时通常无 Opus，会导致无意义的失败与回退。

本机技能已改为：使用**当前会话可用的 Codex 模型**完成该阶段；计划测验 / 合规检查也不再硬编码 `opus`/`sonnet`。不需要该阶段时加 `--privacy`。细节见 [codex_humanize_kubebrain_incident_log_2026-08.md](codex_humanize_kubebrain_incident_log_2026-08.md)。

## 2026-11-09：Humanize 2.0.4备用更新验收（尚未全局激活）

用户已确认更新。PR #57/#58已合并到Harold-Finchwxx/humanize-codex-qoder/main（f806f0a）。预检发现裸源码缺少本机既有代理认证argv/日志保护及长中文提示字节阈值修复，候选保留这两类本地差异；不可直接裸重装丢失保护。

受管142文件已私有持久备份，备份不进Git/日志；候选完整隔离矩阵1793通过/0失败/0跳过，6个合成保护用例通过且3个裸源码负对照复现。官方备用安装8技能、131运行时文件、hook注册及入口检查通过。候选及证据位于工作区project/humanize-codex-qoder/outputs/issue-56/runtime-upgrade/，upgrade-summary.json为索引；敏感备份位置仅记本地preparation.json。

另外两个项目实际运行Codex且有活动循环，未擅自停止或修改它们；现有142生产文件内容未改变。全局激活等待切换时机选择，不能把备用安装通过说成全局升级完成。激活前须刷新配置快照；系统侧实际更新后再执行镜像保存/生产备份提醒。模型、密钥和代理配置本轮未改。

### 2026-11-09 更新预备补充：原子切换未通过
备用版1793/0/0与安全修复验证保持通过，另已准备持久release。无暂停方案中，新临时目录的原子交换探针通过，但真实旧技能目录交换返回EXDEV；0个入口替换，142生产文件未变。不能据匹配device ID和临时目录探针就宣称现有目录可原子切换。未暂停其他项目或覆盖共享运行时，全局激活继续等待明确的暂停/恢复授权或空闲窗口。一个运行项目在humanize24注册，另一个未注册但有实际Codex进程，不应盲用resume保证恢复。

## 2026-11-09：Humanize 2.0.4全局更新完成

已按用户确认完成本机官方安装，来源Harold-Finchwxx/humanize-codex-qoder/main f806f0a，保留原本机代理认证argv/日志保护及长中文提示按字节计阈值两类修复，因此声明为2.0.4+本地保护，不冒称裸main。8个配套技能齐全，131个运行时文件与已验收候选一致；现有用户模型、代理及其他配置值与原三份配置文件字节完全保留。

经用户明确同意，9个Codex及评审辅助工作进程临时冻结0.577秒并恢复原PID；监督器保持运行，没有结束会话、控制GPU作业或编辑循环state。首次真实目录原子交换EXDEV失败和监督器冻结前置检查失败都保留，未冒称通过。升级前后私有持久备份齐全（升级后143文件），备份与配置正文未进Git/日志。

候选隔离完整矩阵1793通过/0失败/0跳过，6个合成保护用例通过；本机API的hooks/list确认Humanize Stop hook enabled/trusted且hash不变，runner帮助及隔离空项目hook通过。没有真实模型调用或新评测、新RLCR；不能据此宣称外部模型服务可用。

交接证据位于工作区project/humanize-codex-qoder/outputs/issue-56/runtime-upgrade/upgrade-summary.json；敏感备份位置仅记同目录本地local-backup-index.json，不提交。后续重装须保留retained-protections.patch，不裸覆盖丢失既有保护。新技能在后续回合使用。

**待镜像保存/正式生产备份**：系统侧/root/.agents/skills已更新，前后私有PVC备份完成；请保存开发机镜像或确认正式生产备份，以便重启/迁移后恢复。用户级模型及effort缺省值本次未改，以现有配置为准。

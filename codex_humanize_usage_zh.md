# Humanize-Qoder 使用说明（中文）

在 T 集群上通过 Codex 使用 **Humanize-Qoder** 插件：由 **Codex 写代码**，**qoderclicn（模型由 Humanize 配置解析）独立 review**，形成 RLCR 迭代循环；当前用户级通用缺省为 `zhipu/cp/GLM-5.3-Flash:high`。

**安装与 hooks 修复**见 [codex_humanize_setup.md](codex_humanize_setup.md)。本文只讲**怎么用**。

## 语言输出约束

Codex、Qoder 和 Humanize 生成的回复、报告、总结、计划、评审和说明文档等面向人浏览的自然语言内容，默认使用简体中文；仅当用户明确要求其他语言时例外。代码、标识符、commit message、机器可读字段和既有项目约定内容仍按项目惯例处理，必要的外文原文应附中文说明。

## 默认贡献仓库

Humanize 框架代码、方法论建议、issue、PR 与 release 默认写入/提交到
`Harold-Finchwxx/humanize-codex-qoder`。除非用户明确指定其他仓库，不得把上游
仓库作为默认写目标；上游仓库仍可只读参考。方法论分析阶段经用户同意提交 issue
时，也使用这一默认仓库。

---

## 一、核心概念

### 什么是 RLCR？

**RLCR** = **Ralph-Loop with Code Review**（带代码审查的 Ralph 循环）。

在本 fork 中：

| 角色 | 工具 | 职责 |
|------|------|------|
| **实现** | Codex（`codex` / `codex-cn`） | 按 plan 改代码、跑命令、写总结 |
| **审查** | qoderclicn | 独立 review，不共用 Codex 上下文，减少盲区 |

### 四个设计理念

1. **迭代优于一次完美**：多轮小步修正，而不是指望一次生成全对。
2. **一写一审**：Codex 实现，qoderclicn 独立审查，避免「自己审自己」。
3. **Ralph 循环**：未满足验收标准前持续迭代；可选 Agent Teams 并行子任务。
4. **以终为始**：开跑前用「计划理解测验」确认你真的读过 plan（可 `--skip-quiz` 跳过）。

### 两阶段循环

```text
┌─────────────────────────────────────────────────────────────┐
│  实现阶段 (Implementation)                                     │
│  Codex 按 plan 干活 → 每轮结束写 summary → qoder 审 summary  │
│  直到标记 COMPLETE                                           │
└──────────────────────────┬──────────────────────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────┐
│  代码审查阶段 (Code Review)                                  │
│  qoderclicn 对相对 base 分支的 diff 打 [P0]–[P9] 严重级别   │
│  问题反馈回实现阶段，直到无遗留或达到 --max 上限              │
└─────────────────────────────────────────────────────────────┘
```

状态与日志写在项目目录 **`.humanize/`** 下，可随时打开 Markdown 文件查看进度。

---

## 二、典型工作流

```text
（可选）想法
    ↓  humanize-gen-idea
草稿 draft.md
    ↓  humanize-gen-plan
结构化 plan.md
    ↓  （可选）人工批注 + humanize-refine-plan
精炼 plan.md
    ↓  humanize-rlcr
多轮：Codex 实现 ↔ qoder review
    ↓
完成或 humanize-cancel-rlcr-loop 取消
```

### 最简三步（已有草稿时）

```bash
# 1. 生成计划（在 Codex TUI 选技能，或 shell 命令）
humanize-gen-plan --input draft.md --output docs/plan.md

# 2. （可选）根据评审批注精炼计划
humanize-refine-plan --input docs/plan.md

# 3. 启动 RLCR
humanize-rlcr docs/plan.md
```

---

## 三、在 Codex 里怎么用

### 启动 Codex

```bash
codex-cn          # 国产模型（推荐日常）
codex             # GPT-5.5 + 统一代理
```

安装或修改 hooks 后必须**新开一个 Codex 会话**。

### 方式 A：TUI 选技能（插件安装后）

在 Codex 输入 **`/skills`**，选择带前缀的技能：

| 技能名 | 作用 |
|--------|------|
| `humanize-codex-qoder:humanize-gen-idea` | 从一句话扩展多个实现方向（可选） |
| `humanize-codex-qoder:humanize-gen-plan` | 草稿 → 结构化 plan |
| `humanize-codex-qoder:humanize-refine-plan` | 处理 plan 内批注并生成 QA 台账 |
| `humanize-codex-qoder:humanize-rlcr` | **启动 RLCR 主循环** |
| `humanize-codex-qoder:humanize-cancel-rlcr-loop` | 取消当前 RLCR |
| `humanize-codex-qoder:ask-codex` | 一次性向 qoder 咨询（不进入循环） |

选中技能后，按提示传入参数（如 plan 路径），流程与下方 shell 命令一致。

### 方式 B：Shell 命令（`install-skills-codex.sh` 安装后）

若 `~/.local/bin` 在 PATH 中，可直接在项目目录执行：

```bash
humanize-gen-plan --input draft.md
humanize-refine-plan --input docs/plan.md
humanize-rlcr docs/plan.md
humanize-cancel-rlcr-loop
ask-codex "这个接口设计有没有明显问题？"
```

### 中文 prompt 输入

Cursor SSH 终端里 IME 常失效。优先：

- **Windows 用微软拼音（或 Rime），不要用搜狗/百度**——聊天框能打中文、远端终端不能时，只换输入法即可；已验证无需改 Cursor 设置、无需在集群装输入法
- TUI 内 **粘贴** 中文（`Ctrl+Shift+V`）
- 用 **`codex-cn-ask "中文问题"`** 发非交互任务（见 [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md)）

Codex **回复**默认简体中文（`~/.codex/AGENTS.md`）。

---

## 四、命令详解

### 4.1 `humanize-gen-idea`（可选）

从模糊想法生成多方向草稿。

```bash
humanize-gen-idea "给编辑器加 undo/redo"
humanize-gen-idea --n 4 existing-notes.md
```

- 默认输出：`.humanize/ideas/<slug>-<timestamp>.md`
- `--n`：并行探索方向数（默认 6）

### 4.2 `humanize-gen-plan`

把草稿变成可执行的实现计划（含验收标准、任务拆分）。

```bash
humanize-gen-plan --input draft.md
humanize-gen-plan --input draft.md --output docs/plan.md
humanize-gen-plan --input draft.md --discussion    # 与 qoder 多轮收敛（默认）
humanize-gen-plan --input draft.md --direct        # 跳过收敛，直接出 plan
humanize-gen-plan --input draft.md --auto-start-rlcr-if-converged  # 收敛后自动开 RLCR
```

**流程概要**：校验路径 → 检查与仓库相关性 → 分析草稿清晰度 → 与用户澄清 → 生成 `plan.md`。

**输出默认路径**：`.humanize/plans/<draft-slug>-<timestamp>.md`

### 4.3 `humanize-refine-plan`

处理 plan 里的**评审批注**，去掉批注块，生成 QA 台账。

```bash
humanize-refine-plan --input docs/plan.md
humanize-refine-plan --input docs/plan.annotated.md --output docs/plan.refined.md
humanize-refine-plan --input docs/plan.md --direct --alt-language zh
```

**支持的批注格式**（可混用）：

```markdown
行内：文字 CMT: 请说明 AC-3 为何拆分 ENDCMT 后续文字

块级：
CMT:
请确认 task4 与 task5 的依赖关系。
ENDCMT

短标签：<cmt>同上</cmt>
长标签：<comment>同上</comment>
```

**QA 输出默认**：`.humanize/plan_qa/plan-qa.md`（含 Summary、Comment Ledger、Answers 等）。

`--alt-language zh` 会额外生成 `plan_zh.md`、`plan-qa_zh.md` 等翻译版。

### 4.4 `humanize-rlcr`（主命令）

```bash
humanize-rlcr docs/plan.md
humanize-rlcr --plan-file docs/plan.md --max 20
humanize-rlcr docs/plan.md --yolo
humanize-rlcr docs/plan.md --skip-quiz
humanize-rlcr --skip-impl --base-branch main   # 跳过实现，直接 code review
```

| 参数 | 说明 |
|------|------|
| `--max N` | 最大迭代轮数（默认 42） |
| `--codex-model MODEL:EFFORT` | 实现侧模型元数据（默认 `gpt-5.5:high`）；用 `codex-cn` 时以 TUI `/model` 为准 |
| `--codex-timeout` / `--qoder-timeout` | 单次 qoder review 超时秒数（默认 5400） |
| `--base-branch BRANCH` | code review 对比的基线分支（默认自动：remote 默认 → main → master） |
| `--full-review-round N` | 每 N 轮做一次 Full Alignment Check（默认 5，最小 2） |
| `--track-plan-file` | 将 plan 纳入 git 跟踪（要求工作区干净） |
| `--push-every-round` | 每轮结束后要求 `git push`（默认只本地 commit） |
| `--skip-impl` | 跳过实现阶段，直接进入 diff review |
| `--claude-answer-codex` / `--auto-answer-qoder-questions` | qoder 提出 Open Questions 时由 Codex 自行继续，不弹窗问用户 |
| `--agent-teams` | 启用 Codex 子 agent 并行实现（review 仍由 qoder 做） |
| `--skip-quiz` | 跳过「计划理解测验」 |
| `--yolo` | `--skip-quiz` + `--claude-answer-codex`（全自动） |

#### 计划理解测验（Plan Understanding Quiz）

启动 `humanize-rlcr` 时，会先出 **两道选择题**，考查你是否理解 plan 的技术要点：

1. 哪些组件在变、怎么变？
2. 各模块如何衔接？

- 全对 → 立即进入循环  
- 有错 → 解释 plan 要点，可选继续或停下重读  
- 非强制关卡，但强烈建议认真做，避免「愿望式编程」跑几十轮错误 plan  

跳过方式：`--skip-quiz` 或 `--yolo`；`gen-plan --auto-start-rlcr-if-converged` 也会自动跳过。

#### Stop hook 如何驱动循环

每轮 Codex 试图结束时，**`~/.codex/hooks.json`** 里的 Stop hook 会：

1. 检查本轮是否有合格 summary  
2. 调用 qoderclicn review  
3. 未通过则阻止退出，注入下一轮 prompt  

因此 **hooks 必须正确配置**（见 [codex_humanize_setup.md](codex_humanize_setup.md)）。

### 4.5 无人值守 / 全权限运行（7×24）

目标：计划与目标定好后，让 Humanize **长时间自主迭代**，避免因 **Codex 命令审批**、**qoder 工具权限询问**、**计划测验 / Open Questions 等人机交互** 而中断。

> **风险**：下面配置等于允许 agent 在仓库内几乎任意读写与执行命令。只在**可信仓库、隔离开发机**使用；不要对不可信代码或生产密钥目录开。

#### 三层权限（缺一仍可能卡住）

| 层 | 负责什么 | 无人值守怎么开 |
|----|----------|----------------|
| **A. Humanize 流程** | 计划测验、qoder Open Questions 是否问人 | `humanize-rlcr … --yolo` |
| **B. Qoder 审查** | 无头 review 时 Read/Grep 等工具权限 | 默认已 bypass（见下） |
| **C. Codex 实现** | shell / 写文件是否弹审批、沙箱是否拦网 | `approval_policy=never` + 宽松 sandbox |

只开 `--yolo` **不够**：那只覆盖 A；本机默认 Codex 仍可能是「问用户审批」（`approvals_reviewer = "user"`），长跑时会卡在审批提示上。

#### A. Humanize：`--yolo`

```bash
humanize-rlcr docs/plan.md --yolo
# 等价于：--skip-quiz + --claude-answer-codex
```

效果：

- 跳过「计划理解测验」
- qoder 提出 Open Questions 时由 **Codex 自行继续**，不再等你在 TUI 回答

可选参数（长跑常用）：

```bash
humanize-rlcr docs/plan.md --yolo --max 80
humanize-rlcr docs/plan.md --yolo --privacy          # 跳过方法论分析阶段
humanize-rlcr docs/plan.md --yolo --qoder-model deepseek/deepseek-v4-flash-pg:max
```

在 Codex TUI：`/skills` → `humanize-codex-qoder:humanize-rlcr`，参数里同样加上 `--yolo`。

#### B. Qoder：默认已无询问

Humanize 的 `ask-qoder.sh` 默认：

```bash
HUMANIZE_QODER_BYPASS_PERMISSIONS=1   # 默认
# → qoderclicn --permission-mode bypass_permissions
```

一般**无需改**。若环境里被关掉，启动 Codex / RLCR 前：

```bash
export HUMANIZE_QODER_BYPASS_PERMISSIONS=1
```

T 集群出站（Authentik）仍建议保证代理可用（见上文「集群相关环境变量」）；审查失败优先查 [codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md)，那不是权限弹窗问题。

#### C. Codex：无审批 + 宽松沙箱

**本机推荐默认**（已可写入 `~/.codex/config.toml`）：

```toml
# 无人值守：不向用户索取命令审批；沙箱放开（危险）
approval_policy = "never"
sandbox_mode = "danger-full-access"
```

含义简表：

| 配置 / 启动参数 | 作用 |
|-----------------|------|
| `approval_policy = "never"` 或 `-a never` | 永不向用户要审批；失败回给模型重试 |
| `sandbox_mode = "danger-full-access"` 或 `-s danger-full-access` | 几乎不限制命令执行环境 |
| `--dangerously-bypass-approvals-and-sandbox` | 一次性跳过审批**与**沙箱（更激进；仅隔离环境） |
| `--approve-for-me` | 自动审批准入（仍偏交互/半自动，不适合纯 7×24） |

**单次会话覆盖**（不想改全局默认时）：

```bash
codex --ask-for-approval never --sandbox danger-full-access
codex-cn --ask-for-approval never --sandbox danger-full-access
```

**临时恢复「要问人」**（同一机器做交互调试时）：

```bash
codex --ask-for-approval on-request --sandbox workspace-write
```

并确认：

1. 项目目录在 `~/.codex/config.toml` 的 `[projects."…"]` 中为 `trust_level = "trusted"`（陌生目录会先问信任）。
2. `[features] hooks = true`，且 `~/.codex/hooks.json` 的 Stop hook 已信任并启用（否则 RLCR 不会自动进入下一轮 review）。

#### 推荐 7×24 启动流程

```bash
# 0. 代理 / 登录（按你用的实现端）
# GPT: 直接 codex（包装会 openai_on）
# 国产: domestic_proxy_on 或 codex-cn

# 1. 用 tmux 防止 SSH 断开带走会话
tmux new -s humanize
cd /path/to/your/repo

# 2. 启动无人值守 Codex（若已写进 config.toml，可省略长参数）
codex --ask-for-approval never --sandbox danger-full-access
# 或: codex-cn --ask-for-approval never --sandbox danger-full-access

# 3. 在 TUI 中启动 RLCR（计划已审阅）
# /skills → humanize-rlcr
# 参数示例：
#   docs/plan.md --yolo --max 80
```

##### humanize24 的 Codex 专用出口

在 T 集群上，`humanize24` 直接执行 Codex 二进制，不经过 `.bashrc` 的 `codex()`
函数。启动器专用代理 `HUMANIZE24_CODEX_PROXY` 与通用 `PROXY_URL` 都是统一代理 `proxy.pjlab.org.cn:23128`。
国产模型请用并列命令 `humanize24-cn`（默认 `codex --profile domestic`，走
Authentik / `PROXY_URL`，并在需要时拉起 `127.0.0.1:8786` 网关）：

```bash
humanize24-cn doctor --project /path/to/project
humanize24-cn start --project /path/to/project --plan docs/plan.md
```

GPT 入口同样是统一代理：

```bash
export HUMANIZE24_CODEX_PROXY="$CLOSEAI_PROXY_ADDR"
humanize24 doctor --project /path/to/project
```

`doctor` 应显示的 `codex-proxy` 主机名为 `proxy.pjlab.org.cn:23128`。
`HUMANIZE24_CODEX_PROXY` 与 `PROXY_URL` 是同一条统一代理，qoderclicn 也用它。
该值只注入 Codex 子进程且不写入 state；qoderclicn Stop hook 仍使用自己的
Authentik 代理配置。

另开一个终端看进度（见「五、监控进度」），例如：

```bash
# 按你安装的 humanize 监控入口；或直接看状态文件
ls -lt .humanize/rlcr/*/
```

取消循环：在 Codex 里跑 `humanize-cancel-rlcr-loop`，或 TUI 选同名技能。

#### 仍可能中断的原因（不是权限弹窗）

| 原因 | 处理 |
|------|------|
| qoder `Not logged in` / 403 / auth 被 wipe | [codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md) |
| API 额度 / 模型不可用 | 换 profile 或 `--qoder-model` / Codex `/model` |
| tmux / 开发机被回收 | 用持久镜像 + tmux；必要时 `tmux attach -t humanize` |
| hooks 未生效 | `fix_humanize_codex_hooks.sh` 后**新开** Codex 会话 |
| `--max` 轮数用尽 | 加大 `--max` 或根据 review 结果改 plan 再开一轮 |

#### 主线交付与防止局部补丁循环

用户给出明确结果与时限时，RLCR 每轮必须先闭合一个能产生该结果的最小端到端切片。
重构、通用框架补齐、扩大测试矩阵、文档整理和防御性编程，除非直接影响结果正确性、
数据完整性、秘密保护、测试隔离或任务能否运行，否则保持 queued，不得替代主线。

评审不得把 queued 项反复扩张为新主线。若同类缺口连续出现，下一轮的唯一目标应是
完成一个可验收闭环，而不是继续追加局部补丁。总结只使用“已通过 / 未通过 / 未执行”
三态；“完成/可用”必须绑定可复查命令或产物。用户在同一授权范围内更新的明确优先级
覆盖旧的暂定任务顺序，但不覆盖数据安全、秘密保护、禁止测试泄露和禁止伪造结果。

#### 异步 Job 的闭环责任

Humanize 计划或轮次一旦提交训练、评测或数据处理 Job，主线任务必须保留到业务终态，
不能以“已提交”结束。排队阶段采用低频调度状态轮询；运行阶段同时检查持久日志、
各必要分片、退出码和预期产物，可用状态触发减少无效上下文消耗。除非用户明确要求
暂停、停止或移交，否则循环应持续监控。

只有调度正常结束、必要分片全部成功、结果文件存在且可解析、关键计数符合既定协议，
才可声明完成。确定无效且持续消耗 API 额度或算力的任务，应按用户授权及时止损，
记录首个有效错误并在修复后重提；评审须把这组证据作为主线验收条件。

#### humanize24 当前监督与报告边界

当前安装包含兼容入口和 13 个 `humanize24` package 运行模块。除启动、恢复和
状态命令外，还可只读列出或补生成北京时间硬槽报告：

```bash
humanize24 status --json --project <root>
humanize24 report --project <root>
humanize24 report --project <root> --slot YYYY-MM-DD/1200
```

本机真实 fixture 结果为 `G1=BLOCKED`、`G2=FAIL`，所以自动 same-turn wake 和
broker action 都关闭。事件只会进入私有不可变账本并在状态中显示
`NEEDS_OPERATOR`；不得用 `tmux send-keys`、TUI 注入或共享 Stop hook 修改绕过。

watchdog 仅在受监督 Codex child 运行时 tick；child 退出到精确 UUID 恢复之间的
tail 停滞会延迟到下次启动观察，但 replay/event ID 会去重。wake 的预算窗口与
cooldown 独立，cooldown 读取完整单调历史的最后一次尝试。`PHASE_READY` progress
可为 0；策略中的 `READY + next_allowed_at=now` 仅表示立即具备资格，不表示已经
唤醒或执行动作。

报告从不可变事件账本确定性重建，不作为状态、锁或游标。发布会将目标目录收紧为
0700，适用于当前单用户个人报告根；如增加多用户读取者必须先重审权限。日期目录
中的陌生文件会保留，补生成不是目录清理或自愈。

#### 快速对照：交互 vs 无人值守

| 场景 | Humanize | Codex | Qoder |
|------|----------|-------|-------|
| 日常一起看 | `humanize-rlcr plan.md` | 默认 / `on-request` | 默认 bypass |
| 定好 plan 后挂机 | `… --yolo` | `never` + `danger-full-access` | 保持默认 bypass |

### 4.6 `humanize-cancel-rlcr-loop`

```bash
humanize-cancel-rlcr-loop
```

或在 TUI 选 `humanize-codex-qoder:humanize-cancel-rlcr-loop`。

### 4.7 `ask-codex`

一次性 qoder 咨询，**不进入 RLCR**。

```bash
ask-codex "这个缓存策略在高并发下有什么风险？"
ask-codex --qoder-model zhipu/cp/GLM-5.3-Flash --qoder-effort max "审查 API 设计"
```

输出保存在 `.humanize/skill/<timestamp>/`（`input.md`、`output.md`、`metadata.md`）。

---

## 五、监控进度

在**另一个终端**：

```bash
# 一次性加入 shell（可写入 ~/.bashrc）
source ~/.agents/skills/humanize/scripts/humanize.sh

humanize monitor rlcr      # 当前 RLCR 循环
humanize monitor skill     # 所有 skill 调用
humanize monitor codex     # ask-codex / qoder 咨询
```

每轮 RLCR 数据目录：`.humanize/rlcr/<timestamp>/`。

---

## 六、配置

配置优先级（从低到高）：

1. 插件默认 `config/default_config.json`
2. 用户 `~/.config/humanize/config.json`
3. 项目 `.humanize/config.json`
4. 命令行参数

### 常用配置项

| 键 | 默认值 | 说明 |
|----|--------|------|
| `codex_model` | `gpt-5.5` | 实现侧模型元数据 |
| `codex_effort` | `high` | 实现侧 reasoning effort |
| `qoder_default_model` | `zhipu/cp/GLM-5.3-Flash` | 所有 qoder 角色的通用缺省模型 |
| `qoder_default_effort` | `high` | 所有 qoder 角色的通用缺省力度 |
| `qoder_review_model` | 未设置 | 可选：仅覆盖 RLCR review 模型 |
| `qoder_review_effort` | 未设置 | 可选：仅覆盖 RLCR review 力度 |
| `qoder_consult_model` | 未设置 | 可选：仅覆盖 ask-codex 模型 |
| `gen_plan_mode` | `discussion` | `discussion` 或 `direct` |
| `agent_teams` | `false` | 默认是否开 Agent Teams |
| `alternative_plan_language` | `""` | 如 `zh` 生成中文 plan 变体 |

**不必手改 JSON 的指定方式（推荐）：**

```bash
# 使用配置中的通用缺省值
humanize-rlcr plans/foo.md --qoder-effort max

# 单次会话临时覆盖（不会改写配置）
humanize-rlcr plans/foo.md --qoder-model vendor/new-model:max
```

环境变量（启动 setup 时生效）：`HUMANIZE_QODER_REVIEW_MODEL`、`HUMANIZE_QODER_REVIEW_EFFORT`。

qoder effort 合法值与 `qoderclicn --reasoning-effort` 对齐：`none|low|medium|high|xhigh|max`（TUI 里 DeepSeek 的 **max** 即此处 `max`，不是 Codex 的 `xhigh`）。

`zhipu/cp/GLM-5.3` 会解析为 qoderclicn 的 `zhipu/glm5.3-cp`；未显式覆盖时同样继承通用默认 `high`。当前该服务始终启用思考，必须使用 `low`、`high` 或 `max`，不得自动降为 `none`。

解析优先级（review 模型）：**CLI `--qoder-model` > 环境变量 > role-specific 项目/用户配置 > `qoder_default_model` 项目/用户配置 > 插件 fallback**。
通常只需修改用户配置中的 `qoder_default_model` / `qoder_default_effort`，即可让所有未单独覆盖的角色随新模型一起切换。

**项目级覆盖**示例（`.humanize/config.json`）：

```json
{
  "codex_model": "deepseek-v4-flash",
  "codex_effort": "high",
  "qoder_default_model": "zhipu/cp/GLM-5.3-Flash",
  "qoder_default_effort": "high"
}
```

### 集群相关环境变量（qoder 出站）

Humanize 对 qoderclicn 子进程单独处理代理（见 `scripts/lib/qoder-cli.sh`）：

| 变量 | 说明 |
|------|------|
| `HUMANIZE_QODER_CLI` | 覆盖 reviewer 命令（默认 `qoderclicn`） |
| `HUMANIZE_QODER_PROXY_MODE` | `auto`（默认）/ `always` / `never` / `inherit` |
| `HUMANIZE_QODER_PROXY_URL` | H 集群 headless 代理 URL |
| `HUMANIZE_QODER_BYPASS_PERMISSIONS` | 默认 `1`；设为 `0` 关闭 qoder 无头模式的 bypass |

**T 集群注意**：计算节点不能直连外网，访问 `gateway.qoder.com.cn` 需 **Authentik 代理**（`proxy_on`，即 `~/.bashrc` 中的 `PROXY_URL`）。交互式 `qoderclicn` 的 wrapper 会自动注入代理；若仍报 `Unable to connect`，先手动 `proxy_on` 再启动。

Humanize 在 T 分区默认 `HUMANIZE_QODER_PROXY_MODE=auto` 会**清除**代理（为 H 集群设计）。在 T 集群跑 RLCR 时请设置：

```bash
export HUMANIZE_QODER_PROXY_MODE=always
export HUMANIZE_QODER_PROXY_URL="$PROXY_URL"   # 或 proxy_on 后 echo $http_proxy
```

T 分区一般走 `auto` 分支；qoder 需能访问外网 API。

### qoderclicn 默认简体中文回复

已安装 **`~/.local/bin/qoderclicn` wrapper**，对所有 qoderclicn 调用（含 Humanize RLCR review、`ask-codex`）自动追加：

```text
始终用简体中文回复用户，除非用户明确要求使用其他语言。…
```

**安装 / 重装**（qoder 升级后若 wrapper 被覆盖，或二进制曾被破坏，可再跑）：

```bash
# 若 qoderclicn 无法启动，先强制重装官方二进制，再装 wrapper
proxy_on
curl -fsSL https://qoder.com.cn/install | bash -s -- --force
bash ~/tricks-for-cluster/setup_qoderclicn_zh.sh
```

> **注意**：`setup_qoderclicn_zh.sh` 会先 `rm` 掉 `~/.local/bin/qoderclicn` 再写入 wrapper 脚本，避免对 symlink 直接重定向而**覆盖真实二进制**。

| 文件 | 作用 |
|------|------|
| `~/.local/bin/qoderclicn` | wrapper 脚本 |
| `~/.local/bin/.qoderclicn-real` | 指向真实 qoderclicn 二进制 |
| `~/.qoder-cn/AGENTS.md`（同步 `/wangxuanxu/.qoder-cn/AGENTS.md`） | QoderCN Research Taste（原生加载；非 `~/.codex/AGENTS.md`） |
| `~/.config/humanize/config.json` | `qoder_append_system`（中文）；`qoder_research_taste_ssot` / `qoder_agents_md` 指针 |

自定义提示词（临时）：

```bash
export QODERCLICN_APPEND_SYSTEM_PROMPT="你的系统提示"
```

与 Codex 侧配置对照见 [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md)「Codex 默认中文回复」。

---

## 七、与 Codex 其它能力配合

| 场景 | 建议 |
|------|------|
| 日常实现用国产模型 | 先 `codex-cn`，TUI `/model` 选 DeepSeek 等；RLCR 实现走当前 Codex 会话模型 |
| 实现用 GPT | `codex` + 统一代理 |
| Humanize 插件技能 | `/skills` 选 `humanize-codex-qoder:*` |
| 中文输入困难 | Windows 换微软拼音（勿用搜狗）；或粘贴 / `codex-cn-ask` |
| hooks 报警 | `bash ~/tricks-for-cluster/fix_humanize_codex_hooks.sh` |

---

## 八、常见问题

| 现象 | 处理 |
|------|------|
| `/skills` 里看不到 Humanize | `codex plugin list` 确认已安装；**新开会话** |
| RLCR 一轮就停、无 review | 检查 `~/.codex/hooks.json` 与 `[features] hooks = true`；跑 `fix_humanize_codex_hooks.sh` |
| qoder review 超时 / 失败 | 确认 `qoderclicn` 已登录；看 `.humanize/` 下日志。反复 `Not logged in`、恢复后又被清空：见 [codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md) |
| plan 测验看不懂 | 先读 plan 再跑；或 `--skip-quiz` / `--yolo` |
| 长跑被 Codex 审批弹窗打断 | 用 `approval_policy=never` + 宽松 sandbox，见 **4.5 无人值守**；启动加 `--yolo` |
| 想跳过方法论分析 | `humanize-rlcr plan.md --privacy` |
| 方法论阶段要求 Opus / 模型不可用 | Codex+qoder 版已改为使用当前会话可用的 Codex 模型，不再硬编码 Claude Opus；升级/同步 `~/.agents/skills/humanize` 后生效 |
| 插件升级后 hooks 又报错 | 升级 → `install-skills-codex.sh` → `fix_humanize_codex_hooks.sh` |

---

## 九、文件与目录约定

| 路径 | 内容 |
|------|------|
| `.humanize/plans/` | gen-plan 生成的计划 |
| `.humanize/plan_qa/` | refine-plan 的 QA 台账 |
| `.humanize/ideas/` | gen-idea 输出 |
| `.humanize/rlcr/<ts>/` | 单次 RLCR 会话状态 |
| `.humanize/skill/<ts>/` | ask-codex 等单次 skill 记录 |
| `.humanize/config.json` | 项目级 Humanize 配置 |

---

## 相关文档

- [codex_humanize_setup.md](codex_humanize_setup.md) — 安装、SSH、hooks 修复、升级
- [codex_qoder_auth_and_review_troubleshoot.md](codex_qoder_auth_and_review_troubleshoot.md) — 登录/403/凭据 wipe 与成功调用流程
- [codex_humanize_kubebrain_incident_log_2026-08.md](codex_humanize_kubebrain_incident_log_2026-08.md) — 2026-08 问题与方案总表
- [openai_claude_proxy_notes.md](openai_claude_proxy_notes.md) — Codex 代理、中文回复与输入
- [codex_domestic_models_setup.md](codex_domestic_models_setup.md) — `codex-cn` 国产模型
- 上游英文：`~/.codex/.tmp/marketplaces/humanize-codex-qoder/docs/usage.md`

### 2026-10-08：原生 RLCR 中文长提示参数限制修复

- RoboAtom 论文接手循环实现验收已通过并进入文稿审查，调用在启动前返回 126 / Argument list too long。失败 effective prompt 为 96,950 字符、171,596 字节；C.UTF-8 下旧 `${#QODER_DIRECT_PROMPT}` 按字符计数，漏过 102,400 阈值。
- 已对当前直接安装运行时 `/root/.agents/skills/humanize/scripts/ask-qoder.sh` 做一行修复：保护条件改用 `wc -c < "$EFFECTIVE_PROMPT_FILE"`，沿用已有短指令读取完整提示文件的降级路径。未改循环状态、审查结果、模型或密钥；未写上游仓库。
- 模拟 CLI 检查覆盖短提示、长 ASCII 和长中文；旧版本长中文复现 exec 126，新版本三类全部通过，原始 payload 保持一致；`bash -n` 通过。真实原生审查由 Stop hook 重试，不能把模拟回归当作模型审查已通过。
- 可恢复补丁位于个人目录 `patches/humanize-ask-qoder-utf8-bytes-20261008.patch`；项目内记录位于 RoboAtom 论文项目 `.humanize/rlcr/2026-10-08_03-39-56/runtime-fixes/`。运行时重装/迁移后可用 `patch -p1 -d /root/.agents/skills/humanize < <补丁路径>` 恢复，先确认对应旧条件仍存在。正式源码 backport 默认目标为 `Harold-Finchwxx/humanize-codex-qoder`，本次仅修复本地执行阻塞，未提交或推送框架源码。
- **待镜像保存/生产备份**：此次改动在 `/root`，开发机重启或技能重装可能丢失，须保存镜像或备份；个人 PVC 补丁已保留。


### 2026-10-09：humanize24 已加载会话的命名权限漂移

InternData-S1-multiview 原会话的 launcher 参数为 `danger-full-access`，但共享 app-server 中实际命名权限配置变成 `:workspace`（网络关闭、`.git` 只读）。外部真实 ClusterX 查询和 Git 临时写入通过，原会话内部失败。仅重启 TUI 或再次传 legacy sandbox 参数没有恢复；旧轮次在 TUI 退出后仍运行，legacy `sandboxPolicy` 更新也仍被命名配置覆盖。

本机 daemon 0.162.0 的实际恢复方法：仅中断目标线程的旧受限轮次，通过 `thread/settings/update` 显式设置 `permissions=:danger-full-access` 与 `approvalPolicy=never`，读回 `activePermissionProfile` 与 `sandbox`，再用原 UUID 恢复并在会话内部实测 ClusterX / Git。没有重启 daemon、影响其他线程、改 DNS 或放宽真实文件权限；该做法仅用于已授权的原会话权限恢复，不代表可自行扩大其他任务权限。`--no-daemon` 本次因 workspace routing discovery 失败未采用。

恢复证据与临时入口在项目 `.humanize/ops/20261009-permission-recovery/`。没有活动 RLCR 的已停止工作流不能用公开 `humanize24 resume`；本次临时入口调用既有监督器、沿用同一项目租约和原 UUID，不改循环 state。`WORKFLOW_STOPPED` 指历史 RLCR，不等于当前 child 死亡；没有活动 RLCR 时 child 退出不会自动重启。后续若其他客户端将该线程重新选择为受限配置，需重新检查，而不能把 launcher 参数当成有效权限。


## 2026-10-14 Humanize本地代理参数保护
实际发现qoder timeout/env进程参数携带代理认证，已将本地qoder-cli.sh代理传递改为父shell环境export，ask-qoder日志隐藏认证。模型与RLCR状态未改。bash语法与无真实凭据的dummy检查通过；私有patch保存在 /wangxuanxu/tricks-for-cluster/humanize-private-proxy-env-20261014/runtime.patch。尚未向外发布框架更改，默认贡献目标仍为Harold-Finchwxx/humanize-codex-qoder。系统盘安装需镜像保存；PVC补丁可供重建恢复。


### 2026-11-04：禁止零工作维持与无后继自动续接

用户明确要求消除反复等待空循环。零新增可验证工作的登记轮统一STALLED，诚实等待、进程存活、doctor通过或零GPU不算推进。阻塞只记录一次及具名触发器；无事件不反复提交同义记录、哈希审计或菜单，官方hook仍要求回合时如实判停滞并让真实断路器生效，不手改state。停滞退出不是maxiter，不能借自动续接复活。上限轮数不是必须跑满的任务量。

当前项目在AGENTS及scripts/research_progress_gate.py落地证据必要条件检查，并在scripts/research_cycle.py renew增加协议/源码/指定模型审批绑定门；没有经过审查的可执行后继时，即使真实maxiter也拒绝续开等待周期。15项针对性测试通过，原生共享Stop hook未修改，机器检查不能代替实质评审或证明科学贡献。普通探索授权保持，字段缺失仅阻塞依赖它的比较，资产盘点先由执行者承担。

官方doctor仅证明基础依赖通过；安全修复需实际读回状态改善，不能把旧外层状态与当前原生循环混称。若resume会另起监督器、arm需真人确认且不解除安全门，在不建第二监督器等约束下归档限制，不能冒已恢复或以该事实无限维护。本次未修改框架源码或系统盘配置，无新镜像保存要求。框架级后续贡献默认Harold-Finchwxx/humanize-codex-qoder，未获授权不外发。

## 2026-11-09：Humanize 2.0.4全局更新完成

已按用户确认完成本机官方安装，来源Harold-Finchwxx/humanize-codex-qoder/main f806f0a，保留原本机代理认证argv/日志保护及长中文提示按字节计阈值两类修复，因此声明为2.0.4+本地保护，不冒称裸main。8个配套技能齐全，131个运行时文件与已验收候选一致；现有用户模型、代理及其他配置值与原三份配置文件字节完全保留。

经用户明确同意，9个Codex及评审辅助工作进程临时冻结0.577秒并恢复原PID；监督器保持运行，没有结束会话、控制GPU作业或编辑循环state。首次真实目录原子交换EXDEV失败和监督器冻结前置检查失败都保留，未冒称通过。升级前后私有持久备份齐全（升级后143文件），备份与配置正文未进Git/日志。

候选隔离完整矩阵1793通过/0失败/0跳过，6个合成保护用例通过；本机API的hooks/list确认Humanize Stop hook enabled/trusted且hash不变，runner帮助及隔离空项目hook通过。没有真实模型调用或新评测、新RLCR；不能据此宣称外部模型服务可用。

交接证据位于工作区project/humanize-codex-qoder/outputs/issue-56/runtime-upgrade/upgrade-summary.json；敏感备份位置仅记同目录本地local-backup-index.json，不提交。后续重装须保留retained-protections.patch，不裸覆盖丢失既有保护。新技能在后续回合使用。

**待镜像保存/正式生产备份**：系统侧/root/.agents/skills已更新，前后私有PVC备份完成；请保存开发机镜像或确认正式生产备份，以便重启/迁移后恢复。用户级模型及effort缺省值本次未改，以现有配置为准。


## 新版 hmz 并行环境（2026-11-27）

本机新增独立 `hmz` / `hmz24` / `hmz24-cn`，原 Humanize 和旧会话保留。配置、使用、真实测试和未验证边界见 [hmz 个性化迁移](hmz_personal_migration_zh.md)。用户明确选择新版时使用新入口，不自动把活动旧RLCR转换成新epic；完整验收状态以项目 progress.md 为准。

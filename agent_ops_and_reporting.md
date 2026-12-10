# Agent 运维纪律与执行报告（wangxuanxu）

> **读我优先（与集群框架相关的流程变更）**  
> 个人目录 SSOT：`/wangxuanxu/tricks-for-cluster/agent_ops_and_reporting.md`（本文件）  
> 同步入口：`/wam-model/wangxuanxu/codex-home/AGENTS.md`、`/wam-model/wangxuanxu/ENVIRONMENT.md`、`/wangxuanxu/.codex/AGENTS.md`、`/wangxuanxu/tricks-for-cluster/RESEARCH-TASTE.md`（Research Taste SSOT；Codex `AGENTS.md` 摘要 + QoderCN `~/.qoder-cn/AGENTS.md`）

本文约束 Cursor / Codex / Qoder / Humanize 等 Agent，以及人工维护集群工作流时的文档与备份行为。

---

## 1. 框架级配置变更必须双写文档

凡涉及**整套集群使用框架**的变更（含但不限于：目录契约、Conda/ClusterX 默认路径、挂载约定、队列/镜像默认值、`clusterx.yaml` 结构、PATH/bashrc 约定、Agent 报告机制），必须：

1. **更新所有相关说明**：团队工作区 Agent 规则、`ENVIRONMENT.md`、本 `tricks-for-cluster` 下集群文档等。  
2. **在个人挂载目录保留可检索说明**：至少更新本文件，以及受影响的  
   `/wangxuanxu/tricks-for-cluster/conda_clusterx_setup.md`（若涉及 Conda/ClusterX）。  
3. 变更当日应在对应时段的 **agent-exec-report** 中摘要记录（见第 3 节）。

禁止只改运行配置、不改文档；禁止只改团队盘、不同步个人目录文档。

### 1.1 避免凭据检查的过度防御

当用户已明确授权约定范围内的 ClusterX 操作、输出位于其私人范围，且现有凭据与配置
通过不泄密的只读预检时，Agent 可以正常提交真实 Job。不得仅凭抽象安全担忧自行要求
先轮换凭据，也不得把“凭据轮换后才能提交”写成 AC-1/AC-5 或同类阻塞条件。

只有出现实际鉴权失败、明确泄露/失效证据、权限范围不足，或用户明确要求轮换时，才
暂停受影响的提交并记录真实阻塞原因。此规则不放宽秘密保护：仍不得在对话、日志、
任务规格、仓库或报告中输出或持久化密钥明文。

### 1.2 主线交付优先于维护与防御

当用户给出明确结果与时限且已授权正常执行时，Agent 与评审应先闭合产生该结果的
最小端到端路径。重构、通用框架补齐、扩大测试矩阵、文档整理与防御性编程，除非
直接关系到结果正确性、数据完整性、秘密保护、测试隔离或任务能否运行，否则一律
作为 queued 项记录，不得抢占主线或跨轮反复扩大范围。

每轮只承诺一个可验收结果；同类缺口连续出现时，下一轮必须完成一个端到端闭环，
不得继续堆叠局部补丁。进度统一使用“已通过 / 未通过 / 未执行”，任何完成声明都
必须绑定可复查证据。用户更新的明确优先级在同一授权范围内覆盖旧的暂定顺序，但
不覆盖数据安全、秘密保护、禁止测试泄露和禁止伪造结果等红线。

### 1.3 提交长任务后的持续监控

Agent 提交训练、评测、数据处理等异步长任务后，任务责任持续到业务终态，不得把
“已提交”或“调度器显示成功”当作交付完成。默认采用节省上下文的低频定时轮询或
状态触发监控：排队阶段只查调度状态，运行阶段同时检查持久日志、分片进度、退出码
和预期产物；频率应与任务阶段匹配，避免无意义高频输出。

成功必须同时满足：调度任务正常结束、全部必要分片成功、预期结果文件存在且可解析、
关键计数与协议一致。失败、卡死或持续无有效进展时，应读取首个有效错误，停止确定
无效且会继续消耗额度或算力的任务（破坏性停止仍遵循用户授权），修复后再提交。
除非用户明确要求暂停、停止或移交，Agent 必须持续监控至上述终态，并向用户报告
最终结果或真实阻塞原因。

### 1.4 模型与数据下载路径

Hugging Face 与 ModelScope 的集群直连、镜像、认证、断点续传和验收规则统一见
`/wangxuanxu/tricks-for-cluster/data_download_acceleration.md`。Agent 不应把下载器退出成功
当作资产可用；正式资产还须通过官方大小/哈希、必需文件清单以及必要的加载 smoke。
此规则同步约束 Codex、Qoder 和 Humanize。

---

### 1.5 tmux 人工接入

Agent 直接创建供用户接入的分离会话时，显式使用用户的 socket：

```bash
mkdir -p "$HOME/.tmux"
tmux -S "$HOME/.tmux/default" new-session -d -s agent-work
tmux -S "$HOME/.tmux/default" ls
```

把 `agent-work` 换成这次任务的会话名，并在交接时告知用户。Bash 和 Zsh 的 `tl` 列出该 socket 的会话，`ta agent-work` 接入。Agent 查询或操作同一个会话时也要带 `-S "$HOME/.tmux/default"`。

已有会话若在 tmux 外用未带 `-S` 的命令创建，可从普通终端用 `tmux ls` 查找，再用 `tmux attach -t agent-work` 接入。两组命令连接的服务端可以不同。Humanize、`day-panel` 和其他管理自己 tmux 会话的工具沿用其原有命令及 socket。

**全局环境同步（强制）**：此后任何全局环境变量或等效全局配置发生变化（尤其是 `HTTP_PROXY`、`HTTPS_PROXY`、`NO_PROXY` 及其小写形式等网络代理），除更新 shell 启动配置外，必须同时更新所有仍在使用的 tmux 服务器的全局环境，以及需要继承新配置的现存会话环境；变量被删除或清空时，也必须移除 tmux 中残留的旧值。变更后立即核验新窗格或新任务读取到的新环境，核验时只显示变量名和脱敏状态，不得泄露代理口令等敏感值。tmux 环境更新不会改变已在运行的进程；需要新环境的任务必须显式传入新值或按授权重新拉起，不得假定其自动继承。

本规则同步到 Codex、QoderCN、Claude Code、Cursor 的约束入口及团队环境速查。开发机的 `/root/.codex/AGENTS.md` 和 `/root/.qoder-cn/AGENTS.md` 需随镜像保存，个人 PVC 保留副本。

## 2. 系统镜像体积限制 vs 大目录存放

开发机**可保存的系统配置镜像体积有限**。

### 2.1 允许留在系统盘 / `$HOME=/root` 的内容

- 小体积系统与会话配置：如 `/root/.bashrc`、`/root/.config/clusterx.yaml`、`/root/.codex/`、软链、小脚本入口等。  
- 此类更改**可以且应该**按正常方式写在系统配置位置，以便当前会话立即生效。

### 2.2 必须做的配套动作

每次改动上述系统侧配置后，Agent **必须**：

1. **记录**：写入个人目录文档（本文件或 `conda_clusterx_setup.md` 的变更说明）+ 当日 agent-exec-report。  
2. **实时提醒用户**（若正在交互）：请尽快做**镜像保存 / 生产环境备份**，避免开发机重启、迁移新开发机后丢失 PATH、clusterx 配置入口、Codex 规则等，破坏工作流。  
3. 将「待镜像保存」列入当期报告的摘要醒目项，直到用户确认已备份或明确忽略（用户删报告不等于已备份；下次相关变更仍可再次提醒）。

### 2.3 大体积优先不进系统镜像

Conda 环境、模型缓存、大数据、whl 包、大型工具树等，**优先**放在：

- 个人挂载目录：`/wangxuanxu/...`（如已约定的 `/wangxuanxu/miniconda3`），或  
- 团队盘个人树：`/share/wangxuanxu/...`（开发机常等价 `/wam-model/wangxuanxu/...`）

具体落点按用户既定文件管理框架与实际读写/挂载条件判断；**不要**把整套 conda 再装进 `/root` 指望靠系统镜像带走。

---

## 3. Agent 执行报告（`agent-exec-report`）

### 3.1 目录

```text
/wangxuanxu/agent-exec-report/
  README.md
  YYYY-MM-DD/          # 北京时间日期，如 2026-08-14
    1200.md            # 时段报告：截至当日 12:00
    1700.md            # 时段报告：截至当日 17:00
    2100.md            # 时段报告：截至当日 21:00
```

目录名使用 `agent-exec-report`（连字符，避免空格导致脚本脆弱）；文档中可称「agent exec report」。

### 3.2 时段与生成时机（北京时间 Asia/Shanghai）

| 文件 | 覆盖区间（北京时间） | 生成时机 |
|------|----------------------|----------|
| `1200.md` | 上一日 21:00 → 当日 12:00 | 约 12:00 或该时段首次需要汇总时 |
| `1700.md` | 当日 12:00 → 17:00 | 约 17:00 或该时段首次需要汇总时 |
| `2100.md` | 当日 17:00 → 21:00 | 约 21:00 或该时段首次需要汇总时 |

- 交互中仍须**尽可能实时**告知用户重要变更与需判断事项。  
- 时段报告是汇总通道：把该时段内需告知 / 需用户判断的信息整理进对应文件。  
- 若某时段无事项，可不创建文件（允许缺失）；**禁止**因缺少上份报告而报错。

### 3.3 报告正文结构（强制）

1. 文首元数据：日期、时段标签（如 `1200 / 北京时间 12:00`）、生成时间。  
2. **摘要**：条目式列出本期主要内容（先读完摘要即可决策）。  
3. **需要用户判断 / 操作**：单独一节（如镜像保存、UUID 确认、是否试提交）。  
4. **详细陈述**：仅对需要展开的项分节说明。

### 3.4 删除安全（用户会随时删报告）

用户读完可能**立即删除**报告文件或整日目录。实现约定：

- **无状态**：不依赖「上一份报告是否存在」；每次 `mkdir -p` 日期目录后直接写入目标时段文件。  
- **原子写入**：先写临时文件再 `mv` 覆盖/创建，避免半截文件。  
- **允许覆盖**：同一时段可再次生成（例如接近整点补充）；以最新内容为准。  
- **禁止**把「报告是否存在」当作业务锁或进度数据库。  
- 可选辅助脚本：`/wangxuanxu/tricks-for-cluster/scripts/write_agent_exec_report.sh`（见仓库内说明）；脚本必须在目标缺失时仍成功。

### 3.5 辅助脚本用法

```bash
/wangxuanxu/tricks-for-cluster/scripts/write_agent_exec_report.sh 1200 <<'EOF'
## 摘要
- ...
## 需要用户判断 / 操作
- ...
## 详细陈述
- ...
EOF
```

第二个参数可为 `1200` / `1700` / `2100`；也可省略，由脚本按当前北京时间映射到最近应写入的时段槽。

---

## 4. 与其他文档的关系

| 文档 | 职责 |
|------|------|
| 本文件 | 运维纪律、备份提醒、报告机制（流程 SSOT） |
| `conda_clusterx_setup.md` | Conda / ClusterX 路径与配置（技术 SSOT） |
| `/wam-model/wangxuanxu/codex-home/AGENTS.md` | Agent 全局目录契约 + 指向本文件 |
| `/wangxuanxu/agent-exec-report/` | 时段报告落盘位置 |

---

## 5. 当前 Humanize 用户级默认配置

Humanize 框架代码、方法论建议、issue、PR 与 release 的默认写入/提交目标为
`Harold-Finchwxx/humanize-codex-qoder`。除非用户明确指定其他仓库，不得默认写入
上游仓库；上游仓库可作为只读参考。该规则同步约束 Humanize、Codex 与 Qoder。

自 2026-09-07 起，`/root/.config/humanize/config.json` 通过
`qoder_default_model` / `qoder_default_effort` 为所有 qoderclicn 角色提供通用缺省值，
当前为 `zhipu/cp/GLM-5.3-Flash:high`。不再使用模型锁；需要升级模型时通常只改这两个
键，也可用 role-specific 配置、环境变量或命令行参数有意覆盖。

解析顺序为命令行 > 环境变量 > role-specific 配置 > 通用缺省值 > 插件 fallback，
避免旧角色配置压过新缺省值。此配置与运行文件位于系统侧 `/root`，开发机重启、
迁移或插件重装前须保存镜像或备份；详细使用与覆盖优先级见
`codex_humanize_usage_zh.md`。

---

## 6. Humanize 7×24 通用启动器

- 源码项目：`$WX_WORKSPACE_ROOT/project/humanize24/`
- 持久命令：`/wangxuanxu/bin/humanize24`
- 运行状态：`/wangxuanxu/.local/state/humanize24/`（0600 JSON/marker，不含密钥）
- 使用文档：`/wangxuanxu/tricks-for-cluster/codex_humanize_usage_zh.md` §4.5

启动器动态解析当前 Git 根，只信任团队工作区 `project/` 树；为每个项目生成独立
tmux，并向 Codex 子进程注入项目根。它不修改 `/root` 配置、不永久导出项目变量、
不修改 Humanize RLCR state，也不承担开发机重启后的系统级自启动。

运行选择：长期、计划已确定、可信 Git 项目的 7×24 无人值守任务优先
`hmz24`（2026-12-05 起的全局安装入口，见 6.2 节；旧的 `humanize24` 仍可用）；交互、短任务、需求未稳定、陌生仓库或高风险操作优先原生 Humanize。
`gen-plan` / `refine-plan` 完成报告必须自动输出选择建议、实际项目/计划路径、命令及
参数；原生 RLCR 启动前必须提示当前是原生模式，但不得静默改用另一模式。

### 6.1 当前监督与报告契约（2026-08-27）

- 安装面为兼容入口加 13 个 package 运行模块；`status` 文本/JSON 来自同一分层
  model，`report` 可按 `Asia/Shanghai` 的 1200/1700/2100 硬槽确定性补生成。
- 当前真实 gate 固定为 `G1=BLOCKED`、`G2=FAIL`：自动 wake/action 禁用，待处理
  事件显示 `NEEDS_OPERATOR`，不得以 TUI/tmux/shared-hook 注入替代。
- wake budget 只统计窗口内尝试，cooldown 独立读取完整历史最后一次尝试；目前没有
  生产 consumer。`READY + next_allowed_at=now` 仅表示策略资格。
- watchdog 在 Codex child 退出至下次精确 session 恢复之间不 tick；停滞观察可能
  延迟，但重启 replay 与 event ID 去重保持幂等。`PHASE_READY` progress 可为 0。
- 报告发布会把已有目录收紧为 0700，适用于当前单用户个人根；未来多读取者须先
  重审权限。陌生日期目录文件保守保留，报告补生成不承担目录自愈。

### 6.2 hmz 全局安装入口与 `.bashrc` 自动启动（2026-12-05）

- `/wangxuanxu/bin/{hmz,hmz-personal,hmz24,hmz24-cn,hmsup}` 自 2026-12-05 14:28 UTC
  起指向全局安装：程序 `/wangxuanxu/.local/lib/hmz/0.3.0/`，状态
  `/wangxuanxu/.local/state/{hmz,hmsup}/`。原指向（旧测试安装）记在
  `/wangxuanxu/.local/state/hmz/activation.json`，`integrations/install_global.py deactivate`
  可切回。`humanize24` 入口不变。
- 旧测试安装于同日 15:11 UTC 退役：删除 `project/humanize-workflow-evolution/outputs/personal-runtime*`、
  该仓库的 `bin/` 与 397 个指向旧运行时的项目软链；该仓库的 `.venv` 只留作开发测试环境。
  删除前它的 `/root` 配置备份与历史运行记录各留了一份在 `/wangxuanxu/.local/state/` 下
  （`humanize-root-config-backups/`、`hmz-test-install-records-20261205.tar.gz`），都含凭据或会话内容。
- `/root/.bashrc` 末尾追加两行：一行注释，一行
  `[ -x /wangxuanxu/bin/hmsup ] && /wangxuanxu/bin/hmsup up --quiet`。它只在入口存在时
  执行，把 hmz 任务监督的 guard 拉起来；guard 已在运行时不输出任何内容。除此之外
  `.bashrc` 逐字节未变，重复执行安装命令不会重复添加。
- `/root/.qoder-cn/AGENTS.md` 增加"hmz 任务监督（强制）"一节：开发机重建后执行一次
  `hmsup up`；不要杀 guard、任务的 watcher，以及 `hmsup-*`、`hmz24*` 的 tmux 会话。
- 同步入口：`/wam-model/wangxuanxu/codex-home/AGENTS.md`（速查表与个人 PVC 目录清单）、
  `/wam-model/wangxuanxu/ENVIRONMENT.md`、`/wangxuanxu/tricks-for-cluster/hmz_personal_migration_zh.md`。
- **7×24 的建议改为 `hmz24`（2026-12-05，用户决定）。** `/root/.codex/AGENTS.md`、`/wangxuanxu/.codex/AGENTS.md`、`/wam-model/wangxuanxu/codex-home/AGENTS.md` 与本文件第 6 节里"长期、计划已确定、可信 Git 项目的 7×24 无人值守任务"的建议，由 `humanize24` 改为 `hmz24`；命令按 `hmz24` 的真实参数写（`start` 带 `--duration`，默认一天）。`humanize24` 仍可用，它的说明保留为旧入口的参考。`/root/.codex/AGENTS.md` 的改动在 `/root`，**待镜像保存**。
- **待镜像保存/生产备份**：`.bashrc`、`/root/.qoder-cn/AGENTS.md` 与 `/root/.codex/AGENTS.md` 的改动在 `/root`，
  开发机重建后可能丢失；全局安装本身与它的状态在个人 PVC，不受影响。没有保存镜像时，
  重建后要手动执行一次 `hmsup up`。

### 6.3 模型账号并发与限流时换账号（2026-12-08，用户决定）

适用于 hmz 任务（契约里的 `agents:`，或 `hmz24 start` 的 `--agent 角色=模型`），也适用于自己开的并行子智能体。

- **一个模型账号同时带的长在线角色尽量不超过 3 个**（建议，不是强制）。模型账号按 GLM、Kimi、Codex 各算一个。长在线角色指 builder 这种一次处理很久的角色，manager 也算；reviewer、regulator、auditor 这种问一句答一句的不算。同一个账号同时带得太多会被限流，限流时这个账号上的所有任务一起失败（12-08 六路并行子智能体都走 GLM，就是这样失败的）。
- **开任务前先看负载**：`hmsup load` 列出每个账号上正在运行的任务带了多少个 builder 和 manager，以及现在最空的账号；加 `--json` 给程序读。它只统计 hmsup 管的任务；自己在会话或 tmux 里开的 agent 不在其中，要自己另算。
- **manager 任务的 builder 数**等于它同时跑的子任务数（`--max-parallel`，默认 3）。manager 和 builder 在同一个账号、用默认值时，已经是 3 个 builder 加 1 个 manager；要压到 3 以内，把 manager 换到另一个账号，或把 `--max-parallel` 设成 2。
- **被限流时自主换账号**：报错里有 429、rate limit、too many requests 之类，就不要在同一个账号上反复重试，把该角色换到另一个账号的模型再跑，并在汇报里说明换过。自己开的并行子智能体同理，例如 `-m kimi-code/k3.1-pro`，或改用 `codex exec`。
- **各角色在三个账号上的写法**（`configured` 指 QoderCN 命令行的默认模型，现在是 `zhipu/glm5.4-cp`）：

  | 角色 | GLM | Codex | Kimi |
  |---|---|---|---|
  | builder | `qodercn-build/configured` | `codex/gpt-6.2-sol:medium` | `kimi/kimi-code/k3.1-pro:high`（只在 12-05 的迁移验收里用过） |
  | manager | `qodercn-consult/configured` | `codex/gpt-6.2-sol:medium` | 未实测 |
  | reviewer | `qodercn-review/configured` | `codex/gpt-6.1-sol:low` | 未实测 |
  | regulator、auditor | `qodercn-review/configured`、`qodercn-research/configured` | 未实测 | `kimi-native-acp/k3.1-pro` |

  “未实测”的格子不是不能用，是这几天没有在真实 hmz 任务里跑过；用之前先小跑一次。
- **hmsup 契约启动的任务被限流时会自己换账号**（2026-12-09 起，hmz 标签 `wx-switch-2-20261209T024416Z`，用三个探针任务在装入的版本上实测通过）：在契约里写上 `fallbacks:`（每个角色一组备用账号，按先后），任务因限流失败时 hmsup 把出问题的账号上的角色换到下一个备用账号，自己重新启动，并发一条通知。同一种 agent 工具内换账号（例如 QoderCN 上从 GLM 到 Kimi）时从保存的断点接着跑；换到另一种工具（例如到 Codex）时是从头启动，单独跑的循环（`rlcr2`、`rlcr2-dual`）要在 `params` 里写 `adopt: true` 才会接着原来的循环做，manager 管的项目不用写。每个角色最多换的次数等于它备用账号的个数。写法、怎么判断、边界，见 hmz 项目的 `docs/generic-7x24-supervisor.md` 第 29 节。
- hmz24 那条路不换账号：任务因限流失败后，是 agent 按这一条改角色模型再启动。
- **待镜像保存/生产备份**：`/root/.qoder-cn/AGENTS.md` 与 `/root/.codex/AGENTS.md` 里新增的这一节在 `/root`，开发机重建后可能丢失。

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

## 2026-10-21 RoboAtom 网站 Humanize 首次信任配置

- 为新目录 `/wam-model/wangxuanxu/project/roboatom-project-page` 启动 `humanize24-cn` 时，经目录信任确认在 `/root/.codex/domestic.config.toml` 写入该项目的 `trust_level = "trusted"`。
- 审阅已安装的 Humanize Stop hook 与 Ponytail SessionStart/UserPromptSubmit/SubagentStart hooks 后，Codex 更新了 `/root/.codex/config.toml` 和 `domestic.config.toml` 中对应的 `trusted_hash`；未修改 hook 脚本、模型、代理或框架默认配置。
- **待镜像保存/生产备份**：上述信任配置位于系统侧 `/root/.codex`，开发机重启或迁移前须保存镜像或备份，避免重复信任确认或 hooks 不运行。

## 2026-10-21 飞书 CLI 使用提醒

- 已在 Codex `/root/.codex/AGENTS.md`、QoderCN `/root/.qoder-cn/AGENTS.md` 各新增 3 条飞书 CLI 提醒，并同步 `/wangxuanxu` 下对应持久副本、团队规则和环境入口；沿用现有授权，未改凭证。飞书链接优先用 `lark-cli`，先读对应 `lark-*` 技能，读取文档显式使用 `--as user`。
- 当前会话已成功读取用户提供的 wiki 文档目录（`ok: true`、`identity: user`、revision 153）；未验证新会话自动采纳规则。系统侧指令文件变更需保存镜像或生产备份；PVC 副本已同步。


## 2026-10-26：2-System-Harness 首次信任

- 用户授权新建双系统 harness 并使用 humanize24。新项目位于工作区 project/2-System-Harness，启动 --plan plan.md --max 99 --detach，qoder 项目配置 full GLM-5.3 high。
- 首次 Codex 启动确认项目目录信任，自动在 /root/.codex/config.toml 写入该项目 trusted 条目；未修改全局模型、代理、hooks 或集群配置。
- 待镜像保存/生产备份：该系统侧信任记录应随镜像/配置保存；源码、计划与进度已在团队持久卷。


## 2026-10-27：阿里云 4090 连接与 OSS 中转本地准备

已按用户授权建立独立项目 `$WX_WORKSPACE_ROOT/aliyun4090-bridge/`，客户端与专用 SSH 密钥持久化到个人 PVC，详见 `aliyun4090_bridge_setup.md`。未修改系统盘、全局 SSH 或 ClusterX；无需新增镜像保存提醒。当前仅本地自检通过，云端 SSH/GPU、OSS 双向读写和双端挂载尚未执行；缺实例/Bucket/凭据路径，当前容器亦无 FUSE 设备及 CAP_SYS_ADMIN。不得将本地准备报告为已连接。


## 2026-10-28：阿里云4090 Skill与PAI CLI

用户授权将已验证DSW/OSS流程制成skill并检索命令行生命周期。已安装`aliyun4090`：PVC正文`/wangxuanxu/.codex/skills/aliyun4090/`，系统发现软链`/root/.codex/skills/aliyun4090`；项目源码在工作区aliyun4090-bridge/skills/。官方PAI CLI在个人PVC，pai-wx薄启动器复用既有个人凭据且不输出密钥，未改全局代理、系统Python、ClusterX或业务环境。

已实测查询和网关普通命令，创建/挂载/DLC模板仅dry-run和只读预检；DLC预检incomplete，DSW内API CLI无凭据，网关exit7场景超时，严格退出码仍用SSH。详见个人aliyun4090_bridge_setup.md及项目docs/cli-lifecycle-research.md。**待镜像保存/生产备份**：此次系统侧skill发现软链；正文/工具/私有配置已在持久卷，可重建入口。


## 2026-10-28：阿里云真实创建与提交任务全流程通过

用户要求先完成真实闭环再固化skill。本轮真实创建1GPU DSW dsw-fko9xy347o3e6ss100、平台CPFS/OSS RW挂载、SSH及GPU计算、从DSW内提交1GPU DLC dlca5972jrdq8bys，1/1Pod Succeeded、退出码0及CPFS/OSS结果哈希验收全部通过。测试DSW已Stopped，原2卡实例未变。证据在项目outputs/e2e/20261028T090113Z-1e618f/acceptance.json。skill已在成功后修订并同步，4项测试通过；无新增系统配置，既有系统发现入口仍需按先前提醒备份。

## 飞书 CLI 参考入口（2026-10-28）

涉及飞书业务，先查 `/wangxuanxu/tricks-for-cluster/lark_cli_usage_zh.md`，再读对应技能与 reference。官方中文 README 原文快照、许可证及来源/哈希保存在同目录 `lark-cli-official/`；以本机 `--help` / `schema` 为参数依据。工作区和个人 PVC、系统侧 Codex AGENTS.md 已同步查阅要求，ENVIRONMENT.md 已加入口。仅保存必要访问摘要，不落盘群聊全文或凭据。

本次修改 `/root/.codex/AGENTS.md`，需保存镜像/生产备份；持久规则副本在 `/wangxuanxu/.codex/AGENTS.md`。未更改登录授权或发送飞书消息。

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

### 2026-11-28：原生审查的Kimi国内通道恢复

用户授权GLM到期后热替换Kimi K3.1-Pro high。Kimi用量ACTIVE与国内Responses真实推理成功，旧Qoder自定义401和原生403不代表Kimi套餐失效。通过官方/model向导新建明确国内Responses同型号入口，先验证Qoder小请求，再实际完成1843.456秒完整high审查，原生框架自动推进，未手改轮数/取消。既有全局默认选择已用官方菜单恢复，项目/会话显式审查入口单独保留；未手编BYOK、凭据未入项目/日志/云，私有设置权限0600。详细步骤见codex_qoder_auth_and_review_troubleshoot.md对应日期节。

**待镜像保存/生产备份**：专用Qoder入口配置位于/root系统侧，迁移或重启前请保存镜像或按既有凭据安全方式备份；不可把明文凭据写入本报告、团队盘或Git。个人PVC已有无秘密排障说明，任务不因此暂停。

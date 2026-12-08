# 通过飞书和 agent 对话：`wx-feishu`

> **它是什么**：一个命令行工具，任何能在终端里执行命令的 agent（QoderCN、Codex、Claude Code、脚本）都能用，通过你的个人飞书和你双向交流：任务做完时告诉你；需要你决定时把问题发给你、读你的回复。
>
> **它不是什么**：它和 hmz 的通知是两回事。hmz 的通知是自动流程**单方面报事**（`docs/wx-workflows.md` 3.9）；这里是**你和某个正在干活的 agent 之间的对话**。两边各用各的群：hmz 的通知在「hmz 通知」群，这个工具在「agent 对话」群。

- 源码：`wx_feishu.py`；测试：`test_wx_feishu.py`（`python3 -m pytest -q test_wx_feishu.py`）。
- 入口：`/wangxuanxu/bin/wx-feishu`。
- 记下的东西：`/wangxuanxu/.local/state/wx-feishu/`（只有本用户能读）：`config.json`（群、发送身份、lark-cli 的配置目录）、`asks.jsonl`（每个问题和它的答复）、`sent.jsonl`（什么时候发过什么）。**凭据不在这里**，在 lark-cli 自己的配置目录里。

## 怎么用

```bash
wx-feishu tell "任务做完了：……" --from 项目名          # 只发，不等
wx-feishu ask "要不要顺便把测试也补上？" --choices "补上|先不补" --wait 2h --from 项目名
                                                       # 发出去，等你在飞书里回复；最多等 2 小时
wx-feishu check        # 有没有新的回复或留言（不等待）
wx-feishu last         # 最近读到的一条回复的全文
wx-feishu inbox        # 你主动发来的留言（不回答任何问题的那些）
wx-feishu pending      # 还等着回复的问题
```

`ask` 把你的原话打印出来，答复对应某个选项时再加一行「（对应选项：……）」；退出码 0 是等到了，3 是没等到，2 是没发出去。`--wait` 可以写 `600`、`15m`、`2h`；`--no-wait` 只发不等。正文可以给 `--file 路径`，或者从标准输入读。

## 你怎么回复

- **在问题那条消息下回复**（长按或右键 → 回复，即“话题”）：一定是回答那个问题。
- **直接在群里回复**：算作回答**最近一个**发出去的问题。
- 同时有多个问题在等回复时，请在各自的话题里回复，这样不会串。
- 每条回复被读到时，机器人会在原处回一句「已收到你的回复，agent 接着处理。」，你就知道它读到了。

## 什么时候会自动提醒你（agent 所在会话的钩子）

一轮会话结束时，如果下面三条都成立，钩子会把 agent 的最后一条回复发到飞书：

1. 这一轮里 agent 自己没有用 `wx-feishu` 发过消息（已经发过就不重复）；
2. 没有人开着这个会话所在的终端（按 tmux 自己的“是否有人接入”算）；
3. 这一轮不短于 2 分钟（随口一问不值得发一条）。

有一条例外：**被你在飞书里的回复唤醒的那一轮**不受上面三条限制，它的结果一定发回去——你在等这个结果。

发出之后钩子会**再听 30 分钟**：你在这条消息下回复，agent 会被唤醒，先执行 `wx-feishu last` 读到你的回复全文，再照着做。过了 30 分钟，你的话留在这个工具的账本里：你下次在终端里给这个会话任何提示时，它会自动被带进上下文；agent 也可以随时 `wx-feishu check`。

由框架托管的会话（hmz 的 builder、监督者等）不受这个钩子影响，它们有自己的通知。

**`tell` 和 `ask` 也拒绝在框架托管的会话里用**：环境里有 hmz 的标记（`HUMANIZE_HOME`、`HUMANIZE_PERSONALIZED`），或者当前目录里有一个还在跑的 RLCR 循环（`.hmz/rlcr/*/state.md`、`.humanize/rlcr/*/state.md`）时，它不发，并在标准错误里说明原因；确实要发加 `--allow-framework`。原因：规则写在全局约束文档里，自动流程里的 agent 也读得到；2026-12-07 17:02 至 17:24 UTC 就有三个 hmz 循环里的 agent 照着它自己在群里问「要不要开 issue」并原地等回复，其中一个循环因此耗尽了时间预算。

## 给各个 agent 接线

**约束文档里的规则**（已写进五份：`/root/.qoder-cn/AGENTS.md`、`/root/.codex/AGENTS.md`、`/wangxuanxu/.codex/AGENTS.md`、`/wam-model/wangxuanxu/codex-home/AGENTS.md`、`/wangxuanxu/.claude/CLAUDE.md`）：

- 需要用户决定、授权、确认时：`wx-feishu ask "<问题>" --choices "甲|乙" --wait 2h --from <项目名>`。
- 任务完成、或中途有必须让用户知道的状态时：`wx-feishu tell "<内容>" --from <项目名>`。只在这两种时候发。
- 消息按 `HUMAN-FACING-OUTPUT.md` 写：先说现状和要不要用户做什么，不用行话。

**钩子**（会话结束时兜底）：

| agent | 配置位置 | 做了没有 |
|---|---|---|
| QoderCN | `/root/.qoder-cn/settings.json` 的 `hooks.Stop`（`asyncRewake`）和 `hooks.UserPromptSubmit` | 已做（2026-12-07 16:37 UTC；新开的会话生效），见下 |
| Codex | `~/.codex/config.toml` 顶层的 `notify = ["/wangxuanxu/bin/wx-feishu", "codex"]` | 已做（2026-12-07 16:46 UTC），见下 |
| Claude Code | `~/.claude/settings.json` 的 hooks | **没有装、没有实测**：这台机器上 Claude Code 跑不起来。处理程序 `wx-feishu claude` 写好了并过了离线测试，配置见下 |

QoderCN 的两段配置：

```jsonc
"Stop": [{"hooks": [{"type": "command",
  "command": "/wangxuanxu/bin/wx-feishu done --listen 1800",
  "asyncRewake": true,
  "rewakeSummary": "用户在飞书里回复了你刚完成的会话。执行 wx-feishu last 读取回复全文，然后照它的意思继续。",
  "timeout": 2100}]}],
"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "/wangxuanxu/bin/wx-feishu context", "timeout": 60}]}]
```

**Codex 的一段配置**（`/root/.codex/config.toml` 顶层，第一个 `[` 之前）：

```toml
notify = ["/wangxuanxu/bin/wx-feishu", "codex"]
```

Codex 每轮结束会带着这一轮的结果调用它。和 QoderCN 的不同：Codex 的通知里不说这一轮什么时候开始，所以「随口一问不提醒」改成了「同一个会话十分钟内已经发过就不再发」；Codex 自己还会起一个「给这轮起标题」的内部小轮次，按它的提示词开头（`Generate a concise, single-line task title`）和输出形状认出来，不通知。

**2026-12-08 起，在 tmux 里运行的 Codex 可以被飞书回复直接唤醒，不需要打开后台守护进程。** Codex 发出完成通知时，工具把当时的 tmux 套接字、窗格编号和窗格进程号记在这条通知自己的问题记录里；监听进程只使用同一条记录，绝不凭会话名去找一个窗格。收到回复后按下面的顺序处理：

1. 先用 `codex app-server daemon version` 只读查询后台守护进程。它在运行时，仍用原来的 `codex queue --thread ... --message ... --resume`，优先让 Codex 自己恢复会话；这个查询和排队命令都不会主动启动守护进程。
2. 守护进程不可用、而通知记录里有 tmux 窗格时，重新检查：套接字仍是记录的那个；窗格编号和窗格进程号都没变；窗格没有关闭；前台程序确实是 Codex。这台机器的 tmux 把 Codex 显示成 `node`，所以仅看进程名不够，还要核对前台进程组里实际运行的是 Codex。
3. 还必须同时满足：窗格不在复制等模式里，Codex 的全屏界面仍在，屏幕上能看出输入框是空的，并且没有 `esc to interrupt` 这个“正在生成”标志。正在生成、已有草稿、信任确认页或其他界面都不投递。
4. 全部通过才把回复交给 tmux：先删除终端控制序列，再用 `load-buffer` 和 `paste-buffer -p` 做括号粘贴，最后只发送固定的 `Enter` 键。多行文字仍是一条用户消息；回复正文绝不作为 `send-keys` 的参数，临时粘贴缓冲区随后删除。
5. 任何检查或投递失败，都退回原来的 `codex queue --resume`。当前没有守护进程时，消息会明确说明“已排队，但正在运行的终端没有被唤醒”，不把排队说成已经接着工作。

在 tmux 外启动的 Codex 没有窗格可记录，仍只能排队。需要你决定的事，Codex 的 agent 也应该继续用 `ask` 原地等你，而不是依赖完成通知后的监听。

**Claude Code 的一段配置**（没有装，等能实测时再装）：

```jsonc
"Stop": [{"hooks": [{"type": "command", "command": "/wangxuanxu/bin/wx-feishu claude --listen 1800", "timeout": 2100}]}]
```

它从 Claude Code 的会话记录里取这一轮最后的话，用 Claude Code 自己的 `decision: block` 把你的回复带回去。

想让某个会话不用钩子：在那个会话里设 `WX_FEISHU_HOOKS=0`。

## 试过的

- 离线：`test_wx_feishu.py` 的 61 项，用内存里的一个群和假 tmux 把发、等、读、认领、排队、直接投递及各种拒绝分支都走了一遍；2026-12-08 全部通过。
- 真实（2026-12-07 16:19 至 16:35 UTC，都在「agent 对话」群）：`inbox` 读到了用户亲手回的「1」；`tell`、`ask`（等到了话题里的回复并回「已收到」）各一次。
- 真实的会话（QoderCN，一个没有人接入的 tmux 会话）：agent 答完「收到」后，钩子发出完成通知；模拟用户在话题里回复「请再回复四个字：明白了」，agent 被唤醒，读到全文，答了「明白了」。无人值守的 `-p` 方式也试过，同样被唤醒。
- Codex（2026-12-07 16:47 至 16:56 UTC）：无人接入的 `codex exec` 和终端里的 Codex 各试了一次，完成通知发出，内部起标题的小轮次被过滤（第一版漏了它，发过一条 `{"title":"确认收悉"}`，已修）；模拟的回复被读到了，`codex queue --resume` 回答「已排队，但没法恢复会话」。
- Codex 的真实 tmux 终端（2026-12-08，Codex 0.174.0）：在实验者自己创建的 tmux 套接字和临时工作目录里启动终端界面。两行样例回复直接交给投递函数后，界面把它们显示成一条用户消息，并回答「真实投递成功」。另一次短任务确认了生成中会显示 `esc to interrupt`，这就是拒绝投递的依据之一。这次实测的是“投递函数到真实 Codex 终端”，**没有从真实飞书账号发送回复，也没有实测飞书到监听进程再到终端的完整链路**。实验 Codex 和实验 tmux 服务器已清理。
- 没有试过的：Claude Code 的钩子（程序写好了，这台机器上跑不起来）；一条回复带图片；同时有两个以上问题在等回复时在群里直接回复（按规则会归到最近那个问题，没有在真实群里试）。

## 怎么试

```bash
python3 -m pytest -q test_wx_feishu.py        # 离线：一个活在内存里的群
wx-feishu ask "工具联调：收到请回复。" --choices "可以了|还有问题" --wait 3m   # 真实：在飞书里回复它
```

## 怎么实现的（要紧的几处）

- 发和读都走 `lark-cli`，以机器人的身份（凭证由应用自动获取，不过期）。读群消息用 `+chat-messages-list`：问题那条消息上带着它的 `thread_replies`，话题里的回复从那里读；群里的消息按 `message_position` 排序，晚于某个问题的就是它之后的回复。
- 每个问题的位置和答复记在 `asks.jsonl`，按问题的 id 合并、整份替换地写。Codex 的完成通知如果在 tmux 里发出，还会在这条问题记录里保存 `tmux.socket`、`tmux.pane` 和 `tmux.pane_pid`；普通 `ask` 也记录自己发起时的这三个值。没有 tmux 环境就没有这项记录。
- Codex 的监听进程先只读探测守护进程，再决定走原来的恢复路径还是 tmux 投递。投递前重新读取窗格状态，不能用记录本身代替当前检查；投递成功后不再排队，避免同一回复出现两次。
- 钩子从标准输入读 agent 宿主给它的这一轮信息（开始时间、这一轮的标题、agent 的最后一条回复）；没读到就什么都不做，绝不打扰会话。钩子的标准输出必须是空或 JSON，所以给 agent 的提示写在标准错误里，并用退出码 2 表示“把它叫醒”。

## 已知的边界

- Codex 在 tmux 外运行、窗格已关闭或编号被另一个窗格替代、前台已经不是 Codex 时，不能从飞书唤醒正在运行的终端；回复只会按原路径排队。
- 回复到达时 Codex 正在生成、等待命令结束、显示信任确认页、处于复制模式，或者输入框里已有草稿时，不会注入文字。当前也不会等它空闲后自动重试；这次回复只排队，需要到终端继续，或者等下一轮通知后再回复。
- 完成通知后的监听默认只有 30 分钟。监听退出后，回复仍留在账本里，但不会投递到终端。
- tmux 状态检查和实际粘贴是两个相继发生的步骤，中间存在极短间隙；如果界面恰好在这个间隙里改变，当前办法无法保证检查和粘贴是不可分割的一步。
- 这台机器的全局配置仍然是 `features.daemon_auto_start = false`。本次没有改配置、没有启动守护进程，也没有实测守护进程存在时的恢复结果；`codex queue` 返回成功本身不等于恢复成功。
- `ask` 会让 agent 的那一轮停在那里等你（最多 `--wait`）。等不到时它如实报告，问题留在账本里。
- 机器人读到的是文字；图片、文件不处理。
- 这个机器人是“王炫绪的飞书 CLI（集群开发机）”这个应用；所有 agent 共用它一个身份，消息末尾的「来自」区分是谁发的。

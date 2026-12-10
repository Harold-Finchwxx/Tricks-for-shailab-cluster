# hmz 个性化并行环境（2026-11-27）

本机新增独立 hmz 0.3.0 环境与 `hmz`、`hmz-personal`、`hmz24`、`hmz24-cn` 入口，命令位于个人PVC bin，源码与依赖位于 `$WX_WORKSPACE_ROOT/project/humanize-workflow-evolution`。原 Humanize、humanize24、Codex/Qoder/Kimi 配置及原会话继续使用原路径，不自动转换活动旧循环。最终核对确认原命令存在、可执行且解析在PRIVATE之外；04:13检查时manifest覆盖配置与代码无意外变化，但缺少所有原二进制历史字节基线，不宣称全部原文件逐字节未变。

详见该项目 `docs/hmz-personal-usage.md`、`docs/migration-acceptance.md`、`plan.md`、`progress.md`，测试结果以实时验收表为准；完整Kimi小任务已于2026-11-27 04:32:24 UTC到completed/complete；证据见项目outputs/final-verification.json。

已验证Codex实现＋Qoder独立review＋最终审查＋Finalize完整小任务，以及暂停、精确取消、断后接管、持久日志和预算不重置。17份独立Codex profile已配置预检；Kimi执行前guard及完整实现、Qoder外审、最终代码审查、Finalize均通过（epic 20261127T042635.723Z-0f39fc）。冻结回归142项、28子断言通过，8.67秒。当前并行入口是可回滚候选，不是所有旧状态/CLI交互命令均已原生等价。

新项目可执行：

```bash
hmz --version
hmz24 doctor --project "$PWD"
hmz24 start --project "$PWD" --plan docs/plan.md --duration 86400 --detach
hmz24 status --project "$PWD"
```

旧任务继续用原humanize24。禁止在同项目同时启动新旧活动循环。新框架使用独立HUMANIZE_HOME与TMPDIR，保留旧`.humanize`，不会借自动改名挪走旧状态。ACP和嵌套selector的费用/token计量有限，时间预算必须保留。测试全部关闭重置卡兑换；正式守护沿用原套餐账本，Kimi等无卡路线仅报告。

本次新环境、入口和备份均位于团队工作区或个人PVC；新旧入口当前路由已分别核对。私人备份/认证副本/会话日志在项目`outputs/personal-runtime`，禁止提交或分享整个目录。未来升级hmz须重新验证私有driver；当前固定0.3.0。**全局安装新版hmz成功后必须接入与workflow无关的通用7×24监督**（hmz原生不提供自动触发恢复、运行级重启与熔断、业务完成判定），通过五项验收才能称"全局安装成功"，仅hmz可用只能称"hmz已安装"；方案见项目`humanize-workflow-evolution/docs/generic-7x24-supervisor.md`（2026-12-04，实现进度见该项目`progress.md`）。

04:13只读核对见项目 `outputs/final-source-integrity.json`：10批manifest基线覆盖230源，三项auth/cache变化仅按路径分类，未验证原因。04:33最终 `outputs/final-source-recheck.json` 另发现一项未归因`.bashrc`代理赋值变化；本case工具记录无关联，已保留未回滚，当前Codex出口复验通过。不宣称所有原配置字节均未变化。PRIVATE根目录为0700，备份文件0600、备份批次及保护根0700；复制模板目录存在0755例外，复制代码和部分CLI生成文件也非全部0600/0700，但均受PRIVATE根有效隔离，未发现组或其他用户可写项。勿据此分享整个私人目录。

Kimi保存故障确证为state.json.tmp.<PID>.<8hex>原子写副本的复制竞态；定点过滤和最多3秒提交稳定性等待后，真实keep/fork状态与wire哈希检查通过（9.712秒），继而完整业务完成。此前index marker过滤未修复真实根因，负结果保留。未执行7天连续soak或17个provider逐个实调；旧sessions/receipt不强制转换，ACP/selector费用计量限制不变。

04:13完整性检查记录3项鉴权/缓存变化；最终04:33复核新增1项未归因的`.bashrc`代理配置变化。本case工具日志未发现关联，尚未证明变化来自何处；该变化已保留并单列，不归为鉴权/缓存，也不影响已证Kimi业务终态。见项目`outputs/final-source-recheck.json`。

## 扩展测试（2026-11-27）

17配置实尝试/15通过，用户确认Qwen暂无API，旧Moonshot开放平台不等于Kimi Code订阅，原401历史保留不追问key。Codex Kimi订阅、原生CLI登录及新版QoderCN Kimi模型均已通过；Qoder私有config-dir只更换Kimi key并复用已有效的Codex订阅凭据，原root settings哈希未变。目录/文件700/600，其他用户路径原位链接，显式用户配置优先。

本轮候选187项回归通过、48子断言；token统计已补Kimi main turn，USD未知、token阈值可超调；MCP/随机PNG通路已实证，未实现高级能力仍列不支持。七日基线与每日三后端日检持续托管，11月27日04:54UTC至12月4日04:54UTC，未满期不报通过；旧固定基线与新修补候选版本区分记录。详见项目docs/extended-validation-results.md、docs/soak-seven-day.md及outputs/extended-validation/verification.json。

## 当前候选完整复跑补证（2026-11-27 07:45 UTC）

后续兼容补丁后的冻结候选又完成一轮完整RLCR：Codex gpt-6.1-sol:medium实现/Finalize，QoderCN GLM-5.3-Flash两道独立review，7固定测试通过，plan/test与28个候选源码SHA未变，Git clean，supervisor completed/complete，epic567c78 done。详见项目docs/final-candidate-rlcr-test.md和outputs/extended-validation/final-rlcr/results.json。七日耐久与每日三后端日检继续；未把这次小任务视为七天连续开发验证。

## Kimi当前兼容候选完整复跑（2026-11-27 08:00 UTC）

Kimi Code k3.1-pro:high实现/Finalize＋QoderCN GLM-5.3-Flash两道独立评审完整通过，epicaa5694，626.003秒、1实现轮、无监督器恢复重试。同一组7固定测试外层独立全过，plan/test及28源码SHA未变，Git clean、completed/complete。见项目docs/kimi-final-candidate-rlcr-test.md与outputs/extended-validation/kimi-final-rlcr/results.json。旧失败历史保留；七日任务继续且尚未满期。

## 新旧对比详细指南与可视化（2026-11-27）

项目docs/current-hmz-vs-humanize24.md已扩成18节中文指南；docs/assets/hmz-comparison/demo.html可单独离线打开，另有3张SVG、截图与约42秒字幕demo.webm，均明确为机制示意。34项展示/文档检查通过，含桌面/手机、交互、命令语法、离线独立使用、图像及视频解码。核对证据outputs/docs-comparison/verification.json。本轮无真实模型调用/源码修改，七日耐久继续。

## 自定义角色上手/手册（2026-11-27）

项目docs/hmz-roles-quickstart.md与hmz-roles-manual.md（22节）已交付；examples/custom-workflows提供两角色/三角色有界返修教学flow，官方fake检查38项通过，无真实调用。docs/assets/hmz-roles/explorer.html可单独离线查看角色/模型/能力映射，另有两SVG与预览图，43项浏览器/文档检查通过。真实Qoder builder反向组合和沙箱强度未实测，非个人RLCR替代品；源码与七日任务不改。

## 通用监督器hmsup与hmz24改造（2026-12-04）

`hmz24`的命令和参数不变，内部监督逻辑（跟随精确epic、重试与熔断、用量记账、完成判定）改调与workflow无关的`hmsup`。给长跑任务配guard的方法：`hmsup up --root <私有根>/supervision --json`，可重复执行；它启动的guard会在watcher死后按任务状态里记下的命令重新拉起。机器重建后执行同一条命令即可，时间预算会自动扣除停机时长。任务状态现在位于`<私有根>/supervision/<项目键16>/rlcr/`；`hmz24 status`里原`supervisor_pid`改名为`watcher_pid`，watcher被替换过的任务其`result`为空，完成与否以`.hmz/rlcr/<循环>/complete-state.md`为准。七日soak终态为failed（业务证据完整，唯一不满足的是监督器未报completed），不重跑。未做：真实模型下的新hmz24、全局安装的安装命令。**接手这个任务先读项目根目录的`HANDOFF.md`**（2026-12-04写，含已完成、未完成、待你决定的事项和操作陷阱）。详见项目`docs/generic-7x24-supervisor.md`第15、19、20节。

## 全局安装（2026-12-05，已安装并切换入口）

hmz 0.3.0 与个人层已按版本装到个人PVC，不再依赖团队盘上的项目`.venv`。标签`global-install-20261205T134714Z`（提交`8083dac`）。

- 程序：`/wangxuanxu/.local/lib/hmz/0.3.0/`（venv、标签上的个人层代码、借用的旧Humanize文件、7个skill、五个入口脚本`entries/`、`deployment.json`、`INSTALL.json`）。
- 状态：`/wangxuanxu/.local/state/hmz/`（home：设置、epic、会话、Qoder私有配置）与`/wangxuanxu/.local/state/hmsup/`（任务监督状态）。daemon套接字在`/tmp/hmz-p-…`，本机盘，重建即失，入口会自建。
- 恢复=全新clone加一条命令：`git clone`私有仓库`Harold-Finchwxx/hmz-personal`并检出到标签，然后`/wangxuanxu/miniconda3/bin/python3.14 integrations/install_global.py install --tag <标签>`。从GitHub全新clone的恢复演练已通过（含三份不调用模型的真实e2e）；真实模型在新布局上的RLCR已通过（epic`…748e99`，640.7秒，0.298美元）。
- 机器重建后执行一次`hmsup up`，guard会为每个进行中的任务拉起watcher。`/root/.bashrc`末尾已加一行自动执行它（在`/root`，需保存镜像才留得下来）。

**入口已于2026-12-05 14:28 UTC切换**：`/wangxuanxu/bin/{hmz,hmz-personal,hmz24,hmz24-cn,hmsup}`指向全局安装，日常直接用`hmz`、`hmz24`、`hmsup`即可。切换前各入口的指向（旧测试安装）记在`/wangxuanxu/.local/state/hmz/activation.json`，切回用`… install_global.py deactivate`。guard由`hmsup up`启动，常驻在tmux会话`hmsup-<键>-guard`里，`hmsup status`查看。

旧测试安装已于2026-12-05 15:11 UTC删除（`outputs/personal-runtime*`、本仓库`bin/`、397个指向旧运行时的项目软链、`/tmp`下它的两个daemon目录）；本仓库`.venv`只留作开发测试环境，不要再运行`personalize.py install`/`activate`。删除前留了两份底，都在`/wangxuanxu/.local/state/`下：`humanize-root-config-backups/`（旧安装对`/root`配置的10份快照，1924个文件逐一校验）与`hmz-test-install-records-20261205.tar.gz`（93个epic的历史运行记录，2531个条目解开回比）。两份都含凭据或会话内容，`0700`/`0600`，不需要时可以删除。

新安装不是旧测试安装的搬家：humanize24库取生产快照（配额阈值默认1%，旧安装冻结在2%）、旧运行时的`qoder-cli.sh`取当前`/root`下的版本、默认builder取当前Codex配置（`gpt-6.2-sol`）、tmux会话名带`hmz24-alt-`前缀。经QoderCN用`kimi-code/`模型的私有配置已带入`/wangxuanxu/.local/state/hmz/qoder-kimi-code-config/`，这条路线在新布局下尚未真实调用。四份agent文档里"7×24优先`humanize24`"的建议已于同日改为`hmz24`。逐条见项目`docs/generic-7x24-supervisor.md`第21节。

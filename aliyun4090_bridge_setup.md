# 阿里云 4090 连接与 OSS 中转准备

2026-10-27：用户授权配置当前集群到阿里云 4090 的连接，供 RoboDojo 仿真评测使用。
项目：`$WX_WORKSPACE_ROOT/aliyun4090-bridge/`，恢复上下文先读其 `plan.md` / `progress.md`。

已安装持久客户端 `/wangxuanxu/bin/{proxyclient,ossutil,rclone}`，实际二进制在 `/wangxuanxu/.local/lib/`；专用密钥在 `/wangxuanxu/.config/aliyun4090/`，未写系统盘、全局 SSH config 或 ClusterX 配置，不新增镜像保存要求。
本地自检通过，证据在项目 `docs/verification.json`。没有真实 SSH 或 OSS 双向成功证据；尚缺目标实例/地域、Bucket/前缀和受保护凭据路径。
当前容器缺少 FUSE 设备及 CAP_SYS_ADMIN；双端挂载未完成，API 传输与目录挂载须分别验收。云端代码/环境/仿真运行目录用 CPFS/NAS，OSS 用作中转，具体挂载以实况核验。
旧 3090 文档仅作流程参考，不能据此指定 4090 卡型、地域、资源组或路径。项目 README 有详细步骤、文档来源、公钥及不含真实凭据的模板。

2026-10-28 更新：用户已创建 DSW，公网入口 123.57.187.96:914；已写个人 PVC 0600 真实 SSH config（未改全局配置）。当前集群 SSH 实测超时，未进入认证，证据见项目 docs/ssh-connection-20261028.json；下一步核查实例 sshd、安全组入站22 和对应 DNAT。OSS 尚未验证。

2026-10-28 ProxyClient 更新：用户无安全组管理权限，指定切换官方代理。个人PVC ssh-proxy.conf已生成，别名aliyun4090-proxy，待proxyclient.yaml个人PAI凭据；需paidsw:GetToken。未认证、未连通，不再以安全组修改为当前前置任务。

2026-10-28 已连通：ProxyClient需TOML（已将用户YAML配置在受保护目录转换为proxyclient.toml），并在ProxyCommand内清除代理变量。真实SSH成功，2张RTX4090/580.95.05/46068MiB已核实，CPFS挂载正常；命令 `ssh -F /wangxuanxu/.config/aliyun4090/ssh-proxy.conf aliyun4090-proxy`。凭据未打印、全局代理未变。OSS Bucket/前缀仍缺，DSW无/dev/fuse，尚未完成双端挂载或仿真。

2026-10-28 OSS预检：PT公网rclone配置已写个人0700目录中的0600文件rclone.conf；未输出密钥。ListBuckets收到403缺少oss:ListBuckets，待mentor提供精确Bucket/前缀再测，不据此认定指定桶不可用；证据在项目docs/oss-discovery-20261028.json。

2026-10-28 OSS已验收：PAI数据集d-hyci5v0550wi3vt1ki(wangxuanxu-oss)真实映射为oss://pjlab-bjpai-sim/wangxuanxu/，不是以数据集ID命名的目录。PT公网、DSW内网双向小文件与SHA256/nonce验证全部通过。DSW客户端在个人CPFS .local/lib/aliyun4090/rclone，配置在个人.config/aliyun4090/rclone.conf(0600)。操作说明见项目docs/oss-access.md，脱敏配置configs/storage.json，实测证据docs/oss-roundtrip-20261028.json。两端无/dev/fuse，目录挂载和仿真尚未执行。

## 2026-10-28 Skill与官方命令行入口

已制作/安装aliyun4090 skill，项目源码`$WX_WORKSPACE_ROOT/aliyun4090-bridge/skills/aliyun4090/`，PVC副本`/wangxuanxu/.codex/skills/aliyun4090/`，系统发现软链`/root/.codex/skills/aliyun4090`。入口可用`$aliyun4090`；安装副本与源码校验一致，格式与启动器3项单测通过。**待镜像保存/备份**：仅系统侧发现软链，正文与客户端均持久化。

官方PAI CLI下载链接现提供v1.1.0，二进制`/wangxuanxu/.local/lib/pai-cli/pai`，入口`/wangxuanxu/bin/pai`。`/wangxuanxu/bin/pai-wx`指向skill薄启动器，仅读现有0600个人PAI TOML，子进程环境传递并局部清代理；不把密钥加进argv或再写配置。PT端实例/数据集查询和网关短命令实测通过。创建DSW、更新挂载及DLC请求模板仅dry-run，DLC预检incomplete(5pass/1unknown/6not_checked)，未执行写API。

当前实例实况以GetInstance为准：smartbot-newdriver配额quotavrcw0b3iw7c，2GPU/32CPU/200GB，py312/cu130镜像。网关exec显式exit7测试超时，严格退出码用已验收SSH；DSW内CLI已安装但无运行时PAI凭据，不能直接提交，优先PT提交。详细报告及证据见项目docs/cli-lifecycle-research.md和cli-capabilities-20261028.json。

## 2026-10-28 真实全流程验收完成（取代此前仅dry-run状态）

运行20261028T090113Z-1e618f：真实CreateInstance dsw-fko9xy347o3e6ss100，1GPU/14CPU/100Gi/16Gi共享内存、less_8GPU配额quota1r947pmazvk、官方PyTorch2.3.1/CUDA12.1。新实例CPFS/OSS平台RW挂载、ProxyClient SSH及GPU计算通过。
从新DSW主机内真实提交DLC dlca5972jrdq8bys，1/1Pod Succeeded、CPFS退出码0、GPU计算正确；PT下载OSS两阶段结果，与CPFS SHA256及run_id/nonce/seed哈希全部一致。个人API凭据仅经SSH stdin进入提交子进程env，不落盘/不进argv/不进DLC环境。
测试DSW已Stopped释放GPU，原2卡dsw-98z3xq42esaia78w03仍Running且配置未变。主证据为项目outputs/e2e/20261028T090113Z-1e618f/acceptance.json(status PASS, cleanup_verified true)。
成功后已修订并同步aliyun4090 skill，新增e2e-verified参考和GPU验收脚本，7个必要文件；格式及4项测试通过。原2卡追加OSS的UpdateInstance/重启、PT文件系统挂载和RoboDojo仿真未执行。没有新的系统盘配置变更，原skill入口备份提醒仍适用。

## 2026-10-29 本人任务默认最高优先级

按用户要求，`pai-wx` 对本人DSW创建、DLC提交/重提交默认使用优先级9（官方定义1最低、9最高）。普通请求自动补 `--priority 9`；DSW `--body-json` 自动补 `--override Priority=9`。当次显式优先级不覆盖。项目两份模板均显式 `Priority: 9`，直接使用原生CLI时也须在参数或body中设置9。

skill源码和持久安装副本已同步。7项单测、skill格式检查及DSW/DLC dry-run通过；缺失Priority可自动添加，显式覆盖保持用户值。本次未提交真实新任务。

# DSW 闲置关机、环境保存与有限保活

核实日期：2026-10-29。[用户提供的策略截图](<../屏幕截图 2026-10-29 103004.png>)及真实CLI shutdown-policy都显示本项目新实例继承工作空间规则：
`IdleDuration > 480 min AND CpuUtilization <= 5% AND MemoryUtilization <= 10% AND GpuUtilization <= 10%`。
这是四项同时成立的条件。SSH连接、终端心跳、屏幕常亮不能保证避开资源利用率判定。排队不是运行，当前IdleDuration=-1不能当作豁免。规则可能变化，应重新查询：

```bash
pai-wx dsw instance shutdown-policy <自己的实例ID> -o json
```

[官方闲置关机说明](https://help.aliyun.com/zh/pai/dsw-idle-and-timed-shutdown)：工作空间管理员统一设置策略；长期关键实例可按名称/优先级配置排除。自动关机停止实例、释放算力，并非删除实例；不能把关机当作持久备份。

## 必须分开保存两种镜像与数据

1. 代码、配置、Python依赖、模型账本、日志、检查点：放本人CPFS，必要产物同步本人OSS。不得把凭据放入备份镜像或公开仓库。
2. **DinD子容器镜像**：官方明确重启DSW后子容器运行数据及构建镜像会丢失，云盘开启也一样。及时`docker save`到本人CPFS/OSS，再启动时`docker load`；此项不同于主DSW镜像。
3. **DSW主环境镜像**：需要同地域、本人可写的ACR私有仓库URL和Running实例；`pai-wx dsw snapshot create <ID> --image-url <私有仓库:唯一tag> --name <唯一名称>`，保存返回snapshot ID，用get/wait确认终态，不只看创建请求成功。不覆盖已有tag，不改他人仓库权限。挂载CPFS/OSS数据仍需单独持久保存。当前HexaShell沿用官方Isaac主镜像、依赖在个人CPFS；用户截图已授权企业ACR `pj4090acr` / 命名空间 `pj4090` / 个人仓库 `wangxuanxu`，对应URL `pj4090acr-registry-vpc.cn-beijing.cr.aliyuncs.com/pj4090/wangxuanxu:hexa-recovery-20261029`（同VPC）。已实际保存且API确认Saved：snapshot `snp-b02715712a2074b2`，镜像ID `image-9k2bqjv9xjg3islmja`；已用此主镜像创建替代实例dsw-5l9zi2xyefbv2l0234，实际完成Isaac渲染及Luna控制，主镜像+CPFS恢复已验证。

[官方DinD重启限制](https://help.aliyun.com/en/pai/using-docker-in-dsw)、[主镜像制作前提](https://help.aliyun.com/en/pai/create-a-dsw-instance-image)。后者泛称“不支持Docker”与专门DinD文档及实际已启用DinD的4090实例不一致，按资源类型与实测区分。

子镜像保存与恢复（目录为本人持久卷；先核对剩余空间）：

```bash
mkdir -p "$RUN/images"
set -o pipefail
docker save roboshell/agent-codex:0.0.1 | gzip -1 > "$RUN/images/agent.tar.gz.part"
mv "$RUN/images/agent.tar.gz.part" "$RUN/images/agent.tar.gz"
sha256sum "$RUN/images/agent.tar.gz" > "$RUN/images/agent.tar.gz.sha256"
# 用copy/copyto同步到个人OSS；不要用带删除语义的sync。
# 重启后先校验哈希，再导入：
sha256sum -c "$RUN/images/agent.tar.gz.sha256"
gzip -dc "$RUN/images/agent.tar.gz" | docker load
docker image inspect roboshell/agent-codex:0.0.1 --format '{{.Id}}'
```

## 用户明确要求的有限保活工具

`scripts/idle_memory_hold.py`仅标准库，显式指定内存/时长；触碰匿名内存页面，保持实际驻留，默认不启动。总量不超过可见物理/cgroup内存上限20%；时长最多24小时，SIGTERM/Ctrl-C及到期均释放。不改调度策略，不占GPU算力，不运行无界后台守护。使用前确认真实工作需要保留实例，以及空余内存足够，避免与评测争抢内存。

```bash
# 仅适用于已核对为100Gi内存且有余量的本人实例：12Gi约占12%，高于截图10%阈值。
python3 scripts/idle_memory_hold.py --memory-mib 12288 --seconds 7200
# 结束真实工作时同步Ctrl-C；后台执行则记录其输出pid，kill -TERM <pid>。
```

本地仅以1MiB验证有限启动/TERM释放和无效输入拒绝；**尚未云端验证防回收效果**。这是针对上述AND条件的推断，不保证平台采样/口径或未来规则。长期需求优先由管理员配置正式排除；环境保存仍必须完成。HexaShell最小smoke有900秒限时，达标/预算耗尽立即停实例，故本次不启动长期保活，模型预算沿用用户最新累计999硬上限，首次有效动作即停。

## 本次真实镜像保存证据

DinD agent归档SHA256 `e71e266d1899dcd8cec79b5d780512582d521275a77d9854910614264d26335b`，个人CPFS位于 `robodojo/hexashell-smoke/smoke-20261028T100342Z-f56a67/images/recovery-20261029/agent.tar.gz`；OSS在个人同run的 `recovery-20261029/images/`。两份cmp一致，实际docker load后image ID一致。主DSW已Stopped，未为保活继续占卡；核心仿真有效动作验收仍失败，不能把镜像保存成功表述为评测成功。完整结果见robodojo-harness/docs/result-20261029.md。

bridge项目已迁移至`/wam-model/wangxuanxu/aliyun4090-bridge`，本说明与有限保活/镜像脚本同步至新目录及个人PVC，不重建旧project下的目录。

## NumPy修复后实际恢复

更新agent镜像ID `sha256:ad3f91537f7239675726ec8fd5b83f84197da43c67c7d87971ec0a578ee8d24d`，NumPy1.26.0已导入及计算验证；个人CPFS同run `images/fullchain-20261029/agent.tar.gz`，归档SHA256 `9f0f00466600ba100a7a966f81dacd4500a3d3c5e5bc39fa68d953462346797d`。个人OSS同run `fullchain-20261029/images/`本体cmp一致。新driver配额拒绝CPFS bind时，采用docker cp往返与内部网络代理，未关闭authZ插件或修改daemon。Luna真实最小运动通过后已Stopped；随后按用户新要求恢复同一项目单卡测试DeepSeek，右臂0.00689rad、sim954→964，亦通过最小真实链路并已Stopped；不运行长期保活。

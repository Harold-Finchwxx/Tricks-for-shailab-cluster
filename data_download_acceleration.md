# 集群模型与数据下载加速（HF / ModelScope）

本文是 wangxuanxu 环境中 Hugging Face 与 ModelScope 下载路径的操作说明。目标是优先使用集群可直连的白名单服务，并保留认证、断点续传和完整性验证能力。

## 1. Hugging Face：优先镜像直连

集群当前可直连 `https://hf-mirror.com`。开始大文件下载前，应先清除代理变量；非交互 Agent shell 不应假定 `proxy_off` 函数已经加载：

```bash
env -u http_proxy -u https_proxy \
    -u HTTP_PROXY -u HTTPS_PROXY \
    -u ALL_PROXY -u all_proxy \
    HF_ENDPOINT=https://hf-mirror.com \
    <download-command>
```

先用小范围或元数据请求实测连通性与吞吐，再开始完整下载。若使用 Hugging Face CLI 或 `hfd`，可在已清除代理的 shell 中导出：

```bash
export HF_ENDPOINT=https://hf-mirror.com
hfd <ORG/REPO> --local-dir <target> -x 4
hfd <ORG/DATASET> --dataset --local-dir <target> -x 4
```

可用 `--include` 限定文件或目录，避免无关下载。已有部分文件时优先使用工具自身的续传；超大单文件也可按固定绝对字节范围分片续传，但必须在合并后核对官方大小与 SHA256。

### 认证与密钥

- Gated 仓库先确认账号已获授权，再使用本机已有 Hugging Face 登录状态或受保护 token 文件。
- 不把 token 写进对话、仓库、报告、进程命令行或可共享日志。
- 需要给 `curl` 增加认证头时，优先从权限受限的 token 文件动态生成临时配置，并确保配置不进入持久产物。

### 下载器说明

- `hfd` 的 aria2 模式要求系统中存在真正的 `aria2c` 可执行文件。
- `pip install aria2` 不等价于安装 `aria2c`；先用 `command -v aria2c` 验证。缺少时可使用 `wget` 模式、现有 `curl` 分片续传，或通过允许的软件源安装系统二进制。
- 不因切换下载器丢弃可复用分片；先判断新工具能否复用现有状态。
- 自定义 `curl` Range 续传不要把带内部 `--retry` 的响应直接 `>>` 到正式分片；重试会从原 Range 起点重新发送，可能重复追加。每次响应先写独立临时文件，确认最终状态为 HTTP 206、`Content-Range` 的起点/终点/总长与请求一致且字节数不越界，再原子式追加到分片。

## 2. ModelScope：集群直连

ModelScope 在当前集群通常可直接访问，无需代理改写：

```bash
env -u http_proxy -u https_proxy \
    -u HTTP_PROXY -u HTTPS_PROXY \
    -u ALL_PROXY -u all_proxy \
    modelscope download --model <ORG/MODEL> --local_dir <target>
```

数据集使用 ModelScope 对应的数据集下载接口。开始前同样做小请求或元数据探测，不以历史经验代替当前实测。

## 3. 故障自查顺序

1. 分别测试“清除代理后的镜像直连”和当前代理路径，以实际吞吐选择，不盲目重试慢路径。
2. 若系统 `curl` 异常，检查动态库是否被 Conda 的 `LD_LIBRARY_PATH` 污染：

   ```bash
   ldd /usr/bin/curl | grep libcurl
   ```

   正常应解析到系统 `libcurl.so.4`；如被环境污染，在对应 shell 配置中移除把 Conda `lib` 全局前置的设置。
3. 检查仓库是否 gated、账号是否获授权、目标文件名与 revision 是否正确。
4. 对长下载监控有效字节增长、失败重试和剩余空间；连续无增长时再切换路径或并发度。

## 4. 完成标准

下载工具返回成功不是数据可用的充分条件。正式模型或 benchmark 资产至少需要：

- 文件数和总大小符合发布说明；
- 官方哈希存在时逐文件通过；压缩包可完整测试和列目录；
- 只下载子集时，必需文件清单达到协议计数；
- 转换格式的资产明确标注来源与转换过程，并完成加载或运行时 smoke；
- 大文件位于 PVC 或团队盘个人树，不写入系统镜像或 Git 仓库。

异步下载按照 `agent_ops_and_reporting.md` 的持续监控规则执行，直到业务终态或用户明确暂停、停止、移交。

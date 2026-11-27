# Codex CLI 接入 Kimi Code 会员

官方文档：<https://www.kimi.com/code/docs/third-party-tools/codex>

Kimi Code **原生支持 Codex Responses API**。国内：

```text
https://api.kimi.com/coding/v1
Authorization: Bearer $KIMI_CODE_API_KEY
```

这把 Key 必须在 **Kimi Code 控制台** 新建，和 Moonshot 开放平台按量 `MOONSHOT_API_KEY` **不通用**。

| slug | 说明 |
|------|------|
| `kimi-for-coding` | 会员默认（现为 K2.8 Preview，最高 1M） |
| `k3-256k` | K3，更省配额 |
| `k3` | K3 旗舰 1M（低档会员可能只有 256K） |
| `kimi-for-coding-highspeed` | 高速档，需 Pro / Allegretto 及以上 |

```bash
# 写入 ~/.domestic_models_env 后：
source ~/.bashrc
codex --profile kimi-code          # 默认 kimi-for-coding
codex --profile k3-256k
# 或 codex-cn 里 /model 选 kimi-for-coding
```

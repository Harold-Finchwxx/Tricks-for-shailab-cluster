---
name: plan-usage
description: >
  按模型查看各家订阅用量，并对齐 5 小时、每周、每月限额。
  在用户说「分模型用量」「各模型 token」「套餐用量」「plan-usage」或输入 /plan-usage 时使用。
argument-hint: ""
---

# plan-usage

用 shell 运行用量脚本，把 stdout 原样告诉用户。需要出站网络。不要打开或打印 `~/.domestic_models_env`、`~/.codex/auth.json` 或任何 API Key。

```bash
python3 "${HOME}/tricks-for-cluster/plan_model_usage.py"
```

若该路径不存在：

```bash
python3 /wangxuanxu/tricks-for-cluster/plan_model_usage.py
```

说明：

- GLM 的分模型数字来自官方 model-usage，单位是 tokens；上面的剩余额度是套餐额度，两者不能相加。
- Kimi 和 ChatGPT 的官方接口只给整份套餐比例。模型行是本机 Codex / qodercn 会话，不等于套餐计数器。
- Kimi 每月总使用量只在会员页，不要去请求 www.kimi.com。
- 失败时只报告错误类型，不要粘贴环境变量或 Key。

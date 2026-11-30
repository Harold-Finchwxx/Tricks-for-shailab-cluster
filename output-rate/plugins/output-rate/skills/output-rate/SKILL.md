---
name: output-rate
description: >
  查看最近一次模型输出速率（tok/s）。
  在用户说「输出速率」「token/s」「tok/s」「生成速度」「output-rate」或输入 /output-rate 时使用。
---

# output-rate

用 shell 运行下面的命令，把 stdout 原样告诉用户。只读本机会话日志，不要打开 auth.json 或任何 API Key 文件。

```bash
python3 "${HOME}/tricks-for-cluster/output_rate.py"
```

若该路径不存在：

```bash
python3 /wangxuanxu/tricks-for-cluster/output_rate.py
```

分别显示 Codex、Codex-cn、qodercn，以及 Codex 通过 ask-qoder/ask-codex 调用 qodercn 的最近一次速率。 若 `~/.codex/sessions` 被清空，仍会尝试从仍在跑的 Codex/humanize24 进程打开的 rollout（含已删除文件）读取。生成 token 除以该段耗时，含首 token 等待，不含两次请求之间的空闲。Codex / Codex-cn 把推理 token 算进生成；qodercn 用回复里的 output_tokens。若 qodercn 日志未带 usage（新版常见），会按回复正文估算 token 并标注「约」。Codex→qodercn 同样在缺 usage 时估算。它不是解码器的瞬时 token/s。

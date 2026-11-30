# day-panel

一键启停日常实时状态面板（默认：`team-gpu` / `codex-cn-usage` / `output-rate`）。

```bash
day-panel          # 启动并 attach；已在跑则直接 attach
day-panel off      # 关闭
day-panel status   # 查看状态
day-panel list     # 列出窗格
```

扩展：复制配置后增补 `[[pane]]`：

```bash
mkdir -p ~/.config/day-panel
cp /wangxuanxu/tricks-for-cluster/day-panel/panes.toml ~/.config/day-panel/panes.toml
```

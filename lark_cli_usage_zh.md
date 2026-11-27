# 飞书 CLI 功能与使用入口

更新：2026-10-28。本机 `lark-cli version 1.0.98`；沿用现有用户授权。

## 官方指南优先

直接使用官方说明，不在此重复维护完整命令手册：

- [官方中文 README](https://github.com/larksuite/cli/blob/main/README.zh.md)：安装、功能、认证、命令层级、分页、输出与安全。
- [PVC 官方中文原文快照](lark-cli-official/README.zh.md)：离线可读，保留原文；英文等内容不翻译改写。
- [来源、下载时间与 SHA256](lark-cli-official/source.json)；[原文许可证](lark-cli-official/LICENSE)。
- [本机 1.0.98 顶层帮助快照](lark-cli-official/cli-help-1.0.98.txt)。

官方快照来自 main 分支，可能比本机新；实际参数以本机 `--help`、`schema` 及配套技能为准。不要仅因阅读安装教程就重新配置应用、退出登录或更新 CLI。

## Agent 使用顺序

1. 涉及飞书支持的业务时，先查本文功能索引，再读 `/root/.agents/skills/lark-<业务>/SKILL.md` 和命中的 reference。已有授权内的操作直接继续。
2. 查自己资料显式使用 `--as user`；`--as bot` 的可见范围不同，空结果不证明资料不存在。
3. 优先 `+shortcut`，其次类型化 API；原生 API 调用前先 `lark-cli schema <service.resource.method>`，不要猜参数。
4. 本地技能文件缺失时，可使用与二进制版本绑定的内嵌官方文档：

```bash
lark-cli --help
lark-cli docs --help
lark-cli skills list
lark-cli skills read lark-doc
lark-cli skills read lark-doc references/lark-doc-fetch.md
```

## 功能索引

下表是本机帮助与配套技能提供的能力索引，**不表示当前账号拥有每个功能的权限，也不表示逐项实测通过**。

| 需求 | CLI 业务域 | 优先技能 / 说明 |
|---|---|---|
| 云文档正文、图片与附件 | `docs` | `lark-doc`；wiki 文档链接同样先走此入口 |
| 知识空间、节点结构 | `wiki` | `lark-wiki`；与文档正文读取区分 |
| 文件搜索、上传下载、权限、评论 | `drive` | `lark-drive`；按名称查文件先在此搜索 |
| 在线电子表格 | `sheets` | `lark-sheets`；先查看工作簿结构 |
| 多维表格、字段、记录、视图、工作流 | `base` | `lark-base`；不是普通电子表格 |
| 群搜索、群消息、消息检索与附件 | `im` | `lark-im`；按名称找群用 `+chat-search` |
| 用户资料与联系人 | `contact` | `lark-contact` |
| 日历、日程、会议室、忙闲 | `calendar` | `lark-calendar` |
| 任务、清单、子任务 | `task` | `lark-task`；审批待办走审批域 |
| 邮件、草稿、文件夹 | `mail` | `lark-mail` |
| 审批查询与办理、发起审批 | `approval` | `lark-approval` |
| 会议、妙记与逐字稿 | `vc` / `minutes` / `note` | 优先 `lark-meeting` 技能统一路由 |
| 幻灯片、画板、思维笔记 | `slides` / `whiteboard` / `mindnotes` | `lark-slides`、`lark-doc`；具体操作查帮助 |
| 原生 Markdown 文件 | `markdown` | `lark-markdown` |
| OKR、考勤 | `okr` / `attendance` | `lark-okr` / `lark-attendance` |
| 妙搭应用与托管 | `apps` | `lark-apps` |
| 实时事件监听 | `event` | `lark-event`；设置有界监听时间 |
| 应用自管理、原生接口探索 | `application` / `api` / `schema` | `lark-openapi-explorer`，先查 schema |
| 配置、身份、授权诊断 | `auth` / `config` / `doctor` / `profile` | `lark-shared`，只在实际需要时诊断或补授权 |

## 已验证的只读查询流程

以下 `<URL>`、`<BLOCK_ID>`、`<CHAT_ID>`、`<SHEET_ID>` 都是占位符，替换为实际返回值。

```bash
# 云文档：先目录，再读取目标章节
lark-cli docs +fetch --as user --doc '<URL>' --scope outline
lark-cli docs +fetch --as user --doc '<URL>' --scope section --start-block-id '<BLOCK_ID>'

# 群与群内分享的链接
lark-cli im +chat-search --as user --query '阿里云4090' --page-size 10 --format json
lark-cli im +chat-messages-list --as user --chat-id '<CHAT_ID>' --page-size 50 --no-reactions --format json
lark-cli im +messages-search --as user --chat-id '<CHAT_ID>' --include-attachment-type link --page-size 20 --no-reactions --format json

# wiki 链接背后可能是表格；先取结构，再读少量单元格
lark-cli sheets +workbook-info --as user --url '<URL>'
lark-cli sheets +csv-get --as user --url '<URL>' --sheet-id '<SHEET_ID>' --range 'A1:D3'
```

群消息及搜索结果须检查 `has_more` 和分页令牌；参数先查对应命令帮助，不能把一页结果说成全量。消息中的 Markdown 链接可能带末尾括号，提取后需清理格式标点。不能因为找到群就断言该群所有文档可读：每个文档仍受独立共享权限约束。

`docs +fetch` 报 `Unsupported document type 'sheet'` 表示路由类型不匹配，应使用 `sheets`，不等于没有权限。多维表格走 `base`，附件下载走对应媒体或云盘命令。

## 权限、输出和变更边界

- JSON 成功信封看 `ok: true`；错误看 `error` 与退出码，不用旧式顶层 `code == 0` 判断。警告或 `_notice` 按配套 reference 处理。
- 应用 scope、用户/机器人身份、资源共享权限是不同层次；403、空列表和对象类型错误应分别处理。按实际错误补最小必要授权，不为方便直接扩大所有权限。
- 不打印或保存 access token、refresh token、app secret；不把群聊全文、凭据和无关个人资料写入项目。持久化必要的链接、资源 ID、命令与验证摘要即可。
- 本地只读查询沿用现有授权；修改、发送、发布、删除需有用户对该操作的授权，不把“可以读取”扩展为“可以发送”。
- 高风险命令先按技能要求预览；退出码 10 是确认门禁，须展示具体操作并获得明确确认后才追加 `--yes`，不能自动绕过。
- `--file`、`--output`、`--output-dir`、`@file` 使用当前工作目录下的相对路径；需要落到 PVC 时先切到目标目录。复杂输入优先 stdin，避免 shell 转义和泄密。
- 若必须重新授权，先读 `lark-shared` 身份与权限 reference；返回的授权链接按技能要求同时提供二维码。

阿里云 4090 群与文档的具体访问证据保存在所属项目 `aliyun4090-bridge/docs/feishu-access.md`，不在通用指南重复保存群聊资料。

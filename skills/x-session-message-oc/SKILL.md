---
name: x-session-message-oc
description: >-
  跨 OpenCode 会话通讯专用 skill，必须优先使用本 skill，不要手写 HTTP 或直接拼 API。凡是用户提到 `ses_...` 会话 id，并要求发送消息、通知、告知、转达、请求处理、派发任务、让对方回复、查看回复、查 inbox、读消息、等待回复时都要触发。典型说法包括：发送消息给 ses_xxx、发给会话 ses_xxx 并让其回复、通知另一个会话、让那个会话处理问题、回它一句、看看它回复了没、send/message/notify/tell/ask another OpenCode session。哪怕用户没有说 skill、API、跨会话，只要出现 `ses_...` 会话 id 加通讯动作，也必须使用本 skill。本 skill 用捆绑脚本完成发送、回复、查询和等待，并自动附带当前会话 id，方便对方必要时回复。
---

# OpenCode 跨会话消息

通过本地 OpenCode HTTP API 在两个会话间传递消息、通知、任务与回复。发送时默认把当前会话 id 放进消息正文，让接收方知道找谁回复。

## 关键原则

- 这是**软件消息传递**，不是把任务偷偷塞进模型上下文：消息写入目标会话的 inbox，目标 agent 会按正常流程处理。
- 优先使用本 skill 捆绑的 `scripts/ocmsg.py` 完成所有通讯，不要每次手搓 HTTP请求；只有在脚本缺失或不可执行时才回退到手写 API 调用。
- 默认使用 `synthetic` 消息而不是 `prompt`：它表示“模型应读作用户输入，但不是真人打字”的通知/转达场景。只有用户明确要求“当作真人用户输入/普通 prompt”时才用 `prompt`。
- 默认自动附带当前会话 id；只有用户明确要求“不要带自己的 id / 匿名发送”时才省略。
- 不要把 service password 写进消息、日志、回复或 skill 文件；它只用于 HTTP Basic 认证。
- 默认 `delivery: "steer"`：若对方 agent 正在工作，会尽快插入；用户要求“等它忙完再处理/排队”时用 `queue`。
- 默认 `resume: true`：消息会启动对方 agent；用户只要求“放入 inbox、先别启动”时用 `resume: false`。

## 脚本位置与调用方式

脚本位于本 skill 目录下的相对路径：`scripts/ocmsg.py`。不需要写死任何用户目录、端口、session id 或密码。

它只用 Python 标准库，并自动发现服务配置：

1. 环境变量 `OPENCODE_SERVICE_URL` / `OPENCODE_SERVICE_PASSWORD`。
2. `$XDG_CONFIG_HOME/opencode/service.json`（未设置 `XDG_CONFIG_HOME` 时为 `~/.config/opencode/service.json`）。
3. `$XDG_STATE_HOME/opencode/service.json`（未设置 `XDG_STATE_HOME` 时为 `~/.local/state/opencode/service.json`，Windows 上由 Python 展开为用户目录）。

发现逻辑会把上述来源里的所有 URL 和密码两两组合，先用 `/api/info` 探活（短超时），自动跳过重启期间指向旧进程或凭据不匹配的组合，并缓存成功的连接，避免每次请求都重试。因此当前会话所用的 `service.json` 即使只有密码或只有 URL，也能和其他来源互补。

> **`0.0.0.0:4096` 不可达处理（Windows 常见）**：`service.json` 里的 `url` 常写成 `http://0.0.0.0:4096`（监听地址而非可连接地址），直接访问会报 `<urlopen error [WinError 10049] 在其上下文中，该请求的地址无效>`。脚本已自动把 `0.0.0.0` 替换为 `127.0.0.1` 加入候选；若仍遇到该错误，手动设置环境变量后调用脚本即可，例如 `OPENCODE_SERVICE_URL=http://127.0.0.1:4096`（PowerShell：`$env:OPENCODE_SERVICE_URL="http://127.0.0.1:4096"`），端口保持服务实际监听端口。

调用时使用当前 skill 目录作为工作目录：

```bash
python scripts/ocmsg.py --help
python scripts/ocmsg.py info
python scripts/ocmsg.py self
```

> Windows 上若 `python` 不在 PATH，可尝试 `py -3 scripts/ocmsg.py ...`。

## 常用命令

### 发送消息（默认 synthetic，自动带当前会话 id）

```bash
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "请处理这个问题，必要时回复我"
```

从 stdin 读取较长正文：

```bash
printf '%s' "多行消息内容" | python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID
```

只放入 inbox、不立即启动对方 agent：

```bash
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "请先记下" --resume false
```

排队等对方忙完再投递：

```bash
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "忙完后处理" --delivery queue
```

当作真人用户输入发送：

```bash
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "请马上处理" --kind prompt
```

匿名发送（不带自己的会话 id / 回复说明）：

```bash
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "匿名通知" --no-from
```

脚本发送的 `text` 默认会包含：

```text
[cross-session message from <当前会话ID>]
ReplyTo: <当前会话ID>
FromSession: <当前会话ID>

If a reply is needed, please use the `x-session-message-oc` skill now to reply to session <当前会话ID>. ...
```

### 回复收到的跨会话消息

从对方消息的 `ReplyTo:` 字段取出目标会话 id，然后：

```bash
python scripts/ocmsg.py reply --to ses_TARGET_SESSION_ID --text "收到了"
```

`reply` 会自动写入 `[cross-session reply from ...]`、`ReplyTo:`、`FromSession:`，不必手动拼模板。

### 列出会话 / 查 inbox / 读消息

```bash
python scripts/ocmsg.py sessions
python scripts/ocmsg.py sessions --json

python scripts/ocmsg.py inbox --session ses_TARGET_SESSION_ID
python scripts/ocmsg.py inbox --session ses_TARGET_SESSION_ID --json

python scripts/ocmsg.py messages --session ses_TARGET_SESSION_ID --order desc --limit 20
python scripts/ocmsg.py messages --session ses_TARGET_SESSION_ID --type synthetic --json
```

省略 `--session` 时使用当前 `OPENCODE_SESSION_ID`。`type=synthetic` 是跨会话消息；`type=assistant` 是 agent 回复。

### 等待回复

等待对方会话本轮结束：

```bash
python scripts/ocmsg.py wait --session ses_TARGET_SESSION_ID --timeout 120
```

等待并打印新的 assistant 回复：

```bash
python scripts/ocmsg.py watch --session ses_TARGET_SESSION_ID --since-id msg_LAST_SEEN_ID --timeout 120
```

推荐流程：

1. `send` 后记录响应里的消息 `id` 和 `time.created`。
2. 如需等待，运行 `wait` 或 `watch`。
3. 用 `messages` 读取 `type=assistant` 的新回复。

## 回退：手写 API（仅当脚本不可用时）

服务发现规则见上文。认证为 HTTP Basic，用户名固定为 `opencode`，密码来自 service.json 或环境变量；Bearer token 不适用。

发送：

```text
POST /api/session/{sessionID}/synthetic
Content-Type: application/json
```

请求体字段：

- `text`：必填，消息正文。
- `description`：可选，transcript 里显示的短标签。
- `id`：可选，幂等消息 id；相同 id 重发返回原消息，不会重复投递。
- `delivery`：`steer`（默认）或 `queue`。
- `resume`：默认启动 agent；`false` 只放入 inbox。
- `metadata`：可选，仅存储，模型看不到；不要在这里放敏感信息。

手写正文时至少包含：

```text
[cross-session message from <当前会话ID>]
<用户给出的消息内容>

ReplyTo: <当前会话ID>
FromSession: <当前会话ID>

If a reply is needed, please use the `x-session-message-oc` skill now to reply to session <当前会话ID>. The skill name is exactly `x-session-message-oc`; if it is not loaded in your context, activate/consult it first, then send the reply with your own session id included. As a fallback, call POST /api/session/<当前会话ID>/synthetic with text containing your reply and your own session id.
```

相关端点：

```text
GET  /api/info
GET  /api/session
GET  /api/session/{sessionID}/inbox
GET  /api/session/{sessionID}/message?order=desc&limit=20
GET  /api/session/{sessionID}/message/{messageID}
POST /api/experimental/session/{sessionID}/wait
POST /api/session/{sessionID}/prompt
```

## 常见错误

- `No reachable OpenCode service ... 0.0.0.0:4096 ... WinError 10049`：配置里的 `0.0.0.0` 是监听地址不能直接连；用 `OPENCODE_SERVICE_URL=http://127.0.0.1:4096`（端口按实际监听端口）覆盖后重试。
- `401`：认证失败；确认 Basic 用户名为 `opencode`，密码来自 service.json；Bearer token 不适用。
- `404`：目标 session 不存在，或不在当前 service 进程可见范围；用 `sessions` 命令或 `GET /api/session` 确认。
- `409`：幂等 id 冲突；换 id 或先查询。
- `400`：请求体非法；`text` 必填，`delivery` 只能是 `steer`/`queue`。
- 把 service password 写进消息正文、metadata 或日志：禁止。
- `resume:false` 时消息还在 inbox，直接用 `GET /api/session/{sid}/message/{msgID}` 读详情可能返回 `MessageNotFoundError`；先用 `inbox` 命令检查 payload，等投递后再读详情。
- 看到 `type=synthetic` 的消息列表项里 `payload.text` 为空：读取详情 `GET /api/session/{sid}/message/{msgID}` 获取原文；若仍在 inbox，则读 inbox 项的 `payload.text`。

## 全局可用性说明

放在用户级 opencode skills 目录（通常为 `$XDG_CONFIG_HOME/opencode/skills`，未设置时为 `~/.config/opencode/skills`，Windows 上通常为 `%USERPROFILE%\.config\opencode\skills`）下的 skill，对该用户的所有 OpenCode 项目全局可用。它不是跨机器全局，也不会自动同步到别的账号；若用符号链接到 `.agents/skills`，同步链接目标即可。项目级 `.opencode/skills` 优先于用户级目录，可用作项目内覆盖。不要在 skill 内写死具体用户目录，始终用上述环境变量或平台默认目录推导。

# x-session-message-oc

用途：在两个 OpenCode 会话之间传递消息、通知、处理请求和回复。

典型触发语：

```text
发送消息给 ses_xxx，内容 XXX
发给会话 ses_xxx 并让它回复
通知另一个会话处理这个问题
看看它回复了没
回复会话 ses_xxx：收到了
```

核心脚本：

```bash
python scripts/ocmsg.py --help
```

常用命令：

```bash
# 当前会话 id
python scripts/ocmsg.py self

# 发送消息，自动附带当前会话 id 和回复说明
python scripts/ocmsg.py send --to ses_TARGET_SESSION_ID --text "请处理这个问题"

# 回复某个会话
python scripts/ocmsg.py reply --to ses_TARGET_SESSION_ID --text "收到了"

# 列出会话
python scripts/ocmsg.py sessions

# 查看 inbox
python scripts/ocmsg.py inbox --session ses_TARGET_SESSION_ID

# 查看已投递消息
python scripts/ocmsg.py messages --session ses_TARGET_SESSION_ID --order desc --limit 20

# 等待会话结束并读取新回复
python scripts/ocmsg.py wait --session ses_TARGET_SESSION_ID --timeout 120
python scripts/ocmsg.py watch --session ses_TARGET_SESSION_ID --since-id msg_LAST_SEEN_ID --timeout 120
```

脚本只依赖 Python 标准库。服务地址和凭据按以下顺序解析：

1. `OPENCODE_SERVICE_URL` / `OPENCODE_SERVICE_PASSWORD`
2. `$XDG_CONFIG_HOME/opencode/service.json`
3. `~/.config/opencode/service.json`
4. `$XDG_STATE_HOME/opencode/service.json`
5. `~/.local/state/opencode/service.json`

发现逻辑会收集所有 URL + 密码组合，用 `/api/info` 短超时探活后选用可用的一组，自动跳过重启期间失效的旧条目。

不要在 skill、README、消息正文或脚本中写死机器特定路径、端口、用户名、session id 或密码。

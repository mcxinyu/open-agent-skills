# open-agent-skills

这个仓库用于集中管理可共享的 agent skills。每个 skill 放在 `skills/<skill-name>/` 下，包含 `SKILL.md` 以及可选的脚本、参考资料和模板。

这些 skills 可以被不同的 agent 工具使用（如 OpenCode 等），仓库本身不绑定某个特定工具，但特定 skill 可能只支持在特定工具使用。

目前包含：

| Skill | 描述 | 适用工具 |
| --- | --- | --- |
| [`x-session-message-oc`](skills/x-session-message-oc/README.md) | 跨会话发送消息、通知、任务、回复，并自动附带当前会话 id（[README.md](skills/x-session-message-oc/README.md)）。 | OpenCode |
| [`bugly`](skills/bugly/README.md) | 查询腾讯 Bugly 崩溃/ANR 数据、任意时间段高级搜索、崩溃堆栈，以及改问题处理状态（[README.md](skills/bugly/README.md)）。 | 任意（Python 3） |

## 安装使用

将需要的 skill 目录复制到 `~/.opencode/skills/`（OpenCode）或 `~/.openclaw/skills/`（OpenClaw）下即可：

```bash
# 复制单个 skill（在 skills/ 目录下执行）
cp -r x-session-message-oc ~/.opencode/skills/

# 复制全部
cp -r */ ~/.opencode/skills/
```

## 开发约定

- 每个 skill 必须有 `SKILL.md`。
- `SKILL.md` 的 `description` 决定触发效果，应优先使用目标用户实际会说的自然语言，而不是只写抽象功能描述。
- 脚本放在 `scripts/`，并尽量使用相对路径引用。
- 可复用的确定性逻辑优先写成脚本，避免让模型每次手搓 API 或重复实现。
- 不要在仓库中提交：
  - `__pycache__/`
  - `*.pyc`
  - 本机 service password
  - 具体会话 id
  - 具体用户目录


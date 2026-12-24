# bugly

用途：在没有官方 API 的前提下，用脚本直接读写腾讯 Bugly（`bugly.qq.com` 免费版控制台）的崩溃数据——崩溃/ANR 列表、任意时间段的高级搜索、崩溃详情与堆栈、处理状态变更。

## 典型触发语

```text
查一下 my-app-android 今天的崩溃
最近 7 天崩溃最多的问题是什么
帮我看看 6 月以来所有 NPE，按影响设备排序
1000001 这个崩溃的堆栈是什么
把这个问题的状态改成已处理
列一下我有哪几个产品
```

## 为什么需要它

Bugly 免费版**没有公开数据接口**：官方 OpenAPI 只属于专业版，而且只放了「设置版本发布」一个接口。控制台页面自身调用的 `/v4/api/old/*`、`/v2/search` 是唯一的数据来源，本 skill 把这些接口封装成了 CLI。

## 核心脚本

`scripts/bugly.py`，零第三方依赖（标准库 urllib），Python 3.8+。

```bash
# 产品
python bugly.py apps
python bugly.py use --product my-app-android      # 设默认产品，之后可省略 --product

# 读
python bugly.py summary                        # 今日概览
python bugly.py hourly --hours 24
python bugly.py issues --limit 20 --status 0   # 最近 7 天，按状态过滤
python bugly.py search --active-days 7         # 最近 7 天有上报的问题（含老问题）
python bugly.py search --from 2026-06-01 --to 2026-12-24   # 按问题首次创建日期过滤
python bugly.py crash --issue 1000002          # 最近一次崩溃 + 堆栈（自动找实例 hash）
python bugly.py notes --issue 1000002          # 处理备注（自动 URL 解码）

# 写（默认只预演，加 --yes 才提交；X-token 自动从页面 meta 获取）
python bugly.py set-status --issue 1000001 --status 2 --note "已定位，修复中" --yes
```

输出格式：默认表格，`-f json` / `-f csv`，`-f` 放在子命令之后也生效。

## 状态流转约定（给 agent）

- **开始处理某个崩溃问题**时，先调 `set-status --status 2` 改为「处理中」并写备注，避免多会话重复修。
- **处理完成**（代码修复并编译验证）后，调 `set-status --status 1` 改为「已处理」并附修复说明 / 提交 hash。
- 写接口遇到超时或 `501004` 不要并发狂刷，先查 `issue` 确认状态是否已落库；若服务端持续超时，在结果里如实告知用户哪些状态没改成功。

## 凭据

接口靠 Cookie + `X-token` 鉴权（**没有**免登录的公开入口）：

1. 登录 <https://bugly.qq.com/v2/workbench/apps>
2. F12 → Network → 任意 XHR → 右键 **Copy as cURL**
3. 取 `-H 'Cookie: ...'` 的**完整**内容（必须含 HttpOnly 的 `bugly-session`，缺了会 502）

`X-token` **不需要手动取**：CLI 会自动从已登录页面的 `<meta name="token">` 里提取并缓存到 `.token.txt`，失效也会自动刷新。

三种传法，优先级从高到低：

| 方式 | 命令 |
| --- | --- |
| 环境变量 | `BUGLY_COOKIE`、`BUGLY_TOKEN` |
| 文件 | skill 目录下的 `.cookie.txt`、`.token.txt` |
| 参数 | `--cookie`、`--cookie-file`、`--token` |

**有效期**：`bugly-session` 是 5 小时滑动窗口（每次请求自动续期），`token-lifeTime` 是约 30 天的硬期限。CLI 会在剩余不足 6 小时时警告。

**凭据缺失/过期时谁来补**：agent 有浏览器工具的话会自己降级到页面内调用，不打扰你；只有浏览器也没登录时才需要你扫码登录一次。细节见 `SKILL.md` 的「凭据缺失时怎么处理」。

> 凭据是等价于账号密码的明文，本仓库已通过 `.gitignore` 排除 `.cookie.txt` / `.token.txt` / `.default.json`，不要提交，也不要把它们贴进 issue 或聊天记录。

## 已知限制

- 崩溃分析接口（`get-issue-list`）只返回**最近 7 天**，超过 7 天必须用 `search`。
- `--sort count` 服务端不支持（会返回空），CLI 会自动回退到 `uploadTime`。
- 免费版没有 `/v4/api/stat/*` 这一族（全部 500），趋势曲线之类的接口拿不到。
- 这是逆向控制台私有接口，Bugly 前端改版后字段可能变化。

## 目录

```text
bugly/
├── SKILL.md                 # 给 agent 看的完整说明（触发条件、命令、排错）
├── reference/endpoints.md   # 接口清单、参数、返回字段、踩坑记录
└── scripts/
    ├── bugly.py             # 主 CLI
    ├── install_helper.js    # 浏览器内注入版（页面上下文里 fetch，免配 Cookie）
    └── token_hook.js        # 抓 X-token 的钩子
```

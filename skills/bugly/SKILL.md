---
name: bugly
description: "Query Tencent Bugly crash / ANR / error data from the terminal or another agent runtime — product list, daily summary, hourly trend, issue list (last 7 days only), historical issues beyond 7 days via advanced search, crash stacks and device info. Use when the user asks for Bugly crash data, a crash daily report, top issues, crash rate trends, or the stack trace of a specific Bugly issue."
allowed-tools: Bash
---

# Bugly 数据查询（跨 agent / 命令行）

腾讯 Bugly 后台没有公开的读取型 OpenAPI，本 skill 直连控制台私有接口。**只要有完整 Cookie，纯 HTTP 就能跑**，不依赖任何浏览器或特定 agent 框架。

## 快速开始

```bash
python scripts/bugly.py apps                                   # 列出所有产品，带 appId / pid
python scripts/bugly.py use --product my-app-android              # 设为默认产品（写 .default.json）
python scripts/bugly.py summary --hours 24                     # 不传 --app 时用默认产品
python scripts/bugly.py issues  --product my-app-android --days 7 --limit 10
python scripts/bugly.py search  --product i1234567890 --from 2026-06-01 --to 2026-12-24 --limit 50
python scripts/bugly.py crash   --app i1234567890 --pid 2 --issue 1000004
```

`pid`：`1` = Android，`2` = iOS。`--format json|csv|table`（默认 table）。

## 多产品怎么选

账号下往往有多个产品，甚至同一 App 的 Android 与 iOS 在 Bugly 里是两个独立产品（appId 不同，pid 不同）。三种指定方式，优先级从高到低：

| 方式 | 写法 | 说明 |
| --- | --- | --- |
| appId | `--app 1234567890` | 最精确。appId 带 `i` 前缀的是 iOS，纯数字是 Android；仍建议同时给 `--pid` |
| 产品名 | `--product my-app` | 模糊匹配 `appName`（含中文），命中多个会列出候选让你改用 `--app` |
| 默认产品 | `bugly.py use --product my-app-android` | 写入 `.default.json`，之后所有命令可省略 `--app/--product` |

- `apps` 会标出当前默认产品（`isDefault` 列），并提示可用的选择方式。
- 未指定产品且没有默认值时，命令直接退出并列出全部可用产品，不会瞎猜。
- 同一产品名同时存在 Android 和 iOS 时，用 `--app` + `--pid` 精确指定，或用 `--product ... --pid 1` 覆盖平台。

## 准备凭据

### 1. Cookie（必须）

必须是**完整** Cookie 头，包含 `document.cookie` 里看不到的 HttpOnly 会话 Cookie——关键是 `bugly-session`（signed cookie，形如 `s%3A...`）。缺少它时所有 `/v4/api/old/*` 接口都会返回 `502 Bad Gateway`（网关层面，不是业务错误），`/v2/search` 则返回 `100006`。

取法：
1. 浏览器登录 <https://bugly.qq.com/v2/workbench/apps>
2. F12 → Network → 随便点开一个 XHR 请求
3. 右键该请求 → **Copy as cURL** → 取出 `-H 'Cookie: ...'` 的单行内容

存放（任选其一）：
- `--cookie "k=v; k2=v2"` 直接传
- 写入 `skills/bugly/.cookie.txt`（一行 header 文本，或 JSON 键值）
- 环境变量 `BUGLY_COOKIE`

### 有效期：两套时钟

| Cookie | 寿命 | 是否自动续 |
|---|---|---|
| `bugly-session` / `bugly_session` | **5 小时滑动窗口** | 会。每次成功请求，服务端用 `Set-Cookie: ... Expires=now+5h` 回写，说明只要 5 小时内用过一次就一直有效；连续 5 小时不用就失效 |
| `token-lifeTime`（`token-skey` 的到期时间戳，Unix 秒） | 约 **30 天硬期限** | 不会。到期后 X-token 体系一起失效，必须重新登录抓 |

CLI 会读 `token-lifeTime`：剩余不足 6 小时时在 stderr 打警告，已过期时在 502 报错里直接点明原因。所以「502」通常有两种含义——Cookie 不完整，或 Cookie 已过期，看警告即可分辨。

### 2. X-token（只有 `search` 需要）

`/v4/api/old/*` 不需要，`/v2/search` 必须带，缺失或失效返回 `{"code":100006}`。

取法（同样简单）：在高级搜索页 <https://bugly.qq.com/v2/crash-reporting/advanced-search/{appId}?pid={pid}> 点一次「查询」，F12 → Network → 找 `/v2/search` 请求 → Request Headers 里的 `X-token` 复制出来。

存放：`--token "..."`、`skills/bugly/.token.txt`、或环境变量 `BUGLY_TOKEN`。

它由前端 JS 计算，**同一登录会话内固定不变**，抓一次可复用；换会话或重登后需重抓。

## 两套接口，别用错

| 场景 | 接口 | 时间能力 | 需要的凭据 |
| --- | --- | --- | --- |
| 概览 / 趋势 / 问题列表 / 详情 / 堆栈 | `/v4/api/old/*` | **只有最近 7 天**（传 30 天也只返回 7 天，页面上也写着“最近7天的数据，更多数据请前往高级搜索”） | Cookie |
| 高级搜索（历史数据） | `/v2/search` | 任意区间 | Cookie + `X-token` |

要查 7 天以前的数据，一律用 `search`。`search` 的返回里直接带每个问题最近一条崩溃的 `callStack`、机型、系统版本，不用再逐个查详情。

## 命令与字段

| 命令 | 说明 | 主要 output 字段 |
| --- | --- | --- |
| `apps` | 产品列表（含默认标记） | `appName` `appId` `pid` `isDefault` `members` `created` |
| `use` | 设/查默认产品 | 无参数时打印当前默认 |
| `summary` | 区间汇总（访问 / 崩溃 / ANR / 错误） | `date` `accessNum` `accessUser` `crashNum` `crashUser` `anrNum` … |
| `hourly` | 小时级趋势 | `date` `accessNum` `crashNum` … |
| `issues` | 问题列表（≤7 天） | `issueId` `exception` `count` `devices` `last` `keyStack` |
| `search` | 高级搜索（任意区间） | `issueId` `exception` `message` `count` `devices` `version` `model` `os` `last` `stack` |
| `issue` | 单问题详情（JSON） | 影响面、版本分布、状态 |
| `crash` | 该问题最近一次崩溃（JSON） | `callStack` `hardware` `osVersion` `crashTime` `crashHash` |
| `notes` | 处理备注（JSON） | — |
| `set-status` | 改问题处理状态（**写**，需 X-token） | 提交结果 |
| `raw` | 任意 `/v4/api/old/` 接口 | `--params "k=v&k2=v2"` |

`issues` 带状态列：`待处理(0)` / `已处理(1)` / `处理中(2)` / `转TAPD(3)`，可用 `--status 0|1|2|all` 过滤。

**改状态是写操作**，默认只预演，加 `--yes` 才提交：

```
bugly.py set-status --issue 1000001 --status 2 --note "已定位，修复中" --yes
bugly.py set-status --issue 1000001,1000003 --status 1 --yes      # 批量
```

接口是 `POST /v2/updateIssueStatus?fsn=<uuid>`，**必须带 `X-token`**，`issueIds` 传字符串、`processors` 传处理人 userId 字符串。每次提交会在问题处理记录里留痕（备注 + 时间 + 操作人），改错了在页面上改回即可。

`search` 已验证可用的过滤：`--version "3.2.39(728)"`、`--issue 1843429`、`--os-version 27`（前缀匹配）。其它筛选（状态、堆栈关键字、机型）参数名尚未确认，需要时用浏览器抓一次。

**`search` 字段有个坑**：并非每条结果都有 `crashInfo.crashDocMap`（最新崩溃详情）。没有时 CLI 自动回退到 `issueDocMap`，`exception` / `message` / `devices` / `version` 仍然有值，但 `model` / `os` / `last` / `stack` 会是空——需要这些就对该 `issueId` 单独跑一次 `bugly.py crash --issue <id>`。

输出格式参数 `-f` 放在子命令后也可以：`bugly.py search ... -f csv`。

## 用 JSON 提要打报告

`search` 会把汇总写到 stderr：`# numFound=34 crashNums=3 ...`，stdout 只有表格，方便 `> report.csv`。

## 凭据缺失时怎么处理（给 agent 的处置顺序）

原则：**能自己解决的绝不打扰用户**。按下面顺序逐级降级，不要一上来就让人手工复制。

**第 1 级：Cookie 有效** → 直接用 CLI，什么都不用做。

**第 2 级：Cookie 缺失或过期，但你有浏览器工具** → 改走「页面内 fetch」，完全不碰 Cookie：

1. 打开 `https://bugly.qq.com/v2/workbench/apps`
2. 判断是否已登录：URL 没有跳到 `graph.qq.com`，且能看到产品列表 → 已登录，可以继续
3. 注入 `scripts/install_helper.js`，之后用 `window.__bl(cmd, args)` 取数（命令：`apps`/`summary`/`hourly`/`issues`/`search`/`issue`/`crash`/`notes`/`appInfo`/`raw`）
4. 需要 X-token 时注入 `scripts/token_hook.js`，它从页面真实请求里捞，不需要用户参与

这条路 Cookie 由浏览器自动携带，**用户不需要做任何操作**。

**第 3 级：浏览器也没登录** → 这时才需要用户：

- 用浏览器接管能力请用户扫码/短信登录，说明「只需一次」
- 登录后继续走第 2 级；之后 `bugly-session` 是 5 小时滑动续期，`token-lifeTime` 约 30 天

**第 4 级：没有浏览器工具，或用户不方便登录** → 兜底才请用户 Copy as cURL，写入 `.cookie.txt` 或 `BUGLY_COOKIE`。

**别白费力气的事**：不要试图从浏览器里导出 Cookie。`Network.getAllCookies` 和 `Network.getCookies` 在内置浏览器里都返回 `UNSUPPORTED_CAPABILITY`，`document.cookie` 又读不到 HttpOnly 的 `bugly-session`——所以**导不出来**。要绕开 Cookie 只能走第 2 级的页面内 fetch。

**也不要做**：反复重试 502 / `100006`（会触发风控）；向用户索要账号密码；让用户把 Cookie 直接贴在对话里（应该写进文件或环境变量）。

> 注意：写操作（`set-status`）在页面内路线里同样只受 X-token 保护，页面上下文能拿到 token，但 `install_helper.js` 目前只封装了读命令，写操作暂时走 CLI。

### 换成别的浏览器工具 / MCP

`scripts/install_helper.js` 是纯页面 JS，**不绑定任何具体工具**——只要能「打开 bugly 页面」+「在页面上下文执行一段 JS」，就能用。换成 Playwright MCP、Chrome DevTools MCP、browser-use 或自研的浏览器 agent 都一样。

接入前确认三件事，决定你能走到哪一步：

| 能力 | 决定什么 |
| --- | --- |
| 能导航到 bugly 且复用已登录会话（非无痕、profile 持久化） | 前提。否则每次都要重新扫码 |
| 能在**主世界**执行页面 JS（不是隔离 world） | 才钩得到 X-token。隔离 world 里 `window.fetch` 是另一个对象，钩了等于没钩 |
| 有导出 cookie / storage state 的能力 | 有的话最省事：直接写回 `.cookie.txt`，CLI 全功能可用，连写操作都不用绕 |

- 只有前两条 → 读操作走 `__bl('issues', {...})`；写操作要么同一次会话里手写 `fetch` 发 POST，要么回到 CLI
- 三条齐全 → `.cookie.txt` + `.token.txt` 落盘，两条路线随便切

两个容易踩的点：

- Playwright 的 `page.evaluate` 默认就在主世界，钩子能生效；很多 MCP 的 evaluate 跑在隔离 world，钩不到请求头，要确认它是否走 CDP `Runtime.evaluate`。
- X-token 是前端 JS 现算的、同一会话内固定，**推不出来**（md5 / sha1 / crc32 各种取位都试过，不匹配 skey）。只能钩，不能算。

## 排错

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `缺少 Cookie` | 没配凭据 | 有浏览器工具就按上面第 2 级走页面内 fetch，别急着让用户复制 |
| `502 Bad Gateway` | Cookie 不完整或已过期（缺 HttpOnly 会话 Cookie） | 先按第 2 级降级；确实要修 CLI 才让用户 Copy as cURL |
| `{"code":100006}` | X-token 缺失 / 过期 | 页面内路线用 `token_hook.js` 自动取；CLI 需重新取一次 |
| 返回 HTML / 提示登录态失效 | Cookie 过期 | 重新登录后更新 Cookie |
| `issues` 条数明显偏少 | 用了 `issues` 查历史 | 改用 `search` |
| 需要官方支持 | — | Bugly 专业版有 OpenAPI，需申请 `apiID`/`AppKey`，见 `reference/endpoints.md` |

## 注意

- 私有接口，非官方 OpenAPI，字段可能随 Bugly 发版变化；`fsn` 为随机 UUID，服务端不校验。
- 仅用于读取自己产品的数据；批量拉取请控制频率，按页串行。
- **凭据是明文**：`.cookie.txt`、`.token.txt`、`.default.json` 都在 skill 目录下。别把它们提交进 Git（`echo ".cookie.txt" >> .gitignore` 之类），分享 skill 目录前先删掉。
- 接口清单与参数细节见 `reference/endpoints.md`。

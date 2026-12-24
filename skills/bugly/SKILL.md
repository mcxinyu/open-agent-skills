---
name: bugly
description: "Query and triage Tencent Bugly crash / ANR / error data from the terminal — product list, daily summary, hourly trend, issue list, advanced search, crash stacks, and issue status updates (待处理/处理中/已处理). Use when the user asks for Bugly crash data, a crash daily report, top issues, crash stacks, or asks to fix/handle Bugly crashes (remember to mark issues 处理中 when starting and 已处理 when done)."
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

## 崩溃处理工作流（重要：处理状态必须同步更新）

当用户让你「排查 / 修复 / 处理某些崩溃」时，**不要只改代码**，要按下面的节奏同步更新 Bugly 上的问题状态，避免多个会话或团队成员重复处理同一个问题：

1. **开始前 → 改为「处理中」(`--status 2`)**：一旦决定着手排查某个 issue（或从待处理列表中认领了几个），先调用：
   ```bash
   python scripts/bugly.py set-status --app <appId> --pid <pid> --issue <id1,id2> --status 2 --note "开始排查修复" --yes
   ```
2. **处理过程中**：
   - 已提交代码但还没发版 / 还没在 Bugly 观察到不再复现：保持「处理中」(2)，可补备注说明修复提交 hash。
   - 若发现某个问题之前别的会话已修过代码（可用 `notes` 或查本地 git log / 会话记录确认），只是 Bugly 状态没改：直接跳到第 3 步改为已处理。
3. **处理完成后 → 改为「已处理」(`--status 1`)**：代码修复完成（最好已编译验证）后，立即调用：
   ```bash
   python scripts/bugly.py set-status --app <appId> --pid <pid> --issue <id1,id2> --status 1 --note "修复说明与提交 hash" --yes
   ```
4. **无法修复 / 非代码问题**（如系统 ROM 原生问题、已知三方库问题暂不修）：保持「处理中」(2) 或用备注写明原因，**不要**改成「已处理」(1) 掩盖问题。
5. **写接口超时 / 501004 时的处理纪律**：
   - `set-status` 是写操作，服务端偶发响应慢或返回 `501004 系统繁忙`（曾实测非 0 状态更新出现读超时，稍后状态才落库）。**遇到超时或失败后，绝不立即连续重试**——先用 `issue --issue <id>` 查一次当前 `status`，确认确实未变更后，间隔数秒再重试一次。
   - 若服务端持续超时导致状态改不动：代码修复照常提交，并在最终回复里明确列出「代码已修复但 Bugly 状态因服务端超时未能更新的 issueId 列表」，请用户稍后手动改或重试，**不要谎报状态已改**。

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

### 2. X-token（`search` 和 `set-status` 需要，通常自动获取）

`/v4/api/old/*` 不需要，`/v2/search`、`/v2/updateIssueStatus` 必须带。

**CLI 现在会自动获取**：Bugly 服务端渲染页面 `<head>` 中直接内嵌了 `<meta name="token" content="...">`，这就是当前会话的 `X-token`。CLI 的 `load_token` 在本地 `.token.txt` / `BUGLY_TOKEN` / `--token` 都没有时会自动带 Cookie 请求一次页面解析该值并缓存到 `.token.txt`；遇到 `100006` 失效时也会自动重新拉取并重试一次。**无需用户再去 DevTools 手动复制 `X-token`**。

如需手动指定（如换会话后旧缓存失效且自动刷新失败），仍可用：`--token "..."`、`skills/bugly/.token.txt`、或环境变量 `BUGLY_TOKEN`。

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
| `search` | 高级搜索（任意区间，支持 `--active-days` / `--status`） | `issueId` `exception` `status` `message` `count` `devices` `version` `model` `os` `last` `stack` |
| `issue` | 单问题详情（JSON） | 影响面、版本分布、状态 |
| `crash` | 该问题最近一次崩溃（JSON，自动找实例 `crashHash`） | `callStack` `hardware` `osVersion` `crashTime` `crashHash`（纯系统栈问题回退聚合信息） |
| `notes` | 处理备注（JSON，自动 URL 解码 `note`） | — |
| `set-status` | 改问题处理状态（**写**，自动获取 X-token） | 提交结果 |
| `raw` | 任意 `/v4/api/old/` 接口 | `--params "k=v&k2=v2"` |

`issues` 带状态列：`待处理(0)` / `已处理(1)` / `处理中(2)` / `转TAPD(3)`，可用 `--status 0|1|2|all` 过滤。

**改状态是写操作**，默认只预演，加 `--yes` 才提交：

```
bugly.py set-status --issue 1000001 --status 2 --note "已定位，修复中" --yes
bugly.py set-status --issue 1000001,1000003 --status 1 --yes      # 批量
```

接口是 `POST /v2/updateIssueStatus?fsn=<uuid>`，**必须带 `X-token`**（CLI 自动获取），`issueIds` 传字符串。每次提交会在问题处理记录里留痕（备注 + 时间 + 操作人），改错了在页面上改回即可。

**写接口参数坑（已实测验证）**：
- `platformId` 是必填项，缺了返回 `updateIssueStatus param is not right`。
- `processors` / `newUserId` 如果传**空字符串 `""`**，后端会返回 `{"msg":"系统繁忙，请稍后再试","ret":{"code":501004}}`！为空时必须**省略该字段**。CLI 已修复这一点（只在非空时写入 body）。
- 非 0 状态更新服务端偶尔会出现读超时（甚至延迟数十秒后才落库），CLI 遇到超时会报错提示先查 `issue` 确认状态，不要盲目并发重试。

`search` 已验证可用的过滤：`--version "3.2.39(728)"`、`--issue 1843429`、`--os-version 27`（前缀匹配）、`--status 0|1|2`（单值整数，`statusList` 数组无效）。

**`search` 日期参数大坑（已实测验证）**：
1. `--from` / `--to` 对应后端的 `startDateStr` / `endDateStr`，**过滤的是问题的首次创建时间（`firstUploadTime`），而不是最近一次发生时间**！一个 9 月创建、12 月仍在崩的老问题，传 `--from 2026-12-14` 会搜不到（`numFound=0`）。如果想查「最近仍活跃的老问题」，用 `--active-days 7`（传 `date=last_7_day`）或不传日期直接查。
2. 指定 `--issue <id>` 但不传日期时，CLI 会省略日期参数直接查该 issue（不受 `firstUploadTime` 限制）。
3. 部分老问题/跨版本聚合问题的 `crashInfo.crashDocMap` 为空（此时只有 `issueDocMap`），`model` / `os` / `stack` 会是空。另外 CLI 已把 `last` 回退改为 `base.get("lastUploadTime")`（`issueDocMap` 里是 `lastUploadTime` 而不是 `uploadTime`），计数优先取 `base.get("count")`（累计崩溃次数）而非 `issueCount`。

**`crash` 为什么以前总报 `crashHash is null` / 404**：`get-last-crash` 接口强制要求同时传 `issueId` 和**单次实例的 `crashHash`**（传 issueHash 或只传 issueId 都报 `crashHash is null`）。现在 CLI 会自动先调 `get-crash-list` 取该问题的实例 `crashHash` 列表（按 uploadTime 倒序），再调 `get-last-crash`（或 `get-crash-detail`）拿完整堆栈。注意：若问题被 Bugly 标为**纯系统栈（`isSystemStack=1`）**（例如只有 `LocationManagerService` 或 `SocketInputStream` 系统帧的聚合），服务端可能只存了系统侧栈、根本没有生成个例详情文档，此时 `crash` 会返回该问题的聚合栈 `exceptionMessage` + 关键栈 + 版本分布并附 `note` 说明，而不是报错退出。

输出格式参数 `-f` 放在子命令后也可以：`bugly.py search ... -f csv`。

## 用 JSON 提要打报告

`search` 会把汇总写到 stderr：`# numFound=34 crashNums=3 ...`，stdout 只有表格，方便 `> report.csv`。

## 凭据缺失时怎么处理（给 agent 的处置顺序）

原则：**能自己解决的绝不打扰用户**。按下面顺序逐级降级，不要一上来就让人手工复制。

**第 1 级：Cookie 有效** → 直接用 CLI，什么都不用做。

**第 2 级：Cookie 缺失或过期，但你有浏览器工具** → 改走「页面内 fetch」，完全不碰 Cookie：

1. 打开 `https://bugly.qq.com/v2/workbench/apps`
2. 判断是否已登录：URL 没有跳到 `graph.qq.com`，且能看到产品列表 → 已登录，可以继续
3. 注入 `scripts/install_helper.js`，之后用 `window.__bl(cmd, args)` 调用（读命令：`apps`/`summary`/`hourly`/`issues`/`search`/`issue`/`crash`/`notes`/`appInfo`/`raw`；写命令：`set-status`，支持自动读取页面 `<meta name="token">` 作为 X-token，无需注入 `token_hook.js`）

这条路 Cookie 由浏览器自动携带，**用户不需要做任何操作**。注意：页面内改状态时同样建议「开始处理 → status=2，处理完成 → status=1」（`await window.__bl('set-status', {appId, pid, issueId, status: 2, note: '...'})`）。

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

- 只有前两条 → 读/写操作均可走 `window.__bl(...)`（新版 helper 已内置 `set-status`，token 直接读 DOM `meta[name=token]`，不依赖主世界钩子）
- 三条齐全 → `.cookie.txt` + `.token.txt` 落盘，两条路线随便切（`.token.txt` 不写也没关系，CLI 会自动抓 meta token）

补充说明：X-token 虽然在算法上推不出来，但服务端渲染页面时直接把它放在了 `<meta name="token" content="...">` 里，所以**纯 HTTP 或纯 DOM 读取都能直接拿到**，不再需要 `token_hook.js` 钩子。

## 排错

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `缺少 Cookie` | 没配凭据 | 有浏览器工具就按上面第 2 级走页面内 fetch，别急着让用户复制 |
| `502 Bad Gateway` | Cookie 不完整或已过期（缺 HttpOnly 会话 Cookie） | 先按第 2 级降级；确实要修 CLI 才让用户 Copy as cURL |
| `{"code":100006}` | X-token 缺失 / 过期 | CLI 已自动从页面 meta 刷新并重试；若仍失败说明 Cookie 登录态失效，重新登录 |
| `501004 系统繁忙` / 写接口超时 | `processors`/`newUserId` 传了空字符串（CLI 已修复自动省略）；或服务端状态更新内部慢 | 先用 `issue --issue <id>` 查状态确认是否已落库，不要立即并发重试 |
| 返回 HTML / 提示登录态失效 | Cookie 过期 | 重新登录后更新 Cookie |
| `issues` 条数明显偏少 | 用了 `issues` 查历史 | 改用 `search` |
| 需要官方支持 | — | Bugly 专业版有 OpenAPI，需申请 `apiID`/`AppKey`，见 `reference/endpoints.md` |

## 注意

- 私有接口，非官方 OpenAPI，字段可能随 Bugly 发版变化；`fsn` 为随机 UUID，服务端不校验。
- 仅用于读取自己产品的数据；批量拉取请控制频率，按页串行。
- **凭据是明文**：`.cookie.txt`、`.token.txt`、`.default.json` 都在 skill 目录下。别把它们提交进 Git（`echo ".cookie.txt" >> .gitignore` 之类），分享 skill 目录前先删掉。
- 接口清单与参数细节见 `reference/endpoints.md`。

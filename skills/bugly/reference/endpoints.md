# Bugly 控制台接口清单（2026-12 抓包所得）

来源：在 bugly.qq.com 用已登录会话逐页抓取，再在页面上下文复放验证。

## 通用约定

- 域名：`https://bugly.qq.com`
- 认证：会话 Cookie（`token-skey`、`token-lifeTime`、`qlogin_uid` 等）+ 一个 **HttpOnly 会话 Cookie**；`/v2/search` 另需请求头 `X-token`
- 每个请求带一个随机 UUID 参数 `fsn`，服务端不校验其值，仅用于链路追踪
- 响应统一包一层：`{msg, code, data, traceId, timestamp}`，`code === 200` 为成功；`/v2/search` 外层是 `{status, msg, ret}`
- **curl / python 直连 `/v4/api/old/*` 返回 502 的原因已查明**：不是 TLS 指纹拦截，而是缺 HttpOnly 会话 Cookie（`document.cookie` 里取不到）。在页面内用 `credentials: 'omit'` 请求可以 1:1 复现同样的 502，带上全 Cookie 即 200。所以只要补全 Cookie 头，纯 HTTP 客户端也能直连。
- `pid`：`1` = Android，`2` = iOS；`appId` 两种形态都存在（`1234567890`、`i1234567890`），照后台原样使用

## 已核对接口

| 方法 | 路径 | 关键参数 | 说明 |
| --- | --- | --- | --- |
| GET | `/v4/api/old/app-list` | `userId`（可省） | 产品列表，含 appId / pid / appKey / 成员数 |
| GET | `/v4/api/old/get-app-info` | `appId,pid,types=version,member,tag,channel` | 版本、成员、标签、渠道 |
| GET | `/v4/api/old/get-app-members` | `appId,platformId` | 产品成员 |
| GET | `/v4/api/old/get-summary-stat` | `appId,pid,startHour,endHour,type,version` | 区间汇总（访问/崩溃/ANR/错误） |
| GET | `/v4/api/old/get-real-time-hourly-stat` | `appId,pid,type,dataType=realTimeTrendData,version,startHour,endHour` | 小时级趋势 |
| GET | `/v4/api/old/get-issue-list` | `appId,platformId,date,sortField,sortOrder,rows,searchType,exceptionTypeList,version` | 崩溃问题列表 |
| GET | `/v4/api/old/get-top-issue` | `appId,pid,version,type,date,limit,topIssueDataType` | Top N 问题 |
| GET | `/v4/api/old/get-top-issue-hourly` | `appId,pid,version,startHour,endHour,type,limit` | 按小时的 Top 问题 |
| GET | `/v4/api/old/get-top-version-stat` | `appId,pid,version,date,type,limit` | 版本分布 Top |
| GET | `/v4/api/old/get-top-hardware-stat` | 同上 | 机型分布 Top |
| GET | `/v4/api/old/get-top-osversion-stat` | 同上 | 系统版本分布 Top |
| GET | `/v4/api/old/get-issue-info` | `appId,pid,issueId,exceptionTypeList` | 单问题详情 |
| GET | `/v4/api/old/get-last-crash` | `appId,pid,issueId` | 最近一次崩溃（含完整堆栈） |
| GET | `/v4/api/old/get-crash-detail` | `appId,pid,crashHash` | 按 crashHash 取明细 |
| GET | `/v4/api/old/get-symbol-info` | `appId,pid,version,channel,uuid` | 符号表 / dSYM 状态 |
| GET | `/v4/api/old/get-note-list` | `appId,pid,issueId` | 处理备注 |
| GET | `/v4/api/old/sel-infos` | `appId,platformId` | 筛选项（版本 / 渠道下拉） |
| GET | `/v4/api/old/get-selector-datas` | `appId,pid,types=version,member,bundle,tag,channel` | 高级搜索页的下拉选项 |
| GET | `/v2/search` | 见下文 | **高级搜索：任意时间段** |
| GET | `/v2/api/check` | `fsn` | 返回当前登录用户，非 token 来源 |
| GET | `/v4/api/cas/check` | `fsn` | 登录态探测 |
| POST | `/v2/trail/organize` | — | 前端埋点，忽略 |

## 时间参数

- `startHour` / `endHour`：`yyyyMMddHH`，闭区间，按小时返回
- `date`（列表/分布类）：`last_7_day`、`last_30_day`；分布类接口用 `yyyyMMdd` 单日
- 日维度统计需要自己把小时数据聚合

## 高级搜索：`GET /v2/search`（突破 7 天限制）

崩溃分析列表（`get-issue-list`）无论传 `last_7_day` 还是 `last_30_day`，产品侧都只返回最近 7 天，页面原话是“最近7天的数据，更多数据请前往高级搜索”。要查更早的数据只能用这个接口。

| 参数 | 说明 |
| --- | --- |
| `appId` / `pid` / `platformId` | 产品与平台，后两者同值 |
| `startDateStr` / `endDateStr` | `yyyy-MM-dd`，闭区间，服务端以此为准 |
| `date` | 仅供前端显示标签，任意跨度可传 `custom`，实测服务端不看它 |
| `start` / `rows` | 偏移 / 条数 |
| `sortField` / `sortOrder` | `matchCount`（命中次数）等，默认 `desc` |
| `useSearchTimes` | 前端查询计数器，服务端不校验具体值（1、2、3……99 都试过可用） |
| `userSearchPage` | 固定 `/v2/crash-reporting/crashes/<appId>` |
| `version` / `issueId` / `osVersion` | 已验证可用的过滤条件（`osVersion` 为前缀匹配，如 `27`） |
| `fsn` | 随机 UUID，不校验 |

**鉴权**：除 Cookie 外必须带请求头 `X-token`，缺失或乱填返回 `{"code":100006,"msg":"","data":null}`。该 token 由前端 JS 计算（疑似基于 Cookie `token-skey`，具体算法未逆向），**同一登录会话内固定不变**，可复用；换会话或重新登录后失效。

取法：CDP `Runtime.evaluate` 在主世界给 `fetch` / `XMLHttpRequest` 打钩子，触发一次页面自己的查询，读回 `X-token`（见 `scripts/token_hook.js`）。

**返回**：`{status:200, msg:'ok', ret:{appId, platformId, numFound, crashNums, anrNums, errorNums, issueList:[...]}}`

`issueList[i]` 关键字段：
- `issueId`、`issueHash`、`issueCount`、`esCount`、`esDeviceCount`
- `issueVersions[]`：`version` / `count` / `deviceCount`
- `crashInfo.crashDocMap`：`expName`、`expMessage`、`callStack`、`productVersion`、`model`、`osVer`、`channelId`、`crashTime`、`uploadTime`、`deviceId`、`userId`、`appUUID`、`sdkVersion`

注意它与 `/v4/api/old/get-issue-list` 的字段命名完全不同（`issueCount` ≠ `count`，`expName` ≠ `exceptionName`）。

## 可能的扩展点（未验证，需要时再抓包）

- 趋势按天聚合接口
- 高级搜索里状态 / 堆栈关键字 / 机型等筛选的参数名
- 崩溃个例列表与附件下载（`BuglyLog.zip`、`userExtraByteData`）

## 官方路线对照（2026-12 核对）

| 路线 | 是否给数据查询接口 | 说明 |
|---|---|---|
| Bugly 免费版（bugly.qq.com） | 无 | 官方明确不提供公开数据接口，只有 SDK 上报 + 网页控制台。本文件记录的私有接口是唯一自动化途径。 |
| Bugly 专业版 OpenAPI | 仅 `POST /v1/version/set_versions_release` | 域名 `https://api.bugly.tds.qq.com`；HmacSHA256 签名（apiID/apiKey + `X-ProductId`/`X-ProductKey`）；需向 Bugly 申请开通。文档：https://bugly.tds.tencent.com/docs/tutorial/others/openapi/ |
| 专业版 `bugly-data-analyzer` | 是（Token + SSE，非 REST） | 官方 Skill/CLI，`export BUGLY_USER_TOKEN=...` 后 `python3 scripts/run.py --product-id <id> --message "..."`；需专业版 + 产品 AI 权限。文档：https://bugly.tds.qq.com/docs/ai/data-analysis/ |

专业版指标查询窗口 180 天、个例 90 天；免费版崩溃分析仅 7 天，更长区间必须走 `/v2/search`。

## 写接口：改问题处理状态

真实请求（已实测验证，注意可选字段为空的坑）：

```
POST https://bugly.qq.com/v2/updateIssueStatus?fsn=<uuid>
Cookie: ...（含 bugly-session）
X-token: <token>            ← 必需；可直接 GET /v2/workbench/apps 解析 HTML 里的 <meta name="token" content="..."> 自动获得
Content-Type: application/json;charset=utf-8

{
  "appId": "1234567890",
  "issueIds": "1000001",            // 字符串，不是数组
  "status": 2,                      // 0 待处理 / 1 已处理 / 2 处理中 / 3 转 TAPD
  "platformId": 1,                  // 必填！缺了返回 {"msg":"updateIssueStatus param is not right","ret":null}
  "page": "crashes"
  // 可选字段：note、processors、userId、newUserId、createTime
  // 注意：可选字段为空字符串 "" 时必须整个字段省略！传 "processors":"" 或 "newUserId":"" 会触发后端
  // 返回 {"status":200,"msg":"系统繁忙，请稍后再试","ret":{"data":null,"code":501004}}。
}
```

返回：成功为 `{"status":200,"msg":"ok","ret":{"data":null,"code":200}}`（注意成功码在 `ret.code`，顶层没有 `code`）。

**实测踩坑补充（2026-12-24）**：
- 非 0 状态（0→2 或 0→1）更新接口在部分时段/部分 issue 上服务端响应极慢（15s+ 读超时），且**超时后仍可能延迟数十秒在后台落库**。遇到超时不要立即并发重试，先调 `get-issue-info` 查当前 `status` 确认。
- 写接口备注（`note`）服务端会做 `application/x-www-form-urlencoded` 编码存库，`get-note-list` 返回的 `note` 字段是 `%E9%AA%8C...` 形式的 URL 编码，客户端展示前需 `urllib.parse.unquote` 解码。

## 补充实测：`crash`（`get-last-crash`）与 `get-crash-list` / `get-crash-detail`

- `get-last-crash` **必须同时传 `issueId` 和单次实例 `crashHash`**，缺 `crashHash` 返回 404 `{"reponseCode":-1,"reponseDesc":"crashHash is null"}`；把 `issueHash` 当 `crashHash` 传会 500 或查不到。
- 获取实例 `crashHash` 的正确方式：`GET /v4/api/old/get-crash-list?appId=...&pid=1&platformId=1&issueId=...&rows=20&start=0`，返回的 `crashDatas` 是 `{crashHash: {uploadTime, productVersion, model, osVer, crashId}}` 字典，按 `uploadTime` 倒序排第一个就是最近实例。然后用该 hash 调 `get-last-crash`（带 `issueId`+`crashHash`）或 `get-crash-detail`（只带 `crashHash`）即可拿到完整 `callStack`。
- `get-crash-list` 传 `startDate`/`endDate` 会搜不到（服务端期望其它格式或只支持枚举 `date`），且 `isSystemStack=1` 的纯系统栈聚合问题可能没有对应实例详情文档，只能拿到 `get-issue-info` 里的聚合栈。

## 补充实测：`/v2/search` 的过滤维度

- `startDateStr` / `endDateStr`（`date=custom`）过滤的是 **`firstUploadTime`（问题首次上报时间）**，不是最近上报时间。查最近 N 天活跃的老问题要用 `date=last_N_day`（如 `last_1_day`、`last_3_day`、`last_7_day`、`last_30_day`）且**不带 `startDateStr`/`endDateStr`**。
- `issueId` 过滤需传**字符串**（如 `"1891872"`）；`status` 过滤传单个整数（如 `status=0`）实测生效，`statusList` 数组参数无效。
- X-token 自动获取：`GET https://bugly.qq.com/v2/workbench/apps`（带 Cookie）返回的 HTML `<head>` 里有 `<meta name="token" content="2069...">`，与 `window` 请求头里的 `X-token` 完全一致，同一登录会话内固定。

用不存在的 issueId 调用会返回 `{"msg":"updateIssueStatus is not success.","ret":{"code":500,..."hashIssueId is null"}}`——服务端是拿 issueId 反查 issueHash 再落库。

### 踩过的坑

- `/node/api/stat/update-issue-status`（新版前端代码里的路径）在免费版**不可用**：`/node/*` 404，`/v4/api/stat/*` 全部 500。
- `/v4/api/updateIssueStatus`、`/v4/api/old/updateIssueStatus`、`/v4/api/old/update-issue-status` 均 404。正确路径是 `/v2/updateIssueStatus`。
- 同 `/v2/search`，`/v2/*` 写接口都要 `X-token`。

## 完整接口清单（从前端 bundle 提取）

`/node` 前缀在免费版实际映射为 `/v4`，`/v2/xxx` 这类根路径保持原样。下表是 main.bundle.js 里的全部定义：

| 方法 | 路径（bundle 原文） | 用途 |
|---|---|---|
| GET | `/node/api/old/get-issue-list` | 问题列表（7 天） |
| GET | `/node/api/old/get-issue-info` | 问题详情 |
| GET | `/node/api/old/sel-infos` | 筛选器选项 |
| GET | `/node/api/old/get-last-crash` | 最近一次崩溃 |
| GET | `/node/api/old/get-crash-detail` | 个例详情（单个/批量） |
| GET | `/node/api/old/get-crash-attachment` | 附件 |
| GET | `/node/api/old/get-app-info` | 产品信息+版本/成员/标签/渠道 |
| GET | `/node/api/old/get-app-detail-os` / `-model` | OS / 机型分布 |
| GET | `/node/api/old/issue-version` | 版本分布 |
| GET | `/node/api/old/phone-resource` | 机型资源 |
| GET | `/node/api/old/get-symbol-info` | 符号表 |
| GET | `/node/api/old/get-note-list` | 处理备注列表 |
| POST | `/node/api/old/add-issue-note` | 添加备注 |
| POST | `/node/api/old/submit-to-tapd` | 转 TAPD |
| GET | `/node/api/old/get-workspace-id` / `get-tapd-user-list` | TAPD 关联 |
| GET | `/node/api/stat/get-issue-trend` | 问题趋势（需日期区间） |
| GET | `/node/api/stat/get-issue-real-time-stat` | 实时统计 |
| GET | `/node/api/stat/get-issue-versions` | 版本分布（新） |
| GET | `/node/api/stat/get-issue-classify-os-info` / `-model-info` | 分类分布 |
| GET | `/node/api/config/get-tags` | 标签列表 |
| POST | `/node/api/config/add-tag` / `update-tag` / `delete-tag` | 标签 CRUD |
| POST | `/node/api/config/add-issue-tag` / `delete-issue-tag` | 给问题打/取消标签 |
| POST | `/updateIssueStatus`（根路径） | 旧版状态修改（免费版不可用，见上） |
| POST | `/node/api/stat/update-issue-status` | 新版状态修改（免费版 500） |
| GET | `/shortUrl/appId/{appId}/platformId/{pid}/issueId/{issueId}/category/{category}` | 短链 |

注意 `/node/api/stat/*` 这一族在免费版全部 500，`/node/api/old/*` 才可用。

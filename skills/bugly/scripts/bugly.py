#!/usr/bin/env python3
"""bugly — 腾讯 Bugly 后台数据查询 CLI（零依赖，纯标准库）

认证：需要 bugly.qq.com 的完整 Cookie（含 HttpOnly 会话 Cookie）。
      获取方式见 SKILL.md「准备凭据」。

用法示例：
    bugly.py apps
    bugly.py summary --app i1234567890 --pid 2 --hours 24
    bugly.py issues  --app i1234567890 --pid 2 --days 7 --limit 10
    bugly.py search  --app i1234567890 --pid 2 --from 2026-06-01 --to 2026-12-24 --limit 50
    bugly.py crash   --app i1234567890 --pid 2 --issue 1000004
"""

import argparse
import datetime
import json
import os
import re
import sys
import time
import uuid
import urllib.parse
import urllib.request
import urllib.error

BASE = "https://bugly.qq.com"

# issue 处理状态：0 待处理、1 已处理、2 处理中、3 转 TAPD（3 只在部分环境出现）
STATUS_MAP = {0: "待处理", 1: "已处理", 2: "处理中", 3: "转TAPD"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
DEFAULT_COOKIE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".cookie.txt")
DEFAULT_TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".token.txt")
DEFAULT_PROFILE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".default.json")


def load_cookie(args):
    raw = args.cookie
    if not raw and args.cookie_file:
        with open(args.cookie_file, "r", encoding="utf-8") as f:
            raw = f.read()
    if not raw and os.path.exists(DEFAULT_COOKIE_FILE):
        with open(DEFAULT_COOKIE_FILE, "r", encoding="utf-8") as f:
            raw = f.read()
    if not raw:
        raw = os.environ.get("BUGLY_COOKIE", "")
    raw = (raw or "").strip()
    if not raw:
        die("缺少 Cookie：用 --cookie / --cookie-file 传入，或写入 .cookie.txt，或设置 BUGLY_COOKIE。"
            "若你有浏览器工具：优先在页面内调接口（Cookie 由浏览器自动携带），不必让用户手工复制")
    if raw.startswith("{"):
        try:
            return "; ".join("%s=%s" % (k, v) for k, v in json.loads(raw).items())
        except Exception:
            pass
    return " ".join(raw.split())


def cookie_expiry(cookie):
    """从 Cookie 里读 token-lifeTime（Unix 秒），返回本地时区的 datetime；没有则 None。"""
    m = re.search(r"token-lifeTime=(\d{9,11})", cookie or "")
    if not m:
        return None
    try:
        return datetime.datetime.fromtimestamp(int(m.group(1)))
    except Exception:
        return None


def warn_cookie_expiry(cookie):
    exp = cookie_expiry(cookie)
    if not exp:
        return
    left = (exp - datetime.datetime.now()).total_seconds()
    if left <= 0:
        sys.stderr.write("警告: Cookie 里 token-lifeTime 已过期（%s），接口大概率失败，请重新 Copy as cURL 覆盖 .cookie.txt\n"
                         % exp.strftime("%Y-%m-%d %H:%M"))
    elif left < 6 * 3600:
        sys.stderr.write("警告: Cookie 约 %.1f 小时后过期（%s），尽快重新抓一次覆盖 .cookie.txt\n"
                         % (left / 3600, exp.strftime("%Y-%m-%d %H:%M")))


def load_token(args):
    tok = args.token or os.environ.get("BUGLY_TOKEN", "")
    if not tok and os.path.exists(DEFAULT_TOKEN_FILE):
        with open(DEFAULT_TOKEN_FILE, "r", encoding="utf-8") as f:
            tok = f.read().strip()
    return tok.strip()


def die(msg, code=1):
    sys.stderr.write("错误: " + msg + "\n")
    sys.exit(code)


def _finish(status, body, cookie):
    if status == 502:
        hint = ""
        exp = cookie_expiry(cookie)
        if exp and exp <= datetime.datetime.now():
            hint = "（token-lifeTime 显示已于 %s 过期，就是这个原因）" % exp.strftime("%Y-%m-%d %H:%M")
        die("502 Bad Gateway：Cookie 不完整或已过期%s。需要包含 HttpOnly 会话 Cookie 的完整 Cookie 头"
            "（DevTools → Network → 任意 XHR → 右键 Copy as cURL，取 -H 'Cookie: ...' 那一行）。" % hint)
    if status in (301, 302, 401, 403):
        die("HTTP %s：登录态失效，请重新登录后更新 Cookie。" % status)
    if body.lstrip().startswith("<"):
        die("返回了 HTML 而不是 JSON：登录态失效或 Cookie 不对（HTTP %s）。" % status)
    try:
        return json.loads(body)
    except Exception:
        die("返回内容不是合法 JSON：%s" % body[:200])


def post_json(path, body, cookie, token=None, referer=None):
    """POST JSON，自动加 ?fsn=<uuid>。写接口一律需要 X-token。"""
    url = BASE + path + "?fsn=" + str(uuid.uuid4())
    headers = {
        "Cookie": cookie,
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json;charset=utf-8",
        "Referer": referer or (BASE + "/v2/workbench/apps"),
    }
    if token:
        headers["X-token"] = token
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", "ignore")
            status = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")
        status = e.code
    except Exception as e:
        die("网络错误: %s" % e)
    return _finish(status, raw, cookie)


def request(path, params, cookie, token=None, referer=None):
    qs = urllib.parse.urlencode({k: v for k, v in params.items() if v not in (None, "")})
    url = BASE + path + ("?" + qs if qs else "")
    headers = {
        "Cookie": cookie,
        "User-Agent": UA,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": referer or (BASE + "/v2/workbench/apps"),
    }
    if token:
        headers["X-token"] = token
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8", "ignore")
            status = r.status
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "ignore")
        status = e.code
    except Exception as e:
        die("网络错误: %s" % e)

    return _finish(status, body, cookie)


def load_default_product():
    path = DEFAULT_PROFILE_FILE
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
    return None


def save_default_product(info):
    with open(DEFAULT_PROFILE_FILE, "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)


def list_products(cookie):
    data = call_old("app-list", {}, cookie) or []
    return [{"appId": d.get("appId"), "appName": d.get("appName"), "pid": d.get("pid"),
             "members": d.get("memberCount"), "created": d.get("createTime")} for d in data]


def resolve_target(args, cookie):
    """把 --app / --product / 默认产品 归一成 (appId, pid, appName)。"""
    app, pid, name = None, getattr(args, "pid", None), None
    product = getattr(args, "product", None)
    app_arg = getattr(args, "app", None)

    if product or (not app_arg and not load_default_product()):
        products = list_products(cookie)
        if not products:
            die("当前账号下没有任何产品（或 Cookie 权限不足）。")
        if product:
            kw = product.lower()
            hits = [p for p in products
                    if kw in (p["appName"] or "").lower() or kw == str(p["appId"]).lower()]
            if not hits:
                die("没有匹配的产品 %r，可用：%s" % (product, product_summary(products)))
            if len(hits) > 1:
                die("匹配到多个产品，请用 --app 精确指定：%s" % product_summary(hits))
        else:
            die("未指定产品。用 --app / --product 指定，或先执行 `bugly.py use --product <名称>` 设置默认。\n可用：%s"
                % product_summary(products))
        app, name = hits[0]["appId"], hits[0]["appName"]
        if pid is None:
            pid = hits[0]["pid"]
    elif app_arg:
        app = app_arg
    else:
        d = load_default_product()
        app = d.get("appId")
        if pid is None:
            pid = d.get("pid")
        name = d.get("appName")

    if not app:
        die("未指定产品：用 --app / --product 指定，或先 `bugly.py use --product <名称>` 设置默认。")
    return app, int(pid if pid is not None else 2), name


def product_summary(products):
    return ", ".join("%s [%s / pid=%s]" % (p["appName"], p["appId"], p["pid"]) for p in products)


def call_old(path, params, cookie):
    """调 /v4/api/old/*，返回 data 字段内容（成功时）。"""
    params = dict(params)
    params["fsn"] = str(uuid.uuid4())
    j = request("/v4/api/old/" + path, params, cookie)
    if j.get("code") != 200:
        die("接口返回失败: code=%s msg=%s" % (j.get("code"), j.get("msg")))
    return j.get("data")


def do_search(args, cookie, token):
    if not token:
        die("高级搜索需要 X-token：用 --token 传入、写入 .token.txt 或设置 BUGLY_TOKEN。"
            "获取方式见 SKILL.md「拿 X-token」。")
    params = {
        "appId": args.app,
        "pid": args.pid,
        "platformId": args.pid,
        "start": args.start,
        "rows": args.limit,
        "startDateStr": args.date_from,
        "endDateStr": args.date_to,
        "date": "custom",
        "sortField": args.sort,
        "sortOrder": args.order,
        "useSearchTimes": 99,
        "userSearchPage": "/v2/crash-reporting/crashes/" + args.app,
        "version": args.version,
        "issueId": args.issue,
        "osVersion": args.os_version,
        "fsn": str(uuid.uuid4()),
    }
    j = request("/v2/search", params, cookie, token=token,
                referer=BASE + "/v2/crash-reporting/advanced-search/%s?pid=%s" % (args.app, args.pid))
    if j.get("code") == 100006:
        die("100006：X-token 无效或已过期，重新抓一次（见 SKILL.md「拿 X-token」）。")
    ret = j.get("ret")
    if not ret:
        die("接口返回异常: %s" % json.dumps(j, ensure_ascii=False)[:200])
    return ret


def hours_window(hours):
    now = time.localtime()
    end = time.strftime("%Y%m%d%H", now)
    start = time.strftime("%Y%m%d%H", time.localtime(time.time() - (hours - 1) * 3600))
    return start, end


def fmt_table(rows, columns):
    if not rows:
        return "（无数据）"
    widths = []
    for c in columns:
        w = len(c)
        for r in rows:
            w = max(w, len(str(r.get(c, ""))))
        widths.append(min(w, 48))
    def line(vals):
        return "  ".join(str(v)[:48].ljust(widths[i]) for i, v in enumerate(vals))
    out = [line(columns)]
    for r in rows:
        out.append(line([r.get(c, "") for c in columns]))
    return "\n".join(out)


def fmt_csv(rows, columns):
    def q(v):
        s = str(v if v is not None else "")
        return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in ',"\n') else s
    out = [",".join(columns)]
    for r in rows:
        out.append(",".join(q(r.get(c, "")) for c in columns))
    return "\n".join(out)


def emit(rows, columns, fmt):
    if fmt == "json":
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    elif fmt == "csv":
        print(fmt_csv(rows, columns))
    else:
        print(fmt_table(rows, columns))


def main():
    p = argparse.ArgumentParser(prog="bugly", description="腾讯 Bugly 后台数据查询（私有接口）")
    p.add_argument("--cookie", help="完整 Cookie 头字符串")
    p.add_argument("--cookie-file", help="Cookie 文件（一行 header 或 JSON）")
    p.add_argument("--token", help="/v2/search 需要的 X-token")
    p.add_argument("--format", "-f", choices=["table", "json", "csv"], default="table")
    sub = p.add_subparsers(dest="cmd", required=True)

    def app_common(sp):
        sp.add_argument("--app", help="appId，如 i1234567890 / 1234567890")
        sp.add_argument("--product", help="产品名（模糊匹配），如 my-app-android；与 --app 二选一")
        sp.add_argument("--pid", type=int, help="1=Android 2=iOS；省略时用产品自带平台")

    def add_fmt(sp):
        sp.add_argument("-f", "--format", choices=["table", "json", "csv"],
                        default=argparse.SUPPRESS, help="输出格式，覆盖全局 --format")

    s = sub.add_parser("apps", help="产品列表")
    s.add_argument("--user-id", default="")

    s = sub.add_parser("use", help="设置默认产品")
    s.add_argument("--app", help="appId")
    s.add_argument("--product", help="产品名（模糊匹配）")

    s = sub.add_parser("summary", help="区间汇总")
    app_common(s)
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--type", default="crash", choices=["crash", "anr", "error"])
    s.add_argument("--start-hour")
    s.add_argument("--end-hour")

    s = sub.add_parser("hourly", help="小时趋势")
    app_common(s)
    s.add_argument("--hours", type=int, default=24)
    s.add_argument("--type", default="crash", choices=["crash", "anr", "error"])
    s.add_argument("--start-hour")
    s.add_argument("--end-hour")

    s = sub.add_parser("issues", help="问题列表（仅最近 7 天）")
    app_common(s)
    s.add_argument("--days", type=int, default=7, choices=[1, 2, 7, 15, 30])
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--sort", default="uploadTime", choices=["uploadTime", "count"])
    s.add_argument("--order", default="desc")
    s.add_argument("--version")
    s.add_argument("--exc-types", default="Crash,ExtensionCrash")
    s.add_argument("--status", default="all", help="0 待处理 / 1 已处理 / 2 处理中 / all")

    s = sub.add_parser("search", help="高级搜索（任意时间段，需 token）")
    app_common(s)
    s.add_argument("--from", dest="date_from", required=True, help="yyyy-MM-dd")
    s.add_argument("--to", dest="date_to", required=True, help="yyyy-MM-dd")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--start", type=int, default=0)
    s.add_argument("--sort", default="matchCount")
    s.add_argument("--order", default="desc")
    s.add_argument("--version")
    s.add_argument("--issue")
    s.add_argument("--os-version")

    for name in ("issue", "crash", "notes"):
        s = sub.add_parser(name, help={"issue": "问题详情", "crash": "最近一次崩溃（含堆栈）", "notes": "处理备注"}[name])
        app_common(s)
        s.add_argument("--issue", required=True)

    s = sub.add_parser("set-status", help="修改问题处理状态（写操作，需 X-token）")
    app_common(s)
    s.add_argument("--issue", required=True, help="issueId，多个用逗号分隔")
    s.add_argument("--status", required=True, choices=["0", "1", "2"],
                   help="0 待处理 / 1 已处理 / 2 处理中")
    s.add_argument("--note", default="", help="处理备注")
    s.add_argument("--processors", default="", help="处理人 userId，多个用逗号分隔")
    s.add_argument("--user-id", default="", help="操作人 userId，默认取 Cookie 里的 qlogin_uid")
    s.add_argument("--yes", action="store_true", help="确认执行；不加仅预演")

    s = sub.add_parser("raw", help="任意 /v4/api/old/ 接口")
    s.add_argument("path")
    s.add_argument("--params", default="", help="k=v&k2=v2")

    for _sp in sub.choices.values():
        add_fmt(_sp)

    args = p.parse_args()
    fmt = getattr(args, "format", "table") or "table"
    cookie = load_cookie(args)
    warn_cookie_expiry(cookie)
    token = load_token(args)
    default = load_default_product() or {}

    if args.cmd == "apps":
        products = list_products(cookie)
        for x in products:
            x["isDefault"] = "→ 默认" if (default.get("appId") == x["appId"]) else ""
        emit(products, ["appName", "appId", "pid", "isDefault", "members", "created"], fmt)
        if fmt != "json":
            sys.stderr.write("\n共 %d 个产品。用 --product <名称> 或 --app <appId> 选中；"
                             "设置默认：bugly.py use --product <名称>\n" % len(products))

    elif args.cmd == "use":
        if not (args.app or args.product):
            cur = load_default_product()
            if cur:
                print("当前默认产品：%s [%s / pid=%s]" % (cur.get("appName"), cur.get("appId"), cur.get("pid")))
            else:
                print("尚未设置默认产品。")
            sys.exit(0)
        app, pid, name = resolve_target(args, cookie)
        save_default_product({"appId": app, "pid": pid, "appName": name or app})
        print("已设为默认产品：%s [%s / pid=%s]" % (name or app, app, pid))

    elif args.cmd in ("summary", "hourly"):
        args.app, args.pid, _ = resolve_target(args, cookie)
        start, end = (args.start_hour, args.end_hour) if args.start_hour else hours_window(args.hours)
        if args.cmd == "summary":
            data = call_old("get-summary-stat", {"appId": args.app, "pid": args.pid, "startHour": start,
                                                 "endHour": end, "type": args.type, "version": "-1"}, cookie)
            rows = data.get("data", []) if isinstance(data, dict) else (data or [])
            emit(rows, ["date", "accessNum", "accessUser", "crashNum", "crashUser",
                        "anrNum", "anrUser", "errorNum", "errorUser"], fmt)
        else:
            data = call_old("get-real-time-hourly-stat", {"appId": args.app, "pid": args.pid, "type": args.type,
                                                          "dataType": "realTimeTrendData", "version": "-1",
                                                          "startHour": start, "endHour": end}, cookie)
            rows = data.get("data", []) if isinstance(data, dict) else (data or [])
            emit(rows, ["date", "accessNum", "accessUser", "crashNum", "crashUser"], fmt)

    elif args.cmd == "issues":
        args.app, args.pid, _ = resolve_target(args, cookie)
        sort_field = args.sort
        if sort_field == "count":  # 服务端不认 count，会返回空列表
            sys.stderr.write("提示: sortField=count 服务端不支持（返回空），已改用 uploadTime\n")
            sort_field = "uploadTime"
        params = {
            "appId": args.app, "platformId": args.pid, "searchType": "errorType",
            "exceptionTypeList": args.exc_types, "date": "last_%d_day" % args.days,
            "sortField": sort_field, "sortOrder": args.order, "rows": args.limit,
            "version": args.version,
        }
        if args.status not in ("all", None, ""):
            params["status"] = args.status
        data = call_old("get-issue-list", params, cookie)
        rows = []
        for x in (data or {}).get("issueList", []):
            rows.append({
                "issueId": x.get("issueId"), "exception": x.get("exceptionName"),
                "status": STATUS_MAP.get(x.get("status"), x.get("status")),
                "count": x.get("count"), "devices": x.get("imeiCount"),
                "last": x.get("lastestUploadTime"), "keyStack": (x.get("keyStack") or "")[:80],
            })
        emit(rows, ["issueId", "exception", "status", "count", "devices", "last", "keyStack"], fmt)

    elif args.cmd == "search":
        args.app, args.pid, _ = resolve_target(args, cookie)
        ret = do_search(args, cookie, token)
        rows = []
        for x in ret.get("issueList", []):
            doc = (x.get("crashInfo") or {}).get("crashDocMap") or {}
            base = x.get("issueDocMap") or {}
            stack = (doc.get("callStack") or base.get("callStack") or "")
            rows.append({
                "issueId": x.get("issueId"),
                "exception": doc.get("expName") or base.get("expName"),
                "message": (doc.get("expMessage") or base.get("expMessage") or "")[:60].replace("\n", " "),
                "count": x.get("issueCount"),
                "devices": base.get("deviceCount") or x.get("esDeviceCount") or "",
                "version": doc.get("productVersion") or base.get("productVersion"),
                "model": doc.get("model"),
                "os": doc.get("osVer"),
                "last": doc.get("uploadTime") or base.get("uploadTime"),
                "stack": stack.split("\n")[0][:80],
            })
        print("# numFound=%s crashNums=%s anrNums=%s errorNums=%s" %
              (ret.get("numFound"), ret.get("crashNums"), ret.get("anrNums"), ret.get("errorNums")),
              file=sys.stderr)
        emit(rows, ["issueId", "exception", "message", "count", "devices", "version",
                    "model", "os", "last", "stack"], fmt)

    elif args.cmd == "set-status":
        args.app, args.pid, _ = resolve_target(args, cookie)
        if not token:
            die("修改状态需要 X-token：用 --token 传入、写入 .token.txt 或设置 BUGLY_TOKEN（见 SKILL.md）。")
        ids = [i.strip() for i in str(args.issue).split(",") if i.strip()]
        m = re.search(r"qlogin_uid=([0-9a-fA-F]+)", cookie)
        uid = args.user_id or (m.group(1).upper() if m else "")
        if not args.yes:
            sys.stderr.write("预演（未提交）：把 issue %s 的状态改为 %s（%s）\n"
                             % (",".join(ids), args.status, STATUS_MAP.get(int(args.status), "?")))
            sys.stderr.write("加 --yes 才真正提交。此操作会在问题处理记录里留痕，可在页面改回。\n")
            return
        for iid in ids:
            body = {
                "appId": args.app, "issueIds": iid, "status": int(args.status),
                "processors": args.processors, "note": args.note,
                "createTime": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "platformId": args.pid, "userId": uid, "newUserId": "", "page": "advancedSearch",
            }
            j = post_json("/v2/updateIssueStatus", body, cookie, token=token,
                          referer="%s/v2/crash-reporting/crashes/%s?pid=%s" % (BASE, args.app, args.pid))
            ret = j.get("ret") if isinstance(j.get("ret"), dict) else {}
            ok = j.get("code") == 200 or ret.get("code") == 200
            print("%s → %s%s" % (iid, "已提交" if ok else "失败 ",
                                 "" if ok else json.dumps(j, ensure_ascii=False)[:220]))

    elif args.cmd in ("issue", "crash", "notes"):
        args.app, args.pid, _ = resolve_target(args, cookie)
        path = {"issue": "get-issue-info", "crash": "get-last-crash", "notes": "get-note-list"}[args.cmd]
        params = {"appId": args.app, "pid": args.pid, "issueId": args.issue}
        if args.cmd == "issue":
            params["exceptionTypeList"] = "Crash,Native,ExtensionCrash"
        data = call_old(path, params, cookie)
        if args.cmd == "crash":
            stack = (data or {}).get("callStack") or ""
            data = dict(data or {})
            data["callStackLines"] = len(stack.split("\n")) if stack else 0
        print(json.dumps(data, ensure_ascii=False, indent=2))

    elif args.cmd == "raw":
        params = {}
        for pair in args.params.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                params[k] = v
        print(json.dumps(call_old(args.path, params, cookie), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()



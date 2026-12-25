#!/usr/bin/env python3
"""OpenCode cross-session messaging helper.

Only Python standard library is used. Service URL/password are discovered from:
  1. OPENCODE_SERVICE_URL / OPENCODE_SERVICE_PASSWORD
  2. $XDG_CONFIG_HOME/opencode/service.json  (default ~/.config/opencode/service.json)
  3. $XDG_STATE_HOME/opencode/service.json   (default ~/.local/state/opencode/service.json)

No machine-specific paths, ports, or session ids are hardcoded.
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Service discovery
# ---------------------------------------------------------------------------

def _xdg_config_home() -> Path:
    value = os.environ.get("XDG_CONFIG_HOME")
    return Path(value) if value else Path.home() / ".config"


def _xdg_state_home() -> Path:
    value = os.environ.get("XDG_STATE_HOME")
    return Path(value) if value else Path.home() / ".local" / "state"


def _read_service_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def discover_services() -> list[tuple[str, str]]:
    """Collect every candidate (base_url, password) pair, in priority order.

    Pairs can be mixed across sources: a service.json may provide only the url
    while another provides only the password (e.g. during/after a restart).
    """
    env_url = os.environ.get("OPENCODE_SERVICE_URL")
    env_password = os.environ.get("OPENCODE_SERVICE_PASSWORD")

    urls: list[str] = []
    passwords: list[str] = []

    if env_url:
        urls.append(env_url.rstrip("/"))
    if env_password:
        passwords.append(env_password)

    for path in (
        _xdg_config_home() / "opencode" / "service.json",
        _xdg_state_home() / "opencode" / "service.json",
    ):
        data = _read_service_json(path)
        if not data:
            continue
        value = data.get("url")
        if isinstance(value, str) and value.strip():
            candidate = value.rstrip("/")
            if candidate not in urls:
                urls.append(candidate)
        value = data.get("password")
        if isinstance(value, str) and value:
            if value not in passwords:
                passwords.append(value)

    # On Windows 0.0.0.0 in service.json is a bind address and fails with WinError 10049;
    # add a 127.0.0.1 counterpart on the same port as a fallback candidate.
    for u in list(urls):
        parsed = urllib.parse.urlparse(u)
        if parsed.hostname == "0.0.0.0":
            netloc = f"127.0.0.1:{parsed.port}" if parsed.port else "127.0.0.1"
            loopback = urllib.parse.urlunparse(parsed._replace(netloc=netloc)).rstrip("/")
            if loopback not in urls:
                urls.append(loopback)

    if not urls or not passwords:
        raise RuntimeError(
            "Cannot discover OpenCode service. Set OPENCODE_SERVICE_URL and "
            "OPENCODE_SERVICE_PASSWORD, or ensure service.json exists in the "
            "XDG config/state directory."
        )

    return [(url, password) for url in urls for password in passwords]


# Cached working pair, so we don't re-probe every candidate on every request.
_working_service: tuple[str, str] | None = None


def discover_service() -> tuple[str, str]:
    """Return (base_url, password), probing candidates until one responds."""
    global _working_service
    if _working_service:
        return _working_service

    candidates = discover_services()
    last_error: Exception | None = None
    for base, password in candidates:
        try:
            _api_request_raw("GET", "/api/info", base=base, password=password, timeout=2)
        except Exception as exc:  # try next candidate
            last_error = exc
            continue
        _working_service = (base, password)
        return _working_service

    detail = f" Last error: {last_error}" if last_error else ""
    raise RuntimeError(
        "No reachable OpenCode service among discovered candidates."
        + detail
    )


def require_session_id(explicit: str | None) -> str:
    sid = explicit or os.environ.get("OPENCODE_SESSION_ID")
    if not sid:
        raise RuntimeError("No session id: pass --session or set OPENCODE_SESSION_ID")
    return sid


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

class ApiError(RuntimeError):
    def __init__(self, status: int, message: str, body: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.body = body


def _api_request_raw(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    base: str,
    password: str,
    timeout: float = 30,
) -> bytes:
    url = base + path
    token = base64.b64encode(f"opencode:{password}".encode("utf-8")).decode("ascii")
    headers = {
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
    }
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise ApiError(exc.code, detail.strip()[:500], detail) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cannot reach OpenCode service at {base}: {exc}") from exc
    except socket.timeout as exc:
        raise RuntimeError(f"Timed out reaching OpenCode service at {base}: {exc}") from exc


def api_request(
    method: str,
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    raw: bool = False,
) -> Any:
    base, password = discover_service()
    data = _api_request_raw(method, path, payload, base=base, password=password)

    if raw or not data:
        return data
    return json.loads(data.decode("utf-8"))


# ---------------------------------------------------------------------------
# Message helpers
# ---------------------------------------------------------------------------

def message_text(item: dict[str, Any]) -> str:
    """Extract readable text from a message or inbox item."""
    if "text" in item and isinstance(item["text"], str):
        return item["text"]
    payload = item.get("payload")
    if isinstance(payload, dict) and isinstance(payload.get("text"), str):
        return payload["text"]

    chunks: list[str] = []
    for block in item.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                chunks.append(text)
    return "\n".join(chunks)


def send_message(
    to: str,
    text: str,
    *,
    kind: str = "synthetic",
    from_session: str | None = None,
    description: str | None = None,
    delivery: str | None = None,
    resume: bool | None = None,
    message_id: str | None = None,
    include_from: bool = True,
) -> dict[str, Any]:
    from_session = require_session_id(from_session)
    to = require_session_id(to)

    if include_from:
        header = (
            f"[cross-session message from {from_session}]\n"
            f"ReplyTo: {from_session}\n"
            f"FromSession: {from_session}\n\n"
            f"If a reply is needed, please use the `x-session-message-oc` skill now to reply "
            f"to session {from_session}. The skill name is exactly `x-session-message-oc`; "
            f"if it is not loaded in your context, activate/consult it first, then send "
            f"the reply with your own session id included. As a fallback, call "
            f"POST /api/session/{from_session}/synthetic with text containing your reply "
            f"and your own session id.\n\n"
        )
        text = header + text

    payload: dict[str, Any] = {"text": text}
    if description:
        payload["description"] = description
    if message_id:
        payload["id"] = message_id
    if delivery:
        if delivery not in ("steer", "queue"):
            raise RuntimeError("delivery must be 'steer' or 'queue'")
        payload["delivery"] = delivery
    if resume is not None:
        payload["resume"] = resume

    endpoint = "prompt" if kind == "prompt" else "synthetic"
    result = api_request(
        "POST",
        f"/api/session/{urllib.parse.quote(to, safe='')}/{endpoint}",
        payload,
    )
    return result.get("data", result) if isinstance(result, dict) else result


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_info(_: argparse.Namespace) -> None:
    print(json.dumps(api_request("GET", "/api/info"), ensure_ascii=False, indent=2))


def cmd_self(_: argparse.Namespace) -> None:
    print(require_session_id(None))


def cmd_send(args: argparse.Namespace) -> None:
    text = args.text
    if not text:
        text = sys.stdin.read()
    if not text.strip():
        raise RuntimeError("Message text is empty")
    result = send_message(
        args.to,
        text,
        kind=args.kind,
        from_session=args.from_session,
        description=args.description,
        delivery=args.delivery,
        resume=args.resume,
        message_id=args.id,
        include_from=not args.no_from,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_reply(args: argparse.Namespace) -> None:
    text = args.text
    if not text:
        text = sys.stdin.read()
    if not text.strip():
        raise RuntimeError("Reply text is empty")
    from_session = require_session_id(args.from_session)
    body = (
        f"[cross-session reply from {from_session} to {args.to}]\n"
        f"{text}\n\n"
        f"ReplyTo: {args.to}\n"
        f"FromSession: {from_session}\n"
    )
    result = send_message(
        args.to,
        body,
        kind="synthetic",
        from_session=from_session,
        description=f"reply to {args.to}",
        delivery=args.delivery,
        resume=args.resume,
        message_id=args.id,
        include_from=False,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cmd_sessions(args: argparse.Namespace) -> None:
    result = api_request("GET", "/api/session")
    sessions = result.get("data", result) if isinstance(result, dict) else result
    if args.json:
        print(json.dumps(sessions, ensure_ascii=False, indent=2))
        return
    for session in sessions:
        sid = session.get("id", "")
        title = session.get("title", "")
        updated = session.get("time", {}).get("updated", "")
        print(f"{sid}\t{updated}\t{title}")


def cmd_inbox(args: argparse.Namespace) -> None:
    sid = require_session_id(args.session)
    result = api_request("GET", f"/api/session/{urllib.parse.quote(sid, safe='')}/inbox")
    items = result.get("data", result) if isinstance(result, dict) else result
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    for item in items:
        print(f"--- {item.get('id')} type={item.get('type')} delivery={item.get('delivery')}")
        print(message_text(item))


def cmd_messages(args: argparse.Namespace) -> None:
    sid = require_session_id(args.session)
    query = urllib.parse.urlencode(
        {
            "order": args.order,
            "limit": str(args.limit),
            **({"type": args.type} if args.type else {}),
        }
    )
    result = api_request("GET", f"/api/session/{urllib.parse.quote(sid, safe='')}/message?{query}")
    data = result.get("data", result) if isinstance(result, dict) else result
    items = data if isinstance(data, list) else data.get("items", [])
    if args.json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    for item in items:
        print(f"--- {item.get('id')} type={item.get('type')} created={item.get('time', {}).get('created')}")
        print(message_text(item))


def cmd_wait(args: argparse.Namespace) -> None:
    sid = require_session_id(args.session)
    deadline = time.monotonic() + args.timeout
    while True:
        try:
            api_request("POST", f"/api/experimental/session/{urllib.parse.quote(sid, safe='')}/wait")
            print("idle")
            return
        except ApiError as exc:
            if exc.status == 503 and time.monotonic() < deadline:
                time.sleep(0.5)
                continue
            raise


def cmd_watch(args: argparse.Namespace) -> None:
    """Wait for a session, then print new assistant replies after since_id."""
    sid = require_session_id(args.session)
    deadline = time.monotonic() + args.timeout
    while True:
        api_request("POST", f"/api/experimental/session/{urllib.parse.quote(sid, safe='')}/wait")
        result = api_request(
            "GET",
            f"/api/session/{urllib.parse.quote(sid, safe='')}/message?order=desc&limit={args.limit}",
        )
        data = result.get("data", result) if isinstance(result, dict) else result
        items = data if isinstance(data, list) else data.get("items", [])
        replies = []
        for item in items:
            if item.get("type") != "assistant":
                continue
            if args.since_id and item.get("id") == args.since_id:
                break
            replies.append(item)
        if replies:
            for item in reversed(replies):
                print(f"--- {item.get('id')} type=assistant")
                print(message_text(item))
            return
        if time.monotonic() >= deadline:
            print("no new assistant reply", file=sys.stderr)
            return
        time.sleep(0.5)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ocmsg",
        description="OpenCode cross-session messaging helper",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="Show OpenCode service info").set_defaults(func=cmd_info)
    sub.add_parser("self", help="Print current session id").set_defaults(func=cmd_self)

    p = sub.add_parser("send", help="Send a cross-session message")
    p.add_argument("--to", required=True, help="Target session id")
    p.add_argument("--text", help="Message text; reads stdin when omitted")
    p.add_argument("--kind", choices=["synthetic", "prompt"], default="synthetic")
    p.add_argument("--from", dest="from_session", help="Sender session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--description")
    p.add_argument("--delivery", choices=["steer", "queue"])
    p.add_argument("--resume", type=lambda value: value.lower() in ("1", "true", "yes", "y"), default=None)
    p.add_argument("--id", help="Idempotent message id")
    p.add_argument("--no-from", action="store_true", help="Do not prepend sender id / reply instructions")
    p.set_defaults(func=cmd_send)

    p = sub.add_parser("reply", help="Reply to a cross-session message")
    p.add_argument("--to", required=True, help="Target session id (the ReplyTo value)")
    p.add_argument("--text", help="Reply body; reads stdin when omitted")
    p.add_argument("--from", dest="from_session", help="Sender session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--delivery", choices=["steer", "queue"])
    p.add_argument("--resume", type=lambda value: value.lower() in ("1", "true", "yes", "y"), default=None)
    p.add_argument("--id", help="Idempotent message id")
    p.set_defaults(func=cmd_reply)

    p = sub.add_parser("sessions", help="List sessions")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sessions)

    p = sub.add_parser("inbox", help="List pending inbox items")
    p.add_argument("--session", help="Session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_inbox)

    p = sub.add_parser("messages", help="List delivered messages")
    p.add_argument("--session", help="Session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--order", choices=["asc", "desc"], default="desc")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--type", help="Filter by message type")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_messages)

    p = sub.add_parser("wait", help="Wait until a session is idle")
    p.add_argument("--session", help="Session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--timeout", type=float, default=120)
    p.set_defaults(func=cmd_wait)

    p = sub.add_parser("watch", help="Wait and print new assistant replies")
    p.add_argument("--session", help="Session id; defaults to OPENCODE_SESSION_ID")
    p.add_argument("--since-id", help="Last seen message id")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--timeout", type=float, default=120)
    p.set_defaults(func=cmd_watch)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.func(args)
        return 0
    except (RuntimeError, ApiError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

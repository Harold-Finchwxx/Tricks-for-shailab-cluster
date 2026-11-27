#!/usr/bin/env python3
"""Query remaining GLM Coding Plan / Kimi Code (and optional pay-as-you-go) quota.

Usage:
  codex-cn-usage              # all configured providers
  codex-cn-usage glm kimi     # subset
  codex-cn-usage --watch 60   # refresh every 60s
  codex-cn-usage --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

CST = timezone(timedelta(hours=8))
UA = "codex-cn-usage/1.1"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
KIMI_MONTH_KEY = re.compile(
    r"(month|30d|total.?quota|total.?usage|membership|cycle|limit_total)",
    re.I,
)


def _parse_export_line(line: str) -> tuple[str, str] | None:
    s = line.strip()
    if not s or s.startswith("#") or not s.startswith("export "):
        return None
    if "=" not in s:
        return None
    k, v = s.split("=", 1)
    k = k.replace("export", "", 1).strip()
    val = v.strip().strip('"').strip("'")
    return k, val


def load_keys() -> None:
    for p in (Path.home() / ".domestic_models_env", Path.home() / ".deepseek_env"):
        if not p.is_file():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            parsed = _parse_export_line(line)
            if not parsed:
                continue
            k, val = parsed
            if val and "your-" not in val.lower():
                current = os.environ.get(k, "")
                if (not current) or ("your-" in current.lower()):
                    os.environ[k] = val
    if os.environ.get("KIMI_API_KEY") and not os.environ.get("KIMI_CODE_API_KEY"):
        os.environ["KIMI_CODE_API_KEY"] = os.environ["KIMI_API_KEY"]


def bashrc_var(name: str) -> str:
    p = Path.home() / ".bashrc"
    if not p.is_file():
        return ""
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def shell_var(name: str) -> str:
    """Read a bashrc export, following one $OTHER_VAR reference. Never prints the value."""
    found: dict[str, str] = {}
    path = Path.home() / ".bashrc"
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            text = line.strip()
            if not text or text.startswith("#"):
                continue
            if text.startswith("export "):
                text = text[7:].strip()
            if "=" not in text:
                continue
            key, value = text.split("=", 1)
            found[key.strip()] = value.strip().strip('"').strip("'")
    value = os.environ.get(name, "").strip() or found.get(name, "")
    if value.startswith("$"):
        ref = value[1:]
        if ref.startswith("{") and ref.endswith("}"):
            ref = ref[1:-1]
        value = os.environ.get(ref, "").strip() or found.get(ref, "")
    return value


def make_opener() -> urllib.request.OpenerDirector:
    proxy = os.environ.get("PROXY_URL") or bashrc_var("PROXY_URL")
    handlers: list[Any] = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def http_json(
    opener: urllib.request.OpenerDirector,
    url: str,
    headers: dict[str, str],
    timeout: int,
    method: str = "GET",
    body: bytes | None = None,
) -> dict[str, Any]:
    last: dict[str, Any] = {"ok": False, "error": "no attempt"}
    hdrs = dict(headers)
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
        try:
            with opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                data = json.loads(raw) if raw else {}
                if not isinstance(data, dict):
                    return {"ok": False, "error": f"non-object JSON from {url}"}
                data["ok"] = True
                data["_http"] = resp.status
                return data
        except urllib.error.HTTPError as exc:
            body_txt = exc.read().decode("utf-8", "replace")[:240]
            last = {"ok": False, "error": f"HTTP {exc.code}", "detail": body_txt}
            if exc.code in {403, 429, 503} and ("1010" in body_txt or "Access denied" in body_txt):
                hdrs["User-Agent"] = BROWSER_UA
                time.sleep(0.4 * (attempt + 1))
                continue
            if attempt < 2 and exc.code in {429, 502, 503, 504}:
                time.sleep(0.4 * (attempt + 1))
                continue
            return last
        except Exception as exc:
            last = {"ok": False, "error": type(exc).__name__, "detail": str(exc)[:160]}
            time.sleep(0.4 * (attempt + 1))
    return last


def http_get(opener: urllib.request.OpenerDirector, url: str, headers: dict[str, str], timeout: int) -> dict[str, Any]:
    return http_json(opener, url, headers, timeout, method="GET")


def key_ok(name: str) -> str:
    val = os.environ.get(name, "")
    if not val or "your-" in val.lower():
        return ""
    return val


def bar(used_pct: float, width: int = 18) -> str:
    used_pct = max(0.0, min(100.0, used_pct))
    fill = int(round(width * used_pct / 100.0))
    fill = min(width, fill)
    return "[" + "#" * fill + "-" * (width - fill) + "]"


def fmt_ts(value: Any) -> str:
    if value is None or value == "":
        return "-"
    try:
        if isinstance(value, (int, float)):
            sec = value / 1000.0 if value > 10_000_000_000 else float(value)
            dt = datetime.fromtimestamp(sec, tz=timezone.utc).astimezone(CST)
        else:
            s = str(value).replace("Z", "+00:00")
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            dt = dt.astimezone(CST)
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return str(value)[:19]


def to_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def pick_field(obj: Any, *names: str) -> Any:
    if not isinstance(obj, dict):
        return None
    norm = {"".join(ch for ch in str(k).lower() if ch != "_"): v for k, v in obj.items()}
    for name in names:
        key = "".join(ch for ch in name.lower() if ch != "_")
        if key in norm and norm[key] is not None:
            return norm[key]
    return None


def ratio_as_used_pct(value: Any) -> float | None:
    ratio = to_float(value)
    if ratio is None:
        return None
    if ratio <= 1.0:
        return max(0.0, min(100.0, 100.0 * ratio))
    return max(0.0, min(100.0, ratio))


def row(
    name: str,
    remaining: Any,
    total: Any,
    reset: Any,
    note: str | None = None,
    binary: bool = False,
    style: str | None = None,
    used_pct: Any = None,
    hint: str | None = None,
) -> str:
    if hint and remaining is None and used_pct is None and not binary:
        return f"  {name:<8}  {hint}"
    rem = to_float(remaining)
    tot = to_float(total)
    if style == "used_pct":
        used = to_float(used_pct)
        if used is None and rem is not None and tot and tot > 0:
            used = 100.0 * (1.0 - rem / tot)
        if used is None:
            base = f"  {name:<8}  数据不完整"
            return base + (f"  {note}" if note else "")
        left = 100.0 - used
        line = (
            f"  {name:<8} {bar(used)}  已用 {used:.2f}%  "
            f"({left:.2f}% 可用)  重置 {fmt_ts(reset)}"
        )
        if note:
            line += f"  {note}"
        return line
    if binary:
        frozen = rem is not None and rem <= 0
        used_pct = 100.0 if frozen else 0.0
        status = "已用尽" if frozen else "可用"
        line = f"  {name:<8} {bar(used_pct)}  {status}  重置 {fmt_ts(reset)}"
        if note:
            line += f"  {note}"
        return line
    if rem is None or tot is None or tot <= 0:
        base = f"  {name:<8}  数据不完整"
        return base + (f"  {note}" if note else "")
    used = max(0.0, tot - rem)
    used_pct = 100.0 * used / tot
    left_pct = 100.0 - used_pct
    line = (
        f"  {name:<8} {bar(used_pct)}  剩余 {rem:.0f}/{tot:.0f}  "
        f"({left_pct:.0f}% 可用)  重置 {fmt_ts(reset)}"
    )
    if note:
        line += f"  {note}"
    return line


def find_named_dict(obj: Any, names: set[str]) -> dict[str, Any] | None:
    want = {n.lower() for n in names}
    stack: list[Any] = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if k.lower() in want and isinstance(v, dict):
                    return v
                if isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(x for x in cur if isinstance(x, (dict, list)))
    return None


def classify_kimi_window(key: str, item: dict[str, Any] | None = None) -> str | None:
    raw = (key or "").strip()
    k = raw.lower().replace("-", "_").replace(" ", "_")
    name = ""
    if item:
        name = str(item.get("name") or item.get("title") or item.get("label") or "")
    text = f"{k} {name}".lower()
    if any(x in text for x in ("5h", "5小时", "five_hour", "five-hour", "5-hour")):
        return "5小时"
    if any(x in text for x in ("7d", "weekly", "week", "每周", "7天", "7-day")):
        return "每周"
    if KIMI_MONTH_KEY.search(k) or KIMI_MONTH_KEY.search(name.replace(" ", "_")):
        return "每月"
    if any(x in text for x in ("month", "monthly", "30d", "30天", "每月")):
        return "每月"
    return None


def kimi_item_window(item: dict[str, Any]) -> dict[str, Any]:
    remaining = item.get("remaining")
    total = item.get("limit") if item.get("limit") not in (None, "") else item.get("total")
    reset = (
        item.get("resetTime")
        or item.get("reset_time")
        or item.get("resetAt")
        or item.get("reset_at")
        or item.get("expireTime")
        or item.get("expire_time")
    )
    if remaining is None and total is None and item.get("used_ratio") is not None:
        ratio = to_float(item.get("used_ratio"))
        if ratio is not None:
            if ratio > 1.0:
                ratio = ratio / 100.0
            ratio = max(0.0, min(1.0, ratio))
            remaining = 100.0 * (1.0 - ratio)
            total = 100.0
    return {"remaining": remaining, "total": total, "reset": reset}


def cents_to_yuan(value: Any) -> float | None:
    if isinstance(value, dict):
        cents = to_float(value.get("priceInCents") if value.get("priceInCents") is not None else value.get("amount"))
    else:
        cents = to_float(value)
    if cents is None:
        return None
    return cents / 100.0


def kimi_total_quota_window(tq: dict[str, Any]) -> dict[str, Any] | None:
    has_used = "used" in tq
    has_remaining = "remaining" in tq
    if not has_used and not has_remaining:
        return None
    used = to_float(tq.get("used"))
    frozen = has_used and used is not None and used > 0
    # remaining 常年停在 99，不能当进度条。只区分可用 / 已冻结。
    return {
        "label": "每月",
        "remaining": 0 if frozen else 1,
        "total": 1,
        "reset": tq.get("resetTime") or tq.get("resetAt") or tq.get("expireTime"),
        "note": "月总额度已用尽，Kimi Code 会冻结" if frozen else "会员月总额度",
        "binary": True,
    }


def glm_reset_cards(opener: urllib.request.OpenerDirector, key: str) -> dict[str, int] | str:
    raw = http_get(
        opener,
        "https://open.bigmodel.cn/api/biz/customer-package-reset/list?targetType=PERSONAL",
        {"Authorization": key, "Accept": "application/json", "User-Agent": UA},
        timeout=20,
    )
    if not raw.get("ok"):
        return "查询失败"
    body = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    if not isinstance(body, dict):
        return "查询失败"

    def count(rows: Any) -> int:
        if not isinstance(rows, list):
            return 0
        return sum(1 for item in rows if isinstance(item, dict) and item.get("available"))

    return {"5小时": count(body.get("fiveHourResets")), "每周": count(body.get("weekResets"))}


def query_glm(opener: urllib.request.OpenerDirector) -> dict[str, Any]:
    key = key_ok("ZHIPU_CODING_API_KEY")
    if not key:
        return {"name": "GLM Coding Plan", "skipped": True, "reason": "未配置 ZHIPU_CODING_API_KEY"}
    url = "https://open.bigmodel.cn/api/monitor/usage/quota/limit"
    params = []
    plan_type = os.environ.get("ZHIPU_CODING_TYPE", "").strip()
    if plan_type:
        params.append(f"type={plan_type}")
    if params:
        url = url + "?" + "&".join(params)
    headers = {
        "Authorization": key,  # official plugin: raw key, no Bearer
        "Accept-Language": "zh-CN,zh",
        "Content-Type": "application/json",
        "User-Agent": UA,
    }
    org = os.environ.get("ZHIPU_CODING_ORG", "").strip()
    proj = os.environ.get("ZHIPU_CODING_PROJECT", "").strip()
    if org:
        headers["bigmodel-organization"] = org
    if proj:
        headers["bigmodel-project"] = proj
    raw = http_get(opener, url, headers, timeout=25)
    if not raw.get("ok"):
        return {"name": "GLM Coding Plan", "ok": False, "error": raw.get("error"), "detail": raw.get("detail")}
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    limits = data.get("limits") if isinstance(data, dict) else []
    windows: list[dict[str, Any]] = []
    if isinstance(limits, list):
        rows = [x for x in limits if isinstance(x, dict)]

        def glm_label(item: dict[str, Any]) -> str:
            typ = str(item.get("type") or "")
            unit = item.get("unit")
            number = item.get("number")
            if typ in {"CREDIT_LIMIT", "TOKENS_LIMIT"}:
                if unit == 3:
                    return f"{int(number) if number else 5}小时"
                if unit == 6:
                    return "每周"
                if unit == 5 or number == 30:
                    return "每月"
                return "额度"
            if typ == "TIME_LIMIT":
                return "每月MCP"
            return typ or "额度"

        def glm_rank(item: dict[str, Any]) -> tuple[int, int]:
            label = glm_label(item)
            order = {"5小时": 0, "每周": 1, "每月": 2, "每月MCP": 3}
            return (order.get(label, 9), int(item.get("number") or 0))

        rows.sort(key=glm_rank)
        for item in rows:
            total = item.get("usage")
            remaining = item.get("remaining")
            if remaining is None and item.get("percentage") is not None and to_float(total):
                remaining = float(total) * (100.0 - float(item.get("percentage"))) / 100.0
            windows.append(
                {
                    "label": glm_label(item),
                    "remaining": remaining,
                    "total": total,
                    "used": item.get("currentValue"),
                    "used_pct": item.get("percentage"),
                    "reset": item.get("nextResetTime"),
                }
            )
    if isinstance(data, dict) and not any(str(w.get("label", "")).startswith("每月") for w in windows):
        mcp_total = data.get("monthlyMCPLimit") or data.get("monthlyMCP") or data.get("monthlyMcpLimit")
        mcp_rem = data.get("monthlyMCPRemaining") or data.get("monthlyMcpRemaining")
        mcp_used = data.get("monthlyMCPUsage") or data.get("monthlyMcpUsage")
        if mcp_rem is None and mcp_total is not None and mcp_used is not None:
            try:
                mcp_rem = float(mcp_total) - float(mcp_used)
            except (TypeError, ValueError):
                mcp_rem = None
        if mcp_rem is not None or mcp_total is not None:
            windows.append(
                {
                    "label": "每月MCP",
                    "remaining": mcp_rem,
                    "total": mcp_total,
                    "reset": data.get("monthlyMCPReset") or data.get("nextResetTime"),
                }
            )
        monthly_pct = data.get("monthlyPercent") or data.get("monthlyPercentage")
        if monthly_pct is not None and not any(str(w.get("label")) == "每月" for w in windows):
            try:
                used_pct = float(monthly_pct)
                windows.append(
                    {
                        "label": "每月",
                        "remaining": 100.0 - used_pct,
                        "total": 100.0,
                        "reset": data.get("monthlyReset") or data.get("nextResetTime"),
                    }
                )
            except (TypeError, ValueError):
                pass
    return {
        "name": "GLM Coding Plan",
        "ok": True,
        "level": (data or {}).get("level") if isinstance(data, dict) else None,
        "windows": windows,
        "cards": glm_reset_cards(opener, key),
    }


def kimi_web_token() -> str:
    raw = key_ok("KIMI_AUTH_TOKEN") or key_ok("KIMI_WEB_TOKEN")
    if not raw:
        return ""
    raw = raw.strip()
    if raw.lower().startswith("kimi-auth="):
        raw = raw.split("=", 1)[1].strip()
    if raw.lower().startswith("bearer "):
        raw = raw[7:].strip()
    return raw.strip().strip('"').strip("'")


def parse_kimi_subscription_stats(raw: dict[str, Any]) -> dict[str, Any] | None:
    bal = pick_field(raw, "subscriptionBalance", "subscription_balance")
    if not isinstance(bal, dict):
        bal = raw
    used = ratio_as_used_pct(pick_field(bal, "amountUsedRatio", "amount_used_ratio"))
    if used is None:
        return None
    code_used = ratio_as_used_pct(pick_field(bal, "kimiCodeUsedRatio", "kimi_code_used_ratio"))
    expire = pick_field(bal, "expireTime", "expire_time")
    note = "会员总额度"
    if code_used is not None:
        kimi_used = max(0.0, used - code_used)
        note = f"会员总额度  Code {code_used:.2f}% / Kimi {kimi_used:.2f}%"
    return {
        "label": "每月",
        "style": "used_pct",
        "used_pct": used,
        "remaining": max(0.0, 100.0 - used),
        "total": 100.0,
        "reset": expire,
        "note": note,
    }


def query_kimi_profile(opener: urllib.request.OpenerDirector, api_key: str) -> str | None:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": UA,
    }
    for url in ("https://api.kimi.ai/coding/v1/me", "https://api.kimi.com/coding/v1/me"):
        last = http_get(opener, url, headers, timeout=18)
        if last.get("ok"):
            name = last.get("user_level_name") or last.get("userLevelName")
            if isinstance(name, str) and name.strip():
                return name.strip()
            return None
    return None


def query_kimi_subscription_monthly(opener: urllib.request.OpenerDirector) -> dict[str, Any]:
    token = kimi_web_token()
    if not token:
        return {"missing_token": True}
    headers = {
        "Authorization": f"Bearer {token}",
        "Cookie": f"kimi-auth={token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": BROWSER_UA,
        "Connect-Protocol-Version": "1",
        "x-msh-platform": "web",
        "r-timezone": "Asia/Shanghai",
    }
    last: dict[str, Any] = {"ok": False, "error": "no url"}
    for url in (
        "https://www.kimi.com/apiv2/kimi.gateway.membership.v2.MembershipService/GetSubscriptionStats",
        "https://kimi.moonshot.cn/apiv2/kimi.gateway.membership.v2.MembershipService/GetSubscriptionStats",
    ):
        last = http_json(opener, url, headers, timeout=8, method="POST", body=b"{}")
        if last.get("ok"):
            parsed = parse_kimi_subscription_stats(last)
            if parsed:
                return parsed
            return {"error": "会员接口未返回总使用量"}
    err = str(last.get("error") or "失败")
    detail = str(last.get("detail") or "")
    if "401" in err or "unauthenticated" in detail.lower():
        return {"error": "会员 token 无效或已过期，请重新复制 kimi-auth"}
    return {"error": err}


def query_kimi(opener: urllib.request.OpenerDirector) -> dict[str, Any]:
    key = key_ok("KIMI_CODE_API_KEY")
    if not key:
        return {"name": "Kimi Code", "skipped": True, "reason": "未配置 KIMI_CODE_API_KEY"}
    headers = {
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "User-Agent": UA,
    }
    last: dict[str, Any] = {"ok": False, "error": "no url"}
    data: dict[str, Any] | None = None
    for url in (
        "https://api.kimi.ai/coding/v1/usages",
        "https://api.kimi.com/coding/v1/usages",
    ):
        last = http_get(opener, url, headers, timeout=18)
        if last.get("ok"):
            data = last
            break
    if data is None:
        return {"name": "Kimi Code", "ok": False, "error": last.get("error"), "detail": last.get("detail")}

    windows: list[dict[str, Any]] = []
    used_labels: set[str] = set()

    def add_window(win: dict[str, Any]) -> None:
        label = str(win.get("label") or "")
        if not label or label in used_labels:
            return
        windows.append(win)
        used_labels.add(label)

    usages = data.get("usages") if isinstance(data.get("usages"), dict) else {}
    if usages:
        for key_name, item in usages.items():
            if not isinstance(item, dict):
                continue
            if str(key_name).lower() in {"totalquota", "total_quota", "monthlyquota", "monthquota"}:
                continue
            if (
                "remaining" not in item
                and "limit" not in item
                and "total" not in item
                and "used_ratio" not in item
            ):
                continue
            label = classify_kimi_window(str(key_name), item)
            if not label:
                continue
            add_window({"label": label, **kimi_item_window(item)})
    tq = find_named_dict(data, {"totalQuota", "total_quota", "monthlyQuota", "monthQuota"})
    if tq and "每月" not in used_labels:
        monthly = kimi_total_quota_window(tq)
        if monthly:
            add_window(monthly)
    if "5小时" not in used_labels:
        limits = data.get("limits") if isinstance(data.get("limits"), list) else []
        if limits and isinstance(limits[0], dict):
            detail = limits[0].get("detail") if isinstance(limits[0].get("detail"), dict) else limits[0]
            if isinstance(detail, dict):
                add_window({"label": "5小时", **kimi_item_window(detail)})
    if "每周" not in used_labels:
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        if usage:
            add_window({"label": "每周", **kimi_item_window(usage)})
    # 会员「总使用量」只在 www.kimi.com 的 GetSubscriptionStats 里。
    # 集群出口会被 Cloudflare/反爬拦截（常超时或 1010），默认不再请求。
    if "每月" not in used_labels:
        if os.environ.get("KIMI_USAGE_WEB", "").strip() == "1":
            web_monthly = query_kimi_subscription_monthly(opener)
            if web_monthly.get("label"):
                add_window(web_monthly)
            elif web_monthly.get("error"):
                add_window({"label": "每月", "hint": str(web_monthly.get("error"))})
            else:
                add_window(
                    {
                        "label": "每月",
                        "hint": "仅能在 kimi.com 会员页查看；本机访问会被反爬拦截",
                    }
                )
        else:
            add_window(
                {
                    "label": "每月",
                    "hint": "仅能在 kimi.com 会员页查看；本机访问会被反爬拦截",
                }
            )
    booster = data.get("booster_wallet") if isinstance(data.get("booster_wallet"), dict) else {}
    if not booster:
        booster = data.get("boosterWallet") if isinstance(data.get("boosterWallet"), dict) else {}
    extra = None
    if booster:
        bal = booster.get("balance")
        amount = None
        if isinstance(bal, (int, float, str)):
            amount = bal
        elif isinstance(bal, dict):
            amount = bal.get("remaining") or bal.get("amount") or bal.get("balance")
            if isinstance(amount, dict):
                amount = None
        extra = {"booster": amount, "status": booster.get("status")}
        month_lim = cents_to_yuan(booster.get("monthlyChargeLimit"))
        month_used = cents_to_yuan(booster.get("monthlyUsed"))
        if month_lim is not None and month_lim > 0:
            extra["booster_month_limit"] = month_lim
            extra["booster_month_used"] = month_used if month_used is not None else 0.0
            add_window(
                {
                    "label": "加油包月额",
                    "remaining": month_lim - extra["booster_month_used"],
                    "total": month_lim,
                    "note": "元",
                }
            )
    order = {"每月": 0, "5小时": 1, "每周": 2, "每月MCP": 3, "加油包月额": 4}
    windows.sort(key=lambda w: order.get(str(w.get("label")), 9))
    level = query_kimi_profile(opener, key)
    return {
        "name": "Kimi Code",
        "ok": True,
        "level": level,
        "windows": windows,
        "extra": extra,
        "cards": "没有重置卡",
    }


def query_deepseek(opener: urllib.request.OpenerDirector) -> dict[str, Any]:
    key = key_ok("DEEPSEEK_API_KEY")
    if not key:
        return {"name": "DeepSeek 按量", "skipped": True, "reason": "未配置 DEEPSEEK_API_KEY"}
    raw = http_get(
        opener,
        "https://api.deepseek.com/user/balance",
        {"Authorization": f"Bearer {key}", "Accept": "application/json", "User-Agent": UA},
        timeout=20,
    )
    if not raw.get("ok"):
        return {"name": "DeepSeek 按量", "ok": False, "error": raw.get("error"), "detail": raw.get("detail")}
    infos = raw.get("balance_infos") or (raw.get("data") or {}).get("balance_infos")
    lines = []
    if isinstance(infos, list):
        for item in infos:
            if not isinstance(item, dict):
                continue
            lines.append(
                {
                    "currency": item.get("currency"),
                    "total": item.get("total_balance"),
                    "granted": item.get("granted_balance"),
                    "topped": item.get("topped_up_balance"),
                }
            )
    return {
        "name": "DeepSeek 按量",
        "ok": True,
        "balances": lines,
        "available": raw.get("is_available"),
        "cards": "按量余额，没有重置卡",
    }


def codex_window_label(seconds: Any) -> str | None:
    try:
        hours = float(seconds) / 3600.0
    except (TypeError, ValueError):
        return None
    if 4 <= hours <= 6:
        return "5小时"
    if 6 * 24 <= hours <= 8 * 24:
        return "每周"
    if 27 * 24 <= hours <= 32 * 24:
        return "每月"
    return None


def codex_reset_cards(payload: dict[str, Any]) -> dict[str, int]:
    rows = payload.get("credits") if isinstance(payload.get("credits"), list) else []
    grouped: dict[str, int] = {}
    available = 0
    for item in rows:
        if not isinstance(item, dict) or str(item.get("status") or "") != "available":
            continue
        available += 1
        label = codex_window_label(item.get("limit_window_seconds"))
        if label is None:
            kind = item.get("type") or item.get("window") or item.get("credit_type")
            label = str(kind) if isinstance(kind, str) and kind else ""
        if label:
            grouped[label] = grouped.get(label, 0) + 1
    if grouped:
        return grouped
    try:
        count = int(payload.get("available_count") if payload.get("available_count") is not None else available)
    except (TypeError, ValueError):
        count = available
    return {"可用": count}


def query_codex(_opener: urllib.request.OpenerDirector) -> dict[str, Any]:
    name = "Codex / ChatGPT"
    lib = "/wangxuanxu/bin/.humanize24-lib"
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        from humanize24.quotaguard import _opener, fetch_codex_quota, refresh_chatgpt_tokens
    except Exception:
        return {"name": name, "ok": False, "error": "未安装 humanize24"}
    auth = Path.home() / ".codex" / "auth.json"
    if not auth.is_file():
        return {"name": name, "skipped": True, "reason": "未登录 Codex"}
    try:
        opener = _opener(shell_var("HUMANIZE24_CODEX_PROXY") or None)
        access, _account = refresh_chatgpt_tokens(auth, opener)
        usage, credits = fetch_codex_quota(opener, access, _account)
    except Exception as exc:
        detail = str(exc)
        if any(token in detail for token in ("eyJ", "sk-", "Bearer")):
            detail = ""
        return {"name": name, "ok": False, "error": type(exc).__name__, "detail": detail[:160]}
    rate = usage.get("rate_limit") if isinstance(usage.get("rate_limit"), dict) else {}
    windows: list[dict[str, Any]] = []
    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for key in ("primary_window", "secondary_window"):
        window = rate.get(key)
        if isinstance(window, dict):
            candidates.append(window)
    extra = usage.get("additional_rate_limits")
    if isinstance(extra, list):
        candidates.extend(item for item in extra if isinstance(item, dict))
    for window in candidates:
        label = codex_window_label(window.get("limit_window_seconds")) or "额度"
        if label in seen:
            continue
        seen.add(label)
        windows.append(
            {
                "label": label,
                "style": "used_pct",
                "used_pct": window.get("used_percent"),
                "reset": window.get("reset_at") or window.get("resets_at"),
            }
        )
    level = usage.get("plan_type") or rate.get("plan_type")
    return {
        "name": name,
        "ok": True,
        "level": level,
        "windows": windows,
        "cards": codex_reset_cards(credits if isinstance(credits, dict) else {}),
    }


PROVIDERS = {
    "codex": query_codex,
    "glm": query_glm,
    "kimi": query_kimi,
    "deepseek": query_deepseek,
}


def render(results: list[dict[str, Any]]) -> str:
    now = datetime.now(tz=CST).strftime("%Y-%m-%d %H:%M:%S")
    out = [f"codex-cn 用量  {now} CST"]
    for item in results:
        name = item.get("name") or "?"
        if item.get("skipped"):
            out.append(f"\n[{name}] 跳过 — {item.get('reason')}")
            continue
        if not item.get("ok"):
            err = item.get("error") or "失败"
            detail = item.get("detail") or ""
            # never echo secrets that might appear in URLs
            out.append(f"\n[{name}] 查询失败：{err}")
            if detail and "sk-" not in str(detail) and "Bearer" not in str(detail):
                out.append(f"  {detail}")
            continue
        level = item.get("level")
        title = f"\n[{name}]" + (f"  档位 {level}" if level else "")
        out.append(title)
        windows = item.get("windows") or []
        if windows:
            for w in windows:
                out.append(
                    row(
                        str(w.get("label")),
                        w.get("remaining"),
                        w.get("total"),
                        w.get("reset"),
                        w.get("note"),
                        bool(w.get("binary")),
                        w.get("style"),
                        w.get("used_pct"),
                        w.get("hint"),
                    )
                )
        extra = item.get("extra") or {}
        if extra.get("booster") not in (None, "", 0, "0"):
            out.append(f"  加油包   余额 {extra.get('booster')}  ({extra.get('status') or '-'})")
        balances = item.get("balances") or []
        for b in balances:
            out.append(
                f"  {b.get('currency') or '余额'}  总计 {b.get('total')}  "
                f"(赠送 {b.get('granted')} / 充值 {b.get('topped')})"
            )
        cards = item.get("cards")
        if isinstance(cards, str) and cards:
            out.append(f"  重置卡   {cards}")
        elif isinstance(cards, dict) and cards:
            parts = [f"{label} {count} 张" for label, count in cards.items()]
            out.append("  重置卡   " + "，".join(parts))
        if item.get("available") is False:
            out.append("  账户当前不可用")
    out.append("")
    return "\n".join(out)


def collect(names: list[str], opener: urllib.request.OpenerDirector) -> list[dict[str, Any]]:
    results = []
    for name in names:
        fn = PROVIDERS[name]
        results.append(fn(opener))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="查询 Codex 与国产模型套餐剩余用量、重置卡")
    parser.add_argument("providers", nargs="*", choices=sorted(PROVIDERS), help="默认：已配置 Key 的套餐")
    parser.add_argument("--watch", type=int, metavar="SEC", help="每隔 SEC 秒刷新（Ctrl+C 退出）")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args()

    load_keys()
    opener = make_opener()
    if args.providers:
        names = args.providers
    else:
        names = ["codex", "glm", "kimi"]
        if key_ok("DEEPSEEK_API_KEY"):
            names.append("deepseek")

    def once() -> tuple[list[dict[str, Any]], str]:
        results = collect(names, opener)
        return results, render(results)

    if args.watch:
        interval = max(15, args.watch)
        try:
            while True:
                results, text = once()
                if args.json:
                    print(json.dumps(results, ensure_ascii=False, indent=2))
                else:
                    sys.stdout.write("\033[2J\033[H")
                    sys.stdout.write(text)
                    sys.stdout.write(f"（每 {interval}s 刷新，Ctrl+C 退出）\n")
                    sys.stdout.flush()
                time.sleep(interval)
        except KeyboardInterrupt:
            print()
            return 0

    results, text = once()
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print(text, end="")
    hard = [r for r in results if not r.get("ok") and not r.get("skipped") and r.get("name") != "DeepSeek 按量"]
    return 1 if hard else 0


if __name__ == "__main__":
    raise SystemExit(main())

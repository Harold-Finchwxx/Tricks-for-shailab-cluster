#!/usr/bin/env python3
"""Per-model token usage aligned to each subscription window.

Official plan meters (5h / week / month) come from the vendor APIs.
Per-model token rows use the vendor model-usage API when it exists (GLM).
Kimi and ChatGPT meters are account-level; model rows for those plans are
this machine's Codex and qodercn session logs, labeled as such.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

CST = ZoneInfo("Asia/Shanghai")
SCRIPT = Path(__file__).resolve()
USAGE_PY = SCRIPT.parent / "codex_cn_usage.py"


def load_usage():
    import importlib.util

    spec = importlib.util.spec_from_file_location("codex_cn_usage", USAGE_PY)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"missing {USAGE_PY}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.load_keys()
    return module


def fmt_int(value: float | int | None) -> str:
    if value is None:
        return "-"
    return f"{int(round(float(value))):,}"


def fmt_pct(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}%"


def parse_time(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        raw = float(value)
        if raw > 10_000_000_000:
            raw /= 1000.0
        return datetime.fromtimestamp(raw, tz=CST)
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CST)
    return parsed.astimezone(CST)


def plan_of(model: str) -> str:
    name = model.lower()
    if "glm" in name or name.startswith("zhipu"):
        return "glm"
    if "kimi" in name or name.startswith("k3") or "/k3" in name:
        return "kimi"
    if "deepseek" in name:
        return "deepseek"
    if name.startswith("gpt") or "codex" in name:
        return "codex"
    return "other"


def short_model(model: str) -> str:
    if "/" in model:
        return model.split("/", 1)[1]
    return model


class LocalUsage:
    def __init__(self) -> None:
        self.rows: list[tuple[datetime, str, str, int]] = []

    def add(self, when: datetime, model: str, tokens: int) -> None:
        if tokens <= 0 or not model:
            return
        self.rows.append((when.astimezone(CST), plan_of(model), short_model(model), tokens))

    def totals(self, plan: str, start: datetime, end: datetime) -> list[tuple[str, int]]:
        bucket: dict[str, int] = defaultdict(int)
        for when, row_plan, model, tokens in self.rows:
            if row_plan == plan and start <= when <= end:
                bucket[model] += tokens
        return sorted(bucket.items(), key=lambda item: item[1], reverse=True)


def scan_local(since: datetime) -> LocalUsage:
    usage = LocalUsage()
    cutoff = since.timestamp()
    scan_codex(usage, Path.home() / ".codex" / "sessions", cutoff)
    scan_qoder(usage, Path.home() / ".qoder-cn" / "projects", cutoff)
    return usage


def scan_codex(usage: LocalUsage, root: Path, cutoff: float) -> None:
    if not root.is_dir():
        return
    for path in root.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                continue
        except OSError:
            continue
        model = ""
        seen: set[str] = set()
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                if "turn_context" not in line and "token_usage_record" not in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if obj.get("type") == "turn_context":
                    found = (obj.get("payload") or {}).get("model")
                    if isinstance(found, str) and found:
                        model = found
                    continue
                if obj.get("type") != "token_usage_record":
                    continue
                payload = obj.get("payload") or {}
                response_id = str(payload.get("response_id") or "")
                if response_id and response_id in seen:
                    continue
                if response_id:
                    seen.add(response_id)
                when = parse_time(obj.get("timestamp"))
                info = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
                try:
                    tokens = int(info.get("total_tokens") or 0)
                except (TypeError, ValueError):
                    tokens = 0
                if when is not None:
                    usage.add(when, model or "unknown", tokens)


def scan_qoder(usage: LocalUsage, root: Path, cutoff: float) -> None:
    if not root.is_dir():
        return
    for path in root.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                continue
        except OSError:
            continue
        seen: set[str] = set()
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                if '"usage"' not in line or '"model"' not in line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                message = obj.get("message") if isinstance(obj.get("message"), dict) else None
                if not message:
                    continue
                model = message.get("model")
                info = message.get("usage") if isinstance(message.get("usage"), dict) else None
                if not isinstance(model, str) or not info:
                    continue
                message_id = str(message.get("id") or obj.get("uuid") or "")
                if message_id and message_id in seen:
                    continue
                if message_id:
                    seen.add(message_id)
                when = parse_time(obj.get("timestamp"))
                tokens = 0
                for key in (
                    "input_tokens",
                    "output_tokens",
                    "cache_read_input_tokens",
                    "cache_creation_input_tokens",
                ):
                    try:
                        tokens += int(info.get(key) or 0)
                    except (TypeError, ValueError):
                        pass
                if when is not None:
                    usage.add(when, model, tokens)


def glm_model_tokens(u: Any, opener: Any, start: datetime, end: datetime) -> list[tuple[str, int]]:
    key = u.key_ok("ZHIPU_CODING_API_KEY")
    if not key:
        return []
    query = urllib.parse.urlencode(
        {
            "startTime": start.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S"),
            "endTime": end.astimezone(CST).strftime("%Y-%m-%d %H:%M:%S"),
        }
    )
    raw = u.http_json(
        opener,
        "https://open.bigmodel.cn/api/monitor/usage/model-usage?" + query,
        {"Authorization": key, "Accept": "application/json", "User-Agent": u.UA},
        25,
    )
    data = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    rows = data.get("modelSummaryList") if isinstance(data.get("modelSummaryList"), list) else []
    parsed: list[tuple[str, int]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("modelName") or "")
        try:
            tokens = int(item.get("totalTokens") or 0)
        except (TypeError, ValueError):
            tokens = 0
        if name and tokens > 0:
            parsed.append((name, tokens))
    parsed.sort(key=lambda item: item[1], reverse=True)
    return parsed


def meter_line(label: str, remaining: Any, total: Any, reset: datetime | None, note: str = "") -> str:
    reset_text = reset.astimezone(CST).strftime("%m-%d %H:%M") if reset else "-"
    extra = f"  {note}" if note else ""
    if remaining is None and total is None:
        return f"  {label:<8} {extra}".rstrip()
    try:
        rem = float(remaining)
        cap = float(total) if total is not None else None
    except (TypeError, ValueError):
        return f"  {label:<8} 剩余 {remaining}  重置 {reset_text}{extra}"
    if cap and cap > 0 and cap != 100:
        pct = 100.0 * rem / cap
        return f"  {label:<8} 剩余 {fmt_int(rem)}/{fmt_int(cap)}（{fmt_pct(pct)}）  重置 {reset_text}{extra}"
    return f"  {label:<8} 剩余 {fmt_pct(rem)}  重置 {reset_text}{extra}"


def model_block(rows: list[tuple[str, int]], empty: str) -> list[str]:
    if not rows:
        return [f"    {empty}"]
    return [f"    {name:<22} {fmt_int(tokens)} tokens" for name, tokens in rows]


def section_glm(u: Any, opener: Any, now: datetime) -> list[str]:
    lines = ["", "[GLM Coding Plan]"]
    result = u.query_glm(opener)
    if result.get("skipped"):
        lines.append(f"  跳过 — {result.get('reason')}")
        return lines
    if not result.get("ok"):
        lines.append(f"  查询失败：{result.get('error') or '失败'}")
        return lines
    if result.get("level"):
        lines[1] += f"  档位 {result['level']}"
    lines.append("  套餐额度与分模型 tokens 不是同一单位，不能相加。分模型来自官方 model-usage。")
    windows = result.get("windows") or []
    wanted = {"5小时": 5, "每周": 24 * 7}
    seen_month = False
    for window in windows:
        label = str(window.get("label") or "")
        reset = parse_time(window.get("reset"))
        lines.append(meter_line(label, window.get("remaining"), window.get("total"), reset))
        if label in wanted:
            hours = wanted[label]
            start = (reset - timedelta(hours=hours)) if reset else (now - timedelta(hours=hours))
            if start > now:
                start = now - timedelta(hours=hours)
            rows = glm_model_tokens(u, opener, start, now)
            lines.extend(model_block(rows, "该窗口没有模型调用"))
        elif label.startswith("每月"):
            seen_month = True
    if not seen_month:
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        lines.append("  每月     当前套餐接口没有月总额度")
        lines.append("  本月分模型 tokens（不是套餐限额）：")
        lines.extend(model_block(glm_model_tokens(u, opener, month_start, now), "本月没有模型调用"))
    return lines


def section_kimi(u: Any, opener: Any, local: LocalUsage, now: datetime) -> list[str]:
    lines = ["", "[Kimi Code]"]
    result = u.query_kimi(opener)
    if result.get("skipped"):
        lines.append(f"  跳过 — {result.get('reason')}")
        return lines
    if not result.get("ok"):
        lines.append(f"  查询失败：{result.get('error') or '失败'}")
        return lines
    if result.get("level"):
        lines[1] += f"  档位 {result['level']}"
    lines.append("  官方用量是整份套餐的比例，不按模型拆。下面的模型行是本机 Codex/qodercn 会话。")
    spans = {"5小时": timedelta(hours=5), "每周": timedelta(days=7)}
    saw_month = False
    for window in result.get("windows") or []:
        label = str(window.get("label") or "")
        if label.startswith("每月"):
            saw_month = True
        reset = parse_time(window.get("reset"))
        lines.append(
            meter_line(label, window.get("remaining"), window.get("total"), reset, str(window.get("hint") or ""))
        )
        if label in spans and reset is not None:
            start = reset - spans[label]
            lines.extend(model_block(local.totals("kimi", start, now), "本机该窗口没有 Kimi 模型记录"))
    if not saw_month:
        lines.append("  每月     会员总使用量只在 kimi.com，本机不访问该页")
    return lines


def codex_proxy() -> str | None:
    for name in ("HUMANIZE24_CODEX_PROXY",):
        raw = os.environ.get(name, "").strip()
        if raw:
            return raw
    bashrc = Path.home() / ".bashrc"
    if not bashrc.is_file():
        return None
    for line in bashrc.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if text.startswith("export "):
            text = text[len("export ") :]
        if text.startswith("HUMANIZE24_CODEX_PROXY="):
            return text.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def codex_window_label(seconds: Any) -> tuple[str, timedelta] | None:
    try:
        hours = float(seconds) / 3600.0
    except (TypeError, ValueError):
        return None
    if 4 <= hours <= 6:
        return "5小时", timedelta(hours=5)
    if 6 * 24 <= hours <= 8 * 24:
        return "每周", timedelta(days=7)
    if 27 * 24 <= hours <= 32 * 24:
        return "每月", timedelta(days=30)
    return None


def section_codex(local: LocalUsage, now: datetime) -> list[str]:
    lines = ["", "[Codex / ChatGPT]"]
    lines.append("  官方额度是整份订阅的使用比例，不按模型拆。模型行是本机 Codex 会话。")
    seen: set[str] = set()
    try:
        sys.path.insert(0, "/wangxuanxu/bin/.humanize24-lib")
        from humanize24.quotaguard import _opener, fetch_codex_quota, refresh_chatgpt_tokens

        opener = _opener(codex_proxy())
        access, account = refresh_chatgpt_tokens(Path.home() / ".codex" / "auth.json", opener)
        usage, _credits = fetch_codex_quota(opener, access, account)
        rate = usage.get("rate_limit") if isinstance(usage.get("rate_limit"), dict) else {}
        candidates = []
        for key in ("primary_window", "secondary_window"):
            window = rate.get(key)
            if isinstance(window, dict):
                candidates.append(window)
        extra = usage.get("additional_rate_limits")
        if isinstance(extra, list):
            candidates.extend(item for item in extra if isinstance(item, dict))
        for window in candidates:
            labeled = codex_window_label(window.get("limit_window_seconds"))
            if labeled is None:
                continue
            label, span = labeled
            if label in seen:
                continue
            seen.add(label)
            used = window.get("used_percent")
            remaining = None if used is None else 100.0 - float(used)
            reset = parse_time(window.get("reset_at") or window.get("resets_at"))
            lines.append(meter_line(label, remaining, 100, reset))
            start = (reset - span) if reset else (now - span)
            lines.extend(model_block(local.totals("codex", start, now), "本机该窗口没有 GPT 模型记录"))
    except Exception as exc:
        lines.append(f"  官方额度查询失败：{type(exc).__name__}")
    for label, span in (("5小时", timedelta(hours=5)), ("每周", timedelta(days=7))):
        if label in seen:
            continue
        lines.append(f"  {label:<8} 当前订阅接口没有这个窗口")
        lines.extend(model_block(local.totals("codex", now - span, now), "本机该窗口没有 GPT 模型记录"))
    if "每月" not in seen:
        lines.append("  每月     当前 ChatGPT 用量接口没有月总额度")
    return lines


def section_deepseek(u: Any, opener: Any, local: LocalUsage, now: datetime) -> list[str]:
    lines = ["", "[DeepSeek]"]
    result = u.query_deepseek(opener)
    if result.get("skipped"):
        lines.append(f"  跳过 — {result.get('reason')}")
        return lines
    if not result.get("ok"):
        lines.append(f"  查询失败：{result.get('error') or '失败'}")
        return lines
    lines.append("  按量余额，没有 5 小时 / 每周 / 每月套餐限额。")
    for item in result.get("balances") or []:
        lines.append(
            f"  余额 {item.get('currency') or ''} {item.get('total')}（赠送 {item.get('granted')} / 充值 {item.get('topped')}）"
        )
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    lines.append("  本月本机分模型 tokens：")
    lines.extend(model_block(local.totals("deepseek", month_start, now), "本机本月没有 DeepSeek 模型记录"))
    return lines


def build_report() -> str:
    u = load_usage()
    opener = u.make_opener()
    now = datetime.now(tz=CST)
    since = now - timedelta(days=32)
    local = scan_local(since)
    lines = [f"分模型用量  {now.strftime('%Y-%m-%d %H:%M')} CST"]
    lines.extend(section_codex(local, now))
    lines.extend(section_glm(u, opener, now))
    lines.extend(section_kimi(u, opener, local, now))
    lines.extend(section_deepseek(u, opener, local, now))
    other = local.totals("other", now.replace(day=1, hour=0, minute=0, second=0, microsecond=0), now)
    if other:
        lines.append("")
        lines.append("[其他本机模型]  本月 tokens，未对应上面的 5 小时/周/月套餐")
        lines.extend(model_block(other, ""))
    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    if "--json" in sys.argv:
        print(json.dumps({"text": build_report()}, ensure_ascii=False))
    else:
        sys.stdout.write(build_report())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

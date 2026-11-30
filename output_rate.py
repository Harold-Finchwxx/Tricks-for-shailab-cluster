#!/usr/bin/env python3
"""Show output token rate for Codex, codex-cn, qodercn, and Codex→qodercn calls.

Codex has no status-line item for tokens/second. qodercn can print one line
from `statusLine.command`. Numbers are end-of-request averages: generated
tokens divided by the time from the first logged output of that request until
usage is written. That includes time-to-first-token and excludes idle time
between requests. It is not a live decode counter.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any


def parse_time(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if number > 10_000_000_000:
            number /= 1000.0
        if number < 1_000_000_000:
            return None
        return number
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.isdigit():
            return parse_time(int(text))
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(text).timestamp()
        except ValueError:
            return None
    return None


def tail_lines(path: Path, max_bytes: int) -> list[bytes]:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        size = handle.tell()
        handle.seek(max(0, size - max_bytes))
        data = handle.read()
    if size > max_bytes:
        cut = data.find(b"\n")
        if cut >= 0:
            data = data[cut + 1 :]
    return [line for line in data.splitlines() if line.strip()]


def newest(pattern_root: Path, pattern: str) -> Path | None:
    if not pattern_root.is_dir():
        return None
    files = list(pattern_root.rglob(pattern))
    if not files:
        return None
    return max(files, key=lambda item: item.stat().st_mtime)


def fmt_rate(generated: float, seconds: float) -> str | None:
    if generated <= 0 or seconds < 0.3 or seconds > 180:
        return None
    return f"{generated / seconds:.1f} tok/s"


def estimate_tokens(text: str) -> int:
    """Rough token estimate when the provider leaves usage at zero."""
    if not text:
        return 0
    cjk = 0
    other = 0
    for char in text:
        code = ord(char)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3040 <= code <= 0x30FF
            or 0xAC00 <= code <= 0xD7AF
        ):
            cjk += 1
        elif not char.isspace():
            other += 1
    return cjk + max(1, other // 4) if (cjk or other) else 0


def head_session_meta(path: Path) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    try:
        with path.open("rb") as handle:
            data = handle.read(200_000)
    except OSError:
        return meta
    for raw in data.splitlines():
        if not raw.startswith(b"{"):
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        if obj.get("type") == "session_meta" and isinstance(payload, dict):
            return payload
    return meta


def sqlite_thread_provider(thread_id: str) -> str:
    if not thread_id:
        return ""
    db = Path.home() / ".codex" / "state_5.sqlite"
    if not db.is_file():
        return ""
    try:
        import sqlite3

        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        row = con.execute(
            "select model_provider from threads where id = ? limit 1",
            (thread_id,),
        ).fetchone()
        con.close()
    except Exception:
        return ""
    if not row:
        return ""
    return str(row[0] or "")


def rollout_thread_id(path: Path) -> str:
    name = path.name
    try:
        target = path.readlink()
        name = Path(str(target).replace(" (deleted)", "")).name
    except OSError:
        pass
    # rollout-...-<uuid>.jsonl
    stem = name[:-6] if name.endswith(".jsonl") else name
    parts = stem.split("-")
    if len(parts) >= 5:
        return "-".join(parts[-5:])
    return ""


def codex_provider(path: Path) -> str:
    meta = head_session_meta(path)
    provider = str(meta.get("model_provider") or "")
    if not provider:
        provider = sqlite_thread_provider(str(meta.get("id") or rollout_thread_id(path)))
    for raw in reversed(tail_lines(path, 4 * 1024 * 1024)):
        if b"turn_context" not in raw:
            continue
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        if isinstance(payload.get("model_provider"), str) and payload["model_provider"]:
            return str(payload["model_provider"])
        if isinstance(payload.get("model"), str) and not provider:
            model = payload["model"].lower()
            if model.startswith("gpt-") or model.startswith("o") or "codex" in model:
                return "openai"
            if model.startswith(("k3", "glm", "deepseek", "qwen")):
                return "domestic"
    return provider or "openai"


def live_codex_rollout_paths() -> list[Path]:
    """Rollouts still opened by a live Codex process, including unlinked files.

    Humanize long-runs keep writing after `~/.codex/sessions` is wiped; the
    inode remains reachable through /proc/<pid>/fd/<n>.
    """
    found: list[Path] = []
    seen: set[str] = set()
    proc = Path("/proc")
    for item in proc.iterdir():
        if not item.name.isdigit():
            continue
        try:
            cmdline = (item / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "codex" not in cmdline or "output_rate" in cmdline:
            continue
        fd_dir = item / "fd"
        if not fd_dir.is_dir():
            continue
        for fd in fd_dir.iterdir():
            try:
                target = str(fd.readlink())
            except OSError:
                continue
            if "rollout-" not in target or ".jsonl" not in target:
                continue
            key = target.replace(" (deleted)", "")
            if key in seen:
                continue
            try:
                if fd.stat().st_size <= 0:
                    continue
            except OSError:
                continue
            seen.add(key)
            found.append(fd)
    return found


def codex_rollout_candidates() -> list[Path]:
    paths: list[Path] = []
    root = Path.home() / ".codex" / "sessions"
    if root.is_dir():
        paths.extend(root.rglob("rollout-*.jsonl"))
    # Prefer a single readable handle per thread id.
    by_thread: dict[str, tuple[float, Path]] = {}
    for path in paths + live_codex_rollout_paths():
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        thread = rollout_thread_id(path) or str(path)
        current = by_thread.get(thread)
        if current is None or mtime >= current[0]:
            by_thread[thread] = (mtime, path)
    return [item[1] for item in by_thread.values()]


def newest_codex(provider: str) -> Path | None:
    best: tuple[float, Path] | None = None
    want_domestic = provider == "domestic"
    for path in codex_rollout_candidates():
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        prov = codex_provider(path)
        is_domestic = prov == "domestic"
        if is_domestic != want_domestic:
            continue
        if best is None or mtime > best[0]:
            best = (mtime, path)
    return best[1] if best else None


def qoder_content_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    texts: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            texts.append(value)
            return
        if isinstance(value, dict):
            kind = value.get("type")
            if kind in {"text", "thinking", "reasoning"} and isinstance(value.get("text"), str):
                texts.append(value["text"])
                return
            if kind == "tool_use":
                texts.append(str(value.get("name") or ""))
                payload = value.get("input")
                if isinstance(payload, str):
                    texts.append(payload)
                elif payload is not None:
                    texts.append(json.dumps(payload, ensure_ascii=False))
                return
            for child in value.values():
                walk(child)
            return
        if isinstance(value, list):
            for child in value:
                walk(child)

    walk(content)
    return "".join(texts)


def qoder_request_key(obj: dict[str, Any]) -> str:
    anchor = obj.get("requestTokenAnchor") if isinstance(obj.get("requestTokenAnchor"), dict) else {}
    if isinstance(anchor.get("requestId"), str) and anchor["requestId"]:
        return str(anchor["requestId"])
    message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
    if isinstance(message.get("id"), str) and message["id"]:
        return str(message["id"])
    return str(obj.get("timestamp") or obj.get("ts") or "")


SKIP_START_TYPES = {
    "assistant",
    "active-leaf",
    "runtime-config",
    "workspace-directories",
    "file-history-snapshot",
    "ai-title",
    "last-prompt",
    "worktree-state",
}


def qoder_rate(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    rows: list[dict[str, Any]] = []
    for raw in tail_lines(path, 2 * 1024 * 1024):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and parse_time(obj.get("timestamp") or obj.get("ts")):
            rows.append(obj)
    if not rows:
        return None

    groups: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for index, obj in enumerate(rows):
        if obj.get("type") != "assistant":
            continue
        message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
        key = qoder_request_key(obj)
        if not key:
            key = f"idx:{index}"
        group = groups.get(key)
        if group is None:
            group = {
                "index": index,
                "timestamp": obj.get("timestamp") or obj.get("ts"),
                "model": str(message.get("model") or ""),
                "texts": [],
                "output": 0,
            }
            groups[key] = group
            order.append(key)
        if message.get("model"):
            group["model"] = str(message["model"])
        group["timestamp"] = obj.get("timestamp") or obj.get("ts") or group["timestamp"]
        group["index"] = index
        group["texts"].append(qoder_content_text(message))
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
        output = usage.get("output_tokens")
        if isinstance(output, (int, float)) and output > group["output"]:
            group["output"] = int(output)

    if not order:
        return None

    for key in reversed(order):
        group = groups[key]
        end = parse_time(group.get("timestamp"))
        start = None
        for earlier in range(int(group["index"]) - 1, -1, -1):
            previous = rows[earlier]
            if previous.get("type") in SKIP_START_TYPES:
                continue
            start = parse_time(previous.get("timestamp") or previous.get("ts"))
            if start is not None:
                break
        seconds = None if start is None or end is None else end - start
        output = int(group.get("output") or 0)
        estimated = False
        if output <= 0:
            output = estimate_tokens("".join(group["texts"]))
            estimated = bool(output)
        if output <= 0:
            continue
        rate = None if seconds is None else fmt_rate(float(output), seconds)
        note = "按回复正文估算 token（日志未带 usage）" if estimated else None
        return {
            "model": str(group.get("model") or ""),
            "output": output,
            "seconds": seconds,
            "rate": rate,
            "note": note,
            "estimated": estimated,
            "source": str(path),
        }
    return None


def qoder_segment_rate(path: Path) -> dict[str, Any] | None:
    """Rate from qodercn session segment logs (ask-qoder / CLI)."""
    if not path.is_file():
        return None
    last_req: dict[str, Any] | None = None
    last_pair: dict[str, Any] | None = None
    for raw in tail_lines(path, 2 * 1024 * 1024):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        kind = obj.get("type")
        data = obj.get("data") if isinstance(obj.get("data"), dict) else {}
        if kind == "model.request.started":
            last_req = obj
            continue
        if kind != "model.response.completed":
            continue
        start = parse_time((last_req or {}).get("ts"))
        end = parse_time(obj.get("ts"))
        output = data.get("output_tokens")
        model = str(data.get("model") or "")
        seconds = None if start is None or end is None else end - start
        last_pair = {
            "model": model,
            "output": int(output) if isinstance(output, (int, float)) else 0,
            "seconds": seconds,
            "source": str(path),
        }
        last_req = None
    if not last_pair:
        return None
    seconds = last_pair.get("seconds")
    output = int(last_pair.get("output") or 0)
    last_pair["rate"] = None if not isinstance(seconds, float) else fmt_rate(float(output), seconds)
    last_pair["note"] = None if output > 0 else "接口未返回 output_tokens"
    return last_pair


def newest_qoder_transcript() -> Path | None:
    project = newest(Path.home() / ".qoder-cn" / "projects", "*.jsonl")
    root = Path.home() / ".qoder-cn" / "logs" / "sessions"
    segment = None
    if root.is_dir():
        usable: list[Path] = []
        for path in root.rglob("*.jsonl"):
            try:
                if path.stat().st_size < 4096:
                    continue
            except OSError:
                continue
            try:
                with path.open("rb") as handle:
                    head = handle.read(64_000)
                    handle.seek(0, 2)
                    size = handle.tell()
                    handle.seek(max(0, size - 64_000))
                    tail = handle.read()
            except OSError:
                continue
            blob = head + tail
            if (
                b"model.response.completed" not in blob
                and b'"type":"assistant"' not in blob
                and b'"type": "assistant"' not in blob
            ):
                continue
            usable.append(path)
        if usable:
            segment = max(usable, key=lambda item: item.stat().st_mtime)
    candidates = [item for item in (project, segment) if item is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item.stat().st_mtime)


def live_qoder_cwds() -> list[str]:
    rows: list[str] = []
    proc = Path("/proc")
    for item in proc.iterdir():
        if not item.name.isdigit():
            continue
        try:
            raw = (item / "cmdline").read_bytes()
        except OSError:
            continue
        text = raw.replace(b"\x00", b" ").decode("utf-8", "replace")
        if "qoderclicn" not in text and "/qodercn" not in text:
            continue
        if "ask-qoder" in text or "output_rate" in text:
            continue
        try:
            cwd = os.readlink(item / "cwd")
        except OSError:
            continue
        if cwd and cwd not in rows:
            rows.append(cwd)
    return rows


def qoder_project_dir_for_cwd(cwd: str) -> Path | None:
    if not cwd:
        return None
    name = "-" + cwd.strip("/").replace("/", "-")
    path = Path.home() / ".qoder-cn" / "projects" / name
    return path if path.is_dir() else None


def settings_qoder_model() -> str:
    path = Path.home() / ".qoder-cn" / "settings.json"
    if not path.is_file():
        return ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    model = payload.get("model")
    if isinstance(model, dict):
        return str(model.get("name") or "")
    return str(model or "")


def ask_qoder_session_ids() -> set[str]:
    root = Path.home() / ".cache" / "humanize"
    ids: set[str] = set()
    if not root.is_dir():
        return ids
    for path in root.rglob("qoder-run.raw"):
        try:
            if path.stat().st_size < 8:
                continue
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict) and payload.get("session_id"):
            ids.add(str(payload["session_id"]))
    return ids


def newest_project_transcript(root: Path | None = None) -> Path | None:
    base = root or (Path.home() / ".qoder-cn" / "projects")
    if not base.is_dir():
        return None
    files = list(base.rglob("*.jsonl") if root is None else base.glob("*.jsonl"))
    if not files:
        return None
    return max(files, key=lambda item: item.stat().st_mtime)


def qoder_any_rate() -> dict[str, Any] | None:
    """Interactive qodercn only. Codex-invoked ask-qoder is shown separately."""
    preferred: list[Path] = []
    for cwd in live_qoder_cwds():
        project = qoder_project_dir_for_cwd(cwd)
        if project is None:
            continue
        newest_here = newest_project_transcript(project)
        if newest_here is not None:
            preferred.append(newest_here)

    wanted = settings_qoder_model()
    skip_ids = ask_qoder_session_ids()
    all_projects = list((Path.home() / ".qoder-cn" / "projects").rglob("*.jsonl")) if (Path.home() / ".qoder-cn" / "projects").is_dir() else []
    all_projects.sort(key=lambda item: item.stat().st_mtime, reverse=True)

    candidates: list[Path] = []
    seen: set[str] = set()
    for path in preferred + all_projects:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.stem in skip_ids:
            continue
        candidates.append(path)

    # Prefer live cwd transcripts, then the configured interactive model.
    for path in candidates[:30]:
        rate = qoder_rate(path)
        if not rate:
            continue
        if preferred and path in preferred:
            return rate
        if wanted and rate.get("model") == wanted:
            return rate
    for path in candidates[:30]:
        rate = qoder_rate(path)
        if rate:
            return rate
    for path in preferred + all_projects[:10]:
        rate = qoder_rate(path)
        if rate:
            return rate
    return None


def codex_rate(path: Path) -> dict[str, Any] | None:
    usages: list[dict[str, Any]] = []
    items: list[tuple[float, str]] = []
    model = ""
    for raw in tail_lines(path, 8 * 1024 * 1024):
        try:
            obj = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        kind = obj.get("type")
        when = parse_time(obj.get("timestamp"))
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        if kind == "turn_context" and isinstance(payload.get("model"), str):
            model = payload["model"]
        if kind == "token_usage_record" and when:
            usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
            output = usage.get("output_tokens")
            if isinstance(output, (int, float)):
                reasoning = usage.get("reasoning_output_tokens")
                usages.append(
                    {
                        "time": when,
                        "output": int(output),
                        "reasoning": int(reasoning) if isinstance(reasoning, (int, float)) else 0,
                    }
                )
        elif kind == "response_item" and when:
            meta = payload.get("internal_chat_message_metadata_passthrough")
            created = parse_time(meta.get("create_time")) if isinstance(meta, dict) else None
            if created and 0 <= when - created <= 180:
                when = min(when, created)
            items.append((when, str(payload.get("type") or "")))
    if not usages:
        return None
    current = usages[-1]
    previous = usages[-2]["time"] if len(usages) > 1 else current["time"] - 180
    window = [item for item in items if previous < item[0] <= current["time"] + 0.001]
    starts = [
        item[0]
        for item in window
        if item[1] in {"reasoning", "message", "function_call", "custom_tool_call"}
    ]
    start = min(starts) if starts else None
    seconds = None if start is None else current["time"] - start
    # If first-item timing collapses (common on long domestic rolls), fall back
    # to the gap between successive token_usage_record events.
    gap = current["time"] - previous if len(usages) > 1 else None
    if (seconds is None or seconds < 0.3) and isinstance(gap, float) and 0.3 <= gap <= 180:
        seconds = gap
    generated = current["output"] + current["reasoning"]
    return {
        "model": model,
        "output": current["output"],
        "reasoning": current["reasoning"],
        "seconds": seconds,
        "rate": None if seconds is None else fmt_rate(float(generated), seconds),
        "source": str(path),
    }


def ask_qoder_raw_files() -> list[Path]:
    root = Path.home() / ".cache" / "humanize"
    if not root.is_dir():
        return []
    return sorted(root.rglob("qoder-run.raw"), key=lambda item: item.stat().st_mtime, reverse=True)


def model_from_ask_qoder_dir(directory: Path) -> str:
    metadata = directory / "metadata.md"
    if metadata.is_file():
        for line in metadata.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("model:"):
                value = line.split(":", 1)[1].strip()
                if value:
                    return value
    cmd = directory / "qoder-run.cmd"
    if cmd.is_file():
        text = cmd.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"--model\s+(\S+)", text)
        if match:
            return match.group(1)
    return ""


def load_ask_qoder_payload(raw_path: Path) -> dict[str, Any] | None:
    try:
        text = raw_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        # Some runs append NDJSON; take the last object that looks like a result.
        last = None
        for line in text.splitlines():
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                last = obj
        payload = last
    return payload if isinstance(payload, dict) else None


def ask_qoder_rate_from_payload(raw_path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    model = model_from_ask_qoder_dir(raw_path.parent)
    model_usage = payload.get("modelUsage")
    if not model and isinstance(model_usage, dict) and model_usage:
        model = str(next(iter(model_usage.keys())))
    usage = payload.get("usage") if isinstance(payload.get("usage"), dict) else {}
    output = usage.get("output_tokens")
    if not isinstance(output, (int, float)):
        output = 0
    if isinstance(model_usage, dict):
        for info in model_usage.values():
            if not isinstance(info, dict):
                continue
            value = info.get("outputTokens") or info.get("output_tokens")
            if isinstance(value, (int, float)) and value > output:
                output = value
    duration_ms = payload.get("duration_api_ms") or payload.get("duration_ms")
    seconds = float(duration_ms) / 1000.0 if isinstance(duration_ms, (int, float)) else None
    estimated = False
    if (not output) and isinstance(payload.get("result"), str):
        output = estimate_tokens(payload["result"])
        estimated = bool(output)
    session_id = str(payload.get("session_id") or "")
    last_round = None
    if session_id:
        root = Path.home() / ".qoder-cn" / "logs" / "sessions"
        if root.is_dir():
            matches = [item for item in root.rglob("*.jsonl") if session_id in str(item)]
            if matches:
                last_round = qoder_segment_rate(max(matches, key=lambda item: item.stat().st_mtime))
    rate = None
    note = None
    display_seconds = seconds
    display_output = int(output or 0)
    if last_round and isinstance(last_round.get("seconds"), float) and last_round["seconds"] >= 0.3:
        if last_round.get("output"):
            display_output = int(last_round["output"])
            display_seconds = float(last_round["seconds"])
            estimated = False
            rate = fmt_rate(float(display_output), display_seconds)
        else:
            note = f"末轮 {last_round['seconds']:.1f}s"
    if rate is None and display_output and isinstance(display_seconds, float):
        if 0.3 <= display_seconds <= 180:
            rate = fmt_rate(float(display_output), display_seconds)
        elif display_seconds > 180:
            rate = f"{display_output / display_seconds:.1f} tok/s"
            note = (note + "；" if note else "") + "整次调用超过 3 分钟"
    if estimated:
        note = (note + "；" if note else "") + "按最终回复篇幅估算 token"
    if display_output == 0:
        note = (note + "；" if note else "") + "接口未返回 output_tokens"
    return {
        "model": model or "qodercn",
        "output": display_output,
        "reasoning": 0,
        "seconds": display_seconds,
        "rate": rate,
        "note": note,
        "turns": payload.get("num_turns"),
        "source": str(raw_path),
        "kind": "codex→qodercn",
        "estimated": estimated,
    }


def ask_qoder_rate() -> dict[str, Any] | None:
    files = ask_qoder_raw_files()
    if not files:
        return None
    newest = files[0]
    # In-progress ask-qoder leaves an empty raw beside a cmd file.
    if newest.stat().st_size == 0 or load_ask_qoder_payload(newest) is None:
        model = model_from_ask_qoder_dir(newest.parent)
        started = None
        cmd = newest.parent / "qoder-run.cmd"
        if cmd.is_file():
            for line in cmd.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("# Timestamp:"):
                    started = parse_time(line.split(":", 1)[1].strip())
                    break
        elapsed = None
        if started is not None:
            elapsed = max(0.0, time.time() - started)
        else:
            elapsed = max(0.0, time.time() - newest.stat().st_mtime)
        return {
            "model": model or "qodercn",
            "output": 0,
            "reasoning": 0,
            "seconds": elapsed,
            "rate": None,
            "note": f"进行中（已跑 {elapsed:.0f}s）" if elapsed is not None else "进行中",
            "turns": None,
            "source": str(newest),
            "kind": "codex→qodercn",
            "estimated": False,
        }
    for raw_path in files:
        payload = load_ask_qoder_payload(raw_path)
        if payload is None:
            continue
        return ask_qoder_rate_from_payload(raw_path, payload)
    return None


def one_line(model: str, detail: str) -> str:
    label = model or "模型"
    return f"{label}  {detail}"


def qoder_statusline() -> int:
    raw = "" if sys.stdin.isatty() else sys.stdin.read()
    payload: dict[str, Any] = {}
    if raw.strip():
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                payload = loaded
        except json.JSONDecodeError:
            payload = {}
    model_info = payload.get("model") if isinstance(payload.get("model"), dict) else {}
    model = str(model_info.get("display_name") or model_info.get("id") or "")
    transcript = payload.get("transcript_path")
    rate = qoder_rate(Path(transcript)) if isinstance(transcript, str) and transcript else None
    if rate is None:
        rate = qoder_any_rate()
    if rate and rate.get("model"):
        model = model or str(rate["model"])
    context = payload.get("context_window") if isinstance(payload.get("context_window"), dict) else {}
    remaining = context.get("remaining_percentage")
    parts: list[str] = []
    if isinstance(remaining, (int, float)):
        parts.append(f"上下文剩余 {remaining:.0f}%")
    if rate and rate.get("rate") and isinstance(rate.get("seconds"), float):
        prefix = "约 " if rate.get("estimated") else ""
        parts.append(
            f"输出 {prefix}{rate['rate']}（{rate['output']} tok / {rate['seconds']:.1f}s）"
        )
    elif rate and isinstance(rate.get("seconds"), float) and rate.get("output"):
        # Still show a rate for long turns that exceed the normal window.
        seconds = float(rate["seconds"])
        output = int(rate["output"])
        if seconds >= 0.3:
            prefix = "约 " if rate.get("estimated") else ""
            parts.append(f"输出 {prefix}{output / seconds:.1f} tok/s（{output} tok / {seconds:.1f}s）")
        else:
            parts.append(f"输出 {output} tok")
    elif rate and rate.get("output"):
        parts.append(f"输出 {rate['output']} tok")
    else:
        parts.append("输出 —")
    print(one_line(model, "  ".join(parts)), flush=True)
    return 0


def section(title: str, rate: dict[str, Any] | None, empty: str) -> list[str]:
    lines = [f"[{title}]"]
    if not rate:
        lines.append(f"  {empty}")
        return lines
    if rate.get("model"):
        lines.append(f"  模型 {rate['model']}")
    output = int(rate.get("output") or 0)
    reasoning = int(rate.get("reasoning") or 0)
    seconds = rate.get("seconds")
    approx = "约 " if rate.get("estimated") else ""
    if rate.get("rate") and isinstance(seconds, float):
        if reasoning:
            lines.append(
                f"  生成 {output + reasoning} tok（输出 {output} + 推理 {reasoning}） / {seconds:.1f}s = {approx}{rate['rate']}"
            )
        else:
            lines.append(f"  输出 {output} tok / {seconds:.1f}s = {approx}{rate['rate']}")
    elif isinstance(seconds, float) and output and seconds >= 0.3:
        lines.append(f"  输出 {output} tok / {seconds:.1f}s = {approx}{output / seconds:.1f} tok/s")
    elif isinstance(seconds, float):
        lines.append(f"  输出 {output} tok，耗时 {seconds:.1f}s，这段不够算稳定速率")
    else:
        lines.append(f"  输出 {output} tok，这段耗时不够算速率")
    if rate.get("turns"):
        lines.append(f"  轮次 {rate['turns']}")
    if rate.get("note"):
        lines.append(f"  说明 {rate['note']}")
    lines.append("  含首 token 等待，不含两次请求之间的空闲。")
    return lines


def main() -> int:
    if "--qoder-statusline" in sys.argv:
        return qoder_statusline()
    openai_path = newest_codex("openai")
    domestic_path = newest_codex("domestic")
    lines = ["输出速率"]
    lines.extend(
        section("Codex", codex_rate(openai_path) if openai_path else None, "没有可读的 Codex 会话")
    )
    lines.append("")
    lines.extend(
        section(
            "Codex-cn",
            codex_rate(domestic_path) if domestic_path else None,
            "没有可读的 codex-cn 会话",
        )
    )
    lines.append("")
    lines.extend(section("qodercn", qoder_any_rate(), "没有可读的 qodercn 会话"))
    lines.append("")
    lines.extend(
        section(
            "Codex → qodercn",
            ask_qoder_rate(),
            "没有可读的 Codex 调用 qodercn 记录",
        )
    )
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Nudge stalled Codex, codex-cn, and qodercn sessions with a user-like 继续.

Only transient failures are retried: model capacity, an explicit request to
switch models, and short network or upstream errors. Quota, auth, and
one-shot `codex exec` jobs are left alone. A live session receives the
message through `codex queue` or the tmux pane. A dead long-running session
is resumed in a new tmux session.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import shlex
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

CST = timezone(timedelta(hours=8))
STATE_PATH = Path.home() / ".local" / "state" / "session-continue-guard.json"
PROMPT = "继续"
INTERVAL = 60
TAIL_BYTES = 8_000_000
QUIET_SECONDS = 20
MAX_FAST_NUDGES = 30
GUARD_SESSION = "session-continue-guard"
SKIP_SESSIONS = {GUARD_SESSION, "h24-quota-guard", "h24cn-quota-guard", "h24-cn-quota-guard", "day-panel"}
AGENT_TOKENS = ("codex", "qodercn", "qoderclicn", "humanize24")

TRANSIENT = (
    "at capacity",
    "try a different model",
    "switch to a different model",
    "switch to different model",
    "server_overloaded",
    "overloaded",
    "upstream",
    "bad gateway",
    "backend unreachable",
    "tunnel connection failed",
    "service unavailable",
    "connection reset",
    "connection refused",
    "timed out",
    "timeout",
    "temporarily unavailable",
    "stream disconnected",
    "network error",
    "econnreset",
    "socket hang up",
    "fetch failed",
    "unexpected status 502",
    "unexpected status 503",
    "unexpected status 504",
    " 502",
    " 503",
    " 504",
)
BLOCKED = (
    "usage limit",
    "insufficient_quota",
    "quota",
    "billing",
    "context length",
    "maximum context",
    "authentication",
    "unauthorized",
    "invalid api key",
    "interrupted by user",
    "user cancelled",
    "user canceled",
    "hook approval required",
    "plugin contents changed",
)


def now_ts() -> float:
    return time.time()


def log(message: str) -> None:
    stamp = datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp}  {message}", flush=True)


def load_state() -> dict[str, Any]:
    if not STATE_PATH.is_file():
        return {"sessions": {}}
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"sessions": {}}
    if not isinstance(data, dict) or not isinstance(data.get("sessions"), dict):
        return {"sessions": {}}
    return data


def save_state(state: dict[str, Any]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(STATE_PATH)


def tail_lines(path: Path, max_bytes: int = TAIL_BYTES) -> list[bytes]:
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


def head_json(path: Path, limit: int = 30) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for _ in range(limit):
            line = handle.readline()
            if not line:
                break
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
    return rows


def transient_reason(text: str) -> str | None:
    lowered = text.lower()
    if any(token in lowered for token in BLOCKED):
        return None
    for token in TRANSIENT:
        if token in lowered:
            return token.strip()
    return None


def codex_sessions() -> list[dict[str, Any]]:
    root = Path.home() / ".codex" / "sessions"
    if not root.is_dir():
        return []
    cutoff = now_ts() - 3 * 86400
    found: list[dict[str, Any]] = []
    for path in root.rglob("rollout-*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                continue
        except OSError:
            continue
        meta: dict[str, Any] = {}
        for obj in head_json(path):
            payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
            if obj.get("type") == "session_meta" and isinstance(payload, dict):
                meta = payload
                break
        origin = str(meta.get("originator") or "")
        if origin != "codex-tui":
            continue
        last_error = ""
        last_ok = False
        last_stamp = ""
        started_after_error = False
        for raw in tail_lines(path):
            if b"task_complete" not in raw and b"task_started" not in raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
            kind = payload.get("type")
            if kind == "task_started" and last_error and not last_ok:
                started_after_error = True
            if kind != "task_complete":
                continue
            error = payload.get("error")
            last_stamp = str(obj.get("timestamp") or "")
            started_after_error = False
            if isinstance(error, dict) and (error.get("message") or error.get("codex_error_info")):
                last_error = str(error.get("message") or error.get("codex_error_info"))
                last_ok = False
            else:
                last_error = ""
                last_ok = True
        if last_ok or not last_error or started_after_error:
            continue
        reason = transient_reason(last_error)
        if not reason:
            continue
        thread = str(meta.get("id") or meta.get("session_id") or "")
        if not thread:
            thread = path.name.split("-")[-1].split(".")[0]
        found.append(
            {
                "kind": "codex",
                "thread": thread,
                "cwd": str(meta.get("cwd") or ""),
                "provider": str(meta.get("model_provider") or ""),
                "reason": reason,
                "detail": last_error[:160],
                "stamp": last_stamp,
                "path": str(path),
                "mtime": path.stat().st_mtime,
            }
        )
    newest: dict[str, dict[str, Any]] = {}
    for item in found:
        key = item["cwd"] or item["thread"]
        current = newest.get(key)
        if current is None or item["mtime"] > current["mtime"]:
            newest[key] = item
    return list(newest.values())


def qoder_sessions() -> list[dict[str, Any]]:
    root = Path.home() / ".qoder-cn" / "projects"
    if not root.is_dir():
        return []
    cutoff = now_ts() - 3 * 86400
    found: list[dict[str, Any]] = []
    for path in root.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                continue
        except OSError:
            continue
        rows = []
        cwd = ""
        for raw in tail_lines(path, 400_000):
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                rows.append(obj)
                if isinstance(obj.get("cwd"), str):
                    cwd = obj["cwd"]
        last_text = ""
        for obj in rows[-6:]:
            message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
            last_text += json.dumps(
                {
                    "type": obj.get("type"),
                    "error": obj.get("error") or message.get("error"),
                    "stop": message.get("stop_reason"),
                },
                ensure_ascii=False,
            )
        reason = transient_reason(last_text)
        if not reason:
            continue
        found.append(
            {
                "kind": "qodercn",
                "thread": path.stem,
                "cwd": cwd,
                "provider": "qodercn",
                "reason": reason,
                "detail": last_text[:160],
                "stamp": "",
                "path": str(path),
                "mtime": path.stat().st_mtime,
            }
        )
    return found


def process_cmds() -> list[str]:
    rows: list[str] = []
    proc = Path("/proc")
    for item in proc.iterdir():
        if not item.name.isdigit():
            continue
        try:
            raw = (item / "cmdline").read_bytes()
        except OSError:
            continue
        if not raw:
            continue
        text = raw.replace(b"\x00", b" ").decode("utf-8", "replace")
        if "codex" in text or "qoderclicn" in text or "qodercn" in text:
            rows.append(text)
    return rows


def codex_alive(cwd: str) -> bool:
    if not cwd:
        return False
    for cmd in process_cmds():
        if "codex" not in cmd or "session_continue_guard" in cmd:
            continue
        if cwd in cmd and " exec " not in f" {cmd} ":
            return True
    return False


def qoder_alive(thread: str, cwd: str) -> bool:
    for cmd in process_cmds():
        if "qoderclicn" not in cmd and "qodercn" not in cmd:
            continue
        if thread and thread in cmd:
            return True
        if cwd and cwd in cmd:
            return True
    return False


def tmux_panes() -> list[dict[str, str]]:
    result = subprocess.run(
        ["tmux", "list-panes", "-a", "-F", "#{session_name}\t#{pane_id}\t#{pane_tty}\t#{pane_current_command}"],
        check=False,
        capture_output=True,
        text=True,
    )
    panes: list[dict[str, str]] = []
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 4:
            continue
        panes.append({"session": parts[0], "pane": parts[1], "tty": parts[2], "command": parts[3]})
    return panes


def pane_text(pane: str) -> str:
    result = subprocess.run(
        ["tmux", "capture-pane", "-p", "-t", pane, "-S", "-40"],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.stdout


def due(state: dict[str, Any], thread: str, signature: str) -> bool:
    row = state["sessions"].get(thread) if isinstance(state["sessions"].get(thread), dict) else {}
    last = float(row.get("last_nudge") or 0)
    count = int(row.get("count") or 0)
    if row.get("signature") != signature:
        count = 0
    wait = INTERVAL if count < MAX_FAST_NUDGES else 600
    return now_ts() - last >= wait


def mark(state: dict[str, Any], thread: str, signature: str) -> None:
    row = state["sessions"].get(thread) if isinstance(state["sessions"].get(thread), dict) else {}
    count = int(row.get("count") or 0)
    if row.get("signature") != signature:
        count = 0
    state["sessions"][thread] = {
        "signature": signature,
        "count": count + 1,
        "last_nudge": now_ts(),
    }


def run_codex_queue(thread: str) -> str:
    result = subprocess.run(
        ["codex", "queue", "--thread", thread, "--message", PROMPT],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "CODEX_TUI_DISABLE_KEYBOARD_ENHANCEMENT": "1"},
    )
    if result.returncode == 0:
        return "queued"
    detail = (result.stderr or result.stdout).strip().splitlines()
    return detail[-1][:180] if detail else f"exit {result.returncode}"


def resume_codex(item: dict[str, Any]) -> str:
    profile = "domestic" if item.get("provider") == "domestic" else ""
    command = ["codex"]
    if profile:
        command.extend(["--profile", profile])
    command.extend(
        [
            "--ask-for-approval",
            "never",
            "--sandbox",
            "danger-full-access",
            "resume",
            item["thread"],
            PROMPT,
        ]
    )
    name = "cont-" + item["thread"][:8]
    quoted = " ".join(subprocess.list2cmdline([part]) for part in command)
    subprocess.run(["tmux", "kill-session", "-t", name], check=False, capture_output=True)
    result = subprocess.run(
        [
            "tmux",
            "new-session",
            "-d",
            "-s",
            name,
            "-c",
            item.get("cwd") or str(Path.home()),
            "--",
            "bash",
            "-lc",
            quoted,
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return f"resumed in tmux {name}"
    return (result.stderr or "tmux failed").strip()[:180]


def nudge_qoder(item: dict[str, Any], alive: bool) -> str:
    if alive:
        for pane in tmux_panes():
            if pane["session"].startswith("h24"):
                continue
            text = pane_text(pane["pane"])
            if transient_reason(text):
                subprocess.run(["tmux", "send-keys", "-t", pane["pane"], PROMPT, "Enter"], check=False)
                return f"typed into {pane['session']}"
        return "会话还在，但画面上没有可确认的中断，跳过"
    name = "qcont-" + item["thread"][:8]
    command = ["qodercn", "--resume", item["thread"], PROMPT]
    subprocess.run(["tmux", "kill-session", "-t", name], check=False, capture_output=True)
    result = subprocess.run(
        ["tmux", "new-session", "-d", "-s", name, "-c", item.get("cwd") or str(Path.home()), "--", *command],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return f"resumed in tmux {name}"
    return (result.stderr or "tmux failed").strip()[:180]



def newest_codex_meta_for_cwd(cwd: str) -> dict[str, Any]:
    root = Path.home() / ".codex" / "sessions"
    if not cwd or not root.is_dir():
        return {}
    best: tuple[float, dict[str, Any]] | None = None
    for path in root.rglob("rollout-*.jsonl"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if now_ts() - mtime > 3 * 86400:
            continue
        meta: dict[str, Any] = {}
        for obj in head_json(path):
            payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
            if obj.get("type") == "session_meta" and isinstance(payload, dict):
                meta = payload
                break
        if str(meta.get("originator") or "") != "codex-tui":
            continue
        if str(meta.get("cwd") or "") != cwd:
            continue
        if best is None or mtime > best[0]:
            best = (mtime, meta)
    return best[1] if best else {}


def pane_still_active_after_error(text: str) -> bool:
    """Skip when the visible turn already resumed after the transient error."""
    lowered = text.lower()
    last_err = -1
    for token in TRANSIENT:
        idx = lowered.rfind(token)
        if idx > last_err:
            last_err = idx
    if last_err < 0:
        return False
    after = text[last_err:]
    after_l = after.lower()
    if "hook approval required" in after_l or "plugin contents changed" in after_l:
        return True
    if "esc to interrupt" in after_l:
        return True
    # A fresh user/system 继续 followed by new agent output usually means resumed.
    if "› 继续" in after or "> 继续" in after:
        # still interrupted only if error is the latest status line with no new work
        if "• " in after.split("继续", 1)[-1]:
            return True
    return False


def pane_sessions() -> list[dict[str, Any]]:
    """Fallback: some Codex failures only appear on the TUI, not in task_complete."""
    found: list[dict[str, Any]] = []
    result = subprocess.run(
        [
            "tmux",
            "list-panes",
            "-a",
            "-F",
            "#{session_name}\t#{pane_id}\t#{pane_current_path}\t#{pane_current_command}\t#{pane_pid}",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    for line in result.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        session, pane, cwd, command, pane_pid = parts
        if session in SKIP_SESSIONS or session.startswith(("cont-", "qcont-")):
            continue
        interesting = session.startswith(("h24-", "h24cn-")) or command in {"codex", "node", "qodercn", "qoderclicn"}
        if not interesting:
            continue
        text = pane_text(pane)
        if pane_still_active_after_error(text):
            continue
        reason = transient_reason(text)
        if not reason:
            continue
        detail = ""
        for raw_line in reversed(text.splitlines()):
            if transient_reason(raw_line):
                detail = raw_line.strip()[:160]
                break
        kind = "qodercn" if ("qoder" in command or "qoder" in text.lower()[:200]) and not session.startswith(("h24-", "h24cn-")) else "codex"
        meta = newest_codex_meta_for_cwd(cwd) if kind == "codex" else {}
        thread = str(meta.get("id") or meta.get("session_id") or "") or f"pane:{session}:{pane}"
        found.append(
            {
                "kind": kind,
                "thread": thread,
                "cwd": cwd,
                "provider": str(meta.get("model_provider") or ("domestic" if session.startswith("h24cn-") else "")),
                "reason": reason,
                "detail": detail or reason,
                "stamp": f"pane:{session}",
                "path": f"tmux:{session}:{pane}",
                "mtime": now_ts() - QUIET_SECONDS - 1,
                "pane": pane,
                "session": session,
                "source": "pane",
            }
        )
    return found


def type_into_pane(pane: str) -> str:
    result = subprocess.run(
        ["tmux", "send-keys", "-t", pane, PROMPT, "Enter"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return f"typed into {pane}"
    return (result.stderr or "send-keys failed").strip()[:180]


def candidates() -> list[dict[str, Any]]:
    rows = codex_sessions() + qoder_sessions() + pane_sessions()
    # Prefer rollout-detected items over pane duplicates for the same cwd/thread.
    ranked: dict[str, dict[str, Any]] = {}
    for item in rows:
        if now_ts() - float(item["mtime"]) < QUIET_SECONDS and item.get("source") != "pane":
            continue
        key = item.get("cwd") or item["thread"]
        current = ranked.get(key)
        if current is None:
            ranked[key] = item
            continue
        # rollout beats pane
        if current.get("source") == "pane" and item.get("source") != "pane":
            ranked[key] = item
        elif current.get("source") != "pane" and item.get("source") == "pane":
            continue
        elif float(item["mtime"]) > float(current["mtime"]):
            ranked[key] = item
    return list(ranked.values())


def once(apply: bool) -> int:
    state = load_state()
    acted = 0
    for item in candidates():
        signature = f"{item['reason']}|{item['stamp']}|{item['detail'][:80]}"
        label = f"{item['kind']} {item['thread'][:8]} {item.get('cwd') or '-'}"
        if not due(state, item["thread"], signature):
            log(f"等待冷却  {label}")
            continue
        if item["kind"] == "codex":
            alive = codex_alive(str(item.get("cwd") or ""))
            if item.get("source") == "pane" and item.get("pane"):
                action = "queue" if alive and not str(item["thread"]).startswith("pane:") else "type"
            else:
                action = "queue" if alive else "resume"
        else:
            alive = qoder_alive(item["thread"], str(item.get("cwd") or ""))
            action = "type" if alive or item.get("pane") else "resume"
        if not apply:
            log(f"将{action}  {label}  {item['detail']}")
            continue
        if item["kind"] == "codex":
            if action == "type" and item.get("pane"):
                result = type_into_pane(str(item["pane"]))
            elif alive and not str(item["thread"]).startswith("pane:"):
                result = run_codex_queue(item["thread"])
            else:
                result = resume_codex(item)
        else:
            if item.get("pane") and (alive or item.get("source") == "pane"):
                result = type_into_pane(str(item["pane"]))
            else:
                result = nudge_qoder(item, alive)
        mark(state, item["thread"], signature)
        acted += 1
        log(f"{result}  {label}  {item['detail']}")
    if apply:
        save_state(state)
    if acted == 0:
        log("没有需要续上的中断会话")
    return acted



def guard_running() -> bool:
    result = subprocess.run(
        ["tmux", "has-session", "-t", f"={GUARD_SESSION}"],
        check=False,
        capture_output=True,
    )
    return result.returncode == 0


def ensure_guard(quiet_if_running: bool = False) -> int:
    """One shared watcher. A second caller reuses the existing tmux session."""
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_path = STATE_PATH.with_name("session-continue-guard.lock")
    with lock_path.open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if guard_running():
            if not quiet_if_running:
                log("session-continue-guard 已在运行")
            return 0
        script = shlex.quote(str(Path(__file__).resolve()))
        loop = (
            "while true; do "
            f"python3 {script} --watch 60; "
            "echo guard-exited; sleep 30; done"
        )
        result = subprocess.run(
            ["tmux", "new-session", "-d", "-s", GUARD_SESSION, "bash", "-lc", loop],
            check=False,
            capture_output=True,
            text=True,
        )
        if guard_running():
            log("已启动 session-continue-guard" if result.returncode == 0 else "session-continue-guard 已在运行")
            return 0
        detail = (result.stderr or result.stdout or "启动失败").strip()
        log(detail[:180])
        return 1


def tmux_format(fmt: str) -> str:
    result = subprocess.run(
        ["tmux", "display-message", "-p", fmt],
        check=False,
        capture_output=True,
        text=True,
    )
    return (result.stdout or "").strip()


def interesting_agent_session(name: str, command: str) -> bool:
    if not name or name in SKIP_SESSIONS or name.startswith(("cont-", "qcont-")):
        return False
    if name.startswith(("h24-", "h24cn-")):
        return True
    blob = command.lower()
    return any(token in blob for token in AGENT_TOKENS)


def ensure_from_tmux(session_name: str, command: str) -> int:
    if session_name:
        name, start = session_name, command
    else:
        name = tmux_format("#{session_name}")
        start = command or tmux_format("#{pane_start_command}")
    if not interesting_agent_session(name, start):
        return 0
    return ensure_guard(quiet_if_running=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="短暂中断后向 Codex / qodercn 会话发送继续")
    parser.add_argument("--watch", type=int, metavar="SEC", help="循环检查，默认不循环")
    parser.add_argument("--dry-run", action="store_true", help="只打印将要续上的会话")
    parser.add_argument("--ensure", action="store_true", help="没有检测程序就新建，已有则直接返回")
    parser.add_argument("--ensure-tmux", action="store_true", help="tmux 新建长程会话时调用")
    parser.add_argument("--hook-session", default="", help="tmux hook 传入的会话名")
    parser.add_argument("--hook-command", default="", help="tmux hook 传入的窗格启动命令")
    args = parser.parse_args()
    if args.ensure_tmux:
        return ensure_from_tmux(args.hook_session, args.hook_command)
    if args.ensure:
        return ensure_guard()
    if args.watch:
        interval = max(INTERVAL, args.watch)
        while True:
            try:
                once(apply=not args.dry_run)
            except Exception as exc:
                log(f"本轮失败 {type(exc).__name__}")
            time.sleep(interval)
    once(apply=not args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

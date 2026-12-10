#!/usr/bin/env python3
"""日常状态面板：一键启停可扩展的实时监控窗格。

Examples:
  day-panel              # 不存在则启动并 attach；已存在则 attach
  day-panel on           # 启动（已存在则 attach）
  day-panel off          # 关闭
  day-panel attach       # 仅 attach
  day-panel status       # 是否在跑、有哪些窗格
  day-panel list         # 列出已注册窗格（含自定义配置）
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_SESSION = "day-panel"
PACKAGE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = PACKAGE_DIR / "panes.toml"
USER_CONFIG = Path.home() / ".config" / "day-panel" / "panes.toml"


@dataclass(frozen=True)
class Pane:
    id: str
    title: str
    command: str
    enabled: bool = True
    # Preferred height for a pane stacked beside the main one.
    # Kept across window resizes so a short pane is not clipped.
    rows: int | None = None


def _die(msg: str, code: int = 2) -> None:
    print(f"day-panel: {msg}", file=sys.stderr)
    raise SystemExit(code)


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _die(f"config not found: {path}")
    except Exception as exc:  # noqa: BLE001
        _die(f"failed to parse {path}: {exc}")


def load_config() -> tuple[str, list[Pane], Path]:
    path = USER_CONFIG if USER_CONFIG.is_file() else DEFAULT_CONFIG
    raw = _load_toml(path)
    session = str(raw.get("session_name") or DEFAULT_SESSION).strip() or DEFAULT_SESSION
    panes: list[Pane] = []
    for item in raw.get("pane") or []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "").strip()
        title = str(item.get("title") or pid).strip()
        command = str(item.get("command") or "").strip()
        enabled = bool(item.get("enabled", True))
        rows = _parse_rows(item.get("rows"))
        if not pid or not command:
            continue
        panes.append(
            Pane(id=pid, title=title, command=command, enabled=enabled, rows=rows)
        )
    active = [p for p in panes if p.enabled]
    if not active:
        _die(f"no enabled panes in {path}")
    return session, active, path


def tmux(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["tmux", *args],
        check=False,
        text=True,
        capture_output=True,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip() or f"exit {result.returncode}"
        _die(f"tmux {' '.join(args[:3])}... failed: {detail}")
    return result


def _parse_rows(value: Any) -> int | None:
    if value is None or value is False:
        return None
    try:
        rows = int(value)
    except (TypeError, ValueError):
        return None
    return rows if rows > 0 else None


def session_exists(name: str) -> bool:
    return tmux("has-session", "-t", name, check=False).returncode == 0


def _window_height(session: str) -> int:
    result = tmux(
        "display-message",
        "-p",
        "-t",
        f"{session}:status",
        "#{window_height}",
        check=False,
    )
    try:
        return int(result.stdout.strip())
    except ValueError:
        return 0


def apply_pane_rows(session: str, panes: list[Pane]) -> None:
    """Give stacked panes their preferred height.

    main-vertical keeps the first pane full height on the left and stacks the
    rest. Extra window rows otherwise pile onto the top-right pane and crush
    the bottom one (output-rate). Reapply after each client resize.
    """
    if len(panes) < 3:
        return
    hinted = [(index, pane.rows) for index, pane in enumerate(panes) if pane.rows and index > 0]
    if not hinted:
        return
    height = _window_height(session)
    if height <= 0:
        return
    # One border between the two stacked side panes.
    border = 1
    # cn-usage is about 22 lines; keep it intact when the window is tall enough.
    sibling_min = 22
    for index, requested in hinted:
        if height - border >= requested + sibling_min:
            target = requested
        else:
            target = max(8, (height - border) * 55 // 100)
        tmux(
            "resize-pane",
            "-t",
            f"{session}:status.{index}",
            "-y",
            str(target),
            check=False,
        )


def install_layout_hook(session: str, panes: list[Pane]) -> None:
    if not any(pane.rows and panes.index(pane) > 0 for pane in panes):
        tmux("set-hook", "-u", "-t", session, "client-resized", check=False)
        return
    script = Path(__file__).resolve()
    inner = f"python3 {shlex.quote(str(script))} relayout"
    tmux(
        "set-hook",
        "-t",
        session,
        "client-resized",
        f"run-shell {shlex.quote(inner)}",
        check=False,
    )


def _shell_command(pane: Pane) -> str:
    # Title + run pane command in login-capable interactive bash; keep pane on exit.
    inner = (
        f"printf '\\033]2;{pane.title}\\033\\\\'; "
        f"{pane.command}; "
        f"ec=$?; echo; echo \"[day-panel:{pane.id}] exited $ec\"; "
        f"echo 'press enter to close pane'; read -r _"
    )
    return f"bash -lc {shlex.quote(inner)}"


def start_session(session: str, panes: list[Pane]) -> None:
    if session_exists(session):
        return
    if not shutil.which("tmux"):
        _die("tmux not found in PATH")

    first, *rest = panes
    # Detached sessions default to tiny size; force room so splits succeed.
    tmux(
        "new-session",
        "-d",
        "-s",
        session,
        "-n",
        "status",
        "-x",
        "220",
        "-y",
        "60",
        _shell_command(first),
    )
    for pane in rest:
        # Stack additional panes on the right via horizontal split then layout.
        tmux("split-window", "-t", f"{session}:status", "-h", _shell_command(pane))
    if len(panes) >= 2:
        tmux("select-layout", "-t", f"{session}:status", "main-vertical", check=False)
    tmux("select-pane", "-t", f"{session}:status.0", check=False)


def ensure_layout(session: str, panes: list[Pane]) -> None:
    if not session_exists(session):
        return
    install_layout_hook(session, panes)
    apply_pane_rows(session, panes)


def stop_session(session: str) -> None:
    if not session_exists(session):
        print(f"day-panel: already off ({session})")
        return
    tmux("kill-session", "-t", session)
    print(f"day-panel: off ({session})")


def attach_session(session: str) -> None:
    if not session_exists(session):
        _die(f"session not running: {session}\n  day-panel on", code=1)
    if os.environ.get("TMUX"):
        os.execvp("tmux", ["tmux", "switch-client", "-t", session])
    os.execvp("tmux", ["tmux", "attach-session", "-t", session])


def cmd_on(attach: bool) -> int:
    session, panes, cfg = load_config()
    created = not session_exists(session)
    start_session(session, panes)
    ensure_layout(session, panes)
    print(
        f"day-panel: {'started' if created else 'already running'} "
        f"({session}, {len(panes)} panes, config={cfg})"
    )
    if attach and sys.stdout.isatty():
        attach_session(session)
    return 0


def cmd_off() -> int:
    session, _, _ = load_config()
    stop_session(session)
    return 0


def cmd_status() -> int:
    session, panes, cfg = load_config()
    running = session_exists(session)
    print(f"session: {session}")
    print(f"running: {running}")
    print(f"config:  {cfg}")
    print("panes:")
    for pane in panes:
        rows = f" rows={pane.rows}" if pane.rows else ""
        print(f"  - {pane.id}: {pane.title}{rows} :: {pane.command}")
    if running:
        listed = tmux(
            "list-panes",
            "-t",
            session,
            "-F",
            "#{pane_index} #{pane_pid} #{pane_current_command}",
            check=False,
        )
        if listed.returncode == 0 and listed.stdout.strip():
            print("live:")
            for line in listed.stdout.splitlines():
                print(f"  {line}")
    return 0 if running else 1


def cmd_list() -> int:
    _, panes, cfg = load_config()
    print(f"config: {cfg}")
    for pane in panes:
        print(f"{pane.id}\t{pane.title}\t{pane.command}")
    print()
    print("Extend: copy default config and edit:")
    print(f"  mkdir -p ~/.config/day-panel && cp {DEFAULT_CONFIG} ~/.config/day-panel/panes.toml")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="day-panel",
        description="一键启停可扩展的日常实时状态面板（team-gpu / cn-usage / output-rate）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  day-panel\n"
            "  day-panel on\n"
            "  day-panel off\n"
            "  day-panel status\n"
            "  day-panel list\n"
        ),
    )
    p.add_argument(
        "action",
        nargs="?",
        default="on",
        choices=("on", "off", "attach", "status", "list", "relayout"),
        help="on=启动/附着, off=关闭, attach=附着, status=状态, list=窗格列表, relayout=按配置重排高度（默认 on）",
    )
    p.add_argument(
        "--no-attach",
        action="store_true",
        help="仅后台启动，不 attach（便于脚本）",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.action == "on":
        return cmd_on(attach=not args.no_attach)
    if args.action == "off":
        return cmd_off()
    if args.action == "attach":
        session, _, _ = load_config()
        attach_session(session)
        return 0
    if args.action == "status":
        return cmd_status()
    if args.action == "list":
        return cmd_list()
    if args.action == "relayout":
        session, panes, _ = load_config()
        ensure_layout(session, panes)
        return 0
    _die(f"unknown action: {args.action}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

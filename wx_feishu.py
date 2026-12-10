#!/usr/bin/env python3
"""wx-feishu -- an agent's two-way channel to one person over their own Feishu.

    wx-feishu tell "<markdown>" [--file PATH] [--from WHO]      send; do not wait
    wx-feishu ask "<question>" [--choices "a|b|c"] [--wait 2h]   send, then wait for the reply
    wx-feishu check                                             new replies, without waiting
    wx-feishu inbox                                             what the person sent unprompted
    wx-feushu pending                                           asks not yet answered

Any agent that can run a shell can use it: QoderCN, Codex, Claude Code, a script. It is apart from
hmz's notices, which tell a person what an automated loop did; this is for a conversation.

How a reply is told from another message
----------------------------------------
An ask is one message. A reply made under it (a thread reply) belongs to it. A message the person
types in the chat belongs to the latest ask that was sent before it; where none was, it is theirs
to say unprompted and waits in `inbox`. Two asks outstanding at once are answered in their threads.

What is kept
------------
`~/.local/state/wx-feishu/` (0700): `config.json` (the chat, where the lark-cli configuration of
the sending account lives) and `asks.jsonl` (every ask, with the replies it had). Nothing secret is
kept here: the credentials stay in lark-cli's own configuration directory.

Exit codes of `ask`: 0 a reply came; 3 none came within the wait; 2 the message could not be sent.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any, Callable

STATE = Path(os.environ.get("WX_FEISHU_STATE") or "/wangxuanxu/.local/state/wx-feishu")
POLL_EVERY = 8.0
WAIT_LARK = 60
DEFAULT_CONFIG_DIR = "/wangxuanxu/.local/state/hmz-feishu-personal/cli"

REPLY_CAME, NO_REPLY, NOT_SENT, MISUSED = 0, 3, 2, 2

#: What the person is told the moment their reply is read, so that they know it was.
ACK = "已收到你的回复，agent 接着处理。"

#: The clock and the wait, named so that a test can give both its own.
_now, _pause = time.monotonic, time.sleep


def lark(argv: list[str], config_dir: str) -> dict[str, Any]:
    """One lark-cli call as the configured account; what it answered, or {} where it failed."""
    env = [f"LARKSUITE_CLI_CONFIG_DIR={config_dir}"] if config_dir else []
    try:
        done = subprocess.run(
            ["env", *env, "lark-cli", *argv, "--format", "json"],
            capture_output=True, text=True, timeout=WAIT_LARK, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    try:
        said = json.loads(done.stdout)
    except ValueError:
        return {}
    return said if isinstance(said, dict) else {}


class Channel:
    """The chat, the account that writes in it, and what was asked in it."""

    def __init__(self, call: Callable[[list[str], str], dict[str, Any]] = lark, state: Path | None = None) -> None:
        self.call, self.state = call, state or STATE
        self.config: dict[str, Any] = {}
        self.chat = ""
        self.config_dir = ""
        self.who = "bot"

    def load(self, chat: str = "", config_dir: str = "") -> bool:
        """The chat and account: as given, else as kept, else none."""
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self.config = json.loads((self.state / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.config = {}
        self.chat = chat or os.environ.get("WX_FEISHU_CHAT") or str(self.config.get("chat_id") or "")
        self.config_dir = (config_dir or os.environ.get("WX_FEISHU_CONFIG_DIR")
                           or str(self.config.get("config_dir") or DEFAULT_CONFIG_DIR))
        self.who = str(self.config.get("as") or "bot")
        return bool(self.chat)

    def ask(self, argv: list[str]) -> dict[str, Any]:
        return self.call(argv, self.config_dir)

    # -- keeping

    def asks(self) -> list[dict[str, Any]]:
        try:
            lines = (self.state / "asks.jsonl").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        kept = []
        for line in lines:
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if isinstance(one, dict) and one.get("id"):
                kept.append(one)
        return kept

    def keep(self, ask: dict[str, Any]) -> None:
        """Rewrites the ledger with this ask as it now stands: one ask, one line, by its id."""
        held = [one for one in self.asks() if one["id"] != ask["id"]]
        held.append(ask)
        held.sort(key=lambda one: int(one.get("position") or 0))
        self._write(self.state / "asks.jsonl", "".join(json.dumps(one, ensure_ascii=False) + "\n" for one in held))

    def sent_since(self, began: float, thread: str = "") -> bool:
        """Whether anything was sent since `began` (seconds): the agent told already.

        Where `thread` names a session, only what that session sent counts: another agent's
        message a moment ago is no reason to leave this one untold.
        """
        try:
            lines = (self.state / "sent.jsonl").read_text(encoding="utf-8").splitlines()[-200:]
        except OSError:
            return False
        for line in lines:
            try:
                one = json.loads(line)
            except ValueError:
                continue
            if float(one.get("at") or 0) >= began and (not thread or one.get("thread") == thread):
                return True
        return False

    def answered_since(self, began: float) -> bool:
        """Whether a reply was read just before `began`: the turn that began then is doing what was asked."""
        for ask in self.asks():
            for one in ask.get("answers", []):
                try:
                    at = dt.datetime.strptime(str(one.get("at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).timestamp()
                except (TypeError, ValueError):
                    continue
                if at >= began - 120:
                    return True
        return False

    def seen(self, name: str) -> set[str]:
        try:
            said = json.loads((self.state / f"{name}-seen.json").read_text(encoding="utf-8"))
            return set(said) if isinstance(said, list) else set()
        except (OSError, ValueError):
            return set()

    def mark(self, name: str, ident: str) -> None:
        self._write(self.state / f"{name}-seen.json", json.dumps(sorted(self.seen(name) | {ident}), ensure_ascii=False))

    @staticmethod
    def _write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)

    # -- sending and reading

    def send(self, text: str, thread: str = "") -> dict[str, Any]:
        """Sends one message; the id and time lark-cli gives it, or {} where it was not sent."""
        said = self.ask(["im", "+messages-send", "--as", self.who, "--chat-id", self.chat, "--markdown", text])
        if not (said.get("ok") and isinstance(said.get("data"), dict)):
            return {}
        with open(self.state / "sent.jsonl", "a", encoding="utf-8") as stream:
            stream.write(json.dumps({"at": time.time(), "id": said["data"].get("message_id"), "thread": thread}) + "\n")
        return said

    def reply_in_thread(self, root: str, text: str) -> bool:
        said = self.ask(["im", "+messages-reply", "--as", self.who, "--message-id", root, "--text", text])
        return bool(said.get("ok"))

    def timeline(self) -> list[dict[str, Any]]:
        """The chat's newest fifty messages, oldest first, with what each ask's thread holds.

        Asked for oldest first, the listing is the chat's first page from its beginning: from the
        fiftieth message on it held nothing of the day. An ask could not be found in it, and its
        place being unknown, what the person had typed days before answered it -- every time.
        """
        said = self.ask(["im", "+chat-messages-list", "--as", self.who, "--chat-id", self.chat,
                         "--order", "desc", "--page-size", "50", "--no-reactions"])
        held = said.get("data") if said.get("ok") else None
        found = [one for one in (held or {}).get("messages", []) if isinstance(one, dict)] if isinstance(held, dict) else []
        return list(reversed(found))

    def position_of(self, ident: str, messages: list[dict[str, Any]] | None = None) -> tuple[int, str]:
        """Where a message stands in the chat, and the thread under it where there is one."""
        for one in (messages if messages is not None else self.timeline()):
            if one.get("message_id") == ident:
                return int(one.get("message_position") or 0), str(one.get("thread_id") or "")
        return 0, ""

    def refresh(self, ask: dict[str, Any], messages: list[dict[str, Any]]) -> None:
        """Where the ask now stands: a thread opens under a message with its first reply."""
        for one in messages:
            if one.get("message_id") == ask["id"]:
                ask["thread"] = str(one.get("thread_id") or ask.get("thread") or "")
                ask["position"] = int(one.get("message_position") or ask.get("position") or 0)

    def take(self, ask: dict[str, Any], found: dict[str, Any], messages: list[dict[str, Any]], ack: bool) -> None:
        """Keeps one reply as read, and tells the person it was: in the thread where there is one."""
        self.refresh(ask, messages)
        ask.setdefault("answers", []).append({"id": found["id"], "text": found["text"], "at": stamp(), "where": found["where"]})
        ask["answered"] = ask["answers"][-1]["at"]
        self.keep(ask)
        if ack:
            self.acknowledge(ask)

    def acknowledge(self, ask: dict[str, Any]) -> None:
        if ask.get("thread"):
            self.reply_in_thread(ask["id"], ACK)
        else:
            self.send(ACK)

    def answers(self, ask: dict[str, Any], messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """What the person said to one ask that has not been read: in its thread, or after it in the chat.

        A message typed before the ask was sent is no answer to it, whatever its place in the list. For
        the first second or two the chat does not list a message just sent, and the ask's place is
        not known; going by place alone then took whatever the person had typed earlier, every time.
        """
        self.refresh(ask, messages)
        mine = int(ask.get("position") or 0)
        not_before = self._minute(ask.get("at"))
        read: set[str] = {str(one.get("id")) for one in ask.get("answers", [])}
        later = [int(one.get("position") or 0) for one in self.asks() if int(one.get("position") or 0) > mine]
        found: list[dict[str, Any]] = []
        for one in messages:
            if one.get("message_id") != ask.get("id"):
                continue
            for said in one.get("thread_replies") or []:
                if self._is_person(said) and said.get("message_id") not in read:
                    found.append({"id": said.get("message_id"), "text": self._text(said), "where": "thread"})
        for one in messages:
            at = int(one.get("message_position") or 0)
            if not self._is_person(one) or at <= mine or one.get("message_id") in read:
                continue
            made = self._minute(one.get("create_time"))
            if not_before is not None and made is not None and made < not_before - SKEW:
                continue
            if later and at > min(later):
                continue
            found.append({"id": one.get("message_id"), "text": self._text(one), "where": "chat"})
        return found

    @staticmethod
    def _minute(given: Any) -> dt.datetime | None:
        """When something was said, to the minute; None where it does not say."""
        for shape in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%SZ"):
            with contextlib.suppress(TypeError, ValueError):
                return dt.datetime.strptime(str(given), shape).replace(tzinfo=dt.timezone.utc)
        return None

    @staticmethod
    def _is_person(one: dict[str, Any]) -> bool:
        return (one.get("sender") or {}).get("sender_type") == "user" and one.get("msg_type") != "system"

    @staticmethod
    def _text(one: dict[str, Any]) -> str:
        said = str(one.get("content") or "").strip()
        return said

    def free_words(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """What the person typed that answers no ask at all."""
        asked = [int(one.get("position") or 0) for one in self.asks()]
        seen = self.seen("inbox")
        return [
            {"id": one.get("message_id"), "text": self._text(one), "at": one.get("create_time")}
            for one in messages
            if self._is_person(one) and one.get("message_id") not in seen
            and not (asked and int(one.get("message_position") or 0) > max(asked))
        ]


# -- what a session's end hands over

#: A session that a framework runs (hmz's builder, regulator, ...) carries these; a person's own
#: terminal session does not. The end-of-turn hook leaves framework-run sessions alone: their
#: loops have notices of their own.
FRAMEWORK = ("HUMANIZE_HOME", "HUMANIZE_PERSONALIZED")


#: What Codex asks of itself between a person's turns: a turn that only names the last one. Its
#: notice would be a title in a JSON wrapper, told of as work done.
CODEX_INTERNAL = ("Generate a concise, single-line task title",)

#: How long after one notice an identical one is the same turn told of twice.
SAME_AGAIN = 120.0
#: How far apart this machine's clock and the chat's may be: a reply is never made before the ask,
#: and to the minute it is read as made a little after it rather than thrown away for a slow clock.
SKEW = dt.timedelta(minutes=5)


def codex_internal(asked: list[str], said: str) -> bool:
    """Whether a turn Codex told of is its own housekeeping rather than a person's turn."""
    last = asked[-1].strip() if asked else ""
    if last.startswith(CODEX_INTERNAL):
        return True
    try:
        return isinstance(json.loads(said), dict) and set(json.loads(said)) == {"title"}
    except ValueError:
        return False


def told_already(channel: "Channel", question: str, said: str) -> bool:
    """Whether this very notice went out a moment ago: Codex can end one turn twice over."""
    began = time.time() - SAME_AGAIN
    for one in reversed(channel.asks()):
        if one.get("kind") != "done" or float(one.get("told_at") or 0) < began:
            continue
        if one.get("question") == question and one.get("said") == said[:200]:
            return True
    return False


def done_message(
    said: str, turn: str, spent: float | None, tag: str, model: str, *, carries: bool = True, direct: bool = False
) -> str:
    lines = [f"**【会话任务已完成】{turn or '（这一轮没有标题）'}**", "", f"项目：{tag}。"]
    if spent is not None:
        lines += [f"这一轮用了 {spent / 60:.0f} 分钟。"]
    if model:
        lines += [f"干活的模型：{model}。"]
    lines += ["", said.strip() or "（这一轮没有留下文字）", ""]
    if carries:
        lines += ["—— 有话要交代：在这条消息下回复。接下来的 30 分钟里，agent 收到就接着做；过了就在终端里说。"]
    elif direct:
        lines += ["—— 有话要交代：在这条消息下回复。接下来的 30 分钟里，如果 Codex 正在 tmux 里空闲地等输入，"
                  "回复会直接送进它的终端；它正忙或窗格检查不通过时，回复只会排队，不会唤醒终端。"]
    else:
        lines += ["—— 有话要交代：可以在这条消息下回复，回复会记下来并排进这个会话，它下次恢复时才看得到；"
                  "要它马上接着做，请回到终端。"]
    return "\n".join(lines)


#: What a framework leaves in a project while one of its loops is running there. A session opened
#: in such a project is the framework's own, whoever started the process.
LOOP_STATES = (".humanize/rlcr/*/state.md", ".hmz/rlcr/*/state.md")


def framework_loop(where: str) -> bool:
    return any(next(Path(where).glob(pattern), None) is not None for pattern in LOOP_STATES)


def framework_run() -> str:
    """Why this session is a framework's own, where it is: its loops have notices of their own."""
    if os.environ.get("WX_FEISHU_HOOKS") == "0":
        return ""
    for one in FRAMEWORK:
        if os.environ.get(one):
            return f"这个会话的环境里有 {one}，它是 hmz 托管的"
    if framework_loop(os.getcwd()):
        return "这个目录里有一个还在跑的 RLCR 循环，这个会话是它的一部分"
    return ""


def tell_or_ask(channel: Channel, args: argparse.Namespace) -> bool:
    """What `tell` and `ask` say first: whether this is a session that should keep out of the chat.

    An agent inside an automated loop reads the same rules as everybody else, and would tell the
    person of a loop's own doings -- or stop and wait for an answer the loop cannot give it time
    for. It is told so and nothing is sent.
    """
    why = framework_run() if not args.allow_framework else ""
    if not why:
        return False
    print(f"wx-feishu: 没有发。{why}；自动流程有自己的通知，不要在它里面用这个工具（需要人决定的事按流程本身的规矩上报）。"
          f"确实要发，加 --allow-framework。", file=sys.stderr)
    return True


def watched() -> bool:
    """Whether somebody has the terminal session the agent runs in open, by tmux's own count."""
    pane, socket = os.environ.get("TMUX_PANE", ""), (os.environ.get("TMUX") or "").split(",")[0]
    if not pane or not socket:
        return False
    try:
        said = subprocess.run(["tmux", "-S", socket, "display", "-p", "-t", pane, "#{session_attached}"],
                              capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return said.returncode == 0 and said.stdout.strip() not in ("", "0")


def tmux_call(socket: str, argv: list[str], text: str | None = None) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["tmux", "-S", socket, *argv], input=text, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None


def tmux_origin() -> dict[str, Any]:
    """The exact pane this process runs in; outside tmux there is no place to carry a reply to."""
    socket = (os.environ.get("TMUX") or "").split(",", 1)[0]
    pane = os.environ.get("TMUX_PANE", "")
    if not os.path.isabs(socket) or not re.fullmatch(r"%[0-9]+", pane):
        return {}
    shown = tmux_call(socket, ["display-message", "-p", "-t", pane, "#{pane_id}\t#{pane_pid}"])
    if shown is None or shown.returncode != 0:
        return {}
    fields = shown.stdout.strip().split("\t")
    if len(fields) != 2 or fields[0] != pane:
        return {}
    try:
        pid = int(fields[1])
    except ValueError:
        return {}
    return {"socket": socket, "pane": pane, "pane_pid": pid} if pid > 0 else {}


def foreground_codex(tty: str) -> bool:
    """This installation shows Codex as `node`; its foreground process group must really contain Codex."""
    try:
        shown = subprocess.run(["ps", "-t", tty, "-o", "pid=,stat=,args="],
                               capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    if shown.returncode != 0:
        return False
    for line in shown.stdout.splitlines():
        fields = line.strip().split(None, 2)
        if len(fields) != 3 or "+" not in fields[1]:
            continue
        argv = fields[2].split()
        if not argv:
            continue
        program = Path(argv[0]).name
        if program == "codex" or (program == "node" and len(argv) > 1 and Path(argv[1]).name == "codex"):
            return True
    return False


def codex_pane(origin: dict[str, Any]) -> tuple[dict[str, str] | None, str]:
    """A recorded pane is reusable only while it is the same live pane, with Codex in the foreground."""
    socket, pane = origin.get("socket"), origin.get("pane")
    try:
        pid = int(origin.get("pane_pid"))
    except (TypeError, ValueError):
        return None, "invalid recording"
    if not isinstance(socket, str) or not os.path.isabs(socket) or not isinstance(pane, str) \
            or not re.fullmatch(r"%[0-9]+", pane) or pid <= 0:
        return None, "invalid recording"
    fmt = "#{pane_id}\t#{pane_pid}\t#{pane_current_command}\t#{pane_in_mode}\t#{alternate_on}\t#{pane_dead}\t#{pane_tty}"
    shown = tmux_call(socket, ["display-message", "-p", "-t", pane, fmt])
    if shown is None or shown.returncode != 0:
        return None, "pane not found"
    fields = shown.stdout.strip().split("\t")
    if len(fields) != 7:
        return None, "pane not found"
    if fields[0] != pane or fields[1] != str(pid):
        return None, "pane changed"
    command, mode, alternate, dead, tty = fields[2:]
    if dead != "0":
        return None, "pane is dead"
    if command == "node":
        if not foreground_codex(tty):
            return None, "foreground is not codex"
    elif command != "codex":
        return None, "foreground is not codex"
    return {"socket": socket, "pane": pane, "mode": mode, "alternate": alternate}, ""


def codex_pane_idle(socket: str, pane: str) -> bool:
    """Codex shows the same composer while busy; the interrupt line and an empty-composer prompt distinguish them."""
    shown = tmux_call(socket, ["capture-pane", "-p", "-t", pane])
    if shown is None or shown.returncode != 0:
        return False
    screen = shown.stdout
    return "esc to interrupt" not in screen and "› Ask Codex to do anything" in screen and "? for shortcuts" in screen


def without_terminal_controls(text: str) -> str:
    """Plain text only: no ANSI sequences or control characters other than a line break."""
    held: list[str] = []
    at = 0
    while at < len(text):
        char = text[at]
        if char == "\n":
            held.append(char)
            at += 1
            continue
        if char == "\x1b":
            if at + 1 >= len(text):
                break
            kind = text[at + 1]
            at += 2
            if kind == "[":
                while at < len(text):
                    final = text[at]
                    at += 1
                    if "@" <= final <= "~":
                        break
            elif kind in "]PX^_":
                while at < len(text):
                    if text[at] == "\a":
                        at += 1
                        break
                    if text[at] == "\x9c":
                        at += 1
                        break
                    if text[at] == "\x1b" and at + 1 < len(text) and text[at + 1] == "\\":
                        at += 2
                        break
                    at += 1
            continue
        if char == "\x9b":
            at += 1
            while at < len(text):
                final = text[at]
                at += 1
                if "@" <= final <= "~":
                    break
            continue
        if char in "\x90\x9d\x98\x9e\x9f":
            at += 1
            while at < len(text):
                if text[at] in "\a\x9c":
                    at += 1
                    break
                if text[at] == "\x1b" and at + 1 < len(text) and text[at + 1] == "\\":
                    at += 2
                    break
                at += 1
            continue
        if ord(char) >= 32 and not 127 <= ord(char) <= 159:
            held.append(char)
        at += 1
    return "".join(held)


def deliver_codex_tmux(ask: dict[str, Any], text: str) -> tuple[bool, str]:
    """Paste one reply into the very Codex pane this notice came from, or change nothing and say why."""
    origin = ask.get("tmux")
    if not isinstance(origin, dict):
        return False, "no pane recorded"
    pane, why = codex_pane(origin)
    if pane is None:
        return False, why
    if pane["mode"] != "0":
        return False, "pane is in a mode"
    if pane["alternate"] != "1":
        return False, "codex screen is not active"
    if not codex_pane_idle(pane["socket"], pane["pane"]):
        return False, "codex is busy or its composer is not empty"
    clean = without_terminal_controls(text).strip()
    if not clean:
        return False, "reply has no plain text"
    buffer = f"wx-feishu-{os.getpid()}"
    socket, target = pane["socket"], pane["pane"]
    try:
        loaded = tmux_call(socket, ["load-buffer", "-b", buffer, "-"], clean)
        if loaded is None or loaded.returncode != 0:
            return False, "load buffer failed"
        pasted = tmux_call(socket, ["paste-buffer", "-p", "-b", buffer, "-t", target])
        if pasted is None or pasted.returncode != 0:
            return False, "paste failed"
        entered = tmux_call(socket, ["send-keys", "-t", target, "Enter"])
        if entered is None or entered.returncode != 0:
            return False, "enter failed"
    finally:
        tmux_call(socket, ["delete-buffer", "-b", buffer])
    return True, ""


def codex_daemon_running() -> bool:
    """A read-only probe: unlike queue --resume, this never starts or changes the daemon."""
    try:
        shown = subprocess.run(["codex", "app-server", "daemon", "version"],
                               capture_output=True, text=True, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return shown.returncode == 0


def codex_queue(thread: str, message: str) -> tuple[bool, str]:
    try:
        done = subprocess.run(["codex", "queue", "--thread", thread, "--message", message, "--resume"],
                              capture_output=True, text=True, timeout=120, check=False)
        return done.returncode == 0, (done.stdout + done.stderr).strip()[-300:]
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"{type(error).__name__}: {error}"[:300]


def given_by_host() -> dict[str, Any]:
    try:
        said = json.load(sys.stdin)
    except ValueError:
        return {}
    return said if isinstance(said, dict) else {}


def do_done(channel: Channel, args: argparse.Namespace) -> int:
    """What runs when an agent ends its turn: tell the person, then listen for an answer for a while.

    It is a hook: it reads what the agent host hands it, and says through its exit code whether
    the host should wake the agent -- 2 where the person answered, 0 otherwise. A hook that
    cannot do its work leaves the session alone rather than troubling it.
    """
    given = given_by_host()
    if not given:
        return 0
    if os.environ.get("WX_FEISHU_HOOKS") == "0" or any(os.environ.get(one) for one in FRAMEWORK):
        return 0
    if framework_loop(str(given.get("cwd") or os.getcwd())):
        return 0
    if not channel.load(args.chat, args.config_dir) or not channel.state.joinpath("config.json").is_file():
        return 0
    info = given.get("parent_business_info") or {}
    began = int(info.get("begin_at") or 0) / 1000
    spent = (time.time() - began) if began else None
    said = str(given.get("last_assistant_message") or "")
    turn = str(info.get("name") or "")
    if turn.startswith("<"):
        turn = heading(said)  # the host's own name for a turn it was woken into
    tag = where_from(args.from_) if args.from_ else Path(str(given.get("cwd") or os.getcwd())).name
    answering = bool(began) and channel.answered_since(began)
    if not args.always and not answering:
        if began and channel.sent_since(began):
            return 0
        if spent is not None and spent < args.min_turn:
            return 0
        if watched():
            return 0
    sent = channel.send(done_message(said, turn, spent, tag, str(given.get("model") or "")))
    if not sent:
        print("wx-feishu: 完成通知没有发出去。", file=sys.stderr)
        return 0
    ident = str(sent["data"].get("message_id"))
    messages = channel.timeline()
    position, thread = channel.position_of(ident, messages)
    ask = {"id": ident, "position": position, "thread": thread, "at": stamp(), "told_at": time.time(), "from": tag,
           "kind": "done", "question": turn or heading(said), "said": said[:200], "choices": [], "answers": []}
    channel.keep(ask)
    if args.listen <= 0:
        return 0
    came = wait_for(channel, ask, args.listen, args.no_ack, args.every, quiet=True)
    if came == REPLY_CAME:
        answer = ask["answers"][-1]["text"]
        print(f"用户在飞书里回复了你刚完成的会话（回复的开头：「{answer[:120]}」）。执行 wx-feishu last 读取回复全文，然后照它的意思继续。",
              file=sys.stderr)
        return 2
    return 0


def do_codex(channel: Channel, args: argparse.Namespace) -> int:
    """What Codex runs at the end of a turn, as its `notify` program: the turn's result is told of,
    and a listener left behind carries an answer back into the session.

    Codex hands one JSON argument. It does not say when the turn began, so a turn is left alone
    where the same session sent something in the last ten minutes, and told of otherwise.
    """
    try:
        given = json.loads(args.payload) if args.payload else ""
    except ValueError:
        return 0
    if not isinstance(given, dict) or given.get("type") != "agent-turn-complete":
        return 0
    channel.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(channel.state / "codex-notify.jsonl", "a", encoding="utf-8") as stream:
        stream.write(json.dumps({"at": stamp(), **given}, ensure_ascii=False) + "\n")
    if os.environ.get("WX_FEISHU_HOOKS") == "0" or any(os.environ.get(one) for one in FRAMEWORK):
        return 0
    where = str(given.get("cwd") or os.getcwd())
    if framework_loop(where):
        return 0
    if not channel.load(args.chat, args.config_dir) or not channel.state.joinpath("config.json").is_file():
        return 0
    if watched():
        return 0
    thread = str(given.get("thread-id") or "")
    if channel.sent_since(time.time() - args.quiet, thread):
        return 0
    asked = [str(one) for one in given.get("input-messages") or [] if one]
    said = str(given.get("last-assistant-message") or "")
    if codex_internal(asked, said) or told_already(channel, heading(asked[-1]) if asked else "", said):
        return 0
    turn = heading(asked[-1]) if asked else ""
    origin = tmux_origin()
    sent = channel.send(done_message(said, turn, None, Path(where).name, "", carries=False, direct=bool(origin)), thread)
    if not sent:
        return 0
    ident = str(sent["data"].get("message_id"))
    messages = channel.timeline()
    position, feishu_thread = channel.position_of(ident, messages)
    ask = {"id": ident, "position": position, "thread": feishu_thread, "session": thread, "at": stamp(),
           "told_at": time.time(), "from": Path(where).name, "kind": "done",
           "question": turn or "（Codex 的一轮）", "said": said[:200], "choices": [], "answers": []}
    if origin:
        ask["tmux"] = origin
    channel.keep(ask)
    if args.listen > 0 and thread:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "codex-listen", "--thread", thread,
             "--id", ident, "--listen", str(args.listen)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return 0


def do_codex_listen(channel: Channel, args: argparse.Namespace) -> int:
    """Left behind by `codex`: waits for the person's answer to one notice and carries it back."""
    if not channel.load() or not channel.state.joinpath("config.json").is_file():
        return 0
    ask = next((one for one in channel.asks() if one["id"] == args.id), None)
    if ask is None or ask.get("answers"):
        return 0
    if wait_for(channel, ask, args.listen, args.no_ack, args.every, quiet=True) != REPLY_CAME:
        return 0
    answer = ask["answers"][-1]["text"]
    message = "用户在飞书里回复了你刚完成的会话，回复是：「" + answer + "」。照它的意思继续；做完用 wx-feishu tell 把结果发回去。"
    daemon = codex_daemon_running()
    refusal = ""
    if not daemon:
        carried, refusal = deliver_codex_tmux(ask, message)
        if carried:
            ask["carried"] = {"how": "tmux paste", "ok": True, "woke": True, "said": "", "at": stamp()}
            channel.keep(ask)
            return 0
    carried, said = codex_queue(args.thread, message)
    ask["carried"] = {"how": "codex queue", "ok": carried, "said": said, "at": stamp()}
    if refusal:
        ask["carried"]["tmux_refusal"] = refusal
    if not daemon:
        ask["carried"]["woke"] = False
    channel.keep(ask)
    if not carried:
        channel.send(f"（你的回复已经读到，但没能送回 Codex 的那个会话：{said or "原因不明"}。请到终端里再说一次。）")
    elif not daemon:
        channel.send("（你的回复已经读到并排进 Codex 会话，但正在运行的终端没有被唤醒；请到终端里继续。）")
    return 0


def read_claude(transcript: str) -> tuple[float | None, str]:
    """Of a Claude Code transcript: when the person's last prompt was given, and what the agent last said.

    Claude Code's Stop hook hands no message of its own; its transcript does, one JSON line per
    entry, with the agent's text under `message.content` and the time under `timestamp`.
    """
    began, said = None, ""
    try:
        lines = Path(transcript).read_text(encoding="utf-8").splitlines()[-400:]
    except OSError:
        return None, ""
    for line in lines:
        try:
            one = json.loads(line)
        except ValueError:
            continue
        if one.get("isSidechain") or one.get("isMeta"):
            continue
        message = one.get("message") or {}
        content = message.get("content")
        if one.get("type") == "user":
            if isinstance(content, str) or any(isinstance(x, dict) and x.get("type") == "text" for x in content or []):
                try:
                    began = dt.datetime.fromisoformat(str(one.get("timestamp")).replace("Z", "+00:00")).timestamp()
                except (TypeError, ValueError):
                    pass
        elif one.get("type") == "assistant" and isinstance(content, list):
            text = "\n".join(str(x.get("text") or "") for x in content if isinstance(x, dict) and x.get("type") == "text").strip()
            if text:
                said = text
    return began, said


def do_claude(channel: Channel, args: argparse.Namespace) -> int:
    """What Claude Code runs when the agent stops: told as QoderCN's is, from its transcript instead.

    A reply is carried back the way Claude Code's Stop hooks have: the hook answers with
    `decision: block` and the reason, and the agent goes on with the reason as what it was told.
    """
    given = given_by_host()
    if not given or (given.get("hook_event_name") or "Stop") != "Stop":
        return 0
    if os.environ.get("WX_FEISHU_HOOKS") == "0" or any(os.environ.get(one) for one in FRAMEWORK):
        return 0
    where = str(given.get("cwd") or os.getcwd())
    if framework_loop(where):
        return 0
    if not channel.load(args.chat, args.config_dir) or not channel.state.joinpath("config.json").is_file():
        return 0
    began, said = read_claude(str(given.get("transcript_path") or ""))
    if not said:
        return 0
    spent = (time.time() - began) if began else None
    tag = where_from(args.from_) if args.from_ else Path(where).name
    answering = bool(began) and channel.answered_since(began)
    if not answering:
        if began and channel.sent_since(began):
            return 0
        if spent is not None and spent < args.min_turn:
            return 0
        if watched():
            return 0
    sent = channel.send(done_message(said, heading(said), spent, tag, ""), "")
    if not sent:
        return 0
    ident = str(sent["data"].get("message_id"))
    messages = channel.timeline()
    position, thread = channel.position_of(ident, messages)
    ask = {"id": ident, "position": position, "thread": thread, "at": stamp(), "told_at": time.time(), "from": tag,
           "kind": "done", "question": heading(said), "said": said[:200], "choices": [], "answers": []}
    channel.keep(ask)
    if args.listen <= 0 or wait_for(channel, ask, args.listen, args.no_ack, args.every, quiet=True) != REPLY_CAME:
        return 0
    answer = ask["answers"][-1]["text"]
    print(json.dumps({"decision": "block", "reason": (
        "用户在飞书里回复了你刚完成的会话，回复是：「" + answer[:300] + "」。执行 wx-feishu last 读取回复全文，"
        "然后照它的意思继续；做完用 wx-feishu tell 把结果发回去。"
    )}, ensure_ascii=False))
    return 0


def do_context(channel: Channel, args: argparse.Namespace) -> int:
    """What runs when a person types a prompt: what they said in Feishu since, if anything, joins it."""
    if os.environ.get("WX_FEISHU_HOOKS") == "0" or any(os.environ.get(one) for one in FRAMEWORK):
        return 0
    if not channel.state.joinpath("config.json").is_file() or not channel.load(args.chat, args.config_dir):
        return 0
    messages = channel.timeline()
    held: list[str] = []
    for ask in channel.asks():
        for answer in channel.answers(ask, messages):
            channel.take(ask, answer, messages, ack=True)
            held.append(f"对「{heading(ask['question'])}」的回复：{answer['text']}")
    for word in channel.free_words(messages):
        channel.mark("inbox", str(word["id"]))
        held.append(f"留言：{word['text']}")
    if held:
        said = "用户在飞书里说过这些话，还没有处理：\n" + "\n".join(f"- {one}" for one in held)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": said}},
                         ensure_ascii=False))
    return 0


# -- the messages


def where_from(tag: str) -> str:
    return tag or os.environ.get("WX_FEISHU_FROM") or Path.cwd().name


def heading(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip().lstrip("#* ")[:60]
    return ""


def ask_message(question: str, choices: list[str], tag: str) -> str:
    said = [f"**【需要你回复】{heading(question)}**", "", question.strip(), ""]
    if choices:
        said += ["可选的答复（直接回复数字，或者写你的意思）："]
        said += [f"{at}. {one.strip()}" for at, one in enumerate(choices, 1)]
        said += [""]
    said += [f"—— 来自：{tag}。在这条消息下回复，或者直接在群里回复。"]
    return "\n".join(said)


def told_message(text: str, tag: str) -> str:
    return f"{text.strip()}\n\n—— 来自：{tag}"


def matched(reply: str, choices: list[str]) -> str:
    """The choice a reply names, where it names one: by its number, or by its first words."""
    said = reply.strip()
    if not choices:
        return ""
    # Typed in the topic of the ask, a reply names who it answers first: "@… 1". A name has
    # spaces of its own, so the mention is whatever stands before the number that ends the
    # reply -- and holds no digit, so that words with numbers of their own are left as written.
    mentioned = re.match(r"^@\S[^0-9]*?\s+(?=[0-9]{1,2}\s*[.、:：)）]?\s*$)", said)
    if mentioned:
        said = said[mentioned.end():]
    number = re.match(r"^\s*([0-9]{1,2})\s*[.、:：)）]?\s*$", said)
    if number and 1 <= int(number.group(1)) <= len(choices):
        return choices[int(number.group(1)) - 1]
    for one in choices:
        if said and (one.strip().startswith(said) or said.startswith(one.strip()[:6])):
            return one
    return ""


def read_text(given: str, file: str | None) -> str:
    if file:
        return Path(file).read_text(encoding="utf-8")
    return given if given is not None else sys.stdin.read()


def how_long(word: str) -> float:
    """`90`, `90s`, `15m`, `2h` as seconds."""
    found = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([smh]?)\s*", word or "")
    if not found:
        raise SystemExit("wx-feishu: --wait 要写成秒数，或带 s、m、h，例如 600、15m、2h")
    return float(found.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600}[found.group(2)]


def stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- the commands


def do_setup(channel: Channel, args: argparse.Namespace) -> int:
    channel.load()
    kept = {"chat_id": args.chat or channel.chat, "config_dir": args.config_dir or channel.config_dir, "as": args.as_ or channel.who}
    if not kept["chat_id"]:
        print("wx-feishu: 没有群。用 --chat 给出群的 id（oc_ 开头）。", file=sys.stderr)
        return MISUSED
    channel._write(channel.state / "config.json", json.dumps(kept, ensure_ascii=False, indent=2) + "\n")
    print(f"已记下：群 {kept['chat_id']}，发送身份 {kept['as']}，配置目录 {kept['config_dir']}")
    return 0


def do_tell(channel: Channel, args: argparse.Namespace) -> int:
    if tell_or_ask(channel, args):
        return MISUSED
    if not channel.load(args.chat, args.config_dir):
        print("wx-feishu: 还没有设置群。先执行 wx-feishu setup --chat <群的 id>。", file=sys.stderr)
        return MISUSED
    sent = channel.send(told_message(read_text(args.text, args.file), where_from(args.from_)))
    if not sent:
        print("wx-feishu: 消息没有发出去。", file=sys.stderr)
        return NOT_SENT
    print(str(sent["data"].get("message_id") or ""))
    return 0


def do_ask(channel: Channel, args: argparse.Namespace) -> int:
    if tell_or_ask(channel, args):
        return MISUSED
    if not channel.load(args.chat, args.config_dir):
        print("wx-feishu: 还没有设置群。先执行 wx-feishu setup --chat <群的 id>。", file=sys.stderr)
        return MISUSED
    question = read_text(args.text, args.file)
    if not question.strip():
        print("wx-feishu: 问题不能是空的。", file=sys.stderr)
        return MISUSED
    choices = [one for one in (args.choices or "").split("|") if one.strip()]
    sent = channel.send(ask_message(question, choices, where_from(args.from_)))
    if not sent:
        print("wx-feishu: 消息没有发出去。", file=sys.stderr)
        return NOT_SENT
    ident = str(sent["data"].get("message_id"))
    messages = channel.timeline()
    position, thread = channel.position_of(ident, messages)
    ask = {"id": ident, "position": position, "thread": thread, "at": stamp(), "from": where_from(args.from_),
           "question": question.strip(), "choices": choices, "answers": []}
    origin = tmux_origin()
    if origin:
        ask["tmux"] = origin
    channel.keep(ask)
    if args.no_wait:
        print(ident)
        return 0
    return wait_for(channel, ask, how_long(args.wait), args.no_ack, args.every)


def wait_for(
    channel: Channel, ask: dict[str, Any], seconds: float, no_ack: bool, every: float, *, quiet: bool = False
) -> int:
    """Waits for the person's reply to one ask; prints it; says through the exit code how it went."""
    began = _now()
    while True:
        messages = channel.timeline()
        found = channel.answers(ask, messages)
        if found:
            answer = found[0]
            channel.take(ask, answer, messages, ack=not no_ack)
            if not quiet:
                print(answer["text"])
                choice = matched(answer["text"], ask.get("choices") or [])
                if choice:
                    print(f"（对应选项：{choice}）")
            return REPLY_CAME
        if _now() - began >= seconds:
            ask["gave_up"] = stamp()
            channel.keep(ask)
            if not quiet:
                print(f"wx-feishu: 等了 {seconds / 60:.0f} 分钟，没有等到回复。问题还留着，用 wx-feishu check 再查。", file=sys.stderr)
            return NO_REPLY
        _pause(max(every, 1.0))


def do_check(channel: Channel, args: argparse.Namespace) -> int:
    if not channel.load(args.chat, args.config_dir):
        print("wx-feishu: 还没有设置群。", file=sys.stderr)
        return MISUSED
    messages = channel.timeline()
    came = 0
    for ask in channel.asks():
        for answer in channel.answers(ask, messages):
            came += 1
            channel.take(ask, answer, messages, ack=True)
            choice = matched(answer["text"], ask.get("choices") or [])
            print(f"[回复] 对「{heading(ask['question'])}」的回复：{answer['text']}" + (f"（对应选项：{choice}）" if choice else ""))
    for word in channel.free_words(messages):
        came += 1
        channel.mark("inbox", str(word["id"]))
        print(f"[留言] {word['text']}")
    if not came:
        print("没有新的回复或留言。")
    return 0


def do_inbox(channel: Channel, args: argparse.Namespace) -> int:
    if not channel.load(args.chat, args.config_dir):
        print("wx-feishu: 还没有设置群。", file=sys.stderr)
        return MISUSED
    words = channel.free_words(channel.timeline())
    for word in words:
        channel.mark("inbox", str(word["id"]))
        print(f"[留言] {word['text']}")
    if not words:
        print("没有新的留言。")
    return 0


def do_last(channel: Channel, args: argparse.Namespace) -> int:
    """The replies read most recently, whole: what an agent woken by one runs to read it."""
    channel.load(args.chat, args.config_dir)
    held = sorted(
        (dict(answer, question=ask["question"], tag=ask.get("from") or "") for ask in channel.asks() for answer in ask.get("answers", [])),
        key=lambda one: str(one.get("at") or ""), reverse=True,
    )[: max(args.n, 1)]
    for one in held:
        print(f"[回复] {one.get('at')} 对「{heading(one['question'])}」的回复：{one['text']}")
    if not held:
        print("还没有读到过回复。")
    return 0


def do_pending(channel: Channel, args: argparse.Namespace) -> int:
    channel.load(args.chat, args.config_dir)
    open_ = [one for one in channel.asks() if not one.get("answers")]
    for one in open_:
        print(f"{one['at']}  {heading(one['question'])}  （来自 {one.get('from') or '?'}）")
    if not open_:
        print("没有等着回复的问题。")
    return 0


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--chat", default="", help="群的 id（oc_ 开头）；不写用 setup 记下的")
    common.add_argument("--config-dir", default="", help="lark-cli 的配置目录；不写用 setup 记下的")
    said = argparse.ArgumentParser(prog="wx-feishu", description=__doc__.splitlines()[0])
    one = said.add_subparsers(dest="command", required=True)

    def with_text(what: argparse.ArgumentParser) -> None:
        what.add_argument("text", nargs="?", default=None, help="消息正文（Markdown）；不给就读 --file 或标准输入")
        what.add_argument("--file", default=None, help="正文所在的文件")
        what.add_argument("--from", dest="from_", default="", help="是谁在说，例如项目名或会话名；不写用当前目录名")

    keep = one.add_parser("setup", parents=[common], help="记下群、发送身份和配置目录（--chat、--config-dir 写在子命令之后）")
    keep.add_argument("--as", dest="as_", default="", help="user 或 bot")
    keep.set_defaults(do=do_setup)

    tell = one.add_parser("tell", parents=[common], help="发一条消息，不等回复")
    with_text(tell)
    tell.add_argument("--allow-framework", action="store_true", help="明知道是自动流程托管的会话也要发")
    tell.set_defaults(do=do_tell)

    ask = one.add_parser("ask", parents=[common], help="发一个问题，等对方在飞书里回复")
    with_text(ask)
    ask.add_argument("--choices", default="", help="可选项，用竖线分开，例如 \"继续|停下|改成乙\"")
    ask.add_argument("--wait", default="2h", help="最多等多久：600、15m、2h")
    ask.add_argument("--every", type=float, default=POLL_EVERY, help="每隔多少秒看一次")
    ask.add_argument("--no-wait", action="store_true", help="只发不等；之后用 check 查")
    ask.add_argument("--no-ack", action="store_true", help="收到回复后不在话题里回一句“已收到”")
    ask.add_argument("--allow-framework", action="store_true", help="明知道是自动流程托管的会话也要问")
    ask.set_defaults(do=do_ask)

    one.add_parser("check", parents=[common], help="查有没有新的回复或留言，不等待").set_defaults(do=do_check)
    done = one.add_parser("done", parents=[common], help="会话结束钩子：发出这一轮的结果，再听一会儿回复")
    done.add_argument("--from", dest="from_", default="", help="是哪个项目在说；不写用会话所在目录的名字")
    done.add_argument("--listen", type=float, default=1800.0, help="结束后再听多少秒的回复；0 为不听")
    done.add_argument("--min-turn", type=float, default=120.0, help="这一轮不足这么多秒的不通知（随口一问）")
    done.add_argument("--always", action="store_true", help="不管是否已通知过、是否有人看着终端，都发")
    done.add_argument("--no-ack", action="store_true")
    done.add_argument("--every", type=float, default=POLL_EVERY)
    done.set_defaults(do=do_done)
    one.add_parser("context", parents=[common], help="用户提交提示时的钩子：把飞书里没处理过的话带进来").set_defaults(do=do_context)
    codex = one.add_parser("codex", parents=[common], help="Codex 的 notify 程序：一轮结束时发出结果，并留下一个听回复的进程")
    codex.add_argument("payload", nargs="?", default="", help="Codex 传来的那一段 JSON")
    codex.add_argument("--quiet", type=float, default=600.0, help="这十分钟里已经发过消息的，不再发")
    codex.add_argument("--listen", type=float, default=1800.0, help="听多久回复；0 为不听")
    codex.set_defaults(do=do_codex)
    hearing = one.add_parser("codex-listen", parents=[common], help="codex 留下的进程：等到回复后送回那个会话")
    hearing.add_argument("--thread", default="")
    hearing.add_argument("--id", default="")
    hearing.add_argument("--listen", type=float, default=1800.0)
    hearing.add_argument("--every", type=float, default=POLL_EVERY)
    hearing.add_argument("--no-ack", action="store_true")
    hearing.set_defaults(do=do_codex_listen)
    claude = one.add_parser("claude", parents=[common], help="Claude Code 的 Stop 钩子：从会话记录里取这一轮的结果，发出去并听回复")
    claude.add_argument("--listen", type=float, default=1800.0, help="听多久回复；0 为不听")
    claude.add_argument("--min-turn", type=float, default=120.0)
    claude.add_argument("--from", dest="from_", default="")
    claude.add_argument("--every", type=float, default=POLL_EVERY)
    claude.add_argument("--no-ack", action="store_true")
    claude.set_defaults(do=do_claude)
    one.add_parser("inbox", parents=[common], help="查对方主动发来的留言，不等待").set_defaults(do=do_inbox)
    one.add_parser("pending", parents=[common], help="列出还没回复的问题").set_defaults(do=do_pending)
    last = one.add_parser("last", parents=[common], help="最近读到的回复全文（被唤醒时先执行它）")
    last.add_argument("--n", type=int, default=1, help="看最近几条")
    last.set_defaults(do=do_last)
    return said


def main(argv: list[str] | None = None, channel: Channel | None = None) -> int:
    args = parser().parse_args(argv)
    return args.do(channel or Channel(), args)


if __name__ == "__main__":
    sys.exit(main())

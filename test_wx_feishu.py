"""wx-feishu on a chat that lives in memory: no network, no lark-cli, no waiting.

    python3 -m pytest -q test_wx_feishu.py      (from this directory)
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import pytest
import subprocess

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import wx_feishu as wx  # noqa: E402

CHAT = "oc_test"
APP = {"sender_type": "app", "id": "cli_test", "name": "机器人"}
PERSON = {"sender_type": "user", "id": "ou_test", "name": "王炫绪"}


class Chat:
    """A chat that answers lark-cli's calls the way the real one was seen to."""

    def __init__(self) -> None:
        self.messages: list[dict] = []
        self.calls: list[list[str]] = []
        self.down = False
        self.scheduled: list[tuple[int, object]] = []  # (after how many listings, what to do)
        self.listings = 0

    def _add(self, sender: dict, content: str, kind: str = "text", thread: str = "") -> dict:
        one = {"message_id": f"om_{len(self.messages) + 1}", "message_position": str(len(self.messages) + 1),
               "create_time": "2026-12-07 16:00", "sender": dict(sender), "content": content, "msg_type": kind}
        if thread:
            one["thread_id"] = thread
            one["thread_replies"] = [dict(one)]
        self.messages.append(one)
        return one

    def person_says(self, text: str) -> dict:
        return self._add(PERSON, text)

    def person_replies_in_thread(self, root: str, text: str) -> None:
        for one in self.messages:
            if one["message_id"] == root:
                one.setdefault("thread_id", f"omt_{root}")
                one.setdefault("thread_replies", [dict(one)])
                one["thread_replies"].append({"message_id": f"om_t{len(one['thread_replies'])}_{root}", "sender": dict(PERSON),
                                              "content": text, "msg_type": "text"})
                return
        raise AssertionError(f"no message {root}")

    def after_listings(self, count: int, doing: object) -> None:
        self.scheduled.append((count, doing))

    def __call__(self, argv: list[str], config_dir: str) -> dict:
        self.calls.append(list(argv))
        if self.down:
            return {}
        if argv[:2] == ["im", "+messages-send"]:
            said = self._add(APP, argv[argv.index("--markdown") + 1], "post")
            return {"ok": True, "data": {"message_id": said["message_id"], "create_time": "2026-12-07 16:00:00"}}
        if argv[:2] == ["im", "+messages-reply"]:
            return {"ok": True, "data": {"message_id": "om_ack"}}
        if argv[:2] == ["im", "+chat-messages-list"]:
            self.listings += 1
            for count, doing in list(self.scheduled):
                if self.listings == count:
                    doing()
                    self.scheduled.remove((count, doing))
            return {"ok": True, "data": {"messages": [dict(one) for one in self.messages]}}
        return {"ok": False, "error": {"message": "unknown"}}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def rigged(tmp_path, monkeypatch):
    chat, clock = Chat(), Clock()
    monkeypatch.setattr(wx, "STATE", tmp_path / "state")
    monkeypatch.setattr(wx, "_now", clock.monotonic)
    monkeypatch.setattr(wx, "_pause", clock.sleep)
    monkeypatch.setattr(wx, "where_from", lambda tag: tag or "demo")
    channel = wx.Channel(call=chat, state=tmp_path / "state")
    assert wx.main(["setup", "--chat", CHAT, "--config-dir", "/私人/lark"], channel) == 0
    return chat, clock, channel


def test_setup_keeps_the_chat_and_sends_as_the_bot(rigged, capsys):
    chat, _, channel = rigged
    kept = json.loads((channel.state / "config.json").read_text(encoding="utf-8"))
    assert kept == {"chat_id": CHAT, "config_dir": "/私人/lark", "as": "bot"}
    assert wx.main(["tell", "任务做完了。", "--from", "项目甲"], channel) == 0
    sent = chat.calls[-1]
    assert sent[:6] == ["im", "+messages-send", "--as", "bot", "--chat-id", CHAT]
    assert sent[sent.index("--markdown") + 1] == "任务做完了。\n\n—— 来自：项目甲" and sent[-1] == sent[sent.index("--markdown") + 1]
    assert capsys.readouterr().out.strip() == "om_1"
    assert channel.config_dir == "/私人/lark", "the account's own configuration directory is used"


def test_a_tell_that_cannot_be_sent_says_so(rigged, capsys):
    chat, _, channel = rigged
    chat.down = True
    assert wx.main(["tell", "x"], channel) == wx.NOT_SENT
    assert "没有发出去" in capsys.readouterr().err


def test_a_plain_reply_goes_to_the_latest_ask_and_is_read_once(rigged, capsys):
    chat, _, channel = rigged
    assert wx.main(["ask", "继续甲还是改成乙？", "--choices", "继续甲|改成乙", "--no-wait"], channel) == 0
    ask = capsys.readouterr().out.strip()
    assert channel.asks()[0]["position"] == 1 and channel.asks()[0]["choices"] == ["继续甲", "改成乙"]
    sent = chat.messages[0]["content"]
    assert sent.startswith("**【需要你回复】继续甲还是改成乙？**") and "1. 继续甲\n2. 改成乙" in sent
    chat.person_says("先做别的，不用管")
    chat.person_says("2")
    assert wx.main(["check"], channel) == 0
    out = capsys.readouterr().out
    assert "[回复] 对「继续甲还是改成乙？」的回复：先做别的，不用管\n" in out, "free words match no choice"
    assert "回复：2（对应选项：改成乙）" in out, "a number names its choice"
    assert wx.main(["check"], channel) == 0
    assert wx.main(["check"], channel) == 0 and "没有新的回复" in capsys.readouterr().out
    assert [one["text"] for one in channel.asks()[0]["answers"]] == ["先做别的，不用管", "2"]


def test_a_reply_in_a_thread_belongs_to_its_ask_even_when_another_ask_came_later(rigged, capsys):
    chat, _, channel = rigged
    wx.main(["ask", "第一个问题？", "--no-wait"], channel)
    wx.main(["ask", "第二个问题？", "--no-wait"], channel)
    capsys.readouterr()
    chat.person_replies_in_thread("om_1", "答第一个")
    chat.person_says("答第二个")
    assert wx.main(["check"], channel) == 0
    out = capsys.readouterr().out
    assert "对「第一个问题？」的回复：答第一个" in out and "对「第二个问题？」的回复：答第二个" in out
    assert "对「第一个问题？」的回复：答第二个" not in out


def test_asking_waits_for_the_reply_then_prints_it_with_the_choice_it_names(rigged, capsys):
    chat, clock, channel = rigged
    chat.after_listings(3, lambda: chat.person_says("1"))
    assert wx.main(["ask", "装哪个版本？", "--choices", "稳定版|最新版", "--wait", "10m", "--every", "5"], channel) == wx.REPLY_CAME
    out = capsys.readouterr().out
    assert out == "1\n（对应选项：稳定版）\n"
    assert clock.slept == [5.0], "it looked, waited, and found it on its second look (the third of the chat's)"
    acks = [one for one in chat.calls if one[:2] == ["im", "+messages-send"] and one[one.index("--markdown") + 1] == "已收到你的回复，agent 接着处理。"]
    assert len(acks) == 1, "a reply in the chat is acknowledged in the chat"
    assert channel.asks()[0]["answered"]


def test_a_reply_that_came_in_the_thread_is_acknowledged_in_it(rigged, capsys):
    chat, _, channel = rigged
    chat.after_listings(3, lambda: chat.person_replies_in_thread("om_1", "继续甲"))
    assert wx.main(["ask", "怎么办？", "--choices", "继续甲|停下", "--wait", "5m", "--every", "5"], channel) == wx.REPLY_CAME
    assert capsys.readouterr().out == "继续甲\n（对应选项：继续甲）\n"
    said = [one for one in chat.calls if one[:2] == ["im", "+messages-reply"]]
    assert len(said) == 1 and said[0][said[0].index("--message-id") + 1] == "om_1"
    assert said[0][said[0].index("--text") + 1] == "已收到你的回复，agent 接着处理。"
    assert channel.asks()[0]["answers"][0]["where"] == "thread"


def test_when_nobody_answers_within_the_wait_it_says_so_and_the_ask_stays(rigged, capsys):
    chat, clock, channel = rigged
    assert wx.main(["ask", "在吗？", "--wait", "1m", "--every", "20"], channel) == wx.NO_REPLY
    assert "等了 1 分钟，没有等到回复" in capsys.readouterr().err
    assert clock.slept == [20.0, 20.0, 20.0]
    assert channel.asks()[0].get("gave_up") and not channel.asks()[0].get("answers")
    assert wx.main(["pending"], channel) == 0 and "在吗？" in capsys.readouterr().out


def test_what_the_person_says_unprompted_waits_in_the_inbox_and_is_told_from_replies(rigged, capsys):
    chat, _, channel = rigged
    chat.person_says("今天先别动那个项目")
    wx.main(["ask", "可以开始了吗？", "--no-wait"], channel)
    capsys.readouterr()
    chat.person_says("可以")
    assert wx.main(["inbox"], channel) == 0
    assert capsys.readouterr().out == "[留言] 今天先别动那个项目\n"
    assert wx.main(["inbox"], channel) == 0 and "没有新的留言" in capsys.readouterr().out
    assert wx.main(["check"], channel) == 0 and "回复：可以" in capsys.readouterr().out
    assert wx.main(["check"], channel) == 0 and "[留言]" not in capsys.readouterr().out


def test_a_reply_is_matched_to_a_choice_by_number_or_by_its_first_words():
    choices = ["继续甲", "改成乙", "先停下"]
    assert wx.matched("1", choices) == "继续甲" and wx.matched(" 2.", choices) == "改成乙" and wx.matched("3、", choices) == "先停下"
    assert wx.matched("先停", choices) == "先停下" and wx.matched("改成乙试试", choices) == "改成乙"
    assert wx.matched("9", choices) == "" and wx.matched("我再想想", choices) == "" and wx.matched("随便", []) == ""


def test_how_long_reads_seconds_minutes_and_hours_and_refuses_the_rest():
    assert wx.how_long("600") == 600 and wx.how_long("15m") == 900 and wx.how_long("2h") == 7200 and wx.how_long("90s") == 90
    with pytest.raises(SystemExit):
        wx.how_long("一会儿")


def test_without_a_chat_nothing_is_sent_and_it_says_what_to_do(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(wx, "STATE", tmp_path / "state")
    monkeypatch.delenv("WX_FEISHU_CHAT", raising=False)
    channel = wx.Channel(call=lambda argv, config_dir: pytest.fail("nothing may be sent"), state=tmp_path / "state")
    assert wx.main(["tell", "x"], channel) == wx.MISUSED
    assert "wx-feishu setup --chat" in capsys.readouterr().err


def host(turn_began_ago: float | None, said: str = "做完了：三处都改好并测过。", name: str = "把登录修好", tmp: str = "/work/login") -> dict:
    began = (wx.time.time() - turn_began_ago) * 1000 if turn_began_ago is not None else 0
    return {"session_id": "s", "cwd": tmp, "model": "GLM", "stop_hook_active": False, "last_assistant_message": said,
            "parent_business_info": {"name": name, "begin_at": began, "product": "cli"}}


def run_hook(channel, argv: list[str], stdin: dict | None, monkeypatch, **env: str) -> tuple[int, str, str]:
    import io
    for key in ("TMUX", "TMUX_PANE", *wx.FRAMEWORK, "WX_FEISHU_HOOKS"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(stdin) if stdin is not None else "not json"))
    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    code = wx.main(argv, channel)
    return code, out.getvalue(), err.getvalue()


def notices(chat: Chat) -> list[str]:
    return [one["content"] for one in chat.messages if one["msg_type"] == "post" and one["content"].startswith("**【会话任务已完成】")]


def test_at_a_turn_s_end_the_person_is_told_what_the_agent_finished_with(rigged, monkeypatch):
    chat, _, channel = rigged
    code, out, err = run_hook(channel, ["done", "--listen", "0", "--min-turn", "60"], host(600), monkeypatch)
    assert code == 0 and out == "" and err == ""
    (told,) = notices(chat)
    assert told.startswith("**【会话任务已完成】把登录修好**")
    assert "项目：login。" in told and "这一轮用了 10 分钟" in told and "干活的模型：GLM" in told
    assert "做完了：三处都改好并测过。" in told and "在这条消息下回复" in told
    assert channel.asks()[-1]["kind"] == "done" and channel.sent_since(wx.time.time() - 60)


def test_a_turn_the_agent_already_told_of_a_quick_turn_a_watched_terminal_and_a_framework_session_are_left_alone(rigged, monkeypatch):
    chat, _, channel = rigged
    assert run_hook(channel, ["done", "--listen", "0"], host(600), monkeypatch, HUMANIZE_HOME="/x")[0] == 0
    assert run_hook(channel, ["done", "--listen", "0"], host(600), monkeypatch, HUMANIZE_PERSONALIZED="1")[0] == 0
    assert run_hook(channel, ["done", "--listen", "0"], host(30), monkeypatch)[0] == 0, "a quick exchange is not worth a message"
    assert run_hook(channel, ["done", "--listen", "0"], host(600), monkeypatch, WX_FEISHU_HOOKS="0")[0] == 0
    assert notices(chat) == []
    assert run_hook(channel, ["done", "--listen", "0", "--always"], host(600), monkeypatch)[0] == 0
    assert len(notices(chat)) == 1
    assert run_hook(channel, ["done", "--listen", "0"], host(600), monkeypatch)[0] == 0
    assert len(notices(chat)) == 1, "the agent (or this hook) already told during this turn"


def test_the_turn_that_does_what_the_person_replied_is_told_of_however_quick(rigged, monkeypatch):
    chat, clock, channel = rigged
    chat.after_listings(2, lambda: chat.person_says("再回复四个字"))
    code, out, err = run_hook(channel, ["ask", "收到请回复。", "--wait", "60", "--every", "10"], {}, monkeypatch)
    assert code == 0 and "再回复四个字" in out
    code, out, err = run_hook(channel, ["done", "--listen", "0"], host(40, said="明白了"), monkeypatch)  # a quick turn
    assert (code, out, err) == (0, "", "")
    told = notices(chat)
    assert len(told) == 1 and "明白了" in told[-1] and "用了 1 分钟" in told[-1], "the person is waiting for this answer: it goes out though the turn was quick"


def test_a_watched_terminal_does_not_need_telling(rigged, monkeypatch):
    chat, _, channel = rigged
    seen = {}

    def tmux(argv, **_):
        seen["argv"] = argv
        return subprocess.CompletedProcess(argv, 0, "1\n", "")

    monkeypatch.setattr(wx.subprocess, "run", tmux)
    assert run_hook(channel, ["done", "--listen", "0"], host(600), monkeypatch, TMUX="/tmp/tmux-0/default,99,0", TMUX_PANE="%3")[0] == 0
    assert seen["argv"][-4:] == ["-p", "-t", "%3", "#{session_attached}"] and seen["argv"][1:3] == ["-S", "/tmp/tmux-0/default"]
    assert notices(chat) == []


def test_after_telling_the_hook_listens_and_wakes_the_agent_when_the_person_answers(rigged, monkeypatch):
    chat, clock, channel = rigged
    chat.after_listings(2, lambda: chat.person_replies_in_thread("om_1", "再把测试补上"))
    code, out, err = run_hook(channel, ["done", "--listen", "60", "--every", "10", "--min-turn", "0"], host(30), monkeypatch)
    assert code == 2 and "用户在飞书里回复了你刚完成的会话" in err and "再把测试补上" in err and "wx-feishu last" in err
    assert out == "", "a hook's stdout is parsed; the reason goes to stderr"
    assert channel.asks()[-1]["answers"][0]["text"] == "再把测试补上"
    said = [one for one in chat.calls if one[:2] == ["im", "+messages-reply"]]
    assert len(said) == 1 and said[0][said[0].index("--message-id") + 1] == "om_1", "the person is told in the thread that it was read"


def test_an_agent_woken_by_a_reply_reads_it_whole_however_read_it_already(rigged, capsys, monkeypatch):
    chat, _, channel = rigged
    wx.main(["ask", "装哪个版本？", "--choices", "稳定版|最新版", "--no-wait"], channel)
    chat.person_says("最新版，理由稍后说：" + "很长的一句理由。" * 40)
    assert wx.main(["check"], channel) == 0
    capsys.readouterr()
    assert wx.main(["last"], channel) == 0
    out = capsys.readouterr().out
    assert out.startswith("[回复] ") and "对「装哪个版本？」的回复：最新版，理由稍后说：" in out and "很长的一句理由。" * 40 in out
    assert wx.main(["last", "--n", "3"], channel) == 0 and capsys.readouterr().out.count("[回复]") == 1


def test_when_nobody_answers_the_hook_leaves_the_agent_asleep(rigged, monkeypatch):
    chat, clock, channel = rigged
    code, out, err = run_hook(channel, ["done", "--listen", "30", "--every", "10", "--min-turn", "0"], host(30), monkeypatch)
    assert (code, out, err) == (0, "", "") and clock.slept == [10.0, 10.0, 10.0]


def test_at_a_prompt_what_was_said_in_feishu_joins_it_and_nothing_is_said_when_nothing_came(rigged, monkeypatch):
    chat, _, channel = rigged
    wx.main(["ask", "可以开始了吗？", "--no-wait"], channel)
    chat.person_says("可以，开始吧")
    code, out, err = run_hook(channel, ["context"], {"prompt": "继续"}, monkeypatch)
    assert code == 0 and err == ""
    said = json.loads(out)
    assert said["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    assert said["hookSpecificOutput"]["additionalContext"] == "用户在飞书里说过这些话，还没有处理：\n- 对「可以开始了吗？」的回复：可以，开始吧"
    code, out, err = run_hook(channel, ["context"], {"prompt": "继续"}, monkeypatch)
    assert (code, out) == (0, ""), "nothing new, nothing added"
    assert run_hook(channel, ["context"], {}, monkeypatch, HUMANIZE_HOME="/x") == (0, "", "")


def test_a_hook_that_cannot_read_its_input_or_has_no_chat_troubles_nobody(rigged, monkeypatch):
    chat, _, channel = rigged
    assert run_hook(channel, ["done", "--listen", "0"], None, monkeypatch) == (0, "", "")
    (channel.state / "config.json").unlink()
    assert run_hook(channel, ["done", "--listen", "30"], host(30), monkeypatch) == (0, "", "")
    assert chat.calls == []

"""wx-feishu on a chat that lives in memory: no network, no lark-cli, no waiting.

    python3 -m pytest -q test_wx_feishu.py      (from this directory)
"""

from __future__ import annotations

import importlib.util
import json
import time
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
               "create_time": time.strftime("%Y-%m-%d %H:%M", time.gmtime()), "sender": dict(sender),
               "content": content, "msg_type": kind}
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
        """Has `doing` happen when the chat has been listed `count` more times."""
        self.scheduled.append((self.listings + count, doing))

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
            # As the real listing does: one page, from the end asked for.
            order = argv[argv.index("--order") + 1] if "--order" in argv else "asc"
            size = int(argv[argv.index("--page-size") + 1]) if "--page-size" in argv else 50
            rows = list(reversed(self.messages)) if order == "desc" else list(self.messages)
            return {"ok": True, "data": {"messages": [dict(one) for one in rows[:size]]}}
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
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    monkeypatch.delenv("WX_FEISHU_HOOKS", raising=False)
    for name in wx.FRAMEWORK:
        monkeypatch.delenv(name, raising=False)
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


def test_an_agent_inside_an_automated_loop_is_kept_out_of_the_chat(rigged, capsys, monkeypatch, tmp_path):
    chat, _, channel = rigged
    monkeypatch.setenv("HUMANIZE_HOME", "/state/hmz")
    assert wx.main(["ask", "可以开始了吗？", "--no-wait"], channel) == wx.MISUSED
    assert wx.main(["tell", "做完了。"], channel) == wx.MISUSED
    err = capsys.readouterr().err
    assert "hmz 托管" in err and "不要在它里面用这个工具" in err
    monkeypatch.delenv("HUMANIZE_HOME")
    assert wx.main(["ask", "可以开始了吗？", "--no-wait"], channel) == 0, "no loop, no marker: an ordinary session may ask"
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".humanize/rlcr/x").mkdir(parents=True)
    (tmp_path / ".humanize/rlcr/x/state.md").write_text("current_round: 1\n")
    assert wx.main(["tell", "做完了。"], channel) == wx.MISUSED and "RLCR 循环" in capsys.readouterr().err
    assert wx.main(["tell", "做完了。", "--allow-framework"], channel) == 0
    sent = [one for one in chat.calls if one[:2] == ["im", "+messages-send"]]
    assert len(sent) == 2, "the ask, then the one that insisted"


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


def test_the_listing_holds_the_newest_fifty_and_is_given_oldest_first(rigged):
    chat, _, channel = rigged
    for number in range(60):
        chat._add(APP, f"第 {number} 条")
    rows = channel.timeline()
    assert [int(one["message_position"]) for one in rows] == list(range(11, 61)), "the newest fifty, oldest first"
    assert chat.calls[-1][chat.calls[-1].index("--order") + 1] == "desc"


def test_in_a_long_chat_an_ask_is_found_and_what_was_typed_days_before_does_not_answer_it(rigged, capsys):
    """What happened on 2026-12-09: past the fiftieth message no ask was in the listing, and two
    messages left by a test two days before answered every ask the moment it was sent."""
    chat, _, channel = rigged
    early, early_too = chat.person_says("1"), chat.person_says("第二条：改成乙")
    early["create_time"] = early_too["create_time"] = "2026-12-07 16:11"
    for number in range(58):
        chat._add(APP, f"第 {number} 条")
    code = wx.main(["ask", "现在重启吗？", "--choices", "现在重启|先不重启", "--wait", "0", "--from", "demo", "--no-ack"], channel)
    said = channel.asks()[-1]
    assert (code, said["position"], said["answers"]) == (wx.NO_REPLY, 61, []), "found where it stands, and answered by nothing older"
    assert "第二条" not in capsys.readouterr().out
    chat.person_says("现在重启")
    code = wx.main(["check"], channel)
    assert code == 0 and "现在重启" in capsys.readouterr().out, "a reply typed after it still reaches it"


def test_nothing_typed_before_an_ask_answers_it_where_its_place_is_not_known(rigged):
    chat, _, channel = rigged
    early = chat.person_says("1")
    early["create_time"] = "2026-12-09 15:30"
    ask = {"id": "om_not_listed_yet", "position": 0, "thread": "", "at": wx.stamp(), "question": "问", "choices": [], "answers": []}
    assert channel.answers(ask, [one for one in chat.messages if one is not early] + [dict(early, message_position="99")]) == []
    same_minute = chat.person_says("1")
    found = channel.answers(ask, chat.messages)
    assert [one["text"] for one in found] == ["1"] and found[0]["id"] == same_minute["message_id"]


def test_a_number_typed_behind_the_name_of_who_it_answers_is_that_choice(rigged, capsys):
    """How replies came on 2026-12-09 and 12-10: "@王炫绪的飞书 CLI（集群开发机） 1", in the topic."""
    chat, clock, channel = rigged
    clock.sleep = lambda seconds: None
    chat.after_listings(1, lambda: chat.person_replies_in_thread(chat.messages[-1]["message_id"], "@王炫绪的飞书 CLI（集群开发机） 1"))
    code = wx.main(["ask", "现在重启吗？", "--choices", "现在重启|先不重启", "--wait", "60", "--from", "demo", "--no-ack"], channel)
    out = capsys.readouterr().out.splitlines()
    assert code == wx.REPLY_CAME and out[0].endswith(" 1") and out[1] == "（对应选项：现在重启）", out
    chat.person_replies_in_thread(chat.messages[-1]["message_id"], "@王炫绪的飞书 CLI（集群开发机）")
    assert wx.matched("@王炫绪的飞书 CLI（集群开发机）", ["现在重启", "先不重启"]) == "", "a bare mention names nothing"
    assert wx.matched("@某人 第 2 条那个改成乙 3", ["甲", "乙", "丙"]) == "", "words around the number are the person's own: left to them"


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


def test_a_project_where_a_framework_runs_a_loop_is_that_framework_s_own(tmp_path):
    assert wx.framework_loop(str(tmp_path)) is False
    (tmp_path / ".hmz/rlcr/2026-12-07_10-00-00").mkdir(parents=True)
    assert wx.framework_loop(str(tmp_path)) is False, "a loop directory alone is not a running loop"
    (tmp_path / ".hmz/rlcr/2026-12-07_10-00-00/state.md").write_text("current_round: 1\n")
    assert wx.framework_loop(str(tmp_path)) is True
    (tmp_path / ".hmz/rlcr/2026-12-07_10-00-00/state.md").unlink()
    (tmp_path / ".humanize/rlcr/x").mkdir(parents=True)
    (tmp_path / ".humanize/rlcr/x/state.md").write_text("current_round: 2\n")
    assert wx.framework_loop(str(tmp_path)) is True
    assert wx.framework_loop(str(tmp_path / "nowhere")) is False


ORIGIN = {"socket": "/tmp/wx-test.sock", "pane": "%7", "pane_pid": 123}
IDLE = "› Ask Codex to do anything\n  ? for shortcuts\n"


class FakeTmux:
    def __init__(self, **state):
        self.state = dict(reported_pane="%7", reported_pid=123, command="node", mode="0", alternate="1",
                          dead="0", tty="/dev/pts/77", screen=IDLE,
                          ps="456 Sl+  node /opt/node/bin/codex\n457 Sl+  /opt/codex/bin/codex\n")
        self.state.update(state)
        self.calls: list[list[str]] = []
        self.inputs: dict[str, str] = {}
        self.fail: set[str] = set()

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        if argv[0] == "ps":
            return subprocess.CompletedProcess(argv, 1 if "ps" in self.fail else 0, self.state["ps"], "")
        command = argv[3]
        if command in self.fail:
            return subprocess.CompletedProcess(argv, 1, "", "refused")
        if command == "display-message":
            if "session_attached" in argv[-1]:
                return subprocess.CompletedProcess(argv, 0, "0\n", "")
            if "pane_current_command" in argv[-1]:
                out = "\t".join(str(self.state[one]) for one in
                                ("reported_pane", "reported_pid", "command", "mode", "alternate", "dead", "tty"))
            else:
                out = f"{self.state['reported_pane']}\t{self.state['reported_pid']}"
            return subprocess.CompletedProcess(argv, 0, out + "\n", "")
        if command == "capture-pane":
            return subprocess.CompletedProcess(argv, 0, self.state["screen"], "")
        if command == "load-buffer":
            self.inputs[argv[argv.index("-b") + 1]] = kwargs["input"]
        return subprocess.CompletedProcess(argv, 0, "", "")

    def commands(self, name: str) -> list[list[str]]:
        return [argv for argv in self.calls if argv[0] == "tmux" and argv[3] == name]


def codex_turn(cwd: str = "/work/login", thread: str = "th-1", asked: str = "把登录修好", said: str = "修好了。") -> str:
    return json.dumps({"type": "agent-turn-complete", "thread-id": thread, "turn-id": "t-1", "cwd": cwd,
                       "client": "codex_exec", "input-messages": [asked], "last-assistant-message": said}, ensure_ascii=False)


def test_an_ask_records_its_exact_tmux_pane_and_outside_tmux_records_nothing(rigged, monkeypatch):
    _, _, channel = rigged
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    monkeypatch.setenv("TMUX", "/tmp/wx-test.sock,99,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    assert wx.main(["ask", "在 tmux 里？", "--no-wait"], channel) == 0
    assert channel.asks()[-1]["tmux"] == ORIGIN
    monkeypatch.delenv("TMUX")
    monkeypatch.delenv("TMUX_PANE")
    assert wx.main(["ask", "不在 tmux 里？", "--no-wait"], channel) == 0
    assert "tmux" not in channel.asks()[-1]


def test_tmux_origin_refuses_query_errors_bad_fields_and_a_dead_process(monkeypatch):
    monkeypatch.setenv("TMUX", "/tmp/wx-test.sock,99,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    results = [None]
    results += [subprocess.CompletedProcess([], code, out, "") for code, out in [
        (1, ""), (0, "bad\n"), (0, "%8\t123\n"), (0, "%7\tbad\n"), (0, "%7\t0\n"),
    ]]
    for result in results:
        monkeypatch.setattr(wx, "tmux_call", lambda *args, _result=result, **kwargs: _result)
        assert wx.tmux_origin() == {}


def test_tmux_and_foreground_process_operating_system_errors_are_refusals(monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("missing")

    monkeypatch.setattr(wx.subprocess, "run", broken)
    assert wx.tmux_call("/tmp/wx-test.sock", ["display-message"]) is None
    assert wx.foreground_codex("/dev/pts/77") is False


def test_codex_s_notice_records_the_asking_pane_for_this_very_reply(rigged, monkeypatch):
    chat, _, channel = rigged
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    monkeypatch.setattr(wx.subprocess, "Popen", lambda *args, **kwargs: None)
    monkeypatch.setenv("TMUX", "/tmp/wx-test.sock,99,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    assert wx.main(["codex", codex_turn(), "--listen", "0"], channel) == 0
    assert channel.asks()[-1]["tmux"] == ORIGIN
    assert "回复会直接送进它的终端" in notices(chat)[0]


def test_a_reply_is_pasted_as_one_plain_multiline_message_and_the_buffer_is_removed(monkeypatch):
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    text = "\x1b[31m第一行\x1b[0m\n第二行：Enter Up C-c 都只是文字\x00\x1b]0;标题\a"
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, text) == (True, "")
    clean = "第一行\n第二行：Enter Up C-c 都只是文字"
    assert list(tmux.inputs.values()) == [clean]
    pasted = tmux.commands("paste-buffer")[0]
    assert pasted[pasted.index("-p") + 1] == "-b" and pasted[-1] == "%7"
    entered = tmux.commands("send-keys")
    assert len(entered) == 1 and entered[0][-2:] == ["%7", "Enter"]
    assert all(clean not in argv for argv in entered), "reply text is never a send-keys argument"
    assert len(tmux.commands("delete-buffer")) == 1


@pytest.mark.parametrize("origin", [
    {}, {"socket": "relative", "pane": "%7", "pane_pid": 123},
    {"socket": "/tmp/wx-test.sock", "pane": "other", "pane_pid": 123},
    {"socket": "/tmp/wx-test.sock", "pane": "%7", "pane_pid": "bad"},
])
def test_delivery_refuses_a_missing_or_invalid_record_without_calling_tmux(origin, monkeypatch):
    monkeypatch.setattr(wx.subprocess, "run", lambda *args, **kwargs: pytest.fail("tmux must not be called"))
    assert wx.deliver_codex_tmux({"tmux": origin} if origin else {}, "回复")[0] is False


@pytest.mark.parametrize("state,why", [
    ({"reported_pane": "%8"}, "pane changed"),
    ({"reported_pid": 999}, "pane changed"),
    ({"command": "bash"}, "foreground is not codex"),
    ({"ps": "456 Sl+  bash\n"}, "foreground is not codex"),
    ({"dead": "1"}, "pane is dead"),
    ({"mode": "1"}, "pane is in a mode"),
    ({"alternate": "0"}, "codex screen is not active"),
    ({"screen": IDLE + "• Working (5s • esc to interrupt)\n"}, "codex is busy or its composer is not empty"),
    ({"screen": "› 已有草稿\n? for shortcuts\n"}, "codex is busy or its composer is not empty"),
])
def test_delivery_refuses_a_changed_wrong_or_busy_pane(state, why, monkeypatch):
    tmux = FakeTmux(**state)
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "回复") == (False, why)
    assert tmux.commands("load-buffer") == [] and tmux.commands("send-keys") == []


@pytest.mark.parametrize("failed,why", [
    ("display-message", "pane not found"),
    ("ps", "foreground is not codex"),
    ("capture-pane", "codex is busy or its composer is not empty"),
    ("load-buffer", "load buffer failed"),
    ("paste-buffer", "paste failed"),
    ("send-keys", "enter failed"),
])
def test_delivery_refuses_every_tmux_or_process_query_failure(failed, why, monkeypatch):
    tmux = FakeTmux()
    tmux.fail.add(failed)
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "回复") == (False, why)
    assert len(tmux.commands("send-keys")) == (1 if failed == "send-keys" else 0)
    if failed in {"load-buffer", "paste-buffer", "send-keys"}:
        assert len(tmux.commands("delete-buffer")) == 1


def test_delivery_refuses_malformed_pane_metadata(monkeypatch):
    shown = subprocess.CompletedProcess([], 0, "not enough fields\n", "")
    monkeypatch.setattr(wx, "tmux_call", lambda *args, **kwargs: shown)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "回复") == (False, "pane not found")


def test_a_native_codex_foreground_command_needs_no_node_process_lookup(monkeypatch):
    tmux = FakeTmux(command="codex")
    tmux.fail.add("ps")
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "回复") == (True, "")
    assert all(argv[0] != "ps" for argv in tmux.calls)


def test_delivery_also_refuses_operating_system_errors_and_empty_plain_text(monkeypatch):
    original = wx.tmux_call
    monkeypatch.setattr(wx, "tmux_call", lambda *args, **kwargs: None)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "回复") == (False, "pane not found")
    monkeypatch.setattr(wx, "tmux_call", original)
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    assert wx.deliver_codex_tmux({"tmux": ORIGIN}, "\x1b[31m\x00") == (False, "reply has no plain text")


def test_terminal_control_sequences_are_removed_but_line_breaks_survive():
    assert wx.without_terminal_controls("甲\x1b[31m乙\x1b[0m\n丙\x00\x7f\x9b2J丁") == "甲乙\n丙丁"
    assert wx.without_terminal_controls("甲\x1b]0;标题\a乙\x1bP私有串\x1b\\丙") == "甲乙丙"
    assert wx.without_terminal_controls("甲\x1b]没有结束") == "甲"


def test_what_codex_hands_its_notify_program_at_a_turn_s_end_is_told_of_and_left_a_listener(rigged, monkeypatch):
    chat, _, channel = rigged
    left = []
    monkeypatch.setattr(wx.subprocess, "Popen", lambda argv, **kw: left.append(argv))
    code = wx.main(["codex", codex_turn(), "--listen", "600"], channel)
    assert code == 0
    (told,) = notices(chat)
    assert told.startswith("**【会话任务已完成】把登录修好**") and "修好了。" in told and "项目：login。" in told and "这一轮用了" not in told
    assert channel.asks()[-1]["kind"] == "done" and channel.asks()[-1]["thread"] == ""
    assert len(left) == 1 and left[0][2:5] == ["codex-listen", "--thread", "th-1"] and left[0][-2:] == ["--listen", "600.0"]
    code = wx.main(["codex", codex_turn()], channel)  # the same session told a moment ago: not told of again
    assert code == 0 and len(notices(chat)) == 1 and len(left) == 1
    assert wx.main(["codex", codex_turn(thread="th-9", asked="把登出也修好", said="也修好了。"), "--listen", "0"], channel) == 0
    assert len(notices(chat)) == 2, "another session's turn is its own"
    assert wx.main(["codex", codex_turn(thread="th-9", asked="把登出也修好", said="也修好了。"), "--listen", "0"], channel) == 0
    assert len(notices(chat)) == 2, "the same turn ended twice over is told of once"


def test_codex_s_own_turn_that_only_names_the_last_one_is_not_work_done(rigged, monkeypatch):
    chat, _, channel = rigged
    monkeypatch.setattr(wx.subprocess, "Popen", lambda argv, **kw: None)
    naming = "Generate a concise, single-line task title of at most 36 characters and under 50 unicode codepoints"
    assert wx.main(["codex", codex_turn(thread="a", asked=naming, said='{"title":"修登录"}'), "--listen", "0"], channel) == 0
    assert wx.main(["codex", codex_turn(thread="b", said='{"title":"修登录"}'), "--listen", "0"], channel) == 0, "a title in a JSON wrapper"
    assert notices(chat) == [] and channel.asks() == []


def test_codex_s_notify_program_ignores_what_is_not_a_turn_that_ended_and_framework_sessions(rigged, monkeypatch, tmp_path):
    chat, _, channel = rigged
    left = []
    seen = {}

    def popen(argv, **kw):
        left.append(argv)
        seen.update(kw)

    monkeypatch.setattr(wx.subprocess, "Popen", popen)
    assert wx.main(["codex", json.dumps({"type": "something-else"}), "--listen", "600"], channel) == 0
    assert wx.main(["codex", "not json", "--listen", "600"], channel) == 0
    assert wx.main(["codex", "", "--listen", "600"], channel) == 0
    (tmp_path / ".humanize/rlcr/x").mkdir(parents=True)
    (tmp_path / ".humanize/rlcr/x/state.md").write_text("current_round: 1\n")
    assert wx.main(["codex", codex_turn(str(tmp_path)), "--listen", "600"], channel) == 0
    assert left == [] and notices(chat) == [] and chat.calls == [], "nothing is sent, nothing is left behind"
    assert wx.main(["codex", codex_turn(), "--listen", "600"], channel) == 0
    assert len(left) == 1 and seen.get("start_new_session") is True and seen.get("stdin") == -3


def test_the_listener_carries_the_person_s_answer_back_into_the_codex_session_or_says_it_could_not(rigged, capsys, monkeypatch):
    chat, _, channel = rigged
    monkeypatch.setattr(wx, "codex_daemon_running", lambda: False)
    wx.main(["codex", codex_turn(), "--listen", "600"], channel)
    ident = channel.asks()[-1]["id"]
    ran = []

    def run(argv, **_):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0, "queued", "")

    monkeypatch.setattr(wx.subprocess, "run", run)
    chat.after_listings(2, lambda: chat.person_replies_in_thread(ident, "再把测试补上"))
    assert wx.main(["codex-listen", "--thread", "th-1", "--id", ident, "--listen", "60", "--every", "10"], channel) == 0
    assert len(ran) == 1 and ran[0][:3] == ["codex", "queue", "--thread"] and ran[0][3] == "th-1"
    assert "再把测试补上" in ran[0][ran[0].index("--message") + 1] and ran[0][-1] == "--resume"
    carried = channel.asks()[-1]["carried"]
    assert carried == {"how": "codex queue", "ok": True, "said": "queued", "at": carried["at"],
                       "tmux_refusal": "no pane recorded", "woke": False}
    assert "正在运行的终端没有被唤醒" in chat.messages[-1]["content"]

    def failing(argv, **_):
        return subprocess.CompletedProcess(argv, 1, "", "no such thread")

    monkeypatch.setattr(wx.subprocess, "run", failing)
    assert wx.main(["codex", codex_turn(thread="th-2", asked="把登出也修好", said="登出也修好了。"), "--listen", "0"], channel) == 0
    second = channel.asks()[-1]["id"]
    assert second != ident and len(notices(chat)) == 2
    chat.after_listings(2, lambda: chat.person_says("继续"))
    assert wx.main(["codex-listen", "--thread", "th-2", "--id", second, "--listen", "60", "--every", "10"], channel) == 0
    assert channel.asks()[-1]["carried"]["ok"] is False
    assert "没能送回 Codex 的那个会话" in chat.messages[-1]["content"] and "no such thread" in chat.messages[-1]["content"]


def test_without_a_daemon_the_listener_wakes_the_recorded_idle_codex_pane(rigged, monkeypatch):
    chat, _, channel = rigged
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    monkeypatch.setattr(wx.subprocess, "Popen", lambda *args, **kwargs: None)
    monkeypatch.setattr(wx, "codex_daemon_running", lambda: False)
    monkeypatch.setenv("TMUX", "/tmp/wx-test.sock,99,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    wx.main(["codex", codex_turn(), "--listen", "0"], channel)
    ident = channel.asks()[-1]["id"]
    chat.after_listings(2, lambda: chat.person_replies_in_thread(ident, "第一行\n第二行"))
    assert wx.main(["codex-listen", "--thread", "th-1", "--id", ident, "--listen", "60", "--every", "10"], channel) == 0
    carried = channel.asks()[-1]["carried"]
    assert carried["how"] == "tmux paste" and carried["ok"] is True and carried["woke"] is True
    assert "第一行\n第二行" in next(iter(tmux.inputs.values()))
    assert all(argv[0] != "codex" for argv in tmux.calls), "a delivered reply is not queued a second time"


def test_a_running_daemon_keeps_the_original_queue_route_and_never_touches_tmux(rigged, monkeypatch):
    chat, _, channel = rigged
    tmux = FakeTmux()
    monkeypatch.setattr(wx.subprocess, "run", tmux)
    monkeypatch.setattr(wx.subprocess, "Popen", lambda *args, **kwargs: None)
    monkeypatch.setenv("TMUX", "/tmp/wx-test.sock,99,0")
    monkeypatch.setenv("TMUX_PANE", "%7")
    wx.main(["codex", codex_turn(), "--listen", "0"], channel)
    ident = channel.asks()[-1]["id"]
    chat.after_listings(2, lambda: chat.person_replies_in_thread(ident, "继续"))
    ran = []

    def queue(argv, **kwargs):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0, "queued and resumed", "")

    monkeypatch.setattr(wx, "codex_daemon_running", lambda: True)
    monkeypatch.setattr(wx.subprocess, "run", queue)
    assert wx.main(["codex-listen", "--thread", "th-1", "--id", ident, "--listen", "60", "--every", "10"], channel) == 0
    assert len(ran) == 1 and ran[0][:2] == ["codex", "queue"] and ran[0][-1] == "--resume"
    assert channel.asks()[-1]["carried"]["how"] == "codex queue"
    assert "woke" not in channel.asks()[-1]["carried"], "a successful queue command alone is not proof that a resume happened"


def test_the_daemon_probe_is_read_only_and_failures_mean_no_daemon(monkeypatch):
    seen = []

    def run(argv, **kwargs):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0 if len(seen) == 1 else 1, "", "")

    monkeypatch.setattr(wx.subprocess, "run", run)
    assert wx.codex_daemon_running() is True
    assert wx.codex_daemon_running() is False
    assert seen == [["codex", "app-server", "daemon", "version"]] * 2

    def broken(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 20)

    monkeypatch.setattr(wx.subprocess, "run", broken)
    assert wx.codex_daemon_running() is False


def test_the_original_queue_route_reports_an_operating_system_error(monkeypatch):
    def broken(argv, **kwargs):
        raise OSError("codex missing")

    monkeypatch.setattr(wx.subprocess, "run", broken)
    carried, said = wx.codex_queue("th-1", "回复")
    assert carried is False and said == "OSError: codex missing"


def test_a_hook_that_cannot_read_its_input_or_has_no_chat_troubles_nobody(rigged, monkeypatch):
    chat, _, channel = rigged
    assert run_hook(channel, ["done", "--listen", "0"], None, monkeypatch) == (0, "", "")
    (channel.state / "config.json").unlink()
    assert run_hook(channel, ["done", "--listen", "30"], host(30), monkeypatch) == (0, "", "")
    assert chat.calls == []


def claude_transcript(tmp_path, began_ago: float = 600, said: str = "登录修好了，测过。") -> str:
    import datetime as dt
    path = tmp_path / "transcript.jsonl"
    at = dt.datetime.fromtimestamp(wx.time.time() - began_ago, dt.timezone.utc).isoformat().replace("+00:00", "Z")

    def line(**one):
        return json.dumps(one, ensure_ascii=False)

    path.write_text("\n".join([
        line(type="user", timestamp="2026-12-07T10:00:00Z", message={"role": "user", "content": "早点的那句话"}),
        line(type="assistant", timestamp="2026-12-07T10:00:05Z", message={"role": "assistant", "content": [{"type": "text", "text": "早些的回答"}]}),
        line(type="user", timestamp=at, message={"role": "user", "content": [{"type": "text", "text": "把登录修好"}]}),
        line(type="assistant", timestamp=at, message={"role": "assistant", "content": [{"type": "thinking", "thinking": "…"}]}),
        line(type="user", timestamp=at, message={"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}),
        line(type="assistant", timestamp=at, isSidechain=True, message={"role": "assistant", "content": [{"type": "text", "text": "子 agent 的话"}]}),
        line(type="assistant", timestamp=at, message={"role": "assistant", "content": [{"type": "text", "text": said}]}),
        line(type="system", timestamp=at, message={}),
    ]) + "\n", encoding="utf-8")
    return str(path)


def test_of_a_claude_code_transcript_when_the_person_last_spoke_and_what_the_agent_last_said(rigged, tmp_path):
    began, said = wx.read_claude(claude_transcript(tmp_path))
    assert said == "登录修好了，测过。" and abs(began - (wx.time.time() - 600)) < 5
    assert wx.read_claude(str(tmp_path / "nowhere.jsonl")) == (None, "")


def test_what_claude_code_s_stop_hook_does_told_as_qodercn_s_is_from_the_transcript(rigged, monkeypatch, tmp_path):
    chat, clock, channel = rigged
    chat.after_listings(2, lambda: chat.person_says("再把测试补上"))
    code, out, err = run_hook(
        channel, ["claude", "--listen", "60", "--every", "10"],
        {"session_id": "s", "cwd": "/work/login", "hook_event_name": "Stop", "stop_hook_active": False,
         "transcript_path": claude_transcript(tmp_path)},
        monkeypatch,
    )
    assert code == 0 and err == ""
    told = notices(chat)[0]
    assert told.startswith("**【会话任务已完成】登录修好了，测过。**") and "这一轮用了 10 分钟" in told and "项目：login。" in told
    said = json.loads(out)
    assert said["decision"] == "block" and "再把测试补上" in said["reason"] and "wx-feishu last" in said["reason"]
    assert channel.asks()[-1]["answers"][0]["text"] == "再把测试补上"


def test_claude_code_s_stop_hook_leaves_a_quick_turn_a_framework_session_and_an_empty_transcript_alone(rigged, monkeypatch, tmp_path):
    chat, _, channel = rigged
    quick = {"session_id": "s", "cwd": "/work/login", "hook_event_name": "Stop", "transcript_path": claude_transcript(tmp_path, began_ago=20)}
    assert run_hook(channel, ["claude", "--listen", "0"], quick, monkeypatch) == (0, "", "")
    assert run_hook(channel, ["claude", "--listen", "0"], dict(quick, cwd=str(tmp_path / "loop")), monkeypatch, HUMANIZE_HOME="/x")[0] == 0
    empty = {"session_id": "s", "cwd": "/work/login", "hook_event_name": "Stop", "transcript_path": str(tmp_path / "none.jsonl")}
    assert run_hook(channel, ["claude", "--listen", "0"], empty, monkeypatch) == (0, "", "")
    assert run_hook(channel, ["claude", "--listen", "0"], {}, monkeypatch) == (0, "", "")
    other = {"session_id": "s", "cwd": "/work/login", "hook_event_name": "SubagentStop", "transcript_path": claude_transcript(tmp_path)}
    assert run_hook(channel, ["claude", "--listen", "0"], other, monkeypatch) == (0, "", "")
    assert notices(chat) == [] and chat.calls == []

"""SSE framing. Pure string work, so this is where the wire format is pinned.

The format is unforgiving in one specific way: a `data:` field is per line, and a
body with an unescaped newline loses everything after the first line -- silently,
because the frame is still well formed. That is the failure these tests exist for.
"""

from __future__ import annotations

import json

from app.api.sse import ANSWER, ERROR, KEEPALIVE, KEEPALIVE_SECONDS, PROGRESS, format_event


def test_a_frame_is_an_event_a_body_and_a_blank_line():
    frame = format_event(PROGRESS, {"kind": "tool_call", "seq": 1})

    assert frame.startswith("event: progress\n")
    assert frame.endswith("\n\n")
    body = frame.split("data: ", 1)[1].rstrip("\n")
    assert json.loads(body) == {"kind": "tool_call", "seq": 1}


def test_a_multi_line_answer_still_makes_one_data_field():
    """The framing claim, asserted rather than assumed. A model's answer has
    paragraphs in it; if `data:` were written per raw line, every paragraph after
    the first would vanish and the frame would still parse."""
    frame = format_event(ANSWER, {"text": "first\nsecond\r\nthird"})

    assert frame.count("data: ") == 1
    assert frame.count("\n\n") == 1  # the terminator, and nothing else
    payload = json.loads(frame.split("data: ", 1)[1].rstrip("\n"))
    assert payload["text"] == "first\nsecond\r\nthird"


def test_non_ascii_is_sent_as_itself():
    """The source stays ASCII; the wire is UTF-8. Escaping a model's own prose
    would triple the size of a Chinese answer for nothing. The two codepoints are
    U+4EF7 U+683C, "price". Written as escapes because the source is ASCII-only by
    gate, the same way `domain/zh_numerals.py` spells its vocabulary."""
    text = "\u4ef7\u683c"
    frame = format_event(ANSWER, {"text": text})

    assert text in frame
    assert "\\u4ef7" not in frame


def test_keepalive_is_a_comment_and_nothing_a_client_must_handle():
    assert KEEPALIVE.startswith(":")
    assert KEEPALIVE.endswith("\n\n")
    assert "event:" not in KEEPALIVE
    # An int, not a float. The no-float gate reads annotations too, and a
    # timeout is not money but the rule is cheaper kept whole.
    assert isinstance(KEEPALIVE_SECONDS, int)


def test_there_are_exactly_three_event_names():
    assert (PROGRESS, ANSWER, ERROR) == ("progress", "answer", "error")

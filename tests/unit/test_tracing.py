"""traceparent 的传递语义。

骨架验收要求「X-Trace-Id 可 grep 出跨 6 进程完整链路」，其充要条件是：
跨进程时 trace-id 不变、span-id 每跳都变。这里把它钉死。
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from app.tracing import TRACEPARENT_RE, child_of, new_traceparent, parse, trace_id_of


def test_new_traceparent_matches_w3c_format():
    assert TRACEPARENT_RE.match(new_traceparent())


def test_child_keeps_trace_id_and_changes_span():
    parent = new_traceparent()
    child = child_of(parent)
    p_trace, p_span, p_flags = parse(parent)
    c_trace, c_span, c_flags = parse(child)
    assert c_trace == p_trace, "跨进程必须沿用同一条 trace-id，否则链路 grep 不出来"
    assert c_span != p_span, "每跳必须换 span-id"
    assert c_flags == p_flags


def test_chain_of_six_hops_keeps_one_trace_id():
    """6 个进程 = 5 次传递。这是骨架验收里那条链路的最小化模型。"""
    first = new_traceparent()
    current = first
    for _ in range(5):
        current = child_of(current)
    assert trace_id_of(current) == trace_id_of(first)


@given(st.one_of(st.none(), st.just(""), st.text(max_size=60)))
def test_malformed_input_starts_a_fresh_trace(garbage):
    """上游给了坏值就当没给，不试图修补——修补会造出一条以假 id 为根的链路。"""
    result = child_of(garbage)
    assert TRACEPARENT_RE.match(result)
    if parse(garbage) is None:
        assert trace_id_of(result) != trace_id_of(garbage or "")


def test_parse_rejects_wrong_version_and_length():
    assert parse("01-" + "a" * 32 + "-" + "b" * 16 + "-01") is None
    assert parse("00-" + "a" * 31 + "-" + "b" * 16 + "-01") is None
    assert parse("00-" + "A" * 32 + "-" + "b" * 16 + "-01") is None, "必须小写 hex"


def test_trace_id_of_invalid_is_empty_string_not_none():
    # 「算不出来」用独立表示；这里返回空串是给日志字段用的，调用方不会拿它当真 id
    assert trace_id_of("garbage") == ""

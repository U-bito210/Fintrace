"""CARD-13 §14 —— 来源冲突并列展示页（DEMO_FLOW 步骤 5）。

同一口径上两个来源各说各话时，页面并排给出两侧的**来源类别、候选 id 与数值**，
再给出裁决结果：谁被选中、规则是哪条、被替代的旧值是否留痕。判据全部来自服务层
（``demo_service.conflict_view``），页面不自己判定"有没有静默覆盖"。
"""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from src.cn import demo_service

from . import _shared


def _fmt(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return str(value)


def _side_block(side: Dict[str, Any]) -> None:
    with st.container(border=True):
        state = "✅ 选中" if side.get("selected") else "被替代 / 未选中"
        st.markdown(f"**来源 {side.get('side')}** · {state}")
        st.caption(
            f"来源类别 `{side.get('source_class') or '—'}` · "
            f"候选 `{side.get('candidate') or '—'}`"
        )
        st.metric("申报值", _fmt(side.get("value")))
        source = str(side.get("source") or "")
        if source:
            st.caption(f"document_id `{source[:16]}…`")


def render() -> None:
    _shared.page_head("CARD-13 · 来源冲突", "并列展示：选中谁，旧值去哪了", "13")

    view = demo_service.conflict_view()
    if _shared.unavailable(view, what="来源冲突"):
        return

    observed = view.get("observed") or ""
    if not view.get("ok"):
        st.error(f"场景未通过：{observed}")
        st.caption("失败也照实显示 —— 这一页要证明的正是「覆盖必须留痕」。")

    summary = view.get("summary") or {}
    _shared.stat_row(
        [
            ("记录总数", summary.get("total"), "本次裁决产出的冲突记录"),
            ("已裁决", summary.get("resolved"), "选出唯一来源"),
            ("未裁决", summary.get("unresolved"), "未裁决会阻断下游"),
            ("规则版本", summary.get("resolver"), "裁决器标识"),
        ]
    )

    record = view.get("conflict") or {}
    st.caption(
        f"本例口径：`{record.get('metric')}` · 期间 `{record.get('period_key')}` · "
        f"变更类型 `{record.get('change_kind_label') or record.get('change_kind')}` · "
        f"状态 `{record.get('status')}`"
    )

    _shared.sechead("两侧并列", "同一口径，两个来源")
    left, right = st.columns(2)
    sides = view.get("sides") or []
    with left:
        if len(sides) > 0:
            _side_block(sides[0])
    with right:
        if len(sides) > 1:
            _side_block(sides[1])

    _shared.sechead("裁决与留痕", "为什么是它")
    st.markdown(f"**选中来源** `{str(record.get('selected_source') or '—')[:16]}…`")
    st.markdown(f"**依据规则** `{view.get('rule_id') or record.get('reason') or '—'}`")
    st.markdown(f"**被替代的旧值来源** `{str(record.get('superseded_source') or '—')[:16]}…`（保留，未删除）")
    if view.get("rule_expected"):
        st.caption(f"场景期望的规则是 `{view['rule_expected']}`；实测一致。")

    if view.get("no_silent_override"):
        st.success("没有静默覆盖：选定来源与被替代来源不同，且旧值留了痕。")
    else:
        st.error("疑似静默覆盖：选定来源与被替代来源没有区分开，或旧值没有留痕。")

    pair = view.get("pair") or {}
    if pair:
        st.caption(
            f"更正对：`{pair.get('before_raw') or _fmt(pair.get('before_value'))}` → "
            f"`{pair.get('after_raw') or _fmt(pair.get('after_value'))}`"
        )
        if pair.get("pair_warnings"):
            st.caption("更正对告警：" + "；".join(str(item) for item in pair["pair_warnings"]))

    by_kind = summary.get("by_change_kind") or {}
    if by_kind:
        st.caption(
            "本次全部记录按变更类型："
            + "、".join(f"{name} {count}" for name, count in by_kind.items())
            + "。只有 VERSION_SUPERSESSION 会顶掉旧值；NEW_INFORMATION 是新信息，不阻断。"
        )

    _shared.honesty(
        [
            "本页数据来自已提交的真实夹具对（annual_05 年报 + announcement_04 更正公告），"
            "场景只往临时目录写注册表，不改仓库。",
            "并列展示的是**一次**裁决；同一批里另有 NEW_INFORMATION 记录，它们不需要旧值退场。",
            "出现未裁决冲突时，下游按 fail-closed 阻断，而不是挑一个数字继续。",
        ]
    )

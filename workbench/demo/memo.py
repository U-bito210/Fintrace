"""CARD-10 §14 —— 投资备忘录 Demo 页（DEMO_FLOW 步骤 12，最终交付物）。

页面只渲染 ``demo_service.memo_view`` 的结果：十一节正文、句级 ``fact /
inference / opinion / structural`` 标注、证据附录，以及"从结论回到图谱"的入口。
**页面不写任何句子、不算任何数字** —— 备忘录的叙述由服务层的确定性叙述器产出。
"""

from __future__ import annotations

from typing import Any, Dict, List

import streamlit as st

from src.cn import demo_service

from . import _shared

_TIER_LABEL = {
    "fact": "事实",
    "inference": "推论",
    "opinion": "观点",
    None: "脚手架",
}


def _kind_of(sentence: Dict[str, Any]) -> str:
    if sentence.get("structural"):
        return "structural"
    return str(sentence.get("claim_type") or "unmarked")


def _sentence_block(sentence: Dict[str, Any]) -> None:
    kind = _kind_of(sentence)
    label = _TIER_LABEL.get(sentence.get("claim_type"), "脚手架" if kind == "structural" else "未标注")
    st.markdown(f"**{label}** · {sentence.get('sentence_span', '')}")
    details: List[str] = []
    if sentence.get("claim_id"):
        details.append(f"claim `{sentence['claim_id']}`")
    if sentence.get("calculation_id"):
        details.append(f"计算 `{sentence['calculation_id']}`")
    evidence = sentence.get("evidence_ids") or []
    if evidence:
        details.append(f"证据 {len(evidence)} 条")
    if sentence.get("assumption_note"):
        details.append(f"假设：{sentence['assumption_note']}")
    if details:
        st.caption(" · ".join(details))


def render() -> None:
    _shared.page_head("CARD-10 · 投资备忘录", "十一节备忘录：句级三态与证据附录", "10")

    key = _shared.case_picker(key="memo_case", default=demo_service.DEFAULT_FILING_KEY, label="演示语料")
    view = demo_service.memo_view(key)
    if _shared.unavailable(view, what="投资备忘录"):
        return

    _shared.case_brief(view)
    sections = view.get("sections") or []
    coverage = view.get("coverage") or {}
    _shared.stat_row(
        [
            ("段落", coverage.get("sections"), "CARD-10 固定 11 节"),
            ("可写段落", coverage.get("writable"), "有输入且已生成句子"),
            ("数据等级", view.get("data_grade"), "sourced / mixed / illustrative"),
            ("证据", len(view.get("evidence_ids") or []), "句级绑定的证据 id 去重"),
        ]
    )
    unavailable_sections = coverage.get("data_unavailable") or []
    if unavailable_sections:
        st.info(
            "这些段落因为缺输入没有生成句子：" + "、".join(f"`{item}`" for item in unavailable_sections)
            + "。系统不补句子，也不用模板话术填空。"
        )
        for note in coverage.get("notes") or []:
            st.caption(note)

    _shared.sechead("逐节阅读", "句级三态")
    for section in sections:
        status = section.get("data_status")
        sentences = section.get("sentences") or []
        with st.expander(
            f"{section.get('title')} · {status} · {len(sentences)} 句",
            expanded=bool(status == "ok" and sentences),
        ):
            for sentence in sentences:
                _sentence_block(sentence)
            if section.get("warnings"):
                st.caption("告警：" + "；".join(section["warnings"]))
            evidence = section.get("evidence_ids") or []
            if evidence:
                st.caption("本节证据：" + "、".join(f"`{item}`" for item in evidence))

    _shared.sechead("从结论回到图谱", "CARD-10 §14")
    claim_ids = sorted(
        {
            str(sentence["claim_id"])
            for section in sections
            for sentence in section.get("sentences") or []
            if sentence.get("claim_id")
        }
    )
    if not claim_ids:
        st.caption("这份语料没有带 claim 的句子，无法回溯。")
    else:
        chosen = st.selectbox("选一条结论", claim_ids, key="memo_claim")
        graph = demo_service.graph_view(key)
        rows = graph.get("claim_rows") or []
        row = next((item for item in rows if item.get("claim_id") == chosen), None)
        if row is None:
            st.warning(f"图谱里没有 {chosen} —— 说明这条句子引用的 claim 不在当前图里，不猜。")
        else:
            st.caption(
                f"类型 `{row.get('claim_type')}` · 校验 `{row.get('validation_status')}` · "
                f"指标 `{row.get('metric') or '—'}` · 期间 `{row.get('period_key') or '—'}`"
            )
            nodes = [item for item in (graph.get("nodes") or []) if chosen in str(item.get("id"))]
            edges = [
                item for item in (graph.get("edges") or [])
                if chosen in str(item.get("source")) or chosen in str(item.get("target"))
            ]
            st.caption(f"相关节点 {len(nodes)} 个 · 相关依赖边 {len(edges)} 条")
            if edges:
                _shared.counts_table(
                    [{"来源": e.get("source"), "关系": e.get("kind"), "角色": e.get("role"), "目标": e.get("target")} for e in edges[:12]],
                    ("来源", "关系", "角色", "目标"),
                )

    _shared.honesty(
        [
            "叙述由 `template_narrator` 确定性产出（零 LLM），同样的输入每次得到同一份备忘录。",
            "空段落不是遗漏：缺输入的段落标 `data_unavailable`，系统不补句子。",
            "句级三态只允许 fact / inference / opinion 断言；`structural` 是脚手架，不做断言。",
            "这是研究辅助材料，不构成投资建议。",
        ]
    )

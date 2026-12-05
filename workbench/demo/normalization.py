"""CARD-02 §12 —— 财务规范化 Demo 页（DEMO_FLOW 步骤 2）。

页面只渲染 ``demo_service.normalization_view``：原始披露值 → 规范值（单位换算到元、
期间键、合并/母公司口径、版本），以及那张最容易出错的**投影表**。页面不换算、不推断口径。
"""

from __future__ import annotations

from typing import Any, Dict, List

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


def _fact_rows(payload: Dict[str, Any], limit: int = 60) -> List[Dict[str, Any]]:
    rows = []
    for item in (payload.get("facts") or [])[:limit]:
        rows.append(
            {
                "指标": item.get("metric"),
                "原始值": item.get("raw_value") or "—",
                "原单位": item.get("source_unit") or "—",
                "规范值（元）": _fmt(item.get("value")),
                "期间": item.get("period_key"),
                "口径": item.get("scope") or "—",
                "版本": item.get("version") or "—",
                "页": item.get("page"),
            }
        )
    return rows


def _projection_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {
            "规范词表键": item.get("canonical"),
            "语句模型键": item.get("statement_key"),
            "语义": item.get("semantics"),
        }
        for item in payload.get("projection") or []
    ]


def _statement_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [
        {
            "类型": item.get("statement_type"),
            "期间": item.get("fiscal_period"),
            "口径": item.get("period_basis"),
            "披露时点": item.get("available_at"),
            "字段数": len(item.get("values") or {}),
        }
        for item in payload.get("statements") or []
    ]


def render() -> None:
    _shared.page_head("CARD-02 · 财务规范化", "原始披露 → 规范值：口径、期间、单位", "02")

    key = _shared.case_picker(key="normalization_case", default=demo_service.DEFAULT_FILING_KEY, label="演示语料")
    view = demo_service.normalization_view(key)
    if _shared.unavailable(view, what="财务规范化"):
        return

    _shared.case_brief(view)
    _shared.stat_row(
        [
            ("规范事实", view.get("fact_count"), "逐条带原始值与页码"),
            ("语句行", view.get("statement_count"), "投影到 FinancialStatement"),
            ("告警", len(view.get("warnings") or []), "判不准就报，不猜"),
            ("口径信号", view.get("scope_signal_count"), "CARD-04 的重述/口径检测"),
        ]
    )

    _shared.sechead("原始披露 → 规范值", "每个数字都能倒推回原文")
    _shared.counts_table(
        _fact_rows(view),
        ("指标", "原始值", "原单位", "规范值（元）", "期间", "口径", "版本", "页"),
    )
    st.caption("规范值一律换算到「元」；原始值与单位保留在旁边，换算可逆。")

    _shared.sechead("投影表", "名字一样不等于同一口径")
    _shared.counts_table(_projection_rows(view), ("规范词表键", "语句模型键", "语义"))
    st.caption(
        "语句模型里的 `net_profit` / `equity` 是**归母**口径；规范化词表里的 `net_profit` "
        "是**含少数股东**。两边只通过这张表单向映射，绝不反向。"
    )

    _shared.sechead("投影后的语句行", "同一份文档的另一条路")
    _shared.counts_table(_statement_rows(view), ("类型", "期间", "口径", "披露时点", "字段数"))

    warnings = view.get("warnings") or []
    if warnings:
        with st.expander(f"规范化告警（{len(warnings)} 条）", expanded=False):
            for item in warnings:
                st.markdown(f"- {item}")
    else:
        st.caption("本次没有规范化告警。")

    _shared.honesty(
        [
            "口径（合并/母公司）与版本（原始/重述/更正）来自文档声明；判不准时留空并报警，不猜。",
            "单位只在同一币种内换算；跨币种不做汇率折算，原币种原样保留。",
            "这张表只覆盖被成功抽取的披露值；抽取不到的数字不在表里，也不会被补上。",
        ]
    )

"""工作台的数据层：只读服务调用 + Streamlit 缓存。

从 ``workbench.py`` 原样抽出（逐字未改）。这一层只做两件事：调 ``workbench_service``
的只读函数、用 ``st.cache_data`` 缓存结果。**不含任何页面逻辑**，也不改后端状态。

缓存键就是函数参数，刷新按钮通过 ``st.cache_data.clear()`` 失效 —— 抽出来之后这个
约定不变，只是代码换了位置。
"""

from __future__ import annotations

import streamlit as st

from src.cn import workbench_service as service


@st.cache_data(ttl=300, max_entries=32, show_spinner=False)
def load_research(snapshot_id: str) -> tuple[dict, dict]:
    """Load only versioned local data; the UI remains a presentation layer."""
    snapshot = service.load_snapshot(snapshot_id)
    summary = service.research_summary(snapshot_id)
    return snapshot, summary


@st.cache_data(ttl=10, max_entries=1, show_spinner=False)
def cached_research_catalog() -> list[dict]:
    """Avoid reopening every snapshot file on ordinary UI interactions.

    The explicit refresh control clears this cache, so newly acquired local
    snapshots remain immediately discoverable when the user asks for them.
    """
    return service.list_research()


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_market(snapshot_id: str, adjustment: str = "RAW") -> dict:
    return service.research_market(snapshot_id, adjustment)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_financials(snapshot_id: str) -> dict:
    return service.research_financials(snapshot_id)


@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def cached_research_financial_trends(snapshot_id: str, period_basis: str) -> dict:
    return service.research_financial_trends(snapshot_id, period_basis)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_evidence(snapshot_id: str) -> dict:
    return service.research_evidence(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_validation(snapshot_id: str) -> dict:
    return service.research_validation(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_readiness(snapshot_id: str) -> dict:
    return service.research_readiness(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_valuation(snapshot_id: str) -> dict:
    return service.research_valuation(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_overview_insights(snapshot_id: str) -> dict:
    return service.research_overview_insights(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_display_guardrails(snapshot_id: str) -> dict:
    return service.research_display_guardrails(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_trace(snapshot_id: str) -> dict:
    return service.research_trace(snapshot_id)



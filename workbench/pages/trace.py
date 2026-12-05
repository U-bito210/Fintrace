"""Agent 执行轨迹页（从 workbench.py 迁出，函数体逐字未改）。

依赖：``workbench.ui``（页头与步骤片段）、``workbench.data``（缓存的研究轨迹）、
``agent_service`` 与 streamlit。不反向 import 入口脚本。
"""

from __future__ import annotations

from html import escape

import streamlit as st

from src.cn import agent_service

from workbench.data import _trace_view, cached_research_trace
from workbench.ui import _trace_steps_html, page_head



def trace(snapshot: dict) -> None:
    """Render only persisted task events; legacy snapshots remain explicitly empty."""
    view = _trace_view(snapshot["snapshot_id"])
    page_head(
        "Agent 执行轨迹 · 只回放已记录事件",
        "AI 分析过程",
        f"TRACE · {len(view['steps'])} 步" if view["available"] else "TRACE · 无已记录事件",
    )
    if not view["available"]:
        st.info("该快照没有已持久化的执行轨迹；不会补造成功步骤。")
        return
    st.caption(view["caption"])
    st.markdown(_trace_steps_html(view["steps"]), unsafe_allow_html=True)
    if view["tool_trace"]:
        with st.expander("工具调用明细", expanded=False):
            st.dataframe(view["tool_trace"], width="stretch", hide_index=True)

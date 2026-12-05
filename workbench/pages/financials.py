"""财务表现页（从 workbench.py 迁出，函数体逐字未改）。"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from workbench.data import (
    cached_research_display_guardrails,
    cached_research_evidence,
    cached_research_financial_trends,
)
from workbench.present import _display_date
from workbench.styles import APPLE_TOKENS
from workbench.ui import page_head


def financials(snapshot: dict) -> None:
    guardrails = cached_research_display_guardrails(snapshot["snapshot_id"])
    page_head("财务表现 · 已披露财报读数", "财务表现", "已披露口径 · 服务层计算")
    period_basis = st.segmented_control("期间口径", ["FY", "Q1", "H1", "9M", "TTM"], default="FY")
    metric = st.segmented_control("展示指标", ["收入", "归母净利润", "净利率"], default="收入")
    field = {"收入": "revenue", "归母净利润": "net_profit", "净利率": "net_margin"}[metric]
    financial_result = cached_research_financial_trends(snapshot["snapshot_id"], period_basis)
    frame = pd.DataFrame(financial_result["points"])
    issues = financial_result.get("issues", [])
    future_count = sum(issue.get("code") == "future_disclosure" for issue in issues)
    missing_count = sum(issue.get("code") == "missing_value" for issue in issues)
    financial_summary = st.columns(4)
    financial_summary[0].metric("可用期间", f"{len(frame)} 个")
    financial_summary[1].metric("研究截止日", financial_result["research_as_of"][:10])
    financial_summary[2].metric("未来披露排除", f"{future_count} 条")
    financial_summary[3].metric("缺失字段", f"{missing_count} 项")
    st.caption(
        f"当前期间口径：{period_basis} · Provider：{financial_result['provider']} · "
        "图表只使用 available_as_of 为真的数据。"
    )
    if frame.empty:
        st.info(f"当前快照没有可用的 {period_basis} 财务数据；未进行补零或跨期间推断。")
        if guardrails["missing_data"]["visible"]:
            _render_missing_financial_notice(guardrails)
        if guardrails["future_data"]["visible"]:
            st.error(f"存在 {guardrails['future_data']['count']} 份晚于研究截止日披露的数据；已排除。")
        if guardrails["validation_block"]["visible"]:
            st.error("校验已阻断：不展示确定性结论。")
        return
    frame["value"] = frame[field]
    if field != "net_margin":
        frame["value"] = frame["value"].apply(lambda value: value / 1e8 if pd.notna(value) else None)
    frame["evidence_id"] = frame["evidence_ids"].apply(lambda ids: ids.get(field))
    chart_data = frame.dropna(subset=["value"])
    title = f"{period_basis} · {metric}"
    y_title = "%" if field == "net_margin" else f"亿元 {financial_result['currency']}"
    if chart_data.empty:
        st.info(f"当前快照的 {period_basis} {metric}未覆盖；未进行补零。")
    else:
        chart_data = chart_data.copy()
        fig = px.bar(
            chart_data, x="fiscal_period", y="value", text_auto=".1f",
            custom_data=["evidence_id", "published_at", "provider", "period_basis"],
            color_discrete_sequence=[APPLE_TOKENS["primary"]],
        )
        fig.update_traces(hovertemplate="报告期: %{x}<br>数值: %{y}<br>Evidence ID: %{customdata[0]}<br>披露时间: %{customdata[1]}<br>来源: %{customdata[2]}<br>期间口径: %{customdata[3]}<extra></extra>")
        fig.update_layout(title=title, height=380, paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"], margin=dict(l=15,r=15,t=45,b=15), yaxis_title=y_title, xaxis_title="报告期")
        event = st.plotly_chart(fig, width="stretch", on_select="rerun", selection_mode="points", key=f"financial_chart_{snapshot['snapshot_id']}_{period_basis}_{metric}")
        if event.selection.points:
            selected_id = event.selection.points[0].get("customdata", [None])[0]
            if selected_id:
                st.session_state["selected_evidence_id"] = selected_id
    table = frame[["fiscal_period", "published_at", "revenue", "net_profit", "net_margin", "evidence_id"]].copy()
    table["published_at"] = table["published_at"].apply(_display_date)
    table["revenue"] = table["revenue"].apply(lambda value: value / 1e8 if pd.notna(value) else None)
    table["net_profit"] = table["net_profit"].apply(lambda value: value / 1e8 if pd.notna(value) else None)
    table = table.sort_values("fiscal_period", ascending=False)
    table_event = st.dataframe(
        table, width="stretch", hide_index=True, on_select="rerun", selection_mode="single-row",
        key=f"financial_table_{snapshot['snapshot_id']}_{period_basis}_{metric}",
        column_config={
            "fiscal_period": "报告期", "published_at": "披露时间",
            "revenue": st.column_config.NumberColumn("营业收入（亿元）", format="%.2f"),
            "net_profit": st.column_config.NumberColumn("归母净利润（亿元）", format="%.2f"),
            "net_margin": st.column_config.NumberColumn("净利率", format="%.2f%%"),
            "evidence_id": "当前指标 Evidence ID",
        },
    )
    if table_event.selection.rows:
        selected_id = table.iloc[table_event.selection.rows[0]]["evidence_id"]
        if selected_id:
            st.session_state["selected_evidence_id"] = selected_id
    selected_id = st.session_state.get("selected_evidence_id")
    if selected_id and selected_id in set(table["evidence_id"].dropna()):
        selected = next(item for item in cached_research_evidence(snapshot["snapshot_id"])["records"] if item["evidence_id"] == selected_id)
        with st.container(border=True):
            st.markdown(f"#### 证据详情 · `{selected_id}`")
            st.write({"报告期": selected.get("period"), "披露时间": selected.get("published_at"), "来源": selected["provider"], "字段路径": selected.get("field_path")})
    if guardrails["missing_data"]["visible"]:
        _render_missing_financial_notice(guardrails)
    if guardrails["future_data"]["visible"]:
        st.error(f"存在 {guardrails['future_data']['count']} 份晚于研究截止日披露的数据；已从图表和证据详情中排除。")
    if guardrails["validation_block"]["visible"]:
            st.error("校验已阻断：不展示确定性结论，请在证据与校验页修复关键输入或依赖。")


def _render_missing_financial_notice(guardrails: dict) -> None:
    """Explain whether missing fields affect core research or optional metrics."""
    breakdown = guardrails.get("missing_data_breakdown", {})
    required_count = int(breakdown.get("required_count", 0))
    optional_count = int(breakdown.get("optional_count", 0))
    optional_metrics = ", ".join(breakdown.get("optional_metrics", [])) or "可选指标"
    total = guardrails["missing_data"]["count"]
    if required_count:
        metrics = ", ".join(breakdown.get("required_metrics", [])) or "核心财务指标"
        st.error(
            f"存在 {required_count} 个核心字段缺失（{metrics}），另有 {optional_count} 个可选字段缺失；"
            "相关页面显示为暂无数据，未进行补值。"
        )
    elif optional_count:
        st.info(
            f"发现 {total} 个缺失值，均属于可选字段（{optional_metrics}）。"
            "核心收入、归母净利润和估值输入仍有覆盖；页面不会用 0 或模型值补齐。"
        )
    else:
        st.warning(f"存在 {total} 个缺失财务字段；界面显示为暂无数据，未进行补值。")

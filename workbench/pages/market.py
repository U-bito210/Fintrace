"""市场与行情页（从 workbench.py 迁出，函数体逐字未改）。"""

from __future__ import annotations

from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from workbench.data import cached_research_market
from workbench.styles import APPLE_TOKENS
from workbench.ui import page_head


def market(snapshot: dict) -> None:
    market_result = cached_research_market(snapshot["snapshot_id"])
    page_head("市场与行情 · 固定快照价格与成交", "市场与行情", "快照内 bars[] · 非实时")
    coverage = market_result["adjustment_coverage"]
    mode = st.segmented_control("复权口径", ["RAW", "QFQ", "HFQ"], default="RAW")
    if not coverage.get(mode, False):
        st.info(f"当前固定快照未覆盖 {mode} 口径；未以任何方式补值。")
        mode = "RAW"
    market_result = cached_research_market(snapshot["snapshot_id"], mode)
    bars = pd.DataFrame(market_result["bars"]).sort_values("trade_date")
    st.caption(" · ".join(f"{basis}：{'已覆盖' if covered else '未覆盖'}" for basis, covered in coverage.items()))
    if bars.empty:
        st.warning(
            f"当前快照在研究截止日 {market_result['research_as_of'][:10]} 前没有可用的 {mode} 行情数据；"
            "页面不会补零或用其他口径替代。"
        )
        return
    latest = bars.iloc[-1]
    market_summary = st.columns(4)
    market_summary[0].metric("最近收盘价", f"¥ {latest.close:,.2f}")
    market_summary[1].metric("最近交易日", str(latest.trade_date))
    market_summary[2].metric("行情记录", f"{len(bars)} 条")
    market_summary[3].metric("研究截止日", market_result["research_as_of"][:10])
    st.caption(
        f"当前展示口径：{mode} · 单位：{market_result['unit']} · 成交量：{market_result['volume_unit']} · "
        f"Provider：{market_result['provider']}"
    )
    st.markdown(
        '<div class="sechead"><h4>当日盘口</h4>'
        f'<span class="tag">最新交易日读数 · 单位 {market_result["unit"]}</span></div>',
        unsafe_allow_html=True,
    )
    quote_cells = [
        ("开盘", f"{latest.open:,.2f}", "", ""),
        ("最高", f"{latest.high:,.2f}", "", ""),
        ("最低", f"{latest.low:,.2f}", "", ""),
        ("收盘", f"{latest.close:,.2f}", "", escape(str(latest.evidence_id))),
        ("成交量", f"{latest.volume:,.0f}", market_result["volume_unit"], ""),
        ("交易日", escape(str(latest.trade_date)), "", ""),
    ]
    st.markdown(
        '<div class="quotegrid">'
        + "".join(
            f'<div class="qcell"><div class="k"><span>{label}</span>'
            + (f'<span class="ev">{ev}</span>' if ev else "")
            + f'</div><div class="v">{value}'
            + (f"<small>{unit}</small>" if unit else "")
            + "</div></div>"
            for label, value, unit, ev in quote_cells
        )
        + "</div>",
        unsafe_allow_html=True,
    )
    hover = [
        f"日期: {row.trade_date}<br>开盘: {row.open:.2f}<br>最高: {row.high:.2f}"
        f"<br>最低: {row.low:.2f}<br>收盘: {row.close:.2f}"
        f"<br>Evidence ID: {row.evidence_id}<br>价格口径: {row.price_basis}<br>来源: {row.provider}"
        for row in bars.itertuples()
    ]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.04, row_heights=[0.72, 0.28])
    fig.add_trace(go.Candlestick(
        x=bars.trade_date, open=bars.open, high=bars.high, low=bars.low, close=bars.close,
        customdata=bars[["evidence_id", "price_basis", "provider"]],
        hovertext=hover, hoverinfo="text",
        increasing_line_color=APPLE_TOKENS["quote_up"], decreasing_line_color=APPLE_TOKENS["quote_down"], name="RAW",
    ), row=1, col=1)
    fig.add_trace(go.Bar(x=bars.trade_date, y=bars.volume, marker_color=APPLE_TOKENS["surface_chip_translucent"], name="成交量（手）", hovertemplate="日期: %{x}<br>成交量: %{y:,.0f} 手<extra></extra>"), row=2, col=1)
    fig.add_vline(x=snapshot["research_as_of"][:10], line_dash="dot", line_color=APPLE_TOKENS["ink_muted_48"], annotation_text="研究时点", row=1, col=1)
    fig.update_layout(height=560, title=f"日线与成交量 / {mode}", xaxis_rangeslider_visible=False, paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"], margin=dict(l=15,r=15,t=45,b=15), showlegend=False)
    fig.update_yaxes(title_text="CNY / 股", row=1, col=1)
    fig.update_yaxes(title_text="手", row=2, col=1)
    event = st.plotly_chart(fig, width="stretch", on_select="rerun", selection_mode="points", key=f"market_chart_{snapshot['snapshot_id']}")
    if event.selection.points:
        point = event.selection.points[0]
        selected_id = point.get("customdata", [None])[0]
        if selected_id:
            st.session_state["selected_evidence_id"] = selected_id
    st.dataframe(bars.tail(12).sort_values("trade_date", ascending=False)[["trade_date","open","high","low","close","volume"]], width="stretch", hide_index=True, column_config={"trade_date":"交易日","close":st.column_config.NumberColumn("收盘价", format="¥ %.2f"), "volume":"成交量（手）"})
    st.caption(f"悬浮数据与表格均来自快照 bars[]；最近收盘价证据：{latest.evidence_id}。点击数据点后，Evidence ID 会在跨页面会话中保留。")

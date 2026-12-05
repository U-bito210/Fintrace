"""相对估值页（从 workbench.py 迁出，函数体逐字未改）。

与 CARD-08 的 Demo 页（workbench/demo/valuation.py）不是同一页：这里是工作台主线的
估值视图，读缓存的研究估值与目录，负责选快照与展示区间。
"""

from __future__ import annotations

from html import escape

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from src.cn import workbench_service as service

from workbench.data import (
    cached_research_catalog,
    cached_research_valuation,
    load_research,
)
from workbench.present import snapshot_choice_label
from workbench.styles import APPLE_TOKENS
from workbench.ui import open_evidence, page_head


def valuation_safe(snapshot: dict, metadata: dict) -> None:
    """展示服务层生成的同行估值，前端不派生任何倍数。"""
    page_head("同行估值 · 兼容本地快照", "同行估值", "仅兼容本地快照 · RAW 价格")
    peer_sync_notice = st.session_state.pop("peer_sync_notice", None)
    if peer_sync_notice:
        if peer_sync_notice["status"] == "completed":
            st.success(
                f"已同步 {peer_sync_notice['synchronized_count']} 个同业数据版本；"
                "已生成统一研究截止日的数据版本，同行估值仍会按财务期间和数据依据进行筛选。"
            )
        elif peer_sync_notice["status"] == "partial":
            st.warning(
                f"已同步 {peer_sync_notice['synchronized_count']} 个版本，"
                f"另有 {peer_sync_notice['failed_count']} 个未能更新，已从本次同行比较中排除。"
            )
        else:
            st.error("同行数据同步未启动；请确认当前股票和同行均有可用的真实数据版本。")
    peer = cached_research_valuation(snapshot["snapshot_id"])
    if peer.get("method_boundary") == "financial_institution_pe_pb_only":
        st.warning("金融机构不适用通用企业估值框架；当前仅展示 PE/PB，隐藏 PS、EV/EBITDA 和通用企业 DCF。")
        preview = service.peer_sync_preview(snapshot["snapshot_id"])
        if preview.get("available"):
            st.info(
                f"发现 {preview['candidate_count']} 个可同步的本地同行版本。"
                "同步后会在同一研究截止日重新尝试同行比较；财务期间不一致的数据仍会被排除。"
            )
            if preview.get("truncated_count"):
                st.caption(
                    f"为控制联网调用，本次最多同步 {service.PEER_SYNC_MAX_SYMBOLS} 个标的；"
                    f"其余 {preview['truncated_count']} 个同行不会参与本次刷新。"
                )
            if st.button(
                "同步更新同行数据",
                key=f"peer_sync_{snapshot['snapshot_id']}",
                icon=":material/sync:",
                type="primary",
            ):
                with st.spinner("正在同步同行收盘价并创建统一版本…"):
                    outcome = service.refresh_peer_group(snapshot["snapshot_id"])
                st.session_state["peer_sync_notice"] = outcome
                if outcome.get("status") in {"completed", "partial"}:
                    service.load_snapshot.cache_clear()
                    cached_research_catalog.clear()
                    load_research.clear()
                    st.cache_data.clear()
                    refreshed_catalog = service.list_research()
                    labels = {item["id"]: snapshot_choice_label(item) for item in refreshed_catalog}
                    target_snapshot_id = outcome.get("snapshot_id")
                    if target_snapshot_id in labels:
                        st.session_state["snapshot_picker"] = labels[target_snapshot_id]
                st.rerun()
        elif preview.get("reason") == "no_provider_backed_peers":
            st.caption("当前没有可同步的真实数据同行快照；请先建立同行的本地数据版本。")
        st.caption("因此不判断估值高低，也不生成替代数字。")
        return
    metric = st.segmented_control("估值指标", list(peer["multiples"]), default=next(iter(peer["multiples"])))
    multiple = peer["multiples"][metric]
    interval = peer["valuation_ranges"][metric]
    target = peer["target_multiples"].get(metric)
    confidence_label = {"high": "高", "medium": "中", "low": "低", "unavailable": "不可用"}.get(multiple.get("confidence"), "未测量")
    with st.container(horizontal=True):
        st.metric("目标公司", f"{target:.2f}×" if target is not None else "未覆盖", border=True)
        st.metric("同行中位数", f"{interval['median']:.2f}×" if interval["median"] is not None else "未覆盖", border=True)
        st.metric("同行区间 P25–P75", f"{interval['p25']:.2f}–{interval['p75']:.2f}×" if interval["p25"] is not None and interval["p75"] is not None else "未覆盖", border=True)
        st.metric("样本置信度", confidence_label, border=True)
    included_count = len(multiple.get("included_symbols", []))
    excluded = multiple.get("excluded", {}) or {}
    candidate_count = len(peer.get("distributions", {}).get(metric, []))
    if excluded:
        excluded_reasons = ", ".join(f"{symbol}: {reason}" for symbol, reason in excluded.items())
        st.info(f"{metric} 候选同行 {candidate_count} 家，实际纳入 {included_count} 家；排除 {len(excluded)} 家（{excluded_reasons}）。")
    else:
        st.caption(f"{metric} 候选同行 {candidate_count} 家，实际纳入 {included_count} 家。")
    if peer["conclusion_allowed"]:
        st.caption(
            f"隐含价格区间：¥{interval['implied_price_low']:.2f}–¥{interval['implied_price_high']:.2f}；"
            f"中位数对应 ¥{interval['implied_price_median']:.2f}。仅为确定性同行倍数换算，不构成投资建议。"
            if interval["implied_price_low"] is not None and interval["implied_price_high"] is not None
            else "当前输入不足，未生成隐含价格区间。"
        )
    else:
        st.error("Validator 已阻断：隐含价格和确定性估值区间已隐藏。")
    formula = peer["formulas"][metric]
    st.markdown(
        '<div class="sechead"><h4>估值公式</h4>'
        '<span class="tag">服务层确定性换算 · RAW 价格</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="formula"><span class="cap">估值公式 · 服务层确定性计算</span>'
        f"目标倍数 = {escape(str(formula['target_multiple']))}<br>"
        f"隐含价格 = {escape(str(formula['implied_price']))}</div>",
        unsafe_allow_html=True,
    )
    distribution = pd.DataFrame(peer["distributions"][metric])
    chart_rows = distribution.dropna(subset=["value"])
    if not chart_rows.empty:
        colors = chart_rows["included"].map({True: APPLE_TOKENS["primary"], False: APPLE_TOKENS["warning_fg"]})
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=chart_rows["value"], y=chart_rows["name"], mode="markers", marker=dict(size=12, color=colors),
            customdata=chart_rows[["symbol", "included", "exclusion_reason", "snapshot_id", "research_as_of"]],
            hovertemplate="公司: %{y} (%{customdata[0]})<br>倍数: %{x:.2f}<br>纳入: %{customdata[1]}<br>原因: %{customdata[2]}<br>Snapshot: %{customdata[3]}<br>研究时点: %{customdata[4]}<extra></extra>",
            name="同行",
        ))
        if target is not None:
            fig.add_vline(x=target, line_color=APPLE_TOKENS["chart_line"], line_width=2, annotation_text="目标公司")
        if interval["p25"] is not None and interval["p75"] is not None:
            fig.add_vrect(x0=interval["p25"], x1=interval["p75"], fillcolor=APPLE_TOKENS["primary_wash"], line_width=0, annotation_text="P25–P75")
        fig.update_layout(height=max(330, 52 * len(chart_rows)), xaxis_title=f"{metric}（倍）", yaxis_title=None, margin=dict(l=15, r=15, t=30, b=15), paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"], showlegend=False)
        st.plotly_chart(fig, width="stretch", key=f"peer_distribution_{snapshot['snapshot_id']}_{metric}")
    st.markdown(
        '<div class="sechead"><h4>同行纳入与剔除</h4>'
        '<span class="tag">PEER SET · 逐家说明</span></div>',
        unsafe_allow_html=True,
    )
    reason_labels = {
        "same_industry_same_period": "同一行业且期间兼容", "industry_mismatch": "行业不一致",
        "period_basis_mismatch": "期间口径不一致", "missing_evidence_ids": "证据缺失",
        "invalid_price_or_shares": "价格或股本无效", "iqr_outlier": "IQR 异常值",
    }
    decisions = []
    metric_rows = {row["symbol"]: row for row in peer["distributions"][metric]}
    for decision in peer["decisions"]:
        row = metric_rows.get(decision["symbol"])
        reason = row.get("exclusion_reason") if row and row.get("exclusion_reason") else decision["reason"]
        decisions.append({"代码": decision["symbol"], "公司": peer["peer_names"].get(decision["symbol"], decision["symbol"]), "纳入": bool(row and row["included"]), "原因": reason_labels.get(reason, reason)})
    for symbol in peer["date_excluded_symbols"]:
        decisions.append({"代码": symbol, "公司": symbol, "纳入": False, "原因": "快照日期差超过 7 天"})
    decision_cells = "".join(
        f'<tr><td>{escape(str(d["公司"]))}</td><td class="mono">{escape(str(d["代码"]))}</td>'
        f'<td class="{"st ok" if d["纳入"] else "st drop"}">{"● 纳入" if d["纳入"] else "○ 剔除"}</td>'
        f'<td>{escape(str(d["原因"]))}</td></tr>'
        for d in decisions
    )
    st.markdown(
        '<table class="tbl"><thead><tr>'
        "<th>公司</th><th>代码</th><th>状态</th><th>原因</th>"
        f'</tr></thead><tbody>{decision_cells}</tbody></table>',
        unsafe_allow_html=True,
    )
    with st.expander("查看证据输入", expanded=False):
        st.write({"目标公司 Evidence IDs": formula["target_input_evidence_ids"], "同行 Evidence IDs": formula["peer_input_evidence_ids"]})
        with st.container(horizontal=True):
            for item_id in formula["target_input_evidence_ids"]:
                st.button("查看证据", key=f"valuation_evidence_{metric}_{item_id}", on_click=open_evidence, args=(item_id,), icon=":material/account_tree:")
    names = "、".join(peer["peer_names"].values())
    low_confidence = "peer_count_below_4_low_confidence" in peer["validation"].get("warnings", [])
    confidence = "样本少于 4 家，仅作低置信度参考。" if low_confidence else "样本数达到基础比较门槛。"
    st.caption(f"同行（{peer['peer_count']} 家）：{names}。{confidence} 价格口径 {peer['price_basis']}，期间口径 {peer['period_basis']}；仅纳入同一行业和相近快照日期，不构成投资建议。")

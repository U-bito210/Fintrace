"""研究总览页（从 workbench.py 迁出，函数体逐字未改）。

这是工作台的主页，读的层最多：数据层（缓存视图）、呈现层（文案与格式化）、
外框层（页头与账本片段）与图渲染（plotly）。依赖全部显式 import，
不反向 import 入口脚本。
"""

from __future__ import annotations

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from src.cn import workbench_service as service

from workbench.data import (
    _report_candidates,
    _trace_view,
    cached_research_evidence,
    cached_research_financials,
    cached_research_market,
    cached_research_overview_insights,
    cached_research_readiness,
    cached_research_validation,
    cached_research_valuation,
)
from workbench.present import (
    _annual_income,
    _display_datetime,
    _peer_unavailable_message,
    cn_money,
    research_quality_copy,
    validation_check_copy,
)
from workbench.styles import APPLE_TOKENS
from workbench.ui import (
    EVIDENCE_STATUS_LABELS,
    OVERVIEW_LEDGER_ROWS,
    OVERVIEW_TRACE_STEPS,
    _ledger_table_html,
    _select_page,
    _trace_steps_html,
    open_evidence,
    page_head,
    research_route,
    security_status,
)


def overview(snapshot: dict, metadata: dict) -> None:
    data, metrics = snapshot["data"], metadata["key_metrics"]
    bars = pd.DataFrame(cached_research_market(snapshot["snapshot_id"])["bars"]).sort_values("trade_date")
    financial_result = cached_research_financials(snapshot["snapshot_id"])
    statements = pd.DataFrame(financial_result["statements"])
    statements = statements[statements["available_as_of"]].copy()
    fy = _annual_income(statements).tail(5)
    validation = cached_research_validation(snapshot["snapshot_id"])
    validation_class = {"pass": "verified", "warning": "warning", "blocked": "blocked"}[validation["status"]]
    security_status(snapshot["snapshot_id"])
    # Freshness remains determined from the snapshot's own RAW close date; the
    # presentation below deliberately explains it without exposing raw tokens.
    freshness = service.snapshot_freshness(snapshot["snapshot_id"])
    readiness = cached_research_readiness(snapshot["snapshot_id"])
    peer = cached_research_valuation(snapshot["snapshot_id"])
    evidence_result = cached_research_evidence(snapshot["snapshot_id"])
    evidence_count = len(evidence_result.get("records", []))
    validation_checks = validation.get("checks", [])
    passed_count = sum(check.get("status") == "pass" for check in validation_checks)
    attention_count = sum(check.get("status") != "pass" for check in validation_checks)
    quality_label, quality_color, quality_reason, report_guidance = research_quality_copy(validation, readiness)

    if validation["status"] == "blocked":
        st.error("校验已阻断：关键输入或证据链不完整，因此不展示确定性估值结论。请前往“证据与校验”查看修复建议。")
    elif validation["status"] == "warning":
        st.warning("校验存在警告：当前内容可供基础阅读，但同业覆盖或数据时效不足，不应据此形成强结论。")
    st.markdown(
        '<div class="sechead"><h4>关键估值读数</h4>'
        '<span class="tag">KEY METRICS · 服务层计算</span></div>',
        unsafe_allow_html=True,
    )
    a, b, c, d = st.columns(4)
    price = metrics.get("price")
    market_cap = metrics.get("market_cap")
    ttm_profit = metrics.get("ttm_net_profit")
    pe_ttm = metrics.get("pe_ttm")
    a.metric("RAW 收盘价", f"¥ {price:,.2f}" if price is not None else "未覆盖", help="研究时点收盘价；未采用前复权或后复权")
    b.metric("市值", cn_money(market_cap) if market_cap is not None else "未覆盖", help="总股本 × RAW 收盘价")
    c.metric("TTM P/E", f"{pe_ttm:.2f}×" if pe_ttm is not None and validation["conclusion_allowed"] else "已阻断", help="市值 ÷ TTM 归母净利润；校验阻断时不展示")
    d.metric("TTM 归母净利润", cn_money(ttm_profit) if ttm_profit is not None else "未覆盖", help="后端确定性计算结果")
    # D 的磁贴把证据 id 放在角标位置：四个拉伸按钮换成每贴一枚紧凑角标，
    # 保留「点角标即跳证据与校验」的一跳能力，不再占据整行。
    evidence_actions = [
        (a, "收盘价证据", metadata["evidence_ids"].get("price")),
        (b, "市值证据", metadata["evidence_ids"].get("market_cap")),
        (c, "P/E 证据", metadata["evidence_ids"].get("pe_ttm")),
        (d, "TTM 净利润证据", metadata["evidence_ids"].get("ttm_net_profit")),
    ]
    for container, label, item_id in evidence_actions:
        with container:
            st.button(
                item_id or "证据未覆盖", key=f"overview_{label}_{snapshot['snapshot_id']}",
                icon=":material/account_tree:", disabled=item_id is None,
                on_click=open_evidence if item_id else None, args=(item_id,) if item_id else (),
                width="content",
            )
    # The pipeline rail sits between the readings and their interpretation, so
    # the reader's position is stated by the page before any conclusion is read.
    research_route("研究总览")
    insights = cached_research_overview_insights(snapshot["snapshot_id"])
    revenue_change = insights["revenue_change_percent"]
    profit_change = insights["net_profit_change_percent"]
    latest_period = insights["latest_period"]
    pe = metrics.get("pe_ttm")
    trend_available = revenue_change is not None and profit_change is not None
    performance_state = (
        {"improving": "改善", "under_pressure": "承压", "diverging": "分化"}[insights["performance_status"]]
        if trend_available else None
    )
    # Facts stay on the left as plain readings of stored snapshot data; the
    # interpretation on the right is generated deterministically by the service
    # layer, so it is labelled as such and never presented as a fact.
    fact_rows: list[str] = []
    if trend_available:
        fact_rows.append(f'<div class="factrow"><span class="k">业绩状态（{latest_period}）</span><span class="v">{performance_state}</span></div>')
        fact_rows.append(f'<div class="factrow"><span class="k">营收变化</span><span class="v">{revenue_change:+.1f}%</span></div>')
        fact_rows.append(f'<div class="factrow"><span class="k">归母净利润变化</span><span class="v">{profit_change:+.1f}%</span></div>')
    else:
        fact_rows.append('<div class="factrow"><span class="k">业绩状态</span><span class="v plain">可比年度数据不足</span></div>')
    if not validation["conclusion_allowed"]:
        fact_rows.append('<div class="factrow"><span class="k">TTM P/E</span><span class="v plain">已阻断</span></div>')
    elif pe is None or pe <= 0:
        fact_rows.append('<div class="factrow"><span class="k">TTM P/E</span><span class="v plain">不可用 · 盈利或输入不足</span></div>')
    else:
        fact_rows.append(f'<div class="factrow"><span class="k">TTM P/E</span><span class="v">{pe:.1f} 倍</span></div>')
    narrative_parts: list[str] = []
    if trend_available:
        narrative_parts.append(
            f"最近可比年度营收变化 <b>{revenue_change:+.1f}%</b>，归母净利润变化 "
            f"<b>{profit_change:+.1f}%</b>，业绩状态为 <b>{performance_state}</b>。"
            "这是已披露业绩变化，不是预测。"
        )
    else:
        narrative_parts.append("可比年度数据不足，暂不作趋势判断。")
    if not validation["conclusion_allowed"]:
        narrative_parts.append("估值解读已被 Validator 阻断，本页不给出估值读数。")
    elif pe is None or pe <= 0:
        narrative_parts.append("盈利或估值输入不足，PE 暂不可用。")
    else:
        pe_evidence = metadata["evidence_ids"].get("pe_ttm")
        pe_cite = f' <span class="cite">[{pe_evidence}]</span>' if pe_evidence else ""
        narrative_parts.append(
            f"市场为最近十二个月每 1 元利润支付约 <b>{pe:.1f}</b> 元{pe_cite}；"
            "没有完整同业和历史分位数据，不能仅凭此判断贵或便宜。"
        )
    if latest_period is None:
        narrative_parts.append("缺少完整年度财报，建议先补齐数据，再判断下一次应验证什么。")
    else:
        narrative_parts.append(
            f"下一次应验证：关注下一份财报的营收、归母净利润是否延续 <b>{latest_period}</b> 的趋势；"
            "若背离，再查看成本、毛利率和一次性损益。"
        )
    summary_left, summary_right = st.columns([1.05, 1])
    with summary_left:
        st.markdown(
            '<div class="sechead"><h4>关键研究摘要</h4>'
            '<span class="tag">事实 · 服务层计算</span></div>' + "".join(fact_rows),
            unsafe_allow_html=True,
        )
        st.caption("以上为快照中已披露数据的读数，不是预测；未在前端派生任何数字。")
    with summary_right:
        st.markdown(
            '<div class="sechead"><h4>AI 研究解读</h4>'
            '<span class="tag ai">服务层自动生成 · 需人工复核</span></div>'
            '<div class="narr">' + "".join(f"<p>{part}</p>" for part in narrative_parts) + "</div>",
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="narrnote">解读与事实分列呈现 · 由服务层依已披露数据确定性生成，'
            '非模型推理 · 不可作为事实引用</div>',
            unsafe_allow_html=True,
        )
    st.caption(f"摘要仅使用截至 {snapshot['research_as_of'][:10]} 的快照和已披露财报自动生成，不构成买卖建议。")
    st.markdown(
        '<div class="sechead"><h4>关键数据图示</h4>'
        '<span class="tag">交互可选证据 · 服务层数值</span></div>',
        unsafe_allow_html=True,
    )
    left, right = st.columns([1.65, 1])
    with left:
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=bars.trade_date, y=bars.close, mode="lines+markers", customdata=bars[["evidence_id", "price_basis", "provider"]], hovertemplate="日期: %{x}<br>收盘价: %{y}<br>Evidence ID: %{customdata[0]}<br>价格口径: %{customdata[1]}<br>来源: %{customdata[2]}<extra></extra>", line=dict(color=APPLE_TOKENS["primary"], width=2.5), fill="tozeroy", fillcolor=APPLE_TOKENS["primary_wash"], name="RAW 收盘价"))
        fig.add_vline(x=snapshot["research_as_of"][:10], line_dash="dot", line_color=APPLE_TOKENS["ink_muted_48"])
        fig.update_layout(title="价格区间（RAW）", height=310, margin=dict(l=15,r=15,t=45,b=15), paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"], yaxis_title="CNY / 股", xaxis=dict(showgrid=False), yaxis=dict(gridcolor=APPLE_TOKENS["divider_soft"]), showlegend=False)
        event = st.plotly_chart(fig, width="stretch", on_select="rerun", selection_mode="points", key=f"overview_market_{snapshot['snapshot_id']}")
        if event.selection.points:
            selected_id = event.selection.points[0].get("customdata", [None])[0]
            if selected_id:
                st.session_state["selected_evidence_id"] = selected_id
    with right:
        validation_text = {"pass": "证据与关键输入通过", "warning": "存在非阻断警告", "blocked": "关键结论已阻断"}[validation["status"]]
        st.markdown(f"<div class='panel'><b>可信度状态</b><br><br><span class='badge {validation_class}'>● {validation_text}</span><p class='subline'>状态来自后端 Evidence Ledger 与研究门控；计算仅在服务层完成。</p><div class='card-note'>只读 · 无前端派生计算</div></div>", unsafe_allow_html=True)
        st.markdown("<div class='warn'><b>非实时行情</b><br>本页仅展示固定版本快照，不构成交易或投资建议。</div>", unsafe_allow_html=True)
    chart_financials = fy.dropna(subset=["revenue_billion", "net_profit_billion"])
    chart_financials = chart_financials.copy()
    chart_financials["revenue_evidence_id"] = chart_financials["evidence_ids"].apply(lambda ids: ids.get("revenue"))
    chart_financials["profit_evidence_id"] = chart_financials["evidence_ids"].apply(lambda ids: ids.get("net_profit"))
    revenue_custom = list(zip(chart_financials["revenue_evidence_id"], chart_financials["published_at"], [financial_result["provider"]] * len(chart_financials)))
    profit_custom = list(zip(chart_financials["profit_evidence_id"], chart_financials["published_at"], [financial_result["provider"]] * len(chart_financials)))
    fig2 = go.Figure()
    revenue_text = chart_financials["revenue_billion"].map(lambda value: f"{value:,.1f}")
    fig2.add_bar(
        x=chart_financials.fiscal_period, y=chart_financials["revenue_billion"],
        width=0.42, text=revenue_text, texttemplate="%{text}", textposition="outside",
        cliponaxis=False, customdata=revenue_custom,
        hovertemplate="报告期: %{x}<br>营业收入: %{y:,.1f} 亿元<br>Evidence ID: %{customdata[0]}<br>披露时间: %{customdata[1]}<br>来源: %{customdata[2]}<extra></extra>",
        name="营业收入（蓝色柱）", marker_color=APPLE_TOKENS["chart_bar"],
    )
    fig2.add_scatter(
        x=chart_financials.fiscal_period, y=chart_financials["net_profit_billion"],
        customdata=profit_custom,
        hovertemplate="报告期: %{x}<br>归母净利润: %{y:,.1f} 亿元<br>Evidence ID: %{customdata[0]}<br>披露时间: %{customdata[1]}<br>来源: %{customdata[2]}<extra></extra>",
        name="归母净利润（暖棕线）", yaxis="y2", mode="lines+markers",
        line=dict(color=APPLE_TOKENS["chart_line"], width=2.5), marker=dict(size=8),
    )
    fig2.update_layout(
        height=360,
        margin=dict(l=15, r=25, t=55, b=20), paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"],
        legend=dict(orientation="h", x=0, y=1.12), bargap=0.45,
        yaxis=dict(title="营业收入（亿元）", gridcolor=APPLE_TOKENS["divider_soft"], rangemode="tozero"),
        yaxis2=dict(title="归母净利润（亿元）", overlaying="y", side="right", showgrid=False),
    )
    st.caption("年度业绩趋势（单位：亿元）：蓝色柱表示营业收入，暖棕折线表示归母净利润；分别读取左、右纵轴。柱顶显示收入数值，悬停棕色点可查看净利润及其证据来源。")
    event2 = st.plotly_chart(fig2, width="stretch", on_select="rerun", selection_mode="points", key=f"overview_financial_{snapshot['snapshot_id']}")
    if event2.selection.points:
        selected_id = event2.selection.points[0].get("customdata", [None])[0]
        if selected_id:
            st.session_state["selected_evidence_id"] = selected_id

    # ── 同行估值摘要 ───────────────────────────────────────────────────
    # The comparison table follows the target company's own readings, so the
    # reader meets "what this company is" before "how it sits next to peers".
    st.markdown(
        '<div class="sechead"><h4>同行估值摘要</h4>'
        '<span class="tag">仅兼容本地快照 · RAW 价格</span></div>',
        unsafe_allow_html=True,
    )
    if peer.get("method_boundary") == "financial_institution_pe_pb_only":
        st.caption("金融机构仅展示 PE/PB；通用企业 PS 等方法已由服务层隐藏。")
    if not peer.get("available"):
        st.info(f"同行估值暂不可用：{_peer_unavailable_message(peer)}")
        if peer.get("remediation"):
            st.caption(peer["remediation"])
    else:
        st.caption(
            f"同一研究截止时间纳入 {peer.get('peer_count', 0)} 家同行 · "
            f"价格口径 {peer.get('price_basis', 'RAW')} · 期间口径 {peer.get('period_basis', '—')}"
        )
        overview_rows = []
        for method in ("PE", "PB", "PS"):
            multiple = peer.get("multiples", {}).get(method, {})
            interval = peer.get("valuation_ranges", {}).get(method, {})
            target = peer.get("target_multiples", {}).get(method)
            if not any(value is not None for value in (target, multiple.get("median"), interval.get("p25"))):
                continue
            overview_rows.append({
                "方法": method,
                "目标公司": target,
                "同行中位数": multiple.get("median"),
                "P25–P75": (
                    f"{interval['p25']:.2f}–{interval['p75']:.2f}"
                    if interval.get("p25") is not None and interval.get("p75") is not None else "未覆盖"
                ),
                "隐含价格": (
                    multiple.get("implied_price")
                    if peer.get("conclusion_allowed") else None
                ),
            })
        if overview_rows:
            st.dataframe(
                pd.DataFrame(overview_rows), width="stretch", hide_index=True,
                column_config={
                    "目标公司": st.column_config.NumberColumn("目标公司（倍）", format="%.2f×"),
                    "同行中位数": st.column_config.NumberColumn("同行中位数（倍）", format="%.2f×"),
                    "隐含价格": st.column_config.NumberColumn("隐含价格（元）", format="¥ %.2f"),
                },
            )
        if peer.get("conclusion_allowed"):
            st.caption("隐含价格仅是服务层按同行倍数换算的确定性结果，不构成投资建议。")
        else:
            st.warning("Validator 已阻断隐含价格展示；请前往“证据与校验”查看原因。")
    st.button(
        "查看完整同行估值",
        key=f"overview_peer_link_{snapshot['snapshot_id']}",
        on_click=_select_page,
        args=("同行估值",),
        icon=":material/arrow_forward:",
    )

    # ── 证据台账 ───────────────────────────────────────────────────────
    # A read-only restatement of the same ledger the evidence page renders.  It
    # is deliberately not interactive: row selection lives on 证据与校验 so the
    # overview cannot silently diverge from the page that owns the detail view.
    # Real snapshots can carry >1000 records, so the overview states both the
    # head length and the full count instead of quietly showing a subset.
    ledger_records = evidence_result.get("records", [])
    ledger_rows = [{
        "Evidence ID": item["evidence_id"],
        "类型": "计算" if item["kind"] == "calculation" else "事实",
        "指标": item["metric"],
        "期间": item.get("period") or "—",
        "截止": item.get("published_at") or "—",
        "来源": item["provider"],
        "状态": EVIDENCE_STATUS_LABELS.get(item["status"], item["status"]),
    } for item in ledger_records[:OVERVIEW_LEDGER_ROWS]]
    st.markdown(
        f'<div class="sechead"><h4>证据台账</h4>'
        f'<span class="tag">EVIDENCE LEDGER · {evidence_count} 条</span></div>',
        unsafe_allow_html=True,
    )
    if ledger_rows:
        st.markdown(_ledger_table_html(ledger_rows), unsafe_allow_html=True)
        shown = len(ledger_rows)
        if shown < evidence_count:
            st.caption(
                f"上表列出前 {shown} / {evidence_count} 条证据；"
                "完整台账含筛选、字段路径与计算依赖，请在“证据与校验”查看。"
            )
        else:
            st.caption(f"上表列出全部 {evidence_count} 条证据；字段路径与计算依赖在“证据与校验”查看。")
    else:
        st.info("该快照没有已登记的证据记录；不会补造数据依据。")
    st.button(
        "查看完整证据台账",
        key=f"overview_ledger_link_{snapshot['snapshot_id']}",
        on_click=_select_page,
        args=("证据与校验",),
        icon=":material/arrow_forward:",
    )

    # ── AI 分析过程 ────────────────────────────────────────────────────
    trace_view = _trace_view(snapshot["snapshot_id"])
    st.markdown(
        '<div class="sechead"><h4>AI 分析过程</h4>'
        '<span class="tag">TRACE · 只回放已记录事件</span></div>',
        unsafe_allow_html=True,
    )
    if trace_view["available"]:
        st.caption(trace_view["caption"])
        st.markdown(
            _trace_steps_html(trace_view["steps"][:OVERVIEW_TRACE_STEPS]),
            unsafe_allow_html=True,
        )
        if len(trace_view["steps"]) > OVERVIEW_TRACE_STEPS:
            st.caption(
                f"以上为前 {OVERVIEW_TRACE_STEPS} 步，共 {len(trace_view['steps'])} 步；"
                "完整事件流与工具调用明细在“Agent 执行轨迹”。"
            )
    else:
        st.info("该快照没有已持久化的执行轨迹；不会补造成功步骤。")
    st.button(
        "查看完整执行轨迹",
        key=f"overview_trace_link_{snapshot['snapshot_id']}",
        icon=":material/account_tree:",
        on_click=_select_page,
        args=("Agent 执行轨迹",),
    )

    st.divider()

    # ── 交付与校验（页尾） ─────────────────────────────────────────────
    # Quality and delivery state close the page: the mockup folds them into the
    # top status bar, which the hero already carries, so their detail belongs
    # after the research content rather than in front of it.
    with st.container(border=True):
        quality_left, quality_right = st.columns([1, 3], vertical_alignment="center")
        with quality_left:
            st.markdown("**AI 研究质量**")
            st.badge(quality_label, color=quality_color)
        with quality_right:
            st.markdown(f"**{report_guidance}**")
            st.caption(f"原因：{quality_reason}")

    st.markdown(
        '<div class="sechead"><h4>为什么相信这份报告？</h4>'
        '<span class="tag">VALIDATOR · 校验与证据</span></div>',
        unsafe_allow_html=True,
    )
    trust_columns = st.columns(4)
    trust_columns[0].metric("数据依据", f"{evidence_count} 项")
    trust_columns[0].caption("本次研究引用的数据依据")
    trust_columns[1].metric("数据检查", f"{passed_count} 项已完成")
    trust_columns[1].caption("已完成的关键数据与计算检查")
    trust_columns[2].metric("需要关注", f"{attention_count} 项")
    trust_columns[2].caption("系统已标记并限制受影响结论")
    trust_columns[3].metric("数据更新时间", freshness.get("latest_trade_date") or "未覆盖")
    trust_columns[3].caption("当前版本纳入的最新收盘数据")

    with st.expander("高级验证详情", expanded=False):
        st.caption("以下信息用于复核完整验证链路；不会改变本页展示的研究结论。")
        details_left, details_right = st.columns(2)
        with details_left:
            st.markdown("**数据版本与来源**")
            st.write(f"数据版本：`{snapshot['snapshot_id']}`")
            st.write(f"数据提供方：`{snapshot['provider']}`")
            st.write(f"研究截止：`{_display_datetime(snapshot['research_as_of'])}`")
            st.write("价格口径：`RAW / CNY`")
        with details_right:
            st.markdown("**Evidence Ledger / Validator**")
            st.write(f"Evidence Ledger：`{evidence_count}` 条记录")
            advanced_rows = [
                {"检查项": check.get("label", check.get("code", "检查项")), "状态": {"pass": "通过", "warning": "需要关注", "blocked": "数据不足"}.get(check.get("status"), "未测量"), "说明": validation_check_copy(check)}
                for check in validation_checks
            ]
            st.dataframe(pd.DataFrame(advanced_rows), width="stretch", hide_index=True)

    report_ready = bool(_report_candidates(snapshot))
    readiness_checks = readiness.get("checks", {})
    delivery_rows = [
        (
            "核心数据",
            readiness_checks.get("key_metrics", {}).get("status", "unknown"),
            "关键研究输入已完成核验" if readiness_checks.get("key_metrics", {}).get("status") == "pass" else "关键研究输入仍需补充",
            "证据与校验",
        ),
        (
            "数据检查",
            validation.get("status", "unknown"),
            f"本次研究使用 {evidence_count} 项数据依据",
            "证据与校验",
        ),
        (
            "同行估值",
            "pass" if peer.get("available") and peer.get("conclusion_allowed") else "warning" if peer.get("available") else "blocked",
            f"已纳入 {peer.get('peer_count', 0)} 家同行" if peer.get("available") else "暂无兼容的本地同行快照",
            "同行估值",
        ),
        (
            "研究报告",
            "pass" if report_ready else "warning",
            "已发现本地版本化报告" if report_ready else "尚未生成报告工件",
            "研究报告",
        ),
    ]
    status_labels = {
        "pass": ("通过", "green"), "ready": ("通过", "green"),
        "warning": ("需要关注", "orange"), "limited": ("需要关注", "orange"),
        "blocked": ("数据不足", "red"), "unknown": ("未测量", "gray"),
    }
    st.markdown(
        '<div class="sechead"><h4>研究内容状态</h4>'
        '<span class="tag">交付状态 · 只读</span></div>',
        unsafe_allow_html=True,
    )
    delivery_columns = st.columns(4)
    for column, (label, status, detail, target_page) in zip(delivery_columns, delivery_rows):
        status_label, status_color = status_labels.get(status, ("未测量", "gray"))
        with column:
            with st.container(border=True):
                st.markdown(f"**{label}**")
                st.badge(status_label, color=status_color)
                st.caption(detail)
                st.button(
                    "打开详情",
                    key=f"delivery_{snapshot['snapshot_id']}_{label}",
                    on_click=_select_page,
                    args=(target_page,),
                    width="stretch",
                )
    st.caption("状态只反映当前选中快照的覆盖、校验和交付工件；页面不会用缺失数据补全结论。")
    st.markdown(f"**报告参考建议：{report_guidance}**")
    with st.expander("查看数据覆盖与限制", expanded=readiness["status"] != "ready"):
        labels = {"snapshot_freshness": "快照时效", "annual_financial_coverage": "年度财报覆盖", "key_metrics": "关键估值输入", "peer_coverage": "同业样本"}
        display_status = {"pass": "通过", "warning": "需要关注", "blocked": "数据不足"}
        rows = [{"检查项": labels[name], "状态": display_status.get(check["status"], "未测量"), "说明": validation_check_copy({"code": name, **check})} for name, check in readiness["checks"].items()]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        st.caption("需要关注表示可继续阅读已验证内容；数据不足表示相关结论会被系统限制。")
    st.markdown(
        '<div class="pagenote">本页仅展示固定版本快照，非实时行情，不构成交易或投资建议。'
        '所有计算在服务层完成，前端只读展示；证据 ID、来源、期间、截止与校验状态来自后端 '
        'Evidence Ledger 与研究门控。</div>',
        unsafe_allow_html=True,
    )

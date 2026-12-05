"""工作台页面外框：页头、研究路径条与跨模块入口。

从 ``workbench.py`` 原样抽出（逐字未改）。这里只有渲染与路由提示，**不读快照、不算数字**：
高亮哪一步、下一步跳哪里，全部来自下方两张表。

拆出来的目的：页面函数迁进 ``workbench/pages/`` 后，可以直接 ``from workbench.ui import
page_head``，不必再反向 import 入口脚本（入口是脚本，import 它会执行 set_page_config）。
"""

from __future__ import annotations

from html import escape

import streamlit as st

from workbench.data import cached_research_market


RESEARCH_NEXT_STEPS = {
    "研究总览": (("查看市场与行情", "市场与行情"), ("查看财务表现", "财务表现")),
    "市场与行情": (("查看 RAW 价格证据", "证据与校验"), ("进入同行估值", "同行估值")),
    "财务表现": (("查看财务证据", "证据与校验"), ("让 Agent 解读", "AI Agent 研究")),
    "财务分析": (("查看财务证据", "证据与校验"), ("返回财务表现", "财务表现")),
    "同行估值": (("查看估值证据", "证据与校验"), ("查看研究报告", "研究报告")),
    "证据与校验": (("查看 AI 分析过程", "Agent 执行轨迹"), ("查看研究报告", "研究报告")),
    "Agent 执行轨迹": (("查看数据依据", "证据与校验"), ("打开研究报告", "研究报告")),
    "研究报告": (("查看数据依据", "证据与校验"), ("查看 AI 分析过程", "Agent 执行轨迹")),
}

#: The research pipeline rendered as a position rail under the hero.  It is a
#: navigation hint only: the highlighted step comes from the page the reader
#: is on, never from a claim about the snapshot's own state.  Pages that carry
#: no pipeline position (任务中心) simply render the rail unhighlighted.
RESEARCH_ROUTE = ("选择标的", "拉取快照", "校验证据", "估值计算", "AI 解读", "生成报告")
RESEARCH_ROUTE_STEP = {
    "研究总览": 4,
    "市场与行情": 2,
    "财务表现": 2,
    "同行估值": 3,
    "证据与校验": 2,
    "Agent 执行轨迹": 4,
    "研究报告": 5,
}

#: How many recorded trace steps the overview summary shows before deferring to
#: the dedicated 执行轨迹 page.  The full list is never hidden silently: the
#: count is always stated next to the truncated rail.
OVERVIEW_TRACE_STEPS = 5

#: Ledger head length on the overview.  Real snapshots can register >1000
#: evidence records; the overview states both the shown head and the total so a
#: subset is never mistaken for the whole ledger.
OVERVIEW_LEDGER_ROWS = 20

#: Row cap for the dense ledger table on 证据与校验.  The HTML table (unlike the
#: old canvas dataframe) has no internal scroll, so the cap must be stated next
#: to the table; filters and the JSON export reach everything beyond it.
EVIDENCE_TABLE_ROWS = 60

#: Only evidence statuses whose vocabulary has actually been observed on real
#: snapshots get a label.  Everything else is echoed verbatim rather than
#: guessed at, so an unmapped backend value stays visible instead of being
#: silently relabelled.
EVIDENCE_STATUS_LABELS = {"verified": "● 通过"}


def _select_page(page: str) -> None:
    """Update the canonical page state from a compact grouped sidebar item."""
    st.session_state["workbench_page"] = page


def sidebar_navigation() -> str:
    """Render a compact, grouped navigation while keeping the legacy radio."""
    current = st.session_state.get("workbench_page")
    if current not in NAVIGATION:
        current = NAVIGATION[0]
        st.session_state["workbench_page"] = current
    # Keep this widget as a stable compatibility surface for AppTest and
    # external deep links.  The session state is the single source of truth:
    # callbacks set the page before rerun, so passing ``index`` as a second
    # default causes Streamlit's default-value/session-state warning.
    st.radio("工作台", NAVIGATION, label_visibility="collapsed", key="workbench_page")

    for group_name, pages in NAV_GROUPS:
        visible_pages = [page for page in pages if page in NAVIGATION]
        if not visible_pages:
            continue
        is_active_group = current in visible_pages
        # Keep core research open; tuck long demo/diagnostic lists away.
        expanded = is_active_group or group_name == "研究工作台"
        with st.expander(group_name, expanded=expanded):
            for page in visible_pages:
                st.button(
                    page,
                    key=f"nav_{page}",
                    width="stretch",
                    type="primary" if page == current else "secondary",
                    on_click=_select_page,
                    args=(page,),
                )
    # Button callbacks update ``workbench_page`` before Streamlit reruns this
    # script.  Read it again here: returning the value captured before the
    # callback would render the previous page for one complete rerun.
    return st.session_state["workbench_page"]


def research_next_steps(page: str) -> None:
    """Render contextual cross-module actions for the current research step."""
    actions = RESEARCH_NEXT_STEPS.get(page)
    if not actions:
        return
    st.markdown('<div class="research-route-label">研究路径 · 下一步</div>', unsafe_allow_html=True)
    columns = st.columns(len(actions) + 1)
    for index, (label, destination) in enumerate(actions):
        columns[index].button(
            label,
            key=f"research_route_{page}_{destination}",
            width="stretch",
            on_click=_select_page,
            args=(destination,),
        )
    columns[-1].caption("跨模块入口仅跳转到同一份版本化快照。")


def research_route(page: str) -> None:
    """Render the research pipeline rail with the current step highlighted.

    The rail restates the fixed research pipeline and the reader's position in
    it.  It carries no snapshot state and computes nothing: both the highlight
    and the "next step" hint come from the routing tables above.
    """
    current = RESEARCH_ROUTE_STEP.get(page)
    steps = '<span class="rstep">→</span>'.join(
        f'<i>{label}</i>' if index == current else f'<span class="rstep">{label}</span>'
        for index, label in enumerate(RESEARCH_ROUTE)
    )
    actions = RESEARCH_NEXT_STEPS.get(page) or ()
    tail = f'　·　<b>下一步</b>：{actions[0][0]} →' if actions else ""
    st.markdown(f'<div class="route">研究路径：{steps}{tail}</div>', unsafe_allow_html=True)


def page_eyebrow(text: str) -> None:
    """Faint uppercase kicker that sits above a page head (D `.eyebrow`)."""
    st.markdown(f'<div class="eyebrow">{escape(text)}</div>', unsafe_allow_html=True)


def page_head(eyebrow: str, title: str, tag: str = "") -> None:
    """Render the shared D-style page head: eyebrow → serif title → right tag.

    Every research page opens with the same three-part rhythm, so the reader can
    tell "where am I / what does this page cover" before reading any content.
    The head carries no snapshot state and computes nothing.
    """
    page_eyebrow(eyebrow)
    tag_html = f'<span class="tag">{escape(tag)}</span>' if tag else ""
    st.markdown(
        f'<div class="pagetitle"><h2>{escape(title)}</h2>{tag_html}</div>',
        unsafe_allow_html=True,
    )


def _trace_steps_html(steps: list[dict]) -> str:
    """Render normalised trace steps as the shared D-style ``tstep`` rail."""
    return "".join(
        f'<div class="tstep"><span class="no">{step["no"]}</span>'
        f'<b>{step["title"]}</b>'
        f'<span class="d">{step["detail"]}</span>'
        f'<span class="t">{step["status"]}</span></div>'
        for step in steps
    )


def _ledger_table_html(rows: list[dict]) -> str:
    """Render read-only ledger restatements as the D-style dense ``tbl`` table.

    Every cell is escaped; status text keeps its stored value verbatim — the
    class only tints rows whose label already reads as passed, so an unmapped
    backend status stays visible instead of being silently re-coloured.
    """
    head = "".join(f"<th>{escape(str(h))}</th>" for h in rows[0])
    body_parts = []
    for row in rows:
        cells = []
        for key, value in row.items():
            text = escape(str(value))
            if key == "Evidence ID":
                cells.append(f'<td class="mono">{text}</td>')
            elif key == "状态":
                cls = "st ok" if "通过" in str(value) else "st part"
                cells.append(f'<td class="{cls}">{text}</td>')
            else:
                cells.append(f"<td>{text}</td>")
        body_parts.append("<tr>" + "".join(cells) + "</tr>")
    return (
        '<table class="tbl"><thead><tr>'
        + head
        + "</tr></thead><tbody>"
        + "".join(body_parts)
        + "</tbody></table>"
    )


def open_evidence(evidence_id_value: str) -> None:
    """Route a KPI evidence action to the read-only evidence detail."""
    st.session_state["selected_evidence_id"] = evidence_id_value
    st.session_state["workbench_page"] = "证据与校验"


def security_status(snapshot_id: str) -> None:
    """Display stored trading/security flags without inferring a trade conclusion."""
    flags = cached_research_market(snapshot_id).get("security_flags", {})
    labels = []
    if flags.get("beijing_exchange"):
        labels.append("北交所证券")
    if flags.get("special_treatment_name_flag"):
        labels.append("证券名称含 ST 标识")
    trading_status = flags.get("latest_trading_status")
    if trading_status and str(trading_status).upper() not in {"NORMAL", "TRADING"}:
        labels.append(f"最新交易状态：{trading_status}")
    if labels:
        st.warning(
            " · ".join(labels) + "。状态仅转述固定快照中的证券标识/交易字段，"
            "不推断复牌、价格或交易结论。",
            icon=":material/warning:",
        )

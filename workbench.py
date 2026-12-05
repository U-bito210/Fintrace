"""Read-only FinTrace-CN research workbench for local versioned snapshots.

Run: .venv\\Scripts\\streamlit run workbench.py
"""

from __future__ import annotations

import json
import os
import importlib
import re
from html import escape
from pathlib import Path
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from src.cn import agent_service
from src.cn import account_service
from src.cn import document_service
from src.cn import workbench_service as service
from src.cn.demo_data import BLOCKED_DEMO_SNAPSHOT_ID, DEMO_SNAPSHOT_ID
from src.cn.daily_review.report import render_report_html
# Cost figures are only money when their unit of account is known; the registry
# (pure data, no SDK) is the single place that can answer that.
from src.llms.model_registry import cost_currency

# --- CARD-15 挂载：Demo 页面（新增代码全部在 workbench/demo/ 内）-------------
# 既有页面函数一行未动，这里只做挂载。导入失败**不静默**：错误会显示在侧栏，
# 且 tests/test_cn_demo_ui.py 会断言这些标签确实挂上了 —— 悄悄少掉 8 个页面
# 比报错更糟。
try:
    from workbench.demo import mount_demo_pages

    _DEMO_PAGES = mount_demo_pages()
    _DEMO_IMPORT_ERROR = ""
except Exception as _demo_exc:  # noqa: BLE001 - 降级而不是让整个工作台打不开
    _DEMO_PAGES = []
    _DEMO_IMPORT_ERROR = f"{type(_demo_exc).__name__}: {_demo_exc}"

_DEMO_RENDER = {page.label: page.render for page in _DEMO_PAGES}

# Streamlit reruns this script in a fresh execution context.  Do not reload
# these modules manually: they import each other (and the ``src.cn`` package),
# so forcing reloads during a rerun can leave partially initialized modules in
# ``sys.modules`` and trigger circular-import/deadlock errors.
REQUIRED_SERVICE_FUNCTIONS = (
    "research_summary", "research_peer_valuation", "research_readiness",
    "research_evidence", "research_validation", "research_market",
    "research_financials", "research_financial_trends", "research_display_guardrails",
    "research_overview_insights", "research_valuation", "list_evaluations", "evaluation_detail",
    "list_daily_reviews", "daily_review_summary", "daily_review_detail",
    "start_daily_review", "acquire_live_daily_review",
    "refresh_snapshot", "snapshot_freshness", "find_local_baseline_snapshot",
    "peer_sync_preview", "refresh_peer_group",
)
REQUIRED_AGENT_FUNCTIONS = ("start_agent_research", "get_agent_task", "agent_task_events")
REQUIRED_DOCUMENT_FUNCTIONS = (
    "list_documents", "document_detail", "document_facts", "jump_target",
    "document_source", "page_image", "document_analysis",
)


def service_contract_ready() -> bool:
    """Prevent a stale process from exposing a traceback to the user."""
    missing = [name for name in REQUIRED_SERVICE_FUNCTIONS if not callable(getattr(service, name, None))]
    agent_missing = [name for name in REQUIRED_AGENT_FUNCTIONS if not callable(getattr(agent_service, name, None))]
    document_missing = [name for name in REQUIRED_DOCUMENT_FUNCTIONS if not callable(getattr(document_service, name, None))]
    if missing or agent_missing or document_missing:
        st.error("工作台组件版本不一致。请重启本地工作台后重试。")
        st.caption(f"Missing service functions: {', '.join(missing + agent_missing + document_missing)}")
        return False
    return True










ROOT = Path(__file__).resolve().parent

NAVIGATION = [
    "案例演示", "AI Agent 研究", "研究总览", "市场与行情", "财务表现", "财务分析",
    "同行估值", "证据与校验", "文档智能", "Agent 执行轨迹", "研究报告", "研究任务",
    "评测与消融", "每日复盘",
    # CARD-15：清单按 DEMO_FLOW.md v3.2 校正（步骤 4b/6+7/7b/9+10/10b/F9/收尾/F1–F8）
    *[page.label for page in _DEMO_PAGES],
]

# Sidebar information architecture.  The flat list above remains the single
# compatibility contract for tests and deep links; this grouped view is the
# presentation layer users interact with.
NAV_GROUPS = [
    ("研究工作台", ("研究总览", "市场与行情", "财务表现", "财务分析", "同行估值")),
    ("AI 研究", ("AI Agent 研究", "Agent 执行轨迹")),
    ("证据与报告", ("证据与校验", "文档智能", "研究报告")),
    ("任务中心", ("研究任务", "每日复盘", "评测与消融")),
    ("演示与设置", ("案例演示", *[page.label for page in _DEMO_PAGES])),
]

# The sidebar tells the user where they are.  This local route tells them the
# next meaningful research action, even when it lives in another module.
from workbench.pages.daily_review import daily_review  # noqa: E402  (迁出的页面)
from workbench.pages.trace import trace  # noqa: E402  (迁出的页面)
from workbench.pages.evidence import evidence  # noqa: E402  (迁出的页面)
from workbench.pages.overview import overview  # noqa: E402  (迁出的页面)
from workbench.pages.financials import financials  # noqa: E402  (迁出的页面)
from workbench.pages.financial_analysis import financial_analysis  # noqa: E402  (迁出的页面)
from workbench.pages.evaluations import evaluations  # noqa: E402  (迁出的页面)
from workbench.pages.tasks import tasks  # noqa: E402  (迁出的页面)
from workbench.pages.report import report  # noqa: E402  (迁出的页面)
from workbench.pages.documents import documents  # noqa: E402  (迁出的页面)
from workbench.pages.valuation_safe import valuation_safe  # noqa: E402  (迁出的页面)
from workbench.pages.agent_research import (  # noqa: E402  (迁出的页面)
    account_topbar,
    agent_research,
    agent_research_archive,
    agent_task_view,
)
from workbench.pages.market import market  # noqa: E402  (迁出的页面)
from workbench.present import (  # noqa: E402  (拆分出的呈现助手)
    _currency_of,
    _annual_income,
    _display_date,
    _display_datetime,
    _financial_value,
    _PEER_UNAVAILABLE_LABELS,
    _peer_unavailable_message,
    evidence_id,
    cn_money,
    online_refresh_symbols,
    _agent_event_icon,
    snapshot_choice_label,
    snapshot_picker_label,
    validation_check_copy,
    _analysis_picker_order,
    dependency_graph_dot,
    _agent_event_label,
    scoped_refresh_notice,
    research_quality_copy,
    _hero_sparkline_svg,
    _railcard_html,
    _report_toc_html,
    _seconds_between,
    describe_refresh_outcome,
)
from workbench.ui import (  # noqa: E402  (拆分出的页面外框层)
    open_evidence,
    security_status,
    EVIDENCE_STATUS_LABELS,
    _ledger_table_html,
    _trace_steps_html,
    EVIDENCE_TABLE_ROWS,
    OVERVIEW_LEDGER_ROWS,
    OVERVIEW_TRACE_STEPS,
    RESEARCH_NEXT_STEPS,
    RESEARCH_ROUTE,
    RESEARCH_ROUTE_STEP,
    _select_page,
    page_eyebrow,
    page_head,
    research_next_steps,
    research_route,
)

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


#: 自动预热开关。默认**关闭**：冒烟脚本与 UI 测试要能在「不解析 229 页年报」的
#: 前提下跑完，而"应用一启动就解析真实材料"恰好是它们的杀手（见
#: ``scripts/smoke_workbench.py`` 顶部那段说明）。现场想连那一次点击都省掉，
#: 就用 ``FINTRACE_DEMO_PREWARM=1 streamlit run workbench.py`` 启动。
PREWARM_ENV = "FINTRACE_DEMO_PREWARM"
_PREWARM_TRUTHY = {"1", "true", "yes", "on"}


def _prewarm_env_enabled() -> bool:
    return os.environ.get(PREWARM_ENV, "").strip().lower() in _PREWARM_TRUTHY


def demo_prewarm_autostart() -> None:
    """启动时按环境变量预热真实材料（只在本进程内，幂等）。

    必须是**本进程**：预热的是进程内存（``demo_service._DRAFT_STATES``），另起一个
    脚本解析一遍，对正在服务观众的这个进程毫无帮助 —— 这也是这里不用命令行脚本的原因。
    """
    if not _prewarm_env_enabled():
        return
    try:
        from src.cn import demo_service

        if demo_service.demo_material_ready():
            demo_service.prewarm_async()
    except Exception:  # noqa: BLE001 - 预热是加速手段，失败不该挡住工作台
        pass


def demo_prewarm_controls() -> None:
    """侧栏「演示预热」：把真实材料的首次解析挪到上台之前。

    数字一律来自 ``demo_service``，页面不自己估耗时 —— 预热的意义就是把
    ``corrections()`` 那个 ``build_seconds`` 变成 0，估出来的数会让这个判据作废。
    """
    from src.cn import demo_service

    if not demo_service.demo_material_ready():
        return
    state = demo_service.prewarm_state()
    with st.expander("演示预热", expanded=bool(state["running"] or state["error"])):
        if state["running"]:
            st.info(
                f"正在后台解析 {demo_service.DEMO_ANNUAL_PAGES} 页真实年报… "
                f"已 {state['elapsed']:.0f}s。完成后本行会自动变绿（任一次交互即刷新）。"
            )
        elif state["error"]:
            st.error(f"预热未成功：{state['error']}")
        elif state["done"]:
            st.success(
                f"真实材料已就绪（后台用时 {state['seconds']:.0f}s）。"
                "步骤 6+7 现场不再需要等待。"
            )
        else:
            st.caption(
                f"未预热。首次打开「研报纠错」要现解析 {demo_service.DEMO_ANNUAL_PAGES} 页年报。"
            )
        if st.button(
            "预热演示材料",
            key="prewarm_demo_material",
            width="stretch",
            disabled=bool(state["running"]),
            icon=":material/bolt:",
            help="在后台把真实年报解析进本进程内存；不写仓库、不改任何产物。",
        ):
            if demo_service.prewarm_async():
                st.rerun()
            else:
                st.caption("已经在预热了，不用再来一次。")

#: CARD-03 vocabulary rendered in Chinese. Kept in the UI layer so the engine's
#: tokens stay stable for the API, the ledger and the benchmark.

DEMO_CASES = {
    "成功研究：贵州茅台": {
        "snapshot_id": DEMO_SNAPSHOT_ID,
        "expected_allowed": True,
        "summary": "确定性演示快照、完整证据链和同行估值输入允许输出结论；所有数值均明确标记为 illustrative。",
        "next_page": "证据与校验",
    },
    "Validator 阻断：缺少关键估值输入": {
        "snapshot_id": BLOCKED_DEMO_SNAPSHOT_ID,
        "expected_allowed": False,
        "summary": "同一套确定性规则发现总股本证据缺失，因此隐藏估值结论和报告。",
        "next_page": "证据与校验",
    },
}


from workbench.data import (  # noqa: E402  (拆分出的数据层)
    _latest_validated_agent_report,
    _report_candidates,
    _report_matches_snapshot,
    _report_sidecar,
    _trace_view,
    load_research,
    cached_research_catalog,
    cached_research_market,
    cached_research_financials,
    cached_research_financial_trends,
    cached_research_evidence,
    cached_research_validation,
    cached_research_readiness,
    cached_research_valuation,
    cached_research_overview_insights,
    cached_research_display_guardrails,
    cached_research_trace,
)









def open_demo_case(snapshot_label: str, page: str) -> None:
    """Switch the read-only workbench to one reproducible demonstration case."""
    # The sidebar selectbox stores its visible label, not the snapshot ID.
    st.session_state["snapshot_picker"] = snapshot_label
    st.session_state["workbench_page"] = page












def switch_to_local_baseline(snapshot_id: str) -> None:
    """Callback for the offline baseline switcher in the sidebar.

    Streamlit only permits changing a widget's session-state value before that
    widget is instantiated on the rerun.  Button callbacks run in exactly that
    phase, unlike an assignment immediately after ``st.selectbox``.
    """
    local_baseline = service.find_local_baseline_snapshot(snapshot_id)
    service.load_snapshot.cache_clear()
    cached_research_catalog.clear()
    load_research.clear()
    st.cache_data.clear()
    if local_baseline is not None:
        st.session_state["snapshot_picker"] = snapshot_choice_label(local_baseline)
        st.session_state["local_baseline_notice"] = (
            "已切回本地基准版本；本次操作未联网，也没有覆盖任何数据版本。"
        )
    else:
        st.session_state["local_baseline_notice"] = (
            "当前标的没有可切回的同源本地基准版本；已重新载入现有版本，未发起联网请求。"
        )


def HeroSection() -> None:
    """Lead the landing page with product value, not workbench mechanics."""
    st.markdown(
        """<section class="home-hero">
          <div class="home-nav"><div class="home-wordmark"><span>◈</span> FinTrace-CN</div><div class="home-nav-note">可信 AI 金融研究</div></div>
          <div class="home-hero-grid">
            <div>
              <div class="home-eyebrow"><i></i> A-SHARE RESEARCH AGENT</div>
              <h1>可信金融研究 Agent</h1>
              <p>让 AI 生成的每一个金融结论，都拥有可追溯的数据来源和验证过程。</p>
              <div class="value-pills"><span>数据可追溯</span><span>计算可验证</span><span>研究可复现</span></div>
            </div>
            <div class="home-orbit" aria-hidden="true">
              <div class="orbit-core">可信<br>结论</div><div class="orbit-node n1">数据来源</div>
              <div class="orbit-node n2">验证过程</div><div class="orbit-node n3">研究记录</div>
            </div>
          </div>
        </section>""",
        unsafe_allow_html=True,
    )
    st.button(
        "开始研究",
        key="home_start_research",
        type="primary",
        icon=":material/arrow_forward:",
        on_click=_select_page,
        args=("AI Agent 研究",),
    )
    st.caption("仅展示固定版本的 A 股研究快照；不构成投资建议。")


def ProblemSection() -> None:
    """Make the trust problem immediately legible to a first-time visitor."""
    st.markdown(
        """<section class="home-section problem-section">
          <div class="section-kicker">WHY FINTRACE</div>
          <h2>为什么需要 FinTrace？</h2>
          <p class="section-lead">传统 AI 可以生成答案，却未必能说明答案为什么可信。</p>
          <div class="problem-grid">
            <article><b>✕</b><h3>数据来源不可追踪</h3><p>结论无法回到原始数据与研究时点。</p></article>
            <article><b>✕</b><h3>财务计算无法复核</h3><p>关键口径、单位和推导过程容易被忽略。</p></article>
            <article><b>✕</b><h3>AI 可能产生错误结论</h3><p>缺少关键输入时，回答仍可能看似完整。</p></article>
          </div>
        </section>""",
        unsafe_allow_html=True,
    )


def WorkflowSection() -> None:
    """Show the solution as one clear research flow before technical labels."""
    st.markdown(
        """<section class="home-section workflow-section">
          <div class="section-kicker">THE FINTRACE METHOD</div>
          <h2>把 AI 研究放进可验证的流程</h2>
          <p class="section-lead">每一步留下记录；必要的信息不足时，系统会停止结论，而不是补一个答案。</p>
          <div class="workflow-rail">
            <div><em>01</em><strong>数据快照</strong><span>固定研究时点</span></div><i></i>
            <div><em>02</em><strong>证据链</strong><span>绑定来源与依据</span></div><i></i>
            <div><em>03</em><strong>自动验证</strong><span>核验输入与计算</span></div><i></i>
            <div><em>04</em><strong>研究报告</strong><span>交付或自动阻断</span></div>
          </div>
        </section>""",
        unsafe_allow_html=True,
    )


def FeatureCards() -> None:
    """Introduce the durable technical primitives only after their value."""
    st.markdown(
        """<section class="home-section feature-section">
          <div class="section-kicker">CORE CAPABILITIES</div>
          <h2>让可信不是一句承诺</h2>
          <div class="feature-grid">
            <article><div class="feature-number">01</div><h3>Versioned Snapshot</h3><b>版本化数据快照</b><p>固定研究环境，保证不同时间运行结果一致。</p></article>
            <article><div class="feature-number">02</div><h3>Evidence Ledger</h3><b>证据链系统</b><p>每个研究结论绑定数据来源、计算过程和引用依据。</p></article>
            <article><div class="feature-number">03</div><h3>Validator</h3><b>智能验证机制</b><p>发现关键数据缺失时自动阻断错误结论。</p></article>
          </div>
        </section>""",
        unsafe_allow_html=True,
    )


def CaseStudy(catalog: list[dict[str, str]], *, featured: bool = False) -> None:
    """Show a passing and a blocked path without leading with internal IDs."""
    available = {item["id"] for item in catalog}
    labels_by_id = {item["id"]: snapshot_choice_label(item) for item in catalog}
    section_class = "featured-case" if featured else ""
    st.markdown(
        f'''<section class="home-section case-section {section_class}"><div class="section-kicker">RESEARCH IN PRACTICE</div>
        <h2>研究结果，应该经得起追问</h2><p class="section-lead">同一套规则既支持交付，也能在风险出现时及时止步。</p></section>''',
        unsafe_allow_html=True,
    )
    columns = st.columns(2, gap="large")
    for (name, case), column in zip(DEMO_CASES.items(), columns):
        with column:
            exists = case["snapshot_id"] in available
            allowed = False
            if exists:
                validation = cached_research_validation(case["snapshot_id"])
                allowed = bool(validation["conclusion_allowed"])
            passing = exists and allowed
            status = "✓ 验证通过" if passing else "⚠ 自动阻断"
            status_class = "case-pass" if passing else "case-block"
            title = "贵州茅台估值研究" if case["expected_allowed"] else "数据不足案例"
            checklist = (
                "<li>数据完整</li><li>证据完整</li><li>报告生成</li>"
                if passing else "<li>缺少关键估值输入</li><li>系统拒绝生成错误结论</li>"
            )
            st.markdown(
                f'''<article class="case-card {status_class}"><div class="case-top"><span>案例研究</span><b>{status}</b></div>
                <h3>{title}</h3><p>{case["summary"]}</p><ul>{checklist}</ul></article>''',
                unsafe_allow_html=True,
            )
            with st.expander("查看详情", expanded=False):
                if not exists:
                    st.warning("演示快照尚未就绪，无法展示研究详情。")
                else:
                    st.caption("技术详情：本案例由版本化 Snapshot、Evidence Ledger 与 Validator 驱动。")
                    if allowed != bool(case["expected_allowed"]):
                        st.error("演示快照的实际门禁结果与预期不一致，请先运行测试或重新生成快照。")
                    st.button(
                        "进入研究报告" if allowed else "查看阻断原因",
                        key=f"demo_{case['snapshot_id']}",
                        on_click=open_demo_case,
                        args=(labels_by_id[case["snapshot_id"]], case["next_page"]),
                    )


def ArchitectureSection() -> None:
    """Keep the developer architecture discoverable, but deliberately last."""
    st.markdown(
        """<section class="architecture-section"><div class="section-kicker">FOR DEVELOPERS</div>
          <h2>技术架构</h2><p>面向研发团队的可组合研究基础设施。</p>
          <div class="architecture-flow"><span>LLM Agent</span><i>↓</i><span>Research Tools</span><i>↓</i>
          <span>Evidence Ledger</span><i>↓</i><span>Validator</span><i>↓</i><span>Report Generator</span></div>
        </section>""",
        unsafe_allow_html=True,
    )


def demo_cases(catalog: list[dict[str, str]]) -> None:
    """Render the product landing page while preserving existing demo routes."""
    HeroSection()
    CaseStudy(catalog, featured=True)
    ProblemSection()
    WorkflowSection()
    FeatureCards()
    ArchitectureSection()


# Apple-inspired design tokens.  All colors come from the design system
# page; Chinese rendering uses Sarasa Gothic SC when available, falling back
# to system sans-serif so SF Pro / PingFang / Noto resolve natively.
# Editorial design tokens (米白编辑杂志风 × Ghostfolio 排版骨架).
# Warm paper canvas, serif display type, hairline surfaces.  Chinese
# rendering uses Sarasa Gothic SC / Noto Serif when available, falling
# back to system serif/sans so PingFang / Noto resolve natively.
from workbench.styles import APPLE_TOKENS, style  # noqa: E402  (拆分出的视觉层)







def header(snapshot: dict, metadata: dict) -> None:
    profile = snapshot["data"]["profile"]
    source_metadata = snapshot.get("source_metadata") or {}
    raw_dates = [
        str(bar["trade_date"])
        for bar in snapshot.get("data", {}).get("bars", [])
        if bar.get("adjustment") == "RAW"
        and bar.get("trade_date")
        and str(bar["trade_date"]) <= str(snapshot.get("research_as_of", ""))[:10]
    ]
    origin_label = "联网更新版本" if source_metadata.get("refresh") else "本地基准版本"
    latest_raw_close_date = max(raw_dates) if raw_dates else "未覆盖"
    validation = cached_research_validation(snapshot["snapshot_id"])
    readiness = cached_research_readiness(snapshot["snapshot_id"])
    quality_label, quality_color, _, _ = research_quality_copy(validation, readiness)
    quality_class = {"green": "verified", "orange": "warning", "red": "blocked"}[quality_color]
    price = (metadata.get("key_metrics") or {}).get("price")
    price_id = (metadata.get("evidence_ids") or {}).get("price")
    spark_svg = _hero_sparkline_svg(
        snapshot.get("data", {}).get("bars", []), snapshot.get("research_as_of", "")
    )
    price_ev_html = f' <span class="hero-price-ev">{price_id}</span>' if price_id else ""
    if price is not None:
        price_num_html = f'<div class="hero-price-num">¥ {price:,.2f}</div>'
    else:
        price_num_html = '<div class="hero-price-num hero-price-missing">未覆盖</div>'
    spark_html = f'<div class="hero-spark">{spark_svg}</div>' if spark_svg else ""
    st.markdown(
        f'''<div class="hero-shell">
            <div class="hero-kicker"><span class="hero-dot"></span> FINTRACE / CN · AI 金融研究</div>
            <div class="hero-quote">
                <div class="hero-id">
                    <div class="hero-title">{profile['name']} <span>·</span> {snapshot['symbol']}</div>
                    <div class="hero-subtitle">{profile["industry_name"]} <span class="hero-sep">/</span> {profile["currency"]} <span class="hero-sep">/</span> 研究截至 {_display_datetime(snapshot["research_as_of"])}</div>
                </div>
                <div class="hero-card">
                    <div class="hero-price">
                        <div class="hero-price-label">RAW 收盘价{price_ev_html}</div>
                        {price_num_html}
                    </div>
                    {spark_html}
                </div>
            </div>
        </div>''',
        unsafe_allow_html=True,
    )
    status_left, status_right = st.columns([8, 2], vertical_alignment="center")
    with status_left:
        st.markdown(
            f'''<div class="statusbar"><span class="badge {quality_class}">● 研究质量：{quality_label}</span>
            <span class="badge neutral">{origin_label} · 收盘数据截至 {latest_raw_close_date}</span></div>''',
            unsafe_allow_html=True,
        )
    with status_right:
        st.download_button("导出研究信息", json.dumps(metadata, ensure_ascii=False, indent=2), f"{snapshot['symbol']}-research-metadata.json", "application/json", width="stretch")




















def valuation(snapshot: dict, metadata: dict) -> None:
    m = metadata["key_metrics"]
    page_head("同行估值 · 未生成估值产物", "同行估值", "未生成估值产物")
    st.info("当前多标的工作台尚未为每个快照生成同行估值产物，因此不展示或推导同业中位数。")
    rows = [{"指标": "PE", "目标公司": m["market_cap"] / m["ttm_net_profit"] if m["market_cap"] and m["ttm_net_profit"] else None}, {"指标": "PB", "目标公司": m["market_cap"] / m["book_equity"] if m["market_cap"] and m["book_equity"] else None}, {"指标": "PS", "目标公司": m["market_cap"] / m["ttm_revenue"] if m["market_cap"] and m["ttm_revenue"] else None}]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    peer = service.research_peer_valuation(snapshot["snapshot_id"])
    if not peer.get("available"):
        st.warning(f"当前本地快照没有可用同业参照：{_peer_unavailable_message(peer)}。")
        return
    st.markdown(
        '<div class="sechead"><h4>同业参照</h4>'
        '<span class="tag">仅限兼容本地快照</span></div>',
        unsafe_allow_html=True,
    )
    reference_rows = []
    for name, value in peer["multiples"].items():
        median = value.get("median")
        if median is None:
            continue
        target_value = next((item["目标公司"] for item in rows if item["指标"] == name), None)
        comparison = "数据不足" if target_value is None else "高于同业中位数" if target_value > median else "低于同业中位数" if target_value < median else "接近同业中位数"
        reference_rows.append({"指标": name, "目标公司": target_value, "同业中位数": median, "对比": comparison, "中位数对应价格": value.get("implied_price"), "样本置信度": value.get("confidence")})
    st.dataframe(pd.DataFrame(reference_rows), width="stretch", hide_index=True)
    peers = "、".join(peer["peer_names"].values())
    low_confidence = "peer_count_below_4_low_confidence" in peer["validation"].get("warnings", [])
    note = "样本少于 4 家，仅作低置信度参考。" if low_confidence else "样本数达到基础可比要求，但不构成投资建议。"
    st.caption(f"已纳入 {peer['peer_count']} 家可比公司：{peers}。{note} 同业仅按同一行业、相近快照日期和 TTM 口径筛选。")


_PEER_UNAVAILABLE_LABELS = {
    "industry_not_classified": "该股票尚未配置申万一级行业，因此无法确定同行",
    "target_snapshot_missing_peer_inputs": "快照缺少可用的收盘价、总股本或财报期间",
}




















































@st.fragment(run_every="10s")




















@st.fragment(run_every="3s")





















def main() -> None:
    style()
    if not service_contract_ready():
        return
    demo_prewarm_autostart()
    account_topbar()
    catalog = sorted(
        cached_research_catalog(),
        key=lambda item: (str(item.get("research_as_of", "")), str(item.get("id", ""))),
        reverse=True,
    )
    with st.sidebar:
        st.markdown(
            '<div class="brand-block"><div class="brand">◈ FINTRACE / CN</div><div class="brand-sub">A-SHARE RESEARCH OS <span>·</span> LOCAL SNAPSHOTS</div></div>',
            unsafe_allow_html=True,
        )
        choices = {snapshot_choice_label(item): item["id"] for item in catalog}
        # Keep local reload, online refresh and version selection in one visual
        # group.  They all answer the same user question: which snapshot is
        # the research workspace currently using?
        with st.expander("快照管理", expanded=True):
            autoselect_id = st.session_state.pop("online_refresh_autoselect", None)
            if autoselect_id:
                labels_by_snapshot_id = {item["id"]: snapshot_choice_label(item) for item in catalog}
                if autoselect_id in labels_by_snapshot_id:
                    st.session_state["snapshot_picker"] = labels_by_snapshot_id[autoselect_id]

            if st.session_state.get("snapshot_picker") not in choices:
                st.session_state.pop("snapshot_picker", None)
            selected_label = st.selectbox(
                "当前研究版本",
                list(choices),
                key="snapshot_picker",
                format_func=snapshot_picker_label,
            )
            selected_item = next(item for item in catalog if item["id"] == choices[selected_label])
            selected_origin = (
                "联网更新版本" if selected_item.get("snapshot_origin") == "online_refresh" else "本地基准版本"
            )
            selected_close_date = selected_item.get("latest_raw_close_date") or "未覆盖"
            st.caption(
                f"当前：{selected_origin} · 收盘数据截至 {selected_close_date} · "
                f"研究截至 {str(selected_item.get('research_as_of', ''))[:10]}"
            )
            st.button(
                "切回本地基准",
                key="refresh_snapshot_catalog",
                width="stretch",
                icon=":material/history:",
                on_click=switch_to_local_baseline,
                args=(choices[selected_label],),
            )
            # The detailed network controls stay available without making the
            # ordinary sidebar state a long form.
            with st.popover("联网更新", use_container_width=True):
                st.caption("仅更新最新 RAW 收盘价；成功后自动创建新版本。")
                online_options = online_refresh_symbols(catalog)
                if not online_options:
                    st.info("暂无可更新的标的。")
                else:
                    online_label = st.selectbox("更新标的", list(online_options), key="online_refresh_symbol")
                    online_bars_only = st.checkbox(
                        "仅更新收盘价（复用已披露财务）", value=True, key="online_refresh_bars_only",
                        help="勾选时只拉取最新 RAW 日线收盘；财务仍使用截至研究日已披露的数据。",
                    )
                    if st.button("获取最新收盘价", key="refresh_snapshot_online", width="stretch", icon=":material/cloud_download:"):
                        with st.spinner("正在联网获取最新收盘行情…"):
                            try:
                                outcome = service.refresh_snapshot(
                                    online_options[online_label], bars_only=online_bars_only,
                                )
                            except Exception as refresh_exc:  # 结构化上报，不静默吞掉
                                outcome = {
                                    "refresh_status": "failed", "reason_code": "unexpected_error",
                                    "message": f"刷新调用异常：{type(refresh_exc).__name__}: {refresh_exc}",
                                    "retryable": False, "current_snapshot": None,
                                }
                        severity, notice_text = describe_refresh_outcome(outcome)
                        st.session_state["online_refresh_notice"] = {
                            "symbol": outcome.get("symbol") or online_options[online_label],
                            "severity": severity,
                            "text": notice_text,
                        }
                        if outcome.get("refresh_status") == "succeeded" and outcome.get("snapshot_id"):
                            service.load_snapshot.cache_clear()
                            cached_research_catalog.clear()
                            load_research.clear()
                            st.cache_data.clear()
                            st.session_state["online_refresh_autoselect"] = outcome["snapshot_id"]
                        st.rerun()

            online_notice = st.session_state.pop("online_refresh_notice", None)
            if online_notice:
                severity, notice_text = scoped_refresh_notice(
                    online_notice, current_symbol=selected_item["symbol"]
                )
                {"success": st.success, "info": st.info,
                 "warning": st.warning, "error": st.error}[severity](notice_text)
            local_baseline_notice = st.session_state.pop("local_baseline_notice", None)
            if local_baseline_notice:
                st.info(local_baseline_notice)
            st.button(
                "查看研究总览",
                key="open_selected_snapshot",
                width="stretch",
                icon=":material/visibility:",
                on_click=_select_page,
                args=("研究总览",),
            )
        page = sidebar_navigation()
        demo_prewarm_controls()
        with st.expander("怎么判断有没有问题", expanded=False):
            st.markdown(
                """<div class="sidebar-guide">
                <div class="guide-title">先看颜色，再看原因</div>
                <div class="guide-row"><span class="guide-dot guide-green"></span><b>绿色 / 通过</b><span>可以继续阅读和交付。</span></div>
                <div class="guide-row"><span class="guide-dot guide-yellow"></span><b>黄色 / 警告</b><span>数据可读，但不要形成强结论。</span></div>
                <div class="guide-row"><span class="guide-dot guide-red"></span><b>红色 / 阻断</b><span>关键输入不足，估值或报告不能使用。</span></div>
                <hr>
                <div class="guide-note"><b>可选字段缺失</b>：例如 EBIT、EBITDA、FCF，不影响当前核心估值。</div>
                <div class="guide-note"><b>核心字段缺失</b>：例如收入、归母净利润、总股本，会影响结论，需要处理。</div>
                <div class="guide-note"><b>未来披露</b>：晚于研究截止时间的数据，系统会自动排除。</div>
                </div>""",
                unsafe_allow_html=True,
            )
        st.divider()
        st.caption("RESEARCH TERMINAL v0.3 · 多快照 · 只读工作台")
    if page == "案例演示":
        demo_cases(catalog)
        return
    if page == "AI Agent 研究":
        agent_research(choices[selected_label])
        return
    if page == "文档智能":
        documents()
        return
    if page == "财务分析":
        financial_analysis()
        return
    if page == "每日复盘":
        daily_review()
        return
    if _DEMO_IMPORT_ERROR:
        st.warning(f"CARD-15 Demo 页面未能挂载：{_DEMO_IMPORT_ERROR}")
    if page in _DEMO_RENDER:
        # Demo 页面自带语料选择器，不走快照选择器 —— 它们分析的是文档与 run，
        # 不是行情快照。所以在这里早返回，不调用 load_research。
        _DEMO_RENDER[page]()
        return
    snapshot, metadata = load_research(choices[selected_label])
    if page == "研究总览":
        # 总览的 eyebrow 说清这是"一页式研究志"，与各子页的 eyebrow 同一节奏。
        page_eyebrow("研究总览 · A股研究志")
    header(snapshot, metadata)
    # 研究总览 把研究路径排在估值读数之后（对齐 D 版排版），所以其路径栏由
    # overview() 自己渲染；其它页面第一屏仍是「研究路径 + 跨模块入口」。
    if page != "研究总览":
        research_route(page)
        research_next_steps(page)
    {"研究总览": lambda: overview(snapshot, metadata), "市场与行情": lambda: market(snapshot), "财务表现": lambda: financials(snapshot), "同行估值": lambda: valuation_safe(snapshot, metadata), "证据与校验": lambda: evidence(snapshot, metadata), "Agent 执行轨迹": lambda: trace(snapshot), "研究报告": lambda: report(snapshot), "研究任务": tasks, "评测与消融": evaluations}[page]()


if __name__ == "__main__":
    main()

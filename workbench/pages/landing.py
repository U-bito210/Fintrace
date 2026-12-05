"""案例演示首页（从 workbench.py 迁出，函数体逐字未改）。

Hero / Problem / Workflow / FeatureCards / CaseStudy / Architecture 六段加 demo_cases
组成"案例演示"页；它们只读目录与校验状态，不写任何东西。
"""

from __future__ import annotations

import streamlit as st

from src.cn.demo_data import BLOCKED_DEMO_SNAPSHOT_ID, DEMO_SNAPSHOT_ID

from workbench.data import cached_research_validation
from workbench.present import snapshot_choice_label
from workbench.ui import _select_page

__all__ = ["HeroSection", "demo_cases", "open_demo_case"]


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


def open_demo_case(snapshot_label: str, page: str) -> None:
    """Switch the read-only workbench to one reproducible demonstration case."""
    # The sidebar selectbox stores its visible label, not the snapshot ID.
    st.session_state["snapshot_picker"] = snapshot_label
    st.session_state["workbench_page"] = page

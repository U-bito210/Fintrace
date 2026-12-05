"""财务分析页（从 workbench.py 迁出，函数体逐字未改）。

页面与它专用的 6 个 _analysis_* 助手、2 张标签表一起迁出；这些名字在入口之外没有别的
使用者，放在页面模块里比留在入口更清楚。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.cn import document_service

from workbench.present import _analysis_picker_order
from workbench.ui import page_head


_COMPARISON_LABELS = {"yoy": "同比", "qoq": "环比", "level": "水平值", "none": "—"}

_SEMANTIC_LABELS = {
    "normal": "正常（可出百分比）",
    "turnaround": "扭亏为盈（只给绝对变动）",
    "to_loss": "由盈转亏（只给绝对变动）",
    "loss_widening": "亏损扩大（只给绝对变动）",
    "loss_narrowing": "亏损收窄（只给绝对变动）",
    "not_computable": "不可计算",
}


def financial_analysis() -> None:
    """CARD-03：指标表（每行可展开公式与输入证据）+ 诊断信号徽章。

    The page owns no arithmetic. Every number it renders is either a level the
    engine produced or a comparison the engine recorded, and the expandable
    detail is the *registry's* formula + operands + its own re-derived value.
    """
    page_head("财务分析 · 确定性引擎产出", "财务分析 · 指标与诊断信号", "CARD-02 → 计算注册表")
    st.caption(
        "全部数值由确定性引擎产出（CARD-02 规范化事实 → 计算注册表），不是模型输出。"
        "每一行都可展开公式、输入证据 id 与引擎重算值；亏损基期的同比只给绝对变动，"
        "缺失输入登记在「未产出」中，绝不插值或替代。"
    )
    listing = document_service.list_documents()
    if not listing["items"]:
        st.info(
            "尚未注册任何文档。可在项目根目录运行 `python scripts/bootstrap_documents.py` "
            "载入随仓库提供的合成语料，或用 `ingest_cn_document` 工具摄入真实年报 PDF。"
        )
        return

    labels: dict[str, str] = {}
    for item in _analysis_picker_order(listing["items"]):
        flags = [item["status"]] if item["status"] != "ok" else []
        if item["suspected_injection"]:
            flags.append("疑似注入")
        suffix = f" · {'/'.join(flags)}" if flags else ""
        labels[f"{item['filename']}{suffix}"] = item["document_id"]
    picked = st.selectbox("已注册文档", list(labels), key="analysis_document_picker")
    document_id = labels[picked]
    if st.session_state.get("analysis_fact_document") != document_id:
        st.session_state["analysis_fact_document"] = document_id
        st.session_state.pop("analysis_metric_row", None)

    try:
        payload = document_service.document_analysis(document_id)
    except KeyError as exc:
        st.error(f"无法分析该文档：{exc}")
        return

    top = st.columns(5)
    top[0].metric("报告期", payload["report_period"] or "—")
    top[1].metric("口径", payload["scope"] or "—")
    top[2].metric("指标数", payload["metric_count"])
    top[3].metric("缺失（阻断）", sum(1 for row in payload["missing"] if row["blocking"]))
    top[4].metric("数据完整", "是" if payload["data_complete"] else "否")

    _analysis_comparability(payload)

    if payload["validation_errors"]:
        st.error(
            "计算复核未通过，以下记录无法重算，结论不应采信：\n\n"
            + "\n".join(f"- {item}" for item in payload["validation_errors"])
        )
    elif not payload["metrics"]:
        st.warning(
            "该文档产不出任何指标：没有形成可计算的报表结构"
            "（缺单位声明、期间语义不可判定，或事实不在标准指标字典内）。"
        )
    elif not payload["data_complete"]:
        st.warning("部分指标因缺失输入未产出；已产出的指标仍然可逐行复核。")

    _analysis_signals(payload["signals"])

    if payload["metrics"]:
        left, right = st.columns([1.35, 1])
        with left:
            st.markdown(
                '<div class="sechead"><h4>指标表</h4>'
                '<span class="tag">点击行查看计算过程</span></div>',
                unsafe_allow_html=True,
            )
            frame = pd.DataFrame([_analysis_row(row) for row in payload["metrics"]])
            event = st.dataframe(
                frame, width="stretch", hide_index=True, height=430, on_select="rerun",
                selection_mode="single-row", key=f"analysis_metrics_{document_id}",
            )
            if event.selection.rows:
                st.session_state["analysis_metric_row"] = event.selection.rows[0]
            selected = st.session_state.get("analysis_metric_row")
        with right:
            st.markdown(
                '<div class="sechead"><h4>计算过程</h4>'
                '<span class="tag">公式 · 输入证据 · 引擎重算</span></div>',
                unsafe_allow_html=True,
            )
            _analysis_calculation(payload["metrics"], st.session_state.get("analysis_metric_row"))

    _analysis_gaps(payload)
    _analysis_warnings(payload)


def _analysis_comparability(payload: dict) -> None:
    """CARD-04 §14：可比性警告横幅（可展开到公告/页/期间/决策）。

    The banner is deliberately the *first* thing under the summary counters,
    because everything below it — including the percentage column — has to be
    read in its light. It renders three states and never conflates them:

    * a decision (横幅 + 可展开的依据);
    * detected-but-no-signal (一条 caption，说明"未命中 ≠ 不存在");
    * not assessed (no CARD-04 payload at all) — shown, not hidden.
    """
    signals = payload.get("scope_signals") or []
    banner = payload.get("comparability_banner")
    if banner is None:
        if payload.get("comparability") is None:
            st.caption(
                "可比性：CARD-04 未命中任何会计口径/重述规则 —— 这是"
                "『未匹配到种子关键词表与表格版本列』，不等于文档不存在口径变化；"
                "覆盖范围见 `src/cn/analysis/scope_signals.detection_coverage()`。"
            )
        return

    decision = banner["decision"]
    headline = (
        f"可比性警告 · {banner['decision_label']}（{decision}）：{banner['message']}"
    )
    if decision == "block_yoy":
        st.error(headline)
    else:
        st.warning(headline)

    with st.expander("展开：哪个公告、哪一页、影响哪些期间、系统做了什么决策", expanded=False):
        st.write({
            "文档": payload.get("filename") or payload.get("document_id"),
            "文档类型": payload.get("document_type") or "—",
            "决策": f"{banner['decision_label']}（{decision}）",
            "受影响期间": "、".join(banner["periods_affected"]) or "文档未指明具体期间",
            "涉及页面": "、".join(f"第 {page} 页" for page in banner["pages"]) or "不可定位",
            "信号类型": "、".join(banner["signal_types"]) or "—",
        })
        st.caption(
            "决策由确定性规则表得出（`scope_signals.DECISION_RULES`，多信号取最严），"
            "模型不参与判定。"
            + (
                "本次未输出任何同比百分比：水平值仍然展示，因为它们是事实；"
                "但两端不可比时给出百分比即为误算。"
                if banner["blocked"]
                else "比较值已按该决策取调整后/重述后版本。"
            )
        )

        st.markdown("###### 信号明细与证据")
        for index, signal in enumerate(signals):
            pages = "、".join(f"第 {page} 页" for page in signal["pages"]) or "不可定位"
            st.write(
                f"**{index + 1}. {signal['label']}** · {signal['decision_label']} · "
                f"严重度 {signal['severity']} · 页 {pages} · 规则 `{signal['detector_rule']}`"
            )
            st.caption(
                f"来源面：{'、'.join(signal['surfaces']) or '—'} ｜ "
                f"影响期间：{'、'.join(signal['periods_affected']) or '文档未指明'} ｜ "
                f"调整后数据可得：{'是' if signal['adjusted_data_available'] else '否'}"
            )
            st.caption(f"原文：{signal['detail']}")
            evidence = signal["evidence"]
            if not evidence:
                st.caption("该信号未绑定证据 —— 不应出现，请核对 `validation_errors`。")
                continue
            for item in evidence:
                page_label = f"第 {item['page']} 页" if item["page"] else "无页码"
                locatable = "可定位" if item["jumpable"] else "不可定位（已失效）"
                st.caption(f"· `{item['fact_id']}` {page_label} · {locatable}")

def _analysis_row(row: dict) -> dict:
    """Flatten one metric payload for the table (display only, no arithmetic)."""
    return {
        "指标": row["label"] or row["metric"],
        "期间": row["period_key"] or "—",
        "口径": row["period_basis"] or "—",
        "数值": row["value"],
        "单位": row["unit"],
        "比较": _COMPARISON_LABELS.get(row["comparison"] or "", row["comparison"] or "—"),
        "语义": _SEMANTIC_LABELS.get(row["comparison_semantic"] or "", "—"),
        "绝对变动": row["delta_abs"],
        "变动%": row["delta_pct"],
        "备注": row["note"] or "—",
    }

def _analysis_signals(signals: list[dict]) -> None:
    """Diagnostic signals as badges, each expandable to its triggering numbers."""
    st.markdown("##### 诊断信号")
    if not signals:
        st.caption("本次分析未触发任何诊断信号（信号只表达背离，不表达因果）。")
        return
    for signal in signals:
        badge, detail = st.columns([0.28, 0.72])
        with badge:
            st.badge(signal["label"], color="orange")
        with detail:
            st.write(signal["detail"])
        with st.expander(f"触发依据 · {signal['signal_id']}", expanded=False):
            st.write({
                "期间": "、".join(signal["periods"]) or "—",
                "阈值": signal["threshold"],
                "观测值": signal["observed"],
            })
            st.caption(
                "指标计算记录："
                + ("、".join(signal["metric_calculation_ids"]) or "—")
            )
            st.caption(
                "信号只说明数值出现背离，需要进一步核查；报告不得把它写成确定因果，"
                "因果表述必须另有独立证据。"
            )

def _analysis_calculation(metrics: list[dict], index: int | None) -> None:
    if not metrics:
        return
    if index is None or index >= len(metrics):
        st.info("点击左侧任一指标行，这里显示公式、输入证据与引擎重算值。")
        return
    row = metrics[index]
    calculation = row.get("calculation")
    st.write({
        "指标": row["label"], "期间": row["period_key"], "口径": row["period_basis"],
        "数值": row["value"], "单位": row["unit"],
    })
    if not calculation:
        st.caption("该行是水平值，没有记录计算过程。")
        return
    st.code(calculation["formula"], language="text")
    st.write({
        "运算": calculation["operation"], "记录数值": calculation["value"],
        "引擎重算": calculation["recalculated"],
        "口径": calculation["period_basis"], "来源": calculation["source"],
        "计算 id": row["calculation_id"],
    })
    st.dataframe(
        pd.DataFrame([{
            "输入类型": {"evidence": "证据", "calculation": "中间计算", "constant": "公式常量"}.get(
                operand["kind"], operand["kind"]
            ),
            "输入 id": operand["id"],
            "数值": operand["value"],
            "说明": operand["label"] or "—",
        } for operand in calculation["operands"]]),
        width="stretch", hide_index=True,
    )
    if calculation.get("note"):
        st.caption(calculation["note"])
    if row.get("note"):
        st.caption(f"口径说明：{row['note']}")

def _analysis_gaps(payload: dict) -> None:
    """Missing metrics, split by *why* they are missing."""
    blocking = [row for row in payload["missing"] if row["blocking"]]
    not_applicable = [row for row in payload["missing"] if not row["blocking"]]
    if not payload["missing"]:
        return
    with st.expander(
        f"未产出的指标（阻断 {len(blocking)} · 不适用 {len(not_applicable)}）", expanded=False
    ):
        if blocking:
            st.markdown("**缺失输入（阻断，使 data_complete=False）**")
            st.dataframe(
                pd.DataFrame([{
                    "指标": row["metric"], "期间": row["period_key"] or "—",
                    "需要输入": "、".join(row["required_inputs"]) or "—", "原因": row["reason"],
                } for row in blocking]),
                width="stretch", hide_index=True,
            )
        if not_applicable:
            st.markdown("**结构性不适用（不阻断）**")
            st.dataframe(
                pd.DataFrame([{
                    "指标": row["metric"], "期间": row["period_key"] or "—", "原因": row["reason"],
                } for row in not_applicable]),
                width="stretch", hide_index=True,
            )

def _analysis_warnings(payload: dict) -> None:
    messages = list(payload["warnings"]) + list(payload["normalization_warnings"])
    if not messages:
        return
    with st.expander(f"警告与口径提示（{len(messages)}）", expanded=False):
        for message in messages:
            st.caption(f"· {message}")
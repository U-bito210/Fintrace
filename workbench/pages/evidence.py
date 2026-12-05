"""证据与校验页（从 workbench.py 迁出，函数体逐字未改）。

依赖：``workbench.data`` 的三个缓存视图、``workbench.ui`` 的页头与账本片段、
``workbench.present`` 的质量文案。不反向 import 入口脚本。
"""

from __future__ import annotations

import json

import streamlit as st

from workbench.data import (
    cached_research_evidence,
    cached_research_readiness,
    cached_research_validation,
)
from workbench.present import dependency_graph_dot, research_quality_copy, validation_check_copy
from workbench.ui import (
    EVIDENCE_STATUS_LABELS,
    EVIDENCE_TABLE_ROWS,
    _ledger_table_html,
    page_head,
)


def evidence(snapshot: dict, metadata: dict) -> None:
    evidence_result = cached_research_evidence(snapshot["snapshot_id"])
    page_head(
        "证据与校验 · Evidence Ledger",
        "数据依据与检查",
        f"EVIDENCE LEDGER · {len(evidence_result['records'])} 条",
    )
    validation = cached_research_validation(snapshot["snapshot_id"])
    readiness = cached_research_readiness(snapshot["snapshot_id"])
    records = evidence_result["records"]
    checks = validation.get("checks", [])
    status_labels = {"pass": "通过", "warning": "需要关注", "blocked": "数据不足"}
    quality_label, _, quality_reason, _ = research_quality_copy(validation, readiness)
    passed_count = sum(check.get("status") == "pass" for check in checks)
    attention_count = sum(check.get("status") != "pass" for check in checks)
    summary_columns = st.columns(4)
    summary_columns[0].metric("研究质量", quality_label)
    summary_columns[1].metric("数据依据", f"{len(records)} 项")
    summary_columns[2].metric("数据检查", f"{passed_count} 项通过")
    summary_columns[3].metric("需要关注", f"{attention_count} 项")
    st.caption(f"研究质量说明：{quality_reason}")
    attention = [check for check in checks if check.get("status") != "pass"]
    if attention:
        with st.container(border=True):
            st.markdown(
                '<div class="sechead"><h4>当前需要关注</h4>'
                '<span class="tag">VALIDATOR · 非通过项</span></div>',
                unsafe_allow_html=True,
            )
            for check in attention:
                label = status_labels.get(check.get("status"), "未测量")
                st.markdown(
                    f"**{check.get('label', check.get('code', '检查项'))} · {label}**："
                    f"{validation_check_copy(check)}"
                )
                if check.get("remediation"):
                    st.caption(f"处理建议：{check['remediation']}")
    else:
        st.success("当前没有待处理的校验项；可以继续查看证据明细和计算依赖。")
    filter_left, filter_middle, filter_right = st.columns([1, 1, 2])
    with filter_left:
        kind_filter = st.selectbox(
            "证据类型", ["全部", "事实", "计算"],
            key=f"evidence_kind_filter_{snapshot['snapshot_id']}",
        )
    with filter_middle:
        status_options = ["全部"] + sorted({str(item.get("status", "")) for item in records})
        status_filter = st.selectbox(
            "证据状态", status_options,
            key=f"evidence_status_filter_{snapshot['snapshot_id']}",
        )
    with filter_right:
        metric_filter = st.text_input(
            "指标筛选", placeholder="例如 revenue、market_cap、net_profit",
            key=f"evidence_metric_filter_{snapshot['snapshot_id']}",
        ).strip().lower()
    filtered_records = [
        item for item in records
        if (kind_filter == "全部" or ("计算" if item["kind"] == "calculation" else "事实") == kind_filter)
        and (status_filter == "全部" or str(item.get("status", "")) == status_filter)
        and (not metric_filter or metric_filter in str(item.get("metric", "")).lower())
    ]
    st.caption(f"当前显示 {len(filtered_records)} / {len(records)} 条证据记录。")
    rows = [{
        "Evidence ID": item["evidence_id"], "类型": "计算" if item["kind"] == "calculation" else "事实",
        "指标": item["metric"], "数值": item["value"], "单位": item["unit"],
        "期间": item.get("period") or "—", "截止": item.get("published_at") or "—",
        "来源": item["provider"],
        "状态": EVIDENCE_STATUS_LABELS.get(item["status"], item["status"]),
    } for item in filtered_records]
    if not rows:
        st.info("当前筛选条件没有匹配的证据记录；未隐藏原始数据，可清空筛选后继续查看。")
        picked_id = None
    else:
        shown_rows = rows[:EVIDENCE_TABLE_ROWS]
        st.markdown(_ledger_table_html(shown_rows), unsafe_allow_html=True)
        if len(rows) > len(shown_rows):
            st.caption(
                f"上表列出前 {len(shown_rows)} / {len(rows)} 条；更后面的记录请收紧筛选，"
                "或用下方 JSON 导出查看全部。"
            )
        # The dense table is read-only (same grammar as the overview ledger);
        # row selection moves to a compact picker so the detail panel keeps its
        # single entry point.  An id set elsewhere (e.g. an overview KPI chip)
        # wins and syncs the picker whenever it is visible here.
        ids_shown = [row["Evidence ID"] for row in shown_rows]
        picker_key = f"evidence_detail_picker_{snapshot['snapshot_id']}"
        incoming = st.session_state.get("selected_evidence_id")
        if incoming in ids_shown:
            st.session_state[picker_key] = incoming
        row_by_id = {row["Evidence ID"]: row for row in shown_rows}

        def _picker_label(evidence_id_value: str) -> str:
            row = row_by_id.get(evidence_id_value, {})
            return f"{evidence_id_value} · {row.get('指标', '')} · {row.get('期间', '')}"

        picked_id = st.selectbox("选择证据查看详情", ids_shown, format_func=_picker_label, key=picker_key)
        st.session_state["selected_evidence_id"] = picked_id
    selected = next((item for item in filtered_records if item["evidence_id"] == picked_id), None)
    if selected is not None:
        with st.container(border=True):
            st.markdown(f"#### 证据详情 · `{selected['evidence_id']}`")
            detail_left, detail_right = st.columns(2)
            detail_left.write({
                "类型": selected["kind"], "指标": selected["metric"], "数值": selected["value"],
                "单位": selected["unit"], "期间": selected.get("period"), "来源": selected["provider"],
            })
            detail_right.write({
                "字段路径": selected.get("field_path"), "运算": selected.get("operation"),
                "依赖 Evidence IDs": selected.get("input_ids", []), "披露时间": selected.get("published_at"),
            })
    elif picked_id is None:
        st.info("清空筛选后，在上方台账选择证据查看字段路径或计算依赖；也可从研究总览点击关键指标证据。")
    else:
        st.info("在上方选择一条证据，查看字段路径或计算依赖；也可从研究总览点击关键指标证据。")
    validation_export = {
        "snapshot_id": snapshot["snapshot_id"],
        "research_as_of": validation["research_as_of"],
        "provider": snapshot.get("provider", "snapshot"),
        "validation": validation,
        "evidence_records": records,
        "dependency_graph": evidence_result["dependency_graph"],
    }
    st.download_button(
        "下载全部证据与校验材料（JSON）",
        json.dumps(validation_export, ensure_ascii=False, indent=2),
        f"{snapshot['symbol']}_evidence_validation.json",
        "application/json",
        icon=":material/download:",
    )
    if validation["status"] == "blocked":
        st.error("当前存在关键缺口，系统不会输出确定性结论或研究报告。请按下方阻断项补齐数据后重跑。")
    elif validation["status"] == "warning":
        st.warning("基础证据和关键输入已通过；当前可阅读全部已验证材料与生成基础研究报告。黄色项表示研究范围受限，例如不能据此给出同行估值结论，并不等于已展示的事实数据不可信。")
    else:
        st.success("该快照的证据、关键输入和研究范围均满足当前研究要求，可生成完整研究交付。")

    left, right = st.columns(2)
    with left:
        st.markdown(
            '<div class="sechead"><h4>计算依赖</h4>'
            '<span class="tag">DEPENDENCY · 计算项</span></div>',
            unsafe_allow_html=True,
        )
        graph = evidence_result["dependency_graph"]
        if graph["edges"]:
            st.graphviz_chart(dependency_graph_dot(graph))
        else:
            st.info("当前证据集中没有计算依赖关系。")
    with right:
        st.markdown(
            '<div class="sechead"><h4>数据检查详情</h4>'
            '<span class="tag">VALIDATOR · 逐项</span></div>',
            unsafe_allow_html=True,
        )
        for check in validation["checks"]:
            if check["status"] == "pass":
                message = f"**{check['label']}** — 已通过：{validation_check_copy(check)}"
            elif check["status"] == "warning":
                message = (
                    f"**{check['label']}** — 需要关注：{validation_check_copy(check)}\n\n"
                    f"当前影响：不阻断已验证事实和基础报告；涉及该项的扩展结论会降级或不展示。\n\n"
                    f"如需扩展范围：{check['remediation']}"
                )
            else:
                message = (
                    f"**{check['label']}** — 数据不足：{validation_check_copy(check)}\n\n"
                    f"需要处理：{check['remediation']}"
                )
            if check["status"] == "pass":
                st.success(message)
            elif check["status"] == "warning":
                st.warning(message)
            else:
                st.error(message)
        st.caption(f"当前数据版本的研究截止时间：{validation['research_as_of']}")

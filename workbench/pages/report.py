"""研究报告页（从 workbench.py 迁出，函数体逐字未改）。"""

from __future__ import annotations

import json
from html import escape

import streamlit as st

from workbench.data import _latest_validated_agent_report, _report_candidates, _report_sidecar
from workbench.present import _report_toc_html
from workbench.ui import page_head


def report(snapshot: dict) -> None:
    agent_report = _latest_validated_agent_report(snapshot["snapshot_id"])
    candidates = _report_candidates(snapshot)
    page_head(
        "研究报告 · 版本化交付工件",
        "中文研究报告",
        "真实 Agent 报告" if agent_report else f"本地工件 {len(candidates)} 份" if candidates else "尚未生成",
    )
    if agent_report:
        task_id = agent_report["id"]
        answer = str(agent_report["answer"])
        st.markdown(
            '<div class="statusbar">'
            '<span class="badge verified">● Agent 生成 · Validator 校验通过</span>'
            f'<span class="badge snapshot">任务 {escape(str(task_id))}</span>'
            f'<span class="badge neutral">模型 {escape(str(agent_report.get("model_name") or "未记录"))}</span>'
            f'<span class="badge neutral">研究截至 {escape(str(agent_report.get("research_as_of") or "未记录"))}</span>'
            "</div>",
            unsafe_allow_html=True,
        )
        toc_col, doc_col = st.columns([1, 3.4])
        with toc_col:
            st.markdown(_report_toc_html(answer), unsafe_allow_html=True)
            st.download_button(
                "下载 Agent 研究报告",
                data=answer,
                file_name=f"{snapshot['symbol']}_{snapshot['snapshot_id']}_agent_report.md",
                mime="text/markdown",
                key=f"download_agent_report_{task_id}",
                width="stretch",
            )
        with doc_col:
            with st.container(border=True):
                st.markdown(answer)
    if not candidates and not agent_report:
        st.info("该快照尚未生成独立研究报告。请使用受控离线研究流程生成后再查看。")
        return
    if not candidates:
        return
    if agent_report and candidates:
        st.divider()
        st.caption("以下是同一快照的独立离线研究报告。")
    labels = {path.name: path for path in candidates}
    selected_name = st.selectbox(
        "报告版本", list(labels), key=f"report_picker_{snapshot['snapshot_id']}"
    )
    report_path = labels[selected_name]
    report_text = report_path.read_text(encoding="utf-8")
    metadata_path = _report_sidecar(report_path, str(snapshot["snapshot_id"]))
    peer_path = report_path.with_suffix(".peer_valuation.json")
    report_metadata = None
    if metadata_path is not None and metadata_path.exists():
        try:
            report_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            report_metadata = None
    report_validation = (report_metadata or {}).get("validation", {})
    peer_metadata = (report_metadata or {}).get("peer_valuation", {})
    report_status = "通过" if report_validation.get("valid") else "未验证" if report_metadata else "未登记"
    peer_status = (
        f"{peer_metadata.get('peer_count', 0)} 家"
        if peer_metadata.get("available") else "不可用"
    )
    st.markdown(
        '<div class="statusbar">'
        f'<span class="badge {"verified" if report_status == "通过" else "warning"}">● 报告校验 {report_status}</span>'
        f'<span class="badge neutral">同行样本 {escape(peer_status)}</span>'
        f'<span class="badge neutral">Metadata {"已生成" if metadata_path is not None else "缺失"}</span>'
        f'<span class="badge neutral">同行 JSON {"已生成" if peer_path.exists() else "缺失"}</span>'
        f'<span class="badge snapshot">{escape(report_path.name)}</span>'
        "</div>",
        unsafe_allow_html=True,
    )
    toc_col, doc_col = st.columns([1, 3.4])
    with toc_col:
        st.markdown(_report_toc_html(report_text), unsafe_allow_html=True)
        st.download_button("下载 Markdown 报告", report_text, report_path.name, "text/markdown", width="stretch")
        if metadata_path is not None and metadata_path.exists():
            st.download_button(
                "下载报告 metadata",
                metadata_path.read_text(encoding="utf-8"),
                metadata_path.name,
                "application/json",
                width="stretch",
            )
        if peer_path.exists():
            st.download_button(
                "下载同行估值 JSON",
                peer_path.read_text(encoding="utf-8"),
                peer_path.name,
                "application/json",
                width="stretch",
            )
    with doc_col:
        with st.container(border=True):
            st.markdown(report_text)
    with st.expander("查看原始 Markdown", expanded=False):
        st.text_area("只读报告源文本", report_text, height=560, disabled=True)

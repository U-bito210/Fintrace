"""文档智能页（从 workbench.py 迁出，函数体逐字未改）。

页面与它专用的 _document_source_actions 一起迁出；_show_usable_document 是页面内的
嵌套函数，随页面一起走。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.cn import document_service

from workbench.ui import page_head


def documents() -> None:
    """CARD-01 反向跳转：报告数字 → document_id → 原始 PDF 页（bbox 高亮）。"""
    page_head("文档智能 · 报告数字 → 原始 PDF 页", "文档智能", "反向跳转 · bbox 高亮")
    st.caption(
        "每一行都来自真实解析坐标（页码 + bbox），界面不重新推导、不猜测数值。"
        "点击左侧任一数字行，右侧跳转到它所在的原始页面并高亮该单元格。"
    )
    listing = document_service.list_documents()
    if not listing["items"]:
        st.info(
            "尚未注册任何文档。可在项目根目录运行 `python scripts/bootstrap_documents.py` "
            "载入随仓库提供的合成语料，或用 `ingest_cn_document` 工具摄入真实年报 PDF。"
        )
        return

    labels: dict[str, str] = {}
    for item in listing["items"]:
        flags = []
        if item["status"] != "ok":
            flags.append(item["status"])
        if item["suspected_injection"]:
            flags.append("疑似注入")
        suffix = f" · {'/'.join(flags)}" if flags else ""
        labels[f"{item['filename']}{suffix}"] = item["document_id"]
    picked = st.selectbox("已注册文档", list(labels), key="document_picker")
    document_id = labels[picked]
    if st.session_state.get("document_fact_document") != document_id:
        # A fact ID is only meaningful inside its own document.
        st.session_state["document_fact_document"] = document_id
        st.session_state.pop("document_fact_id", None)
    detail = document_service.document_detail(document_id)

    top = st.columns(5)
    top[0].metric("解析状态", detail["status"])
    top[1].metric("页数", detail["page_count"] or "—")
    top[2].metric("事实总数", detail["fact_count"])
    top[3].metric("可反向定位", detail["jumpable_fact_count"])
    top[4].metric("解析器", detail["parser"])

    guards = st.columns(3)
    guards[0].write({"类型": detail["document_type"], "公司": detail["company"] or "—", "报告期": detail["report_period"] or "—"})
    guards[1].write({"来源": detail["source"], "披露日": detail["publication_date"] or "—", "登记时间": detail["ingested_at"]})
    integrity = detail["integrity"]
    guards[2].write({
        "原文存在": integrity["file_exists"], "全文哈希一致": not integrity["tampered"],
        "失效事实数": integrity["facts_invalidated"],
    })

    if detail["suspected_injection"]:
        st.warning(
            f"该文档命中 {len(detail['injection_segments'])} 处疑似注入特征，已记录审计；"
            "文档文本始终只作为数据，不改变系统行为。"
        )
    if detail["type_mismatch_warning"]:
        st.warning(detail["type_mismatch_warning"])
    if detail["status"] == "degraded":
        st.error("该文档解析失败页比例过高：仅供参考，不可作为事实来源。")
        usable_label = next(
            (
                label for label, candidate_id in labels.items()
                if (candidate := next(item for item in listing["items"] if item["document_id"] == candidate_id))
                and candidate["status"] in {"ok", "partial"}
                and candidate["fact_count"] > 0
            ),
            None,
        )
        if usable_label:
            def _show_usable_document() -> None:
                st.session_state["document_picker"] = usable_label
                st.session_state.pop("document_fact_id", None)

            st.button(
                "查看可解析的示例年报",
                help="当前扫描页没有任何可识别文字；切换到已登记且含可定位数值的年报。",
                on_click=_show_usable_document,
            )

    with st.expander("解析摘要（逐页）", expanded=False):
        events = detail["parse_events"]
        if events:
            st.dataframe(
                pd.DataFrame(events).rename(columns={
                    "page": "页码", "parser": "解析器", "status": "状态", "note": "说明",
                }),
                width="stretch", hide_index=True,
            )
        else:
            st.caption("该文档未记录逐页事件。")
        if detail["notes"]:
            for note in detail["notes"]:
                st.caption(f"· {note}")

    facts_payload = document_service.document_facts(document_id)
    fact_rows = facts_payload["facts"]
    left, right = st.columns([1.2, 1])

    with left:
        st.markdown(
            '<div class="sechead"><h4>结构化事实</h4>'
            '<span class="tag">点击行反向定位</span></div>',
            unsafe_allow_html=True,
        )
        if not fact_rows:
            st.caption("该文档没有可数值化的事实（可能是扫描页或纯文本公告）。")
            selected_fact = None
        else:
            frame = pd.DataFrame([{
                "页码": row["page"] or "—",
                "项目": row["row_label"],
                "列": row["column_label"] or "—",
                "列语义": row["column_role"],
                "数值": row["raw_value"],
                "单位": row["unit"] or "—",
                "标准指标": row["metric"] or "未收录",
                "所在表": row["table"] or "—",
            } for row in fact_rows])
            event = st.dataframe(
                frame, width="stretch", hide_index=True, height=420, on_select="rerun",
                selection_mode="single-row", key=f"document_facts_{document_id}",
            )
            if event.selection.rows:
                st.session_state["document_fact_id"] = fact_rows[event.selection.rows[0]]["fact_id"]
            selected_fact = st.session_state.get("document_fact_id")
            unknown = sum(1 for row in fact_rows if not row["metric"])
            if unknown:
                st.caption(f"{unknown}/{len(fact_rows)} 行不在 CARD-02 指标字典内，保持原始名称，未强行映射。")

    with right:
        st.markdown(
            '<div class="sechead"><h4>原始页面定位</h4>'
            '<span class="tag">bbox 高亮</span></div>',
            unsafe_allow_html=True,
        )
        if not fact_rows:
            st.caption("无可定位事实。")
            return
        if not selected_fact:
            st.info("点击左侧任一数字行，这里会显示页码、bbox 与该数值的原文切片。")
            return
        try:
            target = document_service.jump_target(document_id, selected_fact)
        except (KeyError, ValueError) as exc:
            st.warning(f"该事实无法定位：{exc}")
            return

        st.write({
            "项目": target["row_label"], "列": target["column_label"] or "—",
            "列语义": target["column_role"], "页码": f"第 {target['page']} 页",
        })
        st.write({
            "标准指标": target["metric"] or "未收录", "原文切片": repr(target["raw_text"]),
            "披露单位": target["unit"] or "—", "币种": target["currency"] or "—",
            "bbox": target["bbox"],
        })
        if not target["metric_known"] and target["metric_note"]:
            st.caption(f"指标未映射：{target['metric_note']}")
        try:
            image = document_service.page_image(document_id, target["page"], highlights=[target["bbox"]])
            st.image(image, caption=f"第 {target['page']} 页 · 红框即该数值所在 bbox", width="stretch")
        except ValueError as exc:
            st.caption(f"页面渲染不可用：{exc}")

        _document_source_actions(document_id, target["page"], detail["filename"])


def _document_source_actions(document_id: str, page: int, filename: str) -> None:
    """Offer the original file without adding a viewer dependency.

    The page image above renders the *actual* page and outlines the exact bbox,
    so the locator needs no third-party component. The download button is how a
    reviewer opens the whole filing to check the surrounding context.
    """
    try:
        payload, media_type = document_service.document_source(document_id)
    except (KeyError, ValueError) as exc:
        st.caption(f"原文下载不可用：{exc}")
        return
    st.caption(f"该数值位于第 {page} 页；以下是原文全文，供核对上下文。")
    st.download_button(
        f"下载原文 · {filename}（{len(payload) / 1e3:.1f} KB）",
        data=payload,
        file_name=filename or f"{document_id}.pdf",
        mime=media_type,
        key=f"document_download_{document_id}",
    )

"""研究任务页（从 workbench.py 迁出，函数体逐字未改）。"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from src.cn import workbench_service as service

from workbench.data import load_research
from workbench.ui import page_head


def tasks() -> None:
    page_head("研究任务 · 版本化快照驱动", "受控研究任务", "无快照只记需求")
    st.caption("仅对已有版本化快照生成研究；没有快照时，只记录采集需求，不生成任何数值或结论。")
    st.markdown(
        '<div class="sechead"><h4>启动受控研究</h4>'
        '<span class="tag">SNAPSHOT · 版本化快照驱动</span></div>',
        unsafe_allow_html=True,
    )
    with st.form("new_research_task", border=True):
        symbol = st.text_input("A 股代码", placeholder="例如：600519.SH")
        submitted = st.form_submit_button("启动受控研究", icon=":material/play_arrow:", width="content")
    if submitted:
        try:
            task = service.start_research(symbol)
        except ValueError as exc:
            st.error(f"代码格式无效：{exc}")
        else:
            if task["status"] in {"queued", "running"}:
                st.info(f"任务已进入 {task['status']} 状态：{task['message']}")
            elif task["status"] in {"completed", "succeeded"}:
                st.success(f"{task['symbol']} 的研究已生成；可从侧边栏切换到对应快照查看。")
                load_research.clear()
            elif task["status"] == "needs_snapshot":
                st.warning(task.get("message") or "未找到本地版本化快照。")
                st.code(task.get("next_step", ""), language=None)
            else:
                st.error(f"任务状态：{task.get('status', '?')} · {task.get('message') or '—'}")
    st.markdown(
        '<div class="sechead"><h4>新公司数据采集</h4>'
        '<span class="tag">ACQUISITION · 受控离线</span></div>',
        unsafe_allow_html=True,
    )
    st.caption("采集仅在服务端执行。Tushare Token 只从服务器 `.env` 读取；每次采集固定最多 6 次调用，且第一次失败即停止。")
    with st.form("snapshot_acquisition", border=True):
        acquisition_symbol = st.text_input("待采集 A 股代码", placeholder="例如：601318.SH", key="acquisition_symbol")
        start_date, end_date = st.columns(2)
        with start_date:
            start = st.date_input("起始日期", value=date.today() - timedelta(days=35), key="acquisition_start")
        with end_date:
            end = st.date_input("截止日期", value=date.today(), key="acquisition_end")
        acquire = st.form_submit_button("采集并固化快照", icon=":material/cloud_download:", width="content")
    if acquire:
        if not acquisition_symbol or not acquisition_symbol.strip():
            st.error("请输入待采集的 A 股代码。")
        else:
            try:
                task = service.collect_snapshot(acquisition_symbol, start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
            except ValueError as exc:
                st.error(f"无法启动采集：{exc}")
            else:
                if task["status"] in {"queued", "running"}:
                    st.info(f"采集任务已进入 {task['status']} 状态：{task['message']}")
                elif task["status"] in {"completed", "succeeded"}:
                    st.success("快照已创建。现在可输入该代码启动受控研究。")
                    load_research.clear()
                elif task["status"] == "blocked":
                    st.warning(task.get("message") or "任务被阻断。")
                else:
                    st.error(f"采集未完成：{task.get('message') or '—'}")
    st.markdown(
        '<div class="sechead"><h4>任务记录</h4>'
        '<span class="tag">HISTORY · 可筛选可重跑</span></div>',
        unsafe_allow_html=True,
    )
    history = service.list_tasks()
    status_options = sorted({item.get("status", "unknown") for item in history})
    selected_statuses = st.multiselect(
        "按状态筛选任务", status_options, default=status_options,
        key="task_status_filter",
    )
    if selected_statuses:
        history = [item for item in history if item.get("status") in selected_statuses]
    if not history:
        st.info("尚无任务记录。")
        return
    rows = []
    for task in history:
        rows.append({"任务 ID": task["id"], "标的": task["symbol"], "状态": task.get("status", "?"),
                     "创建时间": task.get("created_at", ""),
                     "说明": task.get("message") or "—"})
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with st.expander("任务详情、诊断与操作"):
        task_ids = [item["id"] for item in history]
        selected_task_id = st.selectbox("任务 ID", task_ids, key="task_history_picker")
        progress = service.get_task_progress(selected_task_id)
        diagnostics = service.task_diagnostics(selected_task_id)
        st.progress(int(progress.get("progress_percent") or 0), text=f"{progress['status']} · {progress.get('current_step') or 'waiting'}")
        st.json(diagnostics)
        if diagnostics["status"] in {"queued", "running"}:
            if st.button("取消任务", icon=":material/cancel:", key=f"cancel_{selected_task_id}"):
                st.info(service.cancel_task(selected_task_id)["message"])
                st.rerun()
        if diagnostics["kind"] in {"offline_research", "snapshot_acquisition"} and diagnostics["status"] in {"failed", "blocked"}:
            if st.button("安全重跑此任务", icon=":material/replay:", key=f"rerun_{selected_task_id}"):
                st.success(f"已创建重跑任务 {service.rerun_task(selected_task_id)['id']}。")
                st.rerun()

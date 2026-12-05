"""评测与消融页（从 workbench.py 迁出，函数体逐字未改）。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.cn import workbench_service as service

from workbench.present import _currency_of
from workbench.ui import page_head


def evaluations() -> None:
    page_head("评测与消融 · 本地落盘产物", "评测与消融", "未测量不为 0")
    st.caption("仅展示本地已落盘的评测产物；未测量指标不会以 0 代替。")
    items = service.list_evaluations()
    if not items:
        st.info("尚无可展示的 benchmark 或 ablation 产物。")
        return
    labels = {f"{item['kind']} · {item['id']}": item["id"] for item in items}
    evaluation_id = labels[st.selectbox("评测产物", list(labels), key="evaluation_picker")]
    detail = service.evaluation_detail(evaluation_id)
    st.caption(f"版本：{detail.get('metadata', {}).get('benchmark_version') or '未记录'} · 运行时间：{detail.get('metadata', {}).get('run_at') or '未记录'}")
    if detail["kind"] == "ablation":
        rows = detail.get("variants", [])
        if rows:
            st.markdown(
                '<div class="sechead"><h4>消融变体</h4>'
                '<span class="tag">ABLATION · 未测量显式标注</span></div>',
                unsafe_allow_html=True,
            )
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
            _ablation_currency = _currency_of(detail)
            st.caption(
                f"成本单位：{_ablation_currency}"
                if _ablation_currency
                else "成本单位未知（该模型未定价）：成本列不可作为金额解读。"
            )
        missing = detail.get("missing_variants", [])
        if missing:
            st.warning(f"未测量配置：{', '.join(missing)}")
        detailed_results = detail.get("detailed_results", {})
        if detailed_results:
            st.markdown(
                '<div class="sechead"><h4>案例级明细</h4>'
                '<span class="tag">按变体筛选 · 逐案可回放</span></div>',
                unsafe_allow_html=True,
            )
            variant = st.selectbox("查看消融案例", list(detailed_results), key="ablation_variant_picker")
            cases = detailed_results[variant]
            st.dataframe(pd.DataFrame([{key: row.get(key) for key in (
                "case_id", "passed", "tool_f1", "parameters_ok", "evidence_coverage",
                "validator_intercepted", "error_conclusion_leakage", "latency_seconds", "cost_usd",
            )} for row in cases]), width="stretch", hide_index=True)
            case_ids = [row.get("case_id", "unknown") for row in cases]
            selected_case = st.selectbox("案例详情", case_ids, key="ablation_case_picker")
            selected = next(row for row in cases if row.get("case_id") == selected_case)
            st.json({key: value for key, value in selected.items() if key not in {"report"}})
        return
    summary = detail.get("summary", {})
    currency = _currency_of(detail)
    cost_label = f"总成本（{currency}）" if currency else "总成本（币种未知）"
    metric_labels = {
        "tool_f1": "工具路由准确率", "parameter_accuracy": "参数准确率",
        "evidence_coverage": "Evidence 覆盖率", "e2e_success_rate": "任务成功率",
        "avg_latency_seconds": "平均延迟（秒）", "total_cost_usd": cost_label,
        "numeric_accuracy": "数字正确率", "conclusion_leakage_rate": "结论泄漏率",
        "failure_recovery_rate": "失败恢复率",
    }
    rows = [{"指标": label, "值": summary.get(key) if summary.get(key) is not None else "未测量"}
            for key, label in metric_labels.items()]
    st.markdown(
        '<div class="sechead"><h4>评测指标摘要</h4>'
        '<span class="tag">BENCHMARK · 未测量不为 0</span></div>',
        unsafe_allow_html=True,
    )
    st.dataframe(pd.DataFrame(rows).astype({"值": str}), width="stretch", hide_index=True)
    regression = detail.get("regression")
    if regression:
        (st.success if regression.get("passed") else st.error)(
            "CI 回归检查通过" if regression.get("passed") else f"CI 回归失败：{regression.get('regressions', [])}"
        )
    results = detail.get("results", [])
    if results:
        st.markdown(
            '<div class="sechead"><h4>案例结果</h4>'
            '<span class="tag">RESULTS · 逐案可回放</span></div>',
            unsafe_allow_html=True,
        )
        st.dataframe(pd.DataFrame([{key: row.get(key) for key in ("case_id", "passed", "tool_f1", "parameters_ok", "evidence_coverage", "latency_seconds", "cost_usd")} for row in results]), width="stretch", hide_index=True)
        case_ids = [row.get("case_id", "unknown") for row in results]
        selected_case = st.selectbox("查看案例轨迹", case_ids, key="evaluation_case_picker")
        selected = next(row for row in results if row.get("case_id") == selected_case)
        if selected.get("research_state"):
            st.json(selected["research_state"])

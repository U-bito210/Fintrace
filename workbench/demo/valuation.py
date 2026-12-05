"""CARD-08 §14 —— 相对估值 Demo 页（DEMO_FLOW 步骤 8）。

页面只渲染 ``demo_service.valuation_view`` 的结果：目标倍数、同行分布区间、公式与证据
id、Validator 闸门、同行纳排理由。**页面自己不算任何数字** —— 这是 CARD-15 §10 的硬项，
也是 CARD-08「每个数字可回跳到证据与公式」的前提。
"""

from __future__ import annotations

from typing import Any, Dict, List

import streamlit as st

from src.cn import demo_service

from . import _shared

_METHODS = ("PE", "PB", "PS")


def _fmt(value: Any, digits: int = 2) -> str:
    """空值就写「—」。缺数据不补数字，这是全仓的通则。"""
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _methods_table(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    targets = payload.get("target_multiples") or {}
    ranges = payload.get("valuation_ranges") or {}
    rows: List[Dict[str, Any]] = []
    for name in _METHODS:
        interval = ranges.get(name) or {}
        rows.append(
            {
                "方法": name,
                "目标倍数": _fmt(targets.get(name)),
                "同行 p25": _fmt(interval.get("p25")),
                "同行中位": _fmt(interval.get("median")),
                "同行 p75": _fmt(interval.get("p75")),
                "隐含价 下限": _fmt(interval.get("implied_price_low")),
                "隐含价 中位": _fmt(interval.get("implied_price_median")),
                "隐含价 上限": _fmt(interval.get("implied_price_high")),
            }
        )
    return rows


def _readiness_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    checks = (payload.get("readiness") or {}).get("checks") or {}
    return [
        {"检查": name, "状态": item.get("status"), "说明": item.get("detail")}
        for name, item in checks.items()
    ]


def _decision_rows(payload: Dict[str, Any], limit: int = 40) -> List[Dict[str, Any]]:
    decisions = payload.get("decisions") or []
    rows = [
        {
            "代码": item.get("symbol"),
            "纳入": "是" if item.get("included") else "否",
            "原因": item.get("reason") or "—",
        }
        for item in decisions[:limit]
    ]
    return rows


def _render_scenarios(view: Dict[str, Any]) -> None:
    """Bear / Base / Bull 三情景 + 两张敏感性矩阵。缺输入就说不缺什么，不出数。"""
    block = view.get("scenario_block") or {}
    _shared.sechead("三情景", "Bear / Base / Bull")

    if not block.get("available"):
        st.info("情景未生成：" + str(block.get("reason") or "缺少输入"))
        return

    rows = [
        {
            "方法": item.get("method"),
            "情景": item.get("scenario_label") or item.get("scenario"),
            "低": _fmt(item.get("value_low")),
            "中": _fmt(item.get("value_mid")),
            "高": _fmt(item.get("value_high")),
            "适用": "是" if item.get("applicable") else f"否：{item.get('not_applicable_reason') or '—'}",
        }
        for item in block.get("scenarios") or []
    ]
    _shared.counts_table(rows, ("方法", "情景", "低", "中", "高", "适用"))
    st.caption("情景宽度来自 band（±10%），不是置信区间；不适用的组合如实标原因，不填数。")

    matrices = block.get("sensitivity") or []
    if matrices:
        st.markdown("**敏感性矩阵**（每个格子可重算，公式与假设见下）")
        try:
            import pandas as pd
        except Exception:  # pragma: no cover - pandas 是运行依赖
            pd = None
        for matrix in matrices:
            st.caption(f"{matrix.get('y_name')} × {matrix.get('x_name')}")
            frame = None
            if pd is not None:
                frame = pd.DataFrame(
                    matrix.get("matrix") or [],
                    index=[_fmt(value) for value in matrix.get("y_values") or []],
                    columns=[_fmt(value) for value in matrix.get("x_values") or []],
                )
            if frame is not None:
                st.dataframe(frame, width="stretch")
            else:
                _shared.counts_table(
                    [{"行": _fmt(y), "值": ", ".join(_fmt(v) for v in row)}
                     for y, row in zip(matrix.get("y_values") or [], matrix.get("matrix") or [])],
                    ("行", "值"),
                )

    assumptions = block.get("assumptions") or []
    if assumptions:
        with st.expander(f"情景假设（{len(assumptions)} 条）", expanded=False):
            for item in assumptions[:40]:
                name = item.get("assumption_id") or item.get("id") or "—"
                note = item.get("note") or item.get("value") or ""
                st.markdown(f"- `{name}` {note}")


def render() -> None:
    _shared.page_head("CARD-08 · 相对估值", "同行估值：区间、公式与闸门", "08")

    cases = demo_service.valuation_cases()
    if cases:
        options = [item["id"] for item in cases]
        labels = {item["id"]: item["label"] for item in cases}
        default = demo_service.default_valuation_snapshot(cases)
        chosen = st.selectbox(
            "快照案例",
            options,
            index=options.index(default) if default in options else 0,
            format_func=lambda value: labels[value],
            key="valuation_case",
        )
    else:
        chosen = ""

    view = demo_service.valuation_view(chosen)
    if _shared.unavailable(view, what="同行估值"):
        return

    snapshot = view.get("snapshot") or {}
    st.caption(
        f"快照 `{snapshot.get('id', '')}` · 研究时点 {snapshot.get('research_as_of') or '—'} · "
        f"Provider {snapshot.get('provider') or '—'} · 就绪状态 "
        f"{(view.get('readiness') or {}).get('status') or '—'}"
    )

    _shared.stat_row(
        [
            ("目标价", _fmt(view.get("target_price")), "该快照最近一个 RAW 收盘价"),
            ("可用同行", view.get("peer_count"), "同行业 + 同期间 + 有证据"),
            ("期间口径", view.get("period_basis") or "—", "TTM 以快照研究时点为准"),
            ("价格口径", view.get("price_basis") or "—", "市值只用 RAW（不复权）价"),
        ]
    )

    _shared.sechead("目标倍数与隐含价", "同行分布区间")
    if not view.get("available") or not (view.get("peer_count") or 0):
        st.warning(
            "这次估值不成立：没有可比的同行。"
            f"原因：{view.get('gated_reason') or 'peer_count = 0'}。"
        )
    _shared.counts_table(
        _methods_table(view),
        ("方法", "目标倍数", "同行 p25", "同行中位", "同行 p75", "隐含价 下限", "隐含价 中位", "隐含价 上限"),
    )
    st.caption("隐含价 = 同行倍数 × 目标分母 ÷ 总股本；三个口径各自独立，不做加权合成。")

    _render_scenarios(view)

    _shared.sechead("Validator 闸门", "能不能输出")
    allowed = view.get("conclusion_allowed")
    status = view.get("validation_status") or "—"
    if allowed:
        st.success(f"闸门放行（validation_status = {status}）：结论允许输出。")
    else:
        st.error(
            f"闸门阻断（validation_status = {status}）：隐含价已被清空，"
            f"原因 `{view.get('gated_reason') or 'validator_blocked'}`。"
        )
        st.caption("这不是页面故障 —— 缺关键输入时系统拒绝给估值，正是本项目的卖点。")
    _shared.counts_table(_readiness_rows(view), ("检查", "状态", "说明"))

    _shared.sechead("公式与证据", "每个数字的来路")
    formulas = view.get("formulas") or {}
    with st.expander("展开公式与证据 id", expanded=False):
        for name in _METHODS:
            formula = formulas.get(name) or {}
            if not formula:
                continue
            st.markdown(
                f"**{name}** · 目标倍数 `{formula.get('target_multiple', '—')}` · "
                f"隐含价 `{formula.get('implied_price', '—')}`"
            )
            target_ids = formula.get("target_input_evidence_ids") or []
            if target_ids:
                st.caption("目标侧证据：" + "、".join(f"`{item}`" for item in target_ids))
        evidence_ids = view.get("evidence_ids") or []
        if evidence_ids:
            st.caption(f"本次估值引用的证据共 {len(evidence_ids)} 条")
            st.code(", ".join(evidence_ids), language=None)

    _shared.sechead("同行纳排", "为什么是这几家")
    decisions = view.get("decisions") or []
    included = sum(1 for item in decisions if item.get("included"))
    st.caption(f"候选 {len(decisions)} 家 · 纳入 {included} 家 · 其余附原因")
    with st.expander("展开逐家纳排理由", expanded=False):
        _shared.counts_table(_decision_rows(view), ("代码", "纳入", "原因"))

    _shared.honesty(
        [
            view.get("scenario_note"),
            "同行分布区间是「同行给的范围」，三情景是「自己的 EPS/BPS 在 band 内变动」，"
            "两套口径不互相替代，也不是目标价。",
            "同行数少于 4 家时区间会变窄且不稳定，页面不做平滑或外推。",
        ]
    )

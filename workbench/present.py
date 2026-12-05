"""工作台的呈现助手：格式化、标签与小组件。

从 workbench.py 原样抽出（函数体逐字未改）。这里只做「把数据变成字符串或片段」的
纯计算，不读快照、不写会话状态、不碰页面布局 —— 所以页面模块可以放心依赖它，
而不必反向 import 入口脚本。
"""

from __future__ import annotations

import re
from html import escape
from datetime import datetime

import pandas as pd

from src.llms.model_registry import cost_currency


def evidence_id(symbol: str, metric: str, period: str) -> str:
    return f"fact_{symbol.replace('.', '_')}_{metric}_{period}"


def cn_money(value: float, unit: str = "亿元") -> str:
    divisor = 1e8 if unit == "亿元" else 1e4
    return f"{value / divisor:,.2f} {unit}"


def online_refresh_symbols(catalog: list[dict[str, str]]) -> dict[str, str]:
    """One selector row per canonical symbol for the online refresh control."""
    options: dict[str, str] = {}
    for item in sorted(catalog, key=lambda entry: str(entry.get("symbol", ""))):
        options.setdefault(f"{item['name']} · {item['symbol']}", item["symbol"])
    return options


def _agent_event_icon(status: object) -> str:
    normalized = str(status or "").lower()
    if normalized in {"error", "failed", "blocked"}:
        return "✕"
    if normalized in {"running", "queued"}:
        return "…"
    return "✓"


def snapshot_choice_label(item: dict[str, str]) -> str:
    """Make snapshot choices unique when one symbol has multiple versions."""
    snapshot_id = str(item.get("id", ""))
    version = snapshot_id.rsplit("_", 1)[-1] if "_" in snapshot_id else "snapshot"
    as_of = str(item.get("research_as_of", ""))[:10] or "未知日期"
    provider = str(item.get("provider", "snapshot"))
    return f"{item['name']} · {item['symbol']} · 研究截至 {as_of} · {provider} · {version}"


def snapshot_picker_label(label: str) -> str:
    """Keep snapshot choices compact without hiding their version identity."""
    parts = label.split(" · ")
    if len(parts) >= 5:
        # The date and version are the two pieces a user needs to distinguish
        # successive online refreshes.  The full provider identifier remains
        # in state and in the detail surfaces, not in this compact selector.
        research_date = parts[2].removeprefix("研究截至 ")
        return " · ".join((parts[0], parts[1], research_date, parts[-1]))
    return " · ".join(parts[:2]) if len(parts) >= 2 else label


def validation_check_copy(check: dict) -> str:
    """Explain a validator result without surfacing implementation tokens."""
    code = str(check.get("code", ""))
    status = str(check.get("status", "unknown"))
    messages = {
        "ledger": "数据依据与计算关系已完成一致性核对。",
        "snapshot_freshness": "当前数据版本较旧，部分指标可能无法反映最新情况。",
        "annual_financial_coverage": "部分已披露财务数据覆盖不足，报告的适用范围有限。",
        "key_metrics": "关键估值输入不足，相关结论已被系统限制。",
        "peer_coverage": "同行数据覆盖有限，相关比较结论需要谨慎参考。",
    }
    if status == "pass":
        return messages.get(code, "该项数据检查已完成。")
    return messages.get(code, "该项数据检查需要关注，请查看处理建议。")


def _analysis_picker_order(items: list[dict]) -> list[dict]:
    """Order the picker for the analysis page only — the document list is unchanged.

    Financial statements come first (newest report period first), because those
    are the documents this page can actually analyse; announcements and research
    drafts carry no statement structure and will honestly report 0 metrics. This
    is a presentation default, not a filter: nothing is hidden.

    Implemented as three stable sorts because the group and the period sort in
    opposite directions, which a single composite key cannot express cleanly.
    """
    statement_types = {"annual", "quarterly", "semiannual", "interim"}
    ordered = sorted(items, key=lambda item: item["filename"])
    ordered.sort(key=lambda item: str(item.get("report_period") or ""), reverse=True)
    ordered.sort(key=lambda item: 0 if item["document_type"] in statement_types else 1)
    return ordered


def dependency_graph_dot(graph: dict) -> str:
    """Render only dependency-bearing evidence records from the service graph."""
    edges = graph.get("edges", [])
    connected = {item[key] for item in edges for key in ("source", "target")}
    nodes = {item["id"]: item for item in graph.get("nodes", []) if item["id"] in connected}
    lines = ['digraph {', 'rankdir=LR;', 'node [shape=box, style=rounded, color="#7c9bc7", fontname="Arial"];']
    for node_id, node in nodes.items():
        safe_id = node_id.replace('"', '\\"')
        label = f"{node['metric']}\\n{node_id}".replace('"', '\\"')
        lines.append(f'"{safe_id}" [label="{label}"];')
    for edge in edges:
        source = edge["source"].replace('"', '\\"')
        target = edge["target"].replace('"', '\\"')
        lines.append(f'"{source}" -> "{target}";')
    lines.append('}')
    return "\n".join(lines)


def _agent_event_label(event: object) -> str:
    """Human-readable labels for persisted, machine-originated Agent events."""
    labels = {
        "queued": "任务已入队",
        "agent_started": "开始研究",
        "research_plan": "已确定本轮覆盖计划",
        "llm_call_started": "Agent 正在决定下一步",
        "llm_call_completed": "Agent 已作出下一步决策",
        "tool_arguments_pinned": "工具参数已固定",
        "tool_call_started": "正在调用工具",
        "tool_call_completed": "工具返回结果",
        "evidence_registered": "已登记证据",
        "validation_started": "开始确定性校验",
        "validation_passed": "校验通过",
        "validation_blocked": "校验阻断结论",
        "task_completed": "任务完成",
        "task_cancelled": "任务已取消",
        "task_failed": "任务失败",
    }
    return labels.get(str(event or ""), str(event or "等待执行"))


def scoped_refresh_notice(notice: object, *, current_symbol: str) -> tuple[str, str]:
    """Explain which symbol an online refresh result belongs to.

    The sidebar can refresh a symbol different from the research version that
    is currently open.  Never present that result as if it described the open
    snapshot.
    """
    # A page reload can retain a notice created by the previous UI shape.
    # Preserve it as an explicitly unscoped legacy result instead of crashing
    # or pretending it belongs to the currently selected stock.
    if not isinstance(notice, dict):
        severity, text = notice if isinstance(notice, tuple) and len(notice) == 2 else ("info", "联网更新已结束。")
        return str(severity), f"联网更新结果（未记录标的；当前研究标的：{current_symbol}）\n\n{text}"
    symbol = str(notice.get("symbol") or "未知标的")
    severity = str(notice.get("severity") or "info")
    text = str(notice.get("text") or "联网更新已结束。")
    if symbol == current_symbol:
        prefix = f"联网更新对象：{symbol}（当前研究标的）"
    else:
        prefix = f"联网更新对象：{symbol}；当前研究标的：{current_symbol}。两者为不同数据版本。"
    return severity, f"{prefix}\n\n{text}"


def research_quality_copy(validation: dict, readiness: dict) -> tuple[str, str, str, str]:
    """Translate stored validation states into user-facing research guidance.

    This is presentation only: it never changes the validator result or
    promotes a blocked conclusion.  Raw statuses remain available in the
    advanced details for professional review.
    """
    checks = {str(check.get("code")): check for check in validation.get("checks", [])}
    if validation.get("status") == "blocked" or readiness.get("status") == "blocked":
        reason = "关键数据或计算依据不足，系统已限制相关结论。"
        if checks.get("key_metrics", {}).get("status") == "blocked":
            reason = "关键估值输入不完整，系统不会把缺失信息补成结论。"
        elif checks.get("ledger", {}).get("status") == "blocked":
            reason = "部分数据依据或计算依赖未通过检查，相关结论已被限制。"
        return "数据不足", "red", reason, "不建议将本报告作为完整研究依据。"
    if validation.get("status") == "warning" or readiness.get("status") == "limited":
        if checks.get("snapshot_freshness", {}).get("status") == "warning":
            reason = "当前数据版本较旧，部分指标可能无法反映最新情况。"
        elif checks.get("annual_financial_coverage", {}).get("status") == "warning":
            reason = "部分已披露财务数据覆盖不足，报告的适用范围有限。"
        elif checks.get("peer_coverage", {}).get("status") == "warning":
            reason = "同行数据覆盖有限，相关比较结论需要谨慎参考。"
        else:
            reason = "部分研究条件需要关注，系统已对受影响的结论进行限制。"
        return "数据需要关注", "orange", reason, "可阅读已验证内容，但不宜据此形成强结论。"
    return "数据充分", "green", "数据依据、关键输入和当前研究范围均已完成检查。", "可作为当前数据版本下的研究参考，不构成投资建议。"


def _hero_sparkline_svg(bars: list[dict], as_of: str, *, width: int = 300, height: int = 56) -> str:
    """Inline SVG sparkline of RAW closes up to the research cutoff.

    Pure visualization of the same evidence-linked bars the line chart plots
    below; no derived numbers (change %, averages) are computed here.
    """
    closes = [
        float(bar["close"])
        for bar in bars
        if bar.get("adjustment") == "RAW" and bar.get("close") is not None
        and str(bar.get("trade_date", "")) <= str(as_of)[:10]
    ]
    tail = closes[-40:]
    if len(tail) < 2:
        return ""
    lo, hi = min(tail), max(tail)
    span = (hi - lo) or 1.0
    step = width / (len(tail) - 1)
    points = " ".join(
        f"{i * step:.1f},{height - 4 - (value - lo) / span * (height - 8):.1f}"
        for i, value in enumerate(tail)
    )
    return (
        f'<svg class="hero-spark-svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"'
        f' preserveAspectRatio="none" style="width:100%;max-width:{width * 1.6:.0f}px;height:{height}px"'
        f' role="img" aria-label="RAW 收盘价走势示意"><polyline points="{points}"'
        f' fill="none" stroke="#2B4A8B" stroke-width="1.6" stroke-linejoin="round"/></svg>'
    )


def describe_refresh_outcome(outcome: dict) -> tuple[str, str]:
    """Turn one refresh outcome into ``(severity, text)`` for the sidebar.

    A failure always names the specific reason *and* the snapshot still in use,
    so the reader can never mistake a failed refresh for an updated one.
    """
    status = str(outcome.get("refresh_status", "failed"))
    if status == "succeeded":
        return "success", "\n\n".join([
            f"已创建新快照 {outcome.get('snapshot_id')}",
            f"研究截至 {outcome.get('research_as_of') or '—'} · Provider {outcome.get('provider') or '—'}"
            f" · 收盘价截至 {outcome.get('latest_trade_date') or '—'}",
            f"版本 v{outcome.get('version')} · 新增 {outcome.get('new_bar_count', 0)} 个交易日",
        ])
    lines = [str(outcome.get("message") or "刷新未完成。")]
    current = outcome.get("current_snapshot") or {}
    if current.get("snapshot_id"):
        lines.append(
            f"当前仍在使用的快照：{current['snapshot_id']}"
            f"（研究截至 {current.get('research_as_of') or '—'}"
            f"，收盘价截至 {current.get('latest_trade_date') or '—'}）"
        )
    if status == "no_new_data":
        return "info", "\n\n".join(lines)
    lines.append("未写入任何快照；旧快照、旧报告与旧证据保持不变。")
    if outcome.get("retryable"):
        lines.append("该失败属于上游限频/网络类，可直接重试。")
    return ("warning" if status == "no_data" else "error"), "\n\n".join(lines)


def _financial_value(values: object, field: str, divisor: float = 1e8) -> float | None:
    """Return a display-ready financial value without inventing missing data."""
    if not isinstance(values, dict):
        return None
    value = values.get(field)
    if value is None or pd.isna(value):
        return None
    return float(value) / divisor


def _display_date(value: object) -> str:
    """Keep provenance timestamps in the service while showing a readable date in tables."""
    if value is None or pd.isna(value):
        return "—"
    raw = str(value)
    return raw[:10] if len(raw) >= 10 else raw


def _display_datetime(value: object) -> str:
    """Show a compact local timestamp while retaining the full source value."""
    if value is None or pd.isna(value):
        return "—"
    raw = str(value).replace("T", " ")
    return raw[:16] if len(raw) >= 16 else raw


def _annual_income(statements: pd.DataFrame) -> pd.DataFrame:
    annual = statements[
        (statements.statement_type == "income")
        & statements.fiscal_period.astype(str).str.endswith("FY")
    ].copy()
    annual["revenue_billion"] = annual["values"].apply(lambda values: _financial_value(values, "revenue"))
    annual["net_profit_billion"] = annual["values"].apply(lambda values: _financial_value(values, "net_profit"))
    return annual.sort_values("fiscal_period")


def _peer_unavailable_message(peer: dict) -> str:
    """Surface the service-layer reason instead of one generic sentence.

    Collecting a brand-new stock via the workbench does not classify it in the
    Shenwan map, so it can never have peers.  Saying only "no compatible local
    peer snapshot" would hide that fixable configuration gap.
    """
    return _PEER_UNAVAILABLE_LABELS.get(
        peer.get("reason"), "当前没有满足期间、行业和证据要求的本地同行快照"
    )


_PEER_UNAVAILABLE_LABELS = {
    "industry_not_classified": "该股票尚未配置申万一级行业，因此无法确定同行",
    "target_snapshot_missing_peer_inputs": "快照缺少可用的收盘价、总股本或财报期间",
}


def _currency_of(detail_or_model) -> str | None:
    """Unit of account a cost is denominated in, or ``None`` when unknown.

    Accepts either a model name or an evaluation artifact (a stored
    ``cost_currency`` wins, then the ``model`` it records).  ``None`` is a real
    answer here: it is what an unpriced model, or an artifact that predates cost
    currency tracking, actually knows.  Rendering it as "USD" or as ``$0.00``
    would turn "unknown" into a number, which is the one thing a cost column
    must never do.
    """
    if isinstance(detail_or_model, str):
        try:
            return cost_currency(detail_or_model)
        except KeyError:
            return None
    detail = detail_or_model or {}
    currency = detail.get("cost_currency")
    if currency is None:
        currency = (detail.get("metadata") or {}).get("cost_currency")
    if currency is None:
        model = detail.get("model") or (detail.get("metadata") or {}).get("model")
        if model:
            try:
                currency = cost_currency(str(model))
            except KeyError:
                currency = None
    return currency


def _report_toc_html(text: str) -> str:
    """D7 left-rail outline parsed from the report's own markdown headings.

    Purely decorative (no anchor links): it mirrors document structure without
    re-interpreting content.  Capped at 24 entries with an explicit note.
    """
    items = []
    for line in text.splitlines():
        matched = re.match(r"^(#{1,3})\s+(.+?)\s*#*\s*$", line)
        if matched:
            items.append((len(matched.group(1)), matched.group(2)))
    if not items:
        return (
            '<div class="tocbox"><div class="cap">目 录</div>'
            '<div class="tocnote">该报告未使用标准标题层级，未生成目录。</div></div>'
        )
    rows = "".join(
        f'<div class="tocitem lv{min(level, 3)}">{escape(title)}</div>'
        for level, title in items[:24]
    )
    note = ""
    if len(items) > 24:
        note = f'<div class="tocnote">仅显示前 24 个标题 · 共 {len(items)} 个。</div>'
    return f'<div class="tocbox"><div class="cap">目 录</div>{rows}{note}</div>'


def _railcard_html(title: str, rows: list[tuple[str, str]]) -> str:
    """D5 right-rail info card: read-only key/value rows, every value escaped."""
    body = "".join(
        f'<div class="railrow"><span class="k">{escape(str(k))}</span>'
        f'<span class="v">{escape(str(v))}</span></div>'
        for k, v in rows
    )
    return f'<div class="railcard"><h5>{escape(title)}</h5>{body}</div>'


def _seconds_between(start, end) -> float | None:
    try:
        return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds(), 3)
    except (TypeError, ValueError):
        return None

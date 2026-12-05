"""工作台的数据层：只读服务调用 + Streamlit 缓存。

从 ``workbench.py`` 原样抽出（逐字未改）。这一层只做两件事：调 ``workbench_service``
的只读函数、用 ``st.cache_data`` 缓存结果。**不含任何页面逻辑**，也不改后端状态。

缓存键就是函数参数，刷新按钮通过 ``st.cache_data.clear()`` 失效 —— 抽出来之后这个
约定不变，只是代码换了位置。
"""

from __future__ import annotations

import streamlit as st

import json
from html import escape
from pathlib import Path

from src.cn import agent_service
from src.cn import workbench_service as service

ROOT = Path(__file__).resolve().parents[1]


@st.cache_data(ttl=300, max_entries=32, show_spinner=False)
def load_research(snapshot_id: str) -> tuple[dict, dict]:
    """Load only versioned local data; the UI remains a presentation layer."""
    snapshot = service.load_snapshot(snapshot_id)
    summary = service.research_summary(snapshot_id)
    return snapshot, summary


@st.cache_data(ttl=10, max_entries=1, show_spinner=False)
def cached_research_catalog() -> list[dict]:
    """Avoid reopening every snapshot file on ordinary UI interactions.

    The explicit refresh control clears this cache, so newly acquired local
    snapshots remain immediately discoverable when the user asks for them.
    """
    return service.list_research()


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_market(snapshot_id: str, adjustment: str = "RAW") -> dict:
    return service.research_market(snapshot_id, adjustment)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_financials(snapshot_id: str) -> dict:
    return service.research_financials(snapshot_id)


@st.cache_data(ttl=300, max_entries=128, show_spinner=False)
def cached_research_financial_trends(snapshot_id: str, period_basis: str) -> dict:
    return service.research_financial_trends(snapshot_id, period_basis)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_evidence(snapshot_id: str) -> dict:
    return service.research_evidence(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_validation(snapshot_id: str) -> dict:
    return service.research_validation(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_readiness(snapshot_id: str) -> dict:
    return service.research_readiness(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_valuation(snapshot_id: str) -> dict:
    return service.research_valuation(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_overview_insights(snapshot_id: str) -> dict:
    return service.research_overview_insights(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_display_guardrails(snapshot_id: str) -> dict:
    return service.research_display_guardrails(snapshot_id)


@st.cache_data(ttl=300, max_entries=64, show_spinner=False)
def cached_research_trace(snapshot_id: str) -> dict:
    return service.research_trace(snapshot_id)


def _trace_view(snapshot_id: str) -> dict:
    """Normalise the persisted execution trace for the overview and the full page.

    Only recorded events are ever returned: a real Agent task stream wins over
    the generic task transitions, and a snapshot without persisted events stays
    explicitly unavailable instead of being handed a fabricated success list.
    A single source here keeps the overview summary and the dedicated trace page
    from drifting apart.
    """
    result = cached_research_trace(snapshot_id)
    view = {
        "available": bool(result["available"]), "steps": [], "tool_trace": [],
        "task_id": result.get("task_id"), "trace_id": result.get("trace_id"),
        "model": result.get("model"), "prompt_version": result.get("prompt_version"),
        "caption": None,
    }
    if not view["available"]:
        return view
    task_id = result.get("task_id")
    if task_id:
        try:
            agent_task = agent_service.get_agent_task(task_id)
            stream = agent_service.agent_task_events(task_id)
        except KeyError:
            agent_task = None
            stream = None
        if agent_task is not None and stream is not None:
            view["caption"] = (
                f"任务 {task_id} · 模型 {agent_task.get('model_name') or '未记录'} · "
                f"状态 {agent_task.get('status') or '未记录'}"
            )
            for index, event in enumerate(stream["events"], start=1):
                # Recorded details and tool payloads are data, never markup:
                # everything is escaped before it reaches raw HTML.
                detail = f"{event.get('timestamp') or '—'} · {event.get('detail') or '—'}"
                cites = " ".join(
                    f'<span class="cite">[{escape(str(item))}]</span>'
                    for item in ((event.get("metadata") or {}).get("evidence_ids") or [])
                )
                view["steps"].append({
                    "no": f"{index:02d}",
                    "title": escape(str(event.get("event", "unknown"))),
                    "detail": f"{escape(detail)}{' ' + cites if cites else ''}",
                    "status": escape(str(event.get("status", "unknown"))),
                })
            view["tool_trace"] = stream.get("tool_trace") or []
            return view
    view["caption"] = (
        f"任务 {result['task_id']} · Trace {result['trace_id']} · "
        f"模型 {result.get('model') or '未记录'} · Prompt {result.get('prompt_version') or '未记录'}"
    )
    for index, event in enumerate(result["events"], start=1):
        cites = " ".join(
            f'<span class="cite">[{escape(str(item))}]</span>'
            for item in (event.get("evidence_ids") or [])
        )
        view["steps"].append({
            "no": f"{index:02d}",
            "title": escape(str(event["event"])),
            "detail": f"{escape(str(event['at']))} · {escape(str(event['detail']))}{' ' + cites if cites else ''}",
            "status": escape(str(event["status"])),
        })
    return view


def _report_sidecar(path: Path, snapshot_id: str) -> Path | None:
    """Return a metadata sidecar only when it names the selected snapshot."""
    sidecars = [path.with_suffix(".metadata.json")]
    if path.name == f"{snapshot_id.split('_')[0]}_research_report.md":
        sidecars.append(ROOT / "output" / f"{path.name.split('_')[0]}_cn_report.metadata.json")
    for sidecar in sidecars:
        if not sidecar.exists():
            continue
        try:
            payload = json.loads(sidecar.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if payload.get("snapshot_id") == snapshot_id:
            return sidecar
    return None


def _report_matches_snapshot(path: Path, snapshot_id: str) -> bool:
    return _report_sidecar(path, snapshot_id) is not None


def _report_candidates(snapshot: dict) -> list[Path]:
    """Find reports for the selected snapshot, including the current CLI naming."""
    output_dir = ROOT / "output"
    symbol = str(snapshot["symbol"])
    snapshot_id = str(snapshot.get("snapshot_id", ""))
    exact = output_dir / f"{symbol}_research_report.md"
    candidates = []
    # The snapshot report CLI writes ``<symbol>_<date>_<provider>_report.md``.
    # Keep discovery local and deterministic; do not infer a report from a
    # different symbol or expose arbitrary Markdown from the output directory.
    for path in output_dir.glob(f"{symbol}_*_report.md"):
        if path.is_file() and _report_matches_snapshot(path, snapshot_id):
            candidates.append(path)
    date_token = snapshot_id.split("_")[1] if "_" in snapshot_id else ""
    candidates.sort(key=lambda path: (
        0 if date_token and date_token in path.name else 1,
        0 if path == exact else 1,
        -path.stat().st_mtime,
        path.name,
    ))
    return candidates


def _latest_validated_agent_report(snapshot_id: str) -> dict | None:
    """Return the newest passing Agent narrative for one pinned snapshot."""
    for item in service.list_tasks():
        if (item.get("kind") != "agent_research" or item.get("snapshot_id") != snapshot_id
                or item.get("status") != "succeeded"):
            continue
        try:
            task = agent_service.get_agent_task(item["id"])
        except KeyError:
            continue
        validation = task.get("validation") or {}
        answer = str(task.get("answer") or "").strip()
        if validation.get("valid") and answer:
            return task
    return None

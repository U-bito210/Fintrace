"""Application service tying the shared CnResearchAgent into workbench tasks.

This layer:
* validates a product request (query length, model configuration, symbol, snapshot);
* queues an ``agent_research`` task and runs the real LLM agent in the shared
  bounded worker pool;
* persists a safe, structured event stream, the final ``ResearchState``, the
  Validator result, and cost / latency usage back onto the task;
* never leaks API keys, absolute server paths, or raw SDK tracebacks.

``blocked`` is a first-class, trusted outcome produced by the Validator — it is
never treated as a system failure.  ``cancelled`` reflects a cooperative stop.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from src.cn import workbench_service
from src.cn.checker.answer_audit import audit_answer
from src.cn.research_agent import CnResearchAgent, infer_required_metrics, infer_required_tools
from src.cn.symbols import normalize_cn_symbol
from src.llms.model_registry import cost_currency, get_model_info


class AgentResearchError(ValueError):
    """Raised for invalid agent-research requests; mapped to typed API errors."""


TERMINAL_AGENT_STATUSES = {"succeeded", "blocked", "failed", "cancelled"}
ACTIVE_AGENT_STATUSES = {"queued", "running"}

#: How many turns one conversation may have, root included. A follow-up re-runs
#: the agent from scratch — it replays earlier answers only as reference text —
#: so every extra turn costs another full trajectory. The cap keeps a long
#: session from growing without bound, and it is enforced at queue time so the
#: UI can say so before the model is called.
MAX_FOLLOWUP_DEPTH = 5


@dataclass(frozen=True)
class AgentResearchRequest:
    query: str
    symbol: str
    snapshot_id: str
    research_as_of: Optional[str] = None
    model_name: str = ""
    temperature: float = 0.0
    max_steps: int = 6
    required_metrics: tuple[str, ...] = ()
    #: Task ID of the turn this one continues. ``None`` starts a new conversation.
    parent_task_id: Optional[str] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_query(query: str) -> str:
    text = (query or "").strip()
    if len(text) < 3:
        raise AgentResearchError("query must be at least 3 characters.")
    if len(text) > 2000:
        raise AgentResearchError("query must be at most 2000 characters.")
    return text


def _validate_research_cutoff(value: str) -> str:
    try:
        datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise AgentResearchError(f"Invalid research_as_of timestamp: {value}") from exc
    return value


def _require_model_configured(model_name: str) -> None:
    """Refuse to launch when the model is unknown or its key is not configured.

    The service never silently switches to another model or to mock, because
    that would make product and benchmark results non-reproducible.
    """
    try:
        info = get_model_info(model_name)
    except KeyError as exc:
        raise AgentResearchError(
            f"Unknown model '{model_name}'. Configure a registered model before running the Agent."
        ) from exc
    if not info.supports_tools:
        raise AgentResearchError(f"Model '{model_name}' does not support tool calling.")
    if not os.getenv(info.api_key_env):
        raise AgentResearchError(
            f"Model '{model_name}' is not configured. Set {info.api_key_env} to enable real-model runs."
        )


def _snapshot_path_for(snapshot_id: str):
    """Locate a snapshot in the workbench snapshot dir (raises KeyError)."""
    return workbench_service._snapshot_path(snapshot_id)


def _resolve_snapshot_payload(snapshot_id: str) -> dict[str, Any]:
    return workbench_service.load_snapshot(snapshot_id)


def start_agent_research(request: AgentResearchRequest) -> dict[str, Any]:
    """Validate and queue a real-model agent-research task.

    Returns the persisted task.  Validation failures raise ``AgentResearchError``
    (mapped by the API) except an unknown snapshot, raised as ``KeyError``.
    """
    query = _validate_query(request.query)
    _require_model_configured(request.model_name)

    symbol_text = request.symbol.strip()
    try:
        symbol = str(normalize_cn_symbol(symbol_text))
    except Exception as exc:
        raise AgentResearchError(f"Invalid A-share symbol: {symbol_text}") from exc

    # Locate the snapshot before queueing so unknown snapshots fail eagerly.
    path = _snapshot_path_for(request.snapshot_id)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("symbol") != symbol:
        raise AgentResearchError(
            f"Snapshot {request.snapshot_id} covers {payload.get('symbol')}, not {symbol}."
        )

    research_as_of = _validate_research_cutoff(request.research_as_of) if request.research_as_of else None
    metrics = tuple(dict.fromkeys(
        [*(str(m).strip() for m in request.required_metrics if str(m).strip()),
         *infer_required_metrics(query)]
    ))
    required_tools = infer_required_tools(query)

    parent_id, turn_index = _resolve_parent(request.parent_task_id, request.snapshot_id)

    task = workbench_service._new_task(symbol, "agent_research")
    task.update({
        "status": "queued", "message": "Agent 研究任务已排队。",
        "snapshot_id": request.snapshot_id, "research_as_of": research_as_of,
        "query": query, "model_name": request.model_name,
        "temperature": request.temperature, "max_steps": int(request.max_steps),
        "required_metrics": list(metrics),
        "required_tools": list(required_tools),
        "parent_task_id": parent_id, "turn_index": turn_index,
        "progress_percent": 0, "events": [],
    })
    workbench_service._record_event(task, "queued", status="queued",
                                    detail="Agent 研究任务已排队，等待真实 LLM 执行。")
    workbench_service._save_task(task)
    workbench_service.TASK_EXECUTOR.submit(_execute_agent_research_task, task["id"])
    return task


def _parent_chain(task_id: str) -> list[dict[str, Any]]:
    """Return the conversation root → … → ``task_id``, oldest first.

    Follows ``parent_task_id``. Bounded by ``MAX_FOLLOWUP_DEPTH`` and cycle-safe:
    a corrupt or hand-edited record can never make this loop forever.
    """
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    current_id = str(task_id or "").strip()
    while current_id and current_id not in seen and len(chain) < MAX_FOLLOWUP_DEPTH + 1:
        seen.add(current_id)
        try:
            task = workbench_service.get_task(current_id)
        except KeyError:
            break
        chain.append(task)
        current_id = str(task.get("parent_task_id") or "").strip()
    chain.reverse()
    return chain


def _resolve_parent(parent_task_id: Optional[str], snapshot_id: str) -> tuple[Optional[str], int]:
    """Validate a follow-up's parent. Returns ``(parent_id, turn_index)``.

    A follow-up must continue the *same* snapshot. Mixing snapshots inside one
    conversation would let a figure quoted from snapshot A be read as if it came
    from snapshot B, which is exactly the provenance hole the evidence ledger
    exists to keep shut.
    """
    parent_id = str(parent_task_id or "").strip() or None
    if not parent_id:
        return None, 0
    try:
        parent = workbench_service.get_task(parent_id)
    except KeyError:
        raise AgentResearchError(f"Unknown parent task: {parent_id}")
    if parent.get("kind") != "agent_research":
        raise AgentResearchError("追问只能接续 agent_research 任务。")
    if parent.get("snapshot_id") != snapshot_id:
        raise AgentResearchError(
            "追问必须基于同一份快照；跨快照接续会让上一轮数字的来源可追溯性失效。"
        )
    depth = len(_parent_chain(parent_id))
    if depth >= MAX_FOLLOWUP_DEPTH:
        raise AgentResearchError(
            f"一轮会话最多 {MAX_FOLLOWUP_DEPTH} 轮追问；已达上限，请发起新的研究。"
        )
    return parent_id, depth


def agent_conversation_thread(task_id: str) -> list[dict[str, Any]]:
    """Browser-safe view of every turn in this conversation, oldest first.

    Each turn carries its own evidence count and validator outcome. Showing them
    together is what makes a follow-up auditable: a reader can see that turn 2
    re-derived its figures instead of inheriting turn 1's.
    """
    turns: list[dict[str, Any]] = []
    for index, task in enumerate(_parent_chain(task_id)):
        if task.get("kind") != "agent_research":
            continue
        research_state = task.get("research_state") or {}
        turns.append({
            "turn_index": index,
            "task_id": task.get("id"),
            "query": task.get("query") or "",
            "answer": task.get("answer") or "",
            "status": task.get("status"),
            "evidence_count": (len(research_state.get("facts") or [])
                                + len(research_state.get("calculations") or [])),
            "tool_calls": len(research_state.get("tool_trace") or []),
            "validation_valid": bool((task.get("validation") or {}).get("valid")),
        })
    return turns


def _followup_history(task: dict[str, Any]) -> list[dict[str, Any]]:
    """The earlier turns to replay to the model, or ``[]`` for a first question.

    Only turns that *passed* the validator are replayed. A blocked answer is
    unverified text; feeding it forward would hand the model a figure it could
    then repeat as if this turn had sourced it.
    """
    parent_id = str(task.get("parent_task_id") or "").strip()
    if not parent_id:
        return []
    return [turn for turn in agent_conversation_thread(parent_id)
            if turn["status"] == "succeeded" and turn["answer"]]


def get_agent_task(task_id: str) -> dict[str, Any]:
    """Return the browser-safe public view of one agent-research task."""
    task = workbench_service.get_task(task_id)
    if task.get("kind") != "agent_research":
        raise KeyError(f"Unknown agent_research task_id: {task_id}")
    return _public_agent_task(task)


def agent_task_events(task_id: str) -> dict[str, Any]:
    """Return the structured, credential-free event stream for a task.

    Workbench status transitions are persisted in ``trace`` while in-flight
    agent events land in ``events``; both are normalised and merged into one
    chronological stream so the UI can render a single timeline.
    """
    task = workbench_service.get_task(task_id)
    if task.get("kind") != "agent_research":
        raise KeyError(f"Unknown agent_research task_id: {task_id}")
    trace_events = [
        {
            "timestamp": entry.get("at"),
            "event": entry.get("event"),
            "status": entry.get("status"),
            "detail": entry.get("detail", ""),
            "metadata": {"evidence_ids": entry.get("evidence_ids") or []},
        }
        for entry in task.get("trace", []) or []
    ]
    rich_events = task.get("events", []) or []
    timeline = sorted(
        [*trace_events, *rich_events],
        key=lambda event: str(event.get("timestamp") or ""),
    )
    return {
        "task_id": task_id,
        "status": task.get("status"),
        "events": timeline,
        "tool_trace": list(task.get("research_state", {}).get("tool_trace", []) or []),
    }


def _public_agent_task(task: dict[str, Any]) -> dict[str, Any]:
    """Strip server internals and bound error text from a task before showing it."""
    public = {key: value for key, value in task.items()
              if key not in {"report_path", "metadata_path", "snapshot_path", "probe_dir"}}
    error = public.get("error")
    if error:
        public["error"] = str(error)[-1000:]
    usage = public.get("usage") or {}
    if isinstance(usage, dict):
        for key in ("cost_usd", "cost_currency", "latency_seconds", "llm_calls", "tool_calls"):
            usage.setdefault(key, None)
    public.setdefault("usage", usage)
    return public


# ---------------------------------------------------------------------------
# Worker (runs on the shared bounded executor)
# ---------------------------------------------------------------------------

def _execute_agent_research_task(task_id: str) -> None:
    with workbench_service.TASK_LOCK:
        task = workbench_service.get_task(task_id)
        if task.get("status") != "queued":
            return
        workbench_service._transition(task, "running", step="agent_started",
                                      message="正在进行真实 LLM Agent 分析。")
    try:
        asyncio.run(_run_agent_research(task_id))
    except Exception as exc:  # noqa: BLE001 — persist a safe, observable failure
        with workbench_service.TASK_LOCK:
            task = workbench_service.get_task(task_id)
            task["error_type"] = type(exc).__name__
            task["error"] = f"{type(exc).__name__}: {exc}"
            task["progress_percent"] = 100
            message, event_detail = _agent_failure_feedback(exc)
            _append_event(task, "task_failed", status="error", detail=event_detail)
            workbench_service._transition(task, "failed", step="task_failed",
                                          message=message)


def _agent_failure_feedback(exc: Exception) -> tuple[str, str]:
    """Return a safe, actionable status for known provider failures.

    The stored error remains available to the local task audit, but the UI must
    not make a user infer an account-credit problem from a generic exception.
    """
    detail = str(exc).casefold()
    if "insufficient balance" in detail or "error code: 402" in detail:
        return (
            "模型账户余额不足，未执行研究工具；充值后可重试。",
            "模型账户余额不足（402）；任务在工具调用前停止，未产生研究结论。",
        )
    return (
        "Agent 执行异常终止；可在解决后重试。",
        "Agent 执行异常终止；原始异常不会在 API 中回显。",
    )


async def _run_agent_research(task_id: str) -> None:
    task = workbench_service.get_task(task_id)
    snapshot_path = _snapshot_path_for(task["snapshot_id"])
    research_as_of = task.get("research_as_of")

    agent = CnResearchAgent(
        snapshot_path=snapshot_path,
        model_name=task["model_name"],
        temperature=float(task.get("temperature", 0.0)),
        max_steps=int(task.get("max_steps", 6)),
        required_metrics=task.get("required_metrics", []) or [],
        required_tools=task.get("required_tools", []) or [],
    )

    started = time.perf_counter()

    def emit(event: dict[str, Any]) -> None:
        if event.get("event") == "task_completed":
            return  # terminal transition is persisted by the caller with the results
        with workbench_service.TASK_LOCK:
            current = workbench_service.get_task(task_id)
            _append_event(current, event["event"], status=event.get("status", "ok"),
                          detail=event.get("detail", ""), metadata=event.get("metadata", {}))
            current["current_step"] = event["event"]
            current["updated_at"] = _now()
            workbench_service._save_task(current)

    def cancellation_requested() -> bool:
        try:
            return bool(workbench_service.get_task(task_id).get("cancellation_requested"))
        except KeyError:
            return False

    state = await agent.run(
        task["query"], research_as_of=research_as_of,
        event_handler=emit, cancellation_check=cancellation_requested,
        history=_followup_history(task),
    )

    latency = time.perf_counter() - started
    validation = dict(state.validation_result or {})
    requested_cancel = bool(workbench_service.get_task(task_id).get("cancellation_requested"))
    answer_text = agent.answer or state.report or ""

    # Instrumentation, never a verdict: see answer_audit's module docstring for the
    # measured reasons it must not gate a conclusion yet.
    answer_audit: dict[str, Any]
    if requested_cancel or not answer_text.strip():
        answer_audit = {"status": "audit_skipped", "blocking": False,
                        "reason": "cancelled_or_empty_answer"}
    else:
        try:
            snapshot_payload = _resolve_snapshot_payload(task["snapshot_id"])
        except (KeyError, OSError, ValueError) as exc:
            snapshot_payload = {}
            answer_audit = {"status": "audit_skipped", "blocking": False,
                            "reason": f"snapshot_unreadable:{type(exc).__name__}"}
        if snapshot_payload:
            answer_audit = audit_answer(
                answer_text, snapshot_payload=snapshot_payload, research_as_of=research_as_of,
            )

    if requested_cancel:
        status, step, message = "cancelled", "task_cancelled", "Agent 已被取消。"
    elif validation.get("valid"):
        status, step, message = "succeeded", "task_completed", "Agent 结论已通过 Validator。"
    else:
        status, step, message = "blocked", "validation_blocked", "Validator 未通过；结论已阻断。"

    with workbench_service.TASK_LOCK:
        current = workbench_service.get_task(task_id)
        current["research_state"] = state.to_dict()
        current["answer"] = agent.answer or state.report
        current["validation"] = validation
        current["answer_audit"] = answer_audit
        current["usage"] = {
            "llm_calls": agent.llm_calls,
            "tool_calls": len(state.tool_trace),
            "cost_usd": round(agent.total_cost, 6),
            # Unit of account for the figure above.  ``None`` = unpriced model,
            # in which case the number is not money and must not be shown as if
            # it were.
            "cost_currency": cost_currency(agent.model_name),
            "latency_seconds": round(latency, 3),
        }
        current["progress_percent"] = 100
        _append_event(current, step, status=status,
                      detail=message, metadata={"status": status})
        workbench_service._transition(current, status, step=step, message=message)


def _append_event(task: dict[str, Any], event: str, *, status: str = "ok",
                  detail: str = "", metadata: dict[str, Any] | None = None,
                  evidence_count: int | None = None) -> None:
    payload = {"timestamp": _now(), "event": event, "status": status,
               "detail": detail, "metadata": metadata or {}}
    task.setdefault("events", []).append(payload)


def agent_research_snapshots() -> list[dict[str, str]]:
    """Return reseachable snapshots for the workbench form (reuses workbench listings)."""
    return workbench_service.list_research()

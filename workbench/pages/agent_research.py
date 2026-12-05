"""AI 研究与账户相关页面（从 workbench.py 迁出，函数体逐字未改）。

这一簇函数互相调用（会话、任务轮询、成本与证据摘要、归档），所以整体迁出，
而不是按"页面"逐个拆。对外导出 agent_research / agent_task_view / agent_research_archive
三个页面函数，其余是它的内部实现。
"""

from __future__ import annotations

import json
import re
from html import escape

import pandas as pd
import streamlit as st

from src.cn import account_service
from src.cn import agent_service

from workbench.data import cached_research_catalog
from workbench.present import (
    _agent_event_icon,
    _agent_event_label,
    _currency_of,
    _railcard_html,
    _seconds_between,
)
from workbench.ui import page_head

__all__ = [
    "account_topbar",
    "agent_research",
    "agent_research_archive",
    "agent_task_view",
]


def account_topbar() -> None:
    """Render compact account access immediately left of Streamlit toolbar actions."""
    account = current_account()
    with st.container(key="account_topbar"):
        label = f"{account['username']}" if account else "登录"
        with st.popover(label, use_container_width=True):
            notice = st.session_state.pop("account_notice", None)
            if notice:
                st.info(notice)
            if account:
                st.caption("当前登录账号")
                st.markdown(f"**{escape(account['username'])}**")
                st.button("退出登录", key="account_logout", on_click=logout_account, width="stretch")
            else:
                login_tab, register_tab = st.tabs(["登录", "注册"])
                with login_tab:
                    with st.form("account_login_form"):
                        username = st.text_input("用户名", key="account_login_username")
                        password = st.text_input("密码", type="password", key="account_login_password")
                        submitted = st.form_submit_button("登录", width="stretch")
                    if submitted:
                        try:
                            _set_authenticated_account(account_service.authenticate_user(username, password))
                        except account_service.AccountError as exc:
                            st.error(str(exc))
                        else:
                            st.rerun()
                with register_tab:
                    with st.form("account_register_form"):
                        username = st.text_input("用户名", key="account_register_username", help="3–32 位字母、数字、下划线或连字符")
                        password = st.text_input("设置密码", type="password", key="account_register_password")
                        confirmation = st.text_input("确认密码", type="password", key="account_register_confirmation")
                        submitted = st.form_submit_button("注册并登录", width="stretch")
                    if submitted:
                        if password != confirmation:
                            st.error("两次输入的密码不一致。")
                        else:
                            try:
                                _set_authenticated_account(account_service.register_user(username, password))
                            except account_service.AccountError as exc:
                                st.error(str(exc))
                            else:
                                st.rerun()

def current_account() -> dict | None:
    """Return the browser session's authenticated local account, if any."""
    user_id = st.session_state.get("account_user_id")
    username = st.session_state.get("account_username")
    if not user_id or not username:
        return None
    return {"id": int(user_id), "username": str(username)}

def _set_authenticated_account(account: dict) -> None:
    """Switch account contexts without carrying another user's open task."""
    st.session_state["account_user_id"] = int(account["id"])
    st.session_state["account_username"] = str(account["username"])
    st.session_state.pop("agent_task_id", None)
    st.session_state.pop("agent_intro_reply", None)

def logout_account() -> None:
    """End the local browser session; persisted research remains untouched."""
    st.session_state.pop("account_user_id", None)
    st.session_state.pop("account_username", None)
    st.session_state.pop("agent_task_id", None)
    st.session_state.pop("agent_intro_reply", None)
    st.session_state["account_notice"] = "已退出登录。"

def start_new_agent_conversation() -> None:
    """Reset the visible thread without discarding its persisted audit trail."""
    previous_task_id = st.session_state.get("agent_task_id")
    if previous_task_id:
        try:
            active = agent_service.get_agent_task(previous_task_id).get("status") in agent_service.ACTIVE_AGENT_STATUSES
        except KeyError:
            active = False
        if active:
            st.session_state["agent_new_conversation_notice"] = (
                "warning", "当前 Agent 仍在运行；请先取消或等待完成，避免丢失正在生成的研究记录。"
            )
            return
    st.session_state.pop("agent_task_id", None)
    st.session_state.pop("agent_intro_reply", None)
    st.session_state["agent_new_conversation_notice"] = (
        "success", "已准备新的研究对话；历史研究仍保留在下方档案中。"
    )

def open_agent_archive(task_id: str) -> None:
    """Open an existing persisted Agent thread with its evidence and audit."""
    st.session_state["agent_task_id"] = task_id
    st.session_state["agent_archive_notice"] = "已打开历史研究；下方保留原始对话、证据数量与执行审计。"

def _agent_cost(public: dict) -> None:
    usage = public.get("usage") or {}
    currency = _currency_of(public.get("model_name") or "")
    raw_cost = usage.get("cost_usd")
    if currency is None:
        # Unpriced model: the number exists but is not money, so it must not be
        # dressed up with a currency symbol.
        cost_value = "未定价" if raw_cost is None else f"{raw_cost}（未知单位）"
        cost_label = "成本（未定价）"
    else:
        symbol = {"USD": "$", "CNY": "¥"}.get(str(currency).upper(), f"{currency} ")
        cost_value = f"{symbol}{raw_cost or 0.0}"
        cost_label = f"成本 ({currency})"
    metric_cols = st.columns(4)
    metric_cols[0].metric("LLM 调用", usage.get("llm_calls") or 0)
    metric_cols[1].metric("工具调用", usage.get("tool_calls") or 0)
    metric_cols[2].metric(cost_label, cost_value)
    metric_cols[3].metric("延迟 (s)", usage.get("latency_seconds") or 0.0)
    metadata = [
        ("任务 ID", public.get("id")), ("状态", public.get("status")),
        ("模型", public.get("model_name")), ("温度", public.get("temperature")),
        ("最大工具轮次", public.get("max_steps")), ("快照", public.get("snapshot_id")),
        ("研究截止时点", public.get("research_as_of")),
        ("创建时间", public.get("created_at")), ("更新时间", public.get("updated_at")),
    ]
    st.table(pd.DataFrame([{"项": key, "值": value} for key, value in metadata]).astype({"值": str}))

def _agent_evidence(public: dict) -> None:
    research_state = public.get("research_state") or {}
    facts = research_state.get("facts", []) or []
    calculations = research_state.get("calculations", []) or []
    st.caption(f"已登记证据：{len(facts)} 个事实 · {len(calculations)} 个计算")
    if facts:
        st.markdown("**事实证据**")
        st.code("\n".join(facts), language=None)
    if calculations:
        st.markdown("**计算证据**")
        st.code("\n".join(calculations), language=None)
    if not facts and not calculations:
        st.caption("没有可展示的证据。")

def _agent_final_answer(public: dict, status: str) -> None:
    validation = public.get("validation") or {}
    if status == "blocked" and not validation.get("valid"):
        st.warning("BLOCKED — Validator 未通过，模型原始结论未经验证，不能作为结果展示。")
        errors = validation.get("errors") or []
        if errors:
            st.markdown("阻断原因：\n" + "\n".join(f"- `{error}`" for error in errors))
        diagnostic = (public.get("research_state") or {}).get("report")
        if diagnostic:
            with st.expander("内部诊断（仅供排查，不作为用户结论）"):
                st.caption(diagnostic)
        return
    if status == "cancelled":
        st.info(public.get("answer") or "研究任务已取消。")
        return
    if status == "failed":
        st.error(f"任务失败：{public.get('error') or '未知异常'}")
        return
    answer = public.get("answer") or (public.get("research_state") or {}).get("report") or ""
    st.markdown(answer)

def _agent_task_poll(task_id: str) -> None:
    """Show the Agent's persisted decision trail while its task is running.

    The panel does not invent a plan or a tool result: every row comes from the
    event callback emitted by ``CnResearchAgent``. This gives the user a live
    view of the actual ReAct loop instead of a generic loading spinner.
    """
    try:
        public = agent_service.get_agent_task(task_id)
    except KeyError:
        st.info("该任务记录已不存在。")
        return
    status = public.get("status", "unknown")
    if status not in agent_service.ACTIVE_AGENT_STATUSES:
        st.rerun(scope="app")
        return
    st.markdown(
        '<div class="sechead"><h4>Agent 正在研究</h4>'
        f'<span class="tag">{escape(str(task_id))}</span></div>',
        unsafe_allow_html=True,
    )
    st.caption(
        f"状态：**{status}** · 当前动作：{_agent_event_label(public.get('current_step'))} · "
        f"更新于 {public.get('updated_at') or '—'}"
    )
    progress = service.get_task_progress(task_id).get("progress_percent")
    st.progress(int(progress or 0), text=public.get("message") or status)
    stream = agent_service.agent_task_events(task_id)
    events = stream.get("events") or []
    with st.status("实时执行轨迹（仅展示已发生的动作）", state="running", expanded=True):
        st.caption("Agent 会先固定 A 股代码和研究截止时点，再按问题决定需要调用哪些工具；没有证据的结论会被 Validator 阻断。")
        if not events:
            st.write("已入队，等待执行器开始。")
        for event in events[-12:]:
            label = _agent_event_label(event.get("event"))
            detail = str(event.get("detail") or "")
            tool_name = (event.get("metadata") or {}).get("tool_name")
            suffix = f" · `{tool_name}`" if tool_name else ""
            suffix += f" · {detail}" if detail else ""
            st.write(f"{_agent_event_icon(event.get('status'))} **{label}**{suffix}")
    if st.button("取消任务", icon=":material/cancel:", key=f"cancel_agent_{task_id}"):
        with st.spinner("正在请求协作式停止…"):
            try:
                st.info(service.cancel_task(task_id)["message"])
            except ValueError as exc:
                st.error(f"无法取消：{exc}")
        st.rerun(scope="app")

def _agent_trace(public: dict, stream: dict) -> None:
    traces = (public.get("research_state") or {}).get("tool_trace", []) or []
    if not traces:
        st.caption("尚无工具执行记录。")
    else:
        rows = []
        for index, trace in enumerate(traces, start=1):
            args_text = json.dumps(trace.get("arguments", {}), ensure_ascii=False)
            if len(args_text) > 200:
                args_text = args_text[:200] + "…"
            rows.append({
                "步骤": index,
                "工具": trace.get("tool_name"),
                "参数": args_text,
                "结果状态": trace.get("result_status"),
                "证据 ID": ", ".join(trace.get("evidence_ids", []) or []),
                "耗时（秒）": _seconds_between(trace.get("started_at"), trace.get("ended_at")),
            })
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    with st.expander("事件流（已脱敏）"):
        event_rows = [
            {"时间": event.get("timestamp"), "事件": event.get("event"),
             "状态": event.get("status"), "说明": event.get("detail", "")}
            for event in (stream.get("events") or [])
        ]
        if event_rows:
            st.dataframe(pd.DataFrame(event_rows), width="stretch", hide_index=True)
        else:
            st.caption("暂无事件。")

def _agent_validator(public: dict) -> None:
    validation = public.get("validation") or {}
    valid = bool(validation.get("valid"))
    if public.get("status") == "blocked" or not valid:
        st.error("已阻断")
        errors = validation.get("errors") or []
        if errors:
            st.markdown("阻断原因：\n" + "\n".join(f"- `{error}`" for error in errors))
        else:
            st.write("Validator 未通过；无详细错误。")
    else:
        st.success("已通过")
        st.write("结论已通过确定性校验器（无需 LLM 复判金融数字）。")

def _render_agent_conversation(task_id: str | None) -> None:
    """Render the persisted, evidence-aware conversation as chat messages."""
    if not task_id:
        st.info("输入你的第一个研究问题开始对话。")
        intro_reply = st.session_state.get("agent_intro_reply")
        if intro_reply:
            with st.chat_message("assistant"):
                st.markdown(intro_reply)
        return
    try:
        thread = agent_service.agent_conversation_thread(task_id)
    except KeyError:
        return
    for turn in thread:
        with st.chat_message("user"):
            st.markdown(
                f'<div class="bubble-user">{escape(str(turn["query"]))}</div>',
                unsafe_allow_html=True,
            )
        with st.chat_message("assistant"):
            if turn["status"] in agent_service.ACTIVE_AGENT_STATUSES:
                st.status("正在检索证据并运行确定性校验…", state="running")
            elif turn["status"] == "succeeded":
                st.markdown(
                    '<span class="badge ai">◆ 模型生成 · 已引用证据 · 需人工复核</span>',
                    unsafe_allow_html=True,
                )
                st.markdown(turn["answer"] or "本轮未返回可展示的结论。")
                st.caption(f"已验证 · 证据 {turn['evidence_count']} 条 · 工具调用 {turn['tool_calls']} 次")
            elif turn["status"] == "blocked":
                st.error("本轮结论未通过 Validator，已阻断，不能作为研究结论。")
            else:
                st.warning(f"本轮未完成：{turn['status']}。")

def _submit_agent_chat_turn(
    prompt: str, item: dict, cutoff: str, model_name: str, temperature: float,
    max_steps: int, parent_task_id: str | None,
) -> None:
    """Queue a first question or a validated follow-up from the chat composer."""
    text = (prompt or "").strip()
    if _is_agent_small_talk(text):
        st.session_state["agent_intro_reply"] = (
            "我是 A 股研究助手，可以基于选定的历史快照完成：\n\n"
            "- 财务表现分析：收入、净利润、利润率及其变化。\n"
            "- 行情与估值分析：RAW 价格、PE、PB 和同行比较。\n"
            "- 数据可信度检查：研究截止时点、证据 ID、缺失项和校验结果。\n\n"
            "请选择研究快照后，可以直接问：\n\n"
            "- `分析这家公司的收入、净利润和利润率变化，并引用证据。`\n"
            "- `比较它的 PE、PB 与同行，并说明数据限制。`\n"
            "- `这份快照的截止时间和数据覆盖情况如何？`\n\n"
            "我会从所选快照中的工具结果取证；没有证据的结论会明确阻断。"
        )
        st.rerun()
        return
    if len(text) < 3:
        st.error("请输入至少 3 个字符的问题。")
        return
    account = current_account()
    if account is None:
        st.warning("请先在左侧账户区登录或注册；登录后才能创建可追溯的个人 Agent 研究档案。")
        return
    try:
        if parent_task_id:
            parent = agent_service.get_agent_task(parent_task_id)
            if parent.get("status") != "succeeded":
                st.error("上一轮未通过 Validator；请新建对话后再提问。")
                return
            request = agent_service.AgentResearchRequest(
                query=text, symbol=parent["symbol"], snapshot_id=parent["snapshot_id"],
                research_as_of=parent.get("research_as_of"), model_name=parent.get("model_name") or "",
                temperature=float(parent.get("temperature") or 0.0),
                max_steps=int(parent.get("max_steps") or 6), parent_task_id=parent_task_id,
            )
        else:
            request = agent_service.AgentResearchRequest(
                query=text, symbol=item["symbol"], snapshot_id=item["id"],
                research_as_of=(cutoff.strip() or None), model_name=model_name.strip(),
                temperature=float(temperature), max_steps=int(max_steps),
            )
        task = agent_service.start_agent_research(request)
        account_service.assign_agent_task(account["id"], task["id"])
        st.session_state.pop("agent_intro_reply", None)
        st.session_state["agent_task_id"] = task["id"]
        st.rerun()
    except agent_service.AgentResearchError as exc:
        st.error(f"无法启动 Agent：{exc}")
    except account_service.AccountError as exc:
        st.error(f"研究已创建但未能写入个人档案：{exc}")
    except KeyError as exc:
        st.error(f"快照或任务不存在：{exc}")

def _is_agent_small_talk(text: str) -> bool:
    """Keep greetings out of the evidence-gated research execution path."""
    normalized = re.sub(r"[\s，,。.!！?？]", "", text).lower()
    return normalized in {
        "hi", "hello", "hey", "你好", "你好啊", "你好呀", "嗨", "哈喽", "在吗", "你是谁",
        "帮助", "help", "功能", "有什么功能", "你有什么功能", "你能做什么", "你可以做什么",
        "你有哪些功能", "怎么使用", "如何使用", "使用方法", "使用帮助",
    }

def agent_research_archive(current_task_id: str | None) -> None:
    """Render leaf Agent threads as a compact, traceable research archive."""
    account = current_account()
    with st.expander("研究档案", expanded=False):
        if account is None:
            st.info("登录后可查看仅属于该账号的可追溯研究档案。")
            return
        owned_task_ids = account_service.agent_task_ids_for_user(account["id"])
        tasks = [
            item for item in service.list_tasks()
            if item.get("kind") == "agent_research" and item.get("id") in owned_task_ids
        ]
        parent_ids = {str(item.get("parent_task_id")) for item in tasks if item.get("parent_task_id")}
        conversations = [item for item in tasks if item.get("id") not in parent_ids]
        archive_notice = st.session_state.pop("agent_archive_notice", None)
        if archive_notice:
            st.info(archive_notice)
        st.caption("每条记录均绑定原始数据版本、研究截止日、对话内容、证据数量和执行审计。")
        if not conversations:
            st.info("尚无已保存的 Agent 研究。完成第一轮研究后会自动归档到当前账号。")
            return
        status_labels = {
            "succeeded": "已验证", "blocked": "已阻断", "failed": "失败",
            "cancelled": "已取消", "running": "进行中", "queued": "排队中",
        }
        for item in conversations[:20]:
            status = str(item.get("status") or "unknown")
            created_at = str(item.get("created_at") or "—").replace("T", " ")[:19]
            cutoff = str(item.get("research_as_of") or "—").replace("T", " ")[:19]
            query = str(item.get("query") or "未记录研究问题").strip()
            with st.container(border=True):
                main, action = st.columns([6, 1], vertical_alignment="center")
                with main:
                    st.markdown(f"**{item.get('symbol') or '未知标的'} · {status_labels.get(status, status)}**")
                    st.caption(f"研究截止 {cutoff} · 创建于 {created_at}")
                    st.write(query[:120] + ("…" if len(query) > 120 else ""))
                with action:
                    st.button(
                        "打开",
                        key=f"open_agent_archive_{item['id']}",
                        disabled=item["id"] == current_task_id,
                        on_click=open_agent_archive,
                        args=(item["id"],),
                    )
        if len(conversations) > 20:
            st.caption(f"仅显示最近 20 条研究档案；共有 {len(conversations)} 条已保存记录。")

def agent_task_view() -> None:
    """Render an audit once, or delegate active-task polling to a fragment."""
    task_id = st.session_state.get("agent_task_id")
    if not task_id:
        return
    try:
        public = agent_service.get_agent_task(task_id)
    except KeyError:
        st.info("该任务记录已不存在。")
        return

    status = public.get("status", "unknown")
    if status in agent_service.ACTIVE_AGENT_STATUSES:
        _agent_task_poll(task_id)
        return

    st.markdown(
        '<div class="sechead"><h4>任务审计</h4>'
        f'<span class="tag">{escape(str(task_id))}</span></div>',
        unsafe_allow_html=True,
    )
    st.caption(f"状态：**{status}** · 当前步骤：{public.get('current_step') or '—'} · 更新于 {public.get('updated_at') or '—'}")
    st.progress(100, text=public.get("message") or status)
    if not st.checkbox("显示本轮审计记录", key=f"show_agent_audit_{task_id}"):
        return

    audit_view = st.radio(
        "审计内容", ["工具轨迹", "证据", "校验结果", "成本与运行信息"],
        horizontal=True, key=f"agent_audit_view_{task_id}",
    )
    if audit_view == "工具轨迹":
        _agent_trace(public, agent_service.agent_task_events(task_id))
    elif audit_view == "证据":
        _agent_evidence(public)
    elif audit_view == "校验结果":
        _agent_validator(public)
    else:
        _agent_cost(public)

def agent_research(selected_snapshot_id: str) -> None:
    """A chat-first, auditable interface to the shared CnResearchAgent.

    A conversation is pinned to one versioned snapshot.  That is deliberately
    stricter than a generic chatbot: changing the snapshot halfway through a
    thread would make an earlier answer's evidence ambiguous.
    """
    page_head("AI Agent 研究 · 逐轮工具 + Validator", "AI Agent 研究", "快照非实时行情")
    st.caption(
        "直接输入问题即可开始对话。每一轮都会重新调用工具并通过 Validator；快照是版本化历史数据，不是实时行情。"
    )
    catalog = cached_research_catalog()
    selected_item = next((item for item in catalog if item["id"] == selected_snapshot_id), None)
    if selected_item is None:
        st.error("侧边栏当前选择的数据版本已不存在；请重新选择后再启动 Agent。")
        return
    cutoff = str(selected_item.get("research_as_of") or selected_item.get("as_of") or "")[:19]
    task_id = st.session_state.get("agent_task_id")
    active = False
    if task_id:
        try:
            active = agent_service.get_agent_task(task_id).get("status") in agent_service.ACTIVE_AGENT_STATUSES
        except KeyError:
            st.session_state.pop("agent_task_id", None)
            task_id = None

    new_conversation_notice = st.session_state.pop("agent_new_conversation_notice", None)
    if new_conversation_notice:
        severity, message = new_conversation_notice
        {"success": st.success, "warning": st.warning}[severity](message)

    origin = "联网更新版本" if selected_item.get("snapshot_origin") == "online_refresh" else "本地基准版本"
    display_cutoff = cutoff.replace("T", " ") if cutoff else "未记录"

    # D5 布局：会话与审计占主栏，任务上下文/参数走右栏信息卡（纯只读）。
    chat_col, rail_col = st.columns([3.1, 1])
    with chat_col:
        settings_disabled = bool(task_id)
        with st.expander("研究设置", expanded=not bool(task_id)):
            st.markdown("##### 分析参数")
            model_name = st.text_input("模型", value="deepseek-v4-flash", key="agent_model", disabled=settings_disabled)
            with st.expander("高级参数（默认：6 轮 · 随机性 0）", expanded=False):
                st.caption("默认设置优先保证研究过程稳定、可复现，并限制单轮执行时间。")
                c1, c2 = st.columns(2)
                with c1:
                    max_steps = st.number_input("最大工具轮次", min_value=1, max_value=10, value=6, step=1,
                                                key="agent_max_steps", disabled=settings_disabled,
                                                help="单轮研究最多可进行多少次模型决策和工具调用。")
                with c2:
                    temperature = st.number_input("回答随机性", min_value=0.0, max_value=1.0, value=0.0, step=0.1,
                                                  key="agent_temperature", disabled=settings_disabled,
                                                  help="0 表示更稳定、可复现的输出；数值越高，回答措辞越多样。")
            st.caption("研究截止日固定为侧边栏选定版本的截止日；问题中的日期不会改写它。历史价格覆盖不足时，工具会明确返回数据缺口。")
        _render_agent_conversation(task_id)
        agent_task_view()
        agent_research_archive(task_id)
    with rail_col:
        st.button(
            "新建对话",
            icon=":material/add_comment:",
            key="agent_new_conversation",
            on_click=start_new_agent_conversation,
            width="stretch",
        )
        st.markdown(
            _railcard_html(
                "研究上下文 · 已同步侧边栏",
                [
                    ("研究对象", f"{selected_item['name']} · {selected_item['symbol']}"),
                    ("数据版本", origin),
                    ("研究截止", display_cutoff),
                ],
            ),
            unsafe_allow_html=True,
        )
        if task_id:
            try:
                task_public = agent_service.get_agent_task(task_id)
                task_snapshot_id = task_public.get("snapshot_id")
            except KeyError:
                task_public = {}
                task_snapshot_id = None
            if task_snapshot_id and task_snapshot_id != selected_snapshot_id:
                st.warning("当前会话已锁定在另一份数据版本。新建对话后，Agent 才会使用侧边栏当前选择。")
            else:
                st.caption("本会话已锁定侧边栏当前选择的数据版本与模型。")
            st.markdown(
                _railcard_html(
                    "会话与参数",
                    [
                        ("任务 ID", str(task_id)),
                        ("状态", str(task_public.get("status") or "—")),
                        ("模型", str(model_name or "—")),
                        ("随机性", f"{float(temperature):.1f}"),
                        ("最大轮次", str(int(max_steps))),
                        ("更新于", str(task_public.get("updated_at") or "—")),
                    ],
                ),
                unsafe_allow_html=True,
            )
        else:
            st.caption("本轮将直接使用侧边栏当前选择的数据版本；无需再次选择股票。")

    chat_disabled = active
    if task_id and not active:
        try:
            current = agent_service.get_agent_task(task_id)
            thread = agent_service.agent_conversation_thread(task_id)
            if current.get("status") != "succeeded":
                chat_disabled = True
                st.caption("上一轮未通过 Validator；请点击“新建对话”后继续研究。")
            elif len(thread) >= agent_service.MAX_FOLLOWUP_DEPTH:
                chat_disabled = True
                st.caption(f"本会话已达 {agent_service.MAX_FOLLOWUP_DEPTH} 轮上限；请点击“新建对话”继续。")
        except KeyError:
            chat_disabled = True

    prompt = st.chat_input(
        "例如：分析最新财报的收入、净利润和总资产变化，并引用证据。",
        disabled=chat_disabled,
        key="agent_chat_input",
    )
    if prompt:
        _submit_agent_chat_turn(
            prompt, selected_item, cutoff, model_name, temperature, max_steps, task_id,
        )

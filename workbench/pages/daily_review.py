"""每日复盘页（从 ``workbench.py`` 迁出，函数体逐字未改）。

依赖全部来自分层后的模块：``workbench.ui``（页头 / 表格助手）、``workbench.styles``
（调色板）与只读服务 ``workbench_service``。**不再反向 import 入口脚本**——入口是
脚本，import 它会执行 ``set_page_config``。
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from html import escape

import pandas as pd
import plotly.express as px
import streamlit as st

from src.cn import workbench_service as service
from src.cn.daily_review.report import render_report_html

from workbench.styles import APPLE_TOKENS
from workbench.ui import _ledger_table_html, page_head


def daily_review() -> None:
    """Read-only market breadth review built from versioned local snapshots,
    with an optional on-demand live acquisition button."""
    page_head("每日复盘 · 市场广度", "每日复盘 · 市场广度", "默认离线 · 可点播实时")
    st.caption("默认离线演示；点击下方按钮可按需拉取 Tushare 实时数据。缺数据标注「未覆盖」，离线演示快照明确标记 synthetic_demo。")

    # ---- On-demand live acquisition bar ----
    acq_col1, acq_col2, acq_col3 = st.columns([3, 1.5, 1.5])
    with acq_col1:
        # Default: today in YYYYMMDD format; user can override.
        today_str = date.today().strftime("%Y%m%d")
        live_date = st.text_input(
            "采集日期（YYYYMMDD）",
            value=today_str,
            key="dr_live_date",
            help="仅支持已过去的交易日。周末/节假日/盘中时段会拦截并提示；建议填最近完整交易日（如上周五）。",
        )
    with acq_col2:
        if st.button("📡 获取实时数据", key="dr_acquire_btn", type="primary",
                     help="混合实时采集：指数 Tushare + 涨停/板块/广度/资金流 AkShare（免费源）。\n需要 .env 中已配置 TUSHARE_TOKEN；任一源不可用对应模块留空，绝不编数据。"):
            # --- Date validation: block future / same-day during market hours ---
            _date_err = None
            try:
                ld = datetime.strptime(live_date, "%Y%m%d").date()
                now = datetime.now()
                today_val = now.date()
                if ld > today_val:
                    _date_err = f"日期 {live_date} 是未来日期，无法采集。请填已过去的交易日。"
                elif ld == today_val:
                    # Chinese A-share market: 9:30-11:30, 13:00-15:00 Mon-Fri
                    _hour = now.hour
                    _wd = now.weekday()  # 0=Mon ... 6=Sun
                    if _wd >= 5:
                        _date_err = f"今天 {live_date} 是周末，休市。请填最近交易日（如上周五）。"
                    elif _hour < 16:
                        _date_err = (
                            f"今天 {live_date} 尚在交易时段内（当前 {_hour}:{now.minute:02d}），"
                            f"Tushare 盘后数据尚未更新。建议填最近完整交易日（如上周五），"
                            f"或等到 16:00 后再试。"
                        )
            except ValueError:
                _date_err = f"日期格式错误：'{live_date}' 不是有效的 YYYYMMDD 格式。"

            if _date_err:
                st.warning(_date_err, icon=":material/event_busy:")
            else:
                with st.spinner(f"正在混合采集（Tushare + AkShare + LLM润色）{live_date} 的实时数据…"):
                    try:
                        result = service.acquire_live_daily_review(live_date)
                        if result["status"] == "ok":
                            st.success(result["message"], icon=":material/cloud_done:")
                            st.session_state["dr_auto_select_snapshot"] = result.get("snapshot_id")
                            st.rerun()
                        elif result["status"] in ("partial_error", "partial"):
                            st.warning(result["message"], icon=":material/warning:")
                            st.session_state["dr_auto_select_snapshot"] = result.get("snapshot_id")
                            st.rerun()
                        else:
                            st.error(result["message"], icon=":material/error:")
                    except Exception as exc:
                        st.error(f"采集过程出错：{type(exc).__name__}: {str(exc)[:200]}", icon=":material/error:")
    with acq_col3:
        st.markdown("")
        st.markdown("")
        st.caption("💡 默认离线，按需实时；热点由 DeepSeek 润色")

    st.divider()

    reviews = service.list_daily_reviews()
    if not reviews:
        st.info("尚未发现本地市场复盘快照。可运行 `scripts\\collect_daily_review.py` 生成离线演示快照，"
                "或通过上方「获取实时数据」按钮触发。")
        return

    labels = {f"{item['review_as_of']} · {item['id']}": item["id"] for item in reviews}
    label_list = list(labels)

    # ---- 防御性取值工具（防止单点 None 导致整页渲染中止）----
    def _safe_get(d, *keys, default=None):
        cur = d
        for k in keys:
            if cur is None:
                return default
            if isinstance(cur, dict):
                cur = cur.get(k, default)
            elif isinstance(cur, (list, tuple)) and isinstance(k, int):
                try:
                    cur = cur[k]
                except (IndexError, TypeError):
                    return default
            else:
                return default
        return cur if cur is not None else default

    def _safe_detail(sid, kind):
        try:
            return service.daily_review_detail(sid, kind) or {}
        except Exception:
            return {}

    def _fmt_num(value, pattern):
        """Format an optional service number for display; never invent a value."""
        try:
            return pattern.format(value)
        except (TypeError, ValueError):
            return "—"

    # Determine default index: auto-select newly acquired snapshot if available.
    auto_id = st.session_state.pop("dr_auto_select_snapshot", None)
    new_label = None
    if auto_id:
        for lbl, sid in labels.items():
            if sid == auto_id:
                new_label = lbl
                break
        if new_label is not None:
            # 关键修复：清除持久化的 widget state，使新的 index 真正生效
            st.session_state.pop("daily_review_picker", None)

    default_index = 0
    if new_label is not None:
        for idx, lbl in enumerate(label_list):
            if lbl == new_label:
                default_index = idx
                break

    selected = st.selectbox("复盘快照", label_list, index=default_index, key="daily_review_picker")
    snapshot_id = labels.get(selected) if selected in labels else None
    if not snapshot_id:
        # 选择已过期（label 与 id 映射错位）：重置后重跑，避免后续对 None 深度索引
        st.session_state.pop("daily_review_picker", None)
        st.warning("复盘快照选择已过期，正在重新加载列表…")
        st.rerun()

    try:
        summary = service.daily_review_summary(snapshot_id) or {}
    except Exception:
        summary = {}
    panorama = _safe_detail(snapshot_id, "panorama")
    hotspots = _safe_detail(snapshot_id, "hotspots")

    # 顶层字段全部经 _safe_get，杜绝 summary["validation"]["status"] 这类 KeyError/TypeError
    synth = bool(_safe_get(summary, "is_synthetic_demo", default=False))
    validation = _safe_get(summary, "validation", default={}) or {}
    gate_status = validation.get("status", "unknown")
    conclusion_allowed = bool(validation.get("conclusion_allowed", False))
    st.markdown(
        f'<div class="statusbar">'
        f'<span class="badge snapshot">复盘时点 {_safe_get(summary, "review_as_of", default="?")}</span>'
        f'<span class="badge {"warning" if synth else "verified"}">'
        f'{"离线演示 synthetic_demo" if synth else "来源 " + str(_safe_get(summary, "provider", default="?"))}</span>'
        f'<span class="badge {"blocked" if gate_status == "blocked" else "verified"}">校验 {gate_status}</span>'
        f'<span class="badge neutral">确定性结论 {"允许" if conclusion_allowed else "阻断"}</span>'
        f'<span class="badge neutral">指数 {_safe_get(summary, "index_count", default=0)} · '
        f'板块 {_safe_get(summary, "sector_count", default=0)} · 涨停 {_safe_get(summary, "limit_up_count", default=0)}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
    if synth:
        st.warning("当前为离线演示快照（synthetic_demo），数值仅供架构演示，不代表真实行情，绝不用于实盘决策。", icon=":material/shield:")

    # ---- Full HTML report: render locally inline (no API server dependency) ----
    try:
        snapshot = service.load_market_review(snapshot_id)
        html_bytes = render_report_html(snapshot).encode("utf-8")
    except Exception as exc:
        html_bytes = None
        st.error(f"完整报告渲染失败：{exc}", icon=":material/error:")
    if html_bytes is not None:
        with st.expander("📄 在页面内完整查看报告 ↓（点击展开，无需额外服务）", expanded=False):
            st.caption(
                f"选中快照：`{snapshot_id}` · 大小 "
                f"{len(html_bytes)//1024} KB · 数据全部带 evidence_id 并标注 synthetic_demo。"
            )
            st.iframe(html_bytes.decode("utf-8"), height=1800)
        d_col1, d_col2 = st.columns([1, 3])
        with d_col1:
            st.download_button(
                "⬇️ 下载 HTML 报告",
                data=html_bytes,
                file_name=f"{snapshot_id}.html",
                mime="text/html",
                help="下载到本地后任意浏览器打开（同样不依赖 API）。",
            )
        with d_col2:
            st.caption(
                "页内查看与下载均在 streamlit 进程内完成，不依赖 uvicorn。"
                "如启 `uvicorn api:app` 也可通过 `"
                f"{os.getenv('FINTRACE_API_BASE', 'http://localhost:8000')}"
                f"/api/daily-review/{snapshot_id}/report` 获取同一份 HTML。"
            )

    # 各渲染小节独立容错：单点模块缺失/异常 -> 仅显示「未覆盖」，不崩整页
    st.markdown(
        '<div class="sechead"><h4>指数收盘</h4>'
        '<span class="tag">快照读数 · 涨红跌绿</span></div>',
        unsafe_allow_html=True,
    )
    try:
        indices = _safe_get(panorama, "sections", "index_closing", "indices", default=[]) or []
        if not indices:
            st.info("指数收盘数据未覆盖。")
        else:
            tiles = []
            for item in indices:
                name = escape(str(item.get("index_name", "?")))
                ev = escape(str(item.get("evidence_id", "?")))
                close = item.get("close")
                close_txt = f"{close:,.2f}" if isinstance(close, (int, float)) else "—"
                pc = item.get("pct_change") or 0
                color = APPLE_TOKENS["quote_up"] if pc >= 0 else APPLE_TOKENS["quote_down"]
                sign = "+" if pc >= 0 else ""
                chg = item.get("change")
                amt = item.get("amount_yi")
                if isinstance(chg, (int, float)) and isinstance(amt, (int, float)):
                    chg_txt = f"{sign}{pc:.2f}% ({sign}{chg:.2f}) · 额 {amt:.0f}亿"
                else:
                    chg_txt = f"{sign}{pc:.2f}%"
                tiles.append(
                    f'<div class="idxtile"><div class="lab"><span>{name}</span>'
                    f'<span class="ev">{ev}</span></div>'
                    f'<div class="num">{close_txt}</div>'
                    f'<div class="chg" style="color:{color}">{escape(chg_txt)}</div></div>'
                )
            st.markdown(f'<div class="idxrow">{"".join(tiles)}</div>', unsafe_allow_html=True)
    except Exception:
        st.info("指数收盘数据渲染失败（未覆盖）。")

    st.markdown(
        '<div class="sechead"><h4>市场广度</h4>'
        '<span class="tag">收盘统计 · 服务层汇总</span></div>',
        unsafe_allow_html=True,
    )
    try:
        chars = _safe_get(panorama, "sections", "market_characteristics", default={}) or {}
        if chars.get("up_count") is not None:
            breadth_rows = [
                {"指标": "上涨家数", "数值": _fmt_num(chars.get("up_count"), "{:,}")},
                {"指标": "下跌家数", "数值": _fmt_num(chars.get("down_count"), "{:,}")},
                {"指标": "红盘占比", "数值": _fmt_num(chars.get("up_ratio_percent"), "{:.1f}%")},
                {"指标": "涨停 / 跌停", "数值": (
                    f"{_fmt_num(chars.get('limit_up_count'), '{:,}')} / "
                    f"{_fmt_num(chars.get('limit_down_count'), '{:,}')}"
                )},
                {"指标": "成交额合计", "数值": _fmt_num(chars.get("total_amount_yi"), "{:,.0f} 亿")},
            ]
            st.markdown(_ledger_table_html(breadth_rows), unsafe_allow_html=True)
        else:
            st.caption("市场广度数据未覆盖；不以上涨家数等口径推算。")
    except Exception:
        st.info("市场广度渲染失败（未覆盖）。")

    st.markdown(
        '<div class="sechead"><h4>板块涨幅</h4>'
        '<span class="tag">热点板块 · 涨红跌绿</span></div>',
        unsafe_allow_html=True,
    )
    try:
        sectors = _safe_get(hotspots, "sections", "hot_sectors", "items", default=[]) or []
        if sectors:
            sdf = pd.DataFrame(sectors)
            fig = px.bar(
                sdf, x="sector_name", y="pct_change", color="pct_change",
                color_continuous_scale=[APPLE_TOKENS["quote_down"], APPLE_TOKENS["surface_chip_translucent"], APPLE_TOKENS["quote_up"]],
                custom_data=["sector_type", "leading_stock", "net_inflow_yi", "evidence_id"],
            )
            fig.update_traces(hovertemplate=(
                "板块: %{x}<br>涨幅: %{y:.2f}%<br>类型: %{customdata[0]}<br>领涨: %{customdata[1]}"
                "<br>净流入: %{customdata[2]:.1f}亿<br>Evidence: %{customdata[3]}<extra></extra>"))
            fig.update_layout(height=360, paper_bgcolor=APPLE_TOKENS["canvas"], plot_bgcolor=APPLE_TOKENS["canvas"],
                              margin=dict(l=15, r=15, t=30, b=80), yaxis_title="%", xaxis_title="")
            fig.update_coloraxes(showscale=False)
            st.plotly_chart(fig, width="stretch", key=f"dr_sector_{snapshot_id}")
        else:
            st.info("板块数据未覆盖。")
    except Exception:
        st.info("板块涨幅渲染失败（未覆盖）。")

    left, right = st.columns(2)
    with left:
        st.markdown(
            '<div class="sechead"><h4>连板天梯</h4>'
            '<span class="tag">涨停动力学</span></div>',
            unsafe_allow_html=True,
        )
        try:
            ladder = _safe_get(panorama, "sections", "stock_dynamics", "ladder", default=[]) or []
            if ladder:
                ldf = pd.DataFrame(ladder)[["name", "board_days", "close", "pct_change", "limit_order_yi", "logic"]]
                st.dataframe(ldf, width="stretch", hide_index=True,
                             column_config={"name": "名称", "board_days": "连板", "close": st.column_config.NumberColumn("价", format="%.2f"),
                                            "pct_change": "涨%", "limit_order_yi": "封单(亿)", "logic": "逻辑"})
            else:
                st.info("涨停天梯未覆盖。")
        except Exception:
            st.info("涨停天梯渲染失败（未覆盖）。")
        st.markdown(
            '<div class="sechead"><h4>主力净流入 TOP</h4>'
            '<span class="tag">资金流向 · 单位 亿元</span></div>',
            unsafe_allow_html=True,
        )
        try:
            inflow = _safe_get(hotspots, "sections", "top_net_inflow", "items", default=[]) or []
            if inflow:
                idf = pd.DataFrame(inflow)
                st.dataframe(idf, width="stretch", hide_index=True,
                             column_config={"name": "名称", "net_inflow_yi": st.column_config.NumberColumn("净流入(亿)", format="%.1f"),
                                            "main_inflow_yi": "主买(亿)", "evidence_id": "Evidence"})
            else:
                st.info("主力净流入未覆盖。")
        except Exception:
            st.info("主力净流入渲染失败（未覆盖）。")
    with right:
        st.markdown(
            '<div class="sechead"><h4>全景复盘结论</h4>'
            '<span class="tag">服务层汇总</span></div>',
            unsafe_allow_html=True,
        )
        try:
            st.write(_safe_get(panorama, "sections", "index_closing", "summary", default="（无结论）"))
            dev = _safe_get(panorama, "sections", "deviation_review", default={}) or {}
            if dev.get("supported"):
                st.write(dev["observation"])
            st.caption("次日推演 / 宏观快照：离线快照未覆盖，不输出确定性预测。")
        except Exception:
            st.info("全景复盘结论渲染失败（未覆盖）。")
        st.markdown(
            '<div class="sechead"><h4>热点题材</h4>'
            '<span class="tag">AI 润色已逐条标注</span></div>',
            unsafe_allow_html=True,
        )
        try:
            themes = _safe_get(panorama, "sections", "core_drivers", "themes", default=[]) or []
            if not themes:
                st.info("热点题材未覆盖。")
            for theme in themes:
                with st.container(border=True):
                    st.markdown(f"**{theme.get('theme_name', '?')}**")
                    if theme.get("ai_generated") and theme.get("ai_summary"):
                        st.markdown(f"{theme.get('ai_summary', '')}  `AI 润色`")
                        with st.popover("查看原始新闻"):
                            st.write(theme.get("driver", ""))
                            links = theme.get("news_links") or []
                            if links:
                                st.markdown("来源：" + "  ".join(f"[链接]({u})" for u in links if u))
                    else:
                        st.write(theme.get("driver", ""))
                    st.caption("相关：" + "、".join(theme.get("related_stocks") or []) + f" · <span class='evidence'>{theme.get('evidence_id', '?')}</span>", unsafe_allow_html=True)
        except Exception:
            st.info("热点题材渲染失败（未覆盖）。")

    with st.expander("证据抽屉 · Evidence", expanded=False):
        try:
            recs = panorama.get("evidence_records", []) or []
            if recs:
                rdf = pd.DataFrame([
                    {"Evidence ID": r.get("evidence_id"), "指标": r.get("metric"), "数值": r.get("value"),
                     "单位": r.get("unit"), "期间": r.get("period"), "来源": r.get("source")}
                    for r in recs
                ])
                st.dataframe(rdf, width="stretch", hide_index=True, height=360,
                             column_config={"Evidence ID": "Evidence ID",
                                            "数值": st.column_config.NumberColumn("数值", format="%.4f")})
                export = {"snapshot_id": snapshot_id, "research_as_of": panorama.get("research_as_of"),
                          "validation": panorama.get("validation"), "evidence_records": recs}
                st.download_button("下载全部证据（JSON）", json.dumps(export, ensure_ascii=False, indent=2),
                                   f"{snapshot_id}_evidence.json", "application/json", icon=":material/download:")
            else:
                st.info("该快照暂无可导出数值证据。")
        except Exception:
            st.info("证据抽屉渲染失败（未覆盖）。")

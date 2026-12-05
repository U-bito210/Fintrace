"""工作台视觉层：调色板、Plotly 模板与全局 CSS。

从 ``workbench.py`` 原样抽出（逐字未改），拆分的目的是让入口脚本只负责编排。
``style()`` 同时做三件事：注入 CSS、注册 Plotly 模板、设置页面元信息。
"""

from __future__ import annotations

import importlib

import plotly.graph_objects as go
import streamlit as st


APPLE_TOKENS = {
    "ink": "#191610",
    "ink_muted_48": "#A49B8A",
    "ink_muted_64": "#7A7264",
    "ink_muted_80": "#4A443A",
    "primary": "#2B4A8B",
    "primary_focus": "#24407A",
    "primary_on_dark": "#7FA3D8",
    "primary_wash": "rgba(43, 74, 139, .08)",
    # Chart series: revenue bars / profit line / incumbent volume bars.  Kept
    # here so no figure carries a hardcoded colour of its own.
    "chart_bar": "#6D8FD5",
    "chart_line": "#8A7A5C",
    "canvas": "#FFFFFF",
    "parchment": "#F6F2E9",
    "pearl": "#FAF8F3",
    "surface_chip_translucent": "#D8CFC0",
    "divider_soft": "#EFE9DC",
    "hairline": "#E7E0D2",
    "tile_dark": "#26221C",
    "success_bg": "#E9F3EC",
    "success_fg": "#1F8A5D",
    "warning_bg": "#F7EED8",
    "warning_fg": "#9A6B14",
    "blocked_bg": "#F8E9E6",
    "blocked_fg": "#B5544A",
    "snapshot_bg": "#F1EDE2",
    "snapshot_fg": "#7A7264",
    # A-share market semantics: 涨红跌绿 (only for quote / context where it
    # matches real trading conventions).  Brand color is never used for these.
    "quote_up": "#C53A3A",
    "quote_down": "#1F8A5D",
    "evidence": "#2B4A8B",
}


def _plotly_template() -> go.layout.Template:
    """Return an Apple-inspired Plotly template shared across the workbench."""
    template = go.layout.Template()
    template.layout.paper_bgcolor = APPLE_TOKENS["canvas"]
    template.layout.plot_bgcolor = APPLE_TOKENS["canvas"]
    template.layout.font = dict(
        family="Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', 'Sarasa Gothic SC', sans-serif",
        color=APPLE_TOKENS["ink"],
        size=13,
    )
    template.layout.title = dict(
        font=dict(size=15, color=APPLE_TOKENS["ink"], family="Inter, 'Sarasa Gothic SC', sans-serif"),
        x=0.02, xanchor="left",
    )
    template.layout.margin = dict(l=16, r=16, t=46, b=16)
    template.layout.xaxis = dict(
        showgrid=False, showline=False, zeroline=False,
        tickfont=dict(size=11, color=APPLE_TOKENS["ink_muted_48"]),
    )
    template.layout.yaxis = dict(
        showgrid=True, gridcolor=APPLE_TOKENS["divider_soft"],
        zeroline=False, showline=False,
        tickfont=dict(size=11, color=APPLE_TOKENS["ink_muted_48"]),
    )
    template.layout.colorway = [
        APPLE_TOKENS["primary"],  # Action Blue — first/primary
        "#8A7A5C",                # teal accent (was #0F766E in old theme)
        "#6D8FD5",                # muted blue (matches the existing financial bars)
        APPLE_TOKENS["quote_up"],
        APPLE_TOKENS["quote_down"],
        APPLE_TOKENS["warning_fg"],
        "#8E8E93",                # neutral gray
    ]
    template.layout.legend = dict(
        orientation="h", y=1.1, x=0, xanchor="left",
        font=dict(size=12, color=APPLE_TOKENS["ink"]),
        bgcolor="rgba(0,0,0,0)",
    )
    return template


def style() -> None:
    """Inject Apple-inspired CSS, register Plotly template, and set page meta."""
    t = APPLE_TOKENS
    px = importlib.import_module("plotly.io").templates
    px["fintrace_apple"] = _plotly_template()  # type: ignore[index]
    # Make Apple-inspired colors + fonts the workbench default so every
    # fig.update_layout / px.* call inherits them automatically.
    px.default = "fintrace_apple"

    st.set_page_config(
        page_title="FinTrace-CN | 研究工作台",
        page_icon="◈",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        f"""<style>
:root {{
  --ink: {t['ink']};
  --muted: {t['ink_muted_48']};
  --line: {t['hairline']};
  --parchment: {t['parchment']};
  --primary: {t['primary']};
  --evidence: {t['evidence']};
  --quote-up: {t['quote_up']};
  --quote-down: {t['quote_down']};
}}
/* Apple-first font stack: SF Pro on macOS/iOS, Inter for cross-platform,
   Sarasa Gothic SC for Chinese characters. */
html, body, .stApp, [data-testid="stMarkdownContainer"], .stMarkdown, p, li, span, label {{
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'SF Pro Text',
               'PingFang SC', 'Sarasa Gothic SC', 'Segoe UI', Roboto,
               'Helvetica Neue', Arial, sans-serif !important;
  -webkit-font-smoothing: antialiased;
  color: var(--ink);
}}
/* Restore Streamlit Material Symbols icon font; the global span override above
   otherwise renders icon ligatures (e.g. expand_more) as literal text. */
span[style*="Material Symbols Rounded"],
span[class*="material"],
span[class*="stIcon"],
span[data-testid*="Icon"] {{
  font-family: 'Material Symbols Rounded' !important;
}}
.stApp {{ background: {t['canvas']}; }}
/* Sub-nav: parchment frosted look (Apple sub-nav-frosted analog). */
section[data-testid="stSidebar"] {{
  background: {t['parchment']};
  border-right: 1px solid {t['divider_soft']};
  min-width: 272px;
  max-width: 300px;
}}
section[data-testid="stSidebar"] * {{ color: {t['ink']} !important; }}
/* The legacy radio remains in the DOM for automation/deep-link compatibility;
   grouped buttons below are the readable interaction surface. */
section[data-testid="stSidebar"] [data-testid="stRadio"] {{ display: none; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] {{
  border: 0 !important;
  border-bottom: 1px solid {t['divider_soft']} !important;
  border-radius: 0 !important;
  background: transparent !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary {{
  padding: 0.55rem 0.2rem !important;
  font-size: 0.72rem !important;
  font-weight: 700 !important;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: {t['ink_muted_64']} !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] [data-testid="stVerticalBlock"] {{
  gap: 0.18rem !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button {{
  justify-content: flex-start;
  text-align: left;
  border: 0 !important;
  border-radius: 8px !important;
  padding: 0.42rem 0.62rem !important;
  min-height: 2rem;
  font-size: 0.86rem;
  font-weight: 500 !important;
  background: transparent !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button:hover {{
  background: rgba(0, 102, 204, 0.08) !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button[kind="primary"] {{
  background: rgba(0, 102, 204, 0.12) !important;
  color: {t['primary']} !important;
  font-weight: 700 !important;
}}
section[data-testid="stSidebar"] .stRadio label {{
  border-radius: 8px;
  padding: 8px 10px;
  transition: background 120ms ease;
}}
section[data-testid="stSidebar"] .stRadio label:hover {{
  background: rgba(0, 102, 204, 0.08);
}}
.block-container {{
  padding: 1.6rem 2.4rem 2.4rem;
  max-width: 1480px;
}}
/* Page eyebrows / section heads */
.eyebrow {{
  color: {t['ink_muted_48']};
  font-size: 0.74rem;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  font-weight: 700;
  margin-bottom: 0.4rem;
}}
h1 {{
  font-size: 2.0rem !important;
  letter-spacing: -0.035em !important;
  font-weight: 700 !important;
  margin-bottom: 0.2rem !important;
  color: {t['ink']};
}}
h2 {{
  font-size: 1.5rem !important;
  letter-spacing: -0.02em !important;
  font-weight: 600 !important;
  margin-top: 1.5rem !important;
  color: {t['ink']};
}}
h3 {{
  font-size: 1.1rem !important;
  font-weight: 600 !important;
  color: {t['ink']};
  margin-top: 1.2rem !important;
  margin-bottom: 0.4rem !important;
}}
.subline {{ color: var(--muted); font-size: 0.92rem; }}

/* Status bar (capsule pill row) */
.statusbar {{
  display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem;
  padding: 0.7rem 0.9rem; background: {t['canvas']};
  border: 1px solid {t['divider_soft']}; border-radius: 14px;
  margin: 0.9rem 0 1.1rem;
}}
.badge {{
  display: inline-flex; align-items: center; gap: 0.32rem;
  padding: 0.28rem 0.7rem; border-radius: 9999px;
  font-size: 0.74rem; font-weight: 600;
  border: 1px solid transparent;
}}
.verified {{ background: {t['success_bg']}; color: {t['success_fg']}; }}
.warning {{ background: {t['warning_bg']}; color: {t['warning_fg']}; }}
.blocked {{ background: {t['blocked_bg']}; color: {t['blocked_fg']}; }}
.snapshot {{ background: {t['snapshot_bg']}; color: {t['snapshot_fg']}; }}
.neutral {{ background: {t['parchment']}; color: {t['ink_muted_80']}; border-color: {t['divider_soft']}; }}
.up {{ color: {t['quote_up']}; font-weight: 600; }}
.down {{ color: {t['quote_down']}; font-weight: 600; }}

/* Metric cards (Apple hairline + zero shadow) */
[data-testid="stMetric"] {{
  background: {t['canvas']};
  border: 1px solid {t['divider_soft']};
  border-radius: 14px;
  padding: 1.0rem 1.1rem;
  min-height: 120px;
}}
[data-testid="stMetricLabel"] {{
  color: {t['ink_muted_48']};
  font-weight: 600;
  font-size: 0.78rem;
  letter-spacing: 0.02em;
}}
[data-testid="stMetricValue"] {{
  color: {t['ink']};
  font-size: 1.6rem;
  font-weight: 700;
  letter-spacing: -0.02em;
}}
[data-testid="stMetricDelta"] {{ font-size: 0.78rem; }}

/* Container with border → use as utility card */
div[data-testid="stVerticalBlockBorderWrapper"] > div,
.stContainer[data-testid="stContainer"]:has(> div[data-testid="stVerticalBlock"]),
.stContainer[border="True"] {{
  background: {t['canvas']};
  border: 1px solid {t['divider_soft']} !important;
  border-radius: 14px !important;
  padding: 1rem 1.2rem;
  box-shadow: none !important;
}}

/* Evidence id style — link-blue mono, the one place where a true link
   colour is allowed. */
.evidence {{
  color: {t['evidence']};
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.78rem; font-weight: 600;
}}

/* Warning / blocked callout cards: hairline + 3px left border, no shadow */
.warn {{
  border-left: 3px solid {t['warning_fg']};
  background: {t['warning_bg']};
  padding: 0.75rem 0.95rem; border-radius: 8px;
  color: {t['warning_fg']};
}}
.blocked-card {{
  border-left: 3px solid {t['blocked_fg']};
  background: {t['blocked_bg']};
  padding: 0.75rem 0.95rem; border-radius: 8px;
  color: {t['blocked_fg']};
}}

/* Pill buttons — Apple action grammar (radius 9999, blue fill). */
.stButton > button,
.stDownloadButton > button,
.stFormSubmitButton > button {{
  border-radius: 9999px !important;
  font-weight: 600 !important;
  border: 1px solid {t['hairline']} !important;
  background: {t['canvas']} !important;
  color: {t['ink']} !important;
  padding: 0.45rem 1.1rem !important;
  transition: transform 100ms ease, background 120ms ease;
}}
.stButton > button:hover,
.stDownloadButton > button:hover,
.stFormSubmitButton > button:hover {{
  background: {t['parchment']} !important;
}}
.stButton > button:active,
.stFormSubmitButton > button:active {{
  transform: scale(0.97);
}}
/* Primary (type=primary) → Action Blue pill */
.stButton > button[kind="primary"],
.stFormSubmitButton > button[kind="primary"] {{
  background: {t['primary']} !important;
  color: {t['canvas']} !important;
  border-color: {t['primary']} !important;
}}
.stButton > button[kind="primary"]:hover,
.stFormSubmitButton > button[kind="primary"]:hover {{
  background: {t['primary_focus']} !important;
  border-color: {t['primary_focus']} !important;
}}
/* Dark utility (export / 登录 / 取消 actions) */
.stButton > button.dark-util,
.stDownloadButton > button.dark-util {{
  background: {t['ink']} !important;
  color: {t['canvas']} !important;
  border-color: {t['ink']} !important;
  border-radius: 8px !important;
}}
.stButton > button.dark-util:hover {{
  background: {t['tile_dark']} !important;
}}

/* Inputs / date pickers / selects — pill radius, hairline border. */
.stTextInput input, .stDateInput input, .stTextArea textarea,
.stNumberInput input, [data-baseweb="input"] input {{
  border-radius: 10px !important;
  border: 1px solid {t['hairline']} !important;
  background: {t['canvas']} !important;
  color: {t['ink']} !important;
}}
.stTextInput input:focus, .stDateInput input:focus, .stTextArea textarea:focus {{
  border-color: {t['primary']} !important;
  box-shadow: 0 0 0 2px rgba(0, 102, 204, 0.18) !important;
}}

/* Segmented control */
[data-testid="stSegmentedControl"] [role="radiogroup"] {{
  background: {t['parchment']};
  border-radius: 10px;
  padding: 3px;
}}
[data-testid="stSegmentedControl"] label {{
  border-radius: 8px !important;
}}

/* DataFrames — zero default shadow, hairline border */
.stDataFrame, [data-testid="stDataFrame"] {{
  border: 1px solid {t['divider_soft']} !important;
  border-radius: 10px !important;
  overflow: hidden;
}}

/* Trace timeline (legacy _trace_legacy) */
.trace {{ border-left: 2px solid {t['hairline']}; padding: 0.5rem 0 0.5rem 1rem; margin-left: 0.5rem; }}

/* Sidebar brand line */
.brand {{
  font-size: 1.15rem; font-weight: 700;
  letter-spacing: -0.01em;
  color: {t['ink']};
  margin: 0.2rem 0 1.4rem;
}}

/* -----------------------------------------------------------------------
   FinTrace visual system v3 — a calm research terminal instead of a generic
   Streamlit form. The data model stays unchanged; this layer only improves
   hierarchy, density and scanability. */
.stApp {{
  background: #F2F5F9;
  background-image: radial-gradient(circle at 76% -10%, rgba(47, 137, 255, .10), transparent 32rem);
}}
[data-testid="stAppViewContainer"] > .main {{ background: transparent; }}
.block-container {{
  max-width: 1600px;
  padding: 2.6rem 3.2rem 4.5rem;
}}
section[data-testid="stSidebar"] {{
  background: linear-gradient(180deg, #0B1729 0%, #101F35 56%, #0C192C 100%);
  border-right: 1px solid #243B5B;
  min-width: 306px;
  max-width: 330px;
}}
section[data-testid="stSidebar"] * {{ color: #E7EFFA !important; }}
section[data-testid="stSidebar"] .brand {{
  color: #FFFFFF !important;
  font-size: 1.16rem;
  letter-spacing: .035em;
  margin: .35rem .2rem 1.65rem;
}}
section[data-testid="stSidebar"] .brand-block {{ margin-bottom: .3rem; }}
section[data-testid="stSidebar"] .brand-sub {{
  color: #7792B4 !important; font-size: .58rem; letter-spacing: .14em;
  margin: -.9rem .25rem 1.55rem; white-space: nowrap;
}}
section[data-testid="stSidebar"] .brand-sub span {{ color: #3F628E !important; padding: 0 .2rem; }}
section[data-testid="stSidebar"] .stCaption {{ color: #7F99BA !important; }}
section[data-testid="stSidebar"] .sidebar-guide {{ color: #B8CBE2 !important; font-size: .74rem; line-height: 1.55; padding: .15rem .1rem .35rem; }}
section[data-testid="stSidebar"] .sidebar-guide * {{ color: inherit !important; }}
section[data-testid="stSidebar"] .guide-title {{ color: #FFFFFF !important; font-weight: 750; margin-bottom: .55rem; }}
section[data-testid="stSidebar"] .guide-row {{ display: grid; grid-template-columns: .55rem auto 1fr; gap: .38rem; align-items: center; margin: .42rem 0; }}
section[data-testid="stSidebar"] .guide-row b {{ color: #E9F2FE !important; font-weight: 650; white-space: nowrap; }}
section[data-testid="stSidebar"] .guide-dot {{ width: .48rem; height: .48rem; border-radius: 50%; display: inline-block; }}
section[data-testid="stSidebar"] .guide-green {{ background: #39D3B0; }}
section[data-testid="stSidebar"] .guide-yellow {{ background: #F5C451; }}
section[data-testid="stSidebar"] .guide-red {{ background: #FF7C78; }}
section[data-testid="stSidebar"] .sidebar-guide hr {{ border: 0; border-top: 1px solid rgba(148,177,215,.16); margin: .7rem 0; }}
section[data-testid="stSidebar"] .guide-note {{ color: #9EB5D1 !important; margin: .38rem 0; }}
section[data-testid="stSidebar"] .guide-note b {{ color: #D8E6F7 !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] {{
  border: 0 !important;
  border-top: 1px solid rgba(148, 177, 215, .16) !important;
  border-radius: 0 !important;
  background: transparent !important;
  margin: .2rem 0 0;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] details,
section[data-testid="stSidebar"] [data-testid="stExpander"] details > summary {{
  background: transparent !important;
  color: #C7D7EA !important;
  border: 0 !important;
  box-shadow: none !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary {{
  padding: .75rem .25rem .55rem !important;
  color: #B5C9E2 !important;
  font-size: .68rem !important;
  letter-spacing: .14em;
  font-weight: 800 !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary,
section[data-testid="stSidebar"] [data-testid="stExpander"] summary span {{ color: #B5C9E2 !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] summary,
section[data-testid="stSidebar"] [data-testid="stExpander"] summary * {{ opacity: 1 !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details > summary:hover {{
  background: rgba(90, 157, 255, .10) !important;
  color: #FFFFFF !important;
  border-radius: 8px !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] details > summary:hover span {{ color: #FFFFFF !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details > summary:focus-visible {{
  outline: 2px solid #65A8FF !important;
  outline-offset: 2px;
  color: #FFFFFF !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] details > summary:focus-visible span {{ color: #FFFFFF !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details[open] > summary {{ color: #F5F9FF !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details[open] > summary span {{ color: #F5F9FF !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] details[open] > summary svg {{ color: #9BC5FF !important; fill: #9BC5FF !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button {{
  color: #C6D6EB !important;
  border: 1px solid transparent !important;
  border-radius: 8px !important;
  background: transparent !important;
  min-height: 2.15rem;
  padding: .44rem .7rem !important;
  font-size: .84rem;
  font-weight: 550 !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button:hover {{
  background: rgba(90, 157, 255, .12) !important;
  border-color: rgba(90, 157, 255, .18) !important;
  color: #FFFFFF !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button[kind="primary"] {{
  background: linear-gradient(90deg, #146EE8, #1E82F8) !important;
  border-color: #318CF4 !important;
  color: #FFFFFF !important;
  box-shadow: 0 7px 18px rgba(12, 92, 201, .32);
}}
/* ── Sidebar select（研究快照）───────────────────────────────────────────
   ⚠️ Streamlit 1.61 换了 widget 实现：baseweb 的 [data-baseweb="select"] /
   [data-baseweb="popover"] 已经**全部消失**（实测 Selectbox.<hash>.js 里
   "baseweb" 出现 0 次，"className:`stSelectbox`" 出现 1 次）。旧规则因此
   整段成为死代码 —— 这正是同一处「白底白字」反复复发的根因：每修一轮都
   在给一个不存在的 DOM 加样式。现在按 1.61 的真实类名重写。

   实测到的结构（打包产物 Selectbox.Cnugupx0.js）：
     · 控件根          div.stSelectbox  →  内含 div[data-testid="stSelectbox"]
     · 值文本/输入框   同根下的 input + 一个显示 label 的节点
     · 下拉浮层        [data-testid="stSelectboxVirtualDropdown"]，
                      经 createPortal 挂到 **document.body**（不在侧栏 DOM 内），
                      因此必须单独写规则，且不能依赖侧栏后代选择器。
   背景与文字**成对**钉死（同一个选择器里同时给 background-color 与 color），
   这样任何单边覆盖都不会再把它变回白底白字。 */
section[data-testid="stSidebar"] .stSelectbox,
section[data-testid="stSidebar"] .stSelectbox > div,
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"],
section[data-testid="stSidebar"] .stSelectbox input,
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"] > div {{
  background-color: #162A47 !important;
  background-image: none !important;
  color: #FFFFFF !important;
  -webkit-text-fill-color: #FFFFFF !important;
  opacity: 1 !important;
}}
/* 只有「根 + 内层方框」这一层有边框；写成两条避免在 input 上再画一圈。 */
section[data-testid="stSidebar"] .stSelectbox > div,
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"] > div {{
  border: 1px solid #2C476B !important;
  border-radius: 10px !important;
}}
section[data-testid="stSidebar"] .stSelectbox svg {{
  color: #9BC5FF !important; fill: #9BC5FF !important;
}}
/* 选中值那一行：文字与它所在的整块底一起上色。`*` 会把光标、placeholder
   一起刷白，对深色底是正确的，但**不要**再单独给 color 而不给底色。 */
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"] * {{
  background-color: #162A47 !important;
  color: #FFFFFF !important;
  -webkit-text-fill-color: #FFFFFF !important;
}}

/* 下拉浮层：portal 到 body，故用 [data-testid] 直接命中，不写侧栏前缀。
   命中不了就退回 role 语义（listbox/option），两条都留着以免版本漂移。 */
[data-testid="stSelectboxVirtualDropdown"] {{
  background-color: #162A47 !important;
  background-image: none !important;
  border: 1px solid #2C476B !important;
  border-radius: 10px !important;
  box-shadow: 0 18px 42px rgba(4, 12, 26, .45) !important;
}}
[data-testid="stSelectboxVirtualDropdown"] *,
ul[role="listbox"] *,
li[role="option"] * {{
  background-color: #162A47 !important;
  background-image: none !important;
  color: #FFFFFF !important;
  -webkit-text-fill-color: #FFFFFF !important;
  opacity: 1 !important;
}}
ul[role="listbox"] {{
  background-color: #162A47 !important;
  border: 1px solid #2C476B !important;
  border-radius: 10px !important;
}}
li[role="option"]:hover,
[data-testid="stSelectboxVirtualDropdown"] [data-item-hl]:hover {{
  background-color: #1E385B !important;
}}
li[role="option"][aria-selected="true"] {{ background-color: #1E4B85 !important; }}
section[data-testid="stSidebar"] .stButton > button {{
  border-color: #2C476B !important;
  background: #162A47 !important;
  color: #DCE8F7 !important;
  border-radius: 9px !important;
}}
section[data-testid="stSidebar"] .stButton > button:hover {{ background: #1E385B !important; }}
section[data-testid="stSidebar"] .stButton > button[kind="primary"] {{
  background: #147BFF !important;
  border-color: #147BFF !important;
}}
section[data-testid="stSidebar"] hr {{ border-color: rgba(148, 177, 215, .16) !important; }}

.hero-shell {{
  /* Keep the research identity clear of the host application's top toolbar. */
  padding: 1.05rem 0 .2rem;
}}
.hero-kicker {{
  display: flex; align-items: center; gap: .45rem;
  color: #5B7191; font-size: .68rem; font-weight: 800;
  letter-spacing: .16em; text-transform: uppercase;
}}
.hero-dot {{ width: .45rem; height: .45rem; border-radius: 50%; background: #18A999; box-shadow: 0 0 0 4px rgba(24,169,153,.12); }}
.hero-title {{
  margin-top: .48rem; color: #0D1B2E; font-size: 2.35rem;
  letter-spacing: -.055em; line-height: 1.08; font-weight: 780;
}}
.hero-title span {{ color: #8CA0BA; font-weight: 400; padding: 0 .15rem; }}
.hero-subtitle {{ color: #61738D; font-size: .91rem; margin-top: .48rem; }}
.hero-sep {{ color: #AAB8C9; padding: 0 .38rem; }}
.landing-hero {{
  padding: 2.1rem 2.2rem 1.75rem;
  border: 1px solid #D7E2EE; border-radius: 18px;
  background: linear-gradient(130deg, #FFFFFF 0%, #F3F8FF 62%, #EDF8F7 100%);
  box-shadow: 0 14px 38px rgba(30,58,89,.07);
}}
.landing-title {{ margin-top: .5rem; color: #0D1B2E; font-size: 2.55rem; font-weight: 780; letter-spacing: -.06em; line-height: 1.08; }}
.landing-copy {{ max-width: 720px; margin-top: .7rem; color: #647891; font-size: 1rem; line-height: 1.7; }}
.flow-rail {{ display: flex; align-items: center; gap: .55rem; margin: 1.2rem .2rem 1.4rem; color: #5A718D; }}
.flow-rail div {{ display: flex; align-items: center; gap: .42rem; white-space: nowrap; font-size: .77rem; font-weight: 650; }}
.flow-rail b {{ display: grid; place-items: center; width: 1.55rem; height: 1.55rem; border-radius: 50%; background: #E2EEFF; color: #226AC0; font-size: .67rem; }}
.flow-rail i {{ height: 1px; flex: 1; background: #C9D8E8; }}
.case-index {{ color: #6E8AAD; font-size: .66rem; font-weight: 800; letter-spacing: .16em; margin-bottom: .35rem; }}
.case-index + h3 {{ margin-top: .15rem !important; }}
.statusbar {{
  background: rgba(255,255,255,.72); border: 1px solid #D8E2EE;
  border-radius: 12px; box-shadow: 0 8px 28px rgba(28,53,82,.05);
  padding: .62rem .8rem; margin: 1.1rem 0 1.45rem;
}}
.badge {{ padding: .3rem .68rem; font-size: .68rem; letter-spacing: .01em; }}
.snapshot {{ background: #E8F0FF; color: #2767BA; }}
.neutral {{ background: #F4F7FA; color: #64758C; border-color: #E0E7EF; }}
.verified {{ background: #E3F7F1; color: #087F6F; }}
.warning {{ background: #FFF4D9; color: #9A6500; }}
.blocked {{ background: #FFE7E5; color: #A4423A; }}

h1 {{ color: #0D1B2E !important; font-size: 2rem !important; letter-spacing: -.045em !important; }}
h2 {{ color: #11243B !important; font-size: 1.36rem !important; letter-spacing: -.025em !important; margin-top: 1.9rem !important; }}
h3 {{ color: #173250 !important; font-size: 1.03rem !important; }}
.subline {{ color: #6D7E94; }}
[data-testid="stMetric"] {{
  background: rgba(255,255,255,.94);
  border: 1px solid #DCE5EF;
  border-radius: 13px;
  box-shadow: 0 8px 24px rgba(30, 58, 89, .055);
  min-height: 116px;
  padding: .95rem 1rem;
}}
[data-testid="stMetricLabel"] {{ color: #73849A; font-size: .72rem; letter-spacing: .04em; text-transform: uppercase; }}
[data-testid="stMetricValue"] {{ color: #102642; font-size: 1.58rem; font-weight: 760; }}
div[data-testid="stVerticalBlockBorderWrapper"] > div,
.stContainer[data-testid="stContainer"]:has(> div[data-testid="stVerticalBlock"]),
.stContainer[border="True"] {{
  background: rgba(255,255,255,.9);
  border: 1px solid #DCE5EF !important;
  border-radius: 14px !important;
  box-shadow: 0 10px 30px rgba(30,58,89,.045) !important;
}}
.stDataFrame, [data-testid="stDataFrame"] {{ border: 1px solid #D7E2EE !important; border-radius: 12px !important; box-shadow: 0 8px 24px rgba(30,58,89,.04); }}
.stPlotlyChart {{ border: 1px solid #DCE5EF; border-radius: 14px; background: rgba(255,255,255,.76); padding: .35rem; box-shadow: 0 8px 24px rgba(30,58,89,.04); }}
.warn {{ background: #FFF7E3; border-left-color: #D89B26; color: #815600; }}
.blocked-card {{ background: #FFF0EE; border-left-color: #C65A50; color: #8E3831; }}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 9px !important; font-size: .82rem !important;
  box-shadow: none !important; transition: all 140ms ease;
}}
.stButton > button:hover, .stDownloadButton > button:hover {{ transform: translateY(-1px); box-shadow: 0 5px 12px rgba(21,61,107,.12) !important; }}
.stDownloadButton > button {{ background: #102642 !important; color: #FFFFFF !important; border-color: #102642 !important; }}
.stDownloadButton > button *, .stFormSubmitButton > button[kind="primary"] *, .stButton > button[kind="primary"] * {{
  color: #FFFFFF !important;
}}
.stTextInput input, .stDateInput input, .stTextArea textarea, .stNumberInput input, [data-baseweb="input"] input {{
  background: #FFFFFF !important; border-color: #D5E0EC !important; border-radius: 9px !important;
}}
.trace {{ border-left-color: #8FB1D5; background: rgba(255,255,255,.55); border-radius: 0 10px 10px 0; margin: .35rem 0; }}
/* --- Declared last on purpose: sidebar select（研究快照）legibility. ---
   Streamlit paints widget chrome through emotion, and some builds set
   `-webkit-text-fill-color` — which wins over a plain `color`, so both are
   pinned; `background-image` is cleared in case a gradient fill is what left
   the value text unreadable on the navy shell.
   ⚠️ 这里必须是 `.stSelectbox`（1.61 的真实类名）。旧版写成
   `div[data-baseweb="select"]`，而 1.61 的 baseweb 已经不存在 —— 它是一条
   **永远不会命中**的规则，看着像"最后一层保险"，实际上什么都没做。 */
section[data-testid="stSidebar"] .stSelectbox,
section[data-testid="stSidebar"] .stSelectbox > div,
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"],
section[data-testid="stSidebar"] .stSelectbox * {{
  background-color: #162A47 !important;
  background-image: none !important;
  color: #FFFFFF !important;
  -webkit-text-fill-color: #FFFFFF !important;
  opacity: 1 !important;
}}
/* 浮层在 body 下，跨不进侧栏选择器，最后一层保险要单独再钉一次。 */
[data-testid="stSelectboxVirtualDropdown"],
[data-testid="stSelectboxVirtualDropdown"] * {{
  background-color: #162A47 !important;
  background-image: none !important;
  color: #FFFFFF !important;
  -webkit-text-fill-color: #FFFFFF !important;
  opacity: 1 !important;
}}
/* Editorial research workspace (v4): the legacy --wise-* var names now hold
   the 米白编辑风 values — ink typography on warm paper, hairline surfaces,
   ink action pills.  Geometry & serif type live in the v4 block at the end. */
:root {{
  --wise-ink: #191610;
  --wise-lime: #191610;
  --wise-lime-hover: #3A342B;
  --wise-surface: #F6F2E9;
  --wise-line: #E7E0D2;
}}
.stApp {{
  background: #FFFFFF !important;
  background-image: none !important;
}}
.block-container {{ max-width: 1560px; padding: 2rem 3.4rem 4.5rem; }}
section[data-testid="stSidebar"] {{
  background: #FFFFFF !important;
  border-right: 1px solid var(--wise-line) !important;
  min-width: 282px;
  max-width: 306px;
}}
section[data-testid="stSidebar"] * {{ color: #3D3830 !important; }}
section[data-testid="stSidebar"] .brand {{ color: var(--wise-ink) !important; }}
section[data-testid="stSidebar"] .brand-sub,
section[data-testid="stSidebar"] .stCaption,
section[data-testid="stSidebar"] [data-testid="stExpander"] summary,
section[data-testid="stSidebar"] [data-testid="stExpander"] summary span {{ color: #8A8070 !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] {{ border-top-color: var(--wise-line) !important; }}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button {{
  color: #5C554A !important;
  border-radius: 999px !important;
  min-height: 2.35rem;
  padding: .48rem .86rem !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button:hover {{
  background: #F1EDE2 !important;
  border-color: transparent !important;
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button[kind="primary"] {{
  background: #F1EDE2 !important;
  color: var(--wise-ink) !important;
  border-color: transparent !important;
  box-shadow: none !important;
}}
section[data-testid="stSidebar"] .stSelectbox,
section[data-testid="stSidebar"] .stSelectbox > div,
section[data-testid="stSidebar"] .stSelectbox [data-testid="stSelectbox"],
section[data-testid="stSidebar"] .stSelectbox * {{
  background-color: #FFFFFF !important;
  color: var(--wise-ink) !important;
  -webkit-text-fill-color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .stSelectbox > div {{ border-color: var(--wise-line) !important; }}
[data-testid="stSelectboxVirtualDropdown"],
[data-testid="stSelectboxVirtualDropdown"] * {{
  background-color: #FFFFFF !important;
  color: var(--wise-ink) !important;
  -webkit-text-fill-color: var(--wise-ink) !important;
}}
h1, h2, h3, [data-testid="stMetricValue"] {{ color: var(--wise-ink) !important; }}
.hero-kicker {{ color: #7A7264; }}
.hero-dot {{ background: var(--wise-lime); box-shadow: 0 0 0 4px rgba(43,74,139,.16); }}
.hero-title {{ color: var(--wise-ink); font-size: 2.15rem; }}
.hero-subtitle, .subline {{ color: #72806B; }}
.statusbar {{ background: #FFFFFF; border-color: var(--wise-line); box-shadow: none; border-radius: 16px; }}
.snapshot {{ background: #F1EDE2; color: #5C554A; }}
.neutral {{ background: #F5F7F3; color: #66735F; border-color: var(--wise-line); }}
.verified {{ background: #E9F3EC; color: #4A443A; }}
[data-testid="stMetric"],
div[data-testid="stVerticalBlockBorderWrapper"] > div,
.stContainer[data-testid="stContainer"]:has(> div[data-testid="stVerticalBlock"]),
.stContainer[border="True"] {{
  background: var(--wise-surface) !important;
  border-color: var(--wise-line) !important;
  box-shadow: none !important;
  border-radius: 18px !important;
}}
[data-testid="stMetric"] {{ min-height: 124px; padding: 1.1rem 1.2rem; }}
[data-testid="stMetricLabel"] {{ color: #74806D; font-size: .72rem; letter-spacing: .025em; text-transform: none; }}
[data-testid="stMetricValue"] {{ font-size: 1.72rem; font-weight: 760; }}
.stDataFrame, [data-testid="stDataFrame"], .stPlotlyChart {{
  border-color: var(--wise-line) !important;
  box-shadow: none !important;
  border-radius: 16px !important;
  background: #FFFFFF !important;
}}
.research-route-label {{
  margin: 1.1rem 0 .45rem;
  color: #66735F;
  font-size: .72rem;
  font-weight: 800;
  letter-spacing: .08em;
  text-transform: uppercase;
}}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {{
  border-radius: 999px !important;
  border-color: #E0D8C8 !important;
  background: #FFFFFF !important;
  color: var(--wise-ink) !important;
  box-shadow: none !important;
}}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"],
.stDownloadButton > button {{
  background: var(--wise-lime) !important;
  border-color: var(--wise-lime) !important;
  color: var(--wise-ink) !important;
}}
.stButton > button[kind="primary"] *, .stFormSubmitButton > button[kind="primary"] *,
.stDownloadButton > button * {{ color: var(--wise-ink) !important; }}
.stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {{
  background: var(--wise-lime-hover) !important;
  border-color: var(--wise-lime-hover) !important;
  box-shadow: none !important;
  transform: none !important;
}}
.stTextInput input, .stDateInput input, .stTextArea textarea, .stNumberInput input,
[data-baseweb="input"] input {{ background: #FFFFFF !important; border-color: #E0D8C8 !important; }}
.stTextInput input:focus, .stDateInput input:focus, .stTextArea textarea:focus {{
  border-color: #2B4A8B !important; box-shadow: 0 0 0 3px rgba(43,74,139,.2) !important;
}}
/* Sidebar snapshot controls need a readable neutral field, independently of
   older utility-button rules above. */
section[data-testid="stSidebar"] .st-key-refresh_snapshot_catalog button {{
  background: #F1EDE2 !important;
  border-color: #E0D8C8 !important;
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_catalog button * {{
  color: var(--wise-ink) !important;
}}
/* The refresh control has a generated wrapper in some Streamlit builds, so
   retain this scoped fallback.  Navigation buttons below have stronger rules. */
section[data-testid="stSidebar"] .stButton > button {{
  background: #F1EDE2 !important;
  border-color: #E0D8C8 !important;
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .stButton > button * {{
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .stButton > button:hover {{
  background: #DDEDD5 !important;
  border-color: #D0C7B2 !important;
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .stButton > button:hover * {{
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button {{
  background: transparent !important;
  border-color: transparent !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button:hover {{
  background: #F1EDE2 !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"] .stButton > button[kind="primary"] {{
  background: #F1EDE2 !important;
}}
section[data-testid="stSidebar"] [data-testid="stSelectbox"] > div,
section[data-testid="stSidebar"] [data-testid="stSelectbox"] > div > div {{
  background: #FFFFFF !important;
  border-color: #D0C7B2 !important;
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] [data-testid="stSelectbox"] input {{
  background: #FFFFFF !important;
  color: var(--wise-ink) !important;
  -webkit-text-fill-color: var(--wise-ink) !important;
  font-size: .88rem !important;
  font-weight: 650 !important;
}}
section[data-testid="stSidebar"] [data-testid="stSelectbox"] svg {{
  fill: #7A7264 !important;
}}
/* Sidebar control refinement: this is intentionally limited to the launch
   controls shown above navigation.  It restores one visual rhythm between
   labels, selects, checkboxes and actions without changing the app palette. */
section[data-testid="stSidebar"] .brand-block {{
  padding: .55rem .25rem 1.15rem;
  border-bottom: 1px solid var(--wise-line);
  margin-bottom: 1rem;
}}
section[data-testid="stSidebar"] .brand {{
  margin: .1rem 0 .9rem !important;
  font-size: 1.08rem !important;
  letter-spacing: .025em !important;
}}
section[data-testid="stSidebar"] .brand-sub {{
  margin: 0 !important;
  color: #8A8070 !important;
  font-size: .6rem !important;
  letter-spacing: .12em !important;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_catalog button {{
  min-height: 2.65rem !important;
  border-radius: 10px !important;
  background: #F1EDE2 !important;
  border-color: #DDD5C4 !important;
  font-size: .88rem !important;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_catalog button:hover {{
  background: #EAE4D6 !important;
  border-color: #D0C7B2 !important;
}}
section[data-testid="stSidebar"] [data-testid="stPopover"] > button {{
  min-height: 2.65rem !important;
  border-radius: 10px !important;
  background: #FFFFFF !important;
  border-color: #DDD5C4 !important;
  color: var(--wise-ink) !important;
  font-size: .82rem !important;
}}
section[data-testid="stSidebar"] [data-testid="stPopover"] > button:hover {{
  background: #F1EDE2 !important;
  border-color: #D0C7B2 !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"]:has(.st-key-refresh_snapshot_catalog) {{
  margin: .9rem 0 1rem !important;
  border: 1px solid #E0D8C8 !important;
  border-radius: 14px !important;
  background: #FAFCF8 !important;
  overflow: hidden;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"]:has(.st-key-refresh_snapshot_catalog) summary {{
  padding: .82rem 1rem !important;
  background: #F7F4EC !important;
  font-size: .92rem !important;
  font-weight: 700 !important;
  letter-spacing: 0 !important;
  text-transform: none !important;
}}
section[data-testid="stSidebar"] [data-testid="stExpander"]:has(.st-key-refresh_snapshot_catalog) [data-testid="stVerticalBlock"] {{
  gap: .5rem !important;
  padding: .95rem 1rem 1rem;
}}
section[data-testid="stSidebar"] .snapshot-section-title {{
  margin: .05rem 0 0;
  color: var(--wise-ink) !important;
  font-size: .8rem;
  font-weight: 750;
}}
section[data-testid="stSidebar"] .snapshot-section-copy {{
  margin: .05rem 0 .25rem;
  color: #8A8070 !important;
  font-size: .72rem;
  line-height: 1.45;
}}
section[data-testid="stSidebar"] .snapshot-online-heading {{
  margin-top: .7rem;
  padding-top: .8rem;
  border-top: 1px solid var(--wise-line);
}}
section[data-testid="stSidebar"] .snapshot-picker-heading {{
  margin-top: .7rem;
  padding-top: .8rem;
  border-top: 1px solid var(--wise-line);
}}
section[data-testid="stSidebar"] .snapshot-field-label {{
  margin: .35rem 0 -.15rem;
  color: #5C554A !important;
  font-size: .73rem;
  font-weight: 700;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_symbol [data-testid="stSelectbox"] > div,
section[data-testid="stSidebar"] .st-key-snapshot_picker [data-testid="stSelectbox"] > div {{
  min-height: 2.7rem !important;
  border: 1px solid #D0C7B2 !important;
  border-radius: 11px !important;
  background: #FFFFFF !important;
  box-shadow: none !important;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_symbol [data-testid="stSelectbox"] > div *,
section[data-testid="stSidebar"] .st-key-snapshot_picker [data-testid="stSelectbox"] > div * {{
  background: #FFFFFF !important;
  color: var(--wise-ink) !important;
  -webkit-text-fill-color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_symbol [data-testid="stSelectbox"] input,
section[data-testid="stSidebar"] .st-key-snapshot_picker [data-testid="stSelectbox"] input {{
  font-size: .88rem !important;
  font-weight: 700 !important;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_bars_only {{
  margin: -.1rem 0 .15rem;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_bars_only label {{
  align-items: flex-start !important;
  color: #5C554A !important;
  font-size: .82rem !important;
  line-height: 1.45 !important;
}}
section[data-testid="stSidebar"] .st-key-online_refresh_bars_only [data-testid="stCheckbox"] {{
  margin-top: .1rem;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button {{
  min-height: 2.65rem !important;
  border-radius: 10px !important;
  background: var(--wise-lime) !important;
  border-color: var(--wise-lime) !important;
  color: var(--wise-ink) !important;
  font-size: .87rem !important;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button *,
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button:hover * {{
  color: var(--wise-ink) !important;
}}
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button:hover {{
  background: var(--wise-lime-hover) !important;
  border-color: var(--wise-lime-hover) !important;
}}
section[data-testid="stSidebar"] .st-key-snapshot_picker {{
  margin-top: .15rem;
  padding-top: 0;
  border-top: 0;
}}
section[data-testid="stSidebar"] .st-key-open_selected_snapshot button {{
  min-height: 2.45rem !important;
  margin: .1rem 0 0;
  border-radius: 10px !important;
  background: #FFFFFF !important;
  border-color: #D0C7B2 !important;
  color: var(--wise-ink) !important;
  font-size: .82rem !important;
}}
section[data-testid="stSidebar"] .st-key-open_selected_snapshot button:hover {{
  background: #F1EDE2 !important;
  border-color: #C4BAA4 !important;
}}
section[data-testid="stSidebar"] .st-key-open_selected_snapshot button *,
section[data-testid="stSidebar"] .st-key-open_selected_snapshot button:hover * {{
  color: var(--wise-ink) !important;
}}
/* Product landing page — intentionally scoped so research workbench screens
   keep their established visual system.  This layer changes hierarchy only:
   it deliberately reuses the existing white / deep-green / lime palette. */
.home-hero {{
  border: 1px solid var(--wise-line); border-radius: 22px; padding: 1.6rem 2rem 2rem;
  color: var(--wise-ink); background: #FFFFFF;
}}
.home-nav, .home-hero-grid {{ position: relative; z-index: 1; }}
.home-nav {{ display: flex; justify-content: space-between; align-items: center; padding-bottom: 2rem; border-bottom: 1px solid var(--wise-line); }}
.home-wordmark {{ font-size: 1.05rem; font-weight: 780; letter-spacing: -.015em; }}
.home-wordmark span {{ color: #2B4A8B; margin-right: .25rem; }}
.home-nav-note {{ color: #8A8070; font-size: .78rem; }}
.home-hero-grid {{ min-height: 0; display: block; padding-top: 2.25rem; }}
.home-eyebrow, .section-kicker {{ color: #7A7264; font-size: .68rem; font-weight: 800; letter-spacing: .14em; text-transform: uppercase; }}
.home-eyebrow {{ display: flex; align-items: center; gap: .5rem; }}
.home-eyebrow i {{ width: .5rem; height: .5rem; border-radius: 50%; background: var(--wise-lime); box-shadow: 0 0 0 4px rgba(43,74,139,.16); }}
.home-hero h1 {{ margin: .7rem 0 0 !important; color: var(--wise-ink) !important; font-size: clamp(2.35rem, 5vw, 3.85rem) !important; line-height: 1.08 !important; letter-spacing: -.06em !important; }}
.home-hero p {{ max-width: 650px; margin: 1rem 0 0; color: #8A8070; font-size: 1.02rem; line-height: 1.75; }}
.value-pills {{ display: flex; flex-wrap: wrap; margin-top: 1.2rem; align-items: baseline; }}
.value-pills span {{ color: #7A7264; font-size: .78rem; font-weight: 600; letter-spacing: .04em; }}
.value-pills span + span::before {{ content: "·"; margin: 0 .95rem; color: #C9C0AE; font-weight: 700; }}
/* The diagram was decorative rather than actionable; the only first-screen
   action should be the CTA below the message. */
.home-orbit {{ display: none; }}
[class*="st-key-home_start_research"] button {{ margin-top: 1.05rem; min-width: 156px; background: var(--wise-lime) !important; border-color: var(--wise-lime) !important; color: var(--wise-ink) !important; }}
[class*="st-key-home_start_research"] button * {{ color: var(--wise-ink) !important; }}
.home-section {{ margin-top: 5.5rem; }}
.section-kicker {{ color: #7A7264; }}
.home-section h2, .architecture-section h2 {{ margin: .42rem 0 0 !important; color: var(--wise-ink) !important; font-size: clamp(1.85rem, 3vw, 2.6rem) !important; letter-spacing: -.045em !important; }}
.section-lead {{ max-width: 650px; margin: .7rem 0 0; color: #8A8070; font-size: 1rem; line-height: 1.7; }}
.problem-grid, .feature-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem; margin-top: 1.7rem; }}
.problem-grid article {{ min-height: 174px; padding: 1.25rem; border: 1px solid var(--wise-line); border-radius: 16px; background: #FFF; }}
.problem-grid article b {{ display: grid; place-items: center; width: 1.7rem; height: 1.7rem; border-radius: 50%; background: #FFF0F0; color: #C95D67; font-size: .9rem; }}
.problem-grid h3, .feature-grid h3, .case-card h3 {{ margin: 1rem 0 .35rem !important; color: var(--wise-ink) !important; font-size: 1.03rem !important; }}
.problem-grid p, .feature-grid p, .case-card p {{ margin: 0; color: #8A8070; font-size: .88rem; line-height: 1.65; }}
.workflow-section {{ padding: 2.1rem; border: 1px solid var(--wise-line); border-radius: 20px; background: var(--wise-surface); }}
.workflow-rail {{ display: flex; align-items: stretch; gap: .65rem; margin-top: 1.75rem; }}
.workflow-rail div {{ flex: 1; min-width: 0; }}
.workflow-rail em {{ display: block; color: #7A7264; font-size: .7rem; font-style: normal; font-weight: 800; letter-spacing: .08em; }}
.workflow-rail strong {{ display: block; margin-top: .4rem; color: var(--wise-ink); font-size: .97rem; }}
.workflow-rail span {{ display: block; margin-top: .3rem; color: #8A8070; font-size: .76rem; }}
.workflow-rail > i {{ width: 40px; align-self: 27px; height: 1px; background: #D0C7B2; }}
.feature-grid article {{ min-height: 226px; padding: 1.35rem; border: 1px solid var(--wise-line); border-radius: 17px; background: #FFFFFF; box-shadow: none; }}
.feature-grid article:nth-child(2) {{ background: var(--wise-surface); border-color: var(--wise-line); }}
.feature-grid article:nth-child(2) h3 {{ color: var(--wise-ink) !important; }}
.feature-grid article:nth-child(2) b {{ color: #7A7264 !important; }}
.feature-grid article:nth-child(2) p {{ color: #8A8070; }}
.feature-number {{ color: #7A7264; font-size: .7rem; font-weight: 800; letter-spacing: .1em; }}
.feature-grid b {{ color: #7A7264; font-size: .78rem; font-weight: 650; }}
.case-section {{ margin-bottom: 1.6rem; }}
.featured-case {{ margin-top: 2.6rem; }}
.case-card {{ min-height: 245px; padding: 1.45rem; border: 1px solid var(--wise-line); border-radius: 18px 18px 0 0; background: #FFF; }}
.case-card.case-pass {{ border-top: 3px solid #1F8A5D; }} .case-card.case-block {{ border-top: 3px solid #D68471; }}
.case-top {{ display: flex; justify-content: space-between; gap: 1rem; color: #8A8070; font-size: .73rem; font-weight: 700; }}
.case-top b {{ border-radius: 999px; padding: .32rem .55rem; font-size: .71rem; }}
.case-pass .case-top b {{ background: #E9F3EC; color: #207653; }} .case-block .case-top b {{ background: #FDF0EC; color: #B55F4D; }}
.case-card ul {{ display: flex; flex-wrap: wrap; gap: .5rem; padding: 0; margin: 1.1rem 0 0; list-style: none; }}
.case-card li {{ border-radius: 6px; padding: .36rem .48rem; background: #F6F2E9; color: #5C554A; font-size: .73rem; }}
.case-card + div[data-testid="stExpander"] {{ margin-top: 0 !important; border: 1px solid var(--wise-line); border-top: 0; border-radius: 0 0 18px 18px; background: #FFF; }}
.case-card + div[data-testid="stExpander"] summary {{ color: #7A7264; font-size: .82rem; font-weight: 650; }}
.architecture-section {{ margin-top: 5.5rem; padding: 2.25rem; border: 1px solid var(--wise-line); border-radius: 22px; background: var(--wise-surface); }}
.architecture-section .section-kicker {{ color: #7A7264; }} .architecture-section h2 {{ color: var(--wise-ink) !important; }} .architecture-section p {{ margin: .55rem 0 0; color: #8A8070; }}
.architecture-flow {{ display: flex; flex-wrap: wrap; align-items: center; gap: .65rem; margin-top: 1.5rem; }}
.architecture-flow span {{ border: 1px solid #E0D8C8; border-radius: 9px; padding: .65rem .8rem; background: #FFFFFF; color: var(--wise-ink); font: 600 .78rem ui-monospace, SFMono-Regular, Menlo, monospace; }}
.architecture-flow i {{ color: #2B4A8B; font-style: normal; }}
.agent-context {{ margin: .1rem 0 1rem; padding: 1rem 1.1rem; border: 1px solid var(--wise-line); border-radius: 14px; background: #FBF9F4; }}
.agent-context-head {{ display: flex; align-items: center; justify-content: space-between; gap: .8rem; margin-bottom: .8rem; color: var(--wise-ink); font-size: .86rem; font-weight: 750; }}
.agent-context-head span {{ border-radius: 999px; padding: .24rem .5rem; background: #F1EDE2; color: #7A7264; font-size: .68rem; font-weight: 700; }}
.agent-context-grid {{ display: grid; grid-template-columns: minmax(180px, 1.5fr) minmax(130px, 1fr) minmax(145px, 1fr); gap: 1rem; }}
.agent-context-item {{ min-width: 0; }}
.agent-context-item span {{ display: block; color: #8A8070; font-size: .7rem; font-weight: 700; letter-spacing: .04em; }}
.agent-context-item strong {{ display: block; overflow: hidden; margin-top: .25rem; color: var(--wise-ink); font-size: .95rem; line-height: 1.35; text-overflow: ellipsis; white-space: nowrap; }}
.agent-context-item em {{ color: #7A7264; font-style: normal; font-weight: 650; }}
.st-key-account_topbar {{ position: fixed !important; top: .7rem; right: 17.8rem; z-index: 2147483647 !important; width: 4.8rem; }}
.st-key-account_topbar [data-testid="stPopover"] > button {{ min-height: 2.25rem; width: 100%; border: 1px solid #DDD5C4 !important; border-radius: 10px !important; background: #FFFFFF !important; color: var(--wise-ink) !important; box-shadow: 0 3px 12px rgba(20, 42, 30, .08); font-size: .82rem; font-weight: 700; }}
.st-key-account_topbar [data-testid="stPopover"] > button:hover {{ background: #F7F4EC !important; border-color: #C4BAA4 !important; }}
@media (max-width: 700px) {{ .agent-context-grid {{ grid-template-columns: 1fr; gap: .65rem; }} .agent-context-head {{ align-items: flex-start; flex-direction: column; }} }}
@media (max-width: 900px) {{
  .block-container {{ padding: 1.15rem 1rem 3rem; }}
  .home-hero {{ padding: 1.25rem; }} .home-hero-grid {{ grid-template-columns: 1fr; min-height: 0; }} .home-orbit {{ display: none; }}
  .home-nav {{ padding-bottom: 2rem; }} .problem-grid, .feature-grid {{ grid-template-columns: 1fr; }} .workflow-rail {{ flex-direction: column; gap: .85rem; }} .workflow-rail > i {{ width: 1px; height: 20px; margin-left: .5rem; }}
  .home-section {{ margin-top: 3.5rem; }} .workflow-section, .architecture-section {{ padding: 1.35rem; }}
}}
/* ── v4 editorial typography (米白编辑杂志风 × Ghostfolio 排版骨架) ──────
   Declared last on purpose.  The Wise layer above still owns palette var
   names (--wise-*), which now hold the editorial values; this block only
   changes type, geometry and canvas so the two concerns stay separable.
   Serif display for headings & big numbers, warm paper canvas, hairline
   surfaces with a single 10px radius, tabular numerals for data. */
h1, h2, h3, .hero-title, .landing-title, .home-hero h1, .home-section h2,
.architecture-section h2, [data-testid="stMetricValue"] {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif !important;
}}
h1, h2, h3 {{ letter-spacing: -.01em !important; }}
[data-testid="stMetricValue"], [data-testid="stMetricLabel"],
.stDataFrame, [data-testid="stDataFrame"] {{ font-variant-numeric: tabular-nums; }}
[data-testid="stMetricValue"] {{ letter-spacing: -.02em; }}
.stApp {{
  background: #FAF8F3 !important;
  background-image: none !important;
}}
.block-container {{ max-width: 1320px !important; padding: 1.7rem 2.6rem 3.5rem !important; }}
/* D is a dense editorial grid.  Streamlit's default column rhythm is 16px,
   which reads as loose air on a paper canvas; tighten only the root column so
   nested groups, forms and demo pages keep their own spacing. */
[data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {{ gap: .7rem; }}
/* ── D-style hero (效果图 D)：身份行在上，白色卡片里「大数字 | 走势」两栏 ── */
.hero-id {{ min-width: 0; }}
.hero-card {{
  display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 2rem;
  align-items: end; margin-top: 1.05rem; padding: 1.25rem 1.5rem;
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px;
}}
.hero-price {{ text-align: left; }}
.hero-price-label {{
  color: #7A7264; font-size: .68rem; font-weight: 700; letter-spacing: .14em;
  text-transform: uppercase; white-space: nowrap; margin-bottom: .45rem;
}}
.hero-price-ev {{
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  color: #2B4A8B; font-size: .62rem; letter-spacing: 0;
  border: 1px solid #E7E0D2; border-radius: 5px; padding: 1px 6px; background: #FFFFFF;
}}
.hero-price-num {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: 2.5rem; font-weight: 700; letter-spacing: -.02em; line-height: 1.08;
  color: #191610; font-variant-numeric: tabular-nums;
}}
.hero-price-missing {{ color: #A49B8A; }}
.hero-spark {{ align-self: end; }}
.hero-spark-svg {{ display: block; }}
[data-testid="stMetric"],
div[data-testid="stVerticalBlockBorderWrapper"] > div,
.stContainer[data-testid="stContainer"]:has(> div[data-testid="stVerticalBlock"]),
.stContainer[border="True"],
.stDataFrame, [data-testid="stDataFrame"], .stPlotlyChart,
.statusbar {{
  border-radius: 10px !important;
  box-shadow: none !important;
}}
.statusbar {{ background: #FFFFFF !important; border-color: #E7E0D2 !important; }}
section[data-testid="stSidebar"] {{
  background: #F6F2E9 !important;
  border-right: 1px solid #E7E0D2 !important;
}}
section[data-testid="stSidebar"] .brand {{ font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', serif !important; }}
/* Actions: ink pill on paper (the Wise lime var now holds ink, so the
   primary/hover pair must be restated with paper-on-ink text here).
   The metadata download button stays a quiet secondary — a large ink pill
   next to the status badges overpowers the D hero. */
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"],
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button,
[class*="st-key-home_start_research"] button {{
  background: #191610 !important;
  border-color: #191610 !important;
  color: #FAF8F3 !important;
}}
.stButton > button[kind="primary"] *, .stFormSubmitButton > button[kind="primary"] *,
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button *,
[class*="st-key-home_start_research"] button * {{
  color: #FAF8F3 !important;
}}
.stButton > button[kind="primary"]:hover,
.stFormSubmitButton > button[kind="primary"]:hover,
section[data-testid="stSidebar"] .st-key-refresh_snapshot_online button:hover,
[class*="st-key-home_start_research"] button:hover {{
  background: #3A342B !important;
  border-color: #3A342B !important;
}}
.stDownloadButton > button {{
  background: #FFFFFF !important;
  border: 1px solid #E0D8C8 !important;
  color: #191610 !important;
}}
.stDownloadButton > button * {{ color: #191610 !important; }}
.st-key-account_topbar [data-testid="stPopover"] > button {{ box-shadow: none !important; }}
/* Ghostfolio-style dense data rows: hairline separators, quieter grid. */
.stDataFrame, [data-testid="stDataFrame"] {{ border-color: #E7E0D2 !important; background: #FFFFFF !important; }}
.stPlotlyChart {{ border-color: #E7E0D2 !important; background: #FFFFFF !important; }}
/* ── v4b components (UI 效果图 D · 方案B × Ghostfolio 排版骨架) ─────────
   eyebrow · sechead/tag · factrow · narr/cite · route · tstep.  Facts and
   interpretation stay visually separate: the narrative rail is purple-ruled
   and always carries an explicit "not a fact" note. ───────────────────── */
.eyebrow {{
  color: #A49B8A; font-size: .68rem; font-weight: 700;
  letter-spacing: .28em; text-transform: uppercase; margin: .2rem 0 .6rem;
}}
.sechead {{
  display: flex; align-items: baseline; gap: .7rem; flex-wrap: wrap;
  border-bottom: 1px solid #191610; padding-bottom: .5rem; margin-bottom: .2rem;
}}
.sechead h4 {{
  margin: 0 !important; font-size: .85rem !important; font-weight: 700 !important;
  letter-spacing: .2em !important; color: #191610 !important;
  /* h4 is not part of the v4 serif list, so it must be restated here —
     otherwise Streamlit's "Source Sans" default wins. */
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif !important;
}}
.sechead .tag {{
  margin-left: auto; color: #A49B8A; font-size: .66rem; font-weight: 600;
  letter-spacing: .12em; white-space: nowrap;
}}
.sechead .tag.ai {{ color: #6B4FA8; }}
/* Unified page head: eyebrow → serif title → optional right-aligned tag.
   One rhythm for every research page, mirroring D's eyebrow + stockhead. */
.pagetitle {{
  display: flex; align-items: baseline; gap: .8rem; flex-wrap: wrap;
  border-bottom: 1px solid #E7E0D2; padding-bottom: .7rem; margin-bottom: .4rem;
}}
.pagetitle h2 {{
  margin: 0 !important; font-size: 1.3rem !important; font-weight: 700 !important;
  letter-spacing: .01em !important; color: #191610 !important;
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif !important;
}}
.pagetitle .tag {{
  margin-left: auto; color: #A49B8A; font-size: .66rem; font-weight: 600;
  letter-spacing: .12em; white-space: nowrap;
}}
/* Closing provenance note (D `.footnote`): the quiet last word on the page. */
.pagenote {{
  margin-top: 2rem; padding-top: 1rem; border-top: 1px solid #E7E0D2;
  max-width: 780px; color: #A49B8A; font-size: .72rem; line-height: 1.9;
}}
.factrow {{
  display: flex; justify-content: space-between; align-items: baseline; gap: 1rem;
  padding: .7rem 0; border-bottom: 1px solid #EFE9DC;
}}
.factrow:last-child {{ border-bottom: none; }}
.factrow .k {{ color: #7A7264; font-size: .8rem; }}
.factrow .v {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: 1rem; font-weight: 700; color: #191610;
  font-variant-numeric: tabular-nums; text-align: right;
}}
/* Quote colours (涨红跌绿) stay reserved for the 行情 charts, so fact rows
   keep ink; only "no reading" states take the muted plain treatment. */
.factrow .v.plain {{
  font-family: 'Segoe UI', 'Microsoft YaHei', 'PingFang SC', sans-serif;
  font-weight: 400; font-size: .82rem; color: #4A443A;
}}
.narr {{ border-left: 2px solid #6B4FA8; padding: .15rem 0 .15rem 1.15rem; }}
.narr p {{
  margin: 0 0 .6rem; color: #33302A; font-size: .9rem; line-height: 1.95;
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
}}
.narr p:last-child {{ margin-bottom: 0; }}
.narr .cite {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: #6B4FA8; font-size: .72rem; white-space: nowrap;
}}
.narrnote {{ margin-top: .7rem; color: #6B4FA8; font-size: .7rem; letter-spacing: .1em; }}
.route {{ margin: .9rem 0 .2rem; color: #A49B8A; font-size: .8rem; line-height: 1.8; }}
.route .rstep {{ white-space: nowrap; }}
.route b {{ color: #191610; font-weight: 700; }}
.route i {{ color: #2B4A8B; font-style: normal; font-weight: 600; }}
.tstep {{
  display: flex; align-items: baseline; gap: .9rem;
  padding: .7rem 0; border-bottom: 1px solid #EFE9DC; font-size: .85rem;
}}
.tstep:last-child {{ border-bottom: none; }}
.tstep .no {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  width: 26px; flex: none; color: #A49B8A; font-size: .7rem;
}}
.tstep b {{ font-weight: 700; color: #191610; }}
.tstep .d {{ color: #7A7264; font-size: .8rem; }}
.tstep .t {{
  margin-left: auto; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: .7rem; color: #A49B8A; white-space: nowrap;
}}
/* Landing wordmark + 每日复盘 stat tiles: same editorial voice as the hero.
   Numbers stay tabular so columns of quotes line up. */
.home-wordmark {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-weight: 700; letter-spacing: -.01em;
}}
.dr-stat-num {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: 1.45rem; font-weight: 700; letter-spacing: -.02em;
  color: #191610; font-variant-numeric: tabular-nums;
}}
.dr-stat-chg {{ font-weight: 700; font-variant-numeric: tabular-nums; }}
/* Overview credibility panel + read-only note (was used in markup but never
   given rules; editorial hairline card so it matches the tile grammar). */
.panel {{
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px;
  padding: 1rem 1.1rem;
}}
.panel .subline {{ margin: .4rem 0 0; }}
.card-note {{
  margin-top: .75rem; color: #A49B8A;
  font-size: .66rem; font-weight: 700; letter-spacing: .12em; text-transform: uppercase;
}}
/* ── v4c page-chrome unification ────────────────────────────────────────
   D grammar applied to Streamlit's own widget chrome so every page reads
   as one system without rewriting each page's structure. */
[data-testid="stMetric"] {{ background: #FFFFFF !important; }}
[data-testid="stExpander"] {{
  background: #FFFFFF !important;
  border: 1px solid #E7E0D2 !important;
  border-radius: 10px !important;
  box-shadow: none !important;
}}
[data-testid="stExpander"] summary {{ font-weight: 650; }}
[data-testid="stAlert"] {{
  background: #FFFFFF !important;
  border: 1px solid #E7E0D2 !important;
  border-radius: 10px !important;
}}
/* Streamlit paints the status tint on an inner .stAlertContainer; flatten it
   so the alert reads as a paper card, not a yellow/blue slab. */
[data-testid="stAlert"] .stAlertContainer {{
  background: transparent !important;
  color: #4A443A !important;
}}
/* D-style dense table for read-only restatements (overview ledger). */
table.tbl {{ width: 100%; border-collapse: collapse; font-size: .84rem; background: #FFFFFF; border: 1px solid #E7E0D2; }}
table.tbl th {{
  text-align: left; font-size: .68rem; letter-spacing: .14em;
  color: #A49B8A; font-weight: 700; padding: .6rem .9rem;
  border-bottom: 1px solid #191610; background: #FFFFFF;
}}
table.tbl td {{ padding: .62rem .9rem; border-bottom: 1px solid #EFE9DC; }}
table.tbl tbody tr:last-child td {{ border-bottom: 0; }}
table.tbl td.mono {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: .78rem; color: #4A443A; }}
table.tbl td.st {{ font-size: .74rem; letter-spacing: .04em; white-space: nowrap; }}
table.tbl td.st.ok {{ color: #1F8A5D; }}
table.tbl td.st.part {{ color: #9A6B14; }}
/* Landing page: same paper-and-hairline grammar, marketing structure kept. */
.home-hero {{ background: #FFFFFF !important; border: 1px solid #E7E0D2 !important; border-radius: 10px !important; box-shadow: none !important; }}
.home-wordmark {{ font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif; }}
.home-hero p, .section-lead {{ color: #7A7264; }}
.workflow-section, .architecture-section {{
  background: #FFFFFF !important; border-color: #E7E0D2 !important;
  border-radius: 10px !important; box-shadow: none !important;
}}
.problem-grid article, .feature-grid article, .case-card {{
  border-radius: 10px !important; box-shadow: none !important;
}}
/* st.code / st.json: dark highlight blocks break the paper theme — recast as
   editorial mono cards.  Syntax-token colours are flattened to ink tones. */
[data-testid="stCodeBlock"], [data-testid="stJson"] {{
  background: #FFFFFF !important;
  border: 1px solid #E7E0D2 !important;
  border-radius: 10px !important;
}}
[data-testid="stCodeBlock"] pre, [data-testid="stCodeBlock"] code,
[data-testid="stJson"] pre, [data-testid="stJson"] code {{
  background: transparent !important;
  color: #191610 !important;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
  font-size: .8rem !important;
}}
[data-testid="stCodeBlock"] span, [data-testid="stJson"] span {{ color: #4A443A !important; }}
/* Tabs: hairline underline grammar, accent on the active tab. */
[data-testid="stTabs"] [role="tablist"] {{ border-bottom: 1px solid #E7E0D2; }}
[data-testid="stTabs"] [role="tab"] {{ color: #7A7264; font-weight: 650; }}
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {{ color: #191610 !important; font-weight: 700; }}
/* ── v4e mockup alignment (D1 盘口 / D3 公式卡 / D8 复盘磁贴) ──────────────
   Component syntax transplanted from the D-series mockups.  Read-only HTML,
   every value formatted from service fields — no frontend-derived metrics.
   Geometry follows the 10px house radius, not the mockup's 4px. */
.idxrow {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: .75rem; margin-top: .5rem;
}}
.idxtile {{
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px;
  padding: .9rem 1.1rem .8rem;
}}
.idxtile .lab {{
  display: flex; justify-content: space-between; align-items: baseline; gap: .5rem;
  color: #A49B8A; font-size: .66rem; font-weight: 700;
  letter-spacing: .16em; margin-bottom: .55rem;
}}
.idxtile .lab .ev {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: .62rem; letter-spacing: 0; font-weight: 400;
}}
.idxtile .num {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: 1.6rem; font-weight: 700; letter-spacing: -.01em; line-height: 1.1;
  color: #191610; font-variant-numeric: tabular-nums;
}}
.idxtile .num small {{
  font-size: .78rem; font-weight: 400; color: #7A7264; margin-left: .15rem;
}}
.idxtile .chg {{ margin-top: .35rem; font-weight: 700; font-size: .8rem; font-variant-numeric: tabular-nums; }}
.quotegrid {{
  display: grid; grid-template-columns: repeat(3, 1fr);
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px; overflow: hidden;
}}
.quotegrid .qcell {{ padding: .8rem 1.1rem .7rem; border-right: 1px solid #EFE9DC; border-bottom: 1px solid #EFE9DC; }}
.quotegrid .qcell:nth-child(3n) {{ border-right: 0; }}
.quotegrid .qcell:nth-last-child(-n+3) {{ border-bottom: 0; }}
.quotegrid .k {{
  color: #A49B8A; font-size: .66rem; font-weight: 700; letter-spacing: .16em;
  display: flex; justify-content: space-between; align-items: baseline; gap: .5rem;
}}
.quotegrid .k .ev {{
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: .62rem; letter-spacing: 0; font-weight: 400;
}}
.quotegrid .v {{
  margin-top: .3rem; font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: 1.15rem; font-weight: 700; color: #191610; font-variant-numeric: tabular-nums;
}}
.quotegrid .v small {{ font-size: .72rem; font-weight: 400; color: #7A7264; margin-left: .15rem; }}
.quotegrid .v.up {{ color: #C53A3A; }}
.quotegrid .v.down {{ color: #1F8A5D; }}
.formula {{
  background: #F6F2E9; border: 1px solid #E7E0D2; border-radius: 10px;
  padding: .9rem 1.2rem; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: .78rem; color: #4A443A; line-height: 2;
}}
.formula .cap {{
  display: block; font-family: 'Segoe UI', 'Microsoft YaHei', 'PingFang SC', sans-serif;
  font-size: .66rem; font-weight: 700; letter-spacing: .16em; color: #A49B8A;
  margin-bottom: .15rem;
}}
table.tbl td.st.drop {{ color: #7A7264; }}
/* st.form：与 v4c 折叠面板同款白卡发丝线（登录/注册、受控研究、采集表单）。 */
[data-testid="stForm"] {{
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px;
}}
/* D5 会话页：用户气泡（墨底纸字）、AI 生成横幅、右栏信息卡。 */
.bubble-user {{
  background: #191610; color: #FAF8F3; border-radius: 10px 10px 3px 10px;
  padding: .6rem 1rem; max-width: 82%; width: fit-content;
  margin-left: auto; font-size: .88rem; line-height: 1.8;
  overflow-wrap: anywhere;
}}
.badge.ai {{ color: #6B4FA8; background: rgba(107,79,168,.08); }}
.railcard {{
  background: #FFFFFF; border: 1px solid #E7E0D2; border-radius: 10px;
  padding: .8rem 1rem; margin-bottom: .75rem;
}}
.railcard h5 {{
  margin: 0 0 .3rem; font-size: .66rem; font-weight: 700;
  letter-spacing: .2em; color: #A49B8A; text-transform: uppercase;
  font-family: 'Segoe UI', 'Microsoft YaHei', 'PingFang SC', sans-serif;
}}
.railrow {{
  display: flex; justify-content: space-between; align-items: baseline; gap: .6rem;
  padding: .42rem 0; border-bottom: 1px solid #EFE9DC; font-size: .78rem;
}}
.railrow:last-child {{ border-bottom: none; }}
.railrow .k {{ color: #7A7264; white-space: nowrap; }}
.railrow .v {{
  font-weight: 600; color: #191610; text-align: right;
  font-variant-numeric: tabular-nums; overflow-wrap: anywhere;
}}
/* D7 报告页：目录栏（静态大纲，装饰性）。 */
.tocbox .cap {{
  font-size: .66rem; letter-spacing: .22em; color: #A49B8A; font-weight: 700;
  margin-bottom: .4rem;
}}
.tocitem {{
  font-family: Georgia, 'Source Han Serif SC', 'Noto Serif SC', 'SimSun', serif;
  font-size: .8rem; color: #7A7264; padding: .3rem 0 .3rem .7rem;
  border-left: 1px solid #E7E0D2; overflow-wrap: anywhere;
}}
.tocitem.lv1 {{ color: #191610; font-weight: 700; }}
.tocitem.lv2 {{ margin-left: .55rem; }}
.tocitem.lv3 {{ margin-left: 1.1rem; font-size: .74rem; }}
.tocnote {{ margin-top: .5rem; font-size: .68rem; color: #A49B8A; line-height: 1.7; }}
</style>""",
        unsafe_allow_html=True,
    )



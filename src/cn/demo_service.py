"""CARD-15 §10 — workbench Demo 页面的**只读服务层**。

卡 §10 的原话是「Demo 页面不直接读数据库裸数据 —— 必须走服务层接口」。本模块
就是那个接口：它是 Demo 页面唯一允许触碰 CARD-01/05/09/12/22/23/24/25/26 引擎
的地方，页面自己只做渲染。

三条硬约束，都是验收项而不是风格偏好：

* **只读。** 不写文档注册表、不改图、不往工作区落产物（证据包导出写临时目录）。
  演示页面重放多少次，仓库状态都不变。
* **失败不抛。** 每个公开函数返回带 ``status`` 的信封；拿不到就 ``unavailable``
  并附 ``reason``。卡 §9「页面崩溃不影响后端任务」与「浏览器控制台零报错」是硬项，
  而"某份语料不存在"是完全正常的起点状态 —— 它应该显示成一句人话，不是 traceback。
* **不编数字。** 引擎说什么就返回什么。缺输入就报缺，绝不用替代值填补。

**零 LLM。** 本模块只调用确定性引擎；没有模型客户端，没有网络。
"""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PROJECT_ROOT / "tests" / "fixtures"
DOCUMENTS_DIR = FIXTURES / "documents"
DRAFTS_DIR = FIXTURES / "report_drafts"
DEMO_DIR = PROJECT_ROOT / "data" / "demo"
DEMO_ANNUAL_PATH = DEMO_DIR / "annual_report.pdf"
DEMO_DRAFT_PATH = DEMO_DIR / "report_draft.md"
DEMO_DRAFT_ID = "DEMO-CATL-2024"
#: 草稿时点。DEMO_FLOW §2 给的是年报披露后的时点，stale 类规则据此判定。
DEMO_DRAFT_AS_OF = "2025-04-01"
#: 真实年报的页数（仅用于给「首次解析很慢」一个可核对的数字，不参与任何判断）。
DEMO_ANNUAL_PAGES = 229

#: 演示 run 的落点。``output/`` 已在 .gitignore 内，重放不会污染仓库。
RUN_STORE_DIR = PROJECT_ROOT / "output" / "demo" / "runs"
#: 证据包导出的落点（同样是忽略目录）。
PACK_DIR = PROJECT_ROOT / "output" / "demo" / "packs"

STATUS_OK = "ok"
STATUS_UNAVAILABLE = "unavailable"


class DemoServiceError(RuntimeError):
    """内部错误类型；公开函数会把它转成 ``unavailable`` 信封，不外抛。"""


# --------------------------------------------------------------------------- #
# 演示案例目录
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class DemoCase:
    """一份可用于演示的语料，以及它在剧本里承担的角色。"""

    key: str
    label: str
    filename: str
    declared_type: str
    purpose: str


#: 案卷类语料。选择依据是实测产出规模（见 CARD-15 §23），不是随手挑的。
FILING_CASES: Tuple[DemoCase, ...] = (
    DemoCase(
        "acme_break",
        "ACME 约束破坏（植入）",
        "annual_07_acme_constraint_break.pdf",
        "annual",
        "刻意写坏会计约束的年报，用于演示「不可能成立的解析结果被抓出来」",
    ),
    DemoCase(
        "equity",
        "股本/权益完整年报",
        "annual_06_equity_shares.pdf",
        "annual",
        "指标、计算与证据最齐全的一份，图谱/护照/脆弱性默认案例",
    ),
    DemoCase(
        "restatement",
        "重述对比列年报",
        "annual_04_restated_comparative.pdf",
        "annual",
        "带重述与调整后列，口径信号最多，用于演示可比性三态",
    ),
    DemoCase(
        "profit_continued",
        "本期/累计双列年报",
        "annual_01_profit_continued.pdf",
        "annual",
        "本期/累计双列，用于演示 YTD→单季换算的必要性",
    ),
)

DEFAULT_FILING_KEY = "equity"
DEFAULT_ACME_KEY = "acme_break"


def filing_cases() -> List[Dict[str, Any]]:
    return [
        {
            "key": case.key,
            "label": case.label,
            "filename": case.filename,
            "purpose": case.purpose,
            "present": (DOCUMENTS_DIR / case.filename).exists(),
        }
        for case in FILING_CASES
    ]


def demo_material_ready() -> bool:
    """剧本 §1 的真实材料是否就位。缺任一份就整案不下发 —— 不假装有。"""
    return DEMO_ANNUAL_PATH.exists() and DEMO_DRAFT_PATH.exists()


#: DEMO_FLOW §2 的 8 处注入清单。这是**人为注入的设计清单**，不是引擎的检出结果。
#:
#: * ``check_type`` —— 这处注入**设计上**该被哪条规则抓住。
#: * ``match_value`` —— 草稿里那处错误的值片段。用来把「每一处植入」与「引擎的检出」
#:   逐条对齐：同一 check_type 可能命中多条（本材料的 numeric_error 就有 4 条），
#:   只按类型对齐会把 4 条命中算成每一处植入都命中，那是虚报。
#: * 对不上就是漏检，页面与剧本自检都如实标出，不为了让数字好看而改判据。
DEMO_PLANTED: Tuple[Dict[str, str], ...] = (
    {
        "check_type": "numeric_error",
        "severity": "error",
        "match_value": "352,012,554",
        "expected_contains": "362,012,554 千元（合并口径 2024FY）",
        "note": "E1 营业收入写成 352,012,554 千元，年报合并口径为 362,012,554 千元。",
    },
    {
        "check_type": "numeric_error",
        "severity": "error",
        "match_value": "31,000,000",
        "expected_contains": "50,744,682 千元（归母 2024FY）",
        "note": "E2 归母净利润写成 31,000,000 亿元，年报为 50,744,682 千元 —— 量级错误。",
    },
    {
        "check_type": "calculation_error",
        "severity": "error",
        "match_value": "15%",
        "expected_contains": "-9.70%",
        "note": "E3 将 2024 年营业收入同比写成增长 15%；2024/2023 年报数据复算为下降约 9.70%。",
    },
    {
        "check_type": "valuation_multiple_error",
        "severity": "error",
        "match_value": "6 倍 PE",
        "expected_contains": "动力电池可比公司的目标倍数",
        "note": "E4 目标估值倍数借用银行业可比倍数，业务口径不匹配。",
    },
    {
        "check_type": "wrong_page",
        "severity": "error",
        "match_value": "第 45 页",
        "expected_contains": "披露该指标的报表页",
        "note": "E5 引用『年报第 45 页』作为营业收入出处，该页不是披露该指标的报表页。",
    },
    {
        "check_type": "period_error",
        "severity": "error",
        "match_value": "183.56",
        "expected_contains": "18,606,756 千元（2024FY）",
        "note": "E6 把 2023 年研发费用约 183.56 亿元写成 2024 年数值。",
    },
    {
        "check_type": "unsupported_causal_claim",
        "severity": "warning",
        "match_value": "海外订单",
        "expected_contains": "可独立取证的证据",
        "note": "E7『利润增长主要因海外订单放量』在本次材料中没有对应证据支持。",
    },
    {
        "check_type": "scope_error",
        "severity": "error",
        "match_value": "191,320,942",
        "expected_contains": "362,012,554 千元（合并口径）",
        "note": "E8 把母公司口径 191,320,942 千元当成合并口径收入。",
    },
)


def demo_draft_spec() -> Optional[Any]:
    """真实材料草稿的规格 —— 与 CARD-05 的合成规格同形，只是落盘位置不同。

    参考披露是 229 页真实年报全文，草稿是人为注入 8 处错误的文本件。规格里不含
    正文，正文由注册表从磁盘读；``lines`` 只服务合成 PDF 的生成，这里留空。
    """
    if not demo_material_ready():
        return None
    from .checker.draft_corpus import DraftSpec, ExpectedFinding

    return DraftSpec(
        doc_id=DEMO_DRAFT_ID,
        filename=DEMO_DRAFT_PATH.name,
        title="宁德时代 2024 年度研究草稿（真实年报 + 8 处注入错误）",
        lines=(),
        references=(DEMO_ANNUAL_PATH.name,),
        note="真实材料：参考披露为 data/demo/annual_report.pdf 全文，不是合成件。",
        as_of=DEMO_DRAFT_AS_OF,
        expected=tuple(
            ExpectedFinding(
                check_type=item["check_type"],
                claim_index=index,
                severity=item["severity"],
                expected_contains=item["expected_contains"],
                note=item["note"],
            )
            for index, item in enumerate(DEMO_PLANTED)
        ),
    )


def draft_specs() -> List[Any]:
    """真实材料在列时就排在合成件前面 —— 演示默认走真实材料（剧本 §1）。"""
    from .checker.draft_corpus import DRAFT_SPECS

    specs = list(DRAFT_SPECS)
    demo = demo_draft_spec()
    return ([demo] + specs) if demo is not None else specs


def draft_spec_for(doc_id: Optional[str]) -> Optional[Any]:
    """按案例键取草稿规格；``None`` 表示这一键**当前没有可跑的规格**。

    页面据此把用例标成「未接通」或直接不列 —— 列出一个跑不了的用例，
    等于让演示在最后一刻才发现问题。
    """
    specs = draft_specs()
    if not specs:
        return None
    if doc_id:
        return next((spec for spec in specs if spec.doc_id == doc_id), None)
    spec = next((item for item in specs if item.doc_id == default_draft_key()), None)
    return spec if spec is not None else specs[0]


def default_draft_key() -> str:
    """演示默认草稿：真实材料在就用它，否则用植入项最多的合成草稿。

    纠错页的默认选项与剧本自检调的是**同一个函数** —— 两处各算一次默认值，
    迟早会出现「页面演示的」和「自检过的」不是同一份草稿。
    """
    demo = demo_draft_spec()
    if demo is not None:
        return demo.doc_id
    from .checker.draft_corpus import DRAFT_SPECS

    if not DRAFT_SPECS:
        return ""
    return max(DRAFT_SPECS, key=lambda item: len(item.expected)).doc_id


def demo_case_built() -> bool:
    """真实材料案例是否已在本次进程内构建过（决定要不要提示「首次较慢」）。"""
    return DEMO_DRAFT_ID in _DRAFT_STATES


def draft_cases() -> List[Dict[str, Any]]:
    """CARD-05 的草稿语料：哪些是干净的、哪些是植入的、能不能跑。"""
    from .checker.draft_corpus import DRAFT_SPECS

    cases = [
        {
            "key": spec.doc_id,
            "label": spec.title or spec.filename,
            "filename": spec.filename,
            "planted": bool(spec.expected),
            "expected_findings": len(spec.expected),
            "as_of": spec.as_of,
            "present": (DRAFTS_DIR / spec.filename).exists(),
            "runnable": draft_spec_for(spec.doc_id) is not None,
            "source": "fixtures/report_drafts",
        }
        for spec in DRAFT_SPECS
    ]
    if demo_material_ready():
        cases.insert(0, {
            "key": DEMO_DRAFT_ID,
            "label": "宁德时代 2024 年真实年报草稿（人为注入 8 处错误）",
            "filename": DEMO_DRAFT_PATH.name,
            "planted": True,
            "expected_findings": len(DEMO_PLANTED),
            "as_of": DEMO_DRAFT_AS_OF,
            "present": True,
            "runnable": True,
            "source": "data/demo",
            # 真实材料的两份文件的角色，页面与自检都要能如实说出来。
            "reference": DEMO_ANNUAL_PATH.name,
            "reference_pages": DEMO_ANNUAL_PAGES,
        })
    return cases


# --------------------------------------------------------------------------- #
# 案例构建（懒加载 + 进程内缓存）
# --------------------------------------------------------------------------- #
@dataclass
class _FilingState:
    case: DemoCase
    registry: Any
    document_id: str
    document: Any
    normalization: Any
    analysis: Any
    ledger: Any
    graph: Any
    workdir: Path


_FILINGS: Dict[str, _FilingState] = {}
#: 草稿案例：注册表保持打开，跳转要能回查。键是 CARD-05 的 ``doc_id``。
_DRAFT_STATES: Dict[str, Dict[str, Any]] = {}
#: ``document_id -> 本地文件``。跳转要能回到**任何**被摄入过的文件（案卷与草稿
#: 都算），而证据索引里只有 document_id —— 没有这张表就只能放弃跳转。
_DOC_PATHS: Dict[str, Path] = {}
#: ``document_id -> 持有它的注册表``。同一份文件可能被多个案例重复摄入（每次是
#: 一个新的 document_id），所以这张表按 document_id 记，而不是按案例。
_DOC_REGISTRIES: Dict[str, Any] = {}

#: 草稿构建锁。后台预热线程与纠错页可能同时想建**同一份**草稿；没有这把锁就会把
#: 整份年报解析两遍（"预热"最不该有的副作用是让首次等待变成两倍），两个注册表还会
#: 抢同一批文件。锁只覆盖"建"，不覆盖"读" —— 建完之后读是纯查询。
_DRAFT_BUILD_LOCK = threading.Lock()
#: 同一时刻只允许一个预热线程；它也保护下面的进度字典。
_PREWARM_LOCK = threading.Lock()
#: 异步预热的**如实**进度。页面据此显示"还在建 / 建好了 / 失败了"，
#: 而不是先渲染出一个"已就绪"再让现场干等。
_PREWARM: Dict[str, Any] = {
    "thread": None, "doc_id": "", "running": False, "done": False,
    "seconds": 0.0, "elapsed": 0.0, "error": None, "started": 0.0,
}


def reset() -> None:
    """丢弃缓存并关闭注册表（测试与显式重载）。

    先把在飞的预热线程**等完**再清：否则等它建完，会把一份指向已被删除的临时目录的
    状态写回 ``_DRAFT_STATES``，下一个用例拿到的是一个"查得到、但一碰就坏"的句柄。
    等待有上界（真实材料这种量级的构建最多等 5 分钟），不会把收尾挂死。
    """
    thread = _PREWARM.get("thread")
    if isinstance(thread, threading.Thread) and thread.is_alive():
        thread.join(timeout=300.0)
    for state in _FILINGS.values():
        try:
            state.registry.close()
        except Exception:  # noqa: BLE001 - 清理失败不该盖住真正的错误
            pass
        shutil.rmtree(state.workdir, ignore_errors=True)
    for draft in _DRAFT_STATES.values():
        try:
            draft["registry"].close()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(draft["workdir"], ignore_errors=True)
    _FILINGS.clear()
    _DRAFT_STATES.clear()
    _DOC_PATHS.clear()
    _DOC_REGISTRIES.clear()
    #: 预热进度也要跟着作废：清空缓存却留一个 ``done=True`` 会让页面以为材料还在，
    #: 页面上就会出现"已预热"和"查无此文档"同时成立。
    with _PREWARM_LOCK:
        _PREWARM.update({
            "thread": None, "doc_id": "", "running": False, "done": False,
            "seconds": 0.0, "elapsed": 0.0, "error": None, "started": 0.0,
        })


def _case_of(key: str) -> DemoCase:
    for case in FILING_CASES:
        if case.key == key:
            return case
    raise DemoServiceError(f"未知的演示案例: {key}")


def _build_filing(key: str) -> _FilingState:
    """CARD-01 → 02 → 03 → 09，一份文档一条链，全确定性。"""
    from .analysis import analyze_document
    from .documents import DocumentRegistry
    from .evidence import EvidenceLedger
    from .graph import build_graph_from_analysis
    from .normalization import normalize_financials
    from .normalization.evidence_bridge import normalization_jumps, register_normalized_evidence

    case = _case_of(key)
    path = DOCUMENTS_DIR / case.filename
    if not path.exists():
        raise DemoServiceError(f"演示语料不存在: {case.filename}")

    workdir = Path(tempfile.mkdtemp(prefix=f"cn_demo_{key}_"))
    registry = DocumentRegistry(root=workdir / "registry.db", allow_roots=[DOCUMENTS_DIR])
    try:
        ingested = registry.ingest(path, declared_type=case.declared_type, source="admin_import")
        document_id = ingested.document.document_id
        _DOC_PATHS[document_id] = path
        _DOC_REGISTRIES[document_id] = registry
        document = registry.get(document_id)
        normalization = normalize_financials(registry.get_facts(document_id), document)
        analysis = analyze_document(normalization, documents=document)
        ledger = EvidenceLedger(snapshot_id=document_id)
        register_normalized_evidence(document, normalization, ledger=ledger)
        jumps = normalization_jumps(document, normalization)
        graph = build_graph_from_analysis(
            analysis,
            run_id=f"demo-{key}",
            document_id=document_id,
            ledger=ledger,
            jumps=jumps,
        )
    except Exception:
        registry.close()
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    return _FilingState(
        case=case, registry=registry, document_id=document_id, document=document,
        normalization=normalization, analysis=analysis, ledger=ledger, graph=graph,
        workdir=workdir,
    )


def _filing(key: str) -> _FilingState:
    state = _FILINGS.get(key)
    if state is None:
        state = _build_filing(key)
        _FILINGS[key] = state
    return state


def _unavailable(reason: str, **extra: Any) -> Dict[str, Any]:
    return {"status": STATUS_UNAVAILABLE, "reason": reason, **extra}


def _case_brief(state: _FilingState) -> Dict[str, Any]:
    return {
        "key": state.case.key,
        "label": state.case.label,
        "filename": state.case.filename,
        "document_id": state.document_id,
        "company": getattr(state.document, "company", ""),
        "report_period": getattr(state.normalization, "report_period", ""),
        "sha256": getattr(state.document, "sha256", ""),
    }


# --------------------------------------------------------------------------- #
# ① 研报纠错（CARD-05）—— DEMO_FLOW 步骤 6+7，★高潮一
# --------------------------------------------------------------------------- #
def _demo_planted_view() -> List[Dict[str, Any]]:
    """真实材料清单的渲染形态：与合成规格的 ``expected`` 同键，外加对齐用的值。"""
    return [dict(item, claim_index=index) for index, item in enumerate(DEMO_PLANTED)]


def _finding_blob(finding: Mapping[str, Any]) -> str:
    """一条检出的可比对文本。植入项与检出的对齐只在这些字段上进行。"""
    return " ".join(
        str(finding.get(key) or "")
        for key in ("original", "expected", "sentence", "metric", "period", "check_type")
    )


def align_planted(
    planted: Sequence[Mapping[str, Any]], findings: Sequence[Mapping[str, Any]]
) -> Dict[str, Any]:
    """把植入清单与引擎检出逐条对齐，并交出**清单之外的检出**。

    对齐规则：``check_type`` 相同，且（清单给了 ``match_value`` 时）该值片段出现在
    检出的原文/应然值/原句里。合成规格没有 ``match_value``，退化为按类型对齐 —— 那时
    行为与 CARD-05 既有实现一致。

    清单之外不是"无关项"：它要么是真阳性（草稿里还有别的问题），要么是误报。
    两种都只能由人判定，所以这里只负责**让它显形**，不做判断。
    """
    rows: List[Dict[str, Any]] = []
    matched: set = set()
    for item in planted or ():
        check_type = str(item.get("check_type") or "")
        needle = str(item.get("match_value") or "")
        hits = [
            (index, finding)
            for index, finding in enumerate(findings or ())
            if str(finding.get("check_type") or "") == check_type
            and (not needle or needle in _finding_blob(finding))
        ]
        matched.update(index for index, _ in hits)
        rows.append(
            {
                "植入类型": check_type,
                "植入说明": item.get("note") or "",
                "应含": item.get("expected_contains") or "",
                "检出": len(hits),
                "状态": "已检出" if hits else "**漏检**",
                "命中证据": ", ".join(
                    sorted({eid for _, item_finding in hits
                            for eid in (item_finding.get("evidence_ids") or ())})
                ),
                "对齐口径": f"值含 `{needle}`" if needle else "仅按类型",
            }
        )
    return {
        "rows": rows,
        "unmatched": [
            finding
            for index, finding in enumerate(findings or ())
            if index not in matched
        ],
    }


def _draft_state_for(spec: Any) -> Dict[str, Any]:
    """取草稿状态，没有就建一份。**并发安全**：无锁快查 → 加锁复检 → 建。

    复检是必需的：等待构建锁的那段时间里，别的线程（通常是预热线程）可能已经
    把同一份建好了。不加复检，预热就变成"建两遍"。
    """
    state = _DRAFT_STATES.get(spec.doc_id)
    if state is not None:
        return state
    with _DRAFT_BUILD_LOCK:
        state = _DRAFT_STATES.get(spec.doc_id)
        if state is None:
            state = _build_draft_state(spec)
            _DRAFT_STATES[spec.doc_id] = state
    return state


def prewarm(doc_id: Optional[str] = None) -> Dict[str, Any]:
    """先把一份草稿建好，让现场不必等首次解析。**幂等**。

    ``build_seconds`` 只在**本次真的解析了**文件时才是非零：已经建过就报 0.0 并置
    ``already_built=True``。把上一个进程的耗时重复报一遍，会让"现场到底要不要等"
    这个判断失去唯一的判据 —— 预热的意义就是把那个数字变成 0。
    """
    try:
        spec = draft_spec_for(doc_id)
        if spec is None:
            return _unavailable(
                f"未知草稿: {doc_id}" if doc_id else "语料目录里没有可跑的草稿规格。"
            )
        already_built = spec.doc_id in _DRAFT_STATES
        started = time.monotonic()
        state = _draft_state_for(spec)
        elapsed = 0.0 if already_built else time.monotonic() - started
    except Exception as exc:  # noqa: BLE001 - 预热失败要说出来，但不能把页面打崩
        return _unavailable(f"{type(exc).__name__}: {exc}")

    findings = list((state["report"] or {}).get("findings") or ())
    return {
        "status": STATUS_OK,
        "doc_id": spec.doc_id,
        "label": spec.title or spec.filename,
        "document_id": state["document_id"],
        "already_built": already_built,
        #: 本次调用真的花掉的时间（未解析则为 0）。
        "build_seconds": elapsed,
        #: 这份材料**首次**解析的实测耗时，与 ``corrections()`` 同源。
        "first_build_seconds": float(state.get("build_seconds") or 0.0),
        "finding_count": len(findings),
        "planted_count": len(spec.expected),
        "reference_pages": DEMO_ANNUAL_PAGES if spec.doc_id == DEMO_DRAFT_ID else None,
    }


def prewarm_async(doc_id: Optional[str] = None) -> bool:
    """在后台线程里预热。返回**本次调用**是否真的启动了线程。

    已经在跑就返回 ``False``（不是错误，是"不用再来一次"）：现场按两次按钮、或者
    应用启动时自动触发又碰到手动点击，都不该变成两次解析。
    """
    with _PREWARM_LOCK:
        thread = _PREWARM.get("thread")
        if isinstance(thread, threading.Thread) and thread.is_alive():
            return False
        target_doc_id = doc_id or ""
        _PREWARM.update({
            "doc_id": target_doc_id, "running": True, "done": False,
            "seconds": 0.0, "elapsed": 0.0, "error": None,
            "started": time.monotonic(),
        })

        def _run() -> None:
            started = time.monotonic()
            error: Optional[str] = None
            resolved = _PREWARM["doc_id"]
            try:
                payload = prewarm(target_doc_id or None)
                if payload.get("status") == STATUS_OK:
                    resolved = payload["doc_id"]
                else:
                    error = str(payload.get("reason") or "预热未成功")
            except BaseException as exc:  # noqa: BLE001 - 后台线程不许把异常抛给解释器
                error = f"{type(exc).__name__}: {exc}"
            with _PREWARM_LOCK:
                _PREWARM["doc_id"] = resolved
                _PREWARM["seconds"] = time.monotonic() - started
                _PREWARM["elapsed"] = _PREWARM["seconds"]
                _PREWARM["running"] = False
                _PREWARM["done"] = error is None
                _PREWARM["error"] = error

        worker = threading.Thread(target=_run, name="fintrace-demo-prewarm", daemon=True)
        _PREWARM["thread"] = worker
        worker.start()
        return True


def prewarm_state() -> Dict[str, Any]:
    """预热进度快照。页面只渲染这里说的状态，不替它推测。"""
    with _PREWARM_LOCK:
        running = bool(_PREWARM["running"])
        elapsed = (
            time.monotonic() - float(_PREWARM["started"])
            if running and _PREWARM.get("started")
            else float(_PREWARM["seconds"] or 0.0)
        )
        return {
            "status": STATUS_OK,
            "running": running,
            "done": bool(_PREWARM["done"]),
            "error": _PREWARM["error"],
            "doc_id": str(_PREWARM["doc_id"] or ""),
            "seconds": float(_PREWARM["seconds"] or 0.0),
            "elapsed": elapsed,
        }


def corrections(doc_id: Optional[str] = None) -> Dict[str, Any]:
    """对一份含错研报草稿跑确定性核查，返回可直接渲染的纠错报告。

    默认草稿由 :func:`default_draft_key` 决定 —— 与纠错页下拉的默认值**同源**，
    页面演的和自检过的不可能不是同一份。真实材料首次构建要解析整份年报，
    耗时照实记在 ``build_seconds`` 里，页面据此提示而不是让评委干等。
    """
    try:
        spec = draft_spec_for(doc_id)
        if spec is None:
            return _unavailable(
                f"未知草稿: {doc_id}" if doc_id else "语料目录里没有可跑的草稿规格。"
            )
        state = _draft_state_for(spec)
        cached = state["report"]
    except Exception as exc:  # noqa: BLE001 - 页面永不因语料而崩
        return _unavailable(f"{type(exc).__name__}: {exc}")

    findings = list(cached.get("findings") or ())
    by_type: Dict[str, int] = {}
    for item in findings:
        key = str(item.get("check_type") or "unknown")
        by_type[key] = by_type.get(key, 0) + 1

    is_demo = spec.doc_id == DEMO_DRAFT_ID
    planted = _demo_planted_view() if is_demo else [item.to_dict() for item in spec.expected]
    aligned = align_planted(planted, findings)

    return {
        "status": STATUS_OK,
        "doc_id": spec.doc_id,
        "filename": spec.filename,
        "title": spec.title,
        "as_of": spec.as_of,
        "planted": planted,
        "planted_count": len(planted),
        "findings": findings,
        "finding_count": len(findings),
        "by_check_type": dict(sorted(by_type.items())),
        "claim_count": len(cached.get("claims") or ()),
        "summary": cached.get("summary") or {},
        "coverage": cached.get("coverage") or {},
        "evidence_index": cached.get("evidence_index") or {},
        "draft": cached.get("draft") or {},
        "uncertain": {
            "unextracted": len(cached.get("unextracted_sentences") or ()),
            "no_claim": len(cached.get("no_claim_sentences") or ()),
        },
        "uncertain_detail": list(cached.get("unextracted_sentences") or ()),
        # 植入清单 ↔ 检出的对齐结果（含清单之外的检出），页面只渲染不再自己判。
        "aligned": aligned,
        # 这批检出是真实材料还是合成件 —— 页面的话术必须跟着这个字段走。
        "source": "data/demo" if is_demo else "fixtures/report_drafts",
        "reference_documents": list(spec.references),
        "reference_pages": DEMO_ANNUAL_PAGES if is_demo else None,
        "build_seconds": float(state.get("build_seconds") or 0.0),
        # 草稿不是 FILING_CASES 的成员，跳转要走它自己的注册表与文件 —— 页面据此
        # 知道 evidence_id 该交给 document_id 而不是案例 key。
        "case_key": "",
        "draft_document_id": state["document_id"],
        "all_drafts": draft_cases(),
    }


def _build_draft_state(spec: Any) -> Dict[str, Any]:
    """把一份草稿连同它的参考披露装进临时注册表，并跑一次完整核查。

    注册表**保持打开**（不像 CARD-05 的批处理那样用完即关）：纠错页的每一条
    finding 都要能点回原文，而跳转需要 ``locate_fact`` 还活着。进程退出时由
    :func:`reset` 统一收尾。
    """
    from .checker.draft_corpus import market_documents, market_normalized_facts
    from .checker.pipeline import check_draft
    from .documents import DocumentRegistry

    draft_path, references = _spec_inputs(spec)
    started = time.monotonic()
    workdir = Path(tempfile.mkdtemp(prefix=f"cn_demo_draft_{spec.doc_id}_"))
    registry = DocumentRegistry(
        root=workdir / "registry.db",
        allow_roots=[DOCUMENTS_DIR, DRAFTS_DIR, DEMO_DIR],
    )
    try:
        for path, declared in references:
            if not path.exists():
                continue
            ingested = registry.ingest(path, declared_type=declared, source="admin_import")
            _DOC_PATHS[ingested.document.document_id] = path
            _DOC_REGISTRIES[ingested.document.document_id] = registry
        draft = registry.ingest(draft_path, declared_type="report_draft", source="admin_import")
        _DOC_PATHS[draft.document.document_id] = draft_path
        _DOC_REGISTRIES[draft.document.document_id] = registry
        report = check_draft(
            draft.document.document_id,
            registry=registry,
            as_of=spec.as_of,
            extra_facts=market_normalized_facts() if spec.uses_market_document else (),
            extra_documents=market_documents() if spec.uses_market_document else (),
        )
    except Exception:
        registry.close()
        shutil.rmtree(workdir, ignore_errors=True)
        raise
    return {"registry": registry, "document_id": draft.document.document_id,
            "report": report, "workdir": workdir,
            "build_seconds": time.monotonic() - started}


def _spec_inputs(spec: Any) -> Tuple[Path, List[Tuple[Path, str]]]:
    """草稿本体与参考披露的落盘位置。真实材料在 ``data/demo``，其余在 ``tests/fixtures``。"""
    if spec.doc_id == DEMO_DRAFT_ID:
        return DEMO_DRAFT_PATH, [(DEMO_ANNUAL_PATH, "annual")]
    references = [
        (
            DOCUMENTS_DIR / filename,
            "annual" if str(filename).startswith("annual") else "announcement",
        )
        for filename in spec.references
    ]
    return DRAFTS_DIR / spec.filename, references


# --------------------------------------------------------------------------- #
# ② 主张-证据图谱（CARD-09）—— DEMO_FLOW 步骤 9+10 的「点击结论→逐层展开」
# --------------------------------------------------------------------------- #
def graph_view(key: str = DEFAULT_FILING_KEY) -> Dict[str, Any]:
    """结论 → 计算 → 输入证据 → 原始页码，四个层次一次给全。"""
    from .graph.models import ROLE_RANK
    from .graph.propagation import claim_status, structural_status

    try:
        state = _filing(key)
        graph = state.graph
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []
    claim_rows: List[Dict[str, Any]] = []

    for claim_id, claim in sorted(graph.claims.items()):
        status, reasons, _blocked = claim_status(graph, claim)
        claim_rows.append(
            {
                "claim_id": claim_id,
                "claim_type": claim.claim_type,
                "text": claim.text,
                "metric": claim.metric,
                "period_key": claim.period_key,
                "scope": getattr(claim, "scope", None),
                "validation_status": claim.validation_status,
                "verification_status": claim.verification_status,
                "propagated_status": status,
                "structural_status": structural_status(graph, claim),
                "reasons": reasons,
                "evidence_ids": list(claim.evidence_ids),
                "calculation_ids": list(claim.calculation_ids),
                "derived_from": list(claim.derived_from),
            }
        )
        nodes.append(
            {
                "id": claim_id,
                "type": "claim",
                "subtype": claim.claim_type,
                "label": claim.metric or claim.text[:24],
                "status": status,
                "period": claim.period_key or "",
            }
        )
        for calc_id in claim.calculation_ids:
            edges.append({"source": claim_id, "target": calc_id, "kind": "uses_calculation", "role": "REQUIRED"})
        for evidence_id in claim.evidence_ids:
            edges.append({"source": claim_id, "target": evidence_id, "kind": "supported_by", "role": "REQUIRED"})
        for parent in claim.derived_from:
            edges.append({"source": parent, "target": claim_id, "kind": "derived_from", "role": "SUPPORTING"})

    for calc_id, node in sorted(graph.calculations.items()):
        nodes.append(
            {
                "id": calc_id,
                "type": "calculation",
                "subtype": node.operation,
                "label": node.metric or node.formula,
                "status": node.validation_status,
                "formula": node.formula,
            }
        )
        for operand in node.inputs:
            if operand.kind == "evidence":
                edges.append({"source": operand.ref, "target": calc_id, "kind": "input", "role": "REQUIRED"})
            elif operand.kind == "calculation":
                edges.append({"source": operand.ref, "target": calc_id, "kind": "input", "role": "REQUIRED"})

    for evidence_id, node in sorted(graph.evidence_index.items()):
        nodes.append(
            {
                "id": evidence_id,
                "type": "evidence",
                "subtype": node.kind,
                "label": node.metric or evidence_id,
                "status": "active" if node.active else "deactivated",
                "page": node.page,
                "document_id": node.document_id,
                "jumpable": bool(node.page),
            }
        )

    located = sum(1 for node in graph.evidence_index.values() if node.page)
    return {
        "status": STATUS_OK,
        "case": _case_brief(state),
        "run_id": graph.run_id,
        "claim_rows": claim_rows,
        "nodes": nodes,
        "edges": edges,
        "counts": {
            "claims": len(graph.claims),
            "calculations": len(graph.calculations),
            "evidence": len(graph.evidence_index),
            "evidence_located": located,
            "theses": len(graph.theses),
        },
        "role_order": list(ROLE_RANK),
        "warnings": list(graph.warnings),
        "deactivations": list(graph.deactivations),
        "stale_claims": list(graph.stale_claims),
    }


# --------------------------------------------------------------------------- #
# ③ ACME 约束（CARD-22）—— DEMO_FLOW 步骤 4b，创新展示一
# --------------------------------------------------------------------------- #
def _envelope(payload: Dict[str, Any], engine_key: str) -> Dict[str, Any]:
    """把引擎载荷包进服务信封，**保留**引擎自己的 ``status``。

    信封需要一个"这次调用成不成功"的状态，而 CARD-22/24/25 的载荷里也有一个叫
    ``status`` 的字段，含义完全不同（约束族/脆弱性/重验证的结论状态）。直接覆盖
    会把"引擎说它没法判定"悄悄变成"一切正常" —— 所以先搬到 ``engine_key`` 再改。
    """
    engine_status = payload.pop("status", None)
    if engine_status is not None:
        payload[engine_key] = engine_status
    payload["status"] = STATUS_OK
    return payload


def acme_view(key: str = DEFAULT_ACME_KEY) -> Dict[str, Any]:
    from .acme import validate_multimodal_evidence

    try:
        state = _filing(key)
        raw_facts = state.registry.get_facts(state.document_id)
        report = validate_multimodal_evidence(
            state.normalization.facts,
            state.normalization.statements,
            raw_facts=raw_facts,
            text_facts=raw_facts,
            scope_signals=state.analysis.scope_signals,
            document_id=state.document_id,
            detected_at="",
        )
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = report.to_dict()
    payload["case"] = _case_brief(state)
    return _envelope(payload, "acme_status")


# --------------------------------------------------------------------------- #
# ④ 结论护照 + VERIFY CLAIM（CARD-23）—— DEMO_FLOW 步骤 7b，★核心动作
# --------------------------------------------------------------------------- #
def _proof_context(state: _FilingState, claim_id: str = ""):
    from .proof import ProofContext

    def _loader(wanted: str) -> Optional[bytes]:
        """读回摄入时的字节，让 §7.1 的哈希被**重算**而不是被信任。"""
        record = state.registry.get(wanted)
        stored = getattr(record, "stored_path", None)
        if not stored:
            return None
        path = Path(stored)
        return path.read_bytes() if path.exists() else None

    declared_scope = ""
    for claim in state.graph.claims.values():
        if claim.claim_id == claim_id:
            declared_scope = str(getattr(claim, "scope", "") or "")
            break

    return ProofContext(
        graph=state.graph,
        calculation_registry=getattr(state.analysis, "registry", None),
        run_id=state.graph.run_id,
        document_hashes=(
            {state.document_id: state.document.sha256} if getattr(state.document, "sha256", "") else {}
        ),
        document_loader=_loader,
        declared_scopes={claim_id: declared_scope} if (claim_id and declared_scope) else {},
        detected_at="",
    )


def passport_view(key: str = DEFAULT_FILING_KEY, claim_id: str = "") -> Dict[str, Any]:
    """一张护照 + 一次 VERIFY CLAIM。``claim_id`` 留空时取图上第一条结论。"""
    from .proof import build_financial_proof_object, verify_claim

    try:
        state = _filing(key)
        graph = state.graph
        if not graph.claims:
            return _unavailable("该文档没有产出任何 claim，无法构建护照。")
        target = claim_id or sorted(graph.claims)[0]
        if target not in graph.claims:
            return _unavailable(f"未知 claim: {target}")
        context = _proof_context(state, target)
        passport = build_financial_proof_object(target, context)
        verification = verify_claim(target, context)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    claim = graph.claims[target]
    return {
        "status": STATUS_OK,
        "case": _case_brief(state),
        "claim_id": target,
        "claim": claim.to_dict(),
        "selectable": sorted(graph.claims),
        "passport": passport.to_dict(),
        "verification": verification.to_dict(),
        "overall_status": verification.overall_status,
        "status_reasons": list(verification.status_reasons),
        "checks": [item.to_dict() for item in verification.checks],
        "verified_at": verification.verified_at,
        "engine": "src.cn.proof（确定性重算与重查，模型不参与）",
    }


def verify_view(key: str = DEFAULT_FILING_KEY, claim_id: str = "") -> Dict[str, Any]:
    """只跑一次 **VERIFY CLAIM**（不构建护照）。

    与 :func:`passport_view` 分开，是为了让页面上的按钮**真的重跑一次证明**，
    而不是回放一遍页面加载时算过的结果 —— 剧本步骤 7b 要的正是"点击 → 系统
    重新执行"。验证路径纯确定性：重查文档哈希、重算公式、检查依赖状态，模型不参与。
    """
    from .proof import verify_claim

    try:
        state = _filing(key)
        graph = state.graph
        if not graph.claims:
            return _unavailable("该文档没有产出任何 claim，无从验证。")
        target = claim_id or sorted(graph.claims)[0]
        if target not in graph.claims:
            return _unavailable(f"未知 claim: {target}")
        verification = verify_claim(target, _proof_context(state, target))
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    return {
        "status": STATUS_OK,
        "claim_id": target,
        "overall_status": verification.overall_status,
        "status_reasons": list(verification.status_reasons),
        "checks": [item.to_dict() for item in verification.checks],
        "verified_at": verification.verified_at,
        "engine": "src.cn.proof（确定性重算与重查，模型不参与）",
    }


# --------------------------------------------------------------------------- #
# ⑤ 逻辑脆弱性（CARD-24）—— DEMO_FLOW 步骤 10b，创新展示三
# --------------------------------------------------------------------------- #
def fragility_view(key: str = DEFAULT_FILING_KEY) -> Dict[str, Any]:
    """关键依赖 / 单点失效 / 最小割集 / 监控计划。

    **Thesis 是声明式的，而且必须说清楚。** 现有语料解析出的 claim 全是
    ``fact``，没有一条 ``inference``（CARD-24 §23 已记录该语料缺口），所以
    推论式 Thesis 路径暂无材料。本页改为**显式声明**一条 Thesis：它依赖图上
    全部指标事实（REQUIRED），于是割集会沿 REQUIRED 边下钻到证据层。
    ``thesis_source`` 如实回报为 ``declared`` —— "分析对象是哪来的"不是隐含信息。
    """
    from .fragility import build_fragility_report, resolve_theses
    from .graph.models import ROLE_REQUIRED

    try:
        state = _filing(key)
        graph = state.graph
        claim_ids = [cid for cid, claim in sorted(graph.claims.items()) if claim.claim_type == "fact"]
        if not claim_ids:
            return _unavailable("该文档没有 fact 级 claim，没有可分析的逻辑。")
        declared = [
            {
                "thesis_id": f"thesis_demo_{state.case.key}",
                "statement": f"{state.document.company or state.case.filename} 当期财务健康度判断",
                "claim_ids": claim_ids,
                "dependency_roles": {cid: ROLE_REQUIRED for cid in claim_ids},
            }
        ]
        theses, source = resolve_theses(graph, declared)
        report = build_fragility_report(
            graph, [item.thesis_id for item in theses], None, thesis_source=source
        )
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = report.to_dict()
    payload["case"] = _case_brief(state)
    payload["thesis_source"] = source
    payload["thesis_source_note"] = (
        "declared：本演示显式声明 Thesis（语料无 inference claim，推论式路径暂无材料）"
        if source == "declared"
        else source
    )
    return _envelope(payload, "fragility_status")


# --------------------------------------------------------------------------- #
# ⑥ 时间重验证（CARD-25）—— DEMO_FLOW 失败注入 F9
# --------------------------------------------------------------------------- #
def _supersession_pair(graph: Any) -> List[str]:
    """挑一对**同指标、不同期间**的证据节点作为（旧值, 新值）。

    任意两个证据节点凑不出"替代"这件事 —— 替代关系的语义是"同一条口径上，
    新的披露顶掉了旧的"。所以这里只在同 metric 的节点里按期间排序取相邻两期；
    找不到就返回空列表，让调用方如实报缺，而不是硬凑一对假血缘。
    """
    by_metric: Dict[str, List[Any]] = {}
    for node in graph.evidence_index.values():
        if node.metric:
            by_metric.setdefault(str(node.metric), []).append(node)
    for metric in sorted(by_metric):
        nodes = sorted(by_metric[metric], key=lambda item: str(item.period_key or ""))
        periods = [str(item.period_key or "") for item in nodes]
        if len(nodes) >= 2 and len(set(periods)) >= 2:
            return [nodes[0].evidence_id, nodes[-1].evidence_id]
    return []


def temporal_view(
    key: str = DEFAULT_FILING_KEY, old_id: str = "", new_id: str = ""
) -> Dict[str, Any]:
    """导入一次"世界变了"的事件，看它波及到哪些 Fact/Calculation/Claim。

    默认事件是**同一指标上跨期的一次替代**（例如 2024FY 披露被 2025FY 顶掉），
    因为这才是替代语义 —— 见 :func:`_supersession_pair`。
    """
    from .conflict import CHANGE_VERSION_SUPERSESSION
    from .temporal import ingest_temporal_event
    from .temporal.models import EVENT_CORRECTION, TemporalEvent

    try:
        state = _filing(key)
        graph = state.graph
        if not graph.claims:
            return _unavailable("该文档没有产出 claim，无从重验证。")
        if old_id and new_id:
            seeds = [old_id, new_id]
        else:
            seeds = _supersession_pair(graph)
        if len(seeds) < 2:
            return _unavailable(
                "图上找不到同指标跨期的两条证据，构成不了一次「替代」事件"
                "（替代的语义就是同口径上新的顶掉旧的）。"
            )
        # ``VERSION_SUPERSESSION`` 必须同时说明两件事：被替代的**旧**节点（``supersedes``）
        # 和顶替它的**新**节点（``changed_source_ids`` 里的另一个）。只给一边，引擎只能
        # 拒答 —— 它既无法知道哪条退出当前口径，也无法建立替代方向。
        event = TemporalEvent(
            event_id=f"demo-event-{state.case.key}",
            event_kind=CHANGE_VERSION_SUPERSESSION,
            event_type=EVENT_CORRECTION,
            description="演示：同一指标上新的披露进入，旧值退出当前口径。",
            changed_source_ids=tuple(seeds),
            supersedes=seeds[0],
        )
        report = ingest_temporal_event(graph, event, measure_latency=False)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = report.to_dict()
    payload["case"] = _case_brief(state)
    payload["old_id"], payload["new_id"] = seeds[0], seeds[1]
    return _envelope(payload, "revalidation_status")


# --------------------------------------------------------------------------- #
# ⑦ 审计回放 + 证据包（CARD-12）
# --------------------------------------------------------------------------- #
def _recorder(store_dir: Optional[Path] = None):
    """录制器工厂。

    ``store_dir`` 默认值在**调用时**取模块全局，不写进函数签名 —— 默认参数在
    import 时求值一次，之后 monkeypatch ``RUN_STORE_DIR`` 就再也不会生效，
    测试无法把录制重定向到临时目录（会被迫往 ``output/`` 里写）。
    """
    from .runs.recorder import RunRecorder

    return RunRecorder(store_dir or RUN_STORE_DIR)


def runs_catalog() -> Dict[str, Any]:
    from .runs.recorder import list_runs, load_manifest

    try:
        run_ids = list(list_runs(RUN_STORE_DIR))
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")
    items: List[Dict[str, Any]] = []
    for run_id in run_ids:
        try:
            manifest = load_manifest(RUN_STORE_DIR, run_id)
        except Exception as exc:  # noqa: BLE001
            items.append({"run_id": run_id, "error": f"{type(exc).__name__}: {exc}"})
            continue
        items.append(
            {
                "run_id": run_id,
                "started_at": manifest.started_at,
                "finished_at": manifest.finished_at,
                "execution_mode": manifest.execution_mode,
                "model": manifest.model or "（未使用模型）",
                "parser": f"{manifest.parser_name}@{manifest.parser_version}",
                "git_commit": manifest.git_commit,
                "snapshot_id": manifest.snapshot_id,
                # CARD-14: the reason is spelled out rather than shown as a blank
                # cell — this run parses and computes, it never sends a prompt, so
                # a null hash is a true statement about the run, not a missing field.
                "prompt_hash": manifest.prompt_hash,
                "prompt_hash_note": (
                    "已记录" if manifest.prompt_hash
                    else "未调用 LLM prompt（本 run 只解析/归一化/计算/校验）"
                ),
            }
        )
    return {"status": STATUS_OK, "store_dir": str(RUN_STORE_DIR), "items": items, "count": len(items)}


def prompt_registry_view() -> Dict[str, Any]:
    """CARD-14 §14 的注册表数据：name / version / hash + 各流程的组合哈希。

    §14 要求演示「注册表页 + manifest 中的 prompt_hash」。本函数**只读**：注册表来自
    ``src/agents/prompts``，manifest 那一列来自 :func:`runs_catalog`。因此没有 run 时
    那一列如实为空，不会补造一条。

    ``lock_in_sync`` 是「同版本内容只增不改」闸门的实时状态 —— 与测试里那条断言同源。
    """
    try:
        from src.agents.prompts import registry_table, usage_log

        table = registry_table()
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    catalog = runs_catalog()
    recorded = [
        {
            "run_id": item["run_id"],
            "prompt_hash": item.get("prompt_hash"),
            "prompt_hash_note": item.get("prompt_hash_note"),
        }
        for item in catalog.get("items", ())
        if "error" not in item
    ]
    lock = dict(table.get("lock") or {})
    return {
        "status": STATUS_OK,
        "templates_dir": table["templates_dir"],
        "count": table["count"],
        "prompts": table["prompts"],
        "bundles": table["bundles"],
        "lock": lock,
        "lock_in_sync": not any(lock.get(key) for key in ("lock", "missing", "changed", "added")),
        "usage": usage_log(),
        "recorded_runs": recorded,
        "unavailable_reason": None if table["count"] else "no_prompt_templates_registered",
    }


def record_demo_run(key: str = DEFAULT_FILING_KEY) -> Dict[str, Any]:
    """把一份文档的真实解析链录成一个可回放的 run。

    这不是"造一条演示数据"：跑的是同一个确定性管线，事件流是**真的发生过的**
    步骤（文件装载 → 解析 → 归一化 → 计算 → 结论 → 校验）。演示需要一条 run
    才回放得起来，而仓库里目前没有任何 run（``runs/`` 从未生成）。
    """
    from .runs.models import RunConfig, RunInputDoc

    try:
        state = _filing(key)
        path = DOCUMENTS_DIR / state.case.filename
        recorder = _recorder()
        run_id = recorder.start(
            RunConfig(
                input_documents=[RunInputDoc(path=str(path))],
                parser_name=getattr(state.document, "parser_name", "pdfplumber"),
                parser_version=getattr(state.document, "parser_version", "unknown"),
                execution_mode="offline",
                snapshot_id=None,
                random_seed=0,
            )
        )
        recorder.emit("file_load", "document_loaded", {"path": state.case.filename},
                      {"document_id": state.document_id, "page_count": getattr(state.document, "page_count", None)},
                      "ok")
        facts = state.registry.get_facts(state.document_id)
        recorder.emit("parse", "facts_extracted", {"document_id": state.document_id},
                      {"fact_count": len(facts)}, "ok")
        recorder.emit("normalize", "normalized", {"fact_count": len(facts)},
                      {"metric_count": len(state.analysis.metrics)}, "ok")
        for node in sorted(state.graph.calculations.values(), key=lambda item: item.calculation_id):
            recorder.emit(
                "calculation", "recomputed", {"calculation_id": node.calculation_id},
                {"value": node.output.get("value") if isinstance(node.output, dict) else None,
                 "status": node.validation_status},
                "ok" if node.validation_status == "ok" else "warning",
                calculation_id=node.calculation_id,
            )
        for claim_id in sorted(state.graph.claims):
            recorder.emit("claim", "claim_registered", {"claim_id": claim_id},
                          {"validation_status": state.graph.claims[claim_id].validation_status}, "ok")
        warnings = list(state.graph.warnings) + list(getattr(state.analysis, "warnings", []) or [])
        recorder.emit("validation", "validated", {"claim_count": len(state.graph.claims)},
                      {"warnings": len(warnings)}, "warning" if warnings else "ok")
        recorder.finish("ok")
        # CARD-12 §4：run 目录 = manifest + events + **各模块产物**。前两件由 recorder
        # 写，第三件一直没人写，于是 pack 永远只能装 4/13 件，而 claims.json 还是手写的
        # 占位符（断言"本 run 未产生 claim 级产物"—— 与它旁边那条 run 直接矛盾）。
        # 在这里补上：读的是刚跑完的同一份 state，不重新解析、不重新计算。
        from .run_artefacts import write_run_artefacts

        artefacts = write_run_artefacts(recorder.store_dir / run_id, state=state, run_id=run_id)
        return {
            "status": STATUS_OK,
            "run_id": run_id,
            "case": _case_brief(state),
            "artefacts": sorted(artefacts),
        }
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")


def _latest_run(store_dir: Path) -> str:
    """最近一次 run：按 ``manifest.json`` 的 mtime 排，**不是**按 run_id 字典序。

    原先默认取 ``sorted(available)[-1]``。run_id 是随机 hex，字典序跟时间没关系，
    所以「默认展示最新一次」在有一条以上 run 时实际是「取 id 排最后的那次」。产物
    补齐之后这个偏差会直接显形：回放/导出会挑中一个从没写过产物的旧 run，然后如实
    报「缺 8 件」—— 缺的是那次旧 run 的产物，不是导出器的问题。
    """
    from .runs.recorder import list_runs

    runs = list(list_runs(store_dir))
    if not runs:
        return ""

    def _stamp(run_id: str) -> float:
        try:
            return (store_dir / run_id / "manifest.json").stat().st_mtime
        except OSError:
            return -1.0

    return max(runs, key=lambda run_id: (_stamp(run_id), run_id))


def replay_view(run_id: str = "") -> Dict[str, Any]:
    """十一阶段时间线。未记录到的阶段如实标 ``not_recorded``，不省略。"""
    from .evidence_pack import replay_timeline
    from .runs.recorder import list_runs, load_events

    try:
        available = list(list_runs(RUN_STORE_DIR))
        if not available:
            return _unavailable("尚无 run 记录。先在「审计回放」页点一次『录制一次真实 run』。")
        target = run_id or _latest_run(RUN_STORE_DIR)
        if target not in available:
            return _unavailable(f"未知 run_id: {target}")
        events = load_events(RUN_STORE_DIR, target)
        timeline = replay_timeline(events, page_size=0)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    timeline["status"] = STATUS_OK
    timeline["run_id"] = target
    timeline["available_runs"] = sorted(available)
    return timeline


def _collect_run_artefacts(run_dir: Path) -> Dict[str, Any]:
    """run 目录里所有落在 pack 清单上的产物，按 pack 文件名收集。

    收集到的是 ``Path`` 而不是内容：导出器对 ``Path`` 是**按文件复制**，少一次
    「读成字符串再写回去」就少一次让 pack 与 run 目录说不同话的机会。

    ``manifest.json`` / ``events.jsonl`` 也一并列出，虽然导出器会跳过它们 ——
    让它用 run 目录自己那两份，总好过这里再复制一份可能过期的。
    """
    from .evidence_pack import PACK_FILE_NAMES

    collected: Dict[str, Any] = {}
    for name in PACK_FILE_NAMES:
        candidate = run_dir / name
        if candidate.exists():
            collected[name] = candidate
    return collected


def _pack_declarations(pack_dir: Path) -> Dict[str, Any]:
    """从包内的 ``report.json`` 取回「哪些件结构上不产出」。

    包校验只会说「缺 valuation.xlsx」；口径性缺失与真缺口在校验层长得一模一样。
    归因写在 run 产物里，读回来贴在信封上，免得每个读残包的人各推一遍。

    读不到就返回 ``None`` / ``{}``，而不是省掉这两个键：调用方要能区分
    「没有口径性缺失」和「这个字段根本不存在」。
    """
    declarations: Dict[str, Any] = {"run_scope": None, "declared_absences": {}}
    path = Path(pack_dir) / "report.json"
    if not path.is_file():
        return declarations
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return declarations
    if not isinstance(report, dict):
        return declarations
    declarations["run_scope"] = report.get("scope")
    declarations["declared_absences"] = dict(report.get("declared_absences") or {})
    return declarations


def export_pack_view(run_id: str = "") -> Dict[str, Any]:
    """导出证据包并报告**缺哪些件** —— 残包不伪装成完整包。

    包的内容**全部取自 run 目录**，这里不另写一份。文档级 run 里没有
    ``valuation.xlsx``（那是 CARD-08 对 symbol 级 run 的产出），于是它就该被判
    「完整性缺件」—— 如实报缺，而不是在导出时补一个占位文件凑满 13 件。
    """
    from .evidence_pack import export_evidence_pack, validate_pack, zip_path_for
    from .runs.recorder import list_runs

    try:
        available = list(list_runs(RUN_STORE_DIR))
        if not available:
            return _unavailable("尚无 run 记录，没有可打包的内容。")
        target = run_id or _latest_run(RUN_STORE_DIR)
        PACK_DIR.mkdir(parents=True, exist_ok=True)
        pack_dir = export_evidence_pack(
            target,
            store_dir=RUN_STORE_DIR,
            artefacts=_collect_run_artefacts(RUN_STORE_DIR / target),
            out_dir=PACK_DIR / target,
            make_zip=True,
        )
        validation = validate_pack(pack_dir)
        zip_path = zip_path_for(pack_dir)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = validation.to_dict()
    payload["run_id"] = target
    payload.update(_pack_declarations(pack_dir))
    payload["pack_dir"] = str(pack_dir)
    payload["zip_path"] = str(zip_path) if zip_path and Path(zip_path).exists() else ""
    payload["zip_bytes"] = Path(zip_path).read_bytes() if zip_path and Path(zip_path).exists() else b""
    return _envelope(payload, "pack_status")


# --------------------------------------------------------------------------- #
# ⑧ 对抗注入（CARD-12 七场景 / CARD-25 / CARD-26 FinFuzz）
# --------------------------------------------------------------------------- #
def injections_catalog() -> Dict[str, Any]:
    from .failure_injection import SCENARIOS

    return {
        "status": STATUS_OK,
        "items": [
            {
                "scenario_id": spec.scenario_id,
                "slug": spec.slug,
                "title": spec.title,
                "injection": spec.injection,
                "expected_behavior": spec.expected_behavior,
                "deferred_to": spec.deferred_to,
            }
            for spec in SCENARIOS
        ],
    }


def run_injection(scenario_id: int) -> Dict[str, Any]:
    from .failure_injection import run_scenario

    try:
        result = run_scenario(int(scenario_id))
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")
    payload = result.to_dict()
    payload["status"] = STATUS_OK
    return payload


def adversarial_view(operator: Optional[str] = None) -> Dict[str, Any]:
    """FinFuzz 报告：按错误类型分层报检出率，并区分抽取器/核查器归因。"""
    from .finfuzz import load_corpus, run_corpus

    try:
        loaded = load_corpus()
        cases = list(loaded.cases)
        if not cases:
            reasons = "; ".join(f"{item['doc_id']}:{item['reason']}" for item in loaded.skipped)
            return _unavailable(f"FinFuzz 语料不可用（{reasons or '无合格案例'}）。")
        operators = [operator] if operator else None
        report, skipped = run_corpus(cases, operators, seed=42)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = report.to_dict()
    payload["skipped_count"] = len(skipped)
    payload["cases"] = [case.doc_id for case in cases]
    # 语料侧被剔掉的 claim 也要露出来：否则"召回率很漂亮"可能只是语料变小了。
    payload["excluded_claims"] = sum(len(case.excluded) for case in cases)
    return _envelope(payload, "finfuzz_status")


# --------------------------------------------------------------------------- #
# ⑦ 相对估值（CARD-08）—— DEMO_FLOW 步骤 8
# --------------------------------------------------------------------------- #
#: 演示里来宾最熟的标的；本地有它最新时点的快照就优先当默认案例。
VALUATION_PREFERRED_SYMBOL = "600519.SH"


def valuation_cases() -> List[Dict[str, Any]]:
    """可选的快照案例，最新研究时点在前。

    这里的材料是**快照**而不是文档 —— 估值需要行情与股本，文档语料给不出来。
    按 ``research_as_of`` 倒序，刚刷新的数据自然排在前面。
    """
    from . import workbench_service as service

    items = sorted(
        service.list_research(),
        key=lambda item: (str(item.get("research_as_of") or ""), str(item.get("id") or "")),
        reverse=True,
    )
    return [
        {
            "id": item["id"],
            "label": (
                f"{item.get('name') or item.get('symbol')}（{item.get('symbol')}）"
                f" · {str(item.get('research_as_of') or '')[:10]}"
            ),
            "symbol": item.get("symbol"),
            "research_as_of": item.get("research_as_of"),
            "provider": item.get("provider"),
        }
        for item in items
    ]


def default_valuation_snapshot(
    cases: Optional[Sequence[Dict[str, Any]]] = None,
) -> str:
    """默认案例：优先茅台的最新时点，没有就用最新时点的第一只。

    **标注为缺字段的快照不当默认。** ``bootstrap_demo.py`` 会生成一份故意缺总股本的
    演示快照（id 含 ``missing``），它的用途是手动切过去看闸门阻断；拿它当默认，打开
    页面第一眼就是「缺关键输入」，等于把演示卖点变成了默认状态。
    """
    items = list(cases if cases is not None else valuation_cases())
    if not items:
        return ""
    complete = [
        item for item in items if "missing" not in str(item.get("id") or "").lower()
    ]
    candidates = complete or items
    preferred = [
        item for item in candidates if str(item.get("symbol")) == VALUATION_PREFERRED_SYMBOL
    ]
    return str((preferred or candidates)[0]["id"])


def valuation_view(snapshot_id: str = "") -> Dict[str, Any]:
    """同行估值读数 + Validator 闸门，**不重算任何数字**。

    ``workbench_service.research_valuation`` 已经做完了"能不能给隐含价"这件事：
    闸门阻断时它把 ``implied_price*`` 清空并记 ``gated_reason``。本函数只补上快照
    元信息与就绪检查。

    **未接线的部分如实声明**：Bear/Base/Bull 情景与 PE×EPS、PB×BPS 敏感性矩阵在
    ``src/cn/valuation.py`` 里已有实现（``build_valuation``），但还没有接进这条只读
    服务路径 —— 本页展示的是同行分布区间（p25 / 中位 / p75）与闸门，而不是三情景。
    不把没接的东西画成接过了。
    """
    from . import workbench_service as service

    try:
        cases = valuation_cases()
        if not cases:
            return _unavailable("本地没有任何快照；先运行 scripts/bootstrap_demo.py 或采集快照。")
        chosen = snapshot_id or default_valuation_snapshot(cases)
        known = {item["id"] for item in cases}
        if chosen not in known:
            return _unavailable(f"快照 {chosen} 不在本地快照目录里。")
        payload = service.research_valuation(chosen)
        readiness = service.research_readiness(chosen)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload["snapshot"] = next(item for item in cases if item["id"] == chosen)
    payload["readiness"] = {
        "status": readiness.get("status"),
        "checks": readiness.get("checks"),
        "warnings": readiness.get("warnings"),
        "blocked": readiness.get("blocked"),
    }
    payload["scenario_note"] = (
        "情景与敏感性矩阵的输入取自 research_summary 的关键指标（价、股本、TTM 利润/营收、"
        "归母权益）与同行目标倍数，再由 valuation.build_valuation 计算；参数缺一项就不出数。"
    )
    payload["scenario_block"] = _scenario_block(chosen, payload)
    return _envelope(payload, "valuation_status")


def _scenario_block(snapshot_id: str, peer_payload: Mapping[str, Any]) -> Dict[str, Any]:
    """CARD-08 §7.3：Bear/Base/Bull 三情景 + PE×EPS / PB×BPS 敏感性矩阵。

    输入**复用服务层已经算出来的数**，不另起一套推导：关键指标来自
    ``research_summary``，目标倍数来自 ``research_peer_valuation``。缺任何一项就
    返回 ``available=False`` 和原因 —— 情景数字是给人看的，宁可不给，也不给一个
    用替代值凑出来的。
    """
    from .valuation import AssumptionRegistry, ValuationInputs, build_valuation

    from . import workbench_service as service

    try:
        summary = service.research_summary(snapshot_id)
        metrics = summary.get("key_metrics") or {}
        required = ("total_shares", "ttm_net_profit", "ttm_revenue", "book_equity")
        missing = [name for name in required if not metrics.get(name)]
        if peer_payload.get("target_price") is None:
            missing.append("price")
        if missing:
            return {
                "available": False,
                "reason": "缺关键输入：" + "、".join(missing) + "（情景不出数）",
            }
        inputs = ValuationInputs(
            symbol=str(peer_payload.get("snapshot", {}).get("symbol") or summary.get("symbol") or ""),
            raw_price=float(peer_payload["target_price"]),
            total_shares=float(metrics["total_shares"]),
            net_profit_parent_ttm=float(metrics["ttm_net_profit"]),
            revenue_ttm=float(metrics["ttm_revenue"]),
            equity_parent_end=float(metrics["book_equity"]),
            period_key=str((peer_payload.get("financial_periods") or {}).get("ttm") or ""),
            period_basis="TTM",
        )
        result = build_valuation(
            inputs,
            AssumptionRegistry(),
            target_multiples=peer_payload.get("target_multiples") or None,
        )
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}

    payload = result.to_dict()
    return {
        "available": True,
        "scenarios": payload.get("scenarios") or [],
        "sensitivity": payload.get("sensitivity") or [],
        "dispersion": payload.get("dispersion") or {},
        "assumptions": payload.get("assumptions") or [],
        "warnings": payload.get("warnings") or [],
        "blocked_reason": payload.get("blocked_reason"),
    }


# --------------------------------------------------------------------------- #
# ⑧ 投资备忘录（CARD-10）—— DEMO_FLOW 步骤 12，最终交付物
# --------------------------------------------------------------------------- #
def memo_view(key: str = DEFAULT_FILING_KEY) -> Dict[str, Any]:
    """十一节备忘录 + 句级 fact/inference/opinion 标注 + 证据附录。

    用的是 ``template_narrator``（确定性选取既有 claim），**零 LLM**：同样的输入
    每次得到同样的备忘录，回放才对得上。缺输入的段落如实记 ``data_unavailable``，
    不补句子 —— 演示语料没有估值输入，所以「估值」「催化剂」两节现在就是空的。
    """
    from .memo import build_memo

    try:
        state = _filing(key)
        memo = build_memo(
            state.analysis,
            graph=state.graph,
            document_id=state.document_id,
            symbol=str(getattr(state.document, "company", "") or state.case.key),
            as_of=str(getattr(state.analysis, "as_of", "") or ""),
        )
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    payload = memo.to_dict()
    payload["case"] = _case_brief(state)
    sections = payload.get("sections") or []
    payload["coverage"] = {
        "sections": len(sections),
        "writable": sum(1 for item in sections if item.get("data_status") == "ok"),
        "data_unavailable": [
            item.get("section_id") for item in sections if item.get("data_status") != "ok"
        ],
        # 为什么空着，也要写清楚：合成公司没有股票代码，挂不上行情快照，
        # 硬接一份真实公司的估值就是把两家公司混在一起。
        "notes": [
            "估值为空：演示语料是合成公司（文档不带股票代码），无法关联行情快照；"
            "把某只真实 A 股的估值挂到它身上属于跨主体混用，系统不这样做。",
            "催化剂为空：语料没有事件/公告材料，无法给出可回溯的催化剂清单。",
        ],
    }
    return _envelope(payload, "memo_status")


# --------------------------------------------------------------------------- #
# ⑨ 来源冲突（CARD-13）—— DEMO_FLOW 步骤 5，并列展示与"不静默覆盖"
# --------------------------------------------------------------------------- #
#: CARD-13 的失败注入场景编号：旧财报 + 更正公告（真实夹具对）。
CONFLICT_SCENARIO_ID = 5


def conflict_view() -> Dict[str, Any]:
    """并列展示一次真实裁决：同一口径上两个来源各说各话，谁被选中、旧值去了哪。

    **为什么用场景 5 而不是演示 filing。** 演示语料的单一文档内部没有跨来源冲突，
    硬造一对就是编数据。场景 5 用的是仓库里已提交的真实夹具对
    （`annual_05_reclassification.pdf` + `announcement_04_correction.pdf`）：
    2024 年营业收入 900,000 → 1,000,000 元，走的是 CARD-13 的
    `rule.regulatory_correction_supersedes_prior`。它只往临时目录写注册表，
    重复渲染不会改动仓库。

    返回值在信封里补齐并列展示要用的两侧字段与"没有静默覆盖"的判据；**判据本身
    由记录算出来**（选定来源 ≠ 被替代来源、且被替代来源留痕），不是页面自己说的。
    """
    payload = run_injection(CONFLICT_SCENARIO_ID)
    if payload.get("status") != STATUS_OK:
        return payload

    from .conflict import STATUS_RESOLVED

    evidence = payload.get("evidence") or {}
    record = evidence.get("conflict") or {}
    if not record:
        return _unavailable("场景 5 没有产出可展示的冲突记录（更正对可能未解析出来）。")

    payload["conflict"] = record
    payload["summary"] = evidence.get("summary") or {}
    payload["pair"] = evidence.get("pair") or {}
    payload["rule_id"] = evidence.get("rule_id") or record.get("reason")
    payload["rule_expected"] = evidence.get("rule_expected")
    selected, superseded = record.get("selected_source"), record.get("superseded_source")
    payload["sides"] = [
        {
            "side": "A",
            "source": record.get("source_a"),
            "source_class": record.get("source_class_a"),
            "candidate": record.get("candidate_a"),
            "value": record.get("value_a"),
            "selected": bool(selected) and selected == record.get("source_a"),
        },
        {
            "side": "B",
            "source": record.get("source_b"),
            "source_class": record.get("source_class_b"),
            "candidate": record.get("candidate_b"),
            "value": record.get("value_b"),
            "selected": bool(selected) and selected == record.get("source_b"),
        },
    ]
    payload["no_silent_override"] = bool(
        record.get("status") == STATUS_RESOLVED
        and selected
        and superseded
        and selected != superseded
    )
    return payload


# --------------------------------------------------------------------------- #
# ⑩ 财务规范化（CARD-02）—— DEMO_FLOW 步骤 2，原始披露 → 规范值
# --------------------------------------------------------------------------- #
def normalization_view(key: str = DEFAULT_FILING_KEY) -> Dict[str, Any]:
    """原始披露值 → 规范值（单位/期间/口径/版本），以及那张**投影表**。

    卡 §12 要求"原始披露值 → 规范化值"可逆可查，这一页就是那张对账表：
    每行都带 ``raw_value`` / ``source_unit`` / ``page`` 与规范化后的
    ``value``（一律换算到**元**）/ ``period_key`` / ``scope`` / ``version``。

    **投影表是全仓最容易出错的地方，所以单独露出来。** 语句模型里的
    ``net_profit`` 是**归母**，而规范化词表里的 ``net_profit`` 是**含少数股东**；
    两者靠 ``MetricSpec.value_key`` 单向映射，这里把 6 条名字不相同/容易混淆的
    映射逐条列出，避免"名字一样就当成一个口径"。
    """
    from .normalization.metrics import STANDARD_METRICS

    try:
        state = _filing(key)
        normalization = state.normalization
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"{type(exc).__name__}: {exc}")

    facts = list(normalization.facts)
    if not facts:
        return _unavailable("这份语料没有可规范化的披露值。")

    rows = [
        {
            "metric": fact.metric,
            "raw_value": fact.raw_value,
            "source_unit": fact.source_unit,
            "value": fact.value,
            "period_key": fact.period_key,
            "scope": fact.scope.value if getattr(fact.scope, "value", None) else fact.scope,
            "version": fact.version.value if getattr(fact.version, "value", None) else fact.version,
            "page": fact.page,
            "known": fact.metric_known,
            "warnings": list(fact.warnings),
        }
        for fact in facts
    ]
    statements = [
        {
            "statement_type": item.statement_type,
            "fiscal_period": item.fiscal_period,
            "period_basis": item.period_basis,
            "available_at": item.available_at,
            "values": {k: v for k, v in (item.values or {}).items() if v is not None},
        }
        for item in normalization.statements[:12]
    ]
    projection = [
        {
            "canonical": spec.key,
            "statement_key": spec.value_key,
            "semantics": spec.semantics.value,
        }
        for spec in STANDARD_METRICS
        if str(spec.value_key or spec.key) != spec.key
    ]
    payload = {
        "document_id": state.document_id,
        "case": _case_brief(state),
        "fact_count": len(facts),
        "statement_count": len(normalization.statements),
        "facts": rows,
        "statements": statements,
        "projection": projection,
        "warnings": list(normalization.warnings),
        "scope_signal_count": len(getattr(state.analysis, "scope_signals", []) or []),
    }
    return _envelope(payload, "normalization_status")


# --------------------------------------------------------------------------- #
# 跳转（复用 CARD-01 的定位链路，页面不自己算坐标）
# --------------------------------------------------------------------------- #
def jump(
    target: str, evidence_id: str, *, index: Optional[Mapping[str, Any]] = None
) -> Dict[str, Any]:
    """反查一条证据的页码与坐标。``target`` 是 ``document_id`` 或演示案例 key。

    两条定位来源，优先级明确，**不混用**：

    1. ``index``（各引擎自带的 evidence index）—— 它知道证据属于哪份文档、在哪一页，
       而且覆盖**规范化**事实（``nf_…`` 这类 id 不在 CARD-01 的原始 fact 表里，
       只查注册表会查不到）；
    2. ``DocumentRegistry.locate_fact`` —— 它额外给出 bbox 与逐字 ``raw_text``，
       但只认**原始** fact id。

    所以先问 index 要"在哪一页"，再用注册表补"框在哪" —— 补不到就只给页码，
    绝不编一个 bbox。定位不到就报错原因，一个跳错地方的链接比没有链接更糟。
    """
    info = (index or {}).get(evidence_id) or {}
    document_id = str(info.get("document_id") or "") or target
    registry = _DOC_REGISTRIES.get(document_id)
    if registry is None:
        try:
            state = _filing(target)
        except Exception:  # noqa: BLE001
            state = None
        if state is not None:
            registry, document_id = state.registry, state.document_id

    located = None
    if registry is not None:
        try:
            located = registry.locate_fact(document_id, evidence_id)
        except Exception:  # noqa: BLE001 - 查不到就是查不到，不是错误
            located = None

    page = (located or {}).get("page") or info.get("page")
    if page is None:
        return _unavailable(
            f"证据 {evidence_id} 没有可定位的页码"
            + ("（未提供 evidence index）" if not info else "")
        )

    path = _DOC_PATHS.get(document_id)
    bbox = (located or {}).get("bbox") or info.get("bbox")
    payload: Dict[str, Any] = {
        "status": STATUS_OK,
        "evidence_id": evidence_id,
        "document_id": document_id,
        "filename": path.name if path else None,
        "page": int(page),
        "bbox": bbox,
        "raw_text": (located or {}).get("raw_text") or info.get("raw_text"),
        "locator": (located or {}).get("locator") or info.get("locator") or info.get("table") or "",
        # 只给页码、给不出 bbox 时明说，UI 据此不画高亮框 —— 框错位置比不画更糟。
        "highlight": bool(bbox),
    }
    return payload


def render_page(
    target: str, page: int, highlights: Sequence[Sequence[float]] = ()
) -> Tuple[Optional[bytes], str]:
    """渲染某页并高亮 bbox。``target`` 可以是演示案例 key 或 ``document_id``。

    返回 ``(PNG bytes, 失败原因)``，不抛。复用 CARD-01 的渲染器
    （``document_service.render_pdf_page``），绝不在 Demo 层另写一份 ——
    高亮框偏一格就是把错归到别的数字上。
    """
    from .document_service import render_pdf_page

    path = _DOC_PATHS.get(target)
    if path is None:
        try:
            path = DOCUMENTS_DIR / _case_of(target).filename
        except DemoServiceError:
            return None, f"未知的渲染目标：{target}"
    if not path.exists():
        return None, f"语料文件不存在：{path.name}"
    try:
        return render_pdf_page(path, page, highlights=highlights), ""
    except Exception as exc:  # noqa: BLE001 - 渲染失败只影响预览
        return None, f"{type(exc).__name__}: {exc}"


def catalog() -> Dict[str, Any]:
    """侧栏与首页用的总目录。"""
    return {
        "status": STATUS_OK,
        "filings": filing_cases(),
        "drafts": draft_cases(),
        "default_filing": DEFAULT_FILING_KEY,
        "default_acme": DEFAULT_ACME_KEY,
        "run_store": str(RUN_STORE_DIR),
        "pack_dir": str(PACK_DIR),
    }


__all__ = [
    "DEFAULT_ACME_KEY",
    "DEFAULT_FILING_KEY",
    "DEMO_ANNUAL_PATH",
    "DEMO_ANNUAL_PAGES",
    "DEMO_DRAFT_AS_OF",
    "DEMO_DRAFT_ID",
    "DEMO_DRAFT_PATH",
    "DEMO_PLANTED",
    "DOCUMENTS_DIR",
    "DRAFTS_DIR",
    "DemoCase",
    "DemoServiceError",
    "FILING_CASES",
    "PACK_DIR",
    "RUN_STORE_DIR",
    "STATUS_OK",
    "STATUS_UNAVAILABLE",
    "acme_view",
    "adversarial_view",
    "align_planted",
    "catalog",
    "corrections",
    "default_draft_key",
    "demo_case_built",
    "demo_draft_spec",
    "demo_material_ready",
    "draft_cases",
    "draft_spec_for",
    "draft_specs",
    "export_pack_view",
    "filing_cases",
    "fragility_view",
    "graph_view",
    "injections_catalog",
    "jump",
    "passport_view",
    "prewarm",
    "prewarm_async",
    "prewarm_state",
    "prompt_registry_view",
    "record_demo_run",
    "render_page",
    "replay_view",
    "reset",
    "run_injection",
    "runs_catalog",
    "temporal_view",
    "verify_view",
]

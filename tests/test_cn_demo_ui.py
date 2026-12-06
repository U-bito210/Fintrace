"""CARD-15 §15 — Demo UI 的离线回归。

三组断言，对应卡的三个硬项：

* **挂载面**：9 个 Demo 页面被挂到既有工作台上，且 14 个既有页面一个不少。
  卡 §6 要求"在现有入口追加挂载，不修改既有页面函数"；悄悄少掉几个页面
  比报错更糟，所以这里按标签逐一钉死，而不是只数个数。
* **服务层契约**：``src.cn.demo_service`` 的公开函数**永不抛**，缺输入返回
  ``unavailable`` 信封。卡 §9「页面崩溃不影响后端任务」与 §15「浏览器控制台零
  报错」都在这一条上 —— "语料里没有这份东西"是正常起点状态，不是 traceback。
* **渲染**：每个 Demo 页面在 streamlit 的 ``AppTest`` 下渲染无异常。

另有一条容易漏掉的锁：信封的 ``status`` **不得吞掉引擎自己的 ``status``**。
CARD-22/24/25 的载荷里也有一个叫 ``status`` 的字段（含义是结论状态，不是调用
成败），早期实现直接覆盖，于是"引擎说自己没法判定"被静默改写成"一切正常"。

全部离线：只跑确定性引擎，无模型、无网络、无 ``data/`` 快照依赖。既有 14 个页面
的逐页渲染由 ``scripts/smoke_workbench.py`` 覆盖，这里只验证"它们还在导航里"
（避免每次跑测试都额外起十几次 Streamlit 运行时）。

H 组是唯一的例外，且是**显式例外**：真实材料（``data/demo``）不进仓库，所以
"清单里的用例都能跑"「默认用例能跑」这些判据在本地/离线都成立，而真的跑一遍
真实年报（分钟级）标了 ``integration`` —— 默认套件不跑，材料在的机器上必须能跑。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.cn import demo_service as service  # noqa: E402
from workbench.demo import mount_demo_pages, page_labels  # noqa: E402
from workbench.demo import _shared  # noqa: E402
from workbench.demo import graph as graph_page  # noqa: E402

WORKBENCH = ROOT / "workbench.py"

#: CARD-15 §6 —— 挂载前就存在的页面。挂载不得动它们。
LEGACY_PAGES = (
    "案例演示", "AI Agent 研究", "研究总览", "市场与行情", "财务表现", "财务分析",
    "同行估值", "证据与校验", "文档智能", "Agent 执行轨迹", "研究报告", "研究任务",
    "评测与消融", "每日复盘",
)

#: CARD-15 §5（已按 DEMO_FLOW.md v3.2 校正）—— 顺序即导航顺序。
DEMO_LABELS = (
    "竞赛主线", "财务规范化", "研报纠错", "ACME 约束", "来源冲突", "结论护照", "相对估值",
    "主张-证据图谱", "逻辑脆弱性", "投资备忘录", "时间重验证", "审计回放", "对抗注入",
)

#: 页面 → 支撑卡片。三个创新展示步骤（4b/7b/10b）必须各自有页面 ——
#: 这正是旧版 §5 页面清单缺掉、而 DEMO_FLOW v3.2 要求的部分。
DEMO_CARDS = {
    "竞赛主线": "05/12",
    "财务规范化": "02",
    "研报纠错": "05",
    "ACME 约束": "22",
    "来源冲突": "13",
    "结论护照": "23",
    "相对估值": "08",
    "主张-证据图谱": "09",
    "逻辑脆弱性": "24",
    "投资备忘录": "10",
    "时间重验证": "25",
    "审计回放": "12",
    "对抗注入": "26",
}

STATUSES = {service.STATUS_OK, service.STATUS_UNAVAILABLE}


@pytest.fixture(autouse=True)
def _clean_service_cache():
    """每个用例前后都丢弃缓存，避免注册表句柄跨用例泄漏。"""
    service.reset()
    yield
    service.reset()


# --------------------------------------------------------------------------- #
# H. 真实材料草稿（DEMO_FLOW §1/§2）—— 清单里的用例必须真的能跑
# --------------------------------------------------------------------------- #
def test_every_listed_draft_case_resolves_to_a_spec():
    """列出来的草稿必须都有可跑的规格，规格指向的文件也必须真的在。

    这里钉的是一个真发生过的缺陷：真实材料案例只加进了清单，引擎侧没有对应规格，
    于是纠错页的默认选项静默变成 ``unavailable`` —— 页面不报错、只是没内容。
    这种「不崩但没内容」比崩溃难发现得多，所以它必须是一条会失败的测试。
    """
    for case in service.draft_cases():
        spec = service.draft_spec_for(case["key"])
        assert spec is not None, f"{case['key']} 列在清单里但没有可跑的规格"
        assert case.get("runnable", True), f"{case['key']} 自己标了不可跑却还在清单里"
        if case.get("source") == "data/demo":
            assert service.DEMO_DRAFT_PATH.exists() and service.DEMO_ANNUAL_PATH.exists()
        else:
            assert (service.DRAFTS_DIR / case["filename"]).exists(), case["filename"]


def test_default_draft_is_listed_and_runnable():
    """默认草稿必须是清单里的一员，且能跑 —— 页面默认值与自检值同源。"""
    default = service.default_draft_key()
    keys = [case["key"] for case in service.draft_cases()]
    assert default in keys, f"默认草稿 {default} 不在清单里"
    assert service.draft_spec_for(default) is not None
    assert service.corrections("__no_such_draft__")["status"] == service.STATUS_UNAVAILABLE


def test_real_material_case_is_omitted_when_files_are_missing(tmp_path, monkeypatch):
    """真实材料缺任一份就整案不下发，默认值退回合成件 —— 不假装有。"""
    monkeypatch.setattr(service, "DEMO_ANNUAL_PATH", tmp_path / "annual_report.pdf")
    monkeypatch.setattr(service, "DEMO_DRAFT_PATH", tmp_path / "report_draft.md")
    assert service.demo_material_ready() is False
    assert service.demo_draft_spec() is None
    keys = [case["key"] for case in service.draft_cases()]
    assert service.DEMO_DRAFT_ID not in keys
    assert service.default_draft_key() != service.DEMO_DRAFT_ID
    # 退回合成件之后，清单里每一个用例仍然可跑。
    for key in keys:
        assert service.draft_spec_for(key) is not None, key


def test_align_planted_matches_by_value_not_only_type():
    """同一 check_type 命中多条时，只按类型对齐会把命中数摊到每一处植入上。"""
    findings = [
        {"check_type": "numeric_error", "original": "352,012,554千元", "evidence_ids": ["ev_1"]},
        {"check_type": "numeric_error", "original": "31,000,000亿元", "evidence_ids": []},
        {"check_type": "missing_citation", "original": "11.58元", "evidence_ids": []},
    ]
    planted = [
        {"check_type": "numeric_error", "match_value": "352,012,554", "note": "E1"},
        {"check_type": "numeric_error", "match_value": "999,999", "note": "对不上的那处"},
    ]
    aligned = service.align_planted(planted, findings)
    assert [row["检出"] for row in aligned["rows"]] == [1, 0]
    assert aligned["rows"][0]["命中证据"] == "ev_1"
    assert aligned["rows"][1]["状态"] == "**漏检**"
    # 清单之外的检出不是噪音：必须原样出现在 unmatched 里，由人去判定真伪。
    assert [item["original"] for item in aligned["unmatched"]] == ["31,000,000亿元", "11.58元"]


def test_align_planted_falls_back_to_type_only_for_synthetic_specs():
    """合成规格没有 ``match_value``，对齐必须退化为按类型 —— 行为不得被改动。"""
    planted = [{"check_type": "unit_error", "note": "合成件"}]
    findings = [
        {"check_type": "unit_error", "original": "700,000万元"},
        {"check_type": "unit_error", "original": "另一个单位错误"},
    ]
    aligned = service.align_planted(planted, findings)
    assert aligned["rows"][0]["检出"] == 2
    assert aligned["rows"][0]["对齐口径"] == "仅按类型"
    assert aligned["unmatched"] == []


@pytest.mark.integration
@pytest.mark.skipif(
    not service.demo_material_ready(), reason="真实材料不在本机（data/ 不进仓库）"
)
def test_real_material_draft_end_to_end():
    """真实年报 + 含错草稿跑完整 CARD-05 链路，并把当前检出状态钉死。

    这条要解析 229 页年报（分钟级），所以标 ``integration``：默认套件不跑它，
    但**材料在的机器上必须能跑**，且数字变了就得重新核对 —— 不允许悄悄多检出
    两条，也不允许悄悄漏掉一条。
    """
    view = service.corrections()
    assert view["status"] == service.STATUS_OK, view.get("reason")
    assert view["doc_id"] == service.DEMO_DRAFT_ID
    assert view["source"] == "data/demo"
    assert view["reference_documents"] == ["annual_report.pdf"]
    assert view["as_of"] == service.DEMO_DRAFT_AS_OF
    assert view["build_seconds"] > 0
    assert view["draft_document_id"]

    rows = list(view["aligned"]["rows"])
    assert len(rows) == len(service.DEMO_PLANTED) == 8
    detected = [row for row in rows if row["检出"]]
    # 现状（2026-09-26 §7.1 行业错配分支落地后的彩排复核）：**8 处注入全部检出**。
    # E4 曾是唯一漏检 —— 它属 CARD-05 §7.1 明文要求检「行业错配」、而 checker 未实现
    # 的分支；该分支现已实现（声明来源行业 + 草稿唯一目标代码 + 冻结申万映射三者齐备
    # 且行业不同才判），所以这里从 7 项变成 8 项。下面的顺序就是 `DEMO_PLANTED` 的顺序
    # （E1–E8），不是按检出先后排的；顺序变了就说明引擎或草稿变了 —— 必须先用
    # `scripts/rehearse_demo.py --step 6+7` 重新核对，再来改这里。
    assert [row["植入类型"] for row in detected] == [
        "numeric_error", "numeric_error", "calculation_error", "valuation_multiple_error",
        "wrong_page", "period_error", "unsupported_causal_claim", "scope_error",
    ]
    # 漏检必须**恰好为空**。这条断言是那个分支的守门人：一旦它回落（E4 重新漏检），
    # 要么是行业映射被改坏了，要么是「零猜测」的条件被放宽了 —— 两种都要先查原因，
    # 不许把这里改回 7 项了事。
    assert [row["植入类型"] for row in rows if not row["检出"]] == []
    # 清单之外的检出必须有出口，不能被吞掉（本材料当前 8 条，全是 missing_citation）。
    assert len(view["aligned"]["unmatched"]) >= 1
    # E4 的依据是冻结行业映射 + 草稿自身措辞，不含事实库披露，所以它按设计**没有**
    # 证据 ID，只能靠 claim_page 指回草稿。这里显式钉住，免得日后被"补"一个假 ID。
    e4 = [
        item for item in view["findings"]
        if item.get("check_type") == "valuation_multiple_error"
    ]
    assert len(e4) == 1
    assert e4[0]["evidence_ids"] == []
    assert e4[0]["claim_page"] is not None
    # 每条检出都要能指回证据或草稿页，否则「可回跳」不成立。
    for item in view["findings"]:
        assert item.get("evidence_ids") or item.get("claim_page") is not None
    # 第二次调用走缓存，不重复解析。
    again = service.corrections()
    assert again["build_seconds"] == view["build_seconds"]


# --------------------------------------------------------------------------- #
# A. 挂载面
# --------------------------------------------------------------------------- #
def test_workbench_stays_a_script_with_a_demo_package_beside_it():
    """``workbench.py`` 是 ``streamlit run`` 的脚本，旁边的 ``workbench/`` 只放新页面。

    两者同名不冲突的前提是**没人 import workbench 这个模块**（脚本按路径执行）。
    所以这里锁的是"文件仍在 + 包只含 Demo 页面"，不是"包不遮蔽文件"。
    """
    assert WORKBENCH.is_file()
    demo_pkg = ROOT / "workbench" / "demo"
    assert (demo_pkg / "__init__.py").is_file()
    submodules = {path.stem for path in demo_pkg.glob("*.py")}
    assert {"competition", "corrections", "acme", "passport", "graph", "fragility", "temporal",
            "replay", "adversarial"} <= submodules


def test_demo_pages_are_mounted_in_script_order():
    pages = mount_demo_pages()
    assert [page.label for page in pages] == list(DEMO_LABELS)
    assert all(callable(page.render) for page in pages)


def test_every_demo_page_declares_its_card_and_script_step():
    pages = {page.label: page for page in mount_demo_pages()}
    assert {label: page.card for label, page in pages.items()} == DEMO_CARDS
    for page in pages.values():
        assert page.step.strip(), f"{page.label} 没有标注剧本步骤"


def test_innovation_steps_have_their_own_pages():
    """DEMO_FLOW v3.2 声明的三个创新展示步骤（4b/7b/10b）必须各有页面。"""
    steps = {page.label: page.step for page in mount_demo_pages()}
    assert "4b" in steps["ACME 约束"]
    assert "7b" in steps["结论护照"]
    assert "10b" in steps["逻辑脆弱性"]


def test_page_labels_matches_mount_and_is_repeatable():
    first = page_labels()
    second = page_labels()
    assert first == second == list(DEMO_LABELS)


def test_demo_labels_do_not_collide_with_legacy_labels():
    """标签重复会让侧栏 radio 直接炸掉 —— 挂载时必须无重名。"""
    combined = list(LEGACY_PAGES) + list(DEMO_LABELS)
    assert len(combined) == len(set(combined))


# --------------------------------------------------------------------------- #
# B. 服务层契约
# --------------------------------------------------------------------------- #
def test_catalog_lists_filings_and_drafts():
    catalog = service.catalog()
    assert catalog["status"] == service.STATUS_OK
    keys = [item["key"] for item in catalog["filings"]]
    assert service.DEFAULT_FILING_KEY in keys
    assert service.DEFAULT_ACME_KEY in keys
    assert catalog["drafts"], "草稿语料清单不该为空"


def test_missing_corpus_returns_unavailable_instead_of_raising():
    """未知案例 / 未知草稿一律返回 ``unavailable`` 信封，绝不抛。"""
    cases = (
        ("corrections", lambda: service.corrections("__no_such_draft__")),
        ("graph_view", lambda: service.graph_view("__no_such_case__")),
        ("acme_view", lambda: service.acme_view("__no_such_case__")),
        ("passport_view", lambda: service.passport_view("__no_such_case__")),
        ("verify_view", lambda: service.verify_view("__no_such_case__")),
        ("fragility_view", lambda: service.fragility_view("__no_such_case__")),
        ("temporal_view", lambda: service.temporal_view("__no_such_case__")),
    )
    for name, call in cases:
        payload = call()  # 不得抛出
        assert payload["status"] == service.STATUS_UNAVAILABLE, name
        assert payload.get("reason"), f"{name} 报缺必须给出原因"


def test_unknown_injection_and_jump_targets_are_reported_not_raised():
    assert service.run_injection(9999)["status"] == service.STATUS_UNAVAILABLE
    assert service.jump("__no_such_case__", "ev_x")["status"] == service.STATUS_UNAVAILABLE
    image, reason = service.render_page("__no_such_case__", 1)
    assert image is None and reason, "渲染失败要给原因，不是空字符串"


@pytest.mark.parametrize(
    "call",
    [
        lambda: service.catalog(),
        lambda: service.normalization_view(),
        lambda: service.corrections(),
        lambda: service.graph_view(),
        lambda: service.acme_view(),
        lambda: service.conflict_view(),
        lambda: service.passport_view(),
        lambda: service.verify_view(),
        lambda: service.valuation_view(),
        lambda: service.memo_view(),
        lambda: service.fragility_view(),
        lambda: service.temporal_view(),
        lambda: service.adversarial_view(),
        lambda: service.injections_catalog(),
        lambda: service.runs_catalog(),
    ],
)
def test_public_views_always_return_a_status_envelope(call):
    payload = call()
    assert isinstance(payload, dict)
    assert payload["status"] in STATUSES


def test_envelope_keeps_the_engine_status_separate_from_the_call_status():
    """信封 ``status`` 与引擎 ``status`` 必须共存。

    CARD-25 在默认案例上就返回 ``partial``（有一支证据没能重算）。如果信封把
    它覆盖成 ``ok``，"没算全"就变成了"算完了" —— 所以这里同时断言两者存在且
    不相同。
    """
    temporal = service.temporal_view()
    assert temporal["status"] == service.STATUS_OK
    assert "revalidation_status" in temporal
    assert temporal["revalidation_status"] != service.STATUS_OK

    fragility = service.fragility_view()
    assert fragility["status"] == service.STATUS_OK
    assert fragility.get("fragility_status")
    # 语料解析出的 claim 全是 fact，没有 inference —— 必须如实报 declared。
    assert fragility["thesis_source"] == "declared"


def test_temporal_requires_a_same_metric_cross_period_pair():
    """挑不出"同口径上新的顶掉旧的"，就如实报缺，而不是硬凑一对假血缘。"""
    ok = service.temporal_view("equity")
    assert ok["status"] == service.STATUS_OK
    assert ok["old_id"] and ok["new_id"] and ok["old_id"] != ok["new_id"]

    missing = service.temporal_view("profit_continued")
    assert missing["status"] == service.STATUS_UNAVAILABLE
    assert "替代" in missing["reason"]


def test_adversarial_keeps_no_sample_rows_as_na_string():
    """空分母的召回是字符串 ``"N/A"`` —— 不是 ``None``，也不折叠成 ``0.0``。

    折叠成 0.0 就分不清"这类错误查不出来"和"语料里根本没有这类错误"；删掉整行
    则等于假装这类错误不存在。
    """
    payload = service.adversarial_view()
    assert payload["status"] == service.STATUS_OK
    per_type = payload["per_error_type"]
    assert per_type, "逐错误类型读数不该为空"

    for name, row in per_type.items():
        recall, n = row.get("recall"), row.get("n")
        if n:
            assert isinstance(recall, float) and 0.0 <= recall <= 1.0, name
        else:
            assert recall == "N/A", f"{name} 空分母应为 'N/A'，实为 {recall!r}"

    # 现有语料上确实有两类没有合格声明 —— 钉住它们，防止"悄悄删行"。
    assert per_type["ytd_vs_single"]["recall"] == "N/A"
    assert per_type["valuation"]["recall"] == "N/A"


def test_adversarial_exposes_excluded_corpus_and_attribution():
    payload = service.adversarial_view()
    assert payload["excluded_claims"] >= 0
    assert payload["skipped_count"] >= 0
    attribution = payload["extractor_vs_checker"]
    assert "extractor_failures" in attribution and "checker_failures" in attribution


def test_injections_catalog_is_renderable():
    catalog = service.injections_catalog()
    assert catalog["status"] == service.STATUS_OK
    items = catalog["items"]
    assert len(items) >= 7, "CARD-12 的七场景必须都在册"
    for item in items:
        assert item["scenario_id"] and item["title"]
        assert item["injection"] and item["expected_behavior"]


def test_recorded_run_can_be_replayed_and_packed(tmp_path, monkeypatch):
    """录制 → 回放 → 导出，整条 CARD-12 链在临时目录里跑通（不碰 output/）。"""
    monkeypatch.setattr(service, "RUN_STORE_DIR", tmp_path / "runs")
    monkeypatch.setattr(service, "PACK_DIR", tmp_path / "packs")

    assert service.runs_catalog()["status"] == service.STATUS_OK

    recorded = service.record_demo_run()
    assert recorded["status"] == service.STATUS_OK, recorded.get("reason")
    run_id = recorded["run_id"]

    replay = service.replay_view(run_id)
    assert replay["status"] == service.STATUS_OK
    assert replay["run_id"] == run_id
    assert replay["available_runs"] == [run_id]
    # 未记录到的阶段要露出来，不能省略。
    assert "not_recorded_steps" in replay

    pack = service.export_pack_view(run_id)
    assert pack["status"] == service.STATUS_OK, pack.get("reason")
    assert pack["run_id"] == run_id
    assert pack["zip_bytes"], "导出必须产出 zip 字节"


def test_replay_reports_missing_runs_instead_of_failing(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "RUN_STORE_DIR", tmp_path / "empty_runs")
    payload = service.replay_view()
    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert payload["reason"]


def test_unknown_run_id_is_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "RUN_STORE_DIR", tmp_path / "runs")
    monkeypatch.setattr(service, "PACK_DIR", tmp_path / "packs")
    service.record_demo_run()
    assert service.replay_view("__no_such_run__")["status"] == service.STATUS_UNAVAILABLE


# --------------------------------------------------------------------------- #
# C.3 CARD-14 · Prompt 注册表（审计回放页的 ③）
# --------------------------------------------------------------------------- #
def test_prompt_registry_view_is_read_only_and_in_sync_with_the_lock():
    payload = service.prompt_registry_view()
    assert payload["status"] == service.STATUS_OK, payload.get("unavailable_reason")
    assert payload["count"] == len(payload["prompts"]) > 0
    assert payload["lock_in_sync"] is True, payload["lock"]
    for row in payload["prompts"]:
        assert len(row["prompt_hash"]) == 64
        assert row["version"] >= 1 and row["source_file"]
    # 只读：再读一次给出同一张表（不写文件、不改内容）。
    assert service.prompt_registry_view()["prompts"] == payload["prompts"]


def test_prompt_registry_view_names_every_pipeline_bundle():
    payload = service.prompt_registry_view()
    assert {bundle["run_kind"] for bundle in payload["bundles"]} == {
        "research", "ablation", "report_checker", "memo", "daily_review",
    }
    for bundle in payload["bundles"]:
        assert bundle["keys"] and len(bundle["prompt_hash"]) == 64


def test_prompt_registry_view_never_invents_a_recorded_manifest(tmp_path, monkeypatch):
    """空的 run 目录 → 那一列如实为空；录一条之后它出现，并写明为什么是 null。"""
    monkeypatch.setattr(service, "RUN_STORE_DIR", tmp_path / "runs")
    monkeypatch.setattr(service, "PACK_DIR", tmp_path / "packs")
    assert service.prompt_registry_view()["recorded_runs"] == []

    service.record_demo_run()
    rows = service.prompt_registry_view()["recorded_runs"]
    assert len(rows) == 1
    # 这个 run 只做解析/归一化/计算/校验，没有发送任何提示词 —— 空值是真实陈述。
    assert rows[0]["prompt_hash"] is None
    assert "未调用 LLM prompt" in rows[0]["prompt_hash_note"]


def test_prompt_registry_view_degrades_to_an_envelope_instead_of_raising(monkeypatch):
    """§9 服务层契约：注册表读不出来也只返回 unavailable 信封。"""
    from src.agents import prompts as prompts_module

    def boom(**kwargs):
        raise RuntimeError("templates unreadable")

    monkeypatch.setattr(prompts_module, "registry_table", boom)
    payload = service.prompt_registry_view()
    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert payload["reason"]


def test_reset_drops_cached_filings():
    service.graph_view("equity")
    assert service._FILINGS, "前置条件：应已建立缓存"
    service.reset()
    assert not service._FILINGS and not service._DRAFT_STATES
    # reset 之后仍可重建 —— 缓存不是一次性状态。
    assert service.graph_view("equity")["status"] == service.STATUS_OK


def test_located_evidence_can_be_jumped_to_and_rendered():
    """剧本 §0 第 3 条：重要数字都能点回原始 PDF 页，且页面可高亮渲染。"""
    graph = service.graph_view("equity")
    located = [
        node for node in graph["nodes"]
        if node["type"] == "evidence" and node.get("jumpable")
    ]
    assert located, "股本/权益年报上应至少有可定位证据"

    node = located[0]
    # 跳转所需的位置信息由页面用同一份图节点构造（这里直接调页面那个助手，
    # 而不是在测试里重写一遍 —— 重写会让两边悄悄漂移）。
    index = graph_page._evidence_index(graph["nodes"])
    target = service.jump(node["document_id"], node["id"], index=index)
    assert target["status"] == service.STATUS_OK, target.get("reason")
    assert target["page"] >= 1

    image, reason = service.render_page(target["document_id"], target["page"])
    assert image, f"页面渲染失败：{reason}"
    assert image[:4] == b"\x89PNG"


# --------------------------------------------------------------------------- #
# C. 呈现语气（§7「不美化系统的不确定性」）
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("violated", "error"),
        ("blocked", "error"),
        ("partial", "warning"),
        ("stale", "warning"),
        ("ok", "success"),
        ("verified", "success"),
        ("skipped", "info"),
        ("not_recorded", "info"),
        ("N/A", "info"),
        ("", "info"),
        (None, "info"),
    ],
)
def test_tone_maps_states_without_flattering_them(status, expected):
    assert _shared.tone(status) == expected


def test_unavailable_helper_lets_ok_payloads_through():
    """``unavailable`` 助手只接管 ``unavailable`` 信封，``ok`` 载荷原样放行。"""
    assert _shared.unavailable({"status": service.STATUS_OK}) is False


# --------------------------------------------------------------------------- #
# D. 渲染（AppTest）—— 页面抛异常 = 硬失败
# --------------------------------------------------------------------------- #
@pytest.fixture(scope="module")
def workbench_boot():
    """启动一次工作台；页面清单从这里读（唯一来源），不手抄第二份。"""
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(WORKBENCH), default_timeout=120)
    at.run()
    assert not at.exception, f"工作台启动即报错：{at.exception}"
    return at


@pytest.fixture(scope="module")
def workbench_radio_options(workbench_boot):
    for radio in workbench_boot.radio:
        if radio.key == "workbench_page":
            return [str(item) for item in radio.options]
    pytest.fail("侧栏的页面 radio 不存在")
    return []


def test_existing_pages_survive_the_mount(workbench_radio_options):
    options = workbench_radio_options
    assert len(options) == len(LEGACY_PAGES) + len(DEMO_LABELS)
    for label in LEGACY_PAGES + DEMO_LABELS:
        assert label in options, f"{label} 从导航里消失了"


def test_demo_mount_failure_is_not_swallowed(workbench_boot):
    """导入 Demo 页面失败会被降级成侧栏告警 —— 那是**缺陷**，不是可选状态。

    ``workbench.py`` 的 try/except 是为了不让整个工作台打不开；但挂载一旦失败，
    ``NAVIGATION`` 就会少掉这些标签，且侧栏会亮出告警。这里把那条告警也钉住，
    免得"降级"悄悄变成常态。
    """
    warnings = [element.value for element in workbench_boot.warning]
    swallowed = [text for text in warnings if "Demo 页面未能挂载" in str(text)]
    assert not swallowed, f"Demo 页面挂载失败被降级成告警：{swallowed}"


@pytest.mark.parametrize("label", DEMO_LABELS)
def test_demo_page_renders_without_exception(label):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(WORKBENCH), default_timeout=120)
    at.session_state["workbench_page"] = label
    # 纠错页的默认草稿是 data/demo 的真实材料（解析 229 页年报，分钟级）。逐页渲染
    # 这条测的是「页面会不会炸」，不该把真实材料拖进来：显式钉住合成件，
    # 真实材料的端到端由上一条 integration 用案例覆盖。
    at.session_state["demo_corrections_draft"] = "SYN-DRAFT-FIGURES"
    at.session_state["demo_competition_draft"] = "SYN-DRAFT-FIGURES"
    at.run()
    if at.exception:
        err = at.exception[0]
        pytest.fail(f"{label} 渲染抛出 {type(err.value).__name__}: {err.value}")


def test_the_replay_page_shows_the_prompt_registry_even_with_no_runs(tmp_path, monkeypatch):
    """CARD-14 §14 要求演示注册表页 —— 它不能依赖「碰巧有 run」。

    把 run 目录指到空临时目录：页面走的是"尚无 run 记录"这条分支，但 ③ 仍然要渲染。
    注册表可不可审计，和 run 目录里有没有东西无关。
    """
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(service, "RUN_STORE_DIR", tmp_path / "no_runs")
    at = AppTest.from_file(str(WORKBENCH), default_timeout=120)
    at.session_state["workbench_page"] = "审计回放"
    at.run()
    assert not at.exception, at.exception
    headings = [str(element.value) for element in at.markdown]
    assert any("Prompt 注册表" in text for text in headings), headings
    captions = " ".join(str(element.value) for element in at.caption)
    assert "src/agents/prompts/templates/" in captions


# --------------------------------------------------------------------------- #
# I. 演示预热（DEMO_FLOW §5「现场保障」）—— 把首次解析挪到上台之前
# --------------------------------------------------------------------------- #
#: 预热语义与用哪份材料无关，这里统一用**秒级**的合成件；真实材料（229 页年报，
#: 本机实测 37–40 秒）只出现在标了 ``integration`` 的那一条里。
SYNTHETIC_DRAFT = "SYN-DRAFT-FIGURES"


def _await_prewarm(timeout: float = 60.0) -> dict:
    """等到预热线程收工，返回终态。``timeout`` 只为不让测试挂死，不是判据。"""
    deadline = time.monotonic() + timeout
    state = service.prewarm_state()
    while state["running"] and time.monotonic() < deadline:
        time.sleep(0.05)
        state = service.prewarm_state()
    assert not state["running"], f"预热线程在 {timeout:.0f}s 内没结束"
    return state


def test_prewarm_is_idempotent_and_the_second_call_costs_nothing():
    """预热必须幂等，且复跑**不重报**上一次的耗时。

    这是整件事的判据所在：``build_seconds`` 就是"现场要不要等"的唯一依据。
    第二次调用如果老老实实把 40 秒再报一遍，页面就会让评委白等一次。
    """
    first = service.prewarm(SYNTHETIC_DRAFT)
    assert first["status"] == service.STATUS_OK
    assert first["already_built"] is False
    assert first["build_seconds"] > 0

    second = service.prewarm(SYNTHETIC_DRAFT)
    assert second["status"] == service.STATUS_OK
    assert second["already_built"] is True
    assert second["build_seconds"] == 0.0
    # 首次的真实成本仍然查得到，只是不再算进"这一次"。
    assert second["first_build_seconds"] == first["first_build_seconds"]
    assert second["document_id"] == first["document_id"]


def test_prewarm_hands_the_page_the_very_state_it_built():
    """预热的状态必须就是页面会拿到的那一份 —— 不然预热等于白做。"""
    warmed = service.prewarm(SYNTHETIC_DRAFT)
    view = service.corrections(SYNTHETIC_DRAFT)

    assert view["status"] == service.STATUS_OK
    assert view["draft_document_id"] == warmed["document_id"]
    assert view["build_seconds"] == warmed["first_build_seconds"]
    assert view["finding_count"] == warmed["finding_count"]
    assert warmed["finding_count"] > 0


def test_prewarm_async_runs_once_and_leaves_the_registry_usable():
    """后台线程建完的注册表，主线程还得能查 —— 这条钉的是 sqlite 跨线程复用。

    ``DocumentRegistry`` 建连接时带 ``check_same_thread=False``，所以线程间复用是
    **允许**的；允许不等于没事，预热恰好是唯一一处会让"建"和"查"落在不同线程的路径。
    """
    assert service.prewarm_async(SYNTHETIC_DRAFT) is True
    # 再点一次不该变成第二次解析：预热最不该有的副作用是让首次等待翻倍。
    assert service.prewarm_async(SYNTHETIC_DRAFT) is False

    state = _await_prewarm()
    assert state["done"] is True, f"预热报告失败：{state['error']}"
    assert state["error"] is None
    assert state["seconds"] > 0
    assert state["doc_id"] == SYNTHETIC_DRAFT

    view = service.corrections(SYNTHETIC_DRAFT)
    assert view["status"] == service.STATUS_OK, f"预热后页面取不到数据：{view.get('reason')}"


def test_reset_clears_the_prewarm_progress_together_with_the_cache():
    """清缓存必须把预热进度一起清掉。

    否则 ``done=True`` 会活过 ``reset()``，页面于是同时显示"已预热"和"查无此文档" ——
    而这时 ``corrections()`` 真的会重新解析一遍，进度条却在说"早就好了"。
    """
    service.prewarm_async(SYNTHETIC_DRAFT)
    assert _await_prewarm()["done"] is True

    service.reset()

    after = service.prewarm_state()
    assert after["done"] is False
    assert after["running"] is False
    assert after["seconds"] == 0.0
    assert after["doc_id"] == ""


def test_prewarm_reports_an_unknown_draft_instead_of_raising():
    payload = service.prewarm("NO-SUCH-DRAFT")

    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert "NO-SUCH-DRAFT" in str(payload.get("reason"))


def test_prewarm_defaults_to_the_same_draft_the_page_shows(monkeypatch):
    """默认预热的那份，必须就是纠错页默认演的那份。

    页面默认值由 ``default_draft_key()`` 决定；预热若自己另算一次默认值，就会出现
    "预热了 A、台上演的是 B" —— 那次 40 秒白付，而且没人会发现。

    这里把真实材料按缺席处理，免得为了对齐一个默认值去解析 229 页年报。
    """
    monkeypatch.setattr(service, "demo_material_ready", lambda: False)

    warmed = service.prewarm()
    assert warmed["status"] == service.STATUS_OK
    assert warmed["doc_id"] == service.default_draft_key()


@pytest.mark.integration
@pytest.mark.skipif(
    not (service.DEMO_ANNUAL_PATH.exists() and service.DEMO_DRAFT_PATH.exists()),
    reason="data/demo 的真实材料不在（已 gitignore），跳过",
)
def test_prewarm_removes_the_first_build_from_the_page_path():
    """真实材料：预热之后，纠错页那次调用不再解析年报。

    判据是**同一个 document_id 被复用**加上耗时量级骤降，而不是绝对秒数 ——
    绝对秒数随机器变，这条断言不该跟着变。
    """
    warmed = service.prewarm()
    assert warmed["status"] == service.STATUS_OK
    assert warmed["already_built"] is False
    first = warmed["first_build_seconds"]
    assert first > 0
    assert warmed["planted_count"] == len(service.DEMO_PLANTED)

    started = time.monotonic()
    view = service.corrections()
    elapsed = time.monotonic() - started

    assert view["draft_document_id"] == warmed["document_id"]
    assert service.demo_case_built() is True
    # 预热已经付过这一份的成本；页面这一次不该再付一遍。给足余量（首次的 1/4，
    # 且不少于 2 秒），免得断言变成一条随机器抖动的计时测试。
    assert elapsed < max(2.0, first * 0.25), (
        f"预热没生效：首次 {first:.1f}s，预热后页面仍花了 {elapsed:.1f}s"
    )

# --------------------------------------------------------------------------- #
# I. 相对估值页（CARD-08 §14）—— 区间来自同行分布，闸门阻断时隐含价必须为空
# --------------------------------------------------------------------------- #
from workbench.demo import valuation as valuation_page  # noqa: E402


def test_valuation_view_returns_a_snapshot_and_three_methods():
    payload = service.valuation_view()
    assert payload["status"] == service.STATUS_OK
    assert payload["snapshot"]["id"], "服务层必须回报它用的是哪份快照"
    assert payload["snapshot"]["symbol"] == service.VALUATION_PREFERRED_SYMBOL
    rows = valuation_page._methods_table(payload)
    assert [row["方法"] for row in rows] == ["PE", "PB", "PS"]
    # 页面只读服务层：区间与公式都必须来自 payload，不是页面现算的。
    assert "valuation_ranges" in payload
    assert "formulas" in payload


def test_valuation_gate_clears_implied_prices_when_blocked():
    """缺总股本的演示快照必须被闸门拦下，且隐含价被清空而不是保留。"""
    blocked = "600519.SH_illustrative_missing_shares_v1"
    payload = service.valuation_view(blocked)
    assert payload["status"] == service.STATUS_OK
    assert payload["conclusion_allowed"] is False
    assert payload["gated_reason"]
    for interval in (payload.get("valuation_ranges") or {}).values():
        assert interval.get("implied_price_low") is None
        assert interval.get("implied_price_median") is None
        assert interval.get("implied_price_high") is None


def test_valuation_view_reports_an_unknown_snapshot_instead_of_raising():
    payload = service.valuation_view("000000.SZ_19700101_tushare_v1")
    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert "19700101" in payload["reason"]


def test_valuation_view_declares_where_the_scenario_inputs_come_from():
    """三情景的输入必须写清来路：关键指标 + 同行目标倍数，由 build_valuation 计算。"""
    payload = service.valuation_view()
    note = payload["scenario_note"]
    assert "research_summary" in note and "build_valuation" in note


def test_valuation_view_exposes_three_scenarios_and_two_matrices():
    payload = service.valuation_view()
    block = payload["scenario_block"]
    assert block["available"] is True, block.get("reason")
    assert len(block["scenarios"]) == 9  # 3 情景 × PE/PB/PS
    assert {item["method"] for item in block["scenarios"]} == {"PE", "PB", "PS"}
    assert len(block["sensitivity"]) == 2  # PE×EPS 与 PB×BPS
    for matrix in block["sensitivity"]:
        rows = matrix["matrix"]
        assert len(rows) == len(matrix["y_values"])
        assert all(len(row) == len(matrix["x_values"]) for row in rows)


def test_valuation_scenarios_fail_closed_when_inputs_are_missing():
    """缺总股本的快照：情景不出数，并写明缺什么。"""
    payload = service.valuation_view("600519.SH_illustrative_missing_shares_v1")
    block = payload["scenario_block"]
    assert block["available"] is False
    assert "缺关键输入" in block["reason"]
# --------------------------------------------------------------------------- #
# J. 投资备忘录页（CARD-10 §14）—— 空段落如实为空，句级三态不许缺标
# --------------------------------------------------------------------------- #
def test_memo_view_has_all_eleven_sections_and_reports_coverage():
    payload = service.memo_view()
    assert payload["status"] == service.STATUS_OK
    assert len(payload["sections"]) == 11
    coverage = payload["coverage"]
    assert coverage["sections"] == 11
    assert coverage["writable"] + len(coverage["data_unavailable"]) == 11


def test_memo_view_leaves_input_starved_sections_empty_instead_of_filling_them():
    """演示语料没有估值与催化剂输入：这两节必须是空的 data_unavailable。"""
    payload = service.memo_view()
    empty = payload["coverage"]["data_unavailable"]
    assert "valuation" in empty
    for section in payload["sections"]:
        if section["section_id"] in empty:
            assert section["sentences"] == []
            assert section["data_status"] != "ok"


def test_every_memo_assertion_sentence_carries_a_tier_marking():
    payload = service.memo_view()
    tiers = set()
    for section in payload["sections"]:
        for sentence in section["sentences"]:
            if sentence["structural"]:
                assert sentence["claim_type"] is None
                continue
            assert sentence["claim_type"] in {"fact", "inference", "opinion"}
            tiers.add(sentence["claim_type"])
    assert tiers, "备忘录至少要有一条真正的断言句"


def test_memo_view_reports_an_unknown_case_instead_of_raising():
    payload = service.memo_view("no-such-case")
    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert payload["reason"]
# --------------------------------------------------------------------------- #
# K. 来源冲突页（CARD-13 §14）—— 并列两侧 + 覆盖必须留痕
# --------------------------------------------------------------------------- #
def test_conflict_view_shows_both_sides_of_one_arbitration():
    payload = service.conflict_view()
    assert payload["status"] == service.STATUS_OK
    sides = payload["sides"]
    assert len(sides) == 2
    values = {side["value"] for side in sides}
    assert values == {900000.0, 1000000.0}
    assert [side["selected"] for side in sides].count(True) == 1


def test_conflict_view_proves_the_override_was_not_silent():
    payload = service.conflict_view()
    assert payload["ok"] is True
    assert payload["no_silent_override"] is True
    record = payload["conflict"]
    assert record["selected_source"] != record["superseded_source"]
    assert record["status"] == "RESOLVED"
    assert record["rule_id"] == "rule.regulatory_correction_supersedes_prior"
    assert payload["summary"]["unresolved"] == 0
    assert "VERSION_SUPERSESSION" in payload["summary"]["by_change_kind"]
# --------------------------------------------------------------------------- #
# L. 财务规范化页（CARD-02 §12）—— 原始值可倒推，投影表不许把两个口径混成一个
# --------------------------------------------------------------------------- #
def test_normalization_view_keeps_the_raw_value_beside_the_canonical_one():
    payload = service.normalization_view()
    assert payload["status"] == service.STATUS_OK
    assert payload["fact_count"] > 0
    facts = payload["facts"]
    assert any(item["raw_value"] for item in facts)
    assert all(item["period_key"] for item in facts)
    assert all(item["value"] is not None for item in facts)


def test_normalization_view_exposes_the_projection_trap_explicitly():
    """``net_profit`` 在语句模型里是归母、在规范词表里是含少数股东，必须靠投影表分开。"""
    payload = service.normalization_view()
    projection = {item["canonical"]: item["statement_key"] for item in payload["projection"]}
    assert projection["net_profit"] == "net_profit_incl_minority"
    assert projection["net_profit_parent"] == "net_profit"
    assert projection["equity_parent"] == "equity"


def test_normalization_view_reports_an_unknown_case_instead_of_raising():
    payload = service.normalization_view("no-such-case")
    assert payload["status"] == service.STATUS_UNAVAILABLE
    assert payload["reason"]
def test_valuation_default_never_picks_an_intentionally_broken_case():
    """缺字段的演示快照只是手动看的对照，不能当默认 —— CI 上只有演示快照时会暴露。"""
    cases = [
        {"id": "600519.SH_illustrative_missing_shares_v1", "symbol": "600519.SH", "label": ""},
        {"id": "600519.SH_illustrative_demo_v1", "symbol": "600519.SH", "label": ""},
    ]
    assert service.default_valuation_snapshot(cases) == "600519.SH_illustrative_demo_v1"


def test_memo_view_explains_why_an_unavailable_section_is_empty():
    """空段落要给出原因，而不是只写"缺输入"——估值空的真实原因是合成公司没有股票代码。"""
    payload = service.memo_view()
    empty = payload["coverage"]["data_unavailable"]
    if "valuation" not in empty:
        return
    notes = " ".join(payload["coverage"].get("notes") or [])
    assert "合成公司" in notes
    assert "股票代码" in notes
    assert "跨主体" in notes

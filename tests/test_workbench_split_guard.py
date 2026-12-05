"""workbench 拆分守卫：入口脚本只负责编排，视觉层在 ``workbench/styles.py``。

拆 ``workbench.py`` 的硬约束是**行为不变**：页面清单、导航顺序、每个页面的渲染函数都
被测试与深链当契约。这个文件不测渲染（那是 ``test_cn_demo_ui`` 与冒烟的事），只钉住
"哪一层代码住在哪个文件"，防止后续改动把抽出去的东西又塞回入口脚本。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKBENCH = ROOT / "workbench.py"
STYLES = ROOT / "workbench" / "styles.py"
DATA = ROOT / "workbench" / "data.py"
UI = ROOT / "workbench" / "ui.py"
PAGES = ROOT / "workbench" / "pages" / "daily_review.py"
PRESENT = ROOT / "workbench" / "present.py"


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _function_names(path: Path) -> set[str]:
    return {
        node.name
        for node in _tree(path).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _assigned_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in _tree(path).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _imported_names(path: Path) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for node in _tree(path).body:
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                pairs.add((node.module, alias.name))
    return pairs


def test_entry_script_no_longer_owns_the_visual_layer():
    """视觉层归 styles.py；入口只保留它真正用到的那部分 import。

    **只要求入口导入它实际使用的名字**：``style`` 由 ``main()`` 调用，所以必须在；
    ``APPLE_TOKENS`` 是页面绘图用的，入口不再直接引用，强求导入只会制造未使用 import
    （ruff 会把它删掉，两边打架）。
    """
    assert "style" not in _function_names(WORKBENCH), "style() 应住在 workbench/styles.py"
    assert "APPLE_TOKENS" not in _assigned_names(WORKBENCH), "调色板应住在 workbench/styles.py"
    assert ("workbench.styles", "style") in _imported_names(WORKBENCH)


def test_visual_layer_module_is_self_contained():
    assert "style" in _function_names(STYLES)
    assert "APPLE_TOKENS" in _assigned_names(STYLES)
    # 视觉层不得反向 import 入口脚本：入口是脚本，import 它会执行 set_page_config。
    modules = {module for module, _name in _imported_names(STYLES)}
    assert "workbench" not in modules


def test_entry_script_keeps_the_navigation_contract():
    """导航是兼容契约：它必须仍住在入口脚本里，且是模块级列表。"""
    list_assignments = {
        target.id
        for node in _tree(WORKBENCH).body
        if isinstance(node, ast.Assign)
        and isinstance(node.value, ast.List)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    assert "NAVIGATION" in list_assignments
    assert "NAV_GROUPS" in list_assignments


def test_data_layer_owns_the_cached_service_calls():
    """``load_research`` 与 ``cached_*`` 住在 workbench/data.py，入口只 import。"""
    entry_functions = _function_names(WORKBENCH)
    assert "load_research" not in entry_functions
    assert not {
        name for name in entry_functions if name.startswith("cached_")
    }, "cached_* 应住在 workbench/data.py"
    imported = _imported_names(WORKBENCH)
    assert ("workbench.data", "load_research") in imported
    assert ("workbench.data", "cached_research_catalog") in imported


def test_data_layer_only_talks_to_the_read_only_service():
    functions = _function_names(DATA)
    assert "load_research" in functions
    assert len([name for name in functions if name.startswith("cached_")]) == 11
    imported = _imported_names(DATA)
    assert ("src.cn", "workbench_service") in imported or ("src.cn.workbench_service", "x") in imported
    modules = {module for module, _name in imported}
    assert "workbench" not in modules, "数据层不得反向 import 入口脚本"


def test_ui_layer_owns_the_page_chrome():
    """页头 / 研究路径条 / 跨模块入口住在 workbench/ui.py，入口只 import。"""
    entry = _function_names(WORKBENCH)
    for name in ("page_head", "page_eyebrow", "research_route", "research_next_steps", "_select_page"):
        assert name not in entry, f"{name} 应住在 workbench/ui.py"
    imported = _imported_names(WORKBENCH)
    assert ("workbench.ui", "page_head") in imported
    assert ("workbench.ui", "research_route") in imported
    modules = {module for module, _name in _imported_names(UI)}
    assert "workbench" not in modules, "ui 层不得反向 import 入口脚本"


def test_ui_layer_keeps_the_route_tables():
    names = _assigned_names(UI)
    assert {"RESEARCH_NEXT_STEPS", "RESEARCH_ROUTE", "RESEARCH_ROUTE_STEP"} <= names


def _exports(path: Path) -> set[str]:
    """模块对外导出的名字：优先 ``__all__``，否则取非下划线的顶层函数。"""
    tree = _tree(path)
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == "__all__"
            and isinstance(node.value, ast.List)
        ):
            return {
                elt.value
                for elt in node.value.elts
                if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
            }
    return {name for name in _function_names(path) if not name.startswith("_") and name != "render"}


def _migrated_pages() -> dict[str, str]:
    """``workbench/pages/<module>.py`` 对外导出的页面函数 → 模块名。"""
    pages: dict[str, str] = {}
    for path in sorted((ROOT / "workbench" / "pages").glob("*.py")):
        if path.name == "__init__.py":
            continue
        for name in _exports(path):
            pages[name] = f"workbench.pages.{path.stem}"
    return pages


def test_migrated_pages_live_under_workbench_pages():
    """迁出的页面住在 ``workbench/pages/``，且入口仍从这些模块接线。

    **不要求入口导入每一个导出名**：像 ``landing`` 的 Hero/Problem 等区块由 ``demo_cases``
    在模块内部调用，入口只接它真正调用的名字。强求逐个导入会制造未使用 import，
    与 ruff 的 F401 检查互相打架。
    """
    entry = _function_names(WORKBENCH)
    imported = _imported_names(WORKBENCH)
    pages = _migrated_pages()
    assert pages, "至少要有一个迁出的页面"
    for name, module in pages.items():
        assert name not in entry, f"{name} 已迁出，入口不应再定义它"
    wired = {module for module, _name in imported if module.startswith("workbench.pages.")}
    assert wired == set(pages.values()), f"入口与页面模块的接线不一致：{sorted(wired ^ set(pages.values()))}"
    for module in pages.values():
        page_imports = {
            each for each, _ in _imported_names(ROOT / "workbench" / "pages" / f"{module.split('.')[-1]}.py")
        }
        assert "workbench" not in page_imports, "页面模块不得 import 入口脚本"


def test_shared_render_helpers_moved_to_the_ui_layer():
    assert "_ledger_table_html" not in _function_names(WORKBENCH)
    assert "_trace_steps_html" not in _function_names(WORKBENCH)
    assert "_ledger_table_html" in _function_names(UI)


def test_presentation_helpers_live_in_workbench_present():
    """纯格式化助手住在 workbench/present.py；入口不再定义它们。

    入口是否 import 某个助手取决于 ``main()`` 是否直接用它（`cn_money` 现在就只在页面里用），
    所以这里不钉"入口必须导入"，只钉归属与"不再在入口定义"。
    """
    entry = _function_names(WORKBENCH)
    for name in ("cn_money", "evidence_id", "dependency_graph_dot", "validation_check_copy"):
        assert name not in entry, f"{name} 应住在 workbench/present.py"
    functions = _function_names(PRESENT)
    assert "cn_money" in functions
    assert "evidence_id" in functions

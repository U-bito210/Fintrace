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
    assert "style" not in _function_names(WORKBENCH), "style() 应住在 workbench/styles.py"
    assert "APPLE_TOKENS" not in _assigned_names(WORKBENCH), "调色板应住在 workbench/styles.py"
    imported = _imported_names(WORKBENCH)
    assert ("workbench.styles", "style") in imported
    assert ("workbench.styles", "APPLE_TOKENS") in imported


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

"""The product's names live only in evra.constants (BUILD.md header): no other module spells one
in a string. Docstrings and comments may name the product; what a user sees takes the constant."""

import ast
from pathlib import Path

from evra import constants

SRC = Path(__file__).resolve().parents[2] / "src" / "evra"
NAMES = (constants.APP_NAME, constants.WAKE_PHRASE)


def _docstrings(tree: ast.Module) -> set[int]:
    owners = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    found: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, owners) and node.body and isinstance(node.body[0], ast.Expr):
            value = node.body[0].value
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                found.add(id(value))
    return found


def _spelled(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = _docstrings(tree)
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skip
        and any(name in node.value for name in NAMES)
    ]


def test_no_module_spells_the_product_name_in_a_string() -> None:
    found = [
        f"{path.relative_to(SRC)}:{line}"
        for path in sorted(SRC.rglob("*.py"))
        if path != SRC / "constants.py"
        for line in _spelled(path)
    ]
    assert found == []


def test_the_check_sees_a_spelled_name(tmp_path: Path) -> None:
    module = tmp_path / "spelled.py"
    module.write_text(
        f'"""{constants.APP_NAME} may be named here."""\n\nHINT = "Open {constants.APP_NAME}."\n',
        encoding="utf-8",
        newline="\n",
    )
    assert _spelled(module) == [3]

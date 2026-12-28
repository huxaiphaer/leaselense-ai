"""Keeps the MVC layers honest: a forbidden import fails the build."""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"

# layer -> modules it must not import
FORBIDDEN = {
    "models": ("fastapi", "app.controllers", "app.views", "app.services", "app.agents"),
    "views": ("fastapi", "sqlalchemy", "app.db", "app.controllers", "app.models.queries"),
    "services": ("fastapi", "app.controllers", "app.views"),
    "agents": ("fastapi", "app.controllers", "app.views"),
    "tools": ("fastapi", "app.controllers", "app.views"),
}


def imported_modules(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
    return found


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layer_does_not_import_upwards(layer):
    files = list((APP / layer).glob("*.py"))
    assert files
    for path in files:
        bad = {
            m
            for m in imported_modules(path)
            if any(m == f or m.startswith(f + ".") for f in FORBIDDEN[layer])
        }
        assert not bad, f"{path.relative_to(APP)} must not import {sorted(bad)}"


def test_controllers_contain_no_sql():
    for path in (APP / "controllers").glob("*.py"):
        used = {m for m in imported_modules(path) if m.startswith("sqlalchemy")}
        assert used <= {"sqlalchemy.orm", "sqlalchemy.orm.Session"}, f"{path.name}: {sorted(used)}"

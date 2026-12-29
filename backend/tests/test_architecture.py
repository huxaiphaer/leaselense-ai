"""Keeps the MVC layers honest: a forbidden import, or logic in a view, fails the build.

* models:      tables only
* controllers: queries and logic, no HTTP
* views:       FastAPI routers only, no SQL, no business logic
"""

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"

# layer -> modules it must not import
FORBIDDEN = {
    "models": ("fastapi", "starlette", "app.controllers", "app.views", "app.services", "app.agents"),
    "controllers": ("fastapi", "starlette", "app.views"),
    "views": ("app.services", "app.agents", "app.tools", "app.assistant"),
    "services": ("fastapi", "app.controllers", "app.views"),
    "agents": ("fastapi", "app.controllers", "app.views"),
    "tools": ("fastapi", "app.controllers", "app.views"),
}
# view modules that are plumbing for the routers, not routers themselves
VIEW_HELPERS = {"__init__.py", "dependencies.py", "errors.py"}
ROUTE_DECORATORS = {"get", "post", "put", "patch", "delete"}


def imported_modules(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {node.module} | {f"{node.module}.{a.name}" for a in node.names}
    return found


def modules(layer: str) -> list[Path]:
    files = list((APP / layer).glob("*.py"))
    assert files, layer
    return files


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layer_does_not_import_upwards(layer):
    for path in modules(layer):
        bad = {
            m
            for m in imported_modules(path)
            if any(m == f or m.startswith(f + ".") for f in FORBIDDEN[layer])
        }
        assert not bad, f"{path.relative_to(APP)} must not import {sorted(bad)}"


def test_views_contain_no_sql():
    for path in modules("views"):
        used = {m for m in imported_modules(path) if m.startswith("sqlalchemy")}
        assert used <= {"sqlalchemy.orm", "sqlalchemy.orm.Session"}, f"{path.name}: {sorted(used)}"


def test_models_contain_no_queries():
    for path in modules("models"):
        used = {m for m in imported_modules(path) if m.startswith("sqlalchemy")}
        assert not used & {"sqlalchemy.select", "sqlalchemy.delete", "sqlalchemy.func"}, path.name


def test_queries_live_in_controllers():
    assert not (APP / "models" / "queries.py").exists()
    uses_select = [p.name for p in modules("controllers") if "sqlalchemy.select" in imported_modules(p)]
    assert {"contracts.py", "dashboard.py", "documents.py"} <= set(uses_select)


@pytest.mark.parametrize(
    "path", [p for p in (APP / "views").glob("*.py") if p.name not in VIEW_HELPERS], ids=lambda p: p.name
)
def test_view_modules_hold_only_routes(path):
    """Every function in a router module is a route, and a route only delegates: it has no loops,
    no branches and no try blocks. Anything smarter belongs in a controller."""
    tree = ast.parse(path.read_text())
    assert any(
        isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "router" for t in n.targets)
        for n in tree.body
    ), f"{path.name} defines no router"
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        decorators = [d.func.attr for d in node.decorator_list if isinstance(d, ast.Call)]
        assert set(decorators) & ROUTE_DECORATORS, f"{path.name}:{node.name} is not a route"
        logic = [
            n for n in ast.walk(node) if isinstance(n, ast.If | ast.For | ast.While | ast.Try | ast.With)
        ]
        assert not logic, (
            f"{path.name}:{node.name} has logic on line {logic[0].lineno}: move it to a controller"
        )


def test_every_route_is_mounted():
    import importlib

    from app.main import app

    served = set(app.openapi()["paths"])
    for path in modules("views"):
        if path.name in VIEW_HELPERS:
            continue
        router = importlib.import_module(f"app.views.{path.stem}").router
        missing = {r.path for r in router.routes} - served
        assert not missing, f"{path.name}: {sorted(missing)} not mounted in app.main"

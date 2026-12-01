"""The unit tier reads no `.env` and no ambient setting, and nothing builds one early.

`tests/unit/conftest.py` makes the first two true for each test. The third is what
keeps that fixture early enough: a `get_settings()` evaluated at import time would run
before any fixture, read whatever environment pytest started in, and be cached.
"""

from __future__ import annotations

import ast
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app.settings import Settings, get_settings

APP = Path(__file__).resolve().parents[2] / "app"

POISON = (
    "DATABASE_URL=postgresql://leak:leak@203.0.113.1:5432/leak\n"
    "REDIS_URL=redis://203.0.113.1:6379/0\n"
    "LLM_API_KEY=leak\n"
    "WEB_UI_PORT=3999\n"
)


def test_the_required_urls_are_placeholders_nothing_listens_on() -> None:
    settings = get_settings()
    for url in (settings.database_url, settings.redis_url):
        parts = urlsplit(url)
        assert (parts.hostname, parts.port) == ("127.0.0.1", 1), url


def test_no_dotenv_file_is_configured_while_a_unit_test_runs() -> None:
    assert Settings.model_config["env_file"] is None


def test_a_dotenv_in_the_working_directory_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".env").write_text(POISON, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    settings = Settings()  # type: ignore[call-arg]

    assert settings.llm_api_key == ""
    assert settings.web_ui_port == 3000
    assert "203.0.113.1" not in settings.database_url
    assert "203.0.113.1" not in settings.redis_url


def test_the_poisoned_file_would_have_been_read_had_it_been_named(tmp_path: Path) -> None:
    """The control: without it the test above passes for a file pydantic cannot parse."""
    env = tmp_path / ".env"
    env.write_text(POISON, encoding="utf-8")

    settings = Settings(_env_file=env)  # type: ignore[call-arg]

    assert settings.llm_api_key == "leak"
    assert settings.web_ui_port == 3999


def _import_time_calls(source: str) -> list[int]:
    """Lines where `Settings(...)` or `get_settings(...)` runs when the module is imported.

    A function body runs later; its defaults and decorators run at import.
    """
    lines: list[int] = []

    class Visitor(ast.NodeVisitor):
        depth = 0

        def _function(self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda) -> None:
            for expr in [*node.args.defaults, *node.args.kw_defaults]:
                if expr is not None:
                    self.visit(expr)
            if not isinstance(node, ast.Lambda):
                for decorator in node.decorator_list:
                    self.visit(decorator)
            self.depth += 1
            body = [node.body] if isinstance(node, ast.Lambda) else node.body
            for statement in body:
                self.visit(statement)
            self.depth -= 1

        visit_FunctionDef = _function
        visit_AsyncFunctionDef = _function
        visit_Lambda = _function

        def visit_Call(self, node: ast.Call) -> None:
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", None)
            if self.depth == 0 and name in ("Settings", "get_settings"):
                lines.append(node.lineno)
            self.generic_visit(node)

    Visitor().visit(ast.parse(source))
    return lines


def test_no_module_in_app_builds_settings_at_import_time() -> None:
    found = [
        f"{path.relative_to(APP.parent)}:{line}"
        for path in sorted(APP.rglob("*.py"))
        for line in _import_time_calls(path.read_text(encoding="utf-8"))
    ]
    assert found == [], "settings built at import time, before any fixture: " + ", ".join(found)


@pytest.mark.parametrize(
    ("source", "line"),
    [
        ("settings = get_settings()", 1),
        ("from app import settings as s\nURL = s.get_settings().database_url", 2),
        ("class C:\n    s = Settings()", 2),
        ("def f(s=get_settings()):\n    return s", 1),
        ("@cache(get_settings())\ndef f():\n    pass", 1),
    ],
)
def test_the_scan_catches_each_import_time_shape(source: str, line: int) -> None:
    assert _import_time_calls(source) == [line]


@pytest.mark.parametrize(
    "source",
    [
        "def f():\n    return get_settings()",
        "async def f():\n    return Settings()",
        "f = lambda: get_settings()",
    ],
)
def test_the_scan_ignores_a_call_that_runs_later(source: str) -> None:
    assert _import_time_calls(source) == []

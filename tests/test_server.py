import asyncio

import pytest

from conftest import DEMO_ADDONS, load_bug
from odoo_traceback_doctor import server


@pytest.fixture(autouse=True)
def demo_env(monkeypatch):
    monkeypatch.setenv("ODOO_ADDONS_PATH", str(DEMO_ADDONS))
    monkeypatch.setattr(server, "_service", None)


def test_tools_are_registered_and_read_only():
    tools = asyncio.run(server.mcp.list_tools())
    assert {t.name for t in tools} == {"analyze_traceback", "find_model", "read_source"}
    assert all(t.annotations.read_only_hint for t in tools)


def test_analyze_traceback_tool():
    data = server.analyze_traceback(load_bug("06-access-error")[0])
    assert data["error"]["category"] == "access_error"
    assert "security/ir.model.access.csv" in data["fix"]["files"]


def test_known_errors_reach_the_client_as_tool_errors():
    from mcp.server.mcpserver.exceptions import ToolError

    with pytest.raises(ToolError, match="No Python traceback found"):
        server.analyze_traceback("nothing here")
    with pytest.raises(ToolError, match="outside module"):
        server.read_source("library_loans/../../secret.txt")


def test_report_prompt_contains_sections_and_input():
    text = server.diagnose_odoo_error("Traceback (most recent call last):\nKeyError: 'x'")
    for section in ("**Error**", "**Where**", "**Probable cause**", "**Fix by inheritance**",
                    "**Confidence**", "**How to validate**"):
        assert section in text
    assert "KeyError: 'x'" in text
    prompts = asyncio.run(server.mcp.list_prompts())
    assert [p.name for p in prompts] == ["diagnose_odoo_error"]

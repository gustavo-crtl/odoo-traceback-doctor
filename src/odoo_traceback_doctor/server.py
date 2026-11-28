"""MCP entry point. Exposes DoctorService as read-only MCP tools over stdio, plus a report prompt."""

from __future__ import annotations

import functools
import logging
import sys
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from .addons_index import SourceAccessError
from .config import Settings
from .service import DoctorService
from .traceback_parser import TracebackParseError

# stdio transport uses stdout for protocol messages: log to stderr only.
logging.basicConfig(stream=sys.stderr, level=logging.INFO)

INSTRUCTIONS = (
    "Diagnose Odoo errors from a traceback or server log. Call analyze_traceback first, then read_source "
    "or find_model to confirm the cause. Fixes are always a new module using _inherit; never edit the "
    "original module. These tools are read-only."
)

mcp = MCPServer("odoo-doctor", instructions=INSTRUCTIONS)

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_service: DoctorService | None = None


def _svc() -> DoctorService:
    global _service
    if _service is None:
        _service = DoctorService(Settings.from_env())
    return _service


def expected_errors(fn):
    """Turn known failures into ToolError so the model sees the reason.

    The MCP SDK hides the message of any other exception from the client.
    """

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (TracebackParseError, SourceAccessError, FileNotFoundError, LookupError, ValueError,
                RuntimeError) as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


@mcp.tool(annotations=READ)
@expected_errors
def analyze_traceback(traceback: str, fix_module: str | None = None) -> dict[str, Any]:
    """Diagnose an Odoo traceback or server log. Returns the error, the located module/file/line/model/method
    with its source, facts and hints about the cause, a confidence level and a draft fix module by inheritance
    (lines marked '# FIX' must be edited). `fix_module` overrides the default name '<module>_fix'."""
    return _svc().analyze_traceback(traceback, fix_module)


@mcp.tool(annotations=READ)
@expected_errors
def find_model(model: str) -> dict[str, Any]:
    """Show every class that defines or extends an Odoo model (module, file, fields, methods with line numbers)
    and its access rules. Use it to check field names and other overrides before writing a fix."""
    return _svc().find_model(model)


@mcp.tool(annotations=READ)
@expected_errors
def read_source(file: str, start: int = 1, end: int | None = None) -> dict[str, Any]:
    """Read lines of an addon file, e.g. file='sale/models/sale_order.py', start=100, end=160.
    Max 200 lines per call. Only files inside the configured addons paths."""
    return _svc().read_source(file, start, end)


@mcp.prompt()
def diagnose_odoo_error(traceback: str) -> str:
    """Diagnose an Odoo error and propose a fix by inheritance, in a fixed report format."""
    return REPORT_PROMPT.format(traceback=traceback)


REPORT_PROMPT = """You are helping an Odoo developer fix an error. Answer in the language the developer uses.

1. Call `analyze_traceback` with the text below.
2. If the location or cause is unclear, use `read_source` and `find_model` (check field names, other
   overrides and the code around the line). Do not guess names that you can check.
3. Write the report with exactly these sections:

**Error**: type, message and category.
**Where**: module (custom / third-party / core), `file:line`, model, method.
**Probable cause**: 2 to 4 sentences, based on the code you read. Say what is a fact and what is an assumption.
**Fix by inheritance**: the complete fix module (start from the `fix` draft: replace every `# FIX` line with
working code and remove the marker). Never change the original module. Keep method signatures. If you do a
full override without super(), say why.
**Confidence**: high / medium / low and why (use the tool's level unless you found evidence against it).
**How to validate**: install the fix module, repeat the action that failed, and what result to expect.

Do not write files unless the developer asks you to.

Error text:
```
{traceback}
```
"""


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

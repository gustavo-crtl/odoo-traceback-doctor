"""End-to-end smoke test: starts the MCP server over stdio, like Claude does, and calls its tools.

Usage (ODOO_ADDONS_PATH set, e.g. to demo/addons):
    python scripts/smoke_test.py
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

BUG = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "bugs" / "01-attribute-error" / "traceback.txt"


def show(title, result):
    text = result.content[0].text if result.content else ""
    status = "ERROR" if result.is_error else "ok"
    print(f"\n## {title} [{status}]\n{text[:500]}")


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "odoo_traceback_doctor.server"],
        env={**os.environ},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("Tools:", [t.name for t in tools.tools])
            prompts = await session.list_prompts()
            print("Prompts:", [p.name for p in prompts.prompts])

            result = await session.call_tool("analyze_traceback", {"traceback": BUG.read_text(encoding="utf-8")})
            data = json.loads(result.content[0].text)
            print(f"\n## analyze_traceback [{'ERROR' if result.is_error else 'ok'}]")
            print(data["error"]["category"], data["location"]["file"], data["location"]["line"],
                  data["confidence"]["level"])
            show("find_model library.book", await session.call_tool("find_model", {"model": "library.book"}))
            show("read_source outside addons (must fail)", await session.call_tool(
                "read_source", {"file": "library_loans/../../../pyproject.toml"}))


if __name__ == "__main__":
    asyncio.run(main())

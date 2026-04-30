import asyncio
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from src.core.mcp_kernel import mcp_kernel


async def test_playwright_mcp():
    print("🧪 Test MCP: Playwright")

    project_root = "D:/Emi/cerebro"
    server_path = os.path.join(project_root, "tools/mcp_servers/playwright_server.py")

    await mcp_kernel.register_server(
        name="playwright",
        command=sys.executable,
        args=[server_path],
    )

    tools = await mcp_kernel.list_tools("playwright")
    print(f"\n🛠️ Herramientas Playwright: {[t.name for t in tools]}")

    if not tools:
        print("❌ No se detectaron tools. Revisá dependencias de Playwright.")
        return

    rendered = await mcp_kernel.call_tool(
        server_name="playwright",
        tool_name="playwright_fetch_rendered",
        arguments={"url": "https://example.org", "max_chars": 700},
    )
    rendered_preview = str(rendered)[:700]
    print(f"\n🌐 playwright_fetch_rendered (preview): {rendered_preview}...")

    await mcp_kernel.call_tool(
        server_name="playwright",
        tool_name="playwright_close",
        arguments={},
    )


if __name__ == "__main__":
    asyncio.run(test_playwright_mcp())

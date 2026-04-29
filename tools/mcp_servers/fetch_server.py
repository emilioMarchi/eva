
import sys
import asyncio
import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("FetchServer")

@mcp.tool()
async def fetch_url(url: str) -> str:
    """Visits a URL and returns its content as text."""
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get(url, follow_redirects=True, timeout=10.0)
            return f"Status: {response.status_code}\n\n{response.text[:5000]}"
        except Exception as e:
            return f"Error fetching URL: {str(e)}"

if __name__ == "__main__":
    mcp.run()

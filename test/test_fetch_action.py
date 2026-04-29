
import asyncio
import os
from src.core.mcp_kernel import mcp_kernel

async def test_fetch_mcp():
    print("🧪 Test de Acción MCP: Fetch (Navegación Web)")
    
    project_root = "D:/Emi/cerebro"
    fetch_path = os.path.join(project_root, "tools/mcp_servers/fetch_server.py")
    
    # 1. Registro del servidor de Fetch
    await mcp_kernel.register_server(
        name="fetch",
        command="python",
        args=[fetch_path]
    )
    
    # 2. Listar herramientas para confirmar que FastMCP hizo su magia
    tools = await mcp_kernel.list_tools("fetch")
    print(f"\n🛠️ Herramientas de Fetch: {[t.name for t in tools]}")
    
    # 3. EJECUTAR 'fetch_url'
    test_url = "https://escuelademusicabarrial.com.ar"
    print(f"\n🌐 Intentando navegar a: {test_url}...")
    
    result = await mcp_kernel.call_tool(
        server_name="fetch",
        tool_name="fetch_url",
        arguments={"url": test_url}
    )
    
    # Extraemos el texto del resultado
    if isinstance(result, list) and len(result) > 0:
        content = result[0].text
        print(f"\n✅ RESPUESTA RECIBIDA (Primeros 500 caracteres):\n{content[:500]}...")
    else:
        print(f"\n❌ Error o respuesta inesperada: {result}")

if __name__ == "__main__":
    asyncio.run(test_fetch_mcp())

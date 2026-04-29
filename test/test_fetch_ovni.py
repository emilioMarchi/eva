
import asyncio
import os
from src.core.mcp_kernel import mcp_kernel

async def test_fetch_ovni():
    print("🌐 Probando navegación a: dev.ovnistudio.com.ar")
    
    project_root = "D:/Emi/cerebro"
    fetch_path = os.path.join(project_root, "tools/mcp_servers/fetch_server.py")
    
    # Registro
    await mcp_kernel.register_server(
        name="fetch",
        command="python",
        args=[fetch_path]
    )
    
    target_url = "https://dev.ovnistudio.com.ar"
    print(f"🚀 Enviando petición a {target_url}...")
    
    result = await mcp_kernel.call_tool(
        server_name="fetch",
        tool_name="fetch_url",
        arguments={"url": target_url}
    )
    
    if isinstance(result, list) and len(result) > 0:
        content = result[0].text
        print(f"\n✅ RESPUESTA DE OVNI STUDIO:\n{content[:2000]}")
    else:
        print(f"\n❌ No se pudo obtener respuesta o el sitio no es accesible: {result}")

if __name__ == "__main__":
    asyncio.run(test_fetch_ovni())

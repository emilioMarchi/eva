
import asyncio
import os
import sys
from src.core.mcp_kernel import mcp_kernel

async def test_environment_mcp():
    print("🧪 Test de Acción MCP: Environment (Ubicación, Clima y Tiempo)")
    
    project_root = "D:/Emi/cerebro"
    python_exe = sys.executable
    env_path = os.path.join(project_root, "tools/mcp_servers/environment_server.py")
    
    # 1. Registro del servidor de Entorno
    await mcp_kernel.register_server(
        name="environment",
        command=python_exe,
        args=[env_path]
    )
    
    # 2. EJECUTAR 'get_environment_context'
    print("\n🌍 Consultando sensores ambientales...")
    
    result = await mcp_kernel.call_tool(
        server_name="environment",
        tool_name="get_environment_context",
        arguments={}
    )
    
    # Extraemos el texto del resultado
    if isinstance(result, list) and len(result) > 0:
        content = result[0].text
        print(f"\n✅ CONTEXTO RECIBIDO:\n{content}")
    else:
        print(f"\n❌ Error o respuesta inesperada: {result}")

if __name__ == "__main__":
    asyncio.run(test_environment_mcp())

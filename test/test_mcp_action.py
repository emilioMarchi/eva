
import asyncio
import os
from src.core.mcp_kernel import mcp_kernel

async def test_mcp_real_action():
    print("🧪 Test de Acción Real MCP: Filesystem")
    
    project_root = "D:/Emi/cerebro"
    node_modules_path = os.path.join(project_root, "tools/mcp_servers/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js")
    
    # Registramos
    await mcp_kernel.register_server(
        name="filesystem",
        command="node",
        args=[node_modules_path, project_root]
    )
    
    # 1. Listar herramientas disponibles
    tools = await mcp_kernel.list_tools("filesystem")
    print(f"\n🛠️ Herramientas encontradas: {[t.name for t in tools]}")
    
    # 2. EJECUTAR UNA HERRAMIENTA (list_directory)
    print("\n📂 Ejecutando 'list_directory' vía MCP...")
    result = await mcp_kernel.call_tool(
        server_name="filesystem",
        tool_name="list_directory",
        arguments={"path": "."} # Path relativo a la raíz permitida
    )
    
    print(f"\n✅ RESULTADO DEL SERVIDOR MCP:\n{result}")

if __name__ == "__main__":
    asyncio.run(test_mcp_real_action())

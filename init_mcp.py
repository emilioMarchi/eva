import os
import asyncio
import sys
from src.core.mcp_kernel import mcp_kernel
from src.agents.toolbox import Tool
from src.agents.tools_registry import _toolbox

async def init_mcp_servers():
    print("🛠️ Inicializando ecosistema MCP de Eva (Inyección Directa)...")
    
    project_root = "D:/Emi/cerebro"
    python_exe = sys.executable  # Usa el python del .venv actual
    
    servers = {
        "filesystem": ["node", os.path.join(project_root, "tools/mcp_servers/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js"), project_root],
        "fetch": [python_exe, os.path.join(project_root, "tools/mcp_servers/fetch_server.py")],
        "environment": [python_exe, os.path.join(project_root, "tools/mcp_servers/environment_server.py")],
        "system": [python_exe, os.path.join(project_root, "tools/mcp_servers/system_server.py")],
        "gui": [python_exe, os.path.join(project_root, "tools/mcp_servers/gui_server.py")],
        "browser": [python_exe, os.path.join(project_root, "tools/mcp_servers/browser_server.py")]
    }
    
    for name, cmd_args in servers.items():
        cmd = cmd_args[0]
        args = cmd_args[1:]
        
        await mcp_kernel.register_server(name=name, command=cmd, args=args)
        
        # Espera de estabilidad para servidores Python (que tardan más en arrancar)
        if "python" in os.path.basename(cmd).lower():
            await asyncio.sleep(2)
        
        # Inyectar herramientas al toolbox nativo
        tools = await mcp_kernel.list_tools(name)
        if not tools:
            print(f"   ⚠️ No se pudieron obtener herramientas para {name}")
            continue

        for t in tools:
            def create_wrapper(server_n, tool_n):
                async def wrapper(**kwargs):
                    return await mcp_kernel.call_tool(server_n, tool_n, kwargs)
                return wrapper

            # inputSchema es el schema JSON real del servidor MCP.
            # Usarlo garantiza que el LLM recibe los parámetros correctos (ej: source/destination para move_file).
            raw_schema = getattr(t, "inputSchema", None)
            schema_dict = raw_schema.model_dump() if hasattr(raw_schema, "model_dump") else (raw_schema if isinstance(raw_schema, dict) else None)

            _toolbox.register(Tool(
                name=t.name,
                func=create_wrapper(name, t.name),
                description=t.description or f"MCP Tool: {t.name}",
                source=name,
                input_schema=schema_dict
            ))
            print(f"   + Tool inyectada: {t.name} (de {name})")

if __name__ == "__main__":
    asyncio.run(init_mcp_servers())

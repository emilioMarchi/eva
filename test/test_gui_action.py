
import asyncio
import os
import sys
from src.core.mcp_kernel import mcp_kernel

async def test_gui_vision():
    print("🧪 Test de Acción MCP: GUI (Visualización Robusta)")
    
    project_root = "D:/Emi/cerebro"
    python_exe = sys.executable
    gui_path = os.path.join(project_root, "tools/mcp_servers/gui_server.py")
    
    # 1. Registrar servidor
    await mcp_kernel.register_server(name="gui", command=python_exe, args=[gui_path])
    
    # 2. Capturar pantalla
    print("👁️ Eva tomando captura...")
    result = await mcp_kernel.call_tool(
        server_name="gui", 
        tool_name="capture_screen", 
        arguments={"save_path": "test_capture.png"}
    )
    
    # El resultado es una lista de TextContent, el texto es la ruta
    if isinstance(result, list) and len(result) > 0:
        file_path = result[0].text
        print(f"✅ Captura guardada en: {file_path}")
        # Abrir imagen de forma robusta
        os.startfile(file_path)
    else:
        print(f"❌ Error en captura: {result}")

if __name__ == "__main__":
    asyncio.run(test_gui_vision())


import asyncio
import os
import sys
from src.core.mcp_kernel import mcp_kernel

async def test_complete_system_mcp():
    print("🧪 Test de Acción MCP: EvaOS System Control (FULL REPORT)")
    
    project_root = "D:/Emi/cerebro"
    python_exe = sys.executable
    system_path = os.path.join(project_root, "tools/mcp_servers/system_server.py")
    
    # 1. Registro del servidor
    await mcp_kernel.register_server(name="system", command=python_exe, args=[system_path])
    
    # 2. PROBAR REPORTE COMPLETO (Consolida Hardware, Uso, Red y Discos)
    print("\n📊 Generando Reporte de Sistema Completo...")
    report = await mcp_kernel.call_tool(
        server_name="system",
        tool_name="get_system_report",
        arguments={}
    )
    if isinstance(report, list) and len(report) > 0:
        print(f"✅ REPORTE RECIBIDO:\n{report[0].text}")

    # 3. PROBAR TOP PROCESOS (Con RAM incluida)
    print("\n🔍 Consultando procesos activos (CPU + RAM)...")
    processes = await mcp_kernel.call_tool(
        server_name="system",
        tool_name="get_top_processes",
        arguments={"count": 5}
    )
    if isinstance(processes, list) and len(processes) > 0:
        print(f"✅ Procesos:\n{processes[0].text}")

if __name__ == "__main__":
    asyncio.run(test_complete_system_mcp())

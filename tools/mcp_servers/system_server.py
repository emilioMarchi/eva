
import os
import psutil
import platform
import subprocess
import socket
import win32gui
import win32process
from datetime import datetime
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("SystemServer")

# --- RECURSOS ---

@mcp.resource("system://info")
def get_system_info() -> str:
    """Hardware, SO y Usuario."""
    return f"""
    SISTEMA OPERATIVO: {platform.system()} {platform.release()}
    VERSION: {platform.version()}
    ARQUITECTURA: {platform.machine()}
    PROCESADOR: {platform.processor()}
    RAM TOTAL: {round(psutil.virtual_memory().total / (1024**3), 2)} GB
    USUARIO ACTUAL: {os.getlogin()}
    NOMBRE DEL NODO: {platform.node()}
    FECHA BOOT: {datetime.fromtimestamp(psutil.boot_time()).strftime('%Y-%m-%d %H:%M:%S')}
    """

@mcp.resource("system://usage")
def get_system_usage() -> str:
    """Métricas de uso de recursos en tiempo real."""
    mem = psutil.virtual_memory()
    cpu = psutil.cpu_percent(interval=0.1)
    disk = psutil.disk_usage('/')
    battery = psutil.sensors_battery()
    bat_str = f"{battery.percent}% ({'Cargando' if battery.power_plugged else 'Descargando'})" if battery else "No detectada"
    
    return f"""
    CPU: {cpu}%
    RAM: {mem.percent}% (Usado: {round(mem.used / (1024**3), 2)} GB)
    DISCO RAÍZ: {disk.percent}% (Libre: {round(disk.free / (1024**3), 2)} GB)
    BATERÍA: {bat_str}
    """

# --- HERRAMIENTAS ---

@mcp.tool()
def get_open_windows() -> str:
    """
    Lista los títulos de todas las ventanas visibles actualmente en el escritorio.
    Permite a Eva saber qué aplicaciones tiene abiertas el usuario.
    """
    def enum_handler(hwnd, windows):
        if win32gui.IsWindowVisible(hwnd):
            title = win32gui.GetWindowText(hwnd)
            if title:
                # Intentamos obtener el nombre del proceso para mayor contexto
                try:
                    _, pid = win32process.GetWindowThreadProcessId(hwnd)
                    proc = psutil.Process(pid)
                    windows.append(f"- [{proc.name().upper()}] {title}")
                except:
                    windows.append(f"- {title}")
    
    windows = []
    win32gui.EnumWindows(enum_handler, windows)
    # Eliminamos duplicados y ordenamos
    unique_windows = sorted(list(set(windows)))
    return "VENTANAS ACTIVAS:\n" + "\n".join(unique_windows) if unique_windows else "No hay ventanas visibles."

@mcp.tool()
def run_shell_command(command: str) -> str:
    """Ejecuta comandos en PowerShell."""
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", command],
            capture_output=True, text=True, timeout=30.0
        )
        output = result.stdout if result.stdout else result.stderr
        return f"Exit Code: {result.returncode}\n\nOutput:\n{output}"
    except Exception as e:
        return f"Error: {str(e)}"

@mcp.tool()
def get_system_report() -> str:
    """Reporte total incluyendo ventanas abiertas."""
    info = get_system_info()
    usage = get_system_usage()
    windows = get_open_windows()
    return f"=== REPORTE DE SISTEMA ===\n{info}\n{usage}\n\n{windows}"

if __name__ == "__main__":
    mcp.run()

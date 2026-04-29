import os
import asyncio
import subprocess
from typing import Any, Dict, Optional
import unicodedata

import pyautogui
import psutil
import win32con
import win32gui
import win32process
from mcp.server.fastmcp import FastMCP

# Configuramos pyautogui para evitar fallos de seguridad (fail-safe)
pyautogui.FAILSAFE = True

mcp = FastMCP("GUIServer")

APP_ALIASES = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "google chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "notepad": "notepad.exe",
    "bloc de notas": "notepad.exe",
    "explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "powershell": "powershell.exe",
    "cursor": "cursor.exe",
}

LAST_TARGET: Dict[str, Any] = {
    "pid": None,
    "hwnd": None,
    "title": None,
    "command": None,
}


def _resolve_app_command(app_path: str) -> str:
    key = (app_path or "").strip().lower()
    return APP_ALIASES.get(key, app_path)


def _window_enum() -> list[dict[str, Any]]:
    windows: list[dict[str, Any]] = []

    def enum_handler(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            windows.append({"hwnd": hwnd, "pid": pid, "title": title})
        except Exception:
            pass

    win32gui.EnumWindows(enum_handler, None)
    return windows


def _find_window_by_pid(pid: int) -> Optional[dict[str, Any]]:
    for w in _window_enum():
        if w["pid"] == pid:
            return w
    return None


def _find_window_by_title(title_part: str) -> Optional[dict[str, Any]]:
    title_part = (title_part or "").strip().lower()
    if not title_part:
        return None
    for w in _window_enum():
        if title_part in w["title"].lower():
            return w
    return None


def _normalize_text(value: str) -> str:
    """
    Normaliza texto para matching robusto:
    - minúsculas
    - sin acentos/diacríticos
    - trim de espacios extra
    """
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(no_accents.lower().split())


def _find_window_by_title_fuzzy(title_part: str) -> Optional[dict[str, Any]]:
    """
    Busca por coincidencia parcial normalizada (tolerante a acentos/localización).
    """
    needle = _normalize_text(title_part)
    if not needle:
        return None
    for w in _window_enum():
        if needle in _normalize_text(w["title"]):
            return w
    return None


def _focus_hwnd(hwnd: int) -> bool:
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


async def _wait_for_window(pid: int, timeout_seconds: float = 8.0) -> Optional[dict[str, Any]]:
    elapsed = 0.0
    while elapsed < timeout_seconds:
        window = await asyncio.to_thread(_find_window_by_pid, pid)
        if window:
            return window
        await asyncio.sleep(0.25)
        elapsed += 0.25
    return None


def _launch_via_powershell(command: str, args: str = "") -> int:
    """
    Lanza una aplicación usando PowerShell Start-Process -PassThru.
    Esto garantiza un proceso totalmente independiente del Job Object de uvicorn/Python.
    Retorna el PID del proceso lanzado.
    """
    app_arg = command.replace("'", "''")
    ps_args = f" -ArgumentList '{args.replace(chr(39), chr(39)*2)}'" if args.strip() else ""
    ps_cmd = f"(Start-Process '{app_arg}'{ps_args} -PassThru).Id"
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
        capture_output=True, text=True, timeout=10
    )
    pid_str = result.stdout.strip()
    if not pid_str.isdigit():
        raise RuntimeError(f"PowerShell no devolvió PID. stdout={result.stdout!r} stderr={result.stderr!r}")
    return int(pid_str)


@mcp.tool()
async def open_application(app_path: str, args: str = "", wait_for_window: bool = True, timeout_seconds: float = 10.0) -> Dict[str, Any]:
    """
    Abre una aplicación usando PowerShell Start-Process para garantizar
    que el proceso quede totalmente independiente del servidor MCP.
    Retorna el PID real para usarlo en focus_window/type_text.
    """
    try:
        command = _resolve_app_command(app_path)

        pid = await asyncio.to_thread(_launch_via_powershell, command, args)

        # Esperar a que el proceso esté vivo
        await asyncio.sleep(0.5)
        alive = await asyncio.to_thread(psutil.pid_exists, pid)
        if not alive:
            return {
                "success": False,
                "error": f"El proceso para '{app_path}' (PID {pid}) no quedó activo.",
            }

        window_info = None
        if wait_for_window:
            window_info = await _wait_for_window(pid, timeout_seconds=timeout_seconds)
            if window_info:
                await asyncio.to_thread(_focus_hwnd, window_info["hwnd"])

        LAST_TARGET["pid"] = pid
        LAST_TARGET["hwnd"] = window_info["hwnd"] if window_info else None
        LAST_TARGET["title"] = window_info["title"] if window_info else None
        LAST_TARGET["command"] = command

        return {
            "success": True,
            "pid": pid,
            "window_detected": bool(window_info),
            "window_title": window_info["title"] if window_info else None,
            "hint": f"Usa pid={pid} en type_text/focus_window para referirte a esta ventana.",
            "message": f"Aplicación '{app_path}' abierta correctamente.",
        }
    except Exception as e:
        return {"success": False, "error": f"Error abriendo aplicación: {str(e)}"}

@mcp.tool()
async def capture_screen(save_path: str = "last_capture.png") -> str:
    """Toma una captura de pantalla usando PowerShell nativo."""
    # Convertimos la ruta a absoluta para PowerShell
    abs_path = os.path.abspath(save_path)
    powershell_cmd = f"""
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $screen = [System.Windows.Forms.Screen]::PrimaryScreen
    $bitmap = New-Object System.Drawing.Bitmap($screen.Bounds.Width, $screen.Bounds.Height)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.CopyFromScreen($screen.Bounds.X, $screen.Bounds.Y, 0, 0, $bitmap.Size)
    $bitmap.Save('{abs_path}')
    $graphics.Dispose()
    $bitmap.Dispose()
    """
    await asyncio.to_thread(lambda: subprocess.run(["powershell.exe", "-NoProfile", "-Command", powershell_cmd]))
    return abs_path

async def _resolve_target(window_title_contains: str = "", pid: int = 0) -> Optional[Dict[str, Any]]:
    """
    Resuelve la ventana objetivo en orden de prioridad:
    1. Por PID directo (el más confiable, usar cuando se conoce de open_application)
    2. Por título exacto case-insensitive
    3. Por título fuzzy normalizado (sin acentos)
    """
    # 1) PID directo
    if pid and pid > 0:
        target = await asyncio.to_thread(_find_window_by_pid, pid)
        if target:
            return target

    # 2) Título exacto
    if window_title_contains.strip():
        target = await asyncio.to_thread(_find_window_by_title, window_title_contains)
        if target:
            return target
        # 3) Título fuzzy
        target = await asyncio.to_thread(_find_window_by_title_fuzzy, window_title_contains)
        if target:
            return target

    return None


@mcp.tool()
async def focus_window(window_title_contains: str = "", pid: int = 0) -> Dict[str, Any]:
    """
    Enfoca una ventana de escritorio.
    Usar 'pid' (retornado por open_application) para máxima fiabilidad.
    'window_title_contains' como alternativa si no se tiene el PID.
    """
    target = await _resolve_target(window_title_contains, pid)

    if not target:
        return {
            "success": False,
            "error": f"No se encontró ventana (título='{window_title_contains}', pid={pid}).",
        }

    ok = await asyncio.to_thread(_focus_hwnd, target["hwnd"])
    if not ok:
        return {"success": False, "error": "No se pudo traer al frente la ventana objetivo."}

    return {"success": True, "title": target["title"], "pid": target["pid"]}


@mcp.tool()
async def type_text(text: str, target_title: str = "", pid: int = 0, press_enter: bool = False, interval: float = 0.03) -> Dict[str, Any]:
    """
    Escribe texto en la ventana objetivo.
    IMPORTANTE: Pasar 'pid' retornado por open_application para máxima fiabilidad.
    'target_title' como alternativa si no se tiene el PID.
    """
    focus_result = await focus_window(target_title, pid)
    if not focus_result.get("success"):
        return {"success": False, "error": f"No se pudo escribir: {focus_result.get('error')}"}

    await asyncio.sleep(0.1)

    def _type():
        pyautogui.write(text, interval=max(0.0, interval))
        if press_enter:
            pyautogui.press("enter")

    await asyncio.to_thread(_type)
    return {
        "success": True,
        "typed_chars": len(text),
        "target_window": focus_result.get("title"),
        "pressed_enter": press_enter,
    }

@mcp.tool()
async def press_key(key: str, target_title: str = "", pid: int = 0) -> Dict[str, Any]:
    """Presiona una tecla en la ventana objetivo. Usar 'pid' para máxima fiabilidad."""
    focus_result = await focus_window(target_title, pid)
    if not focus_result.get("success"):
        return {"success": False, "error": f"No se pudo presionar tecla: {focus_result.get('error')}"}

    await asyncio.sleep(0.1)
    await asyncio.to_thread(lambda: pyautogui.press(key))
    return {"success": True, "key": key, "target_window": focus_result.get("title")}

@mcp.tool()
async def execute_gui_sequence(steps: list, stop_on_error: bool = True) -> Dict[str, Any]:
    """
    Ejecuta una SECUENCIA de acciones GUI en una sola llamada.
    USAR SIEMPRE para tareas multi-paso (abrir + escribir + guardar, etc.)
    porque mantiene el estado (PID/ventana) entre todos los pasos.

    Pasos disponibles (cada paso es un dict):
      {"action": "open",       "app": "notepad"}
      {"action": "open",       "app": "chrome", "args": "https://google.com"}
      {"action": "focus",      "title": "Bloc de notas"}
      {"action": "focus",      "pid": 12345}
      {"action": "type",       "text": "hola mundo"}
      {"action": "type",       "text": "linea\\n", "press_enter": false}
      {"action": "key",        "key": "enter"}
      {"action": "hotkey",     "keys": ["ctrl", "s"]}
      {"action": "wait",       "seconds": 1.0}
      {"action": "screenshot", "path": "captura.png"}

    Retorna: informe completo de cada paso y estado final.
    """
    session_pid: int = 0
    session_hwnd: Optional[int] = None

    results = []
    total = len(steps)

    for i, step in enumerate(steps):
        step_num = i + 1
        action = (step.get("action") or "").lower().strip()
        step_result: Dict[str, Any] = {"step": step_num, "action": action, "input": step}

        try:
            # ── OPEN ───────────────────────────────────────────────────────────
            if action == "open":
                app = step.get("app", "")
                args = step.get("args", "")
                timeout = float(step.get("timeout_seconds", 10.0))
                r = await open_application(app, args=args, timeout_seconds=timeout)
                if r.get("success"):
                    session_pid = r.get("pid", 0)
                    # Actualizar hwnd si se detectó ventana
                    if r.get("window_detected") and session_pid:
                        winfo = await asyncio.to_thread(_find_window_by_pid, session_pid)
                        if winfo:
                            session_hwnd = winfo["hwnd"]
                step_result.update({"success": r.get("success", False), "detail": r})

            # ── FOCUS ──────────────────────────────────────────────────────────
            elif action == "focus":
                title = step.get("title", "")
                pid = int(step.get("pid", session_pid) or session_pid)
                r = await focus_window(title, pid)
                if r.get("success") and r.get("pid"):
                    session_pid = r["pid"]
                    winfo = await asyncio.to_thread(_find_window_by_pid, session_pid)
                    if winfo:
                        session_hwnd = winfo["hwnd"]
                step_result.update({"success": r.get("success", False), "detail": r})

            # ── TYPE ───────────────────────────────────────────────────────────
            elif action == "type":
                text = step.get("text", "")
                press_enter = bool(step.get("press_enter", False))
                interval = float(step.get("interval", 0.03))
                pid = int(step.get("pid", session_pid) or session_pid)
                title = step.get("title", "")
                r = await type_text(text, target_title=title, pid=pid,
                                    press_enter=press_enter, interval=interval)
                step_result.update({"success": r.get("success", False), "detail": r})

            # ── KEY ────────────────────────────────────────────────────────────
            elif action == "key":
                key = step.get("key", "enter")
                pid = int(step.get("pid", session_pid) or session_pid)
                title = step.get("title", "")
                r = await press_key(key, target_title=title, pid=pid)
                step_result.update({"success": r.get("success", False), "detail": r})

            # ── HOTKEY ─────────────────────────────────────────────────────────
            elif action == "hotkey":
                keys = step.get("keys", [])
                if isinstance(keys, str):
                    keys = [k.strip() for k in keys.split("+")]
                # Focus primero
                if session_pid or step.get("title"):
                    pid = int(step.get("pid", session_pid) or session_pid)
                    title = step.get("title", "")
                    focus_r = await focus_window(title, pid)
                    if not focus_r.get("success") and stop_on_error:
                        step_result.update({"success": False, "detail": focus_r})
                        results.append(step_result)
                        break
                await asyncio.sleep(0.1)
                await asyncio.to_thread(lambda: pyautogui.hotkey(*keys))
                step_result.update({"success": True, "detail": {"keys_pressed": keys}})

            # ── WAIT ───────────────────────────────────────────────────────────
            elif action == "wait":
                secs = float(step.get("seconds", 0.5))
                await asyncio.sleep(secs)
                step_result.update({"success": True, "detail": {"waited_seconds": secs}})

            # ── SCREENSHOT ─────────────────────────────────────────────────────
            elif action == "screenshot":
                path = step.get("path", "sequence_capture.png")
                saved = await capture_screen(path)
                step_result.update({"success": True, "detail": {"saved_to": saved}})

            else:
                step_result.update({
                    "success": False,
                    "detail": {"error": f"Acción desconocida: '{action}'"}
                })

        except Exception as exc:
            step_result.update({"success": False, "detail": {"error": str(exc)}})

        results.append(step_result)

        failed = not step_result.get("success", False)
        if failed and stop_on_error:
            break

    ok_count = sum(1 for r in results if r.get("success"))
    failed_count = len(results) - ok_count
    skipped = total - len(results)

    return {
        "success": failed_count == 0,
        "steps_total": total,
        "steps_executed": len(results),
        "steps_ok": ok_count,
        "steps_failed": failed_count,
        "steps_skipped": skipped,
        "final_pid": session_pid,
        "results": results,
        "summary": (
            f"Secuencia completada: {ok_count}/{total} pasos exitosos."
            if failed_count == 0
            else f"Secuencia fallida en paso {len(results)}: {results[-1].get('detail', {}).get('error', 'error desconocido')}"
        ),
    }


if __name__ == "__main__":
    mcp.run()

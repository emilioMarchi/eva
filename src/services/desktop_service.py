"""
DesktopService — Servicio persistente de automatización de escritorio.

Corre dentro del proceso del servidor (no en subprocesos MCP).
Mantiene un registro de aplicaciones abiertas que persiste entre
llamadas de herramientas y entre turnos de LangGraph.

Las apps se lanzan con PowerShell Start-Process (o wmic como fallback)
para garantizar procesos completamente independientes del Job Object.
"""

import asyncio
import os
import re
import subprocess
import unicodedata
import winreg
from urllib.parse import quote_plus, unquote, urlparse, parse_qs
from urllib.request import Request, urlopen
from html import unescape
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import psutil
import pyautogui
import win32con
import win32gui
import win32process

pyautogui.FAILSAFE = False  # No fallar si el cursor llega a la esquina


# ──────────────────────────────────────────────────────────────────
# Modelo de sesión
# ──────────────────────────────────────────────────────────────────

@dataclass
class AppSession:
    name: str
    pid: int
    window_title: str = ""
    hwnd: int = 0
    opened_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def is_alive(self) -> bool:
        try:
            return psutil.pid_exists(self.pid)
        except Exception:
            return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "pid": self.pid,
            "window_title": self.window_title,
            "hwnd": self.hwnd,
            "alive": self.is_alive(),
            "opened_at": self.opened_at,
        }


# ──────────────────────────────────────────────────────────────────
# Helpers de Win32
# ──────────────────────────────────────────────────────────────────

def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return " ".join(
        ch for ch in nfkd if not unicodedata.combining(ch)
    ).lower().strip()


def _find_window_by_pid(pid: int) -> Tuple[int, str]:
    result = [0, ""]

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return
        try:
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid == pid:
                result[0] = hwnd
                result[1] = title
        except Exception:
            pass

    win32gui.EnumWindows(cb, None)
    return result[0], result[1]


def _find_window_by_title(fragment: str) -> Tuple[int, str]:
    needle = _normalize(fragment)
    result = [0, ""]

    def cb(hwnd, _):
        if result[0]:
            return
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd)
        if needle in _normalize(title):
            result[0] = hwnd
            result[1] = title

    win32gui.EnumWindows(cb, None)
    return result[0], result[1]


def _focus_hwnd(hwnd: int) -> bool:
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _get_foreground_window_title() -> str:
    """Devuelve el título de la ventana en primer plano."""
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return ""
        return win32gui.GetWindowText(hwnd) or ""
    except Exception:
        return ""


def _wait_file_ready(path: str, timeout: float = 3.0, min_size: int = 1) -> Dict[str, Any]:
    """
    Espera a que exista el archivo y tenga tamaño mínimo.
    Retorna detalle de verificación para evitar falsos positivos de guardado.
    """
    target = Path(path)
    import time
    deadline = time.monotonic() + max(0.1, timeout)
    last_error = ""
    while time.monotonic() < deadline:
        try:
            if target.exists():
                size = target.stat().st_size
                if size >= min_size:
                    return {"exists": True, "size": size, "path": str(target)}
        except Exception as exc:
            last_error = str(exc)
        # sleep corto bloqueante porque corre en thread
        time.sleep(0.15)
    return {"exists": target.exists(), "size": (target.stat().st_size if target.exists() else 0), "path": str(target), "error": last_error}


# ──────────────────────────────────────────────────────────────────
# Búsqueda de programas en el sistema
# ──────────────────────────────────────────────────────────────────

def _search_in_registry(program_name: str) -> Optional[str]:
    """Busca en el registro de Windows (App Paths)."""
    search_name = program_name.lower()
    if not search_name.endswith('.exe'):
        search_name += '.exe'
    
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
        )
        try:
            subkey = winreg.OpenKey(key, search_name)
            path, _ = winreg.QueryValueEx(subkey, "")
            winreg.CloseKey(subkey)
            if path and os.path.exists(path):
                return path
        except FileNotFoundError:
            pass
        finally:
            winreg.CloseKey(key)
    except Exception:
        pass
    return None


def _search_in_path(program_name: str) -> Optional[str]:
    """Busca en las rutas del PATH del sistema."""
    search_name = program_name.lower()
    if not search_name.endswith('.exe'):
        search_name += '.exe'
    
    try:
        result = subprocess.run(
            ["where", search_name],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0 and result.stdout.strip():
            path = result.stdout.strip().split('\n')[0]
            if os.path.exists(path):
                return path
    except Exception:
        pass
    return None


def _search_in_common_locations(program_name: str) -> Optional[str]:
    """Busca en ubicaciones comunes de instalación."""
    search_name = program_name.lower()
    
    common_dirs = [
        Path(r"C:\Program Files"),
        Path(r"C:\Program Files (x86)"),
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs")),
    ]
    
    # Patrones comunes para diferentes programas
    patterns = {
        "chrome": ["Google/Chrome/Application/chrome.exe", "Chrome/Application/chrome.exe"],
        "firefox": ["Mozilla Firefox/firefox.exe"],
        "edge": ["Microsoft/Edge/Application/msedge.exe"],
        "vscode": ["Microsoft VS Code/Code.exe"],
        "code": ["Microsoft VS Code/Code.exe"],
    }
    
    search_patterns = patterns.get(search_name, [f"*/{search_name}.exe", f"*/*/{search_name}.exe"])
    
    for base_dir in common_dirs:
        if not base_dir.exists():
            continue
        for pattern in search_patterns:
            matches = list(base_dir.glob(pattern))
            if matches:
                return str(matches[0])
    
    return None


def find_program(program_name: str) -> Optional[str]:
    """
    Busca un programa en el sistema usando múltiples métodos.
    Retorna la ruta completa del ejecutable si lo encuentra.
    """
    # 1. Buscar en el registro de Windows
    path = _search_in_registry(program_name)
    if path:
        return path
    
    # 2. Buscar en PATH
    path = _search_in_path(program_name)
    if path:
        return path
    
    # 3. Buscar en ubicaciones comunes
    path = _search_in_common_locations(program_name)
    if path:
        return path
    
    return None


# ──────────────────────────────────────────────────────────────────
# Servicio principal
# ──────────────────────────────────────────────────────────────────

class DesktopService:
    """
    Singleton persistente que gestiona aplicaciones de escritorio abiertas.
    Estado en memoria: vive mientras el servidor esté corriendo.
    """

    APP_ALIASES: Dict[str, str] = {
        "notepad": "notepad.exe",
        "bloc de notas": "notepad.exe",
        "chrome": "chrome",  # Windows lo buscará en PATH automáticamente
        "google chrome": "chrome",
        "edge": "msedge",  # Windows lo buscará en PATH automáticamente
        "explorer": "explorer.exe",
        "cmd": "cmd.exe",
        "powershell": "powershell.exe",
        "wordpad": "wordpad.exe",
        "paint": "mspaint.exe",
        "calc": "calc.exe",
        "calculadora": "calc.exe",
    }

    def __init__(self):
        self._registry: Dict[str, AppSession] = {}
        self._program_cache: Dict[str, Optional[str]] = {}  # Cache de búsquedas
        self._lock = asyncio.Lock()

    # ── Lanzamiento de procesos ─────────────────────────────────────

    def _resolve_cmd(self, app: str) -> str:
        """
        Resuelve el nombre de una app a su comando ejecutable.
        1. Busca en APP_ALIASES
        2. Busca en cache de programas encontrados
        3. Busca en el sistema y cachea el resultado
        """
        app_lower = app.strip().lower()
        
        # 1. APP_ALIASES
        if app_lower in self.APP_ALIASES:
            return self.APP_ALIASES[app_lower]
        
        # 2. Cache
        if app_lower in self._program_cache:
            cached = self._program_cache[app_lower]
            return cached if cached else app
        
        # 3. Búsqueda en el sistema
        found = find_program(app_lower)
        self._program_cache[app_lower] = found
        return found if found else app

    def _launch_via_powershell(self, command: str, args: str = "") -> int:
        """PowerShell Start-Process — escapa Job Objects en la mayoría de entornos."""
        app_arg = command.replace("'", "''")
        ps_args_str = f" -ArgumentList '{args.replace(chr(39), chr(39)*2)}'" if args.strip() else ""
        ps_cmd = f"(Start-Process '{app_arg}'{ps_args_str} -PassThru).Id"
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
            capture_output=True, text=True, timeout=10,
        )
        pid_str = r.stdout.strip()
        if pid_str.isdigit():
            return int(pid_str)
        
        # Fallback: si la ruta exacta falla, intentar sin ruta (Windows lo busca en PATH)
        if "\\" in command or "/" in command:
            import os
            base = os.path.basename(command)
            ps_cmd_fallback = f"(Start-Process '{base}'{ps_args_str} -PassThru).Id"
            r2 = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd_fallback],
                capture_output=True, text=True, timeout=10,
            )
            pid_str2 = r2.stdout.strip()
            if pid_str2.isdigit():
                return int(pid_str2)
        
        raise RuntimeError(f"PowerShell no devolvió PID: stdout={r.stdout!r} stderr={r.stderr!r}")

    def _launch_via_wmic(self, command: str, args: str = "") -> int:
        """WMIC — fallback que siempre escapa el Job Object."""
        full_cmd = f"{command} {args}".strip()
        r = subprocess.run(
            ["wmic", "process", "call", "create", full_cmd],
            capture_output=True, text=True, timeout=10,
        )
        m = re.search(r"ProcessId\s*=\s*(\d+)", r.stdout)
        if m:
            return int(m.group(1))
        raise RuntimeError(f"WMIC no devolvió PID: stdout={r.stdout!r}")

    def _launch_independent(self, command: str, args: str = "") -> int:
        """Intenta PowerShell primero, luego WMIC."""
        try:
            return self._launch_via_powershell(command, args)
        except Exception:
            return self._launch_via_wmic(command, args)

    # ── Resolución de sesión ────────────────────────────────────────

    async def _resolve_session(
        self, name: str = "", pid: int = 0
    ) -> Optional[AppSession]:
        """Encuentra una sesión activa por nombre o PID."""
        # Por PID directo
        if pid:
            for s in self._registry.values():
                if s.pid == pid and s.is_alive():
                    return s

        # Por nombre exacto o parcial en el registro
        if name:
            key = name.strip().lower()
            for k, s in self._registry.items():
                if (k == key or key in k) and s.is_alive():
                    return s

            # Por título de ventana
            hwnd, title = await asyncio.to_thread(_find_window_by_title, name)
            if hwnd:
                # Intentar asociar con sesión existente
                _, wpid = win32process.GetWindowThreadProcessId(hwnd)
                for s in self._registry.values():
                    if s.pid == wpid:
                        return s
                # Sesión temporal sin registro previo
                return AppSession(name=name, pid=wpid, window_title=title, hwnd=hwnd)

        # Última sesión viva como fallback
        for s in reversed(list(self._registry.values())):
            if s.is_alive():
                return s

        return None

    # ── API pública ─────────────────────────────────────────────────

    async def open_app(self, name: str, args: str = "") -> Dict[str, Any]:
        """Abre una aplicación y la registra en el servicio."""
        cmd = self._resolve_cmd(name)
        try:
            pid = await asyncio.to_thread(self._launch_independent, cmd, args)
        except Exception as e:
            return {"success": False, "error": str(e)}

        # Esperar ventana (hasta 10s)
        session = AppSession(name=name.lower(), pid=pid)
        for _ in range(40):
            await asyncio.sleep(0.25)
            hwnd, title = await asyncio.to_thread(_find_window_by_pid, pid)
            if hwnd:
                session.hwnd = hwnd
                session.window_title = title
                break

        if session.hwnd:
            await asyncio.to_thread(_focus_hwnd, session.hwnd)

        async with self._lock:
            self._registry[name.lower()] = session

        return {
            "success": True,
            "pid": pid,
            "name": name,
            "window_detected": bool(session.hwnd),
            "window_title": session.window_title,
            "message": f"'{name}' abierta y registrada (PID {pid}).",
        }

    async def focus(self, name: str = "", pid: int = 0) -> Dict[str, Any]:
        """Enfoca una ventana del registro."""
        session = await self._resolve_session(name, pid)
        if not session:
            return {"success": False, "error": f"No hay sesión activa para '{name or pid}'."}

        # Refrescar HWND
        hwnd, title = await asyncio.to_thread(_find_window_by_pid, session.pid)
        if not hwnd:
            return {"success": False, "error": f"Ventana PID {session.pid} no encontrada."}

        session.hwnd = hwnd
        session.window_title = title
        ok = await asyncio.to_thread(_focus_hwnd, hwnd)
        return {"success": ok, "title": title, "pid": session.pid}

    async def type_text(
        self, text: str, name: str = "", pid: int = 0,
        press_enter: bool = False, interval: float = 0.03,
    ) -> Dict[str, Any]:
        """Escribe texto en la ventana activa."""
        fr = await self.focus(name, pid)
        if not fr["success"]:
            return {"success": False, "error": fr["error"]}
        await asyncio.sleep(0.15)
        await asyncio.to_thread(lambda: pyautogui.write(text, interval=interval))
        if press_enter:
            await asyncio.to_thread(lambda: pyautogui.press("enter"))
        return {"success": True, "typed_chars": len(text), "window": fr.get("title")}

    async def press_key(
        self, key: str, name: str = "", pid: int = 0
    ) -> Dict[str, Any]:
        """Presiona una tecla."""
        fr = await self.focus(name, pid)
        if not fr["success"]:
            return {"success": False, "error": fr["error"]}
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.press(key))
        return {"success": True, "key": key}

    async def hotkey(
        self, keys: List[str], name: str = "", pid: int = 0
    ) -> Dict[str, Any]:
        """Presiona una combinación de teclas (ej. ctrl+s)."""
        fr = await self.focus(name, pid)
        if not fr["success"]:
            return {"success": False, "error": fr["error"]}
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.hotkey(*keys))
        return {"success": True, "keys": keys}

    async def screenshot(self, path: str = "desktop_capture.png") -> Dict[str, Any]:
        """Captura la pantalla."""
        try:
            await asyncio.to_thread(lambda: pyautogui.screenshot(path))
            return {"success": True, "saved_to": path}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def list_apps(self) -> Dict[str, Any]:
        """Lista todas las aplicaciones registradas y su estado actual."""
        alive = {}
        dead = {}
        for name, session in self._registry.items():
            entry = session.to_dict()
            if session.is_alive():
                alive[name] = entry
            else:
                dead[name] = entry
        return {
            "open": alive,
            "closed": dead,
            "total_registered": len(self._registry),
        }

    async def close_app(self, name: str = "", pid: int = 0) -> Dict[str, Any]:
        """Cierra una aplicación registrada."""
        session = await self._resolve_session(name, pid)
        if not session:
            return {"success": False, "error": "Aplicación no encontrada."}
        try:
            proc = psutil.Process(session.pid)
            proc.terminate()
            async with self._lock:
                self._registry.pop(session.name, None)
            return {"success": True, "closed": session.name, "pid": session.pid}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def web_search(
        self,
        target: str,
        query: str = "",
        browser: str = "chrome",
        new_tab: bool = False,
    ) -> Dict[str, Any]:
        """
        Navegación web robusta de alto nivel:
        - Si el navegador no está abierto, lo abre.
        - Si está abierto, lo enfoca y navega en la pestaña actual.
        - Si new_tab=True, abre pestaña nueva antes de navegar.
        """
        target_norm = (target or "").strip().lower()
        q = (query or "").strip()

        if target_norm in ("google", "web", "search"):
            url = f"https://www.google.com/search?q={quote_plus(q)}" if q else "https://www.google.com"
        elif target_norm in ("youtube", "yt"):
            url = f"https://www.youtube.com/results?search_query={quote_plus(q)}" if q else "https://www.youtube.com"
        elif target_norm in ("instagram", "ig"):
            if q.startswith("@"):
                q = q[1:]
            url = f"https://www.instagram.com/{quote_plus(q)}/" if q else "https://www.instagram.com"
        elif target_norm in ("facebook", "fb"):
            if q.startswith("@"):
                q = q[1:]
            url = f"https://www.facebook.com/{quote_plus(q)}" if q else "https://www.facebook.com"
        else:
            return {"success": False, "error": f"target no soportado: '{target}'. Usa google|youtube|instagram|facebook"}

        session = await self._resolve_session(browser, 0)
        opened_now = False
        if not session:
            opened = await self.open_app(browser, url)
            if not opened.get("success"):
                return {"success": False, "error": opened.get("error", "No se pudo abrir navegador")}
            opened_now = True
            await asyncio.sleep(0.8)
        else:
            fr = await self.focus(browser, 0)
            if not fr.get("success"):
                return {"success": False, "error": fr.get("error", "No se pudo enfocar navegador")}
            await asyncio.sleep(0.15)
            if new_tab:
                await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "t"))
                await asyncio.sleep(0.15)
            await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "l"))
            await asyncio.sleep(0.1)
            await asyncio.to_thread(lambda: pyautogui.write(url, interval=0.01))
            await asyncio.sleep(0.1)
            await asyncio.to_thread(lambda: pyautogui.press("enter"))

        await asyncio.sleep(1.2)
        title = await asyncio.to_thread(_get_foreground_window_title)
        return {
            "success": True,
            "browser": browser,
            "target": target_norm,
            "query": q,
            "url": url,
            "opened_now": opened_now,
            "new_tab": bool(new_tab),
            "foreground_title": title,
        }

    async def web_search_links(
        self,
        query: str,
        engine: str = "duckduckgo",
        max_results: int = 5,
    ) -> Dict[str, Any]:
        """
        Devuelve enlaces de búsqueda (título + URL) para que el agente
        pueda elegir explícitamente uno antes de abrirlo en navegador.
        """
        q = (query or "").strip()
        if not q:
            return {"success": False, "error": "query vacía"}
        max_results = max(1, min(int(max_results or 5), 10))

        engine_norm = (engine or "google").strip().lower()
        if engine_norm in ("google", "web", "search"):
            url = f"https://www.google.com/search?q={quote_plus(q)}&num={max_results}"
        elif engine_norm in ("duckduckgo", "ddg"):
            url = f"https://duckduckgo.com/html/?q={quote_plus(q)}"
        else:
            return {"success": False, "error": f"engine no soportado: {engine}"}

        def _fetch() -> str:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(req, timeout=12) as resp:
                return resp.read().decode("utf-8", errors="ignore")

        try:
            html = await asyncio.to_thread(_fetch)
        except Exception as exc:
            return {"success": False, "error": f"No se pudo consultar buscador: {exc}"}

        results: List[Dict[str, Any]] = []
        if engine_norm in ("google", "web", "search"):
            # Extrae anchors /url?q=<destino>&...
            for m in re.finditer(r'href="/url\?q=([^"&]+)[^"]*".*?>(.*?)</a>', html, re.IGNORECASE | re.DOTALL):
                raw_link = unquote(m.group(1))
                if raw_link.startswith("/"):
                    continue
                title_html = m.group(2)
                title = re.sub(r"<[^>]+>", "", title_html).strip()
                title = unescape(re.sub(r"\s+", " ", title))
                if not title or raw_link.startswith("https://webcache.googleusercontent.com"):
                    continue
                results.append({"title": title, "url": raw_link})
                if len(results) >= max_results:
                    break
            # Fallback regex (markup alternativo de Google)
            if not results:
                for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>\s*(.*?)\s*</a>', html, re.IGNORECASE | re.DOTALL):
                    href = unescape(m.group(1))
                    title_html = m.group(2)
                    title = re.sub(r"<[^>]+>", "", title_html).strip()
                    title = unescape(re.sub(r"\s+", " ", title))
                    if not title or "google." in href and "/search?" in href:
                        continue
                    results.append({"title": title, "url": href})
                    if len(results) >= max_results:
                        break
        else:
            # DDG html result links
            for m in re.finditer(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL):
                href = unescape(m.group(1))
                title_html = m.group(2)
                title = re.sub(r"<[^>]+>", "", title_html).strip()
                title = unescape(re.sub(r"\s+", " ", title))
                # ddg redir format: //duckduckgo.com/l/?uddg=<urlencoded>
                if "duckduckgo.com/l/?" in href:
                    try:
                        parsed = urlparse("https:" + href if href.startswith("//") else href)
                        uddg = parse_qs(parsed.query).get("uddg", [""])[0]
                        href = unquote(uddg) if uddg else href
                    except Exception:
                        pass
                if title and href:
                    results.append({"title": title, "url": href})
                if len(results) >= max_results:
                    break

        # Fallback automático: si Google devolvió 0, reintentar con DuckDuckGo
        used_engine = engine_norm
        if not results and engine_norm in ("google", "web", "search"):
            ddg_url = f"https://duckduckgo.com/html/?q={quote_plus(q)}"
            try:
                req = Request(ddg_url, headers={"User-Agent": "Mozilla/5.0"})
                ddg_html = await asyncio.to_thread(
                    lambda: urlopen(req, timeout=12).read().decode("utf-8", errors="ignore")
                )
            except Exception:
                ddg_html = ""
            if ddg_html:
                for m in re.finditer(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', ddg_html, re.IGNORECASE | re.DOTALL):
                    href = unescape(m.group(1))
                    title_html = m.group(2)
                    title = re.sub(r"<[^>]+>", "", title_html).strip()
                    title = unescape(re.sub(r"\s+", " ", title))
                    if "duckduckgo.com/l/?" in href:
                        try:
                            parsed = urlparse("https:" + href if href.startswith("//") else href)
                            uddg = parse_qs(parsed.query).get("uddg", [""])[0]
                            href = unquote(uddg) if uddg else href
                        except Exception:
                            pass
                    if title and href:
                        results.append({"title": title, "url": href})
                    if len(results) >= max_results:
                        break
                if results:
                    used_engine = "duckduckgo"

        return {
            "success": bool(results),
            "engine": used_engine,
            "query": q,
            "count": len(results),
            "results": results,
        }

    async def web_open_result(
        self,
        query: str,
        index: int = 1,
        engine: str = "duckduckgo",
        browser: str = "chrome",
        new_tab: bool = True,
    ) -> Dict[str, Any]:
        """
        Busca enlaces y abre el seleccionado por índice (1-based).
        """
        links = await self.web_search_links(query=query, engine=engine, max_results=max(index, 5))
        if not links.get("success"):
            return links
        items = links.get("results", [])
        if not items or index < 1 or index > len(items):
            return {"success": False, "error": f"Índice inválido: {index}", "available": len(items)}
        chosen = items[index - 1]
        session = await self._resolve_session(browser, 0)
        if not session:
            opened = await self.open_app(browser, chosen["url"])
            if not opened.get("success"):
                return opened
            await asyncio.sleep(0.8)
            title = await asyncio.to_thread(_get_foreground_window_title)
            return {
                "success": True,
                "query": query,
                "engine": engine,
                "selected_index": index,
                "selected": chosen,
                "foreground_title": title,
            }

        fr = await self.focus(browser, 0)
        if not fr.get("success"):
            return {"success": False, "error": fr.get("error", "No se pudo enfocar navegador")}
        if new_tab:
            await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "t"))
            await asyncio.sleep(0.15)
        # Reusar ventana ya enfocada: navegar directo a URL elegida
        await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "l"))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.write(chosen["url"], interval=0.01))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.press("enter"))
        await asyncio.sleep(1.0)
        title = await asyncio.to_thread(_get_foreground_window_title)
        return {
            "success": True,
            "query": query,
            "engine": engine,
            "selected_index": index,
            "selected": chosen,
            "foreground_title": title,
        }

    async def execute_sequence(
        self,
        steps: List[Dict[str, Any]],
        default_app: str = "",
        stop_on_error: bool = True,
    ) -> Dict[str, Any]:
        """
        Ejecuta una secuencia de pasos GUI manteniendo el contexto
        de sesión entre pasos. El servicio es persistente, por lo que
        las apps quedan abiertas después de que la secuencia termina.

        Pasos:
          {"action":"open",      "app":"notepad"}
          {"action":"focus",     "name":"notepad"}
          {"action":"type",      "text":"hola mundo", "name":"notepad"}
          {"action":"key",       "key":"enter",       "name":"notepad"}
          {"action":"hotkey",    "keys":["ctrl","s"], "name":"notepad"}
          {"action":"save_as",   "path":"D:\\ruta\\completa\\archivo.txt", "name":"notepad"}
          {"action":"assert_file_exists", "path":"D:\\ruta\\completa\\archivo.txt", "min_size":1}
          {"action":"wait",      "seconds":1.0}
          {"action":"screenshot","path":"cap.png"}
          {"action":"close",     "name":"notepad"}
        
        IMPORTANTE: Para guardar archivos, usar "save_as" con ruta COMPLETA.
        """
        current_app = default_app
        results: List[Dict[str, Any]] = []
        total = len(steps)

        for i, step in enumerate(steps):
            action = (step.get("action") or "").lower().strip()
            sr: Dict[str, Any] = {"step": i + 1, "action": action}
            target_app = (step.get("name") or step.get("app") or current_app or "").strip()
            target_pid = int(step.get("pid", 0))

            try:
                if action == "open":
                    app = step.get("app", "")
                    args = step.get("args", "")
                    r = await self.open_app(app, args)
                    if r["success"]:
                        current_app = app
                    sr.update({"success": r["success"], "detail": r})

                elif action == "focus":
                    r = await self.focus(target_app, target_pid)
                    sr.update({"success": r["success"], "detail": r})

                elif action == "type":
                    r = await self.type_text(
                        text=step.get("text", ""),
                        name=target_app,
                        pid=target_pid,
                        press_enter=bool(step.get("press_enter", False)),
                        interval=float(step.get("interval", 0.03)),
                    )
                    sr.update({"success": r["success"], "detail": r})

                elif action == "key":
                    r = await self.press_key(
                        key=step.get("key", "enter"),
                        name=target_app,
                        pid=target_pid,
                    )
                    sr.update({"success": r["success"], "detail": r})

                elif action == "hotkey":
                    keys = step.get("keys", [])
                    if isinstance(keys, str):
                        keys = [k.strip() for k in keys.split("+")]
                    r = await self.hotkey(
                        keys=keys,
                        name=target_app,
                        pid=target_pid,
                    )
                    sr.update({"success": r["success"], "detail": r})

                elif action == "save_as":
                    # Acción específica: Ctrl+S + esperar diálogo + escribir ruta completa + Enter
                    r1 = await self.hotkey(keys=["ctrl", "s"], name=target_app, pid=target_pid)
                    if not r1["success"]:
                        sr.update({"success": False, "detail": r1})
                    else:
                        await asyncio.sleep(float(step.get("wait_dialog", 0.8)))
                        full_path = step.get("path", "")
                        if full_path:
                            await asyncio.to_thread(lambda: pyautogui.write(full_path, interval=0.03))
                            await asyncio.sleep(0.3)
                            await asyncio.to_thread(lambda: pyautogui.press("enter"))
                            await asyncio.sleep(float(step.get("wait_after_enter", 0.5)))
                            # Verificación real en filesystem (evita reportar éxito falso)
                            verify_timeout = float(step.get("verify_timeout", 3.0))
                            min_size = int(step.get("min_size", 1))
                            verification = await asyncio.to_thread(
                                _wait_file_ready, full_path, verify_timeout, min_size
                            )
                            sr.update({
                                "success": bool(verification.get("exists")) and verification.get("size", 0) >= min_size,
                                "detail": {
                                    "saved_to": full_path,
                                    "verification": verification,
                                },
                            })
                        else:
                            sr.update({"success": False, "detail": {"error": "save_as requiere 'path' con ruta completa"}})

                elif action == "assert_file_exists":
                    full_path = str(step.get("path", "")).strip()
                    if not full_path:
                        sr.update({"success": False, "detail": {"error": "assert_file_exists requiere 'path'"}})
                    else:
                        verify_timeout = float(step.get("verify_timeout", 2.0))
                        min_size = int(step.get("min_size", 1))
                        verification = await asyncio.to_thread(
                            _wait_file_ready, full_path, verify_timeout, min_size
                        )
                        ok = bool(verification.get("exists")) and verification.get("size", 0) >= min_size
                        sr.update({
                            "success": ok,
                            "detail": {
                                "path": full_path,
                                "verification": verification,
                                "message": "Archivo verificado en disco." if ok else "No se pudo verificar archivo guardado.",
                            },
                        })

                elif action == "assert_foreground_contains":
                    expected = str(step.get("text", "")).strip()
                    title = await asyncio.to_thread(_get_foreground_window_title)
                    ok = bool(expected) and (_normalize(expected) in _normalize(title))
                    sr.update({
                        "success": ok,
                        "detail": {
                            "expected": expected,
                            "foreground_title": title,
                            "message": "Foreground OK" if ok else "La ventana activa no coincide con lo esperado.",
                        },
                    })

                elif action == "wait":
                    secs = float(step.get("seconds", 0.5))
                    await asyncio.sleep(secs)
                    sr.update({"success": True, "waited": secs})

                elif action == "screenshot":
                    r = await self.screenshot(step.get("path", "capture.png"))
                    sr.update({"success": r["success"], "detail": r})

                elif action == "close":
                    r = await self.close_app(
                        name=target_app,
                        pid=target_pid,
                    )
                    sr.update({"success": r["success"], "detail": r})

                else:
                    sr.update({
                        "success": False,
                        "detail": {"error": f"Acción desconocida: '{action}'"},
                    })

            except Exception as exc:
                sr.update({"success": False, "detail": {"error": str(exc)}})

            results.append(sr)
            if not sr.get("success") and stop_on_error:
                break

        ok = sum(1 for r in results if r.get("success"))
        failed = len(results) - ok
        return {
            "success": failed == 0,
            "steps_total": total,
            "steps_executed": len(results),
            "steps_ok": ok,
            "steps_failed": failed,
            "steps_skipped": total - len(results),
            "open_apps": list(self._registry.keys()),
            "results": results,
            "summary": (
                f"Secuencia OK: {ok}/{total} pasos."
                if failed == 0
                else f"Falló en paso {len(results)}: "
                     f"{results[-1].get('detail', {}).get('error', 'error desconocido')}"
            ),
        }

    async def find_program_path(self, program_name: str) -> Dict[str, Any]:
        """
        Busca un programa en el sistema y retorna su ruta completa.
        Usa cache para evitar búsquedas repetidas.
        
        Returns:
            {
                "found": bool,
                "program": str,
                "path": Optional[str],
                "source": str  # "alias", "cache", "registry", "path", "common_locations", "not_found"
            }
        """
        app_lower = program_name.strip().lower()
        
        # 1. APP_ALIASES
        if app_lower in self.APP_ALIASES:
            return {
                "found": True,
                "program": program_name,
                "path": self.APP_ALIASES[app_lower],
                "source": "alias"
            }
        
        # 2. Cache
        if app_lower in self._program_cache:
            cached = self._program_cache[app_lower]
            if cached:
                return {
                    "found": True,
                    "program": program_name,
                    "path": cached,
                    "source": "cache"
                }
        
        # 3. Búsqueda en el sistema (con detalles de dónde se encontró)
        # Registro
        path = _search_in_registry(app_lower)
        if path:
            self._program_cache[app_lower] = path
            return {
                "found": True,
                "program": program_name,
                "path": path,
                "source": "registry"
            }
        
        # PATH
        path = _search_in_path(app_lower)
        if path:
            self._program_cache[app_lower] = path
            return {
                "found": True,
                "program": program_name,
                "path": path,
                "source": "path"
            }
        
        # Ubicaciones comunes
        path = _search_in_common_locations(app_lower)
        if path:
            self._program_cache[app_lower] = path
            return {
                "found": True,
                "program": program_name,
                "path": path,
                "source": "common_locations"
            }
        
        # No encontrado
        self._program_cache[app_lower] = None
        return {
            "found": False,
            "program": program_name,
            "path": None,
            "source": "not_found"
        }


# Singleton global — compartido por todo el servidor
desktop_service = DesktopService()

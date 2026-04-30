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
from typing import Any, Callable, Dict, List, Optional, Tuple

import psutil
import pyautogui
import win32con
import win32gui
import win32process

pyautogui.FAILSAFE = False  # No fallar si el cursor llega a la esquina

MAX_WEB_RESULTS = 20
# Evita que un solo dominio llene toda la lista (p. ej. directorios masivos en RSS).
MAX_RESULTS_PER_HOST_WEB = 2
# Tras llenar con diversidad, permite más URLs del mismo host si faltan slots.
WEB_SEARCH_RELAXED_PER_HOST_CAP = 6
WEB_SEARCH_DIVERSIFY_POOL_MULT = 12
WEB_SEARCH_DIVERSIFY_POOL_MIN = 48
# Relevancia mínima para mezclar dominios en búsqueda legal (TLD no local).
LEGAL_DIVERSIFY_FILL_MIN_SCORE = 6
# Sitios .ar a menudo tienen título corto sin la keyword «abogado»; no los tiremos.
LEGAL_DIVERSIFY_LOCAL_AR_MIN_SCORE = 2

DEFAULT_WEB_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
}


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
# Búsqueda web: expansión de queries y RSS (fallback SERP)
# ──────────────────────────────────────────────────────────────────


def _legal_search_intent(query: str) -> bool:
    ql = (query or "").lower()
    return any(
        x in ql
        for x in (
            "abog",
            "jurid",
            "juríd",
            "bufet",
            "bufete",
            "estudio jur",
            "despacho",
            "litig",
            "demanda",
            "notarial",
        )
    )


_JUNK_SNIPPETS_LEGAL = (
    "dle.rae.es",
    "rae.es/",
    "unicen.edu.ar/content/estudios-de-grado",
    "argentina.gob.ar/educacion",
    "tecnicas-de-estudio",
    "diccionario de la lengua española",
    "| definición |",
)


def _is_junk_legal_result(title: str, url: str) -> bool:
    hay = f"{title} {url}".lower()
    return any(j in hay for j in _JUNK_SNIPPETS_LEGAL)


def _expanded_search_queries(query: str) -> List[str]:
    q = (query or "").strip()
    if not q:
        return []
    low = q.lower()
    variants = [q]
    if _legal_search_intent(q):
        variants.extend(
            [
                f"{q} abogados",
                f"bufete abogados {q}",
                f"abogados {q}",
            ]
        )
        if "santa fe" in low:
            variants.extend(
                [
                    '"estudio jurídico" Santa Fe abogados',
                    "estudio jurídico Santa Fe Argentina",
                    "bufete abogados Santa Fe Argentina",
                    "despacho jurídico Santa Fe",
                ]
            )
    seen: set[str] = set()
    out: List[str] = []
    for v in variants:
        v = re.sub(r"\s+", " ", v.strip())
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def _legal_result_score(title: str, url: str, query: str) -> int:
    if _is_junk_legal_result(title, url):
        return -100
    hay = f"{title} {url}".lower()
    ql = (query or "").lower()
    score = 0
    host = _normalized_hostname(url)
    if host:
        for noise in (
            "reddit.com",
            "youtube.com",
            "wordreference.com",
            "facebook.com",
            "instagram.com",
            "pinterest.com",
            "tiktok.com",
            "quora.com",
        ):
            if host == noise or host.endswith("." + noise):
                score -= 42
                break
    if any(x in hay for x in ("abog", "jurid", "juríd", "bufet", "despacho", "lex", "law ", "asesor")):
        score += 14
    if "estudio" in hay and ("jur" in hay or "legal" in hay):
        score += 10
    if "santa fe" in ql and "santa fe" in hay:
        score += 10
    elif "rosario" in ql and "rosario" in hay:
        score += 8
    if ".edu.ar" in hay and "abog" not in hay:
        score -= 15
    if "arquitectura" in hay or "diseño de mobiliario" in hay:
        score -= 20
    for word in re.split(r"\W+", ql):
        if len(word) >= 4 and word in hay:
            score += 2
    return score


def _extract_bing_rss_items(xml_text: str, limit: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    pattern = re.compile(
        r"<item>\s*<title>(.*?)</title>\s*<link>(.*?)</link>",
        re.IGNORECASE | re.DOTALL,
    )
    for m in pattern.finditer(xml_text or ""):
        title = unescape(re.sub(r"\s+", " ", m.group(1))).strip()
        link = unescape(m.group(2)).strip()
        if title and link.startswith("http"):
            results.append({"title": title, "url": link})
        if len(results) >= limit:
            break
    return results


def _bing_rss_fetch_sync(query: str, rss_item_cap: int) -> List[Dict[str, str]]:
    q_enc = quote_plus(query)
    rss_url = f"https://www.bing.com/search?q={q_enc}&format=rss&count={rss_item_cap}"
    try:
        req = Request(rss_url, headers=DEFAULT_WEB_HEADERS)
        with urlopen(req, timeout=14) as resp:
            xml_text = resp.read().decode("utf-8", errors="ignore")
        return _extract_bing_rss_items(xml_text, rss_item_cap)
    except Exception:
        return []


def _dedupe_web_results(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for r in items:
        u = (r.get("url") or "").strip()
        if not u or u in seen:
            continue
        seen.add(u)
        out.append(r)
    return out


def _normalized_hostname(url: str) -> str:
    try:
        h = (urlparse(url).netloc or "").strip().lower()
        if h.startswith("www."):
            return h[4:]
        return h
    except Exception:
        return ""


def _diversify_web_results(
    items: List[Dict[str, Any]],
    max_results: int,
    per_host: int = MAX_RESULTS_PER_HOST_WEB,
    eligible: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> List[Dict[str, Any]]:
    """
    Recorre `items` en orden de prioridad y arma hasta `max_results` entradas sin
    repetir URL y sin pasar de `per_host` URLs por hostname (anti-spam por dominio).
    Si `eligible` está definido, solo considera ítems que lo cumplan.
    """
    if max_results <= 0:
        return []
    if per_host <= 0:
        base = [dict(r) for r in items[:max_results]]
        if eligible:
            base = [r for r in base if eligible(r)]
        return base[:max_results]
    seen_urls: set[str] = set()
    host_counts: Dict[str, int] = {}
    out: List[Dict[str, Any]] = []

    def try_add_with_limit(r: Dict[str, Any], host_limit: int) -> bool:
        u = (r.get("url") or "").strip()
        if not u or u in seen_urls:
            return False
        host = _normalized_hostname(u)
        if host and host_counts.get(host, 0) >= host_limit:
            return False
        seen_urls.add(u)
        if host:
            host_counts[host] = host_counts.get(host, 0) + 1
        out.append(dict(r))
        return True

    for r in items:
        if len(out) >= max_results:
            break
        if eligible is not None and not eligible(r):
            continue
        try_add_with_limit(r, per_host)

    relaxed = max(per_host, min(WEB_SEARCH_RELAXED_PER_HOST_CAP, max_results))
    if len(out) < max_results and relaxed > per_host:
        for r in items:
            if len(out) >= max_results:
                break
            if eligible is not None and not eligible(r):
                continue
            try_add_with_limit(r, relaxed)

    return out


def _weak_legal_results(items: List[Dict[str, Any]], query: str, max_results: int) -> bool:
    if not items:
        return True
    strong = sum(
        1
        for r in items
        if _legal_result_score(r.get("title", ""), r.get("url", ""), query) >= 10
    )
    need = max(2, min(4, max(2, max_results // 2)))
    return strong < need


def _unique_hostname_count(items: List[Dict[str, Any]]) -> int:
    hosts: set[str] = set()
    for r in items:
        h = _normalized_hostname(r.get("url") or "")
        if h:
            hosts.add(h)
    return len(hosts)


def _parse_bing_algo_from_html(html: str, limit: int) -> List[Dict[str, Any]]:
    """Enlaces orgánicos Bing (bloques b_algo), más cercanos a un SERP real que el RSS."""
    results: List[Dict[str, Any]] = []
    for m in re.finditer(
        r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        html or "",
        re.IGNORECASE | re.DOTALL,
    ):
        href = unescape(m.group(1))
        title_html = m.group(2)
        title = re.sub(r"<[^>]+>", "", title_html).strip()
        title = unescape(re.sub(r"\s+", " ", title))
        if title and href.startswith("http"):
            results.append({"title": title, "url": href})
        if len(results) >= limit:
            break
    return results


def _parse_ddg_html_result_links(html: str, limit: int) -> List[Dict[str, Any]]:
    """DDG HTML / lite: anclas result__a con redirección uddg."""
    results: List[Dict[str, Any]] = []
    for m in re.finditer(
        r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
        html or "",
        re.IGNORECASE | re.DOTALL,
    ):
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
            host = _normalized_hostname(href)
            if host.endswith("duckduckgo.com"):
                continue
            results.append({"title": title, "url": href})
        if len(results) >= limit:
            break
    return results


def _parse_startpage_results(html: str, limit: int) -> List[Dict[str, Any]]:
    """Startpage devuelve SERP HTML con proxies Google/Bing; suele funcionar sin JS."""
    results: List[Dict[str, Any]] = []
    pat = re.compile(
        r'href="(https?://[^"]+)"[^>]*data-testid="gl-title-link"[^>]*>.*?<h2[^>]*>(.*?)</h2>',
        re.IGNORECASE | re.DOTALL,
    )
    for m in pat.finditer(html or ""):
        href = unescape(m.group(1))
        title_html = m.group(2)
        title = re.sub(r"<[^>]+>", "", title_html).strip()
        title = unescape(re.sub(r"\s+", " ", title))
        if title and href.startswith("http"):
            results.append({"title": title, "url": href})
        if len(results) >= limit:
            break
    return results


def _startpage_fetch_html_sync(query: str) -> str:
    """Descarga el HTML de resultados Startpage (es-AR)."""
    sp_url = f"https://www.startpage.com/sp/search?language=spanish&query={quote_plus(query)}"
    sp_headers = dict(DEFAULT_WEB_HEADERS)
    sp_headers["Referer"] = "https://www.startpage.com/"
    req = Request(sp_url, headers=sp_headers)
    with urlopen(req, timeout=14) as resp:
        return resp.read().decode("utf-8", errors="ignore")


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

    def _resolve_browser_exe(self, browser: str) -> Optional[str]:
        """Ruta al ejecutable del navegador (Chrome/Edge) para abrir URLs sin pyautogui."""
        b = (browser or "chrome").strip().lower()
        if b in ("chrome", "google chrome"):
            return find_program("chrome")
        if b in ("edge", "microsoft edge", "msedge"):
            p = find_program("msedge")
            return p or _search_in_common_locations("edge")
        cand = self._resolve_cmd(b)
        if isinstance(cand, str) and cand.lower().endswith(".exe") and os.path.isfile(cand):
            return cand
        fp = find_program(b.replace(".exe", ""))
        return fp if fp and str(fp).lower().endswith(".exe") else None

    def _spawn_browser_with_url(self, browser: str, url: str) -> bool:
        """
        Abre una URL pasándola como argumento al .exe del navegador.
        Evita pyautogui.write(): con teclado ES-LATAM ':' y '/' no coinciden con US-QWERTY
        y Chrome termina buscando en Google texto tipo https^^çç...
        """
        exe = self._resolve_browser_exe(browser)
        if not exe or not os.path.isfile(exe):
            return False
        try:
            cf = 0
            if os.name == "nt":
                cf = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            subprocess.Popen([exe, url], close_fds=False, creationflags=cf)
            return True
        except Exception:
            return False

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
            # Fallback para entornos donde pyautogui/pyscreeze no está completo.
            try:
                from PIL import ImageGrab  # lazy import
                await asyncio.to_thread(lambda: ImageGrab.grab().save(path))
                return {"success": True, "saved_to": path, "fallback": "PIL.ImageGrab"}
            except Exception as e2:
                return {"success": False, "error": f"{str(e)} | fallback_failed: {str(e2)}"}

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
        via = "subprocess"
        if self._spawn_browser_with_url(browser, url):
            opened_now = not bool(session)
            await asyncio.sleep(1.2)
        elif not session:
            opened = await self.open_app(browser, url)
            if not opened.get("success"):
                return {"success": False, "error": opened.get("error", "No se pudo abrir navegador")}
            opened_now = True
            via = "open_app"
            await asyncio.sleep(0.8)
            await asyncio.sleep(1.2)
        else:
            via = "pyautogui_fallback"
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
            "opened_via": via,
        }

    async def web_search_links(
        self,
        query: str,
        engine: str = "duckduckgo",
        max_results: int = 5,
        prefer_html_serp: bool = True,
    ) -> Dict[str, Any]:
        """
        Devuelve enlaces de búsqueda (título + URL) para que el agente
        pueda elegir explícitamente uno antes de abrirlo en navegador.

        SERP principal: **Startpage** (HTML estable vía urllib). Los valores ``engine``
        ``google``, ``duckduckgo``, ``bing`` o ``startpage`` solo se registran como
        preferencia del llamador; la red real es siempre Startpage primero.
        Si no hay enlaces, se usa RSS Bing. ``prefer_html_serp`` controla la mezcla HTML
        Bing extra solo cuando el resultado base vino de ``bing-rss``, y el RSS legal expandido.
        """
        q = (query or "").strip()
        if not q:
            return {"success": False, "error": "query vacía"}
        max_results = max(1, min(int(max_results or 5), MAX_WEB_RESULTS))

        engine_norm = (engine or "duckduckgo").strip().lower()
        if engine_norm not in ("google", "web", "search", "duckduckgo", "ddg", "bing", "startpage"):
            return {"success": False, "error": f"engine no soportado: {engine}"}

        try:
            html = await asyncio.to_thread(_startpage_fetch_html_sync, q)
        except Exception as exc:
            return {"success": False, "error": f"No se pudo consultar Startpage: {exc}"}

        html_l = html.lower()
        block_markers = [
            "captcha",
            "unusual traffic",
            "access denied",
            "verify you are human",
            "detected unusual",
            "support.google.com/websearch",
        ]
        block_reason = next((m for m in block_markers if m in html_l), "")

        results: List[Dict[str, Any]] = _parse_startpage_results(html, max_results)
        used_engine = "startpage"

        if not results:
            rss_cap = min(50, max(max_results * 4, 28))
            rss_items = await asyncio.to_thread(_bing_rss_fetch_sync, q, rss_cap)
            if rss_items:
                results.extend(rss_items[:max_results])
                used_engine = "bing-rss"
        if not results:
            seen = set()
            for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', html, re.IGNORECASE | re.DOTALL):
                href = unescape(m.group(1)).strip()
                title_html = m.group(2)
                title = re.sub(r"<[^>]+>", "", title_html).strip()
                title = unescape(re.sub(r"\s+", " ", title))
                href_l = href.lower()
                if (
                    not href
                    or href in seen
                    or len(title) < 3
                    or "google.com/search" in href_l
                    or "support.google.com" in href_l
                    or "duckduckgo.com" in href_l
                    or "bing.com/search" in href_l
                ):
                    continue
                seen.add(href)
                results.append({"title": title, "url": href})
                if len(results) >= max_results:
                    break

        legal = _legal_search_intent(q)
        # Solo intentar HTML Bing cuando el pool ya es RSS (Startpage ya cubrió el SERP principal).
        if prefer_html_serp and results and str(used_engine).startswith("bing-rss"):
            bing_blend_url = f"https://www.bing.com/search?q={quote_plus(q)}&count={max_results}"
            try:
                req_bb = Request(bing_blend_url, headers=DEFAULT_WEB_HEADERS)
                bing_blend_html = await asyncio.to_thread(
                    lambda: urlopen(req_bb, timeout=12).read().decode("utf-8", errors="ignore")
                )
            except Exception:
                bing_blend_html = ""
            extra_bi = _parse_bing_algo_from_html(
                bing_blend_html,
                max(max_results * 4, 24),
            )
            if extra_bi:
                merged_bi = _dedupe_web_results(extra_bi + [dict(r) for r in results])
                pool_keep = max(
                    max_results * WEB_SEARCH_DIVERSIFY_POOL_MULT,
                    WEB_SEARCH_DIVERSIFY_POOL_MIN,
                )
                results = merged_bi[: min(len(merged_bi), pool_keep)]
                used_engine = f"{used_engine}+bing-html"

        rss_cap = min(50, max(max_results * 4, 28))
        if legal:
            junk_all = bool(results) and all(
                _is_junk_legal_result(r.get("title", ""), r.get("url", "")) for r in results
            )
            weak = _weak_legal_results(results, q, max_results) if results else True
            uniq = _unique_hostname_count(results) if results else 0
            if prefer_html_serp:
                use_expanded_rss = (
                    not results
                    or junk_all
                    or len(results) < max(4, max(1, max_results // 3))
                    or (weak and uniq <= 1)
                )
            else:
                use_expanded_rss = not results or len(results) < max_results or weak or junk_all

            if use_expanded_rss:
                merged_list: List[Dict[str, Any]] = [dict(r) for r in results]
                for vq in _expanded_search_queries(q):
                    extra = await asyncio.to_thread(_bing_rss_fetch_sync, vq, rss_cap)
                    merged_list.extend(extra)
                merged_list = _dedupe_web_results(merged_list)
                merged_list.sort(
                    key=lambda r: _legal_result_score(r.get("title", ""), r.get("url", ""), q),
                    reverse=True,
                )
                kept = [
                    r
                    for r in merged_list
                    if _legal_result_score(r.get("title", ""), r.get("url", ""), q) > -80
                ]
                pick = kept if kept else merged_list
                if pick:
                    pool_n = min(
                        len(pick),
                        max(max_results * WEB_SEARCH_DIVERSIFY_POOL_MULT, WEB_SEARCH_DIVERSIFY_POOL_MIN),
                    )
                    results = pick[:pool_n]
                    used_engine = "bing-rss-multi"
            elif len(results) < max_results:
                extra_top = await asyncio.to_thread(_bing_rss_fetch_sync, q, rss_cap)
                merged_top = _dedupe_web_results([dict(r) for r in results] + extra_top)
                merged_top.sort(
                    key=lambda r: _legal_result_score(r.get("title", ""), r.get("url", ""), q),
                    reverse=True,
                )
                kept_top = [
                    r
                    for r in merged_top
                    if _legal_result_score(r.get("title", ""), r.get("url", ""), q) > -80
                ]
                pick_top = kept_top if kept_top else merged_top
                pool_nt = min(
                    len(pick_top),
                    max(max_results * WEB_SEARCH_DIVERSIFY_POOL_MULT, WEB_SEARCH_DIVERSIFY_POOL_MIN),
                )
                results = pick_top[:pool_nt]
                used_engine = f"{used_engine}+rss-topup"
        elif results and len(results) < max_results:
            extra = await asyncio.to_thread(_bing_rss_fetch_sync, q, rss_cap)
            merged_fill = _dedupe_web_results([dict(r) for r in results] + extra)
            if len(merged_fill) > len(results):
                results = merged_fill[:max_results]
                used_engine = f"{used_engine}+rss"

        if results and "linkedin" in q.lower():
            results = sorted(
                results,
                key=lambda r: (
                    "linkedin.com/in/" not in (r.get("url", "").lower()),
                    "linkedin.com" not in (r.get("url", "").lower()),
                ),
            )[:max_results]
        if results:
            q_low = q.lower()
            require_linkedin = "linkedin" in q_low
            if _legal_search_intent(q) and not require_linkedin:
                ranked = sorted(
                    results,
                    key=lambda r: _legal_result_score(r.get("title", ""), r.get("url", ""), q),
                    reverse=True,
                )
                kept = [
                    r
                    for r in ranked
                    if _legal_result_score(r.get("title", ""), r.get("url", ""), q) > -80
                ]
                pool = kept if kept else ranked

                def _legal_eligible(row: Dict[str, Any]) -> bool:
                    t, u = row.get("title", ""), row.get("url", "")
                    if _is_junk_legal_result(t, u):
                        return False
                    s = _legal_result_score(t, u, q)
                    if s < 0:
                        return False
                    host = _normalized_hostname(u)
                    local_ar = host.endswith((".com.ar", ".gob.ar", ".org.ar", ".net.ar"))
                    need = LEGAL_DIVERSIFY_LOCAL_AR_MIN_SCORE if local_ar else LEGAL_DIVERSIFY_FILL_MIN_SCORE
                    return s >= need

                results = _diversify_web_results(
                    pool,
                    max_results,
                    MAX_RESULTS_PER_HOST_WEB,
                    eligible=_legal_eligible,
                )
            else:
                stopwords = {"de", "la", "el", "en", "y", "con", "para", "por", "argentina", "perfil", "perfiles"}
                terms = [t for t in re.split(r"\W+", q_low) if len(t) >= 3 and t not in stopwords]
                filtered = []
                for r in results:
                    hay = f"{r.get('title', '')} {r.get('url', '')}".lower()
                    if require_linkedin and "linkedin.com" not in hay:
                        continue
                    hits = sum(1 for t in terms if t in hay)
                    if terms and hits == 0:
                        continue
                    filtered.append(r)
                    if len(filtered) >= max_results * WEB_SEARCH_DIVERSIFY_POOL_MULT:
                        break
                results = _diversify_web_results(
                    filtered,
                    max_results,
                    MAX_RESULTS_PER_HOST_WEB,
                )

        warnings: List[str] = []
        if block_reason and results:
            warnings.append(block_reason)

        indexed: List[Dict[str, Any]] = []
        for i, r in enumerate(results):
            row = dict(r)
            row["index"] = i + 1
            indexed.append(row)

        return {
            "success": bool(indexed),
            "engine": used_engine,
            "query": q,
            "requested_max": max_results,
            "count": len(indexed),
            "results": indexed,
            "blocked_or_filtered": bool(block_reason) and not bool(indexed),
            "block_reason": "" if indexed else block_reason,
            "warnings": warnings,
        }

    async def web_open_url(
        self,
        url: str,
        browser: str = "chrome",
        new_tab: bool = True,
    ) -> Dict[str, Any]:
        """
        Abre una URL concreta en el navegador controlado por escritorio.
        Preferible cuando ya tenés la URL devuelta por web_search_links (no repite la búsqueda).
        """
        u = (url or "").strip()
        if not u:
            return {"success": False, "error": "url vacía"}
        if not u.startswith(("http://", "https://")):
            return {"success": False, "error": "La URL debe empezar con http:// o https://"}

        if self._spawn_browser_with_url(browser, u):
            await asyncio.sleep(1.2)
            title = await asyncio.to_thread(_get_foreground_window_title)
            return {
                "success": True,
                "url": u,
                "browser": browser,
                "new_tab": bool(new_tab),
                "foreground_title": title,
                "opened_via": "browser_exe+url",
            }

        session = await self._resolve_session(browser, 0)
        if not session:
            opened = await self.open_app(browser, u)
            if not opened.get("success"):
                return {"success": False, "error": opened.get("error", "No se pudo abrir navegador")}
            await asyncio.sleep(0.8)
            title = await asyncio.to_thread(_get_foreground_window_title)
            return {
                "success": True,
                "url": u,
                "browser": browser,
                "new_tab": False,
                "foreground_title": title,
                "opened_via": "open_app",
            }

        fr = await self.focus(browser, 0)
        if not fr.get("success"):
            return {"success": False, "error": fr.get("error", "No se pudo enfocar navegador")}
        if new_tab:
            await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "t"))
            await asyncio.sleep(0.15)
        await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "l"))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.write(u, interval=0.01))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.press("enter"))
        await asyncio.sleep(1.0)
        title = await asyncio.to_thread(_get_foreground_window_title)
        return {
            "success": True,
            "url": u,
            "browser": browser,
            "new_tab": bool(new_tab),
            "foreground_title": title,
            "opened_via": "pyautogui_fallback",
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
        Si ya tenés la lista de web_search_links, preferí web_open_url(url=...) para no repetir la búsqueda.
        """
        links = await self.web_search_links(query=query, engine=engine, max_results=max(index, 5))
        if not links.get("success"):
            return links
        items = links.get("results", [])
        if not items or index < 1 or index > len(items):
            return {"success": False, "error": f"Índice inválido: {index}", "available": len(items)}
        chosen = items[index - 1]
        dest = (chosen.get("url") or "").strip()

        if self._spawn_browser_with_url(browser, dest):
            await asyncio.sleep(1.2)
            title = await asyncio.to_thread(_get_foreground_window_title)
            return {
                "success": True,
                "query": query,
                "engine": engine,
                "selected_index": index,
                "selected": chosen,
                "foreground_title": title,
                "opened_via": "browser_exe+url",
            }

        session = await self._resolve_session(browser, 0)
        if not session:
            opened = await self.open_app(browser, dest)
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
                "opened_via": "open_app",
            }

        fr = await self.focus(browser, 0)
        if not fr.get("success"):
            return {"success": False, "error": fr.get("error", "No se pudo enfocar navegador")}
        if new_tab:
            await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "t"))
            await asyncio.sleep(0.15)
        await asyncio.to_thread(lambda: pyautogui.hotkey("ctrl", "l"))
        await asyncio.sleep(0.1)
        await asyncio.to_thread(lambda: pyautogui.write(dest, interval=0.01))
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
            "opened_via": "pyautogui_fallback",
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

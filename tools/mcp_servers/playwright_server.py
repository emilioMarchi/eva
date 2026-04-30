import base64
from typing import Any, Dict, List
from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP

try:
    from playwright.async_api import Browser, BrowserContext, Page, async_playwright
except Exception:  # pragma: no cover - dependency/runtime guard
    Browser = BrowserContext = Page = None  # type: ignore
    async_playwright = None  # type: ignore


mcp = FastMCP("PlaywrightServer")

_state: Dict[str, Any] = {
    "pw": None,
    "browser": None,
    "context": None,
    "page": None,
}


def _dependency_error() -> Dict[str, Any]:
    return {
        "success": False,
        "error": (
            "Playwright no está disponible. Instalá dependencias con: "
            "`pip install playwright` y luego `python -m playwright install chromium`."
        ),
    }


async def _ensure_page(headless: bool = True) -> Page:
    if async_playwright is None:
        raise RuntimeError(_dependency_error()["error"])

    if _state["page"] is not None:
        return _state["page"]

    _state["pw"] = await async_playwright().start()
    _state["browser"] = await _state["pw"].chromium.launch(headless=headless)
    _state["context"] = await _state["browser"].new_context()
    _state["page"] = await _state["context"].new_page()
    return _state["page"]


async def _cleanup() -> None:
    try:
        if _state["context"] is not None:
            await _state["context"].close()
    except Exception:
        pass
    try:
        if _state["browser"] is not None:
            await _state["browser"].close()
    except Exception:
        pass
    try:
        if _state["pw"] is not None:
            await _state["pw"].stop()
    except Exception:
        pass
    _state["pw"] = None
    _state["browser"] = None
    _state["context"] = None
    _state["page"] = None


@mcp.tool()
async def playwright_open(headless: bool = True) -> Dict[str, Any]:
    """Inicializa browser/context/page de Playwright."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page(headless=headless)
        return {"success": True, "url": page.url or "about:blank"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_navigate(url: str, wait_until: str = "networkidle", timeout_ms: int = 30000) -> Dict[str, Any]:
    """Navega a una URL y espera estado de carga."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
        title = await page.title()
        return {"success": True, "url": page.url, "title": title}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_snapshot(max_chars: int = 25000) -> Dict[str, Any]:
    """Devuelve title, URL y texto visible del body tras ejecutar JS."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        title = await page.title()
        text = await page.locator("body").inner_text()
        cap = max(1000, min(max_chars, 300000))
        truncated = len(text) > cap
        snippet = text[:cap] + ("… [truncado]" if truncated else "")
        return {"success": True, "url": page.url, "title": title, "text": snippet, "truncated": truncated}
    except Exception as e:
        return {"success": False, "error": str(e)}


_DOM_HTML_CAP = 500_000


async def _with_ephemeral_page(
    url: str,
    wait_until: str,
    timeout_ms: int,
    headless: bool,
    callback,
):
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=headless)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
        try:
            return await callback(page)
        finally:
            await context.close()
            await browser.close()


@mcp.tool()
async def playwright_fetch_dom_html(
    url: str,
    wait_until: str = "networkidle",
    timeout_ms: int = 45000,
    max_chars: int = 200000,
    css_selector: str = "",
    headless: bool = True,
) -> Dict[str, Any]:
    """
    HTML del DOM **después de ejecutar JavaScript** (equivale a DevTools → Elements).
    Sin css_selector devuelve document.documentElement.outerHTML vía page.content().
    Con css_selector devuelve outerHTML del primer elemento que matchee (para achicar respuesta).
    Útil cuando fetch_url solo ve el shell inicial y playwright_fetch_rendered solo da texto plano.
    """
    if async_playwright is None:
        return _dependency_error()
    cap = max(5000, min(int(max_chars), _DOM_HTML_CAP))
    sel = (css_selector or "").strip()

    async def grab(page) -> Dict[str, Any]:
        title = await page.title()
        final_url = page.url
        if sel:
            loc = page.locator(sel).first
            await loc.wait_for(state="attached", timeout=min(timeout_ms, 30000))
            fragment = await loc.evaluate("el => el.outerHTML")
            html = fragment or ""
        else:
            html = await page.content()
        truncated = len(html) > cap
        snippet = html[:cap] + ("… [truncado]" if truncated else "")
        return {
            "success": True,
            "url": final_url,
            "title": title,
            "html": snippet,
            "truncated": truncated,
            "selector_used": sel or "(full document)",
        }

    try:
        return await _with_ephemeral_page(url, wait_until, timeout_ms, headless, grab)
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_list_links(
    url: str,
    wait_until: str = "networkidle",
    timeout_ms: int = 45000,
    limit: int = 100,
    same_origin_only: bool = True,
    href_must_contain: str = "",
    headless: bool = True,
) -> Dict[str, Any]:
    """
    Lista enlaces <a href> del DOM renderizado (href absoluto + texto visible).
    Pensado para armar URLs de productos cuando solo tenías texto de listado.
    """
    if async_playwright is None:
        return _dependency_error()
    lim = max(1, min(int(limit), 500))
    needle = (href_must_contain or "").strip().lower()

    async def grab(page) -> Dict[str, Any]:
        raw: List[Dict[str, str]] = await page.evaluate(
            """() => {
                const out = [];
                for (const a of document.querySelectorAll('a[href]')) {
                    const href = (a.href || '').trim();
                    if (!href || href.startsWith('javascript:')) continue;
                    let t = (a.innerText || '').replace(/\\s+/g, ' ').trim();
                    if (t.length > 200) t = t.slice(0, 200) + '…';
                    out.push({ href, text: t });
                }
                return out;
            }"""
        )
        origin = urlparse(page.url).netloc.lower()
        filtered: List[Dict[str, str]] = []
        for item in raw:
            h = item.get("href", "")
            if needle and needle not in h.lower():
                continue
            if same_origin_only:
                try:
                    if urlparse(h).netloc.lower() != origin:
                        continue
                except Exception:
                    continue
            filtered.append(item)
            if len(filtered) >= lim:
                break
        return {
            "success": True,
            "page_url": page.url,
            "page_title": await page.title(),
            "count": len(filtered),
            "links": filtered,
        }

    try:
        return await _with_ephemeral_page(url, wait_until, timeout_ms, headless, grab)
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_click_by_text(
    url: str,
    text: str,
    role: str = "button",
    exact: bool = False,
    wait_until: str = "networkidle",
    timeout_ms: int = 45000,
    headless: bool = True,
) -> Dict[str, Any]:
    """
    Una sola llamada: abre URL, intenta click por rol + nombre accesible (ej. role=button, text='Agregar al carrito').
    No requiere selector CSS si el sitio expone buen árbol de accesibilidad.
    """
    if async_playwright is None:
        return _dependency_error()
    label = (text or "").strip()
    if not label:
        return {"success": False, "error": "text vacío"}

    async def run(page) -> Dict[str, Any]:
        r = (role or "button").strip().lower()
        try:
            loc = page.get_by_role(r, name=label, exact=exact)
            await loc.first.click(timeout=15000)
        except Exception:
            loc = page.get_by_text(label, exact=exact)
            await loc.first.click(timeout=15000)
        await page.wait_for_timeout(800)
        return {
            "success": True,
            "url_after": page.url,
            "title_after": await page.title(),
        }

    try:
        return await _with_ephemeral_page(url, wait_until, timeout_ms, headless, run)
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_fetch_rendered(
    url: str,
    wait_until: str = "networkidle",
    timeout_ms: int = 30000,
    max_chars: int = 25000,
    headless: bool = True,
) -> Dict[str, Any]:
    """
    Navega y extrae texto visible en una sola llamada (ideal para kernels stateless).
    Para hrefs/selectores del DOM usá playwright_fetch_dom_html o playwright_list_links.
    """
    if async_playwright is None:
        return _dependency_error()

    cap = max(1000, min(max_chars, 300000))
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=headless)
            context = await browser.new_context()
            page = await context.new_page()
            await page.goto(url, wait_until=wait_until, timeout=timeout_ms)
            title = await page.title()
            text = await page.locator("body").inner_text()
            truncated = len(text) > cap
            snippet = text[:cap] + ("… [truncado]" if truncated else "")
            await context.close()
            await browser.close()
            return {
                "success": True,
                "url": page.url,
                "title": title,
                "text": snippet,
                "truncated": truncated,
            }
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_click(selector: str, timeout_ms: int = 15000) -> Dict[str, Any]:
    """Hace click sobre un selector CSS."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        await page.locator(selector).first.click(timeout=timeout_ms)
        await page.wait_for_timeout(500)
        return {"success": True, "url": page.url}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_type(selector: str, text: str, clear: bool = True, timeout_ms: int = 15000) -> Dict[str, Any]:
    """Completa un input/textarea por selector CSS."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        locator = page.locator(selector).first
        if clear:
            await locator.fill("", timeout=timeout_ms)
            await locator.fill(text, timeout=timeout_ms)
        else:
            await locator.type(text, timeout=timeout_ms)
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_screenshot(full_page: bool = True) -> Dict[str, Any]:
    """Captura screenshot y lo devuelve en base64 (PNG)."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        data = await page.screenshot(full_page=full_page, type="png")
        b64 = base64.b64encode(data).decode("ascii")
        return {"success": True, "mime_type": "image/png", "base64": b64}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_eval(script: str) -> Dict[str, Any]:
    """Evalúa JS en la página actual."""
    if async_playwright is None:
        return _dependency_error()
    try:
        page = await _ensure_page()
        result = await page.evaluate(script)
        return {"success": True, "result": result}
    except Exception as e:
        return {"success": False, "error": str(e)}


@mcp.tool()
async def playwright_close() -> Dict[str, Any]:
    """Cierra browser/context/page de Playwright."""
    if async_playwright is None:
        return _dependency_error()
    try:
        await _cleanup()
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}


if __name__ == "__main__":
    mcp.run()

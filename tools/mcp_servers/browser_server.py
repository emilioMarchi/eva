import asyncio
import re
from html import unescape
from typing import Any, Dict, List
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
from urllib.request import Request, urlopen

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("BrowserServer")


def _fetch_html(url: str, timeout: float = 12.0) -> str:
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _extract_google_results(html: str, max_results: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    pattern = re.compile(r'href="/url\?q=([^"&]+)[^"]*".*?>(.*?)</a>', re.IGNORECASE | re.DOTALL)
    for m in pattern.finditer(html):
        raw_link = unquote(m.group(1))
        if raw_link.startswith("/") or "webcache.googleusercontent.com" in raw_link:
            continue
        title_html = m.group(2)
        title = re.sub(r"<[^>]+>", "", title_html).strip()
        title = unescape(re.sub(r"\s+", " ", title))
        if not title:
            continue
        results.append({"title": title, "url": raw_link})
        if len(results) >= max_results:
            break
    return results


def _extract_ddg_results(html: str, max_results: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    pattern = re.compile(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
    for m in pattern.finditer(html):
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
    return results


@mcp.tool()
async def browser_search_links(query: str, engine: str = "duckduckgo", max_results: int = 5) -> Dict[str, Any]:
    """
    Busca en web y devuelve enlaces con título para poder elegir por índice.
    engine: 'google' o 'duckduckgo'
    """
    q = (query or "").strip()
    if not q:
        return {"success": False, "error": "query vacía"}

    max_results = max(1, min(int(max_results or 5), 10))
    engine_norm = (engine or "google").strip().lower()
    if engine_norm == "google":
        url = f"https://www.google.com/search?q={quote_plus(q)}&num={max_results}"
    elif engine_norm in ("duckduckgo", "ddg"):
        url = f"https://duckduckgo.com/html/?q={quote_plus(q)}"
    else:
        return {"success": False, "error": f"engine no soportado: {engine}"}

    try:
        html = await asyncio.to_thread(_fetch_html, url)
        results = _extract_google_results(html, max_results) if engine_norm == "google" else _extract_ddg_results(html, max_results)
        used_engine = engine_norm
        if not results and engine_norm == "google":
            ddg_html = await asyncio.to_thread(_fetch_html, f"https://duckduckgo.com/html/?q={quote_plus(q)}")
            results = _extract_ddg_results(ddg_html, max_results)
            if results:
                used_engine = "duckduckgo"
        return {
            "success": bool(results),
            "engine": used_engine,
            "query": q,
            "count": len(results),
            "results": results,
        }
    except Exception as exc:
        return {"success": False, "error": f"No se pudo buscar: {exc}"}


@mcp.tool()
async def browser_choose_result(query: str, index: int = 1, engine: str = "duckduckgo", max_results: int = 8) -> Dict[str, Any]:
    """
    Devuelve el resultado elegido por índice (1-based) para la query.
    """
    sr = await browser_search_links(query=query, engine=engine, max_results=max_results)
    if not sr.get("success"):
        return sr
    results = sr.get("results", [])
    if index < 1 or index > len(results):
        return {"success": False, "error": f"Índice inválido: {index}", "available": len(results)}
    chosen = results[index - 1]
    return {
        "success": True,
        "query": query,
        "engine": sr.get("engine"),
        "selected_index": index,
        "selected": chosen,
    }


@mcp.tool()
async def browser_build_target_url(target: str, text: str = "") -> Dict[str, Any]:
    """
    Construye URL robusta para targets comunes:
    google, youtube, instagram, facebook
    """
    t = (target or "").strip().lower()
    value = (text or "").strip()
    if t in ("google", "web", "search"):
        url = f"https://www.google.com/search?q={quote_plus(value)}" if value else "https://www.google.com"
    elif t in ("youtube", "yt"):
        url = f"https://www.youtube.com/results?search_query={quote_plus(value)}" if value else "https://www.youtube.com"
    elif t in ("instagram", "ig"):
        user = value[1:] if value.startswith("@") else value
        url = f"https://www.instagram.com/{quote_plus(user)}/" if user else "https://www.instagram.com"
    elif t in ("facebook", "fb"):
        user = value[1:] if value.startswith("@") else value
        url = f"https://www.facebook.com/{quote_plus(user)}" if user else "https://www.facebook.com"
    else:
        return {"success": False, "error": f"target no soportado: {target}"}
    return {"success": True, "target": t, "text": value, "url": url}


if __name__ == "__main__":
    mcp.run()

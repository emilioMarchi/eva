import asyncio
import re
import webbrowser
from html import unescape
from typing import Any, Dict, List
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
from urllib.request import Request, urlopen

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("BrowserServer")

MAX_WEB_RESULTS = 20


def _annotate_indices(results: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Índice 1-based estable para encadenar abrir N sin repetir la búsqueda."""
    out: List[Dict[str, Any]] = []
    for i, r in enumerate(results):
        out.append(
            {
                "index": i + 1,
                "title": r.get("title", ""),
                "url": r.get("url", ""),
            }
        )
    return out


DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-AR,es;q=0.9,en;q=0.8",
}


def _fetch_html(url: str, timeout: float = 12.0) -> str:
    req = Request(url, headers=DEFAULT_HEADERS)
    with urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _fetch_startpage_html(query: str) -> str:
    """Misma fuente SERP que desktop_service.web_search_links (Startpage primero)."""
    sp_url = f"https://www.startpage.com/sp/search?language=spanish&query={quote_plus(query)}"
    hdr = dict(DEFAULT_HEADERS)
    hdr["Referer"] = "https://www.startpage.com/"
    req = Request(sp_url, headers=hdr)
    with urlopen(req, timeout=14.0) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _parse_startpage(html: str, limit: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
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


def _detect_soft_block(html: str) -> Dict[str, Any]:
    body = (html or "").lower()
    markers = [
        "captcha",
        "unusual traffic",
        "access denied",
        "verify you are human",
        "detected unusual",
        "our systems have detected",
        "support.google.com/websearch",
        "<link rel=\"canonical\" href=\"https://duckduckgo.com/\">",
        "<title>\n        duckduckgo\n    </title>",
    ]
    hit = next((m for m in markers if m in body), "")
    return {"blocked": bool(hit), "reason": hit}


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

def _extract_bing_results(html: str, max_results: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    pattern = re.compile(r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
    for m in pattern.finditer(html):
        href = unescape(m.group(1))
        title_html = m.group(2)
        title = re.sub(r"<[^>]+>", "", title_html).strip()
        title = unescape(re.sub(r"\s+", " ", title))
        if title and href.startswith("http"):
            results.append({"title": title, "url": href})
        if len(results) >= max_results:
            break
    return results

def _extract_generic_http_links(html: str, max_results: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    seen = set()
    skip_hosts = (
        "google.com/search",
        "support.google.com",
        "duckduckgo.com",
        "bing.com/search",
        "linkedin.com/help",
    )
    pattern = re.compile(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
    for m in pattern.finditer(html):
        href = unescape(m.group(1)).strip()
        title = unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(2)))).strip()
        if not href or href in seen:
            continue
        if any(s in href.lower() for s in skip_hosts):
            continue
        if len(title) < 3:
            continue
        seen.add(href)
        results.append({"title": title, "url": href})
        if len(results) >= max_results:
            break
    return results

def _extract_bing_rss_results(xml_text: str, max_results: int) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    pattern = re.compile(r"<item>\s*<title>(.*?)</title>\s*<link>(.*?)</link>", re.IGNORECASE | re.DOTALL)
    for m in pattern.finditer(xml_text or ""):
        title = unescape(re.sub(r"\s+", " ", m.group(1))).strip()
        link = unescape(m.group(2)).strip()
        if title and link.startswith("http"):
            results.append({"title": title, "url": link})
        if len(results) >= max_results:
            break
    return results

def _rerank_results(results: List[Dict[str, str]], query: str) -> List[Dict[str, str]]:
    q = (query or "").lower()
    if "linkedin" not in q:
        return results
    return sorted(
        results,
        key=lambda r: (
            "linkedin.com/in/" not in (r.get("url", "").lower()),
            "linkedin.com" not in (r.get("url", "").lower()),
        ),
    )

def _query_terms(query: str) -> List[str]:
    stopwords = {"de", "la", "el", "en", "y", "con", "para", "por", "argentina", "perfil", "perfiles"}
    terms: List[str] = []
    for raw in re.split(r"\W+", (query or "").lower()):
        t = raw.strip()
        if len(t) < 3 or t in stopwords:
            continue
        terms.append(t)
    return list(dict.fromkeys(terms))

def _filter_relevant_results(results: List[Dict[str, str]], query: str, max_results: int) -> List[Dict[str, str]]:
    q = (query or "").lower()
    terms = _query_terms(q)
    require_linkedin = "linkedin" in q
    filtered: List[Dict[str, str]] = []
    for r in results:
        hay = f"{r.get('title', '')} {r.get('url', '')}".lower()
        if require_linkedin and "linkedin.com" not in hay:
            continue
        hits = sum(1 for t in terms if t in hay)
        # Evita basura totalmente ajena (ej: resultados DAX para búsqueda de contadora).
        if terms and hits == 0:
            continue
        filtered.append(r)
        if len(filtered) >= max_results:
            break
    return filtered

def _score_result(result: Dict[str, str], terms: List[str], require_linkedin: bool) -> int:
    hay = f"{result.get('title', '')} {result.get('url', '')}".lower()
    score = 0
    for t in terms:
        if t in hay:
            score += 2
    if "linkedin.com/in/" in hay:
        score += 6
    elif "linkedin.com" in hay:
        score += 3
    if require_linkedin and "linkedin.com" not in hay:
        score -= 8
    return score

def _dedupe_results(results: List[Dict[str, str]]) -> List[Dict[str, str]]:
    seen = set()
    out: List[Dict[str, str]] = []
    for r in results:
        url = (r.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        out.append(r)
    return out

async def _bing_rss_search(query: str, max_results: int) -> List[Dict[str, str]]:
    rss_cap = min(50, max(max_results * 4, 28))
    xml_text = await asyncio.to_thread(
        _fetch_html,
        f"https://www.bing.com/search?q={quote_plus(query)}&format=rss&count={rss_cap}",
    )
    return _extract_bing_rss_results(xml_text, rss_cap)


@mcp.tool()
async def browser_search_links(query: str, engine: str = "duckduckgo", max_results: int = 5) -> Dict[str, Any]:
    """
    Busca en web y devuelve enlaces con título e índice 1-based (index, title, url).
    SERP principal: Startpage (google/ddg/bing son alias). Si falla, RSS Bing.
    max_results: hasta 20. Flujo: browser_search_links → browser_open_url(url=...) o browser_choose_result.
    """
    q = (query or "").strip()
    if not q:
        return {"success": False, "error": "query vacía"}

    max_results = max(1, min(int(max_results or 5), MAX_WEB_RESULTS))
    engine_norm = (engine or "duckduckgo").strip().lower()
    if engine_norm not in ("google", "web", "search", "duckduckgo", "ddg", "bing", "startpage"):
        return {"success": False, "error": f"engine no soportado: {engine}"}

    try:
        html = await asyncio.to_thread(_fetch_startpage_html, q)
        block_info = _detect_soft_block(html)
        results = _parse_startpage(html, max_results)
        used_engine = "startpage"
        if not results:
            rss_results = await _bing_rss_search(q, max_results)
            if rss_results:
                results = rss_results
                used_engine = "bing-rss"
        if not results:
            generic_results = _extract_generic_http_links(html, max_results)
            if generic_results:
                results = generic_results

        # Estrategia multi-query para casos duros de LinkedIn:
        # internamente probamos variantes más precisas sin exigirle al usuario usar "site:".
        if "linkedin" in q:
            variants = [
                q,
                q.replace("linkedin", "").strip(),
                f"{q} perfiles",
                f"{q} site:linkedin.com/in",
            ]
            collected: List[Dict[str, str]] = []
            for v in variants:
                if not v:
                    continue
                try:
                    collected.extend(await _bing_rss_search(v, max_results))
                except Exception:
                    pass
            if collected:
                terms = _query_terms(q)
                require_linkedin = True
                ranked = sorted(
                    _dedupe_results(collected),
                    key=lambda r: _score_result(r, terms, require_linkedin),
                    reverse=True,
                )
                filtered_ranked = _filter_relevant_results(ranked, q, max_results)
                if filtered_ranked:
                    results = filtered_ranked
                    used_engine = "bing-rss"

        if results:
            results = _rerank_results(results, q)[:max_results]
            results = _filter_relevant_results(results, q, max_results)
        indexed = _annotate_indices(results)
        return {
            "success": bool(indexed),
            "engine": used_engine,
            "query": q,
            "count": len(indexed),
            "results": indexed,
            "blocked_or_filtered": block_info["blocked"],
            "block_reason": block_info["reason"],
        }
    except Exception as exc:
        return {"success": False, "error": f"No se pudo buscar: {exc}"}


@mcp.tool()
async def browser_open_url(url: str, new_tab: bool = True) -> Dict[str, Any]:
    """
    Abre una URL en el navegador predeterminado del sistema (sin automatizar escritorio).
    Usala después de browser_search_links / browser_choose_result cuando ya tenés el enlace.
    """
    u = (url or "").strip()
    if not u:
        return {"success": False, "error": "url vacía"}
    if not u.startswith(("http://", "https://")):
        return {"success": False, "error": "La URL debe empezar con http:// o https://"}
    try:
        # new=2 suele abrir pestaña nueva donde el OS lo soporta
        nt = 2 if new_tab else 0
        await asyncio.to_thread(lambda: webbrowser.open(u, new=nt, autoraise=True))
        return {"success": True, "url": u, "new_tab": new_tab}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


@mcp.tool()
async def browser_choose_result(query: str, index: int = 1, engine: str = "duckduckgo", max_results: int = 8) -> Dict[str, Any]:
    """
    Devuelve el resultado elegido por índice (1-based) para la query.
    Para abrirlo: browser_open_url(url=selected["url"]).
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
        "open_hint": "Siguiente paso: browser_open_url(url=selected['url']) o equivalente en escritorio.",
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

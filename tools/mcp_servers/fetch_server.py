
import asyncio
from typing import Any, Dict, Optional

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("FetchServer")


# Sesiones HTTP persistentes por id para mantener cookies entre llamadas.
_sessions: Dict[str, httpx.AsyncClient] = {}


def _is_probably_blocked(status_code: int, body_text: str, final_url: str) -> bool:
    text = (body_text or "").lower()
    markers = [
        "sign in",
        "iniciar sesion",
        "inicia sesión",
        "login",
        "captcha",
        "enable javascript",
        "please verify",
        "access denied",
        "forbidden",
        "detected unusual traffic",
        "are you a robot",
        "challenge",
    ]
    blocked_by_status = status_code in (401, 403, 429)
    blocked_by_text = any(m in text for m in markers)
    blocked_by_url = "/checkpoint/" in (final_url or "").lower() or "/login" in (final_url or "").lower()
    return blocked_by_status or blocked_by_text or blocked_by_url


def _normalize_cookies(cookies: Optional[Dict[str, str]]) -> Dict[str, str]:
    if not cookies:
        return {}
    return {str(k): str(v) for k, v in cookies.items()}


@mcp.tool()
async def fetch_url(
    url: str,
    session_id: str = "",
    headers: Optional[Dict[str, str]] = None,
    cookies: Optional[Dict[str, str]] = None,
    timeout: float = 15.0,
) -> str:
    """
    Versión compatible de fetch:
    - Si session_id existe, usa sesión persistente (cookies ya cargadas).
    - Permite headers/cookies ad-hoc en una sola petición.
    """
    sid = (session_id or "").strip()
    try:
        if sid:
            client = _sessions.get(sid)
            if not client:
                return f"Error: session_id no existe: {sid}"
            response = await client.get(
                url,
                headers=headers or {},
                cookies=_normalize_cookies(cookies),
            )
        else:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                response = await client.get(
                    url,
                    headers=headers or {},
                    cookies=_normalize_cookies(cookies),
                )

        body = response.text or ""
        final_url = str(response.url)
        blocked = _is_probably_blocked(response.status_code, body, final_url)
        block_hint = " (possible auth/login wall)" if blocked else ""
        return (
            f"Status: {response.status_code}{block_hint}\n"
            f"Final URL: {final_url}\n\n"
            f"{body[:5000]}"
        )
    except Exception as e:
        return f"Error fetching URL: {str(e)}"


@mcp.tool()
async def fetch_url_advanced(
    url: str,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    cookies: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, str]] = None,
    data: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    timeout: float = 15.0,
    follow_redirects: bool = True,
) -> Dict[str, Any]:
    """
    Fetch HTTP avanzado para sitios públicos y semiprotegidos.
    Permite custom headers/cookies/method y devuelve señales de bloqueo.
    """
    req_method = (method or "GET").upper()
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=follow_redirects) as client:
            response = await client.request(
                req_method,
                url,
                headers=headers or {},
                cookies=_normalize_cookies(cookies),
                params=params,
                data=data,
                json=json_body,
            )
            body = response.text or ""
            final_url = str(response.url)
            blocked = _is_probably_blocked(response.status_code, body, final_url)
            return {
                "success": True,
                "status_code": response.status_code,
                "final_url": final_url,
                "content_type": response.headers.get("content-type", ""),
                "blocked_or_login_required": blocked,
                "snippet": body[:6000],
            }
    except Exception as e:
        return {"success": False, "error": f"Error fetching URL: {str(e)}"}


@mcp.tool()
async def fetch_session_start(
    session_id: str,
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 20.0,
    follow_redirects: bool = True,
) -> Dict[str, Any]:
    """Crea/reinicia una sesión HTTP persistente para mantener cookies entre llamadas."""
    sid = (session_id or "").strip()
    if not sid:
        return {"success": False, "error": "session_id vacío"}
    try:
        if sid in _sessions:
            await _sessions[sid].aclose()
        _sessions[sid] = httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=follow_redirects,
            headers=headers or {},
        )
        return {"success": True, "session_id": sid}
    except Exception as e:
        return {"success": False, "error": f"No se pudo iniciar sesión HTTP: {e}"}


@mcp.tool()
async def fetch_session_set_cookies(session_id: str, cookies: Dict[str, str]) -> Dict[str, Any]:
    """Inyecta cookies en una sesión persistente."""
    sid = (session_id or "").strip()
    client = _sessions.get(sid)
    if not client:
        return {"success": False, "error": f"session_id no existe: {sid}"}
    try:
        norm = _normalize_cookies(cookies)
        client.cookies.update(norm)
        return {"success": True, "session_id": sid, "cookie_count": len(client.cookies)}
    except Exception as e:
        return {"success": False, "error": f"No se pudieron setear cookies: {e}"}


@mcp.tool()
async def fetch_session_request(
    session_id: str,
    url: str,
    method: str = "GET",
    headers: Optional[Dict[str, str]] = None,
    params: Optional[Dict[str, str]] = None,
    data: Optional[Dict[str, str]] = None,
    json_body: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Ejecuta un request usando una sesión persistente (cookies/shared headers)."""
    sid = (session_id or "").strip()
    client = _sessions.get(sid)
    if not client:
        return {"success": False, "error": f"session_id no existe: {sid}"}

    req_method = (method or "GET").upper()
    try:
        response = await client.request(
            req_method,
            url,
            headers=headers or {},
            params=params,
            data=data,
            json=json_body,
        )
        body = response.text or ""
        final_url = str(response.url)
        blocked = _is_probably_blocked(response.status_code, body, final_url)
        return {
            "success": True,
            "session_id": sid,
            "status_code": response.status_code,
            "final_url": final_url,
            "content_type": response.headers.get("content-type", ""),
            "blocked_or_login_required": blocked,
            "snippet": body[:6000],
        }
    except Exception as e:
        return {"success": False, "error": f"Error en session request: {str(e)}"}


@mcp.tool()
async def fetch_session_close(session_id: str) -> Dict[str, Any]:
    """Cierra una sesión persistente y libera recursos."""
    sid = (session_id or "").strip()
    client = _sessions.pop(sid, None)
    if not client:
        return {"success": False, "error": f"session_id no existe: {sid}"}
    try:
        await client.aclose()
        return {"success": True, "session_id": sid}
    except Exception as e:
        return {"success": False, "error": f"No se pudo cerrar sesión HTTP: {e}"}


@mcp.tool()
async def fetch_list_sessions() -> Dict[str, Any]:
    """Lista sesiones HTTP persistentes activas."""
    return {"success": True, "sessions": sorted(list(_sessions.keys())), "count": len(_sessions)}


if __name__ == "__main__":
    mcp.run()

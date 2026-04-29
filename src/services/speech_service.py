"""
Speech-to-text usando Gemini multimodal (API REST).
Usa GOOGLE_API_KEY (AI Studio / Gemini); no requiere credenciales separadas de Cloud Speech-to-Text.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

MODEL = os.getenv("GEMINI_STT_MODEL", "gemini-2.5-flash")

_PROMPT = (
    "Transcribe the spoken words in this audio. Reply with only the plain transcription, "
    "in the same language as the speech. If there is no speech or only silence, reply exactly with a single dash."
)


def _normalize_mime(mime_or_format: Optional[str]) -> str:
    if not mime_or_format:
        return "audio/wav"
    m = mime_or_format.strip().lower()
    if "/" in m:
        return m
    return {
        "wav": "audio/wav",
        "wave": "audio/wav",
        "mp3": "audio/mpeg",
        "mpeg": "audio/mpeg",
        "ogg": "audio/ogg",
        "webm": "audio/webm",
        "flac": "audio/flac",
        "aac": "audio/aac",
        "m4a": "audio/mp4",
    }.get(m, "audio/wav")


def _extract_text(payload: dict) -> str:
    try:
        parts = payload["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)
    except (KeyError, IndexError, TypeError):
        return ""


def transcribe_audio_bytes(audio_bytes: bytes, mime_type: Optional[str] = None) -> str:
    """
    Devuelve texto transcrito o cadena vacía si no hay habla detectable.
    """
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GOOGLE_API_KEY no está configurada (necesaria para transcripción con Gemini)."
        )
    if not audio_bytes:
        raise ValueError("Audio vacío.")

    mime = _normalize_mime(mime_type)
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{MODEL}:generateContent?key={api_key}"
    )
    body = {
        "contents": [
            {
                "parts": [
                    {
                        "inline_data": {
                            "mime_type": mime,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    },
                    {"text": _PROMPT},
                ]
            }
        ],
        "generationConfig": {"temperature": 0.2},
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini STT HTTP {e.code}: {err_body}") from e

    text = _extract_text(payload).strip()
    if text == "-":
        return ""
    return text

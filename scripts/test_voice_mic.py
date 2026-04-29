"""
Test de micrófono = misma grabación que `voice` en el chat (empieza al hablar, corta tras pausa).

Luego transcribe el WAV con la misma función que el servidor (`speech_service` / Gemini).

Salida: test_mic_smart.wav en la carpeta del proyecto.

Auto-mic (sin EVA_VOICE_INPUT_DEVICE): si aparece “DroidCam” en el nombre del dispositivo, se usa ese
(misma lógica que voice_capture.voice_input_device).

Para forzar micrófono: set EVA_VOICE_INPUT_DEVICE=N
Sin transcripción (solo grabar): python scripts/test_voice_mic.py --no-stt
"""
from __future__ import annotations

import argparse
import os
import sys
import wave


def _analyze_wav_file(path: str) -> tuple[float, int, float, int]:
    import numpy as np

    with wave.open(path, "rb") as wf:
        sr = wf.getframerate()
        n = wf.getnframes()
        pcm = wf.readframes(n)
    arr = np.frombuffer(pcm, dtype=np.int16)
    if arr.size == 0:
        return 0.0, 0, 0.0, sr
    rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)))
    peak = int(np.max(np.abs(arr)))
    dur = len(arr) / float(sr)
    return rms, peak, dur, sr


def main() -> int:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    os.chdir(repo_root)

    parser = argparse.ArgumentParser(description="Test de micrófono + STT (Gemini).")
    parser.add_argument(
        "--lista",
        action="store_true",
        help="Solo listar entradas de audio y salir.",
    )
    parser.add_argument(
        "--no-stt",
        action="store_true",
        help="Solo grabar WAV; no llamar a Gemini (no requiere GOOGLE_API_KEY).",
    )
    args = parser.parse_args()

    try:
        import sounddevice as sd
    except ImportError:
        print("Falta sounddevice. Instalá: pip install sounddevice numpy")
        return 1

    if args.lista:
        print("Entradas disponibles:\n")
        try:
            default_in = sd.default.device[0]
        except Exception:
            default_in = None
        for i, d in enumerate(sd.query_devices()):
            if (d.get("max_input_channels") or 0) <= 0:
                continue
            name = d.get("name") or ""
            mark = "  <-- predeterminado sistema" if i == default_in else ""
            if "droidcam" in name.lower():
                mark += "  <-- auto si no definís EVA_VOICE_INPUT_DEVICE"
            print(f"  [{i}] {name}{mark}")
        print("\nPara forzar: set EVA_VOICE_INPUT_DEVICE=N")
        return 0

    from voice_capture import record_mic_until_long_pause, voice_input_device

    idx = voice_input_device()
    if idx is None:
        mic_desc = "entrada predeterminada de Windows"
    else:
        try:
            mic_desc = f"[{idx}] {sd.query_devices(idx)['name'][:60]}"
        except Exception:
            mic_desc = f"índice {idx}"

    print("Test de micrófono", flush=True)
    print(f"Dispositivo: {mic_desc}", flush=True)
    print(
        "Logs [voice] = RMS / chunks. Silenciá con EVA_VOICE_LOG=0.",
        flush=True,
    )
    if not args.no_stt:
        print("Después: transcripción con Gemini (misma API que el servidor).", flush=True)
    print("Hablá cuando quieras; se corta tras una pausa larga.", flush=True)
    print("Archivo: test_mic_smart.wav\n", flush=True)

    try:
        wav_bytes = record_mic_until_long_pause()
    except RuntimeError as e:
        print(f"Error: {e}")
        return 2

    out_path = os.path.join(repo_root, "test_mic_smart.wav")
    with open(out_path, "wb") as f:
        f.write(wav_bytes)

    rms, peak, dur, sr = _analyze_wav_file(out_path)
    print(f"\nGrabación OK — {dur:.1f}s @ {sr} Hz · RMS≈{rms:.0f} · pico={peak}", flush=True)

    if args.no_stt:
        print("(Sin transcripción: pasaste --no-stt)", flush=True)
        return 0

    print("\nTranscribiendo con Gemini (speech_service)…", flush=True)
    try:
        from src.services.speech_service import transcribe_audio_bytes

        text = transcribe_audio_bytes(wav_bytes, "audio/wav")
    except RuntimeError as e:
        print(f"No se pudo transcribir: {e}", flush=True)
        print("¿Tenés GOOGLE_API_KEY en .env?", flush=True)
        return 3
    except Exception as e:
        print(f"Error STT: {e}", flush=True)
        return 4

    print("\n--- Transcripción ---\n", flush=True)
    print(text.strip() if text.strip() else "(sin texto — audio vacío o solo silencio)", flush=True)
    print("", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

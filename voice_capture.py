"""
Captura de micrófono compartida por main.py (cliente) y scripts/test_voice_mic.py.

Diagnóstico: EVA_VOICE_LOG=1 (por defecto) imprime nivel RMS, chunks del callback y umbrales.
Silenciar: EVA_VOICE_LOG=0

Umbral de habla (piso ~1 RMS): EVA_VOICE_ABOVE_NOISE (default 52), EVA_VOICE_LEGACY_THRESHOLD,
EVA_VOICE_LOUD_STREAK (cuántos bloques seguidos sobre umbral).

Si RMS sigue ~1 pero chunks_rx sube: probá frecuencia nativa (sin EVA_VOICE_SAMPLERATE) y EVA_VOICE_CHANNELS=2.

DroidCam (mic virtual desde el teléfono): suele aparecer como “DroidCam Virtual Audio”.
Sin EVA_VOICE_INPUT_DEVICE, si existe un dispositivo con “droidcam” en el nombre se usa ese;
si no, heurística (USB/micrófono/etc.).
"""
from __future__ import annotations

import collections
import io
import os
import queue
import time
import wave

# Índice automático de mic (una vez por proceso); None = dejar default PortAudio.
_mic_auto_cache = None
_mic_auto_done = False

_MIC_SKIP_SUB = (
    "voicemeeter",
    "vb-audio",
    "virtual cable",
    "stereo mix",
    "what u hear",
    "loopback",
    "cable output",
    "vb-audio point",
)


def _mic_heuristic_score(name_lower: str) -> int:
    score = 0
    if "micrófono" in name_lower or "microphone" in name_lower:
        score += 25
    if "usb" in name_lower:
        score += 18
    if "headset" in name_lower or "headphone" in name_lower:
        score += 12
    if "webcam" in name_lower or "camera wave" in name_lower:
        score += 6
    if "realtek" in name_lower or "array" in name_lower:
        score += 8
    if "droidcam" in name_lower:
        score += 35
    return score


def _mic_input_allowed(devices: list, idx: int) -> bool:
    try:
        d = devices[idx]
        if (d.get("max_input_channels") or 0) <= 0:
            return False
        name = (d.get("name") or "").lower()
        return not any(s in name for s in _MIC_SKIP_SUB)
    except Exception:
        return False


def _auto_pick_physical_mic_index():
    """
    Sin EVA_VOICE_INPUT_DEVICE: si hay un mic con “droidcam” en el nombre (caso típico DroidCam Virtual Audio),
    se usa ese; si no, el mejor candidato por heurística entre entradas permitidas (sin VoiceMeeter/VB-CABLE, etc.).
    """
    try:
        import sounddevice as sd
    except ImportError:
        return None

    devices = sd.query_devices()
    ranked: list[tuple[int, int, str]] = []
    for i, d in enumerate(devices):
        if not _mic_input_allowed(devices, i):
            continue
        name = d.get("name") or "?"
        nm = name.lower()
        ranked.append((_mic_heuristic_score(nm), i, name))

    if not ranked:
        return None

    droidcam = [(h, idx, name) for h, idx, name in ranked if "droidcam" in name.lower()]
    if droidcam:
        droidcam.sort(key=lambda t: (-t[0], t[1]))
        h, idx, name = droidcam[0]
        voice_log(f"→ Mic automático (DroidCam): [{idx}] {name[:56]}")
        return idx

    ranked.sort(key=lambda t: (-t[0], t[1]))
    h, idx, name = ranked[0]
    voice_log(f"→ Mic automático (heurística): [{idx}] {name[:56]}")
    return idx


def _mono_energy_chunk(chunk):
    """Para stereo: canal con más energía (USB a veces deja un canal en silencio)."""
    import numpy as np

    x = chunk.astype(np.float64)
    if x.ndim == 2 and x.shape[1] > 1:
        eng = np.sum(x * x, axis=0)
        return x[:, int(np.argmax(eng))]
    return x.ravel()


def _rms_int16(chunk) -> float:
    import numpy as np

    m = _mono_energy_chunk(chunk)
    return float(np.sqrt(np.mean(m * m)))


def _peak_int16(chunk) -> int:
    import numpy as np

    return int(np.max(np.abs(chunk)))


def _resolve_samplerate(sd, dev) -> int:
    """Por defecto usa la frecuencia nativa del mic (muchas placas USB fallan o dan casi silencio a 16 kHz)."""
    raw = os.getenv("EVA_VOICE_SAMPLERATE", "").strip()
    if raw:
        try:
            return max(8000, min(96000, int(raw)))
        except ValueError:
            pass
    try:
        idx = dev if dev is not None else sd.default.device[0]
        sr = float(sd.query_devices(idx).get("default_samplerate") or 44100)
        return max(8000, min(96000, int(sr)))
    except Exception:
        return 44100


def _capture_channels(sd, dev) -> int:
    try:
        idx = dev if dev is not None else sd.default.device[0]
        mx = int(sd.query_devices(idx).get("max_input_channels") or 1)
    except Exception:
        mx = 1
    pref = os.getenv("EVA_VOICE_CHANNELS", "").strip()
    if pref == "1":
        return 1
    if pref == "2" and mx >= 2:
        return 2
    return min(2, mx) if mx >= 2 else 1


def _voice_log_enabled() -> bool:
    v = os.getenv("EVA_VOICE_LOG", "1").strip().lower()
    return v not in ("0", "false", "no", "off")


def voice_log(msg: str) -> None:
    """Log de diagnóstico; flush para que en Windows la consola no quede en blanco."""
    if _voice_log_enabled():
        print(f"[voice] {msg}", flush=True)


def adaptive_speech_and_silence_threshold(noise_rms: float) -> tuple[float, float]:
    """
    Umbrales RMS para int16. Antes se usaba min(habla) ≈ 350 fijo: con piso ~1 (USB silencioso)
    la voz real (p.ej. RMS 80–200) nunca superaba el umbral → loop infinito.

    - Ambiente muy quieto (noise < ~35): umbral relativo al piso + margen EVA_VOICE_ABOVE_NOISE.
    - Ambiente ruidoso: se conserva un suelo tipo “sala” con EVA_VOICE_LEGACY_THRESHOLD.
    """
    legacy_floor = float(os.getenv("EVA_VOICE_LEGACY_THRESHOLD", "320"))
    above_noise = float(os.getenv("EVA_VOICE_ABOVE_NOISE", "52"))

    if noise_rms < 35:
        speech = max(noise_rms * 6.5, noise_rms + above_noise)
    else:
        speech = max(noise_rms * 5.0, legacy_floor)

    silence = max(noise_rms * 2.2, speech * 0.38)
    silence = min(silence, speech * 0.72)
    if silence >= speech:
        silence = speech * 0.55
    return speech, silence


def _device_label(sd, dev):
    try:
        if dev is None:
            idx = sd.default.device[0]
            name = sd.query_devices(idx)["name"]
            return f"predeterminado → [{idx}] {name[:56]}"
        d = sd.query_devices(dev)
        return f"[{dev}] {d['name'][:56]}"
    except Exception as e:
        return f"{dev!r} ({e})"


def voice_input_device():
    """
    Dispositivo de entrada PortAudio.

    - Si existe EVA_VOICE_INPUT_DEVICE=N → usa ese índice (manual).
    - Si no → prioriza un mic cuyo nombre contenga “droidcam”; si no hay, heurística entre entradas permitidas.
    """
    global _mic_auto_cache, _mic_auto_done

    raw = os.getenv("EVA_VOICE_INPUT_DEVICE", "").strip()
    if raw:
        try:
            return int(raw)
        except ValueError:
            return None

    if not _mic_auto_done:
        _mic_auto_cache = _auto_pick_physical_mic_index()
        _mic_auto_done = True
    return _mic_auto_cache


def audio_queue_get(q: queue.Queue, ctx: str) -> object:
    timeout = float(os.getenv("EVA_VOICE_QUEUE_TIMEOUT_SEC", "3.0"))
    try:
        return q.get(timeout=timeout)
    except queue.Empty:
        raise RuntimeError(
            f"Timeout ({timeout}s) sin datos del micrófono ({ctx}). "
            "En Windows revisá permisos del micrófono para la app / terminal. "
            "Listá dispositivos y probá otro índice con EVA_VOICE_INPUT_DEVICE=N "
            "(ej.: scripts/test_voice_mic.py)."
        ) from None


def record_mic_to_wav_bytes(duration_sec: float, samplerate: int | None = None) -> bytes:
    """Graba por tiempo fijo; mono int16 WAV en memoria."""
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as e:
        raise RuntimeError(
            "Para usar el micrófono instalá: pip install sounddevice numpy"
        ) from e

    dev = voice_input_device()
    if samplerate is None:
        samplerate = _resolve_samplerate(sd, dev)
    channels = _capture_channels(sd, dev)
    frames = int(duration_sec * samplerate)
    recording = sd.rec(
        frames,
        samplerate=samplerate,
        channels=channels,
        dtype="int16",
        device=dev,
    )
    sd.wait()
    if recording.ndim == 2 and recording.shape[1] > 1:
        eng = np.sum(recording.astype(np.float64) ** 2, axis=0)
        mono = recording[:, int(np.argmax(eng))].astype(np.int16)
    else:
        mono = recording.astype(np.int16).ravel()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(mono.tobytes())
    return buf.getvalue()


def record_mic_until_long_pause(
    block_ms: int = 30,
    silence_sec=None,
    max_wait_speech_sec: float = 45.0,
    max_after_speech_sec: float = 120.0,
    pre_roll_ms: int = 240,
) -> bytes:
    """
    Espera habla, graba hasta pausa larga (silencio).
    Sin voz durante EVA_VOICE_NO_SPEECH_RESET_SEC → recalibra (evita audio vacío largo).
    """
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as e:
        raise RuntimeError(
            "Para usar el micrófono instalá: pip install sounddevice numpy"
        ) from e

    if silence_sec is None:
        silence_sec = float(os.getenv("EVA_VOICE_SILENCE_SEC", "1.4"))
    silence_sec = max(0.5, min(silence_sec, 10.0))

    dev = voice_input_device()
    samplerate = _resolve_samplerate(sd, dev)
    channels = _capture_channels(sd, dev)
    blocksize = max(1, int(samplerate * block_ms / 1000))

    audio_q: queue.Queue = queue.Queue()
    stream_error: list = [None]
    rx_stats = {"chunks": 0, "status_flags": 0}

    def callback(indata, frames, time_info, status):  # noqa: ARG001
        if status:
            stream_error[0] = str(status)
            rx_stats["status_flags"] += 1
        rx_stats["chunks"] += 1
        audio_q.put(indata.copy())

    cal_chunks_n = max(1, int(round(350 / block_ms)))
    no_voice_reset_sec = float(os.getenv("EVA_VOICE_NO_SPEECH_RESET_SEC", "2.0"))
    no_voice_reset_sec = max(0.5, min(no_voice_reset_sec, 30.0))

    voice_log(
        f"Inicio captura  {samplerate} Hz  canales={channels}  bloque={blocksize} (~{block_ms} ms) "
        f"(nativo del mic si no definís EVA_VOICE_SAMPLERATE)"
    )
    voice_log(f"Entrada: {_device_label(sd, dev)}")

    with sd.InputStream(
        samplerate=samplerate,
        channels=channels,
        dtype="int16",
        blocksize=blocksize,
        device=dev,
        callback=callback,
    ):
        voice_log("Stream abierto (callback activo). El contador chunks_rx debe subir al leer audio.")
        global_deadline = time.monotonic() + max_wait_speech_sec
        pre_roll_len = max(1, int(round(pre_roll_ms / block_ms)))
        parts = None
        last_heartbeat = time.monotonic()

        while parts is None and time.monotonic() < global_deadline:
            voice_log(f"Calibrando ({cal_chunks_n} bloques)…")
            cal = [audio_queue_get(audio_q, "calibración") for _ in range(cal_chunks_n)]
            noise_rms = float(np.median([_rms_int16(c) for c in cal]))
            speech_thr, silence_thr = adaptive_speech_and_silence_threshold(noise_rms)
            voice_log(
                f"Ruido piso≈{noise_rms:.1f}  → umbral habla≈{speech_thr:.0f}  silencio≈{silence_thr:.0f}"
            )

            pre = collections.deque(maxlen=pre_roll_len)
            loud_streak = 0
            segment_start = time.monotonic()
            try:
                loud_need = max(1, int(os.getenv("EVA_VOICE_LOUD_STREAK", "2")))
            except ValueError:
                loud_need = 2

            while time.monotonic() < global_deadline:
                if time.monotonic() - segment_start >= no_voice_reset_sec:
                    voice_log(
                        f"Sin superar umbral de habla en {no_voice_reset_sec}s → nuevo intento de calibración."
                    )
                    break

                blk = audio_queue_get(audio_q, "esperando habla")
                pre.append(blk)
                r_blk = _rms_int16(blk)
                now = time.monotonic()
                if now - last_heartbeat >= 0.35:
                    last_heartbeat = now
                    voice_log(
                        f"muestras OK  chunks_rx={rx_stats['chunks']}  RMS={r_blk:.2f}  "
                        f"pico_sample={_peak_int16(blk)}  necesario >{speech_thr:.1f}  "
                        f"({max(0, global_deadline - now):.0f}s restantes)"
                    )
                if r_blk > speech_thr:
                    loud_streak += 1
                else:
                    loud_streak = 0
                if loud_streak >= loud_need:
                    parts = list(pre)
                    voice_log(
                        f"↑ Habla detectada ({loud_need} bloques sobre umbral) → grabando hasta pausa larga…"
                    )
                    break

        if parts is None:
            voice_log(
                f"Fallo: chunks_rx total={rx_stats['chunks']}  flags_callback={rx_stats['status_flags']}"
            )
            raise RuntimeError(
                "No se detectó habla a tiempo. Probá más cerca del mic o subí la entrada."
            )

        if stream_error[0]:
            raise RuntimeError(f"Micrófono: {stream_error[0]}")

        consecutive_silence_ms = 0.0
        started = time.monotonic()
        total_blocks = len(parts)
        last_rec_log = time.monotonic()

        while True:
            blk = audio_queue_get(audio_q, "grabación")
            parts.append(blk)
            total_blocks += 1
            r = _rms_int16(blk)
            if r <= silence_thr:
                consecutive_silence_ms += block_ms
            else:
                consecutive_silence_ms = 0.0

            now = time.monotonic()
            if now - last_rec_log >= 0.4:
                last_rec_log = now
                voice_log(
                    f"grabando  RMS={r:.2f}  pico={_peak_int16(blk)}  "
                    f"silencio_acum≈{consecutive_silence_ms:.0f} ms (corte ~{silence_sec * 1000:.0f} ms)"
                )

            elapsed = time.monotonic() - started
            if elapsed >= max_after_speech_sec:
                voice_log("Duración máxima tras hablar — cortando.")
                break
            min_audio_ms = 350
            if (
                consecutive_silence_ms >= silence_sec * 1000
                and total_blocks * block_ms >= min_audio_ms
            ):
                voice_log("Pausa larga detectada — fin de grabación.")
                break

        audio = np.concatenate(parts, axis=0)
        if audio.ndim == 2 and audio.shape[1] > 1:
            eng = np.sum(audio.astype(np.float64) ** 2, axis=0)
            audio_mono = audio[:, int(np.argmax(eng))].astype(np.int16)
        else:
            audio_mono = audio.astype(np.int16).ravel()
        peak = float(np.max(np.abs(audio_mono))) if audio_mono.size else 0.0
        voice_log(
            f"Fin  muestras_mono={audio_mono.shape[0]}  duración≈{audio_mono.shape[0] / samplerate:.2f}s  "
            f"pico≈{peak:.0f}  chunks_rx={rx_stats['chunks']}"
        )

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(audio_mono.tobytes())
    return buf.getvalue()

"""
Eva Launcher — Arranca el servidor y el cliente desde un solo punto de entrada.

Uso:
    python run.py           # modo normal
    python run.py --debug   # cliente en modo debug
"""

import subprocess
import sys
import time
import os
import urllib.request
import urllib.error
import signal

HEALTH_URL = "http://127.0.0.1:8000/health"
SERVER_TIMEOUT = 90   # segundos máximos esperando al servidor
POLL_INTERVAL = 1     # segundos entre intentos de health check


def wait_for_server(timeout: int = SERVER_TIMEOUT) -> bool:
    """Hace polling al /health hasta que el servidor responde o se agota el tiempo."""
    start = time.time()
    dots = 0
    while time.time() - start < timeout:
        try:
            with urllib.request.urlopen(HEALTH_URL, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(POLL_INTERVAL)
        print(".", end="", flush=True)
        dots += 1
    return False


def main():
    debug_flag = "--debug" in sys.argv
    python = sys.executable
    project_root = os.path.dirname(os.path.abspath(__file__))

    # ── 1. Iniciar servidor en background ─────────────────────────────────────
    print("🚀 Iniciando Eva Server...")
    server_proc = subprocess.Popen(
        [python, "-m", "src.server"],
        cwd=project_root,
        # El servidor imprime en su propia consola integrada
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    # Redirigir logs del servidor a stdout con prefijo para distinguirlos
    import threading

    def stream_server_logs():
        for line in server_proc.stdout:
            print(f"  [SERVER] {line}", end="", flush=True)

    log_thread = threading.Thread(target=stream_server_logs, daemon=True)
    log_thread.start()

    # ── 2. Esperar a que el servidor esté listo ────────────────────────────────
    print("⏳ Esperando servidor", end="", flush=True)
    ready = wait_for_server()

    if not ready:
        print("\n❌ El servidor no respondió en tiempo. Revisa los logs de arriba.")
        server_proc.terminate()
        sys.exit(1)

    print(f"\n✅ Eva Server online ({HEALTH_URL})\n")

    # ── 3. Iniciar cliente en primer plano ─────────────────────────────────────
    client_args = [python, "main.py"]
    if debug_flag:
        client_args.append("--debug")

    client_proc = subprocess.Popen(
        client_args,
        cwd=project_root,
        # Hereda stdin/stdout/stderr del proceso padre para interacción directa
    )

    # ── 4. Esperar al cliente y luego apagar el servidor ───────────────────────
    def shutdown(signum=None, frame=None):
        print("\n👋 Cerrando Eva...")
        client_proc.terminate()
        server_proc.terminate()
        try:
            client_proc.wait(timeout=5)
            server_proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            client_proc.kill()
            server_proc.kill()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        client_proc.wait()
    except KeyboardInterrupt:
        pass
    finally:
        print("\n🛑 Apagando Eva Server...")
        server_proc.terminate()
        try:
            server_proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server_proc.kill()
        print("✅ Eva apagada correctamente.")


if __name__ == "__main__":
    main()

import asyncio
import json
import sys
import uuid
import websockets
import os
import base64
from thefuzz import process
from colorama import init, Fore, Style
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from voice_capture import record_mic_to_wav_bytes, record_mic_until_long_pause

# Initialize colorama for cross-platform terminal colors
init(autoreset=True)


def _mime_from_audio_path(path: str) -> str:
    ext = os.path.splitext(path)[1].lower().lstrip(".")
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
    }.get(ext, "audio/wav")


def _voice_command_rest_from_chat(user_line: str):
    """
    Si la línea es comando de micrófono, devuelve el argumento (str, puede '').
    Si no, devuelve None.

    Misma lógica que `/voice`:
    - `voice` solo → '' (grabación con pausa automática, reinicio sin voz, etc.)
    - `/voice`, `/voice 8`, `/voice ruta.wav` → mismo comportamiento que antes.
    """
    s = user_line.strip()
    if not s:
        return None
    low = s.lower()
    if low.startswith("/voice"):
        return s[len("/voice") :].strip()
    if low == "voice":
        return ""
    return None


class EvaFileWatcher(FileSystemEventHandler):
    """
    Watches the local filesystem for changes and notifies the server.
    """
    def __init__(self, client, authorized_dir):
        self.client = client
        self.authorized_dir = authorized_dir

    def on_modified(self, event):
        if not event.is_directory:
            self._notify_server("modified", event.src_path)

    def on_created(self, event):
        if not event.is_directory:
            self._notify_server("created", event.src_path)

    def on_deleted(self, event):
        if not event.is_directory:
            self._notify_server("deleted", event.src_path)

    def _notify_server(self, event_type, full_path):
        rel_path = os.path.relpath(full_path, self.authorized_dir)
        # Avoid notifying about temporary files or the .venv folder
        if ".venv" in rel_path or rel_path.startswith("."):
            return
            
        # Since this is called from a synchronous watchdog thread, 
        # we use a thread-safe way to put the message in the event loop
        asyncio.run_coroutine_threadsafe(
            self.client.send_file_event(event_type, rel_path),
            self.client.loop
        )

class EvaClient:
    """
    Remote Client for the Eva Cognitive Server.
    Handles WebSocket communication, event streaming, and user interaction.
    """
    def __init__(self, server_url="ws://127.0.0.1:8000/ws/eva", session_id=None, debug_mode=False):
        # Authorized directory for file access (Security Boundary)
        self.authorized_dir = os.getcwd() 
        self.server_url = server_url
        self.session_id = session_id or f"session_{uuid.uuid4().hex[:8]}"
        self.websocket = None
        self.is_running = True
        self.authenticated = False
        self.debug_mode = debug_mode

    async def connect(self):
        """Establishes connection to the Eva Server with extended timeout."""
        url = f"{self.server_url}?session_id={self.session_id}"
        try:
            # Increase open_timeout to 20 seconds to avoid handshake timeouts on slow starts
            self.websocket = await websockets.connect(url, open_timeout=20)
            mode_msg = "DEBUG MODE" if self.debug_mode else "Standard"
            print(f"{Fore.CYAN}🔌 Connected to Eva Server | Session: {self.session_id} | Mode: {mode_msg}")
            print(
                f"{Fore.GREEN}🚀 Eva is online. Type 'exit'; '/debug'; "
                f"`voice` or `/voice` → mismo modo voz (pausa automática, reinicio si no hay habla); "
                f"`/voice N` segundos fijos; `/voice` + ruta → archivo.\n"
            )
        except Exception as e:
            print(f"{Fore.RED}❌ Connection failed: {str(e)}")
            sys.exit(1)

    async def receive_messages(self):
        """
        Listens for events from the server and handles them based on type.
        Implements the 'Narrator' and 'Token Streaming' UX.
        """
        try:
            async for message in self.websocket:
                data = json.loads(message)
                msg_type = data.get("type")

                if msg_type == "status":
                    # The Narrator: Node transitions
                    node = data.get("node", "system")
                    text = data.get("message", "")
                    if self.debug_mode:
                        print(f"\n{Fore.YELLOW}🧐 [{node}] {text}")

                elif msg_type == "token":
                    # Token Streaming: Print word by word
                    content = data.get("content", "")
                    if self.debug_mode:
                        print(content, end="", flush=True)

                elif msg_type == "chat":
                    # Final synthesized response
                    content = data.get("content", "")
                    print(f"\n{Fore.MAGENTA}Eva: {content}")

                elif msg_type == "transcription":
                    content = data.get("content", "")
                    print(f"\n{Fore.CYAN}🎤 Transcripción: {content}")

                elif msg_type == "command":
                    action = data.get("action")
                    if action == "find_file":
                        pattern = data.get("pattern", "")
                        dest_folder = data.get("destination_folder", "uploads")
                        await self.handle_find_file(pattern, dest_folder)
                    else:
                        if self.debug_mode:
                            print(f"\n{Fore.BLUE}🛠️ Server Request: {action}")

                elif msg_type == "auth_request":
                    # Trigger the login flow
                    message = data.get("message", "Identification required.")
                    print(f"\n{Fore.YELLOW}🔐 {message}")
                    await self.handle_auth_gate()

                elif msg_type == "auth_success":
                    user = data.get("user", "User")
                    role = data.get("role", "USER")
                    self.authenticated = True
                    print(f"\n{Fore.GREEN}✅ Authentication successful! Welcome, {user} ({role})")
                    print(
                        f"{Fore.GREEN}🚀 Eva's brain is now active. "
                        f"Chat: type `voice` or `/voice` for mic (smart pause).\n"
                    )

                elif msg_type == "auth_error":
                    error_msg = data.get("message", "Authentication failed.")
                    print(f"\n{Fore.RED}❌ {error_msg}")

        except websockets.exceptions.ConnectionClosed:
            print(f"\n{Fore.RED}🔌 Connection lost. Server closed the connection.")
            self.is_running = False

    async def handle_find_file(self, pattern: str, destination_folder: str):
        """
        Performs a fuzzy search in the local directory and uploads the best match.
        """
        print(f"\n{Fore.CYAN}🔍 Eva is searching for a file matching: '{pattern}'...")
        
        try:
            # 1. List all files in authorized directory
            all_files = []
            for root, _, files in os.walk(self.authorized_dir):
                for file in files:
                    # Get relative path for the search
                    full_path = os.path.join(root, file)
                    rel_path = os.path.relpath(full_path, self.authorized_dir)
                    all_files.append(rel_path)

            if not all_files:
                await self.websocket.send(json.dumps({
                    "type": "chat", 
                    "content": f"I couldn't find any files in the local directory to search."
                }))
                return

            # 2. Fuzzy Match to find the best candidate
            best_match, score = process.extractOne(pattern, all_files)
            
            # Threshold for matching (e.g., 60%)
            if score < 60:
                print(f"{Fore.RED}❌ No confident match found for '{pattern}' (Best score: {score}%)")
                await self.websocket.send(json.dumps({
                    "type": "chat", 
                    "content": f"I searched for '{pattern}' but couldn't find a file with a high enough similarity."
                }))
                return

            print(f"{Fore.GREEN}✅ Found best match: {best_match} (Score: {score}%)")
            
            # 3. Security Validation: Prevent Path Traversal
            # Resolve absolute paths to avoid ../ tricks
            abs_authorized = os.path.abspath(self.authorized_dir)
            abs_target = os.path.abspath(os.path.join(self.authorized_dir, best_match))
            
            # Verify that the target path is actually inside the authorized directory
            if os.path.commonpath([abs_authorized]) != os.path.commonpath([abs_authorized, abs_target]):
                print(f"{Fore.RED}🚨 SECURITY ALERT: Path traversal attempt detected!")
                print(f"{Fore.RED}Target: {abs_target} is outside of {abs_authorized}")
                await self.websocket.send(json.dumps({
                    "type": "chat", 
                    "content": "Security Error: The requested file is outside the authorized directory boundary."
                }))
                return

            # Now it's safe to read the file
            with open(abs_target, "rb") as f:
                file_content = f.read()
            
            # Encode to base64 for WebSocket transmission
            encoded_content = base64.b64encode(file_content).decode('utf-8')
            filename = os.path.basename(best_match)

            upload_payload = {
                "type": "file_upload",
                "filename": filename,
                "content": encoded_content,
                "destination_folder": destination_folder
            }
            
            await self.websocket.send(json.dumps(upload_payload))
            print(f"{Fore.CYAN}📤 Uploading {filename} to Eva's cloud storage...")

        except Exception as e:
            print(f"{Fore.RED}❌ Error during fuzzy search/upload: {str(e)}")
            await self.websocket.send(json.dumps({
                "type": "chat", 
                "content": f"An error occurred while trying to find and upload the file: {str(e)}"
            }))

    async def handle_auth_gate(self):
        """
        Handles the interactive login process required by the server.
        Now strictly reactive: only asks for password if the server explicitly fails the first attempt.
        """
        try:
            # 1. Request Identifier/Key
            identifier = await asyncio.get_event_loop().run_in_executor(
                None, lambda: input(f"{Fore.CYAN}🔑 Access Key or Username: ")
            )
            
            if not identifier:
                print(f"{Fore.RED}❌ Identifier cannot be empty.")
                return

            # Try first attempt (Master Key or Username)
            await self.websocket.send(json.dumps({
                "type": "auth_login",
                "identifier": identifier,
                "password": None
            }))
            
            # We wait for the receive_messages loop to process the response.
            # We use a small timeout to see if we got authenticated via Master Key.
            await asyncio.sleep(0.8)
            
            if not self.authenticated:
                # If we are still not authenticated, the server either:
                # a) Rejected the key (auth_error)
                # b) Needs a password for this user
                # We only ask for password if the user didn't just get an 'auth_success'
                import getpass
                password = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: getpass.getpass(f"{Fore.CYAN}Password for {identifier}: ")
                )
                await self.websocket.send(json.dumps({
                    "type": "auth_login",
                    "identifier": identifier,
                    "password": password
                }))
        except Exception as e:
            print(f"{Fore.RED}❌ Login flow error: {str(e)}")

    async def send_audio_payload(self, audio_bytes: bytes, mime_type: str = "audio/wav"):
        """Envía audio en base64 al servidor (misma clave que file_upload)."""
        payload = {
            "type": "audio",
            "mime_type": mime_type,
            "content": base64.b64encode(audio_bytes).decode("utf-8"),
        }
        await self.websocket.send(json.dumps(payload))

    async def handle_voice_command(self, rest: str):
        """
        `voice` o `/voice` (sin args) → record_mic_until_long_pause (pausa larga, reinicio cada ~2s sin voz).
        `/voice 8` → duración fija.
        `/voice ruta` → archivo local.
        """
        rest = (rest or "").strip()
        if not rest:
            silence = os.getenv("EVA_VOICE_SILENCE_SEC", "1.4")
            reset_w = os.getenv("EVA_VOICE_NO_SPEECH_RESET_SEC", "2.0")
            print(
                f"{Fore.CYAN}🎙️ Escuchando… si no hay voz, se reinicia cada ~{reset_w}s; "
                f"cuando hablás, graba hasta una pausa larga (~{silence}s silencio). "
                f"Máx. 45s esperando la primera palabra.\n"
                f"{Fore.WHITE}   Tip: mic no responde → doble clic `voice_test.bat` (o EVA_VOICE_INPUT_DEVICE=N)"
            )
            try:
                wav_bytes = await asyncio.get_event_loop().run_in_executor(
                    None, record_mic_until_long_pause
                )
            except RuntimeError as e:
                print(f"{Fore.RED}{e}")
                return
            await self.send_audio_payload(wav_bytes, "audio/wav")
            return

        try:
            duration = float(rest)
            if duration <= 0 or duration > 120:
                print(f"{Fore.RED}Duración inválida (usá entre 0 y 120 segundos).")
                return
            print(f"{Fore.CYAN}🎙️ Grabando {duration}s…")
            wav_bytes = await asyncio.get_event_loop().run_in_executor(
                None, lambda: record_mic_to_wav_bytes(duration)
            )
            await self.send_audio_payload(wav_bytes, "audio/wav")
            return
        except ValueError:
            pass

        path = rest.strip('"').strip("'")
        if not os.path.isfile(path):
            print(f"{Fore.RED}No existe el archivo: {path}")
            return
        with open(path, "rb") as f:
            raw = f.read()
        mime = _mime_from_audio_path(path)
        print(f"{Fore.CYAN}📎 Enviando audio: {path} ({mime})")
        await self.send_audio_payload(raw, mime)

    async def send_messages(self):
        """Handles user input and sends it to the server."""
        while self.is_running:
            if not self.authenticated:
                # Wait for the auth gate to be passed
                await asyncio.sleep(0.5)
                continue

            try:
                # Use run_in_executor to prevent input() from blocking the event loop
                prompt = f"{Fore.WHITE}[DEBUG] 👤 You: " if self.debug_mode else f"{Fore.WHITE}👤 You: "
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: input(prompt)
                )

                if user_input.lower() in ["exit", "quit"]:
                    await self.websocket.close()
                    self.is_running = False
                    break

                if user_input.strip().lower() == "/debug":
                    self.debug_mode = not self.debug_mode
                    status = "ON" if self.debug_mode else "OFF"
                    print(f"{Fore.CYAN}🛠️ Debug mode toggled {status}.")
                    continue

                voice_rest = _voice_command_rest_from_chat(user_input)
                if voice_rest is not None:
                    await self.handle_voice_command(voice_rest)
                    continue

                if not user_input.strip():
                    continue

                # Send as JSON protocol
                payload = {
                    "type": "chat",
                    "content": user_input
                }
                await self.websocket.send(json.dumps(payload))
                
            except Exception as e:
                print(f"{Fore.RED}❌ Error sending message: {str(e)}")
                break

    async def send_file_event(self, event_type: str, rel_path: str):
        """Sends a filesystem event to the server."""
        try:
            payload = {
                "type": "file_event",
                "event": event_type,
                "path": rel_path
            }
            await self.websocket.send(json.dumps(payload))
            print(f"\n{Fore.BLUE}🔔 [Watcher] Notified server: {event_type} -> {rel_path}")
        except Exception as e:
            print(f"{Fore.RED}❌ Error notifying file event: {str(e)}")

    async def run(self):
        """Main entry point for the client."""
        self.loop = asyncio.get_running_loop()
        await self.connect()
        
        # LocalWatcher disabled to avoid notification noise and redundant triggers
        # To reactivate, uncomment the following lines:
        # event_handler = EvaFileWatcher(self, self.authorized_dir)
        # observer = Observer()
        # observer.schedule(event_handler, self.authorized_dir, recursive=True)
        # observer.start()
        # print(f"{Fore.CYAN}👀 LocalWatcher active in: {self.authorized_dir}")

        try:
            # Run receiver and sender concurrently
            await asyncio.gather(
                self.receive_messages(),
                self.send_messages()
            )
        finally:
            # observer.stop()
            # observer.join()
            pass

def print_banner():
    print(f"{Fore.CYAN}")
    print(r"  ███████╗██╗   ██╗ █████╗      ██████╗ ███████╗")
    print(r"  ██╔════╝██║   ██║██╔══██╗    ██╔═══██╗██╔════╝")
    print(r"  █████╗  ██║   ██║███████║    ██║   ██║███████╗")
    print(r"  ██╔══╝  ╚██╗ ██╔╝██╔══██║    ██║   ██║╚════██║")
    print(r"  ███████╗ ╚████╔╝ ██║  ██║    ╚██████╔╝███████║")
    print(r"  ╚══════╝  ╚═══╝  ╚═╝  ╚═╝     ╚═════╝ ╚══════╝")
    print(f"{Fore.YELLOW}        Sistema Operativo Cognitivo  v2.0-beta{Style.RESET_ALL}")
    print(f"{Fore.WHITE}  {'─' * 50}{Style.RESET_ALL}\n")


if __name__ == "__main__":
    debug_flag = False
    if len(sys.argv) > 1 and sys.argv[1] == "--debug":
        debug_flag = True

    print_banner()
    client = EvaClient(debug_mode=debug_flag)
    try:
        asyncio.run(client.run())
    except KeyboardInterrupt:
        print(f"\n{Fore.YELLOW}👋 Disconnecting from Eva...")
    except Exception as e:
        print(f"{Fore.RED}❌ Fatal Client Error: {str(e)}")
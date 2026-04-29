import warnings
# Suprime avisos de Pydantic V1/3.14 para evitar bloqueos en el inicio
warnings.filterwarnings('ignore', category=UserWarning, module='pydantic')

import asyncio
import json
import os
import uuid
import base64
from typing import Dict, Any, Optional, Union
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
import uvicorn

# Project imports
from src.agents.graph import eva_graph
from src.agents.state import AgentState
from src.agents.nodes import memory_extraction_node
from src.core.cognitive_context import CognitiveContext
from src.core.database import db_manager
from src.core.storage_manager import storage_manager
from src.core.auth import auth_manager, UserContext
from src.core.system_kernel import kernel
from src.services.speech_service import transcribe_audio_bytes
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, BaseMessage

app = FastAPI(title="Eva Cognitive Server", version="2.0.0-beta")

class StateSerializer:
    """
    Handles the conversion between AgentState (with complex objects) 
    and JSON-serializable dictionaries for Firestore storage.
    """
    @staticmethod
    def serialize(state: AgentState) -> Dict[str, Any]:
        # Serialize messages
        serialized_messages = []
        for msg in state.get("messages", []):
            msg_dict = {
                "type": msg.__class__.__name__,
                "content": msg.content,
            }
            # Force tool_calls to be a list of simple dicts to avoid Firestore errors
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                clean_tool_calls = []
                for tc in msg.tool_calls:
                    if isinstance(tc, dict):
                        clean_tool_calls.append(tc)
                    else:
                        # Convert complex LiteLLM objects to dicts
                        tc_dict = {
                            "name": getattr(tc, "name", getattr(tc, "function", {}).get("name", "unknown")),
                            "args": getattr(tc, "args", getattr(tc, "function", {}).get("arguments", {})),
                            "id": getattr(tc, "id", "unknown")
                        }
                        clean_tool_calls.append(tc_dict)
                msg_dict["tool_calls"] = clean_tool_calls
                
            if hasattr(msg, "tool_call_id"):
                msg_dict["tool_call_id"] = msg.tool_call_id
            serialized_messages.append(msg_dict)

        # Serialize cognitive context
        cog_ctx = state.get("cognitive_context")
        cog_state = cog_ctx.state if cog_ctx else {}

        return {
            "messages": serialized_messages,
            "user_name": state.get("user_name", "User"),
            "user_role": state.get("user_role", "USER"),
            "session_id": state.get("session_id", ""),
            "background_jobs": state.get("background_jobs", {}),
            "pending_notifications": state.get("pending_notifications", []),
            "last_trigger": state.get("last_trigger", "user"),
            "plan": state.get("plan"),
            "context": state.get("context", {}),
            "current_step": state.get("current_step", 0),
            "artifacts": state.get("artifacts", {}),
            "is_complete": state.get("is_complete", False),
            "cognitive_context": cog_state
        }

    @staticmethod
    def deserialize(data: Dict[str, Any]) -> AgentState:
        # Deserialize messages
        messages = []
        for m in data.get("messages", []):
            m_type = m.get("type")
            content = m.get("content") or ""
            if m_type == "AIMessage":
                msg = AIMessage(content=content)
                if "tool_calls" in m:
                    msg.tool_calls = m["tool_calls"]
            elif m_type == "HumanMessage":
                msg = HumanMessage(content=content)
            elif m_type == "ToolMessage":
                msg = ToolMessage(content=content, tool_call_id=m.get("tool_call_id"))
            else:
                msg = HumanMessage(content=content)
            messages.append(msg)

        # Deserialize cognitive context
        cog_ctx = CognitiveContext()
        cog_ctx.state = data.get("cognitive_context", cog_ctx.state)

        return {
            "messages": messages,
            "user_name": data.get("user_name", "User"),
            "user_role": data.get("user_role", "USER"),
            "session_id": data.get("session_id", ""),
            "background_jobs": data.get("background_jobs", {}),
            "pending_notifications": data.get("pending_notifications", []),
            "last_trigger": data.get("last_trigger", "user"),
            "plan": data.get("plan"),
            "context": data.get("context", {}),
            "current_step": data.get("current_step", 0),
            "artifacts": data.get("artifacts", {}),
            "is_complete": data.get("is_complete", False),
            "cognitive_context": cog_ctx
        }

async def handle_kernel_event(session_id: str, event_msg: Any):
    """
    Callback function that the Kernel calls to wake up the agent.
    Injects a system event into the agent's input queue.
    """
    if session_id in ACTIVE_SESSIONS:
        safe_payload = event_msg
        if isinstance(event_msg, dict):
            try:
                safe_payload = json.dumps(event_msg)
            except Exception:
                safe_payload = str(event_msg)
        print(f"🔔 [Kernel Event] Waking up Eva for session {session_id}: {safe_payload}")
        session_record = ACTIVE_SESSIONS[session_id]
        input_queue = session_record["input_queue"]
        event_entry = {
            "type": "SYSTEM_INTERRUPT",
            "payload": safe_payload,
        }
        await input_queue.put(event_entry)
        
        # Trigger autonomous execution if the loop isn't already running a turn
        loop_task = session_record.get("loop_task")
        if loop_task is None or loop_task.done():
            # Ensure only one loop is ever created per session to prevent event loop saturation
            session_record["loop_task"] = asyncio.create_task(
                eva_agent_loop(session_id, input_queue, session_record["output_queue"], session_record["user_context"])
            )
    else:
        print(f"⚠️ [Kernel Event] Event received for session {session_id}, but no active loop found.")

class SessionManager:
    """
    Manages the persistence of AgentState in Firestore.
    """
    async def save_session(self, session_id: str, state: AgentState):
        db = await db_manager.get_firestore_db()
        data = StateSerializer.serialize(state)
        db.collection("sessions").document(session_id).set(data, merge=True)

    async def load_session(self, session_id: str) -> Optional[AgentState]:
        db = await db_manager.get_firestore_db()
        doc = db.collection("sessions").document(session_id).get()
        if doc.exists:
            return StateSerializer.deserialize(doc.to_dict())
        return None

session_manager = SessionManager()

# Global registry to maintain agent loops across reconnections
# Format: { session_id: {"loop_task": Task, "input_queue": Queue, "output_queue": Queue, "user_context": UserContext} }
ACTIVE_SESSIONS = {}

async def eva_agent_loop(session_id: str, input_queue: asyncio.Queue, output_queue: asyncio.Queue, user_context: UserContext):
    """
    Background loop that processes messages from the queue and runs the LangGraph.
    Now decoupled from a specific WebSocket instance to allow reconnections.
    """
    # Initialize or recover state
    state = await session_manager.load_session(session_id)
    if not state:
        state = {
            "messages": [],
            "user_name": user_context.name,
            "user_role": user_context.role,
            "user_id": user_context.uid,
            "user_permissions": user_context.permissions,
            "user_profile": user_context.preferences,
            "plan": None,
            "context": {},
            "current_step": 0,
            "artifacts": {},
            "is_complete": False,
            "background_jobs": {},
            "pending_notifications": [],
            "last_trigger": "user",
            "session_id": session_id,
            "cognitive_context": CognitiveContext()
        }
    else:
        # Update state with current authenticated user context to ensure consistency
        state["user_name"] = user_context.name
        state["user_role"] = user_context.role
        state["user_id"] = user_context.uid
        state["user_permissions"] = user_context.permissions
        state["user_profile"] = user_context.preferences
        state.setdefault("background_jobs", {})
        state.setdefault("pending_notifications", [])
        state.setdefault("last_trigger", "user")
        state["session_id"] = session_id

    # Load Personality Configuration from Firestore
    await state["cognitive_context"].load_personality_from_config()
    
    try:
        while True:
            try:
                # Add a timeout to prevent the loop from hanging indefinitely 
                # and allow it to check for shutdown or other signals
                user_msg = await asyncio.wait_for(input_queue.get(), timeout=3600)
                if user_msg == "SHUTDOWN":
                    break

                if isinstance(user_msg, dict) and user_msg.get("type") == "SYSTEM_INTERRUPT":
                    payload = user_msg.get("payload", "")
                    try:
                        parsed = json.loads(payload)
                    except Exception:
                        parsed = payload

                    if isinstance(parsed, dict) and parsed.get("type") == "PROCESS_BATCH":
                        summaries = []
                        for evt in parsed.get("events", []):
                            summaries.append(f"PID {evt.get('pid')}: {evt.get('task_name')} (pending={evt.get('pending')})")
                        content = "[SYSTEM_EVENT] Kernel completó procesos en lote -> " + "; ".join(summaries)
                    else:
                        content = f"[SYSTEM_EVENT] {payload}"
                    state["last_trigger"] = "system"
                else:
                    content = user_msg
                    state["last_trigger"] = "user"

                state["messages"].append(HumanMessage(content=content))
                
                final_state = None
                is_thinking = False
                
                try:
                    async for event in eva_graph.astream_events(state, version="v2"):
                        kind = event["event"]
                        
                        if kind == "on_chain_start":
                            name = event["name"]
                            if name == "context_retrieval":
                                await output_queue.put({"type": "status", "node": "memory", "message": "Performing Consciousness Pulse..."})
                            elif name == "planner":
                                await output_queue.put({"type": "status", "node": "planner", "message": "Analyzing task and creating plan..."})
                            elif name == "executor":
                                await output_queue.put({"type": "status", "node": "executor", "message": "Executing current step..."})
                            elif name == "reflection":
                                await output_queue.put({"type": "status", "node": "reflection", "//LSP_FIX": "Validating result..."})
                                await output_queue.put({"type": "status", "node": "reflection", "message": "Validating result..."})
                        
                        if kind == "on_tool_start" and event["name"] == "request_local_file":
                            tool_input = event["data"].get("input", {})
                            pattern = tool_input.get("pattern", "")
                            dest = tool_input.get("destination_folder", "uploads")
                            await output_queue.put({
                                "type": "command", 
                                "action": "find_file", 
                                "pattern": pattern, 
                                "destination_folder": dest
                            })
                        
                        if kind == "on_chat_model_stream":
                            content_chunk = event["data"]["chunk"].content
                            if content_chunk:
                                while content_chunk:
                                    if not is_thinking:
                                        if "<thought>" in content_chunk:
                                            parts = content_chunk.split("<thought>", 1)
                                            if parts[0]:
                                                await output_queue.put({"type": "token", "content": parts[0]})
                                            is_thinking = True
                                            content_chunk = parts[1]
                                        else:
                                            if "</thought>" in content_chunk:
                                                parts = content_chunk.split("</thought>", 1)
                                                if parts[0]:
                                                    await output_queue.put({"type": "token", "content": parts[0]})
                                                is_thinking = False
                                                content_chunk = parts[1]
                                            else:
                                                await output_queue.put({"type": "token", "content": content_chunk})
                                                content_chunk = ""
                                    else:
                                        if "</thought>" in content_chunk:
                                            parts = content_chunk.split("</thought>", 1)
                                            if parts[0]:
                                                await output_queue.put({"type": "status", "node": "consciousness", "message": parts[0]})
                                            is_thinking = False
                                            content_chunk = parts[1]
                                        else:
                                            await output_queue.put({"type": "status", "node": "consciousness", "message": content_chunk})
                                            content_chunk = ""
                        
                        if kind == "on_chain_end" and event["name"] == "LangGraph":
                            final_state = event["data"]["output"]
                            # Trigger background memory extraction after the graph finishes
                            # This ensures the user gets the response immediately while Eva learns in the background
                            asyncio.create_task(memory_extraction_node(final_state))

                    if final_state:
                        state = final_state
                        last_msg = state.get("messages", [])[-1]
                        if last_msg and hasattr(last_msg, "content"):
                            import re
                            msg_content = last_msg.content or ""
                            clean_content = re.sub(r'<thought>.*?</thought>', '', msg_content, flags=re.DOTALL | re.IGNORECASE)
                            clean_content = re.sub(r'(?im)^\s*(thought|pensamiento)\s*:\s*.*$', '', clean_content).strip()
                            await output_queue.put({"type": "chat", "content": clean_content})

                except Exception as e:
                    print(f"🚨 [Agent Loop] Graph Execution Error: {str(e)}")
                    await output_queue.put({
                        "type": "chat", 
                        "content": "Lo siento, tuve un problema técnico procesando esta solicitud. Por favor, intenta de nuevo o replantea la pregunta."
                    })
                    state["plan"] = None
                    state["current_step"] = 0

                await session_manager.save_session(session_id, state)

            except Exception as e:
                print(f"❌ [Agent Loop] Error procesando mensaje: {str(e)}")
                await output_queue.put({"type": "chat", "content": "Hubo un error al procesar tu mensaje."})
                
    except Exception as e:
        print(f"❌ Agent Loop Error Crítico: {str(e)}")
    finally:
        await session_manager.save_session(session_id, state)

@app.websocket("/ws/eva")
async def websocket_endpoint(
    websocket: WebSocket, 
    session_id: str = Query(..., description="Unique ID for the user session")
):
    await websocket.accept()
    print(f"🔌 WebSocket connection established. Session: {session_id}")

    # --- AUTH GATE ---
    authenticated = False
    user_context = None

    try:
        while not authenticated:
            # 1. Request authentication from client
            await websocket.send_json({
                "type": "auth_request", 
                "message": "Identifícate para entrar al Cerebro."
            })
            
            # 2. Wait for login attempt
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "auth_login":
                    input_text = msg.get("identifier", "")
                    password = msg.get("password", None)
                    
                    # Validate using AuthManager (Hybrid Logic)
                    user_context = await auth_manager.authenticate_session(input_text, password)
                    
                    if user_context:
                        authenticated = True
                        await websocket.send_json({
                            "type": "auth_success", 
                            "user": user_context.name, 
                            "role": user_context.role
                        })
                        print(f"✅ User authenticated: {user_context.name} ({user_context.role})")
                    else:
                        await websocket.send_json({
                            "type": "auth_error", 
                            "message": "Credenciales inválidas. Intenta de nuevo."
                        })
                else:
                    await websocket.send_json({
                        "type": "auth_error", 
                        "message": "Formato de login incorrecto."
                    })
            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": "auth_error", 
                    "message": "Error de formato en el login."
                })

    except WebSocketDisconnect:
        print(f"🔌 Connection lost during authentication. Session: {session_id}")
        return
    except Exception as e:
        print(f"❌ Auth Gate Error: {str(e)}")
        await websocket.close()
        return

    # --- START AGENT LOOP ---
    # CRITICAL: Ensure we only start the agent loop AFTER successful authentication
    if not authenticated or user_context is None:
        print(f"🚨 [SECURITY] Attempt to start agent loop without valid authentication for session {session_id}")
        await websocket.close()
        return

    # Session Persistence: Check if there's an active loop for this session
    if session_id in ACTIVE_SESSIONS:
        print(f"♻️  Reconnecting to existing session: {session_id}")
        session_data = ACTIVE_SESSIONS[session_id]
        input_queue = session_data["input_queue"]
        output_queue = session_data["output_queue"]
        loop_task = session_data["loop_task"]
    else:
        print(f"🆕 Creating new agent loop for session: {session_id}")
        input_queue = asyncio.Queue()
        output_queue = asyncio.Queue()
        loop_task = asyncio.create_task(eva_agent_loop(session_id, input_queue, output_queue, user_context))
        ACTIVE_SESSIONS[session_id] = {
            "loop_task": loop_task,
            "input_queue": input_queue,
            "output_queue": output_queue,
            "user_context": user_context
        }

    try:
        def format_paragraphs(text: str) -> str:
            """
            Simple formatter to ensure paragraphs are separated and lists remain readable
            before sending to the WebSocket client.
            """
            if not isinstance(text, str):
                return text
            # Ensure bullet lists have line breaks
            text = text.replace("* ", "\n* ")
            text = text.replace("- ", "\n- ")
            # Collapse multiple blank lines
            text = '\n'.join([line.rstrip() for line in text.splitlines()])
            return text.strip()

        async def read_from_client():
            while True:
                data = await websocket.receive_text()
                try:
                    msg = json.loads(data)
                    if msg.get("type") == "chat":
                        await input_queue.put(msg.get("content", ""))
                    elif msg.get("type") == "file_upload":
                        filename = msg.get("filename", "unknown_file")
                        content_b64 = msg.get("content", "")
                        dest_folder = msg.get("destination_folder", "uploads")
                        try:
                            file_bytes = base64.b64decode(content_b64)
                            remote_path = f"{dest_folder.strip('/')}/{filename}"
                            url = await storage_manager.upload_from_bytes(
                                data=file_bytes,
                                remote_path=remote_path,
                                filename=filename
                            )
                            print(f"✅ Received and stored file from client: {filename} -> {url}")
                            await input_queue.put(f"SYSTEM: The requested file '{filename}' has been uploaded and is now available at {remote_path}.")
                        except Exception as e:
                            print(f"❌ Error processing file_upload: {str(e)}")
                    elif msg.get("type") == "file_event":
                        event = msg.get("event", "unknown")
                        path = msg.get("path", "unknown")
                        await input_queue.put(f"SYSTEM NOTIFICATION: A local file was {event}: {path}. You may want to request an upload if this is relevant to your current task.")
                    elif msg.get("type") == "command":
                        await input_queue.put(f"[COMMAND: {msg.get('action')}] {msg.get('content', '')}")
                    elif msg.get("type") == "audio":
                        content_b64 = msg.get("content", "")
                        mime_hint = msg.get("mime_type") or msg.get("format")
                        try:
                            raw = base64.b64decode(content_b64)
                            await websocket.send_json({
                                "type": "status",
                                "node": "speech",
                                "message": "Transcribiendo audio…",
                            })
                            text = await asyncio.to_thread(
                                transcribe_audio_bytes, raw, mime_hint
                            )
                            if text:
                                await websocket.send_json({
                                    "type": "transcription",
                                    "content": text,
                                })
                                await input_queue.put(text)
                            else:
                                await websocket.send_json({
                                    "type": "chat",
                                    "content": "No se detectó habla en el audio. Prueba de nuevo con más volumen o duración.",
                                })
                        except Exception as e:
                            print(f"❌ Error processing audio: {str(e)}")
                            await websocket.send_json({
                                "type": "chat",
                                "content": f"No pude transcribir el audio: {str(e)}",
                            })
                except json.JSONDecodeError:
                    await input_queue.put(data)

        async def write_to_client():
            while True:
                msg = await output_queue.get()
                # Improve readability for chat outputs
                if msg.get("type") == "chat" and isinstance(msg.get("content"), str):
                    msg["content"] = format_paragraphs(msg["content"])
                await websocket.send_json(msg)

        await asyncio.gather(read_from_client(), write_to_client())

    except WebSocketDisconnect:
        print(f"🔌 WebSocket disconnected. Session: {session_id}")
        await input_queue.put("SHUTDOWN")
    except Exception as e:
        print(f"❌ WebSocket Error: {str(e)}")
    finally:
        await loop_task

@app.get("/health")
async def health_check():
    return {"status": "online", "agent": "Eva 2.0.0-beta"}

async def startup():
    """
    Full server initialization sequence:
    1. Register static toolbox services in the Kernel.
    2. Boot MCP ecosystem and inject MCP tools into the toolbox.
    """
    kernel.event_callback = handle_kernel_event
    await kernel.register_services()

    try:
        from init_mcp import init_mcp_servers
        await init_mcp_servers()
        # Re-register services so Kernel picks up the newly injected MCP tools
        await kernel.register_services()
        print("✅ MCP ecosystem loaded and registered in Kernel.")
    except Exception as e:
        print(f"⚠️  MCP ecosystem failed to load (non-fatal): {e}")

if __name__ == "__main__":
    print("🚀 Eva Server starting with Proactive Kernel Notifications and Service Registry...")
    asyncio.run(startup())
    uvicorn.run(app, host="0.0.0.0", port=8000)

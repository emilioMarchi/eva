import asyncio
import uuid
import logging
import inspect
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from datetime import datetime

# Configure logging for the Kernel
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("EvaKernel")

@dataclass
class ProcessInfo:
    pid: str
    task_name: str
    status: str  # "RUNNING", "COMPLETED", "FAILED", "PAUSED"
    start_time: datetime
    session_id: str
    user_role: str
    user_id: Optional[str] = None
    result: Any = None
    error: Optional[str] = None

class EvaSystemKernel:
    """
    Singleton Kernel that manages the 'Operating System' layer of Eva.
    Handles process tracking, context buffering, and dual-channel memory coordination.
    ACTS AS THE CENTRAL SERVICE PROVIDER (The "OS" Heart).
    """
    # SECURITY POLICY: Define which services require which privileges
    CRITICAL_SERVICES = ["delete_document", "update_cognitive_context", "add_cognitive_note", "get_system_processes"]
    OPERATIONAL_SERVICES = ["upload_document", "create_document", "register_as_program"]
    PUBLIC_SERVICES = ["list_files_in_folder", "search_knowledge", "query_cognitive_context", "download_document", "simulate_heavy_task"]

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(EvaSystemKernel, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        
        # Callback function to notify the server of critical events
        self.event_callback = None
        
        # Service Registry: Maps service names to their implementation functions
        self.service_registry: Dict[str, Any] = {}
        
        # Process Management
        self.process_table: Dict[str, ProcessInfo] = {}
        
        # Context Buffer: Stores raw technical results that shouldn't enter the chat history
        # Format: { session_id: [ { "pid": pid, "data": result, "timestamp": ts } ] }
        self.context_buffer: Dict[str, List[Dict[str, Any]]] = {}
        self.pending_interrupts: Dict[str, List[Dict[str, Any]]] = {}
        
        self._initialized = True
        logger.info("🚀 EvaSystemKernel initialized. OS Layer Active.")

    async def register_services(self):
        """
        Loads services from the unified Toolbox.
        """
        try:
            from src.agents.tools_registry import _toolbox
            self.service_registry.update(_toolbox.get_for_kernel())
            logger.info(f"🛠️  Kernel: Registered {len(self.service_registry)} system services from Toolbox.")
        except Exception as e:
            logger.error(f"🚨 Kernel: Failed to register services: {e}")

    # --- Service Execution Layer ---

    async def execute_service(
        self,
        session_id: str,
        service_name: str,
        args: Optional[Dict[str, Any]],
        user_role: str = "USER",
        user_permissions: Optional[List[str]] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        The central gateway for all system actions. 
        Validates security, executes, and reports the result of a system service.
        """
        logger.info(
            f"⚙️  [SYS_CALL] Session {session_id} ({user_role}) requests service: {service_name} with args {args}"
        )

        permissions = user_permissions or []
        call_args = dict(args or {})
        requested_service = service_name
        resolved_service = service_name
        
        # Compatibilidad: aceptar formato "server.tool" para tools MCP.
        # Internamente el registry guarda solo el nombre corto (tool).
        if resolved_service not in self.service_registry and "." in resolved_service:
            _, short_name = resolved_service.split(".", 1)
            if short_name in self.service_registry:
                resolved_service = short_name
        
        # 1. Service Existence Check
        if resolved_service not in self.service_registry:
            return {
                "success": False,
                "status": "NOT_FOUND",
                "service": requested_service,
                "error": f"Service '{requested_service}' not found in System Kernel registry.",
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id,
            }
        
        # 2. SECURITY GATE: Role-Based Access Control (RBAC)
        if resolved_service in self.CRITICAL_SERVICES and user_role != "ADMIN":
            logger.warning(f"🚨 [SECURITY] Blocked critical service {resolved_service} for non-ADMIN user {user_role}")
            return {
                "success": False,
                "status": "SECURITY_ERROR",
                "service": requested_service,
                "error": f"Security Error: Service '{resolved_service}' requires ADMIN privileges.",
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id,
            }
            
        if resolved_service in self.OPERATIONAL_SERVICES and user_role != "ADMIN" and "can_write" not in permissions:
            logger.warning(f"🚨 [SECURITY] Blocked operational service {resolved_service} for user without 'can_write' permission")
            return {
                "success": False,
                "status": "SECURITY_ERROR",
                "service": requested_service,
                "error": f"Security Error: Service '{resolved_service}' requires 'can_write' permission.",
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id,
            }

        try:
            tool = self.service_registry[resolved_service]

            # Inspect the underlying function's signature, not the Tool.execute wrapper
            try:
                sig = inspect.signature(tool.func)
                # Force injection of session_id if the actual implementation requires it
                if "session_id" in sig.parameters:
                    call_args["session_id"] = session_id
                if "user_role" in sig.parameters and "user_role" not in call_args:
                    call_args["user_role"] = user_role
                if "user_id" in sig.parameters and "user_id" not in call_args:
                    call_args["user_id"] = user_id
            except (ValueError, TypeError):
                pass

            # Execute via the Tool wrapper
            result = await tool.execute(**call_args)

            result_status = "SUCCESS"
            pid = None
            if isinstance(result, dict):
                if result.get("status"):
                    result_status = result.get("status", "SUCCESS").upper()
                pid = result.get("pid")
            success = result_status in ("SUCCESS", "DELEGATED")
            
            # Mantener JSON estructurado para herramientas.
            # Convertir a YAML aquí rompe pedidos de "JSON crudo" y dificulta el chaining.
            report_data = result

            # Return a SystemReport object
            return {
                "success": success,
                "status": result_status,
                "service": requested_service,
                "resolved_service": resolved_service,
                "data": report_data,
                "pid": pid,
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id
            }
        except Exception as e:
            logger.error(f"🚨 [SYS_ERROR] Service {resolved_service} failed: {e}")
            return {
                "success": False,
                "status": "FAILED",
                "service": requested_service,
                "error": str(e),
                "timestamp": datetime.now().isoformat(),
                "session_id": session_id
            }

    # --- Process Management ---

    def spawn_process(self, session_id: str, task_name: str, task_coro, user_role: str = "USER", user_id: Optional[str] = None) -> str:
        """
        Assigns a PID, registers a new background task, and executes it.
        session_id: The ID of the session that triggered the process.
        task_coro: The async function to be executed in the background.
        """
        pid = f"PID_{uuid.uuid4().hex[:6].upper()}"
        self.process_table[pid] = ProcessInfo(
            pid=pid,
            task_name=task_name,
            status="RUNNING",
            start_time=datetime.now(),
            session_id=session_id,
            user_role=user_role,
            user_id=user_id,
        )
        
        # Execute the task in the background
        async def wrapper():
            try:
                result = await task_coro()
                # Use the session_id passed at spawn time
                self.push_to_buffer(session_id, pid, result)
                await self.update_process(pid, "COMPLETED", result=result)
            except Exception as e:
                logger.error(f"🚨 Kernel: Process {pid} failed: {e}")
                error_payload = {"success": False, "error": str(e)}
                self.push_to_buffer(session_id, pid, error_payload)
                await self.update_process(pid, "FAILED", error=str(e))

        import asyncio
        asyncio.create_task(wrapper())
        
        logger.info(f"⚙️  Kernel: Spawned and started process {pid} for task '{task_name}' (Session: {session_id})")
        return pid

    async def update_process(self, pid: str, status: str, result: Any = None, error: Optional[str] = None):
        """Updates the status of a running process."""
        if pid in self.process_table:
            proc = self.process_table[pid]
            proc.status = status
            proc.result = result
            proc.error = error
            logger.info(f"⚙️  Kernel: Process {pid} updated to {status}")
        else:
            logger.error(f"🚨 Kernel: Attempted to update unknown PID {pid}")

    # --- Context Buffer Management ---

    def push_to_buffer(self, session_id: str, pid: str, data: Any):
        """Pushes raw technical data to the buffer for the agent to read later."""
        if session_id not in self.context_buffer:
            self.context_buffer[session_id] = []
        
        task_name = self.process_table.get(pid).task_name if pid in self.process_table else "Unknown"

        self.context_buffer[session_id].append({
            "pid": pid,
            "task_name": task_name,
            "data": data,
            "timestamp": datetime.now().isoformat()
        })
        logger.info(f"📦 Kernel: Data pushed to ContextBuffer for session {session_id} (PID: {pid})")
        
        # TRIGGER: Notify the server that a background process has finished
        if self.event_callback:
            import asyncio
            try:
                buffer_size = len(self.context_buffer.get(session_id, []))
                event_payload = {
                    "type": "PROCESS_COMPLETE",
                    "pid": pid,
                    "task_name": task_name,
                    "timestamp": datetime.now().isoformat(),
                    "pending": buffer_size,
                }
                pending_list = self.pending_interrupts.setdefault(session_id, [])
                pending_list.append(event_payload)

                # Trigger immediately if buffer is empty or threshold exceeded
                if buffer_size <= 1 or len(pending_list) >= 3:
                    payloads = self.pending_interrupts.pop(session_id, [])
                    asyncio.create_task(self.event_callback(session_id, {
                        "type": "PROCESS_BATCH",
                        "events": payloads,
                    }))
            except Exception as e:
                logger.error(f"🚨 Kernel: Failed to trigger event callback: {e}")

    def pop_buffer(self, session_id: str) -> List[Dict[str, Any]]:
        """Retrieves and clears all pending data from the buffer for a session."""
        data = self.context_buffer.get(session_id, [])
        self.context_buffer[session_id] = []
        self.pending_interrupts.pop(session_id, None)
        return data

    def get_system_telemetry(self) -> Dict[str, Any]:
        """
        Retrieves a snapshot of the current system state.
        """
        return {
            "cpu_load": "Low",  # Simulated
            "active_pids": list(self.process_table.keys()),
            "memory_status": "Optimal",  # Simulated
            "kernel_status": "STABLE" if not self.pending_interrupts else "BUSY",
            "buffer_load": sum(len(v) for v in self.context_buffer.values())
        }

    def _dict_to_yaml(self, data: Any, indent: int = 0) -> str:
        """Helper to convert a dictionary to a telegraphic YAML-like string."""
        lines = []
        spacing = "  " * indent
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, (dict, list)):
                    lines.append(f"{spacing}{k}:")
                    lines.append(self._dict_to_yaml(v, indent + 1))
                else:
                    lines.append(f"{spacing}{k}: {v}")
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, (dict, list)):
                    lines.append(f"{spacing}-")
                    lines.append(self._dict_to_yaml(item, indent + 1))
                else:
                    lines.append(f"{spacing}- {item}")
        else:
            lines.append(f"{spacing}{data}")
        return "\n".join(lines)

    def get_telemetry_yaml(self) -> str:
        """
        Returns a telegraphic YAML summary of the system state for the LLM.
        """
        telemetry = self.get_system_telemetry()
        yaml_content = self._dict_to_yaml(telemetry)
        return f"--- KERNEL TELEMETRY (YAML) ---\n{yaml_content}\n-----------------------------"

    # --- Executive Summary Logic ---

    def generate_executive_summary(self, logs: List[Dict[str, Any]]) -> str:
        """
        Transforms raw technical logs into a concise summary for the LLM.
        This prevents the LLM from seeing massive JSONs and reduces token usage.
        """
        if not logs:
            return "No technical logs to summarize."
        
        summary = ["Executive Summary of System Operations:"]
        for i, log in enumerate(logs, 1):
            # Extract only the essential part of the log
            content = log.get("content", "No content")
            if isinstance(content, dict):
                # If it's a JSON, we just mention the keys or a short snippet
                summary.append(f"{i}. Tool executed. Result: {list(content.keys()) if content else 'Empty'}")
            else:
                # If it's text, we take the first 100 chars
                snippet = (content[:100] + '...') if len(content) > 100 else content
                summary.append(f"{i}. {snippet}")
        
        return "\n".join(summary)

# Global Singleton Instance
kernel = EvaSystemKernel()
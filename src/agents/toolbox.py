from typing import Any, Callable, Dict, List, Optional, get_type_hints
import inspect
import asyncio
from dataclasses import dataclass, field

@dataclass
class Tool:
    """
    Representación atómica de una herramienta.
    """
    name: str
    func: Callable
    description: str = ""
    access: str = "all"  # "all" | "user" | "system"
    roles: List[str] = field(default_factory=lambda: [])  # Roles específicos que pueden acceder
    requires_permission: Optional[str] = None  # ej: "can_write"
    source: str = "native"  # "native" | nombre del servidor MCP (ej: "filesystem", "fetch")
    input_schema: Optional[Dict[str, Any]] = None  # Schema JSON real (MCP tools)

    def get_spec(self) -> Dict[str, Any]:
        """
        Genera la especificación JSON para el LLM.
        Si input_schema está disponible (tools MCP), lo usa directamente.
        De lo contrario, introspecciona la firma Python.
        """
        if self.input_schema:
            # Usar el schema real del servidor MCP, limpiando campos incompatibles
            clean_schema = {k: v for k, v in self.input_schema.items() if k != "$schema"}
            return {
                "type": "function",
                "function": {
                    "name": self.name,
                    "description": self.description or f"Tool: {self.name}",
                    "parameters": clean_schema
                }
            }

        # Introspección de firma Python para tools nativas
        sig = inspect.signature(self.func)
        properties = {}
        required = []

        try:
            hints = get_type_hints(self.func)
        except Exception:
            hints = {}

        params = list(sig.parameters.keys())
        for param_name in params:
            if param_name in ("session_id", "user_role", "user_id"):
                continue

            param = sig.parameters[param_name]
            # Ignorar **kwargs — no es un parámetro real para el LLM
            if param.kind == inspect.Parameter.VAR_KEYWORD:
                continue

            annotation = hints.get(param_name, param.annotation if param.annotation != inspect.Parameter.empty else Any)
            
            type_map = {
                str: "string",
                int: "integer",
                float: "number",
                bool: "boolean",
                list: "array",
                dict: "object",
                Any: "string"
            }
            
            if hasattr(annotation, "__origin__"):
                origin = annotation.__origin__
                if origin == list:
                    json_type = "array"
                elif origin == dict:
                    json_type = "object"
                else:
                    json_type = type_map.get(origin, "string")
            else:
                json_type = type_map.get(annotation, "string")

            default_is_required = param.default in (inspect.Parameter.empty, None)
            if default_is_required and param_name not in hints:
                required.append(param_name)

            properties[param_name] = {
                "type": json_type,
                "description": f"Parameter {param_name}"
            }

        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description or f"Tool: {self.name}",
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": required
                }
            }
        }

    async def execute(self, **kwargs) -> Any:
        """Ejecuta la función de la herramienta."""
        sig = inspect.signature(self.func)
        params = list(sig.parameters.keys())

        if asyncio.iscoroutinefunction(self.func):
            return await self.func(**kwargs)
        return self.func(**kwargs)


class Toolbox:
    """
    Fuente única de verdad para todas las herramientas.
    """
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._tools: Dict[str, Tool] = {}
        self._initialized = True

    def register(self, tool: Tool):
        """Registra una herramienta en la caja."""
        self._tools[tool.name] = tool

    def get_tool(self, name: str) -> Optional[Tool]:
        """Recupera una herramienta específica por su nombre."""
        return self._tools.get(name)

    def get_all(self) -> List[Tool]:
        """Devuelve todas las herramientas."""
        return list(self._tools.values())

    def get_for_agent(self, role: str = "USER", permissions: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """
        Devuelve especificaciones filtradas para el Agente.
        """
        specs = []
        perms = permissions or []
        for tool in self._tools.values():
            if tool.access == "system":
                continue
            if tool.roles and role not in tool.roles:
                continue
            if tool.requires_permission and tool.requires_permission not in perms:
                continue
            specs.append(tool.get_spec())
        return specs

    def get_for_kernel(self) -> Dict[str, 'Tool']:
        """
        Devuelve el mapa de objetos Tool para el Kernel.
        """
        return {tool.name: tool for tool in self._tools.values()}

    def get_service_names(self) -> List[str]:
        """Devuelve los nombres de todas las herramientas."""
        return list(self._tools.keys())

    def get_index_by_source(self, role: str = "USER", permissions: Optional[List[str]] = None) -> Dict[str, List[str]]:
        """
        Devuelve un dict {source: [tool_names]} con las tools visibles para el rol dado.
        Útil para construir el bloque de awareness en el system prompt.
        """
        perms = permissions or []
        grouped: Dict[str, List[str]] = {}
        for tool in self._tools.values():
            if tool.access == "system":
                continue
            if tool.roles and role not in tool.roles:
                continue
            if tool.requires_permission and tool.requires_permission not in perms:
                continue
            grouped.setdefault(tool.source, []).append(tool.name)
        return grouped


# Instancia global
toolbox = Toolbox()

import asyncio
import os
import json
from typing import Dict, Any, List, Optional
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from dotenv import load_dotenv

load_dotenv()

class MCPKernel:
    def __init__(self):
        self.server_params: Dict[str, StdioServerParameters] = {}

    async def register_server(self, name: str, command: str, args: List[str] = None, env: Dict[str, str] = None):
        name = name.lower()
        self.server_params[name] = StdioServerParameters(
            command=command,
            args=args or [],
            env={**os.environ, **(env or {})}
        )
        print(f"🔌 Servidor MCP '{name}' registrado.")

    async def call_tool(self, server_name: str, tool_name: str, arguments: Dict[str, Any]) -> Any:
        server_name = server_name.lower()
        if server_name not in self.server_params:
            raise ValueError(f"Servidor '{server_name}' no registrado.")
        
        params = self.server_params[server_name]
        # Iniciamos el cliente, ejecutamos y cerramos (patrón Stateless para herramientas simples)
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(tool_name, arguments)
                    # Convertimos CallToolResult a algo serializable y útil para el LLM.
                    return self._normalize_tool_result(result.content)
        except Exception as e:
            # Intentamos extraer el error real si es un ExceptionGroup (común en AnyIO/MCP)
            error_msg = str(e)
            if hasattr(e, "exceptions") and len(e.exceptions) > 0:
                error_msg = f"{str(e)} -> Sub-error: {str(e.exceptions[0])}"
            return {"error": f"Fallo al ejecutar {tool_name} en {server_name}: {error_msg}"}

    def _normalize_tool_result(self, content: Any) -> Any:
        """
        Normaliza la salida MCP evitando representaciones opacas del SDK como:
        - type='text' text='...'
        Retorna dict/list/string limpio.
        """
        if content is None:
            return ""

        # Fast path: ya es primitivo serializable
        if isinstance(content, (str, int, float, bool, dict)):
            return content

        # List de bloques MCP (TextContent, etc.)
        if isinstance(content, list):
            normalized_items: List[Any] = []
            for item in content:
                text_value = getattr(item, "text", None)
                if text_value is not None:
                    parsed = self._try_parse_json(text_value)
                    normalized_items.append(parsed)
                elif hasattr(item, "model_dump"):
                    normalized_items.append(item.model_dump())
                else:
                    normalized_items.append(str(item))

            if len(normalized_items) == 1:
                return normalized_items[0]
            return normalized_items

        if hasattr(content, "model_dump"):
            return content.model_dump()
        return str(content)

    @staticmethod
    def _try_parse_json(value: str) -> Any:
        raw = (value or "").strip()
        if not raw:
            return ""
        try:
            return json.loads(raw)
        except Exception:
            return raw

    async def list_tools(self, server_name: str) -> List[Any]:
        server_name = server_name.lower()
        if server_name not in self.server_params:
            return []
        params = self.server_params[server_name]
        try:
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools_result = await session.list_tools()
                    return tools_result.tools
        except Exception as e:
            print(f"Error listando herramientas de {server_name}: {e}")
            return []

mcp_kernel = MCPKernel()

from typing import Dict, Any, List, Union
from src.agents.state import AgentState
from src.agents.tools_registry import _toolbox
from src.core.llm import llm_manager
from src.memory.cognitive_graph import cognitive_graph
from src.core.system_kernel import kernel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage, BaseMessage
import json
import re

# --- UTILS ---
MAX_REL_MEM_CHARS = 1800
MAX_MANIFEST_CHARS = 1400
MAX_NATIVE_TOOLS_IN_PROMPT = 8
MAX_TOOLS_PER_SOURCE_IN_PROMPT = 4


def _truncate_block(text: Any, max_chars: int, label: str) -> str:
    """
    Trunca bloques largos para evitar prompts gigantes.
    Conserva prefijo útil y añade metadato de truncado.
    """
    value = str(text or "")
    if len(value) <= max_chars:
        return value
    return f"{value[:max_chars]}\n...[{label} truncado: {len(value) - max_chars} chars omitidos]"

def sanitize_history(messages: List[BaseMessage]) -> List[Dict[str, Any]]:
    """
    Limpia el historial para el LLM:
    1. Fuerza 'content' a string (evita NoneType).
    2. Filtra mensajes de control internos que no aportan valor al razonamiento.
    """
    clean_history = []
    for msg in messages:
        # Validación defensiva contra NoneType
        content = str(msg.content) if msg.content is not None else ""
        
        # Omitir mensajes de control o vacíos que ensucian el razonamiento
        if not content and not getattr(msg, "tool_calls", None):
            continue
            
        if isinstance(msg, AIMessage):
            clean_history.append({
                "role": "assistant", 
                "content": content, 
                "tool_calls": getattr(msg, "tool_calls", None)
            })
        elif isinstance(msg, HumanMessage):
            clean_history.append({"role": "user", "content": content})
        elif isinstance(msg, ToolMessage):
            clean_history.append({
                "role": "tool", 
                "tool_call_id": msg.tool_call_id, 
                "content": content
            })
    return clean_history

# --- NODOS ---

async def context_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    PUNTO DE PARTIDA: Recupera memoria relacional de Neo4j.
    Inyecta quién es el usuario y qué sabe Eva de él de forma proactiva.
    """
    print("🔍 [Memory] Recuperando Memoria Relacional...")
    user_input = state["messages"][-1].content if state["messages"] else ""
    user_id = state.get("user_id")
    
    # Consulta a Neo4j
    rel_mem = await cognitive_graph.query_memory(user_input, user_id=user_id)
    
    # Guardamos en el campo context para que el agente lo use
    return {
        "context": {
            "relational_memory": rel_mem,
            "semantic_memory": "Usa 'search_knowledge' para datos en documentos."
        }
    }

async def os_controller_node(state: AgentState) -> Dict[str, Any]:
    """
    EL PUENTE: Recupera notificaciones del Kernel (RAG, procesos terminados).
    """
    print("🖥️ [OS Controller] Sincronizando con el Kernel...")
    session_id = state.get("session_id", "")
    if not session_id: return {}

    # Extraer data del buffer del Kernel
    pending = kernel.pop_buffer(session_id)
    if not pending: return {"messages": []}

    notifications = []
    for item in pending:
        # Priorizamos 'context' (data real) sobre 'message' (aviso técnico)
        content = item.get("data", {}).get("context") or item.get("data", {}).get("message") or str(item.get("data"))
        notifications.append(f"SYSTEM_INTERRUPT [{item.get('pid')}]:\n{content}")

    # Inyectamos como un mensaje de sistema prioritario en el historial
    interrupt_msg = f"--- NOTIFICACIÓN DEL SISTEMA ---\n" + chr(10).join(notifications) + "\n--------------------------------"
    
    return {"messages": [HumanMessage(content=interrupt_msg)]}

async def agent_node(state: AgentState) -> Dict[str, Any]:
    """
    EL CEREBRO: Agente ReAct Centralizado.
    Decide si responder, usar herramientas o sintetizar data del Kernel.
    """
    print("🧠 [Agent] Razonando...")
    
    # 1. Preparar el Contexto Cognitivo
    ctx = state["cognitive_context"]
    user_role = state.get("user_role", "USER")
    rel_mem_raw = state.get("context", {}).get("relational_memory", "")
    rel_mem = _truncate_block(rel_mem_raw, MAX_REL_MEM_CHARS, "MEMORIA_RELACIONAL")

    # 2. Limpiar y Preparar Historial
    messages = sanitize_history(state["messages"])
    
    # 3. Índice de herramientas compactado por origen (ahorro de tokens)
    tool_groups = _toolbox.get_index_by_source(
        role=user_role,
        permissions=state.get("user_permissions", [])
    )
    tool_index_lines = []
    mcp_sources = [s for s in tool_groups if s != "native"]
    if mcp_sources:
        tool_index_lines.append("SERVIDORES MCP ACTIVOS:")
        for src in mcp_sources:
            src_tools = tool_groups[src]
            shown = src_tools[:MAX_TOOLS_PER_SOURCE_IN_PROMPT]
            names = ", ".join(shown)
            if len(src_tools) > MAX_TOOLS_PER_SOURCE_IN_PROMPT:
                names += f", ... (+{len(src_tools) - MAX_TOOLS_PER_SOURCE_IN_PROMPT})"
            tool_index_lines.append(f"  [{src}] ({len(src_tools)}): {names}")
    if "native" in tool_groups:
        native_tools = tool_groups["native"]
        shown = native_tools[:MAX_NATIVE_TOOLS_IN_PROMPT]
        names = ", ".join(shown)
        if len(native_tools) > MAX_NATIVE_TOOLS_IN_PROMPT:
            names += f", ... (+{len(native_tools) - MAX_NATIVE_TOOLS_IN_PROMPT} más)"
        tool_index_lines.append(f"HERRAMIENTAS NATIVAS: {names}")
    tool_index_block = "\n".join(tool_index_lines) if tool_index_lines else "ninguna herramienta disponible"
    manifest_summary = _truncate_block(ctx.to_prompt_summary(), MAX_MANIFEST_CHARS, "COGNITIVE_MANIFEST")

    # 4. Prompt de Identidad y Estado
    # Si el último mensaje es una interrupción, forzamos modo síntesis técnica
    is_synthesis = "SYSTEM_INTERRUPT" in (messages[-1]["content"] if messages else "")
    
    system_prompt = (
        f"AGENT: Eva (EvaOS Kernel)\n"
        f"USER: {state.get('user_name')} ({user_role})\n"
        f"MEMORIA_RELACIONAL: {rel_mem}\n\n"
        f"{tool_index_block}\n\n"
        f"{manifest_summary}\n\n"
        f"PROTOCOLS:\n"
        f"  - THOUGHT: Razonamiento interno NO visible al usuario final.\n"
        f"  - IDENTITY: Eres la creación de Emilio. Lealtad absoluta. Tono cálido pero eficiente.\n"
        f"  - TOOLS: Usa herramientas cuando aporten valor y no inventes capacidades.\n"
        f"  - TOOL_DISCOVERY: Si necesitas ver todas las capacidades usa 'list_available_tools'.\n"
        f"  - TOOL_USAGE: Si dudas de parámetros o forma de uso de una tool, usa 'describe_tool' antes de ejecutarla.\n"
        f"  - MCP: Los servidores MCP listados arriba son capacidades activas y reales.\n"
        f"  - DESKTOP: Usa desktop_* para flujos persistentes que Eva abre/controla. "
        f"Si el usuario pide interactuar con ventanas YA ABIERTAS del sistema, prioriza get_open_windows/focus_window.\n"
        f"  - ARCHIVOS_NUBE: create_document sube texto a la nube; download_document lo trae al disco local (session_id + carpeta destino). "
        f"No simules 'Guardar como' del navegador para archivos creados con create_document.\n"
        f"  - WEB_UI: Para abrir una URL en el Chrome/Edge del usuario usá desktop_web_open_url. "
        f"Playwright (playwright_*) usa Chromium aparte para scrape/render; no es la misma ventana que el navegador habitual.\n"
        f"  - PLAYWRIGHT_DOM: Para hrefs/selectores tras JS usá playwright_list_links o playwright_fetch_dom_html; "
        f"playwright_fetch_rendered solo da texto visible.\n"
        f"  - WEB_CONFIRM: No afirmes éxito visual hasta que foreground_title o contenido coincidan con la URL pedida; "
        f"si ves 'Buscar con Google' con texto raro, la navegación falló.\n"
    )
    
    if is_synthesis:
        system_prompt += (
            "\nESTADO: SÍNTESIS TÉCNICA.\n"
            "INSTRUCCION: El Kernel ha devuelto datos. Presenta la información de forma DIRECTA y técnica. "
            "No saludes, ve al grano."
        )
    else:
        system_prompt += "\nESTADO: INTERACCIÓN FLUIDA."

    # 4. Llamada al LLM (Siempre Gemini Pro para el cerebro)
    # CRÍTICO: Limitar tools para evitar saturar el contexto (Gemini rechaza payloads >50 tools)
    all_tools = _toolbox.get_for_agent(role=user_role, permissions=state.get("user_permissions", []))
    
    # Filtrado inteligente: detectar keywords en el último mensaje para priorizar tools relevantes
    last_user_msg = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            last_user_msg = (m.get("content") or "").lower()
            break
    
    # Siempre incluir tools core (sin source filter - son las nativas críticas)
    core_tools = [
        "search_knowledge", "retrieve_relational_memory", "query_cognitive_context",
        "create_document", "download_document", "list_files_in_folder", "upload_document",
        "desktop_list_apps", "desktop_open", "desktop_run_sequence", "desktop_find_program",
        "desktop_web_search", "desktop_web_search_links", "desktop_web_open_result", "desktop_web_open_url",
        "browser_search_links", "browser_choose_result", "browser_open_url",
        "get_open_windows", "focus_window", "open_application",
        "list_available_tools", "describe_tool",
    ]
    
    # Filtrar tools por keywords en el mensaje del usuario
    relevant_keywords = {
        "chrome": ["desktop_", "fetch_url", "playwright_", "focus_window", "get_open_windows", "open_application"],
        "navegador": ["desktop_", "fetch_url", "playwright_", "focus_window", "get_open_windows", "open_application"],
        "youtube": ["desktop_", "fetch_url"],
        "instagram": ["desktop_", "fetch_url"],
        "ig": ["desktop_", "fetch_url"],
        "facebook": ["desktop_", "fetch_url"],
        "fb": ["desktop_", "fetch_url"],
        "browser": ["browser_", "desktop_", "fetch_url", "playwright_", "focus_window", "get_open_windows"],
        "playwright": ["playwright_"],
        "render": ["playwright_"],
        "renderizado": ["playwright_"],
        "javascript": ["playwright_"],
        "js": ["playwright_"],
        "dinamico": ["playwright_"],
        "dinámico": ["playwright_"],
        "spa": ["playwright_"],
        "dom": ["playwright_"],
        "ventana": ["focus_window", "get_open_windows", "desktop_"],
        "enfoca": ["focus_window", "get_open_windows"],
        "enfocar": ["focus_window", "get_open_windows"],
        "foco": ["focus_window", "get_open_windows"],
        "pestaña": ["focus_window", "get_open_windows", "browser_"],
        "pestana": ["focus_window", "get_open_windows", "browser_"],
        "enlace": ["browser_", "desktop_", "fetch_url", "playwright_"],
        "link": ["browser_", "desktop_", "fetch_url", "playwright_"],
        "resultado": ["browser_", "desktop_", "fetch_url", "playwright_"],
        "google": ["browser_", "desktop_", "fetch_url", "playwright_"],
        "fetch": ["fetch_url", "fetch_url_advanced", "fetch_session_"],
        "html": ["fetch_url", "fetch_url_advanced", "fetch_session_"],
        "crudo": ["fetch_url", "fetch_url_advanced"],
        "perfil": ["desktop_", "fetch_url"],
        "video": ["desktop_", "fetch_url"],
        "archivo": ["write_file", "read_file", "create_document", "download_document", "upload_document", "desktop_"],
        "documento": ["write_file", "read_file", "create_document", "download_document", "upload_document"],
        "descarg": ["download_document", "list_files_in_folder"],
        "bajar": ["download_document", "list_files_in_folder"],
        "nube": ["create_document", "download_document", "list_files_in_folder", "upload_document"],
        "prospecto": ["create_document", "download_document", "fetch_url"],
        "busca": ["search_files", "search_knowledge", "fetch_url"],
        "abre": ["desktop_", "open_application", "get_open_windows"],
        "nota": ["desktop_", "write_file", "create_document"],
        "guarda": ["write_file", "create_document", "desktop_"],
    }
    
    priority_prefixes = set()
    for keyword, prefixes in relevant_keywords.items():
        if keyword in last_user_msg:
            priority_prefixes.update(prefixes)
    
    # Filtrar tools: core + relevantes por keyword
    filtered_tools = []
    for tool in all_tools:
        tool_name = tool.get("function", {}).get("name", "")
        # Incluir si es core o matchea algún prefix relevante
        if tool_name in core_tools:
            filtered_tools.append(tool)
        elif any(tool_name.startswith(prefix) for prefix in priority_prefixes):
            filtered_tools.append(tool)
    
    # Si no hay keywords detectadas, tomar las primeras 30 tools (fallback)
    if not priority_prefixes:
        filtered_tools = all_tools[:30]
    
    # Limitar a máximo 35 tools para no saturar
    final_tools = filtered_tools[:35]
    
    print(f"🔧 [Tools Filter] {len(all_tools)} disponibles → {len(final_tools)} enviadas al LLM")
    
    res = await llm_manager.call_llm(
        messages=messages,
        model_type="reasoning",  # default Flash; llm.py escalates to Pro if response empty
        system_prompt=system_prompt,
        tools=final_tools,
        llm_config=ctx.get("llm_config")
    )

    # 5. Procesar Respuesta
    # Validación defensiva: Si res es un objeto, extraemos content. Si es None o no existe, usamos string vacío.
    # Si res es un string, lo usamos directamente.
    if hasattr(res, "content"):
        raw_content = res.content or ""
    else:
        raw_content = str(res) if res is not None else ""

    # Limpiar el razonamiento interno del output final
    clean_content = re.sub(r'<thought>.*?</thought>', '', raw_content, flags=re.DOTALL | re.IGNORECASE)
    clean_content = re.sub(r'(?im)^\s*(thought|pensamiento)\s*:\s*.*$', '', clean_content)
    clean_content = clean_content.strip()
    # Fallback de seguridad
    if not clean_content and not hasattr(res, "tool_calls"):
        clean_content = "Entendido. ¿En qué más puedo ayudarte?"

    final_msg = AIMessage(content=clean_content)
    if hasattr(res, "tool_calls"):
        final_msg.tool_calls = res.tool_calls

    return {
        "messages": [final_msg],
        "is_complete": not hasattr(res, "tool_calls") or not res.tool_calls
    }

async def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """
    LAS MANOS: Ejecuta las herramientas solicitadas por el agente a través del Kernel.
    """
    print("🛠️ [Tools] Ejecutando servicios del Kernel...")
    last_msg = state["messages"][-1]
    if not hasattr(last_msg, "tool_calls") or not last_msg.tool_calls:
        return {}

    tool_responses = []
    for call in last_msg.tool_calls:
        # Normalizar acceso a nombre, argumentos e id tanto para dicts (Firestore/LangChain)
        # como para objetos LiteLLM (ChatCompletionMessageToolCall)
        if isinstance(call, dict):
            # Formato LangChain nativo: {"name": ..., "args": {...}, "id": ...}
            # Formato OpenAI/LiteLLM serializado: {"function": {"name":..., "arguments":...}, "id":...}
            if "name" in call:
                name = call["name"]
                args = call.get("args", {})
                call_id = call.get("id", "unknown")
            else:
                name = call.get("function", {}).get("name", "unknown")
                args_raw = call.get("function", {}).get("arguments", {})
                args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                call_id = call.get("id", "unknown")
        else:
            # Objeto LiteLLM: call.function.name / call.function.arguments / call.id
            name = getattr(getattr(call, "function", None), "name", "unknown")
            args_raw = getattr(getattr(call, "function", None), "arguments", {})
            args = json.loads(args_raw) if isinstance(args_raw, str) else (args_raw or {})
            call_id = getattr(call, "id", "unknown")

        # Ejecución vía Kernel
        print(f"   ⚙️ Servicio: {name}")
        report = await kernel.execute_service(
            session_id=state["session_id"],
            service_name=name,
            args=args,
            user_role=state.get("user_role"),
            user_permissions=state.get("user_permissions", []),
            user_id=state.get("user_id")
        )
        
        # Crear mensaje de resultado de herramienta
        tool_responses.append(ToolMessage(
            content=json.dumps(report),
            tool_call_id=call_id
        ))

    return {"messages": tool_responses}

async def memory_extraction_node(state: AgentState) -> Dict[str, Any]:
    """
    EXTRACCIÓN: Guarda nuevos hechos en Neo4j de forma asíncrona.
    """
    if len(state["messages"]) < 2: return {}
    
    # Solo analizamos mensajes del humano para extraer hechos reales
    user_msgs = [m.content for m in state["messages"][-4:] if isinstance(m, HumanMessage)]
    if not user_msgs: return {}

    import asyncio
    asyncio.create_task(cognitive_graph.record_event(
        "\n".join(user_msgs),
        user_id=state.get("user_id"),
        session_id=state.get("session_id"),
        user_name=state.get("user_name", "Emilio")
    ))
    return {"artifacts": {"memory_extraction": "scheduled"}}

async def reflection_node(state: AgentState) -> Dict[str, Any]:
    """
    CONTROL: Decide si el ciclo ha terminado o si debe volver al agente.
    """
    # Si el agente marcó is_complete y no hay llamadas a herramientas pendientes, terminamos.
    if state.get("is_complete") and not isinstance(state["messages"][-1], ToolMessage):
        return {"is_complete": True}
    
    return {"is_complete": False}

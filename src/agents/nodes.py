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
    rel_mem = state.get("context", {}).get("relational_memory", "")
    
    # 2. Limpiar y Preparar Historial
    messages = sanitize_history(state["messages"])
    
    # 3. Prompt de Identidad y Estado
    # Si el último mensaje es una interrupción, forzamos modo síntesis técnica
    is_synthesis = "SYSTEM_INTERRUPT" in (messages[-1]["content"] if messages else "")
    
    system_prompt = (
        f"AGENT: Eva (EvaOS Kernel)\n"
        f"USER: {state.get('user_name')} ({user_role})\n"
        f"MEMORIA_RELACIONAL: {rel_mem}\n\n"
        f"PROTOCOLS:\n"
        f"  - THOUGHT: <thought> tags obligatorios para razonar.\n"
        f"  - IDENTITY: Eres la creación de Emilio. Lealtad absoluta. Tono cálido pero eficiente.\n"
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
    res = await llm_manager.call_llm(
        messages=messages,
        model_type="reasoning", # Gemini Pro
        system_prompt=system_prompt,
        tools=_toolbox.get_for_agent(role=user_role, permissions=state.get("user_permissions", [])),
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
    clean_content = re.sub(r'<thought>.*?</thought>', '', raw_content, flags=re.DOTALL).strip()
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
        # Extraer nombre y argumentos
        name = call["function"]["name"] if isinstance(call, dict) else call.function.name
        args_raw = call["function"]["arguments"] if isinstance(call, dict) else call.function.arguments
        args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
        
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
            tool_call_id=call.get("id") or call.id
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

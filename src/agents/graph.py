from typing import Literal, Any
from langgraph.graph import StateGraph, START, END
from src.agents.state import AgentState
from src.agents.nodes import (
    os_controller_node, 
    agent_node, 
    reflection_node, 
    context_retrieval_node, 
    memory_extraction_node, 
    tool_execution_node
)

def should_continue(state: AgentState) -> Literal["agent", "end"]:
    """
    Controla si el agente debe seguir razonando o si hemos terminado.
    """
    if state.get("is_complete", False):
        return "end"
    return "agent"

def create_eva_graph():
    """
    Construye el LangGraph simplificado EvaOS v3.0.
    Arquitectura ReAct Centralizada.
    """
    workflow = StateGraph(AgentState)

    # 1. Definir Nodos
    workflow.add_node("os_controller", os_controller_node)
    workflow.add_node("context_retrieval", context_retrieval_node)
    workflow.add_node("agent", agent_node)
    workflow.add_node("tools", tool_execution_node)
    workflow.add_node("reflection", reflection_node)
    workflow.add_node("memory_extraction", memory_extraction_node)

    # 2. Definir Conexiones (Edges)
    # Inicio -> Kernel -> Memoria -> Agente
    workflow.add_edge(START, "os_controller")
    workflow.add_edge("os_controller", "context_retrieval")
    workflow.add_edge("context_retrieval", "agent")

    # Ciclo de Herramientas: Agente decide si usa herramientas o va a reflexión
    workflow.add_conditional_edges(
        "agent",
        lambda state: "tools" if hasattr(state["messages"][-1], "tool_calls") and state["messages"][-1].tool_calls else "reflection",
        {
            "tools": "tools",
            "reflection": "reflection"
        }
    )

    # Las herramientas siempre vuelven al agente para procesar la data
    workflow.add_edge("tools", "agent")

    # Reflexión decide si el ciclo termina o requiere más razonamiento
    workflow.add_conditional_edges(
        "reflection",
        should_continue,
        {
            "agent": "agent",
            "end": "memory_extraction" # Antes de terminar, extraemos memoria
        }
    )

    # Extracción de memoria va al final
    workflow.add_edge("memory_extraction", END)

    return workflow.compile()

# Instancia global compilada
eva_graph = create_eva_graph()

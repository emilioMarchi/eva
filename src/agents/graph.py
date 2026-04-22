from typing import Literal, Any
from langgraph.graph import StateGraph, START, END
from src.agents.state import AgentState
from src.agents.nodes import os_controller_node, planner_node, executor_node, reflection_node, context_retrieval_node, memory_extraction_node, tool_execution_node

def should_continue(state: AgentState) -> Literal["executor", "end"]:
    """
    Routing function to determine if the agent should continue executing 
    the plan or finish the task.
    """
    if state.get("is_complete", False):
        return "end"
    return "executor"

def create_eva_graph():
    """
    Constructs the LangGraph for Eva's reasoning loop.
    """
    # Initialize the graph with the AgentState
    workflow = StateGraph(AgentState)

    # Add the nodes
    workflow.add_node("os_controller", os_controller_node)
    workflow.add_node("context_retrieval", context_retrieval_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("executor", executor_node)
    workflow.add_node("reflection", reflection_node)
    workflow.add_node("memory_extraction", memory_extraction_node)
    workflow.add_node("tools", tool_execution_node)

    # Define the edges
    workflow.add_edge(START, "os_controller")
    workflow.add_edge("os_controller", "context_retrieval")
    workflow.add_edge("context_retrieval", "planner")
    workflow.add_edge("planner", "executor")
    workflow.add_edge("executor", "reflection")

    # Add conditional edge for tool calling
    workflow.add_conditional_edges(
        "executor",
        lambda state: "tools" if hasattr(state["messages"][-1], "tool_calls") and state["messages"][-1].tool_calls else "reflection",
        {
            "tools": "tools",
            "reflection": "reflection"
        }
    )

    # Add edge from tools back to executor to process the result
    workflow.add_edge("tools", "executor")

    # Add conditional edge from reflection
    workflow.add_conditional_edges(
        "reflection",
        should_continue,
        {
            "executor": "executor",
            "end": "memory_extraction"
        }
    )

    # Final step: extract memory before ending
    workflow.add_edge("memory_extraction", END)

    # Compile the graph
    return workflow.compile()

# Global instance of the compiled graph
eva_graph = create_eva_graph()
from typing import Literal
from langgraph.graph import StateGraph, START, END
from src.agents.state import AgentState
from src.agents.nodes import planner_node, executor_node, reflection_node, context_retrieval_node, memory_extraction_node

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
    workflow.add_node("context_retrieval", context_retrieval_node)
    workflow.add_node("planner", planner_node)
    workflow.add_node("executor", executor_node)
    workflow.add_node("reflection", reflection_node)
    workflow.add_node("memory_extraction", memory_extraction_node)

    # Define the edges
    workflow.add_edge(START, "context_retrieval")
    workflow.add_edge("context_retrieval", "planner")
    workflow.add_edge("planner", "executor")
    workflow.add_edge("executor", "reflection")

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
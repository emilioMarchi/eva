import asyncio
from langchain_core.messages import HumanMessage
from src.agents.graph import eva_graph
from src.agents.state import AgentState
from src.core.cognitive_context import CognitiveContext

async def run_eva():
    print("--- 🤖 Eva Cognitive Agent: Test Bench ---")
    print("Type 'exit' or 'quit' to stop the agent.\n")
    
    # Initialize a persistent state for the session
    state: AgentState = {
        "messages": [],
        "user_name": "Emilio",
        "user_role": "ADMIN",
        "plan": None,
        "context": {},
        "current_step": 0,
        "artifacts": {},
        "is_complete": False,
        "cognitive_context": CognitiveContext()
    }

    while True:
        user_input = input("\n👤 You: ")
        if user_input.lower() in ["exit", "quit"]:
            print("👋 Shutting down Eva. Goodbye!")
            break
        
        # Add user message to state
        state["messages"].append(HumanMessage(content=user_input))
        
        print("\n🚀 Eva is thinking...")
        
        # Run the graph and stream updates
        # We use astream to see the progress of each node
        async for event in eva_graph.astream(state, stream_mode="updates"):
            for node_name, update in event.items():
                # Print the node that is currently executing
                print(f"\n--- Node: {node_name} ---")
                
                # If the node added messages, print the last one
                if "messages" in update:
                    last_msg = update["messages"][-1]
                    print(f"💬 {last_msg.content}")
                
                # If the node updated the plan, print it
                if "plan" in update:
                    print(f"📋 Plan: {update['plan']}")
                
                # Update the local state incrementally
                state.update(update)

if __name__ == "__main__":
    try:
        asyncio.run(run_eva())
    except KeyboardInterrupt:
        print("\n👋 Interrupted by user. Goodbye!")
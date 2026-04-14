import asyncio
from langchain_core.messages import HumanMessage
from src.agents.graph import eva_graph
from src.agents.state import AgentState

async def test_agent():
    print("🧪 Starting Eva Non-Interactive Test...")
    
    # Initial state for the test
    initial_state: AgentState = {
        "messages": [HumanMessage(content="Hola Eva, ¿quién eres y qué puedes hacer?")],
        "plan": None,
        "context": {},
        "current_step": 0,
        "artifacts": {},
        "is_complete": False
    }

    try:
        print("🚀 Running graph...")
        # We use ainvoke to get the final state directly
        final_state = await eva_graph.ainvoke(initial_state)
        
        print("\n--- Test Results ---")
        print(f"Is Complete: {final_state.get('is_complete')}")
        print(f"Plan generated: {final_state.get('plan')}")
        
        print("\nConversation History:")
        for msg in final_state["messages"]:
            role = "User" if isinstance(msg, HumanMessage) else "Eva"
            print(f"{role}: {msg.content}")
            
        print("\n✅ Test finished successfully.")
        
    except Exception as e:
        print(f"\n❌ Test failed with error: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_agent())
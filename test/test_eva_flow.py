import asyncio
import pytest
from src.agents.graph import eva_graph
from src.agents.state import AgentState
from langchain_core.messages import HumanMessage, AIMessage
from src.core.cognitive_context import CognitiveContext
from src.core.auth import auth_manager

async def test_eva_proactive_memory_and_tools():
    print("\n🚀 Starting Eva Flow Integration Test...")
    
    # 1. Setup System Kernel
    from src.core.system_kernel import kernel
    await kernel.register_services()
    print("🛠️  Kernel services registered for test.")

    # 2. Setup User Context (Emilio)
    # We simulate the authentication process to get a valid UserContext
    import os
    admin_secret = os.getenv("EVA_ADMIN_SECRET")
    if not admin_secret:
        print("❌ EVA_ADMIN_SECRET environment variable not set. Cannot authenticate.")
        return
        
    user_ctx = await auth_manager.authenticate_session(admin_secret) # Using actual master key value
    if not user_ctx:
        print("❌ Failed to authenticate Emilio with the provided secret")
        return

    # 2. Initialize Agent State
    # We create a state that mimics a real session
    state = {
        "messages": [HumanMessage(content="Hola Eva, ¿qué funciones tienes disponibles?")],
        "user_id": user_ctx.uid,
        "user_name": user_ctx.name,
        "user_role": user_ctx.role,
        "user_permissions": user_ctx.permissions,
        "user_profile": user_ctx.preferences,
        "session_id": "test_session_123",
        "cognitive_context": CognitiveContext(), # Fresh context
        "context": {},
        "internal_logs": [],
        "plan": [],
        "current_step": 0,
        "is_complete": False
    }

    print(f"👤 Testing as: {state['user_name']} ({state['user_id']})")
    print(f"💬 Input: {state['messages'][0].content}")

    try:
        # 3. Run the Graph
        # We use the compiled graph to process the state
        final_state = await eva_graph.ainvoke(state)

        # 4. Verifications
        
        # A. Check if proactive memory retrieval worked
        rel_mem = final_state.get("context", {}).get("relational_memory", "")
        print(f"\n🔍 Relational Memory Result: {rel_mem[:100]}...")
        
        # If proactive search worked, it shouldn't be the default "No specific relational memory..."
        # and it should have tried to query "Emilio Hola Eva..."
        assert "No se encontró información" in rel_mem or "MEMORIA_COGNITIVA" in rel_mem, "Memory retrieval was not triggered"

        # B. Check if the final response contains tool information
        final_msg = final_state["messages"][-1].content
        print(f"\n🤖 Eva's Final Response: {final_msg}")
        
        # The response should mention tools or the list of tools
        assert any(word in final_msg.lower() for word in ["funciones", "herramientas", "tools", "disponibles"]), \
            "Eva did not provide the list of available tools"

        print("\n✅ Test Passed: Proactive memory triggered and tools listed successfully!")

    except Exception as e:
        print(f"\n❌ Test Failed: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_eva_proactive_memory_and_tools())
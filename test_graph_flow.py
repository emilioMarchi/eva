import asyncio
from src.agents.state import AgentState
from src.agents.nodes import (
    os_controller_node, 
    context_retrieval_node, 
    planner_node, 
    executor_node
)
from src.core.cognitive_context import CognitiveContext
from langchain_core.messages import HumanMessage

async def debug_step(step_name, node_func, state):
    print(f"\n{'='*20} STEP: {step_name} {'='*20}")
    
    cog_ctx = state.get("cognitive_context")
    if cog_ctx:
        print(f"LLM Config: {cog_ctx.state.get('llm_config')}")
    
    result = await node_func(state)
    
    if result:
        for k, v in result.items():
            if k == "messages":
                for msg in v:
                    print(f"Msg: {getattr(msg, 'content', str(msg))[:100]}...")
            else:
                print(f"{k}: {v}")
    
    if result:
        for k, v in result.items():
            if k == "messages":
                state["messages"].extend(v)
            else:
                state[k] = v
    print(f"{'='*50}\n")

async def main():
    print("🚀 Starting Eva Graph Flow Debugger...\n")
    state = {
        "messages": [HumanMessage(content="Hola Eva, ¿cuál es tu estado actual?")],
        "user_name": "Emilio",
        "user_id": "admin_root",
        "user_role": "ADMIN",
        "user_permissions": ["can_write", "can_admin"],
        "session_id": "test_session_123",
        "cognitive_context": CognitiveContext(),
        "context": {},
        "plan": None,
        "current_step": 0,
        "artifacts": {},
        "is_complete": False,
        "background_jobs": {},
        "pending_notifications": [],
        "last_trigger": "user"
    }
    try:
        await debug_step("OS_CONTROLLER", os_controller_node, state)
        await debug_step("CONTEXT_RETRIEVAL", context_retrieval_node, state)
        await debug_step("PLANNER", planner_node, state)
        await debug_step("EXECUTOR", executor_node, state)
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    asyncio.run(main())

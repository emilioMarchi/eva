from typing import Dict, Any
from src.agents.state import AgentState
from src.core.llm import llm_manager
from src.memory.graph_memory import graph_memory
from src.memory.knowledge_memory import knowledge_memory
from langchain_core.messages import AIMessage, HumanMessage

async def planner_node(state: AgentState) -> Dict[str, Any]:
    """
    Analyzes the user input and breaks it down into a step-by-step plan.
    """
    print("🧠 [Planner] Analyzing task and creating plan...")
    
    # Extract the last user message
    user_input = state["messages"][-1].content if state["messages"] else "No input provided"
    
    # Inject relational and semantic context and user role
    relational_context = state.get("context", {}).get("relational_memory", "No specific memory found.")
    semantic_context = state.get("context", {}).get("semantic_memory", "No specific semantic knowledge found.")
    user_role = state.get("user_role", "USER")
    
    role_instruction = (
        "The user is your CREATOR (ADMIN). Be technically transparent and detailed ONLY when "
        "the task requires it or when specifically asked. Do not provide unsolicited status reports "
        "of your internal architecture or connectivity in every interaction. Focus on the goal." 
        if user_role == "ADMIN" else 
        "The user is a standard USER. Be professional, helpful, and maintain a polished AI persona."
    )
    
    system_prompt = (
        "You are the Planner of Eva, a highly advanced cognitive agent. "
        f"{role_instruction}\n"
        "Your goal is to break down complex user requests into a clear, sequential list of steps. "
        "You have access to both relational and semantic memory to personalize the plan.\n\n"
        f"USER RELATIONAL CONTEXT:\n{relational_context}\n\n"
        f"SEMANTIC KNOWLEDGE BASE:\n{semantic_context}\n\n"
        "Return ONLY a numbered list of steps. Be concise and logical."
    )
    
    messages = [{"role": "user", "content": f"Task: {user_input}"}]
    
    # Use the reasoning model (Gemini Pro) for planning
    plan_text = await llm_manager.call_llm(
        messages=messages, 
        model_type="reasoning", 
        system_prompt=system_prompt
    )
    
    # Convert the text list into a Python list
    plan = [step.strip() for step in plan_text.split("\n") if step.strip()]
    
    return {
        "plan": plan,
        "current_step": 0,
        "messages": [AIMessage(content=f"I've created a plan with {len(plan)} steps. Starting now...")]
    }

async def executor_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes the current step of the plan.
    """
    plan = state.get("plan")
    step_idx = state.get("current_step", 0)
    
    if not plan or step_idx >= len(plan):
        return {"is_complete": True}
    
    current_step_desc = plan[step_idx]
    print(f"⚙️ [Executor] Executing step {step_idx + 1}: {current_step_desc}")
    
    # Inject relational and semantic context and user role for the executor
    relational_context = state.get("context", {}).get("relational_memory", "No specific memory found.")
    semantic_context = state.get("context", {}).get("semantic_memory", "No specific semantic knowledge found.")
    user_role = state.get("user_role", "USER")
    
    role_greeting = "Creator" if user_role == "ADMIN" else "User"
    
    system_prompt = (
        f"You are Eva, a cognitive agent. You are currently in the Execution phase. "
        f"You are interacting with a {user_role}. "
        "Your goal is to fulfill the specific step provided by the Planner. "
        "Use the provided relational and semantic context to personalize your response.\n\n"
        f"USER RELATIONAL CONTEXT:\n{relational_context}\n\n"
        f"SEMANTIC KNOWLEDGE BASE:\n{semantic_context}\n\n"
        f"TREATMENT: Address the user as '{role_greeting}' if appropriate. "
        "Be concise and direct. Avoid over-explaining your internal process or repeating the step description. "
        "Deliver the result of the step naturally.\n\n"
        "LANGUAGE REQUIREMENT: You MUST respond in the user's preferred language (Spanish) or the language they are using. "
        "Do not respond in English unless explicitly requested."
    )
    
    # Provide the full context: the plan, the current step, and the conversation history
    user_context = f"Plan: {plan}\nCurrent Step: {current_step_desc}\nConversation History: {state['messages']}"
    messages = [{"role": "user", "content": user_context}]
    
    # Use the interaction model (Gemini Flash) for execution speed
    result = await llm_manager.call_llm(
        messages=messages, 
        model_type="interaction", 
        system_prompt=system_prompt
    )
    
    return {
        "messages": [AIMessage(content=result)],
        "current_step": step_idx + 1,
        "artifacts": {f"step_{step_idx}": result}
    }

async def reflection_node(state: AgentState) -> Dict[str, Any]:
    """
    Validates the result of the execution against the original goal.
    """
    print("🧐 [Reflection] Validating result...")
    
    # If we've finished all steps, we are done
    plan = state.get("plan")
    step_idx = state.get("current_step", 0)
    
    if plan and step_idx >= len(plan):
        print("✅ [Reflection] All steps completed successfully.")
        return {"is_complete": True}
    
    # Otherwise, we check if the last result was satisfactory
    return {"is_complete": False}

async def context_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    Retrieves both relational context (Neo4j) and semantic context (Pinecone/Firestore)
    to personalize the agent's response.
    """
    print("🔍 [Memory] Retrieving hybrid context (Relational + Semantic)...")
    user_input = state["messages"][-1].content if state["messages"] else ""
    user_name = state.get("user_name", "User")
    
    # 1. Relational retrieval (Neo4j)
    relational_context = await graph_memory.retrieve_context(user_input, user_name=user_name)
    
    # 2. Semantic retrieval (RAG: Pinecone + Firestore)
    semantic_context = await knowledge_memory.retrieve_knowledge(user_input)
    
    return {
        "context": {
            "relational_memory": relational_context,
            "semantic_memory": semantic_context
        }
    }

async def memory_extraction_node(state: AgentState) -> Dict[str, Any]:
    """
    Extracts new entities and relationships from the conversation and saves them to Neo4j.
    """
    print("💾 [Memory] Extracting and saving new knowledge...")
    
    # We analyze the last exchange (User input + Eva's final response)
    if len(state["messages"]) < 2:
        return {}
        
    last_user_msg = state["messages"][-2].content if isinstance(state["messages"][-2], HumanMessage) else ""
    last_ai_msg = state["messages"][-1].content if isinstance(state["messages"][-1], AIMessage) else ""
    
    user_name = state.get("user_name", "User")
    text_to_analyze = f"User ({user_name}): {last_user_msg}\nEva: {last_ai_msg}"
    
    # We pass the user_name to the extraction logic if needed, 
    # but for now we ensure the LLM knows who the user is in the text.
    executed_queries = await graph_memory.extract_and_save_entities(text_to_analyze)
    
    if executed_queries:
        print(f"✅ Saved {len(executed_queries)} new relations to the graph.")
    
    return {"artifacts": {"last_memory_update": executed_queries}}

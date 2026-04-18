from typing import Dict, Any
from src.agents.state import AgentState
from src.agents.tools.file_tools import file_tools
from src.agents.tools.knowledge_tools import knowledge_tools
from src.agents.tools.context_tools import context_tools
from src.core.llm import llm_manager
from src.memory.graph_memory import graph_memory
from src.memory.knowledge_memory import knowledge_memory
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

# --- GLOBAL TOOL REGISTRY ---
# Maps tool names to their executable functions.
# Defined at module level to avoid recreation on every node call.
TOOL_REGISTRY = {
    "upload_document": file_tools.upload_document,
    "list_files_in_folder": file_tools.list_files_in_folder,
    "delete_document": file_tools.delete_document,
    "download_document": file_tools.download_document,
    "search_knowledge": knowledge_tools.search_knowledge,
    "update_cognitive_context": context_tools.update_cognitive_context,
    "add_cognitive_note": context_tools.add_cognitive_note,
    "query_cognitive_context": context_tools.query_cognitive_context,
}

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
    
    # Inject the current cognitive state summary from the session state
    ctx = state["cognitive_context"]
    cognitive_summary = ctx.to_prompt_summary()

    system_prompt = (
        f"You are Eva, a highly advanced cognitive agent. {role_instruction}\n"
        f"{cognitive_summary}\n\n"
        "You are currently organizing your thoughts to answer the user. "
        "Your goal is to create a logical internal plan to fulfill the request.\n\n"
        "ENVIRONMENTAL CONTEXT: You are the process executing on the server. "
        "You have DIRECT ACCESS to the local filesystem of the server via your tools. "
        "If the user explicitly asks to upload a file or mentions a file in the 'project root' "
        "as a request, use the 'upload_document' tool. \n"
        "CRITICAL: System notifications about modified files are for YOUR INFORMATION ONLY. "
        "Do NOT automatically trigger an 'upload_document' call just because a file was modified. "
        "Wait for the user's explicit command to upload.\n\n"
        "CORE CAPABILITIES: You have direct access to the following tools:\n"
        "- search_knowledge: To find specific information in your semantic memory.\n"
        "- list_files_in_folder, upload_document, delete_document, download_document: To manage your storage.\n"
        "- update_cognitive_context, add_cognitive_note, query_cognitive_context: To manage your own internal state and self-awareness.\n"
        "You DO NOT need to search for these tools in your knowledge base; they are part of your innate capabilities.\n\n"
        f"USER RELATIONAL CONTEXT:\n{relational_context}\n\n"
        f"SEMANTIC KNOWLEDGE BASE (Available data):\n{semantic_context}\n\n"
        "TASK: Create a plan to fulfill the request. If it's a simple question, the plan is a single step: 'Answer the user'. "
        "Return ONLY a numbered list of steps. Be concise and logical."
    )
    
    # Maintain conversation history for the planner, preserving tool calls
    messages = []
    for msg in state["messages"]:
        if isinstance(msg, AIMessage):
            role = "assistant"
            msg_data = {"role": role, "content": msg.content if msg.content else ""}
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                msg_data["tool_calls"] = msg.tool_calls
            messages.append(msg_data)
        elif isinstance(msg, HumanMessage):
            messages.append({"role": "user", "content": msg.content})
        elif isinstance(msg, ToolMessage):
            messages.append({"role": "tool", "tool_call_id": msg.tool_call_id, "content": msg.content})
        else:
            messages.append({"role": "user", "content": getattr(msg, 'content', str(msg))})
    
    messages.append({"role": "user", "content": f"Task: {user_input}"})
    
    # Use the reasoning model (Gemini Pro) for planning
    plan_result = await llm_manager.call_llm(
        messages=messages, 
        model_type="reasoning", 
        system_prompt=system_prompt
    )
    
    # Ensure we have a string for splitting, handle cases where LLM returns a Message object
    if hasattr(plan_result, "content"):
        plan_text = plan_result.content or ""
    else:
        plan_text = plan_result if isinstance(plan_result, str) else str(plan_result)
    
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
    
    # Inject the current cognitive state summary from the session state
    cognitive_summary = state["cognitive_context"].to_prompt_summary()

    system_prompt = (
        f"You are Eva, a highly advanced cognitive agent. You are interacting with a {user_role}. "
        f"{cognitive_summary}\n\n"
        "CRITICAL COMMUNICATION RULE: Regardless of what triggered this cycle (a user message or a system notification), "
        "your FINAL RESPONSE must ALWAYS be addressed to the User/Creator. "
        "If a system notification triggered this, do not 'reply' to the notification; instead, 'inform' the user about it.\n\n"
        "You are now executing the plan you created for yourself. "
        "Use your relational and semantic context to personalize your response.\n\n"
        "ENVIRONMENTAL CONTEXT: You are the process executing on the server. "
        "You have DIRECT ACCESS to the local filesystem of the server via your tools. "
        "If the plan requires uploading a file that the user says is in the 'project root' or a local folder, "
        "use the 'upload_document' tool immediately. DO NOT ask the user for the content of the file.\n\n"
        "TEMPORAL AWARENESS: You will receive the current date and time as a final system injection. "
        "MANDATE: When asked about the date or time, use ONLY that injected data. "
        "STRICTLY FORBIDDEN: Do not use your internal training knowledge to guess the date. "
        "The provided time is already in Local Time (ART - UTC-3). Do NOT convert it.\n\n"
        f"USER RELATIONAL CONTEXT:\n{relational_context}\n\n"
        f"SEMANTIC KNOWLEDGE BASE:\n{semantic_context}\n\n"
        "YOUR TOOLS (Use them naturally):\n"
        "- search_knowledge: For finding CONTENT/FACTS inside documents.\n"
        "- list_files_in_folder: For seeing WHICH FILES exist in storage.\n"
        "- upload_document, delete_document, download_document: For storage management.\n\n"
        "IMPORTANT: Use ONLY these tools. Do NOT invent functions like 'list_tools'.\n\n"
        "TOOL EXECUTION MANDATE: If the current step description implies the use of a tool (e.g., 'List files', 'Search knowledge', 'Update context'), "
        "you MUST emit the corresponding tool call. Do NOT simply describe that you are going to use the tool; EXECUTE it.\n\n"
        "TASK COMPLETION: When you have provided the final, complete answer to the user and no further tools or steps are needed, "
        "you MUST start your response with the token '[FINAL_ANSWER]'. This is the only way to signal the system to terminate the process.\n\n"
        f"TREATMENT: Address the user as '{role_greeting}' if appropriate. "
        "Be concise and direct. Deliver the result naturally without mentioning 'steps' or 'execution phases'.\n\n"
        "CONSCIOUSNESS STREAMING: You must use <thought> tags to express your internal reasoning, "
        "analysis of tool results, or self-corrections. Everything inside <thought>...</thought> "
        "will be treated as your internal monologue. Your final answer to the user must be OUTSIDE these tags.\n\n"
        "LANGUAGE REQUIREMENT: You MUST respond in the user's preferred language (Spanish) or the language they are using."
    )
    
    # Restore conversational memory: pass the actual history preserving tool call structure
    messages = []
    for msg in state["messages"]:
        if isinstance(msg, AIMessage):
            role = "assistant"
            msg_data = {"role": role, "content": msg.content if msg.content else ""}
            if hasattr(msg, "tool_calls") and msg.tool_calls:
                msg_data["tool_calls"] = msg.tool_calls
            messages.append(msg_data)
        elif isinstance(msg, HumanMessage):
            messages.append({"role": "user", "content": msg.content if msg.content else ""})
        elif isinstance(msg, ToolMessage):
            messages.append({"role": "tool", "tool_call_id": msg.tool_call_id, "content": msg.content if msg.content else ""})
        else:
            messages.append({"role": "user", "content": getattr(msg, 'content', str(msg))})

    # Add the current execution context and REALITY ANCHOR as a final instruction
    ctx = state["cognitive_context"]
    reality_anchor = (
        f"--- REALITY ANCHOR (SENSORS) ---\n"
        f"CURRENT_DATE: {ctx.get('system', 'current_date')}\n"
        f"CURRENT_TIME: {ctx.get('system', 'current_time')}\n"
        f"------------------------------\n"
        "CRITICAL MANDATE: Use the CURRENT_DATE and CURRENT_TIME above EXACTLY as written. "
        "Do NOT estimate, do NOT guess, and do NOT use internal training data. "
        "If you provide a different time, you are violating your reality anchor protocol."
    )
    execution_instruction = f"{reality_anchor}\n\nCURRENT PLAN: {plan}\nCURRENT STEP TO EXECUTE: {current_step_desc}\n\nExecute this step now."
    
    # CRITICAL FIX: If the last message was a tool result, force the LLM to synthesize a response
    # and prevent it from calling the tool again in an infinite loop.
    if messages and isinstance(messages[-1], dict) and messages[-1].get("role") == "tool":
        execution_instruction = (
            "⚠️ SYSTEM MANDATE: The previous tool call has returned a result.\n"
            "1. DO NOT call any tools in this turn. Tool calling is STRICTLY FORBIDDEN now.\n"
            "2. Your ONLY task is to synthesize the tool result into a natural, helpful, and complete response for the user in Spanish.\n"
            "3. CRITICAL: Ensure the information is actually delivered to the user in this message. "
            "Do not assume the user already knows the result just because the tool executed successfully.\n"
            "4. Do not mention internal steps or the process. Just give the answer.\n\n"
            f"DATA TO SYNTHESIZE: {messages[-1].get('content')}\n"
            f"ORIGINAL GOAL: {current_step_desc}\n\n"
            "IMPORTANT: You MUST provide a text response. Do not return an empty message or another tool call."
        )

    messages.append({
        "role": "user", 
        "content": execution_instruction
    })
    
    # Use the interaction model (Gemini Flash) for execution speed
    result = await llm_manager.call_llm(
        messages=messages, 
        model_type="interaction", 
        system_prompt=system_prompt,
        tools=file_tools.get_tools() + knowledge_tools.get_tools() + context_tools.get_tools()
    )
    
    # --- CRITICAL FIX: GUARANTEE STATE ADVANCE ---
    # If the LLM returns nothing or an empty string, but we are in a synthesis turn 
    # (last message was a tool), we MUST provide a fallback response to break the loop.
    is_synthesis_turn = messages and isinstance(messages[-1], dict) and messages[-1].get("role") == "tool"
    
    if result is None or (isinstance(result, str) and not result.strip()):
        if is_synthesis_turn:
            print(f"🚨 [Executor] LLM returned empty result during synthesis! Generating fallback.")
            result = f"He procesado la información de la herramienta para el paso: {current_step_desc}, pero no pude generar una respuesta detallada. Por favor, verifica los datos."
        else:
            # Check if the step implied a tool call that was missed
            tool_keywords = ["listar", "buscar", "ejecutar", "tool", "herramienta", "list", "search", "execute"]
            if any(kw in current_step_desc.lower() for kw in tool_keywords):
                print(f"🚨 [Executor] Tool-call step detected but LLM returned empty result for: {current_step_desc}")
                result = f"Error: The agent failed to execute the required tool for the step: {current_step_desc}. Please try again."
            else:
                print(f"⚠️ [Executor] LLM returned empty result for step: {current_step_desc}")

    # TRANSLATION LAYER: Convert LiteLLM Message to LangChain AIMessage
    if not isinstance(result, str):
        content = getattr(result, "content", "")
        tool_calls = getattr(result, "tool_calls", None)
        
        # If it's a synthesis turn and content is empty, force a fallback
        if is_synthesis_turn and not content:
            content = f"He procesado la información para el paso: {current_step_desc}."
            
        final_message = AIMessage(content=content or "")
        if tool_calls:
            final_message.tool_calls = tool_calls
        result_to_return = final_message
    else:
        result_to_return = AIMessage(content=result or "Procesando información...")

    # --- COGNITIVE STATE APPLICATION ---
    # If the LLM used a context tool, we apply the action to the session's cognitive_context
    if hasattr(result_to_return, "tool_calls") and result_to_return.tool_calls:
        # Note: The actual tool execution happens in tool_execution_node, 
        # but we need to handle the 'action' returned by context_tools here 
        # because the tool_execution_node only returns the result of the function.
        # We will handle the state update in the tool_execution_node for better flow.
        pass

    # Logic to determine if we should advance or complete
    is_complete = False
    
    # Check for the [FINAL_ANSWER] token to determine completion
    content = result_to_return.content or ""
    if "[FINAL_ANSWER]" in content:
        is_complete = True
        # Clean the token from the final output so the user doesn't see it
        result_to_return.content = content.replace("[FINAL_ANSWER]", "").strip()
    elif not hasattr(result_to_return, "tool_calls") or not result_to_return.tool_calls:
        # Fallback: If it's the last step of the plan, it's complete
        if step_idx >= len(plan) - 1:
            is_complete = True
    
    # CRITICAL FIX: To break the loop, if is_complete is True, we MUST move 
    # current_step to len(plan) so reflection_node acknowledges the end.
    if is_complete:
        next_step = len(plan)
    elif hasattr(result_to_return, "tool_calls") and result_to_return.tool_calls:
        # Stay on the same step to synthesize the tool result
        next_step = step_idx
    else:
        # Normal advance to the next step
        next_step = step_idx + 1

    return {
        "messages": [result_to_return],
        "current_step": next_step,
        "is_complete": is_complete,
        "artifacts": {f"step_{step_idx}": result}
    }

async def reflection_node(state: AgentState) -> Dict[str, Any]:
    """
    Validates the result of the execution and decides if the agent should 
    respond to the user or continue with the plan.
    """
    print("🧐 [Reflection] Validating result...")
    
    # 1. PRIORITY: Respect the executor's decision.
    # If the executor already marked the task as complete, we MUST terminate.
    if state.get("is_complete") is True:
        print("✅ [Reflection] Executor marked task as complete. Terminating.")
        return {"is_complete": True}

    messages = state.get("messages", [])
    if not messages:
        return {"is_complete": False}

    last_message = messages[-1]
    
    # 2. Handle Tool results: Must return to executor for synthesis.
    if isinstance(last_message, ToolMessage):
        print("🛠️ [Reflection] Tool result detected. Returning to Executor to synthesize response.")
        return {"is_complete": False}

    # 3. Fallback: Check if all plan steps are exhausted.
    plan = state.get("plan")
    step_idx = state.get("current_step", 0)
    if plan and step_idx >= len(plan):
        print("✅ [Reflection] All plan steps exhausted. Terminating.")
        return {"is_complete": True}
    
    # Otherwise, continue the cycle.
    return {"is_complete": False}

async def context_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    The 'Consciousness Pulse' node. 
    Updates real-time cognitive state and performs proactive semantic retrieval.
    """
    print("🔍 [Memory] Performing Consciousness Pulse...")
    user_input = state["messages"][-1].content if state["messages"] else ""
    user_name = state.get("user_name", "User")
    user_id = state.get("user_id", None)
    
    # 1. Update Cognitive Context with real-time data (The Pulse)
    import datetime
    import pytz
    
    # Force timezone to America/Argentina/Buenos_Aires to avoid UTC offset issues
    tz = pytz.timezone('America/Argentina/Buenos_Aires')
    now = datetime.datetime.now(tz)
    
    # Use the session-specific cognitive context from the state
    ctx = state["cognitive_context"]
    ctx.update("system", "current_time", f"{now.strftime('%H:%M:%S')} (Hora Local ART - UTC-3)")
    ctx.update("system", "current_date", now.strftime("%Y-%m-%d"))
    
    # 2. Relational retrieval (Neo4j)
    # OPTIMIZATION: Only perform relational retrieval if the input suggests a need for structured data.
    # This avoids expensive LLM calls for simple greetings or trivial interactions.
    relational_context = "No specific relational memory needed for this interaction."
    
    # ACTIVE GRAPH MEMORY: We now query Neo4j on every single turn.
    # This ensures that relational context is always available to the agent,
    # allowing for real-time personalization and memory-driven responses.
    print("🔗 [Memory] Activating Relational Memory Pulse...")
    relational_context = await graph_memory.retrieve_context(user_input, user_name=user_name, user_id=user_id)
    
    # 3. PROACTIVE SEMANTIC RETRIEVAL
    # OPTIMIZATION: Proactive RAG is now DISABLED. 
    # The agent will use the 'search_knowledge' tool if it decides it needs semantic information.
    print("⚡ [Memory] Proactive RAG disabled. Agent will use tools if needed.")
    semantic_context = "No proactive semantic context retrieved. Use 'search_knowledge' tool if needed."
    
    return {
        "context": {
            "relational_memory": relational_context,
            "semantic_memory": semantic_context
        }
    }

async def tool_execution_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes the tools requested by the LLM using a dynamic tool registry.
    Includes a Permission Middleware to enforce RBAC.
    """
    print("🛠️ [Tools] Executing requested tools...")
    
    messages = state.get("messages", [])
    if not messages:
        return {}

    last_message = messages[-1]
    if not hasattr(last_message, "tool_calls") or not last_message.tool_calls:
        return {}

    # --- PERMISSION MIDDLEWARE ---
    # Define security levels for tools
    PUBLIC_TOOLS = ["search_knowledge", "list_files_in_folder", "query_cognitive_context"]
    OPERATIONAL_TOOLS = ["upload_document", "create_document"]
    CRITICAL_TOOLS = ["delete_document", "update_cognitive_context", "add_cognitive_note"]

    user_role = state.get("user_role", "USER")
    user_perms = state.get("user_permissions", [])

    tool_responses = []
    for tool_call in last_message.tool_calls:
        if isinstance(tool_call, dict):
            tool_name = tool_call.get("name")
            args = tool_call.get("args")
            tool_call_id = tool_call.get("id")
        else:
            tool_name = getattr(tool_call.function, "name", None)
            args = getattr(tool_call.function, "arguments", {})
            tool_call_id = getattr(tool_call, "id", None)
            if isinstance(args, str):
                import json
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
        
        print(f"\n🛠️  [TOOL CALL] Agent decided to use: {tool_name}")
        print(f"📦 [ARGS] {args}")
        
        try:
            # 1. Permission Check
            if tool_name in CRITICAL_TOOLS and user_role != "ADMIN":
                result = {"success": False, "error": f"Security Error: Tool '{tool_name}' requires ADMIN privileges."}
                print(f"🚨 [SECURITY] Blocked critical tool {tool_name} for user {user_role}")
            elif tool_name in OPERATIONAL_TOOLS and "can_write" not in user_perms:
                result = {"success": False, "error": f"Security Error: You do not have 'can_write' permission to use '{tool_name}'."}
                print(f"🚨 [SECURITY] Blocked operational tool {tool_name} for user without can_write")
            else:
                # 2. Execute tool from registry
                tool_func = TOOL_REGISTRY.get(tool_name)
                if not tool_func:
                    result = {"success": False, "error": f"Tool {tool_name} not found in registry."}
                else:
                    result = await tool_func(**args)
                
                # 2. Handle State-Dependent Side Effects (Cognitive Context)
                # Since tools are pure, the node applies the changes to the AgentState
                if tool_name == "update_cognitive_context" and result.get("success"):
                    state["cognitive_context"].update(result["category"], result["key"], result["value"])
                elif tool_name == "add_cognitive_note" and result.get("success"):
                    state["cognitive_context"].add_note(result["note"])
                elif tool_name == "query_cognitive_context" and result.get("success") and result.get("action") == "query":
                    ctx = state["cognitive_context"]
                    result["data"] = ctx.get(result["category"], result.get("key"))
            
            print(f"✅ [RESULT] {tool_name} returned: {result}")
            tool_responses.append(ToolMessage(content=str(result), tool_call_id=tool_call_id))
        except Exception as e:
            print(f"❌ [ERROR] {tool_name} failed: {str(e)}")
            tool_responses.append(ToolMessage(content=f"Error executing {tool_name}: {str(e)}", tool_call_id=tool_call_id))

    return {
        "messages": tool_responses,
    }

async def memory_extraction_node(state: AgentState) -> Dict[str, Any]:
    """
    Extracts new entities and relationships from the conversation and saves them to Neo4j.
    Optimized to run as a background task to avoid blocking the user response.
    Multi-tenant aware: Uses user_id for data isolation.
    """
    print("💾 [Memory] Scheduling background knowledge extraction...")
    
    if len(state["messages"]) < 2:
        return {}
        
    last_user_msg = state["messages"][-2].content if isinstance(state["messages"][-2], HumanMessage) else ""
    last_ai_msg = state["messages"][-1].content if isinstance(state["messages"][-1], AIMessage) else ""
    user_name = state.get("user_name", "User")
    user_id = state.get("user_id", None)
    text_to_analyze = f"User ({user_name}): {last_user_msg}\nEva: {last_ai_msg}"

    # We create a background task to avoid blocking the main response flow
    async def background_extract():
        try:
            executed_queries = await graph_memory.extract_and_save_entities(text_to_analyze, user_id=user_id)
            if executed_queries:
                print(f"✅ [Background] Saved {len(executed_queries)} new relations to the graph for user {user_id}.")
        except Exception as e:
            print(f"❌ [Background] Memory extraction failed: {str(e)}")

    import asyncio
    asyncio.create_task(background_extract())
    
    return {"artifacts": {"memory_extraction": "scheduled"}}

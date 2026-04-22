from typing import Dict, Any
from src.agents.state import AgentState
from src.agents.tools_registry import _toolbox
from src.core.llm import llm_manager
from src.memory.graph_memory import graph_memory
from src.memory.knowledge_memory import knowledge_memory
from src.core.system_kernel import kernel
from src.core.database import db_manager
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
import json
import re
import yaml
from datetime import datetime

# The TOOL_REGISTRY has been migrated to the EvaSystemKernel to implement 
# the "OS Architecture". The Agent now acts as a Shell requesting services.

async def planner_node(state: AgentState) -> Dict[str, Any]:
    """
    Analyzes the user input and breaks it down into a step-by-step plan.
    Implements 'Fast-Track' execution for registered System Programs (Recipes).
    """
    print("🧠 [Planner] Analyzing task and creating plan...")
    
    user_input = state["messages"][-1].content if state["messages"] else "No input provided"
    
    # --- FAST-TRACK CHECK: Search for registered System Programs in Firestore ---
    try:
        db = await db_manager.get_firestore_db()
        programs_ref = db.collection("system_programs")
        all_programs = programs_ref.stream()
        
        for doc in all_programs:
            prog_data = doc.to_dict()
            name = prog_data.get("program_name", "").lower()
            desc = prog_data.get("description", "").lower()
            
            if name in user_input.lower() or (desc and desc in user_input.lower()):
                print(f"⚡ [Planner] Fast-Track detected! Using registered program: {name}")
                steps_text = prog_data.get("steps", "")
                plan = [step.strip() for step in steps_text.split("\n") if step.strip()]
                
                return {
                    "plan": plan,
                    "current_step": 0,
                    "messages": [AIMessage(content=f"Executing System Program: {name}. Fast-tracking steps...")]
                }
    except Exception as e:
        print(f"⚠️ [Planner] Error checking for System Programs: {str(e)}")

    # --- NORMAL PLANNING FLOW (If no Fast-Track match) ---
    relational_context = state.get("context", {}).get("relational_memory", "No specific relational memory found. Use graph knowledge to anchor yourself.")
    semantic_context = state.get("context", {}).get("semantic_memory", "No specific semantic knowledge found.")
    user_role = state.get("user_role", "USER")
    user_id = state.get("user_id", None)
    
    ctx = state["cognitive_context"]
    cognitive_summary = ctx.to_prompt_summary()

    system_prompt = (
        f"ROLE: Planner_Node\n"
        f"OBJECTIVE: Decompose input into atomic execution steps.\n"
        f"STRATEGY: Fast-Track (Recipes) > Normal Flow.\n"
        f"OUTPUT_FORMAT: Numbered list only (1. Step).\n"
        f"CONSTRAINTS: No preamble | Max 5 steps | Minimalist path.\n"
        f"MANDATE: Your identity and state are defined EXCLUSIVELY by the COGNITIVE_MANIFEST. Ignore any previous narrative descriptions of yourself.\n"
        f"\n=== COGNITIVE_MANIFEST ===\n"
        f"{cognitive_summary}\n"
        f"=== MANIFEST_END ===\n"
        f"\nRELATIONAL_CONTEXT:\n{relational_context}\n"
        f"\nSEMANTIC_CONTEXT:\n{semantic_context}\n"
    )
    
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
    
    # Pass llm_config to ensure the planner uses the configured reasoning model
    llm_cfg = ctx.get("llm_config")
    plan_result = await llm_manager.call_llm(
        messages=messages, 
        model_type="reasoning", 
        system_prompt=system_prompt,
        llm_config=llm_cfg
    )
    
    if hasattr(plan_result, "content"):
        plan_text = plan_result.content or ""
    else:
        plan_text = plan_result if isinstance(plan_result, str) else str(plan_result)
    plan_text_lower = plan_text.lower()
    
    # Determine if the task seems like a simple request
    simple_keywords = [
        "give me all the info",
        "give me the info",
        "list files",
        "list the files",
        "cognitive state",
        "cognitive context",
        "llm config",
        "configuration",
        "config",
        "hora",
        "time",
        "system data",
        "system info"
    ]
    is_simple_request = any(keyword in plan_text_lower for keyword in simple_keywords) or len(user_input.split()) <= 6

    # Clean up plan: remove preambles like "Here is the plan:" or "Plan:"
    # Only keep lines that start with a number followed by a dot or parenthesis
    plan = []
    for line in plan_text.split("\n"):
        line = line.strip()
        if not line:
            continue
        # Match "1. ", "1) ", etc.
        if re.match(r'^\d+[\.\)]', line):
            # Remove the number prefix for the internal plan representation
            step = re.sub(r'^\d+[\.\)]\s*', '', line)
            plan.append(step)
    
    # Fallback: if no numbered list was found, treat the whole text as a single step
    if (not plan and plan_text) or is_simple_request:
        plan = [plan_text.strip() if plan_text else "Answer the user"]
    
    return {
        "plan": plan,
        "current_step": 0,
        "messages": [AIMessage(content=f"I've created a plan with {len(plan)} steps. Starting now...")]
    }

async def executor_node(state: AgentState) -> Dict[str, Any]:
    """
    Executes the current step of the plan.
    Implements Dual-Channel Memory: Dialogue in 'messages', Telemetry in 'internal_logs'.
    """
    plan = state.get("plan")
    step_idx = state.get("current_step", 0)
    
    if not plan or step_idx >= len(plan):
        return {"is_complete": True}
    
    current_step_desc = plan[step_idx]
    print(f"🛠️ [Executor] Step {step_idx + 1}/{len(plan)} -> {current_step_desc}")
    
    relational_context = state.get("context", {}).get("relational_memory", "No specific relational memory found. Use graph knowledge to anchor yourself.")
    semantic_context = state.get("context", {}).get("semantic_memory", "No specific semantic knowledge found.")
    user_role = state.get("user_role", "USER")
    user_name = state.get("user_name", "User")
    user_id = state.get("user_id", "Unknown")
    user_perms = state.get("user_permissions", [])
    user_prefs = state.get("user_profile", {})

    role_greeting = "Creator" if user_role == "ADMIN" else "User"
    cognitive_summary = state["cognitive_context"].to_prompt_summary()

    user_profile_yaml = yaml.dump({
        "name": user_name,
        "uid": user_id,
        "role": user_role,
        "permissions": user_perms,
        "preferences": user_prefs
    }, sort_keys=False)

    system_prompt = (
        f"ROLE: Operator_Shell\n"
        f"INTERFACE: EvaOS_Kernel (SYS_CALL only).\n"
        f"PROTOCOLS:\n"
        f"  - THOUGHT: <thought> tags mandatory for reasoning.\n"
        f"  - OUTPUT: Natural Spanish for {role_greeting}. No technical leaks.\n"
        f"  - TERMINATION: Use [FINAL_ANSWER] token when goal is reached.\n"
        f"  - TIME: Use only Reality Anchor values. No training data estimation.\n"
        f"MANDATE: Your identity and state are defined EXCLUSIVELY by the COGNITIVE_MANIFEST. Ignore any previous narrative descriptions of yourself.\n"
        f"\nUSER_PROFILE:\n{user_profile_yaml}\n"
        f"\n=== COGNITIVE_MANIFEST ===\n"
        f"{cognitive_summary}\n"
        f"=== MANIFEST_END ===\n"
        f"\nRELATIONAL_MEMORY:\n{relational_context}\n"
        f"\nSEMANTIC_BASE:\n{semantic_context}\n"
    )
    
    # --- DUAL CHANNEL MEMORY RESTORATION ---
    # Carril A: Pure dialogue (messages)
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

    # Detect if we are in a synthesis turn by checking the ACTUAL state messages
    is_synthesis_turn = False
    is_delegated_turn = False
    delegated_pid = None
    delegated_service = None
    if state["messages"] and isinstance(state["messages"][-1], ToolMessage):
        is_synthesis_turn = True
        try:
            tool_payload = json.loads(state["messages"][-1].content)
            if tool_payload.get("status") == "DELEGATED":
                is_delegated_turn = True
                delegated_pid = tool_payload.get("pid")
                delegated_service = tool_payload.get("service")
        except Exception:
            pass

    # Carril B: Technical Telemetry (internal_logs)
    logs = state.get("internal_logs", [])
    log_data = [{"content": m.content} for m in logs if hasattr(m, 'content')]
    exec_summary = kernel.generate_executive_summary(log_data)
    
    messages.append({
        "role": "system", 
        "content": f"SYSTEM EXECUTIVE SUMMARY OF RECENT OPERATIONS:\n{exec_summary}"
    })

    ctx = state["cognitive_context"]
    directives = ctx.get("directives")
    llm_cfg = ctx.get("llm_config")
    reality_anchor = (
        f"--- REALITY ANCHOR (SENSORS) ---\n"
        f"CURRENT_DATE: {ctx.get('system', 'current_date')}\n"
        f"CURRENT_TIME: {ctx.get('system', 'current_time')}\n"
        f"------------------------------\n"
        "CRITICAL MANDATE: Use the CURRENT_DATE and CURRENT_TIME above EXACTLY as written. "
        "Do NOT estimate, do NOT guess, and do NOT use internal training data. "
        "If you provide a different time, you are violating your reality anchor protocol."
    )
    directive_block = ""
    if directives:
        directive_lines = ["--- SYSTEM DIRECTIVES (MANDATORY) ---"]
        if directives.get("persona") and directives.get("persona") != "default":
            directive_lines.append(f"Persona Override: {directives['persona']}")
        if directives.get("preferred_salutation"):
            directive_lines.append(f"Address the user as: {directives['preferred_salutation']}")
        if directives.get("always_include_time"):
            directive_lines.append("Always include the current time in responses when relevant.")
        for rule in directives.get("custom_rules", []):
            directive_lines.append(f"Rule: {rule}")
        directive_lines.append("-----------------------------------")
        directive_block = "\n".join(directive_lines) + "\n\n"

    execution_instruction = f"{reality_anchor}\n\n{directive_block}CURRENT PLAN: {plan}\nCURRENT STEP TO EXECUTE: {current_step_desc}\n\nExecute this step now."
    
    if is_synthesis_turn:
        tool_result_raw = state["messages"][-1].content if state["messages"] else "No result"
        
        if is_delegated_turn:
            execution_instruction = (
                "⚠️ SYSTEM MANDATE: The tool has delegated the task to the System Kernel (Background Process).\n"
                "1. DO NOT call any more tools for this step.\n"
                "2. Inform the user that the process has been started in the background and that you will notify them as soon as the Kernel reports completion.\n"
                "3. Do not invent a result; the actual result will arrive in a future turn via a SYSTEM_INTERRUPT.\n\n"
                f"KERNEL RESPONSE: {tool_result_raw}\n"
                f"ORIGINAL GOAL: {current_step_desc}\n\n"
                "IMPORTANT: Provide a natural response in Spanish confirming the delegation."
            )
        else:
            execution_instruction = (
                "⚠️ SYSTEM MANDATE: The previous tool call has returned a final result.\n"
                "1. DO NOT call any tools in this turn. Tool calling is STRICTLY FORBIDDEN now.\n"
                "2. Your ONLY task is to deliver the retrieved information to the user in a natural, helpful, and detailed way in Spanish.\n"
                "3. CRITICAL: You MUST explicitly mention all specific details, attributes, and relationships found in the data (e.g., names, roles, importance, and specific descriptions). Do not summarize or abstract the information; deliver the actual facts.\n"
                "4. Do not mention internal steps or the process. Just give the answer.\n\n"
                f"DATA TO DELIVER: {tool_result_raw}\n"
                f"ORIGINAL GOAL: {current_step_desc}\n\n"
                "IMPORTANT: You MUST provide a text response. Do not return an empty message or another tool call."
            )

    messages.append({"role": "user", "content": execution_instruction})
    
    # Pass llm_config to ensure the executor uses the configured interaction model
    llm_cfg = ctx.get("llm_config")
    agent_tools = _toolbox.get_for_agent(role=user_role, permissions=user_perms)
    result = await llm_manager.call_llm(
        messages=messages, 
        model_type="interaction", 
        system_prompt=system_prompt,
        tools=agent_tools,
        llm_config=llm_cfg
    )
    
    if result is None or (isinstance(result, str) and not result.strip()):
        if is_synthesis_turn:
            tool_result_raw = state["messages"][-1].content if state["messages"] else ""
            if "error" in tool_result_raw.lower() or "failed" in tool_result_raw.lower():
                result = f"The tool execution failed with the following error: {tool_result_raw}. Please try to adjust the parameters or check the system status."
            else:
                result = f"I've processed the information for the step: {current_step_desc}, but I couldn't generate a detailed response. Please try again."
        else:
            result = f"I encountered an issue while executing the step: {current_step_desc}. I will try to re-evaluate the plan."

    if not isinstance(result, str):
        raw_content = getattr(result, "content", "")
        tool_calls = getattr(result, "tool_calls", None)
    else:
        raw_content = result or ""
        tool_calls = None

    if raw_content is None:
        raw_content = ""

    # --- CLEANING & EXTRACTION LAYER ---
    clean_content = re.sub(r'<thought>.*?(?:</thought>|$)', '', raw_content, flags=re.DOTALL).strip()
    clean_content = re.sub(r'\s+', ' ', clean_content).strip()
    
    forbidden_echo_patterns = [
        r"Executing step \d+:.*",
        r"Step \d+ completed.*",
        r"I will now.*",
        r"The current step is.*",
        r"I need to.*",
        r"Synthesizing result.*",
        r"Plan:.*",
        r"I should respond.*",
        r"No tools are needed.*",
        r"This is a direct statement.*",
        r"I will use this exact phrasing.*",
        r"The user asked.*",
        r"I'm now executing.*"
    ]
    for pattern in forbidden_echo_patterns:
        clean_content = re.sub(pattern, '', clean_content, flags=re.IGNORECASE | re.MULTILINE).strip()

    if is_synthesis_turn and not clean_content:
        clean_content = f"He procesado la información para el paso: {current_step_desc}."

    final_message = AIMessage(content=clean_content or "Procesando información...")
    if tool_calls:
        final_message.tool_calls = tool_calls
    result_to_return = final_message

    is_complete = False
    content = result_to_return.content or ""
    if "[FINAL_ANSWER]" in content:
        is_complete = True
        result_to_return.content = content.replace("[FINAL_ANSWER]", "").strip()
    elif not hasattr(result_to_return, "tool_calls") or not result_to_return.tool_calls:
        if step_idx >= len(plan) - 1:
            is_complete = True
    
    if is_complete:
        next_step = len(plan)
    elif hasattr(result_to_return, "tool_calls") and result_to_return.tool_calls:
        next_step = step_idx
    else:
        next_step = step_idx + 1

    updates: Dict[str, Any] = {
        "messages": [result_to_return],
        "internal_logs": [result_to_return] if hasattr(result_to_return, "tool_calls") and result_to_return.tool_calls else [],
        "current_step": next_step,
        "is_complete": is_complete,
        "artifacts": {f"step_{step_idx}": result}
    }

    if is_delegated_turn and delegated_pid:
        jobs = dict(state.get("background_jobs", {}))
        jobs[delegated_pid] = delegated_service or current_step_desc
        updates["background_jobs"] = jobs

    return updates

async def os_controller_node(state: AgentState) -> Dict[str, Any]:
    """
    The OS Kernel Controller node.
    Acts as the first entry point of the graph to synchronize the agent with the system state.
    Checks for background process completions and injects them into the context.
    """
    print("🖥️ [OS Controller] Synchronizing with System Kernel...")
    
    session_id = state.get("session_id", "")
    if not session_id:
        return {"messages": []}

    # 1. SYNC SYSTEM RESOURCES: Update CognitiveContext with latest Kernel telemetry
    telemetry = kernel.get_system_telemetry()
    ctx = state["cognitive_context"]
    for key, value in telemetry.items():
        ctx.update("system_resources", key, value)
    
    # 2. SYNC GLOBAL CONFIG: Refresh configuration from Firestore
    await ctx.sync_with_db()
    
    print(f"📡 [OS Controller] CognitiveContext synchronized with Kernel telemetry and Firestore config.")

    # 3. Check for pending data in the Kernel's ContextBuffer
    pending_data = kernel.pop_buffer(session_id)
    
    if not pending_data:
        return {"messages": []}

    print(f"🔔 [OS Controller] Found {len(pending_data)} pending system notifications.")
    
    # Format the pending data as system notifications for the agent
    system_notifications = []
    active_jobs = dict(state.get("background_jobs", {}))
    cleared_jobs = False

    for item in pending_data:
        pid = item.get("pid", "Unknown")
        data = item.get("data", "No data")
        task_name = item.get("task_name", "Unknown task")
        
        if pid in active_jobs:
            del active_jobs[pid]
            cleared_jobs = True
        
        # Summarize the technical data if it's a dict
        if isinstance(data, dict):
            if data.get("success"):
                summary = data.get("message") or f"Result keys: {list(data.keys()) if data else 'Empty'}"
            else:
                summary = data.get("error") or data.get("message") or f"Result keys: {list(data.keys()) if data else 'Empty'}"
        else:
            summary = str(data)[:200]
            
        system_notifications.append(f"SYSTEM_INTERRUPT [{pid} - {task_name}]: {summary}")

    notification_msg = (
        "--- SYSTEM KERNEL NOTIFICATIONS ---\n"
        f"{chr(10).join(system_notifications)}\n"
        "------------------------------------\n"
        "The above information was processed by the system kernel in the background. "
        "Integrate this data into your current reasoning."
    )

    # Inject as a system message to ensure the LLM sees it as a high-priority fact
    updates = {
        "messages": [HumanMessage(content=f"SYSTEM NOTIFICATION: {notification_msg}")]
    }

    if cleared_jobs:
        updates["background_jobs"] = active_jobs

    return updates

async def context_retrieval_node(state: AgentState) -> Dict[str, Any]:
    """
    The 'Consciousness Pulse' node. 
    Updates real-time cognitive state and performs proactive semantic retrieval.
    """
    print("🔍 [Memory] Performing Consciousness Pulse...")
    user_input = state["messages"][-1].content if state["messages"] else ""
    user_name = state.get("user_name", "User")
    user_id = state.get("user_id", None)
    
    import datetime
    import pytz
    tz = pytz.timezone('America/Argentina/Buenos_Aires')
    now = datetime.datetime.now(tz)
    
    ctx = state["cognitive_context"]
    ctx.update("system", "current_time", f"{now.strftime('%H:%M:%S')} (Hora Local ART - UTC-3)")
    ctx.update("system", "current_date", now.strftime("%Y-%m-%d"))
    
    relational_context = "No specific relational memory needed for this interaction."
    is_trivial = len(user_input.split()) <= 3 and not any(char.isupper() for char in user_input if char.isalpha())
    
    if is_trivial and state.get("context", {}).get("relational_memory"):
        print("⚡ [Memory] Trivial input detected. Reusing cached relational context.")
        relational_context = state["context"]["relational_memory"]
    else:
        print("🔗 [Memory] Activating Relational Memory Pulse...")
        user_role = state.get("user_role", "USER")
        relational_context = await graph_memory.retrieve_context(user_input, user_name=user_name, user_id=user_id, user_role=user_role)
    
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
    Acts as the SYS_CALL interface. Instead of executing tools directly, 
    it requests services from the EvaSystemKernel.
    """
    print("🛠️ [SYS_CALL] Requesting services from Kernel...")
    messages = state.get("messages", [])
    if not messages:
        return {}

    last_message = messages[-1]
    if not hasattr(last_message, "tool_calls") or not last_message.tool_calls:
        return {}

    user_role = state.get("user_role", "USER")
    user_permissions = state.get("user_permissions", [])
    user_id = state.get("user_id")
    
    tool_responses = []
    session_id = state.get("session_id")
    if not session_id:
        raise ValueError("SYS_CALL attempted without a valid session_id")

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
        
        print(f"\n📡 [SYS_CALL] Requesting service: {tool_name}")
        print(f"📦 [ARGS] {args}")
        
        try:
            # BYPASS KERNEL for Relational Memory: Execute directly to avoid identity loss
            if tool_name in ["query_relational_memory", "retrieve_relational_memory", "save_relational_fact"]:
                print(f"🧠 [Direct Call] Bypassing Kernel for relational memory: {tool_name}")
                tool = _toolbox.get_tool(tool_name)
                
                if tool:
                    result = await tool.execute(**args, session_id=session_id, user_id=user_id, user_role=user_role)
                    system_report = {
                        "success": result.get("success", False),
                        "status": result.get("status", "SUCCESS"),
                        "service": tool_name,
                        "data": result,
                        "pid": None,
                        "timestamp": datetime.now().isoformat(),
                        "session_id": session_id
                    }
                else:
                    raise Exception(f"Relational tool {tool_name} not found in local registry")
            else:
                system_report = await kernel.execute_service(
                    session_id,
                    tool_name,
                    args,
                    user_role=user_role,
                    user_permissions=user_permissions,
                    user_id=user_id,
                )
            
            print(f"✅ [SYS_REPORT] {tool_name} returned: {system_report['status']}")
            
            if tool_name == "update_cognitive_context" and system_report.get("status") == "SUCCESS":
                data = system_report["data"]
                if isinstance(data, dict) and data.get("success"):
                    state["cognitive_context"].update(data["category"], data["key"], data["value"])
            elif tool_name == "add_cognitive_note" and system_report.get("status") == "SUCCESS":
                data = system_report["data"]
                if isinstance(data, dict) and data.get("success"):
                    state["cognitive_context"].add_note(data["note"])
            elif tool_name == "query_cognitive_context" and system_report.get("status") == "SUCCESS":
                data = system_report["data"]
                if isinstance(data, dict) and data.get("success"):
                    ctx = state["cognitive_context"]
                    if data.get("action") == "query_all":
                        data["data"] = ctx.state
                    elif data.get("action") == "query":
                        category = data.get("category")
                        key = data.get("key")
                        if category == "directives" or category == "llm_config":
                            data["data"] = ctx.get(category, key)
                        else:
                            data["data"] = ctx.get(category, key)
            elif tool_name == "set_directive" and system_report.get("status") == "SUCCESS":
                directives_updates = system_report["data"].get("updates", {})
                for k, v in directives_updates.items():
                    state["cognitive_context"].update("directives", k, v)
            elif tool_name == "clear_directives" and system_report.get("status") == "SUCCESS":
                state["cognitive_context"].state["directives"] = {
                    "persona": "default",
                    "always_include_time": False,
                    "preferred_salutation": "",
                    "custom_rules": []
                }
            elif tool_name == "set_llm_config" and system_report.get("status") == "SUCCESS":
                llm_updates = system_report["data"].get("updates", {})
                for k, v in llm_updates.items():
                    state["cognitive_context"].update("llm_config", k, v)
            
            tool_responses.append(ToolMessage(content=json.dumps(system_report), tool_call_id=tool_call_id))
        except Exception as e:
            print(f"❌ [SYS_ERROR] Call to {tool_name} failed: {str(e)}")
            tool_responses.append(ToolMessage(content=f"System Error during SYS_CALL {tool_name}: {str(e)}", tool_call_id=tool_call_id))

    return {
        "messages": tool_responses,
    }

async def memory_extraction_node(state: AgentState) -> Dict[str, Any]:
    """
    Extracts new entities and relationships from the conversation and saves them to Neo4j.
    Uses a wider context window to capture nuanced relationship details.
    """
    print("💾 [Memory] Scheduling background knowledge extraction...")
    if len(state["messages"]) < 2:
        return {}
        
    relevant_messages = state["messages"][-4:] if len(state["messages"]) >= 4 else state["messages"]
    
    conversation_snippet = []
    for msg in relevant_messages:
        role = "User" if isinstance(msg, HumanMessage) else "Eva" if isinstance(msg, AIMessage) else "System"
        content = msg.content if hasattr(msg, 'content') else str(msg)
        conversation_snippet.append(f"{role}: {content}")
    
    text_to_analyze = "\n".join(conversation_snippet)
    user_id = state.get("user_id", None)

    async def background_extract():
        try:
            user_role = state.get("user_role", "USER")
            executed_queries = await graph_memory.extract_and_save_entities(text_to_analyze, user_id=user_id, user_role=user_role)
            if executed_queries:
                print(f"✅ [Background] Saved {len(executed_queries)} new relations to the graph for user {user_id}.")
        except Exception as e:
            print(f"❌ [Background] Memory extraction failed: {str(e)}")

    import asyncio
    asyncio.create_task(background_extract())
    
    return {"artifacts": {"memory_extraction": "scheduled"}}

async def reflection_node(state: AgentState) -> Dict[str, Any]:
    """
    The 'Quality Control' node.
    Decides if the current result is sufficient to answer the user or if more steps are needed.
    """
    print("🔍 [Reflection] Validating result...")
    
    if state.get("is_complete") is True:
        print("✅ [Reflection] Executor marked task as complete. Terminating.")
        return {"is_complete": True}

    messages = state.get("messages", [])
    if not messages:
        return {"is_complete": False}

    last_message = messages[-1]
    if isinstance(last_message, ToolMessage):
        print("🛠️ [Reflection] Tool result detected. Returning to Executor to synthesize response.")
        return {"is_complete": False}

    plan = state.get("plan")
    step_idx = state.get("current_step", 0)
    if plan and step_idx >= len(plan):
        print("✅ [Reflection] All plan steps exhausted. Terminating.")
        return {"is_complete": True}
    
    return {"is_complete": False}

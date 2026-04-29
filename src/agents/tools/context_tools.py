from typing import Dict, Any, Optional

class ContextManagementTools:
    """
    Tools that allow Eva to manage her own internal cognitive state.
    This gives the agent a form of 'working memory' and self-awareness.
    """

    @staticmethod
    async def update_cognitive_context(category: str, key: str, value: str) -> Dict[str, Any]:
        """
        Validates the update request. 
        The actual state update is performed by the executor_node using the AgentState.
        """
        valid_categories = ['system', 'operational', 'telemetry', 'metacognition', 'session_config']
        if category not in valid_categories:
            return {"success": False, "error": f"Invalid category. Must be one of {valid_categories}"}
        
        return {"success": True, "action": "update", "category": category, "key": key, "value": value}

    @staticmethod
    async def add_cognitive_note(note: str) -> Dict[str, Any]:
        """
        Validates the note request.
        The actual state update is performed by the executor_node using the AgentState.
        """
        if not note or len(note) < 2:
            return {"success": False, "error": "Note is too short or empty."}
            
        return {"success": True, "action": "add_note", "note": note}

    @staticmethod
    async def query_cognitive_context(category: str = "all", key: Optional[str] = None) -> Dict[str, Any]:
        """
        Requests a query from the cognitive context.
        The executor_node will retrieve the data from the AgentState.
        """
        valid_categories = ['system', 'operational', 'telemetry', 'metacognition', 'session_config', 'directives', 'llm_config', 'all']
        
        if category not in valid_categories:
            return {"success": False, "error": f"Invalid category. Must be one of: {valid_categories}"}

        if category == "all":
            return {"success": True, "action": "query_all"}
        
        return {"success": True, "action": "query", "category": category, "key": key}

    @staticmethod
    async def save_relational_fact(fact: str, session_id: str, user_id: Optional[str] = None, user_role: str = "USER") -> Dict[str, Any]:
        """
        Directly triggers the extraction and saving of a specific fact into the relational memory.
        """
        from src.memory.cognitive_graph import cognitive_graph
        try:
            # CognitiveGraph.record_event requires text, user_id, session_id, and user_name
            user_name = "Emilio" if user_id == "emilio" else "User"
            result = await cognitive_graph.record_event(fact, user_id=user_id or "unknown", session_id=session_id, user_name=user_name)
            return {
                "success": True, 
                "status": "SUCCESS", 
                "message": result
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def query_relational_memory(query: str, session_id: str, user_id: Optional[str] = None, user_role: str = "USER") -> Dict[str, Any]:
        from src.memory.cognitive_graph import cognitive_graph
        context = await cognitive_graph.query_memory(query, user_id=user_id or "unknown")
        return {"success": True, "action": "relational_memory", "query": query, "context": context}

    @staticmethod
    async def register_as_program(program_name: str, steps: str, description: Optional[str] = None) -> Dict[str, Any]:
        """
        Saves a sequence of steps as a system program.
        """
        if not program_name or not steps:
            return {"success": False, "error": "Program name and steps are required."}
        
        return {"success": True, "action": "register_program", "program_name": program_name, "steps": steps, "description": description}

    @staticmethod
    async def simulate_heavy_task(task_name: str, session_id: Optional[str] = None, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Delegates a 60-second sleep task to the System Kernel.
        """
        from src.core.system_kernel import kernel
        
        async def heavy_task():
            import asyncio
            print(f"⏳ [Kernel Task] Starting heavy simulation: {task_name}...")
            await asyncio.sleep(60)
            print(f"✅ [Kernel Task] Heavy simulation {task_name} completed!")
            return {"status": "completed", "result": f"The heavy task '{task_name}' finished successfully after 60 seconds."}

        if not session_id:
            return {"success": False, "error": "session_id is required for simulate_heavy_task but was not provided by the Kernel."}
        pid = kernel.spawn_process(session_id, f"SIM_{task_name}", heavy_task, user_role=user_role, user_id=user_id)
        return {
            "success": True, 
            "status": "DELEGATED",
            "pid": pid, 
            "message": f"Heavy task '{task_name}' started in background (PID: {pid}). It will take 60 seconds. I'll notify you when it's done."
        }

    @staticmethod
    async def get_system_processes() -> Dict[str, Any]:
        """
        Retrieves the current state of all processes managed by the System Kernel.
        """
        from src.core.system_kernel import kernel
        
        processes = kernel.process_table
        if not processes:
            return {"success": True, "processes": [], "message": "No active or historical processes found in the Kernel."}
        
        process_list = []
        for pid, info in processes.items():
            process_list.append({
                "pid": pid,
                "task": info.task_name,
                "status": info.status,
                "start_time": info.start_time.isoformat(),
                "result": info.result,
                "error": info.error
            })
            
        return {
            "success": True,
            "processes": process_list,
            "count": len(process_list)
        }

    @staticmethod
    async def list_available_tools() -> Dict[str, Any]:
        """
        Lists all tools available to the agent, including their descriptions and required permissions.
        """
        from src.agents.toolbox import toolbox
        tools = toolbox.get_all()
        
        tool_list = []
        for tool in tools:
            tool_list.append({
                "name": tool.name,
                "description": tool.description,
                "access": tool.access,
                "requires_permission": tool.requires_permission
            })
            
        return {
            "success": True,
            "tools": tool_list,
            "count": len(tool_list)
        }

    @staticmethod
    async def describe_tool(name: str) -> Dict[str, Any]:
        """
        Returns detailed metadata of one tool (description + schema + access),
        so the agent can consult usage on-demand instead of inflating system prompts.
        """
        from src.agents.toolbox import toolbox
        tool = toolbox.get_tool(name)
        if not tool:
            return {"success": False, "error": f"Tool '{name}' not found."}

        spec = tool.get_spec()
        return {
            "success": True,
            "tool": {
                "name": tool.name,
                "description": tool.description,
                "access": tool.access,
                "requires_permission": tool.requires_permission,
                "source": tool.source,
                "parameters": spec.get("function", {}).get("parameters", {}),
            },
        }

    @staticmethod
    async def set_directive(persona: Optional[str] = None, always_include_time: Optional[bool] = None,
                            preferred_salutation: Optional[str] = None, custom_rules: Optional[list] = None) -> Dict[str, Any]:
        updates = {}
        if persona is not None:
            updates["persona"] = persona
        if always_include_time is not None:
            updates["always_include_time"] = always_include_time
        if preferred_salutation is not None:
            updates["preferred_salutation"] = preferred_salutation
        if custom_rules is not None:
            updates["custom_rules"] = custom_rules
        if not updates:
            return {"success": False, "error": "No directive fields provided."}
        return {"success": True, "action": "set_directive", "updates": updates}

    @staticmethod
    async def clear_directives() -> Dict[str, Any]:
        return {"success": True, "action": "clear_directives"}

    @staticmethod
    async def set_llm_config(reasoning_model: Optional[str] = None, interaction_model: Optional[str] = None,
                             narrator_model: Optional[str] = None, temperature: Optional[float] = None) -> Dict[str, Any]:
        updates = {}
        if reasoning_model:
            updates["reasoning_model"] = reasoning_model
        if interaction_model:
            updates["interaction_model"] = interaction_model
        if narrator_model:
            updates["narrator_model"] = narrator_model
        if temperature is not None:
            if temperature < 0 or temperature > 1:
                return {"success": False, "error": "Temperature must be between 0 and 1."}
            updates["temperature"] = temperature
        if not updates:
            return {"success": False, "error": "No LLM config fields provided."}
        return {"success": True, "action": "set_llm_config", "updates": updates}

# Global instance
context_tools = ContextManagementTools()

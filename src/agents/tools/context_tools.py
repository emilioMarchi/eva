from typing import Dict, Any, Optional

class ContextManagementTools:
    """
    Tools that allow Eva to manage her own internal cognitive state.
    This gives the agent a form of 'working memory' and self-awareness.
    """

    def get_tools(self):
        """Returns the tool specifications for the LLM."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "update_cognitive_context",
                    "description": "Updates a specific value in Eva's internal cognitive state. Use this to remember important session data, update current goals, or record internal reflections.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "category": {
                                "type": "string", 
                                "description": "The category to update. Options: 'system', 'operational', 'telemetry', 'metacognition', 'session_config'."
                            },
                            "key": {"type": "string", "description": "The specific key to update within the category."},
                            "value": {"type": "string", "description": "The value to store."}
                        },
                        "required": ["category", "key", "value"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "add_cognitive_note",
                    "description": "Adds a short metacognitive note to Eva's internal stream of consciousness. Useful for tracking reasoning steps or flagging uncertainties.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "note": {"type": "string", "description": "The internal note to add."}
                        },
                        "required": ["note"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "query_cognitive_context",
                    "description": "Retrieves a specific value or an entire category from Eva's internal cognitive state.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "category": {"type": "string", "description": "The category to query. Options: 'system', 'operational', 'telemetry', 'metacognition', 'session_config'."},
                            "key": {"type": "string", "description": "Optional: The specific key to retrieve. If omitted, the entire category is returned."}
                        },
                        "required": ["category"]
                    }
                }
            }
        ]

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
    async def query_cognitive_context(category: str, key: Optional[str] = None) -> Dict[str, Any]:
        """
        Requests a query from the cognitive context.
        The executor_node will retrieve the data from the AgentState.
        """
        valid_categories = ['system', 'operational', 'telemetry', 'metacognition', 'session_config']
        if category not in valid_categories:
            return {"success": False, "error": f"Invalid category. Must be one of {valid_categories}"}
            
        return {"success": True, "action": "query", "category": category, "key": key}

# Global instance
context_tools = ContextManagementTools()
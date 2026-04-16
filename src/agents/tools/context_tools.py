from typing import Dict, Any, Optional
from src.core.cognitive_context import cognitive_context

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
        """Updates the global cognitive context instance."""
        cognitive_context.update(category, key, value)
        return {"success": True, "message": f"Cognitive context updated: {category}.{key} = {value}"}

    @staticmethod
    async def add_cognitive_note(note: str) -> Dict[str, Any]:
        """Adds a note to the metacognition stream."""
        cognitive_context.add_note(note)
        return {"success": True, "message": f"Internal note added: {note}"}

    @staticmethod
    async def query_cognitive_context(category: str, key: Optional[str] = None) -> Dict[str, Any]:
        """Queries the global cognitive context instance."""
        result = cognitive_context.get(category, key)
        return {"success": True, "data": result}

# Global instance
context_tools = ContextManagementTools()
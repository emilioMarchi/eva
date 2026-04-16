from typing import Dict, Any
from src.memory.knowledge_memory import knowledge_memory

class KnowledgeTools:
    """
    Tools for the agent to query the semantic knowledge base (RAG).
    Allows the agent to search for specific information in uploaded documents.
    """

    def get_tools(self):
        """Returns the tool specifications for the LLM."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_knowledge",
                    "description": "Searches the semantic knowledge base for specific facts, technical details, or documentation. Use this when you need content from documents.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "The search query to look up in the knowledge base."}
                        },
                        "required": ["query"]
                    }
                }
            }
        ]

    @staticmethod
    async def search_knowledge(query: str) -> Dict[str, Any]:
        """
        Searches the semantic knowledge base for information related to the query.
        Use this tool when you need specific facts, technical details, or documentation 
        that is not present in the immediate conversation or relational memory.
        """
        try:
            # Retrieve knowledge using the existing knowledge_memory logic
            context = await knowledge_memory.retrieve_knowledge(query)
            
            if not context or "No relevant semantic knowledge found" in context:
                return {
                    "success": False, 
                    "message": "No relevant information found in the knowledge base for this query."
                }
                
            return {
                "success": True,
                "context": context,
                "message": "Relevant information retrieved from knowledge base."
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

# Global instance
knowledge_tools = KnowledgeTools()
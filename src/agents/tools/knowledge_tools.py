from typing import Dict, Any, Optional
from src.memory.knowledge_memory import knowledge_memory

class KnowledgeTools:
    """
    Tools for the agent to query the semantic knowledge base (RAG).
    Allows the agent to search for specific information in uploaded documents.
    """

    @staticmethod
    async def search_knowledge(query: str, session_id: Optional[str] = None, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Delegates a semantic retrieval task to the System Kernel so it can run in the background.
        Returns immediately with a PID so the agent can keep the chat responsive.
        """
        from src.core.system_kernel import kernel

        async def rag_task():
            try:
                context = await knowledge_memory.retrieve_knowledge(query)
                if not context or "No relevant semantic knowledge found" in context:
                    return {
                        "success": False,
                        "query": query,
                        "message": "No se encontró información relevante en la base de conocimiento."
                    }

                return {
                    "success": True,
                    "query": query,
                    "context": context,
                    "message": "Información relevante recuperada del conocimiento semántico."
                }
            except Exception as e:
                return {
                    "success": False,
                    "query": query,
                    "error": str(e)
                }

        task_label = f"search_knowledge:{query[:24]}" if query else "search_knowledge"
        if not session_id:
            return {"success": False, "error": "session_id is required for search_knowledge but was not provided by the Kernel."}
        pid = kernel.spawn_process(session_id, task_label, rag_task, user_role=user_role, user_id=user_id)

        return {
            "success": True,
            "status": "DELEGATED",
            "pid": pid,
            "message": f"Búsqueda semántica delegada al Kernel (PID: {pid}). Te avisaré cuando finalice.",
            "query": query
        }

    @staticmethod
    async def retrieve_relational_memory(query: str, session_id: Optional[str] = None, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        from src.memory.cognitive_graph import cognitive_graph
        context = await cognitive_graph.query_memory(query, user_id=user_id or "unknown")
        return {
            "success": True,
            "status": "SUCCESS",
            "query": query,
            "context": context
        }

# Global instance
knowledge_tools = KnowledgeTools()
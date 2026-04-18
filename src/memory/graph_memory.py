from typing import List, Dict, Any, Optional
from src.core.database import db_manager
from src.core.llm import llm_manager

class GraphMemory:
    """
    Handles the interaction with Neo4j to implement GraphRAG.
    Responsible for extracting entities and retrieving relational context.
    Multi-tenant aware: All queries are filtered by user_id for data isolation.
    """
    
    async def extract_and_save_entities(self, text: str, user_id: Optional[str] = None) -> List[str]:
        """
        Uses the LLM to extract entities and relationships from text 
        and saves them into Neo4j using Cypher queries.
        Zero Trust: Validates that every query is anchored to the user_id.
        """
        system_prompt = (
            "You are a Knowledge Graph Engineer. Your task is to extract entities and relationships "
            "from the user's text to update a Neo4j database. "
            "Ontology: \n"
            "- Nodes: Persona (the user), Concepto, Preferencia, Tarea.\n"
            "- Relationships: PREFIERE, CONOCE, RELACIONADO_CON, ASIGNADO_A.\n\n"
            "Return ONLY a list of valid Cypher MERGE queries, one per line. "
            "IMPORTANT: Always use the user_id (uid) property to uniquely identify the user. "
            "Example: MERGE (p:Persona {uid: 'user_123'}) MERGE (c:Concepto {name: 'Python'}) MERGE (p)-[:CONOCE]->(c)"
        )
        
        messages = [{"role": "user", "content": f"Text: {text}"}]
        
        # Use reasoning model for precise Cypher generation
        cypher_text = await llm_manager.call_llm(
            messages=messages,
            model_type="reasoning",
            system_prompt=system_prompt
        )
        
        # Clean Markdown code blocks if present and handle NoneType
        if cypher_text:
            cypher_text = cypher_text.replace("```cypher", "").replace("```", "").strip()
        else:
            return []
        
        queries = [q.strip() for q in cypher_text.split("\n") if "MERGE" in q.upper()]
        
        driver = await db_manager.get_neo4j_driver()
        executed_queries = []
        
        async with driver.session() as session:
            for query in queries:
                try:
                    # SECURITY CHECK: Ensure the query is anchored to the current user_id
                    if user_id:
                        # The query must contain the uid property and the specific user_id value
                        # We check for both to prevent generic uid filters
                        if "uid" not in query.lower() or user_id not in query:
                            print(f"🚨 [SECURITY] Blocked MERGE query missing user_id anchor: {query}")
                            continue
                    
                    await session.run(query)
                    executed_queries.append(query)
                except Exception as e:
                    print(f"❌ Cypher Error: {str(e)} | Query: {query}")
        
        return executed_queries

    async def retrieve_context(self, query: str, user_name: str = "User", user_id: Optional[str] = None) -> str:
        """
        Retrieves relevant relational context from Neo4j based on the user's query.
        Multi-tenant aware: Filters queries by user_id to ensure data isolation.
        """
        # If user_id is provided, we need to modify the query to include the filter
        # First, we use the LLM to turn the natural language query into a Cypher query
        system_prompt = (
            "You are a Cypher Expert. Convert the user's request into a Neo4j Cypher query "
            "to retrieve relevant information about the user's preferences and knowledge. "
            f"Always start from the Persona node. \n"
            "ONTOLOGY MANDATE:\n"
            "- Nodes: Persona, Concepto, Preferencia, Tarea.\n"
            "- Relationships: PREFIERE, CONOCE, RELACIONADO_CON, ASIGNADO_A.\n"
            "- Properties: Use 'name' for the name of concepts/tasks and 'uid' for the user identifier.\n\n"
            "CRITICAL: Always filter by user_id property when matching Persona nodes. "
            "Example: MATCH (p:Persona {uid: $user_id}) return p.\n\n"
            "STRICTLY FORBIDDEN: Do NOT use the property 'nombre'. Use 'name' instead.\n"
            "Return ONLY the Cypher query. "
            "STRICTLY FORBIDDEN: Do not return comments (e.g., starting with //) or explanations "
            "about why a query cannot be generated. If no query can be generated, return an empty string."
        )
        
        messages = [{"role": "user", "content": f"Request: {query}"}]
        cypher_query = await llm_manager.call_llm(
            messages=messages,
            model_type="reasoning",
            system_prompt=system_prompt
        )
        
        # Clean Markdown code blocks if present and handle NoneType
        if cypher_query:
            cypher_query = cypher_query.replace("```cypher", "").replace("```", "").strip()
            if not cypher_query:
                return "No valid query generated by LLM."
        else:
            return "No query generated by LLM."
        
        # SECURITY FAIL-CLOSED: Ensure multi-tenancy filter is present
        if user_id:
            # Check if the query contains a filter for the uid property
            if "uid" not in cypher_query.lower():
                print(f"🚨 [SECURITY] Cypher query missing uid filter for user {user_id}!")
                print(f"Query: {cypher_query}")
                return "Security Error: The generated query failed multi-tenancy validation. Please refine your request."
        
        driver = await db_manager.get_neo4j_driver()
        async with driver.session() as session:
            try:
                # Pass user_id as a parameter to Neo4j to satisfy $user_id placeholders
                result = await session.run(cypher_query, user_id=user_id)
                records = await result.data()
                return str(records) if records else "No specific relational context found."
            except Exception as e:
                print(f"❌ Retrieval Error: {str(e)}")
                return "Error retrieving context from graph."

# Global instance
graph_memory = GraphMemory()

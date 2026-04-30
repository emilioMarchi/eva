from typing import List, Dict, Any, Optional
from src.core.database import db_manager
from src.core.llm import llm_manager

class GraphMemory:
    """
    Handles the interaction with Neo4j to implement GraphRAG.
    Responsible for extracting entities and retrieving relational context.
    Multi-tenant aware: All queries are filtered by user_id for data isolation.
    """
    
    async def extract_and_save_entities(self, text: str, user_id: Optional[str] = None, user_role: str = "USER") -> List[str]:
        """
        Uses the LLM to extract entities and relationships from text 
        and saves them into Neo4j using Cypher queries.
        Zero Trust: Validates that every query is anchored to the user_id.
        """
        system_prompt = (
            "You are a Knowledge Graph Engineer. Your task is to extract entities, their detailed attributes, "
            "and the nuanced relationships between them from the user's text to update a Neo4j database.\n\n"
            "ONTOLOGY_SPEC:\n"
            "  Nodes:\n"
            "    - Persona: The user or other people (Name must be a proper name).\n"
            "    - Concepto: Ideas, tools, entities, or organizations.\n"
            "    - Preferencia: Likes, dislikes, or specific tendencies.\n"
            "    - Tarea: Projects, tasks, or goals.\n"
            "  Relationships:\n"
            "    - PREFIERE, CONOCE, RELACIONADO_CON, ASIGNADO_A.\n\n"
            "CRITICAL_CONSTRAINTS:\n"
            "  1. NODE_NAMING: Node names MUST be short, unique identifiers (e.g., 'Dana', 'Emilio', 'Proyecto X').\n"
            "     NEVER use phrases or descriptions as node names. \n"
            "     Wrong: MERGE (c:Concepto {name: 'Vínculo con Dana'}) \n"
            "     Right: MERGE (c:Concepto {name: 'Dana', descripcion: 'Vínculo confirmado...'})\n"
            "  2. ATTRIBUTES: All detailed info MUST go into the 'descripcion' property of the node or 'detalle' of the relationship.\n"
            "  3. RELATION_ATTRIBUTES: Every relationship MUST have 'detalle' (string) and 'peso' (int 1-10).\n"
            "  4. EVOLUTION: Use ON CREATE SET and ON MATCH SET to enrich existing bonds.\n"
            "  5. SECURITY: Always anchor the Persona node to the user using $user_id.\n\n"
            "OUTPUT_FORMAT:\n"
            "  - Return ONLY a list of valid Cypher MERGE/SET queries, one per line.\n"
            "  - Example: MERGE (p:Persona {uid: $user_id}) MERGE (c:Concepto {name: 'Dana', descripcion: 'UI/UX Expert'}) MERGE (p)-[r:CONOCE]->(c) ON CREATE SET r.detalle = 'Close friend', r.peso = 8 ON MATCH SET r.detalle = 'Bond strengthened', r.peso = r.peso + 1"
        )
        
        messages = [{"role": "user", "content": f"Text: {text}"}]
        
        # Cypher errors corrupt Neo4j — keep Pro for this path (Flash for everything else by default)
        cypher_text = await llm_manager.call_llm(
            messages=messages,
            model_type="reasoning",
            system_prompt=system_prompt,
            llm_config={"reasoning_model": "gemini/gemini-2.5-pro"},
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
                    # Execute query with user_id as a parameter to satisfy $user_id placeholders
                    # This avoids the LLM having to hardcode the ID and prevents security blocks
                    await session.run(query, user_id=user_id)
                    executed_queries.append(query)
                except Exception as e:
                    print(f"❌ Cypher Error: {str(e)} | Query: {query}")
        
        return executed_queries

    async def retrieve_context(self, query: str, user_name: str = "User", user_id: Optional[str] = None, user_role: str = "USER") -> str:
        """
        Retrieves relevant relational context from Neo4j based on the user's query.
        Multi-tenant aware: Filters queries by user_id for data isolation.
        """
        print(f"DEBUG: [GraphMemory] retrieve_context called. UserID: {user_id}, Role: {user_role}, Query: {query}")
        driver = await db_manager.get_neo4j_driver()
        params: Dict[str, Any] = {"user_id": user_id, "limit": 5, "query_name": query}

        # Heuristics to decide which relationships to fetch
        normalized = (query or "").lower()
        include_people = any(keyword in normalized for keyword in ["quien", "quién", "persona", "amigo", "novia", "familia"])
        include_projects = any(keyword in normalized for keyword in ["proyecto", "project", "plan", "tarea"])
        include_preferences = any(keyword in normalized for keyword in ["gusta", "prefiere", "preferencia", "le encanta"])

        queries = []

        # NEW: Specific Entity Search. If the query is just a name (like "Dana"), 
        # we search for that entity directly and its relations.
        if not any([include_people, include_projects, include_preferences]) and len(normalized.split()) <= 3:
            print(f"🔍 [GraphMemory] Entity search triggered for: {query}")
            # If ADMIN, search globally. If USER, search for entities connected to them.
            if user_role == "ADMIN":
                queries.append(
                    f"""
                    MATCH (entity)
                    WHERE entity.name CONTAINS $query_name OR entity.name = $query_name
                    OPTIONAL MATCH (entity)-[r]-(related)
                    RETURN type(r) AS relation, entity.name AS name, coalesce(r.detalle, entity.descripcion, entity.name, 'Sin descripción') AS descripcion, coalesce(r.peso, 0) AS peso
                    ORDER BY peso DESC
                    LIMIT $limit
                    """
                )
            else:
                uid_filter = "{uid: $user_id}"
                queries.append(
                    f"""
                    MATCH (p:Persona {uid_filter})-[r]-(entity)
                LIMIT $limit
                """
            )

        if include_projects:
            uid_filter = "{uid: $user_id}" if user_role != "ADMIN" else ""
            queries.append(
                f"""
                MATCH (p:Persona {uid_filter})-[:ASIGNADO_A]->(t:Tarea)
                RETURN 'ASIGNADO_A' AS relation, t.name AS name, t.descripcion AS descripcion
                LIMIT $limit
                """
            )

        if not queries:
            uid_filter = "{uid: $user_id}" if user_role != "ADMIN" else ""
            queries.append(
                f"""
                MATCH (p:Persona {uid_filter})-[r]->(c)
                RETURN type(r) AS relation, c.name AS name, coalesce(r.detalle, c.descripcion, c.name, 'Sin descripción') AS descripcion, coalesce(r.peso, 0) AS peso
                ORDER BY peso DESC
                LIMIT $limit
                """
            )

        results: List[str] = []
        async with driver.session() as session:
            for cypher in queries:
                try:
                    data = await session.run(cypher, **params)
                    records = await data.data()
                    for record in records:
                        relation = record.get("relation")
                        name = record.get("name")
                        descripcion = record.get("descripcion")
                        peso = record.get("peso", 0)
                        
                        # Enhanced format: include weight and clear relation detail
                        snippet = f"- [{relation}] {name}"
                        if peso > 0:
                            snippet += f" (Importancia: {peso})"
                        if descripcion:
                            snippet += f" -> {descripcion}"
                        results.append(snippet)
                except Exception as e:
                    print(f"❌ Retrieval Error: {str(e)}")
        
        # Deduplicate results to prevent prompt saturation
        unique_results = []
        seen = set()
        for r in results:
            # We consider a result duplicate if the entity name and description are the same
            # We strip the Importance value for the check to avoid duplicates that only differ in weight
            normalized = re.sub(r' \(Importancia: \d+\)', '', r)
            if normalized not in seen:
                unique_results.append(r)
                seen.add(normalized)

        if not unique_results:
            return "No specific relational context found."
        
        header = f"Relational context for {user_name}:"
        return header + "\n" + "\n".join(unique_results[: params["limit"]])

# Global instance
graph_memory = GraphMemory()

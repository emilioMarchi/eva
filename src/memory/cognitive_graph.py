import os
import re
import yaml
import uuid
import json
import asyncio
from datetime import datetime
from typing import List, Dict, Any, Optional
from langchain_neo4j import Neo4jGraph
from src.core.database import db_manager
from src.core.llm import llm_manager

class CognitiveGraph:
    """
    Eva's Cognitive Memory v2 (High-Fidelity & Stable).
    Uses the core llm_manager for extraction to ensure stability and centralize LLM calls.
    """

    def __init__(self):
        self.graph: Optional[Neo4jGraph] = None
        self.relation_map = {
            "VINCULO_SOCIAL": ["novia", "novio", "primo", "prima", "amigo", "amiga", "familia", "pareja", "conocido", "socio", "colega", "friend", "cousin", "girlfriend", "boyfriend", "partner", "related"],
            "VINCULO_ESPACIAL": ["viaje", "viajo", "fuimos", "visito", "vive_en", "ubicado_en", "nacido_en", "destino", "mudo", "mudó", "cambio", "cambió", "travelled", "visit", "lived", "location", "place", "went_to", "moved"],
            "VINCULO_ACCION": ["creó", "creo", "fundó", "fundo", "fundador", "creador", "trabaja_en", "dueño_de", "produce", "miembro_de", "propietario", "dirige", "gestiona", "tiene", "works", "owner", "belongs", "member", "has", "owns", "founder", "creator"],
            "VINCULO_CONCEPTUAL": ["gusta_de", "odia", "interés", "preferencia", "definicion", "es", "llama", "likes", "hates", "knows", "es_un", "tipo_de"]
        }
        self.state_keywords = ["vive_en", "novia", "novio", "pareja", "trabaja_en", "dueño_de", "propietario", "lived", "moved"]

    async def _ensure_graph_connection(self):
        if self.graph is None:
            self.graph = Neo4jGraph(
                url=db_manager.neo4j_uri,
                username=db_manager.neo4j_user,
                password=db_manager.neo4j_password
            )

    async def record_event(self, text: str, user_id: str, session_id: str, user_name: str = "Emilio"):
        """
        Stable extraction using core llm_manager.
        Filters redundant technical data to avoid prompt saturation.
        """
        await self._ensure_graph_connection()

        # No gastar LLM en órdenes operativas cortas sin señal de memoria relacional (ej. "probá descargarlo otra vez")
        t = (text or "").strip()
        if len(t) < 120:
            rel_hint = re.search(
                r"\b(novia|novio|espos[oa]|marido|mujer|hij[oa]s?|madre|padre|herman[oa]s?|"
                r"abuel[oa]|jefe|trabaj|empleo|vivo|viv[íi]|mund|empresa|socio|fundador|"
                r"me llamo|mi nombre|conoc[íi] a|familia|pareja|amig[oa])\w*",
                t,
                re.I,
            )
            if not rel_hint and "http" not in t.lower():
                return "skipped_short_non_relational"
        
        # PRE-FILTER: Avoid storing technical dumps or tool lists as evidence
        if any(keyword in text.lower() for keyword in ["list_available_tools", "upload_document", "SISTEMA:", "SISTEMA_INTERRUPT"]):
            if len(text) > 300:
                text = text[:300] + "... [Technical data truncated to avoid saturation]"

        # 1. Structured Extraction Prompt
        extraction_prompt = f"""
        Como motor de extracción de grafos de Eva, tu tarea es analizar el texto y extraer entidades y relaciones.
        
        REGLAS CRÍTICAS:
        1. Identifica PERSONAS, LUGARES, ORGANIZACIONES y CONCEPTOS.
        2. El usuario es {user_name} (UID: {user_id}).
        3. No crees nodos para roles (como 'Novia'), úsalos como tipo de relación.
        4. Extrae atributos físicos o de perfil (como 'morocha', 'programador') y ponlos en 'perfil'.
        5. PROHIBICIÓN ABSOLUTA: No guardes fragmentos de diálogo, logs de sistema, ni transcripciones de chat. 
           PROHIBIDO guardar cosas como 'User: hola' o 'Eva: procesando'.
        6. SÍNTESIS EXTREMA: Extrae solo el HECHO puro y atómico.
           Wrong: 'El usuario dijo que Dana es su novia' o 'User: Dana es mi novia'
           Right: 'Dana es la novia de Emilio'
        
        FORMATO DE SALIDA (JSON ÚNICAMENTE):
        {{
          "nodes": [ {{"id": "NombreExacto", "type": "Persona|Lugar|Organizacion|Concepto", "perfil": "Descripción completa del atributo o perfil"}} ],
          "relationships": [ {{"source": "ID1", "target": "ID2", "type": "relación_específica"}} ]
        }}
        
        EJEMPLO CORRECTO:
        {{
          "nodes": [
            {{"id": "Dana", "type": "Persona", "perfil": "Morocha, muy linda, novia de Emilio"}},
            {{"id": "Emilio", "type": "Persona", "perfil": "Desarrollador, baterista, dueño de Ovni Studio"}},
            {{"id": "Ovni Studio", "type": "Organizacion", "perfil": "Estudio de desarrollo tecnológico"}}
          ],
          "relationships": [
            {{"source": "Emilio", "target": "Dana", "type": "novia_de"}},
            {{"source": "Emilio", "target": "Ovni Studio", "type": "dueño_de"}}
          ]
        }}
        
        TEXTO A PROCESAR:
        {text}
        """
        
        try:
            response = await llm_manager.call_llm(
                messages=[{"role": "user", "content": extraction_prompt}],
                model_type="interaction",
                system_prompt="Eres un extractor de grafos de alta precisión que solo responde en JSON.",
            )
            
            content = response.content if hasattr(response, 'content') else str(response)
            json_str = re.search(r'\{.*\}', content, re.DOTALL)
            if not json_str: return "No graph data found in LLM response."
            
            graph_data = json.loads(json_str.group())
            
            timestamp = datetime.now().isoformat()
            date_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            async_driver = await db_manager.get_neo4j_driver()
            
            async with async_driver.session() as session:
                await session.run(
                    "MERGE (s:Sesion {id: $session_id, user_id: $user_id}) SET s.last_interaction = $timestamp",
                    session_id=session_id, user_id=user_id, timestamp=timestamp
                )
                
                for node in graph_data.get("nodes", []):
                    node_cypher = f"""
                    MERGE (n:{node['type']} {{id: $id, user_id: $user_id}})
                    SET n.perfil_descriptivo = $perfil
                    SET n.menciones = coalesce(n.menciones, []) + [x IN [$text] WHERE NOT x IN coalesce(n.menciones, [])]
                    """
                    await session.run(node_cypher, id=node['id'], user_id=user_id, perfil=node.get('perfil', ''), text=text)
                
                for rel in graph_data.get("relationships", []):
                    s_id, t_id, s_type = rel['source'], rel['target'], rel['type'].lower()
                    generic_type = "VINCULO_CONCEPTUAL"
                    for g_type, keywords in self.relation_map.items():
                        if any(kw in s_type for kw in keywords):
                            generic_type = g_type
                            break
                    
                    weight = 7 if generic_type == "VINCULO_SOCIAL" and (s_id == user_name or t_id == user_name) else 4
                    
                    cypher = f"""
                    MERGE (n1 {{id: $source_id, user_id: $user_id}})
                    MERGE (n2 {{id: $target_id, user_id: $user_id}})
                    MERGE (n1)-[r:{generic_type}]->(n2)
                    ON CREATE SET r.details = $details, r.peso = $weight, r.date = $date, r.evidencias = [$text]
                    ON MATCH SET r.peso = CASE WHEN r.peso < 10 THEN r.peso + 1 ELSE 10 END, 
                                  r.evidencias = coalesce(r.evidencias, []) + [x IN [$text] WHERE NOT x IN coalesce(r.evidencias, [])]
                    """
                    await session.run(cypher, source_id=s_id, target_id=t_id, user_id=user_id, details=s_type, weight=weight, date=date_str, text=text)
            
            return f"✅ Knowledge evidence captured for {user_name} via core LLM."
        except Exception as e:
            return f"❌ Stable extraction failed: {str(e)}"
    
    async def query_memory(self, query_text: str, user_id: str) -> str:
        """
        Deep Retrieval: Returns consolidated YAML context with profiles and evidence.
        """
        await self._ensure_graph_connection()
        async_driver = await db_manager.get_neo4j_driver()
        
        import re
        tokens = [w.lower() for w in re.findall(r'\w+', query_text) if len(w) > 2]
        
        if not tokens:
            return f"# No se encontraron palabras clave suficientes en: '{query_text}'."
        
        node_query = """
        MATCH (n {user_id: $user_id})
        WHERE ANY(token IN $tokens WHERE toLower(n.id) CONTAINS token)
        RETURN n.id as nombre, 
               coalesce(n.perfil_descriptivo, 'Sin perfil') as perfil, 
               coalesce(n.menciones, []) as contexto
        LIMIT 8
        """
        
        rel_query = """
        MATCH (n {user_id: $user_id})
        WHERE ANY(token IN $tokens WHERE toLower(n.id) CONTAINS token)
        MATCH (n)-[r]-(related)
        WHERE type(r) <> 'CONTUVO_INTERACCION'
        RETURN n.id AS source, related.id AS target, type(r) AS vínculo, 
               r.details AS detalle, coalesce(r.evidencias, []) as frases_origen, r.peso as peso
        ORDER BY r.peso DESC
        LIMIT 20
        """
        
        memory_output = []
        async with async_driver.session() as session:
            nodes_res = await session.run(node_query, user_id=user_id, tokens=tokens)
            for node in await nodes_res.data():
                memory_output.append({
                    "entidad": {
                        "nombre": node['nombre'],
                        "perfil": node['perfil'],
                        "contexto": node['contexto']
                    }
                })
            
            rels_res = await session.run(rel_query, user_id=user_id, tokens=tokens)
            seen_rels = set()
            for rec in await rels_res.data():
                rel_id = f"{rec['source']}-{rec['vínculo']}-{rec['target']}"
                if rel_id in seen_rels: continue
                seen_rels.add(rel_id)
                
                unique_evidences = []
                seen_evidences = set()
                # Limit evidences to avoid prompt saturation
                for ev in rec['frases_origen'][:3]:
                    # CRITICAL: Filter out any evidence that looks like a technical log or tool result
                    if any(keyword in ev for keyword in ["success", "status", "service", "pid", "timestamp", "JSON", "yaml"]):
                        continue
                    
                    normalized = ev.strip()[:200] if len(ev) > 200 else ev.strip()
                    if normalized and normalized not in seen_evidences:
                        unique_evidences.append(ev)
                        seen_evidences.add(normalized)
                    if len(unique_evidences) >= 2: break
                
                memory_output.append({
                    "relacion": {
                        "vínculo": f"{rec['source']} -> {rec['target']}",
                        "tipo": rec['vínculo'],
                        "detalle": rec['detalle'],
                        "frase_origen": unique_evidences
                    }
                })
        
        if not memory_output:
            return f"# No se encontró memoria profunda para las palabras clave: {tokens}"
            
        yaml_context = yaml.dump(memory_output, allow_unicode=True, sort_keys=False)
        return f"### MEMORIA_COGNITIVA_CONSOLIDADA\n```yaml\n{yaml_context}```"

cognitive_graph = CognitiveGraph()
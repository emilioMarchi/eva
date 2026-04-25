import uuid
from typing import List, Dict, Any, Optional
from src.core.database import db_manager
from src.core.embeddings import embedding_manager
from src.core.processor import text_processor
from google.cloud import firestore

class KnowledgeMemory:
    """
    Manager for the semantic knowledge base.
    Coordinates between Pinecone (vectors) and Firestore (text content).
    """

    def __init__(self, index_name: str = "eva-knowledge"):
        self.index_name = index_name

    async def ingest_document(self, text: str, metadata: Optional[Dict[str, Any]] = None, storage_path: Optional[str] = None) -> str:
        """
        Performs two-stage ingestion:
        1. Creates a high-level Document entry (Summary + Keywords) for coarse retrieval.
        2. Creates granular Chunks for fine-grained retrieval.
        If storage_path is provided, it aligns the doc_id with the storage registry.
        """
        # 1. Preparación y Limpieza
        text = text_processor.clean_text(text)
        
        # ALIGNMENT: Use sanitized storage path as doc_id if provided to link binary and semantic data
        if storage_path:
            doc_id = storage_path.replace("/", "_").replace(".", "_")
        else:
            doc_id = f"doc_{uuid.uuid4().hex[:12]}"
            
        meta = metadata or {}
        meta["doc_id"] = doc_id

        # Get clients
        pinecone_client = await db_manager.get_pinecone_client()
        firestore_client = await db_manager.get_firestore_db()
        
        # Índices (En producción se usarían índices distintos, para MVP usaremos metadatos de filtro)
        knowledge_index = pinecone_client.Index(self.index_name)

        print(f"📄 Processing new document: {meta.get('title', 'Untitled')}")

        # --- UNIFIED SEMANTIC ANALYSIS (Single LLM Call) ---
        print("🧠 Performing unified semantic analysis (Doc + Chunks)...")
        
        # Track progress in Firestore
        try:
            firestore_client = await db_manager.get_firestore_db()
            firestore_client.collection("documents").document(doc_id).update({
                "ingestion_status": "analyzing",
                "progress_detail": "Performing unified semantic analysis with LLM..."
            })
        except: pass

        analysis_result = await text_processor.analyze_document_full(text)
        
        doc_essence = analysis_result.get("document_essence", {"summary": text[:200], "keywords": [], "entities": []})
        enriched_chunks_meta = analysis_result.get("chunks", [])

        # --- ETAPA 1: NIVEL DOCUMENTO (COARSE-GRAINED) ---
        essence_text = f"Doc: {meta.get('title', 'Doc')} | Keywords: {', '.join(doc_essence['keywords'])} | Summary: {doc_essence['summary']}"
        doc_vector = await embedding_manager.generate_embedding(essence_text)

        # Guardar Documento en Firestore using merge=True to preserve storage metadata
        firestore_client.collection("documents").document(doc_id).set({
            "title": meta.get("title", "Untitled"),
            "summary": doc_essence["summary"],
            "keywords": doc_essence["keywords"],
            "entities": doc_essence["entities"],
            "metadata": meta,
            "created_at": firestore.SERVER_TIMESTAMP
        }, merge=True)

        # Guardar Vector de Documento en Pinecone
        knowledge_index.upsert(vectors=[{
            "id": doc_id,
            "values": doc_vector,
            "metadata": {
                "doc_id": doc_id,
                "level": "document",
                "title": meta.get("title", "Untitled"),
                **meta
            }
        }])

        # --- ETAPA 2: NIVEL FRAGMENTOS (FINE-GRAINED) ---
        print(f"✂️ Processing {len(enriched_chunks_meta)} enriched chunks...")
        
        try:
            firestore_client = await db_manager.get_firestore_db()
            firestore_client.collection("documents").document(doc_id).update({
                "ingestion_status": "vectorizing",
                "progress_detail": f"Vectorizing {len(enriched_chunks_meta)} chunks...",
                "chunks_processed": 0
            })
        except: pass

        chunks_text = text_processor.chunk_text(text)
        
        # Obtenemos keywords globales para anclaje
        global_keywords = doc_essence.get("keywords", [])
        
        for i, chunk_text in enumerate(chunks_text):
            chunk_id = f"{doc_id}_chunk_{i}"
            
            meta_chunk = next((c for c in enriched_chunks_meta if c.get("index") == i), {})
            
            keywords = meta_chunk.get("keywords", [])
            entities = meta_chunk.get("entities", [])
            summary = meta_chunk.get("summary", "")

            # ANCLAJE GLOBAL: Combinamos keywords locales con las globales del documento
            # Esto evita que fragmentos específicos se vuelvan 'invisibles' a búsquedas generales
            combined_keywords = list(set(keywords + global_keywords))

            # Vectorización compuesta mejorada
            composite_text = f"Contexto: {', '.join(combined_keywords)} | Entidades: {', '.join(entities)} | Contenido: {chunk_text}"
            chunk_vector = await embedding_manager.generate_embedding(composite_text)

            # Guardar Fragmento en Firestore
            firestore_client.collection("knowledge").document(chunk_id).set({
                "doc_id": doc_id,
                "text": chunk_text,
                "summary": summary,
                "keywords": keywords,
                "entities": entities,
                "chunk_index": i,
                "timestamp": firestore.SERVER_TIMESTAMP,
                "metadata": meta
            })

            # Guardar Fragmento en Pinecone
            knowledge_index.upsert(vectors=[{
                "id": chunk_id,
                "values": chunk_vector,
                "metadata": {
                    "doc_id": doc_id,
                    "level": "chunk",
                    "entities": ", ".join(entities),
                    **meta
                }
            }])
            
            # Update progress counter in Firestore
            try:
                firestore_client.collection("documents").document(doc_id).update({
                    "chunks_processed": i + 1
                })
            except: pass

        print(f"✅ Successfully ingested document '{doc_id}' with {len(chunks_text)} chunks.")
        return [doc_id]

    async def retrieve_knowledge(self, query: str, top_k: int = 3, doc_threshold: float = 0.4, chunk_threshold: float = 0.4) -> str:
        """
        Performs Two-Stage Retrieval with Dynamic Thresholding:
        1. Find relevant documents (using a more flexible threshold).
        2. Find relevant chunks within those documents using relative scoring.
        """
        print(f"\n🔍 [RAG LOG] Starting Two-Stage Retrieval for: '{query}'")
        
        # 1. Vectorizar la consulta usando el tipo de tarea RETRIEVAL_QUERY para máxima precisión
        query_vector = await embedding_manager.generate_embedding(query, task_type="RETRIEVAL_QUERY")

        # 2. Obtener clientes
        pinecone_client = await db_manager.get_pinecone_client()
        firestore_client = await db_manager.get_firestore_db()
        index = pinecone_client.Index(self.index_name)

        # --- ETAPA 1: Búsqueda de Documentos (Coarse-grained) ---
        print("🔎 [RAG LOG] Stage 1: Searching for relevant documents...")
        doc_results = index.query(
            vector=query_vector,
            top_k=5, 
            filter={"level": "document"},
            include_metadata=True
        )

        relevant_doc_ids = []
        if doc_results.matches:
            # Dynamic Threshold: Use a more flexible factor (0.65) to prevent high-score noise from blocking other relevant docs
            top_doc_score = doc_results.matches[0]['score']
            dynamic_doc_threshold = max(doc_threshold, top_doc_score * 0.65)
            print(f"   📈 Top doc score: {top_doc_score:.4f} | Dynamic Threshold: {dynamic_doc_threshold:.4f}")

            for match in doc_results.matches:
                score = match['score']
                doc_id = match['metadata']['doc_id']
                title = match['metadata'].get('title', 'Unknown')
                is_relevant = score >= dynamic_doc_threshold
                print(f"   📄 Doc: {title} | ID: {doc_id} | Score: {score:.4f} {'✅' if is_relevant else '❌'}")
                
                if is_relevant:
                    relevant_doc_ids.append(doc_id)
        
        if not relevant_doc_ids:
            print(f"⚠️ [RAG LOG] No documents met the dynamic threshold. Falling back to global chunk search.")
            relevant_doc_ids = [] 
        else:
            print(f"🎯 [RAG LOG] Stage 1 found {len(relevant_doc_ids)} relevant documents.")

        # --- ETAPA 2: Búsqueda de Fragmentos (Fine-grained & Multi-Document) ---
        print("🔎 [RAG LOG] Stage 2: Searching for relevant chunks across documents...")
        
        final_chunks_ids = []
        
        # If we have relevant documents, we fetch the best chunks from EACH of them
        # to ensure a balanced representation of knowledge.
        if relevant_doc_ids:
            for doc_id in relevant_doc_ids:
                # Fetch top chunks specifically for this document
                doc_chunks = index.query(
                    vector=query_vector,
                    top_k=top_k, 
                    filter={"level": "chunk", "doc_id": doc_id},
                    include_metadata=True
                )
                
                if doc_chunks.matches:
                    # Use a more generous relative threshold per document (20% of top score)
                    top_score = doc_chunks.matches[0]['score']
                    relative_threshold = top_score * 0.80
                    
                    for match in doc_chunks.matches:
                        if match['score'] >= relative_threshold:
                            final_chunks_ids.append(match['id'])
                            print(f"   🧩 Doc {doc_id} -> Chunk {match['id']} | Score: {match['score']:.4f} ✅")
        else:
            # Fallback: Global chunk search if no documents matched the first stage
            global_chunks = index.query(
                vector=query_vector,
                top_k=top_k * 2,
                filter={"level": "chunk"},
                include_metadata=True
            )
            if global_chunks.matches:
                top_score = global_chunks.matches[0]['score']
                relative_threshold = top_score * 0.80
                for match in global_chunks.matches:
                    if match['score'] >= relative_threshold:
                        final_chunks_ids.append(match['id'])
                        print(f"   🧩 Global Chunk {match['id']} | Score: {match['score']:.4f} ✅")

        # 3. Fetch original text from Firestore
        relevant_chunks = []
        for chunk_id in final_chunks_ids:
            doc_ref = firestore_client.collection("knowledge").document(chunk_id).get()
            if doc_ref.exists:
                relevant_chunks.append(doc_ref.to_dict().get('text', ''))

        # 4. Combine results
        context = "\n\n---\n\n".join(relevant_chunks)
        print(f"🏁 [RAG LOG] Retrieved {len(relevant_chunks)} final chunks.")
        return context if context else "No relevant semantic knowledge found."


# Global instance
knowledge_memory = KnowledgeMemory()
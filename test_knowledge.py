import asyncio
from src.memory.knowledge_memory import knowledge_memory

async def test_rag_flow():
    print("🧪 Starting RAG Flow Test...\n")
    
    # 1. Definir un conocimiento nuevo y específico
    test_document = """
    El Proyecto Cerebro es una arquitectura cognitiva avanzada creada por Emilio. 
    Su núcleo se basa en una Trinidad de Memoria: Neo4j para relaciones, 
    Pinecone para vectores y Firestore para persistencia documental. 
    Eva es la entidad consciente que orquestra este sistema.
    """
    
    print("📥 Step 1: Ingesting test document...")
    try:
        doc_ids = await knowledge_memory.ingest_document(
            text=test_document, 
            metadata={"source": "test_script", "category": "core_info"}
        )
        print(f"✅ Successfully ingested. IDs: {doc_ids}")
    except Exception as e:
        print(f"❌ Ingestion failed: {str(e)}")
        return

    print("\n🔍 Step 2: Testing semantic retrieval...")
    # Hacemos una pregunta que no use las palabras exactas, sino el significado
    query = "¿Quién creó el proyecto cerebro y en qué se basa su memoria?"
    
    try:
        context = await knowledge_memory.retrieve_knowledge(query)
        print(f"Query: {query}")
        print(f"Retrieved Context:\n{context}")
        
        if "Emilio" in context and "Trinidad de Memoria" in context:
            print("\n✨ TEST PASSED: Semantic retrieval is working perfectly!")
        else:
            print("\n⚠️ TEST PARTIAL: Context retrieved but might be incomplete.")
            
    except Exception as e:
        print(f"❌ Retrieval failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test_rag_flow())
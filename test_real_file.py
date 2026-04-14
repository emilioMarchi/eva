import asyncio
from src.core.loader import document_loader
from src.memory.knowledge_memory import knowledge_memory

async def test_real_world_ingestion():
    # Use the file path provided in the environment details
    file_path = "c:/Users/USUARIO/Downloads/Neo4j-2f0594c9-Created-2026-04-13.txt"
    
    print(f"🚀 Starting Real-World Document Test with: {file_path}\n")
    
    # 1. Ingest the real file
    try:
        print("📥 Step 1: Loading and Ingesting document...")
        doc_ids = await document_loader.load_and_ingest(
            file_path=file_path, 
            metadata={"title": "Neo4j Export", "category": "Database Dump"}
        )
        print(f"✅ Successfully ingested. Document ID: {doc_ids}")
    except Exception as e:
        print(f"❌ Ingestion failed: {str(e)}")
        return

    # 2. Test retrieval with queries based on the file's likely content (Neo4j/Database)
    test_queries = [
        "¿De qué trata este documento en general?",
        "Busca detalles específicos sobre la configuración de Neo4j",
        "¿Hay alguna entidad o persona mencionada en los datos exportados?"
    ]

    print("\n🔍 Step 2: Testing Two-Stage Retrieval...")
    for i, query in enumerate(test_queries):
        print(f"\n--- Query {i+1} ---")
        print(f"Query: {query}")
        try:
            context = await knowledge_memory.retrieve_knowledge(query)
            print(f"Retrieved Context:\n{context}")
        except Exception as e:
            print(f"❌ Retrieval failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test_real_world_ingestion())
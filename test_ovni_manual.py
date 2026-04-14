import asyncio
from src.core.loader import document_loader
from src.memory.knowledge_memory import knowledge_memory

async def test_ovni_manual():
    # File path for the long document
    file_path = "identidad-manual-ovni.txt"
    
    print(f"🚀 Starting Long Document Test with: {file_path}\n")
    
    # 1. Ingest the long document
    try:
        print("📥 Step 1: Loading and Ingesting long document...")
        doc_ids = await document_loader.load_and_ingest(
            file_path=file_path, 
            metadata={"title": "Manual de Identidad OVNI", "category": "Manual Técnico"}
        )
        print(f"✅ Successfully ingested. Document ID: {doc_ids}")
    except Exception as e:
        print(f"❌ Ingestion failed: {str(e)}")
        return

    # 2. Test retrieval with queries targeting different sections
    # Since I don't have the file content, I'll use generic but targeted queries 
    # that a manual of this type would likely contain.
    test_queries = [
        "¿Cuál es el propósito principal de este manual de identidad?",
        "Busca especificaciones técnicas o reglas de diseño mencionadas",
        "¿Quién es el responsable o la entidad que emite este manual?",
        "Consulta sobre los colores o tipografías permitidas"
    ]

    print("\n🔍 Step 2: Testing Two-Stage Retrieval with Score Logs...")
    for i, query in enumerate(test_queries):
        print(f"\n{'='*60}")
        print(f"Query {i+1}: {query}")
        print(f"{'='*60}")
        try:
            # The retrieve_knowledge method now has integrated [RAG LOG]
            context = await knowledge_memory.retrieve_knowledge(
                query=query, 
                top_k=3, 
                doc_threshold=0.6, 
                chunk_threshold=0.7
            )
            print(f"\n📄 FINAL RETRIEVED CONTEXT:\n{context}")
        except Exception as e:
            print(f"❌ Retrieval failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test_ovni_manual())
import asyncio
import os
import sys

# Añadir el directorio raíz al path
sys.path.append(os.getcwd())

from src.memory.knowledge_memory import knowledge_memory
from src.core.database import db_manager

async def test_full_rag_cycle():
    print("🚀 Iniciando Test de Ciclo Completo de Conocimiento (EvaOS)...")
    
    # 1. Preparar archivo
    file_path = "identidad-manual-ovni.txt"
    if not os.path.exists(file_path):
        print(f"❌ Error: No se encuentra {file_path}")
        return

    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    print(f"\n📥 ETAPA 1: Ingesta Semántica con Anclaje Global...")
    print(f"📄 Procesando '{file_path}'...")
    
    # Simular la metadata que enviaría el agente en el flujo real
    metadata = {
        "title": file_path,
        "source": "test_suite",
        "type": "documentation"
    }
    
    # Llamada a la función de ingesta real
    doc_ids = await knowledge_memory.ingest_document(
        text=text, 
        metadata=metadata, 
        storage_path=f"test/documents/{file_path}"
    )
    print(f"✅ Ingesta completada. Document ID: {doc_ids}")

    # 2. Probar Recuperación
    print(f"\n🔍 ETAPA 2: Verificación de Recuperación...")
    query = "quien es emilio y que es ovnistudio"
    print(f"🔎 Buscando: '{query}'")
    
    context = await knowledge_memory.retrieve_knowledge(query, top_k=3)
    
    print("\n📄 RESULTADO DEL RAG:")
    print("-" * 50)
    if "No relevant semantic knowledge found" in context:
        print("❌ FALLO: No se recuperó información relevante.")
    else:
        print(context[:1000] + "..." if len(context) > 1000 else context)
    print("-" * 50)

if __name__ == "__main__":
    asyncio.run(test_full_rag_cycle())

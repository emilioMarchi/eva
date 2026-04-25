import asyncio
import os
import sys

# Añadir el directorio raíz al path para poder importar src
sys.path.append(os.getcwd())

from src.memory.knowledge_memory import knowledge_memory

async def reindex():
    core_files = [
        "identidad-manual-ovni.txt",
        "cerebro.md"
    ]
    
    print("🚀 Iniciando Re-indexación de archivos Core...")
    
    for file_name in core_files:
        if not os.path.exists(file_name):
            print(f"⚠️ Saltando {file_name} (No encontrado)")
            continue
            
        print(f"📄 Procesando {file_name}...")
        with open(file_name, "r", encoding="utf-8") as f:
            text = f.read()
            
        # Metadata básica
        metadata = {
            "title": file_name,
            "source": "local_filesystem",
            "type": "core_documentation"
        }
        
        # Ingesta (esto sobreescribirá en Pinecone y Firestore gracias al doc_id derivado del path)
        doc_ids = await knowledge_memory.ingest_document(text, metadata=metadata, storage_path=file_name)
        print(f"✅ {file_name} re-indexado con éxito. ID: {doc_ids}")

    print("\n✨ Re-indexación completada. Ahora puedes ejecutar test_rag_diagnostic.py")

if __name__ == "__main__":
    asyncio.run(reindex())

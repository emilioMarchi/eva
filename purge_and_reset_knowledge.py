import asyncio
import os
import sys
from firebase_admin import firestore, storage
from src.core.database import db_manager

# Añadir el directorio raíz al path
sys.path.append(os.getcwd())

async def purge_all():
    print("🔥 Iniciando PURGA TOTAL de Conocimiento (EvaOS)...")
    print("⚠️  Esta operación borrará Pinecone, Firestore y Firebase Storage.")
    
    # 1. Limpiar Firestore
    print("\n1️⃣ Limpiando Firestore...")
    db = await db_manager.get_firestore_db()
    
    collections = ["documents", "knowledge"]
    for col_name in collections:
        docs = db.collection(col_name).stream()
        deleted = 0
        for doc in docs:
            doc.reference.delete()
            deleted += 1
        print(f"   ✅ Colección '{col_name}': {deleted} documentos borrados.")

    # 2. Limpiar Pinecone
    print("\n2️⃣ Limpiando Pinecone Index...")
    try:
        pc = await db_manager.get_pinecone_client()
        index = pc.Index("eva-knowledge")
        # Borrar todos los vectores en el namespace default
        index.delete(delete_all=True)
        print("   ✅ Índice Pinecone vaciado.")
    except Exception as e:
        print(f"   ❌ Error en Pinecone: {str(e)}")

    # 3. Limpiar Firebase Storage
    print("\n3️⃣ Limpiando Firebase Storage...")
    try:
        bucket = storage.bucket("eva-0-2f387.firebasestorage.app")
        blobs = bucket.list_blobs()
        deleted = 0
        for blob in blobs:
            blob.delete()
            deleted += 1
        print(f"   ✅ Storage: {deleted} archivos borrados.")
    except Exception as e:
        print(f"   ❌ Error en Storage: {str(e)}")

    print("\n✨ PURGA COMPLETADA. El sistema está limpio.")

if __name__ == "__main__":
    asyncio.run(purge_all())

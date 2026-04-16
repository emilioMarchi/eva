import asyncio
import os
from src.core.storage_manager import storage_manager
from src.memory.knowledge_memory import knowledge_memory
from src.core.database import db_manager

async def run_alignment_test():
    print("🚀 Starting Cognitive Alignment Test...")
    
    # 1. Setup
    local_file = "identidad-manual-ovni.txt"
    remote_path = "ovnistudio/manuales/identidad-manual-ovni.txt"
    
    if not os.path.exists(local_file):
        print(f"❌ Local file {local_file} not found. Test aborted.")
        return

    try:
        # --- STEP 1: Physical Upload ---
        print("\n--- Step 1: Physical Upload ---")
        public_url = await storage_manager.upload_file(
            local_path=local_file, 
            remote_path=remote_path,
            metadata={"test_run": "alignment_test", "version": "1.0"}
        )
        print(f"✅ File uploaded. URL: {public_url}")

        # --- STEP 2: Verify Firestore Registry ---
        print("\n--- Step 2: Verifying Firestore Registry ---")
        firestore = await db_manager.get_firestore_db()
        doc_id = remote_path.replace("/", "_").replace(".", "_")
        doc_ref = firestore.collection("documents").document(doc_id).get()
        
        if doc_ref.exists:
            data = doc_ref.to_dict()
            print(f"✅ Registry found! ID: {doc_id}")
            print(f"   - Storage Path: {data.get('storage_path')}")
            print(f"   - Public URL: {data.get('public_url')}")
        else:
            print(f"❌ Registry NOT found for ID: {doc_id}")
            return

        # --- STEP 3: Semantic Ingestion (Aligned) ---
        print("\n--- Step 3: Aligned Semantic Ingestion ---")
        with open(local_file, 'r', encoding='utf-8') as f:
            text = f.read()
            
        # We pass storage_path to ensure the same doc_id is used
        ingested_ids = await knowledge_memory.ingest_document(
            text=text, 
            metadata={"title": "Manual de Identidad OVNI"}, 
            storage_path=remote_path
        )
        print(f"✅ Ingested into Knowledge Base. Doc ID: {ingested_ids[0]}")

        # --- STEP 4: Final Linkage Validation ---
        print("\n--- Step 4: Final Linkage Validation ---")
        if ingested_ids[0] == doc_id:
            print("🎯 SUCCESS: Binary and Semantic IDs are perfectly aligned!")
        else:
            print(f"❌ FAILURE: ID Mismatch! Storage: {doc_id} vs Knowledge: {ingested_ids[0]}")

        # Verify chunks linkage
        chunks = firestore.collection("knowledge").where("doc_id", "==", doc_id).stream()
        chunk_count = sum(1 for _ in chunks)
        print(f"🧩 Found {chunk_count} semantic chunks linked to this physical file.")

    except Exception as e:
        print(f"❌ Test failed with error: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(run_alignment_test())
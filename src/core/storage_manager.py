import os
from typing import Dict, Any, Optional, List
from firebase_admin import storage, firestore
from src.core.database import db_manager

class StorageManager:
    """
    Handles physical file operations in cloud storage (Firebase Storage).
    Provides low-level methods for uploading, downloading, and managing files.
    """

    def __init__(self, bucket_name: Optional[str] = None):
        # Si no se pasa un bucket_name, intentamos obtenerlo de las variables de entorno
        # o usamos el que me proporcionaste como fallback seguro.
        self.bucket_name = bucket_name or os.getenv("FIREBASE_STORAGE_BUCKET") or "eva-0-2f387.firebasestorage.app"
        self.bucket = None

    async def _get_bucket(self):
        """Lazy initialization of the Firebase Storage bucket."""
        if self.bucket is None:
            # We assume db_manager handles firebase admin initialization
            await db_manager.get_firestore_db() 
            self.bucket = storage.bucket(self.bucket_name)
        return self.bucket

    async def upload_file(self, local_path: str, remote_path: str, content_type: str = "application/octet-stream", metadata: Optional[Dict[str, Any]] = None) -> str:
        """
        Uploads a local file to the cloud storage and registers its metadata in Firestore.
        Returns the public URL or the internal path.
        """
        bucket = await self._get_bucket()
        blob = bucket.blob(remote_path)
        
        print(f"📤 Uploading {local_path} to {remote_path}...")
        blob.upload_from_filename(local_path, content_type=content_type)
        
        # Make it publicly accessible
        blob.make_public()
        public_url = blob.public_url
        
        # --- ALIGNMENT WITH KNOWLEDGE BASE ---
        # Register the file in the 'documents' collection so we have a consistent registry
        try:
            firestore_client = await db_manager.get_firestore_db()
            # Use a sanitized version of the remote path as the document ID to avoid duplicates
            doc_id = remote_path.replace("/", "_").replace(".", "_")
            
            doc_data = {
                "storage_path": remote_path,
                "public_url": public_url,
                "filename": os.path.basename(local_path),
                "size": os.path.getsize(local_path),
                "content_type": content_type,
                "updated_at": firestore.SERVER_TIMESTAMP,
                **(metadata or {})
            }
            
            firestore_client.collection("documents").document(doc_id).set(doc_data, merge=True)
            print(f"📝 Registered {remote_path} in Firestore 'documents' collection.")
        except Exception as e:
            print(f"⚠️ Warning: Failed to register file in Firestore: {str(e)}")
            
        return public_url

    async def upload_from_bytes(self, data: bytes, remote_path: str, filename: str, content_type: str = "application/octet-stream", metadata: Optional[Dict[str, Any]] = None) -> str:
        """
        Uploads raw bytes to cloud storage. Used for files sent from the remote client.
        """
        bucket = await self._get_bucket()
        blob = bucket.blob(remote_path)
        
        print(f"📤 Uploading bytes to {remote_path}...")
        blob.upload_from_string(data, content_type=content_type)
        
        blob.make_public()
        public_url = blob.public_url
        
        try:
            firestore_client = await db_manager.get_firestore_db()
            doc_id = remote_path.replace("/", "_").replace(".", "_")
            
            doc_data = {
                "storage_path": remote_path,
                "public_url": public_url,
                "filename": filename,
                "size": len(data),
                "content_type": content_type,
                "updated_at": firestore.SERVER_TIMESTAMP,
                **(metadata or {})
            }
            
            firestore_client.collection("documents").document(doc_id).set(doc_data, merge=True)
            print(f"📝 Registered {remote_path} (from bytes) in Firestore.")
        except Exception as e:
            print(f"⚠️ Warning: Failed to register bytes upload in Firestore: {str(e)}")
            
        return public_url

    async def download_file(self, remote_path: str, local_path: str) -> bool:
        """
        Downloads a file from cloud storage to a local path.
        """
        bucket = await self._get_bucket()
        blob = bucket.blob(remote_path)
        
        if not blob.exists():
            print(f"❌ File {remote_path} does not exist in storage.")
            return False
            
        print(f"📥 Downloading {remote_path} to {local_path}...")
        blob.download_to_filename(local_path)
        return True

    async def delete_file(self, remote_path: str) -> bool:
        """
        Deletes a file from cloud storage.
        """
        bucket = await self._get_bucket()
        blob = bucket.blob(remote_path)
        
        if blob.exists():
            blob.delete()
            print(f"🗑️ Deleted {remote_path} from storage.")
            return True
        return False

    async def list_files(self, prefix: str = "") -> List[Dict[str, Any]]:
        """
        Lists files. It first tries to query the Firestore 'documents' registry 
        for a faster and more metadata-rich list. If not available, falls back to bucket listing.
        """
        try:
            firestore_client = await db_manager.get_firestore_db()
            # Query documents that start with the given prefix in their storage_path
            # Note: Firestore doesn't support 'startsWith' directly in a simple way without a range query
            # For now, we fetch all and filter, or use the bucket listing as fallback.
            
            # Try to get documents from the registry
            docs = firestore_client.collection("documents").stream()
            
            files = []
            for doc in docs:
                data = doc.to_dict()
                path = data.get("storage_path", "")
                if not prefix or path.startswith(prefix):
                    files.append({
                        "name": path,
                        "size": data.get("size"),
                        "content_type": data.get("content_type"),
                        "updated": data.get("updated_at"),
                        "metadata": data
                    })
            
            if files:
                print(f"✅ Listed {len(files)} files from Firestore registry.")
                return files
        except Exception as e:
            print(f"⚠️ Firestore registry list failed, falling back to bucket: {str(e)}")
            
        # Fallback to bucket listing if Firestore is empty or fails
        bucket = await self._get_bucket()
        blobs = bucket.list_blobs(prefix=prefix)
        
        files = []
        for blob in blobs:
            files.append({
                "name": blob.name,
                "size": blob.size,
                "content_type": blob.content_type,
                "updated": blob.updated
            })
        return files

# Global instance
storage_manager = StorageManager()
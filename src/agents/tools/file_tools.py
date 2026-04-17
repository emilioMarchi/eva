import os
from typing import List, Dict, Any, Optional
from firebase_admin import firestore
from src.core.storage_manager import storage_manager
from src.core.database import db_manager

class FileManagementTools:
    """
    High-level tools for the Agent to interact with the file system and cloud storage.
    These methods are designed to be exposed as Agent Tools.
    """

    def get_tools(self):
        """Returns the tool specifications for the LLM."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "upload_document",
                    "description": "Uploads a file from the local filesystem of the server where Eva is running to the cloud storage. Use paths relative to the project root.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "local_path": {"type": "string", "description": "The path to the local file relative to the project root (e.g., 'documents/file.txt')."},
                            "destination_folder": {"type": "string", "description": "The target folder in cloud storage."}
                        },
                        "required": ["local_path", "destination_folder"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "list_files_in_folder",
                    "description": "Lists files in a specific cloud storage folder. Includes metadata such as 'ingestion_status' (processing, completed, failed) to track semantic memory integration. If folder_path is empty or '/', it lists ALL files recursively.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "folder_path": {"type": "string", "description": "The folder path to list. Use empty string for root/recursive search."}
                        },
                        "required": ["folder_path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "delete_document",
                    "description": "Deletes a file from cloud storage.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "remote_path": {"type": "string", "description": "The full path of the file to delete in storage."}
                        },
                        "required": ["remote_path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "download_document",
                    "description": "Downloads a file from cloud storage to a local directory.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "remote_path": {"type": "string", "description": "The full path of the file in storage."},
                            "local_destination_dir": {"type": "string", "description": "The local directory to save the file."}
                        },
                        "required": ["remote_path", "local_destination_dir"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "request_local_file",
                    "description": "Requests a file from the user's local machine using a search pattern. The client will find the best match (fuzzy search) and upload it to the cloud storage.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "pattern": {"type": "string", "description": "The name or part of the name of the file to search for (e.g., 'planificacion')."},
                            "destination_folder": {"type": "string", "description": "The folder in cloud storage where the file should be saved."}
                        },
                        "required": ["pattern", "destination_folder"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "create_document",
                    "description": "Creates a new document in cloud storage with provided content. Use this to save summaries, plans, or generated reports.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "content": {"type": "string", "description": "The full text content of the document."},
                            "remote_path": {"type": "string", "description": "The path and filename where the document should be saved (e.g., 'reports/summary.txt')."}
                        },
                        "required": ["content", "remote_path"]
                    }
                }
            }
        ]

    @staticmethod
    async def upload_document(local_path: str, destination_folder: str) -> Dict[str, Any]:
        """
        Uploads a local file to the cloud storage and triggers asynchronous semantic ingestion.
        """
        from src.memory.knowledge_memory import knowledge_memory
        import asyncio

        if not os.path.exists(local_path):
            return {"success": False, "error": f"Local file not found: {local_path}"}

        filename = os.path.basename(local_path)
        remote_path = f"{destination_folder.strip('/')}/{filename}"
        
        try:
            # 1. Physical Upload (Synchronous part of the tool)
            url = await storage_manager.upload_file(local_path, remote_path)
            
            # 2. Asynchronous Semantic Ingestion (Fire-and-forget)
            # We create a background task so the agent can continue interacting with the user
            async def background_ingestion():
                firestore_client = None
                doc_id = remote_path.replace("/", "_").replace(".", "_")
                try:
                    firestore_client = await db_manager.get_firestore_db()
                    firestore_client.collection("documents").document(doc_id).update({
                        "ingestion_status": "processing",
                        "progress_detail": "Starting semantic analysis...",
                        "updated_at": firestore.SERVER_TIMESTAMP
                    })
                    
                    # Basic validation: only process text-like files for RAG
                    # In a real scenario, we'd use a proper file-type detector
                    if not filename.lower().endswith(('.txt', '.md', '.json', '.csv')):
                        firestore_client.collection("documents").document(doc_id).update({
                            "ingestion_status": "skipped",
                            "progress_detail": "File type not supported for automatic semantic ingestion."
                        })
                        return

                    with open(local_path, 'r', encoding='utf-8', errors='ignore') as f:
                        text = f.read()
                    
                    if not text.strip():
                        firestore_client.collection("documents").document(doc_id).update({
                            "ingestion_status": "failed",
                            "progress_detail": "File is empty."
                        })
                        return

                    # We use the aligned storage_path to link binary and semantic data
                    await knowledge_memory.ingest_document(
                        text=text, 
                        metadata={"title": filename, "source": "agent_upload"}, 
                        storage_path=remote_path
                    )
                    
                    # Mark as completed
                    firestore_client.collection("documents").document(doc_id).update({
                        "ingestion_status": "completed",
                        "progress_detail": "Successfully integrated into semantic memory.",
                        "updated_at": firestore.SERVER_TIMESTAMP
                    })
                    print(f"✅ Background ingestion completed for {remote_path}")
                except Exception as e:
                    print(f"❌ Background ingestion failed for {remote_path}: {str(e)}")
                    if firestore_client:
                        try:
                            firestore_client.collection("documents").document(doc_id).update({
                                "ingestion_status": "failed", 
                                "error": str(e),
                                "updated_at": firestore.SERVER_TIMESTAMP
                            })
                        except: pass

            # Launch the task in a separate thread to avoid blocking the Event Loop
            # This ensures that the semantic ingestion runs truly in parallel with the agent's interaction
            asyncio.create_task(asyncio.to_thread(lambda: asyncio.run(background_ingestion())))
            
            return {
                "success": True,
                "message": f"File '{filename}' uploaded successfully. I've started processing its content in the background to integrate it into my memory.",
                "url": url,
                "remote_path": remote_path
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def list_files_in_folder(folder_path: str = "") -> Dict[str, Any]:
        """
        Lists files in a specific cloud storage folder. If folder_path is empty or '/', 
        it performs a recursive search to list ALL files in the storage.
        """
        try:
            # Normalize path
            path = folder_path.strip("/") if folder_path else ""
            
            if not path:
                # Recursive listing of everything in storage
                # We use list_files with empty prefix to get everything
                files = await storage_manager.list_files(prefix="")
            else:
                # Specific folder listing
                prefix = path + "/"
                files = await storage_manager.list_files(prefix=prefix)
                
            return {
                "success": True,
                "folder": path if path else "root",
                "files": files,
                "is_recursive": not path
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def delete_document(remote_path: str) -> Dict[str, Any]:
        """
        Deletes a file from cloud storage.
        """
        try:
            success = await storage_manager.delete_file(remote_path)
            if success:
                return {"success": True, "message": f"File '{remote_path}' deleted successfully."}
            return {"success": False, "error": "File not found in storage."}
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def request_local_file(pattern: str, destination_folder: str) -> Dict[str, Any]:
        """
        Triggers a request to the remote client to find and upload a file.
        Note: The actual upload is handled by the client-server WebSocket bridge.
        """
        return {
            "success": True, 
            "message": f"I have sent a request to your local machine to find a file matching '{pattern}' and upload it to '{destination_folder}'. I will process it as soon as it arrives."
        }

    @staticmethod
    async def create_document(content: str, remote_path: str) -> Dict[str, Any]:
        """
        Creates a new document in cloud storage from a string of content.
        """
        try:
            filename = os.path.basename(remote_path)
            # Convert content to bytes
            data = content.encode('utf-8')
            
            # Use the storage manager to upload bytes directly
            url = await storage_manager.upload_from_bytes(
                data=data,
                remote_path=remote_path,
                filename=filename,
                content_type="text/plain"
            )
            
            return {
                "success": True,
                "message": f"Document created successfully at {remote_path}",
                "url": url
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def download_document(remote_path: str, local_destination_dir: str) -> Dict[str, Any]:
        """
        Downloads a file from cloud storage to a local directory.
        """
        if not os.path.exists(local_destination_dir):
            os.makedirs(local_destination_dir)
            
        filename = os.path.basename(remote_path)
        local_path = os.path.join(local_destination_dir, filename)
        
        try:
            success = await storage_manager.download_file(remote_path, local_path)
            if success:
                return {
                    "success": True, 
                    "message": f"File downloaded to {local_path}",
                    "local_path": local_path
                }
            return {"success": False, "error": "Download failed."}
        except Exception as e:
            return {"success": False, "error": str(e)}

# Global instance
file_tools = FileManagementTools()
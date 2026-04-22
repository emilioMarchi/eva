import os
from typing import List, Dict, Any, Optional
from firebase_admin import firestore
from src.core.storage_manager import storage_manager
from src.core.database import db_manager
from src.core.system_kernel import kernel

class FileManagementTools:
    """
    High-level tools for the Agent to interact with the file system and cloud storage.
    These methods are designed to be exposed as Agent Tools.
    """
    # Define the safe root directory to prevent Path Traversal attacks
    # This ensures the agent can only access files within the project directory
    SAFE_ROOT = os.path.abspath(os.getcwd())

    @staticmethod
    def _validate_safe_path(path: str) -> str:
        """
        Validates that a given path is within the SAFE_ROOT.
        Returns the absolute path if safe, otherwise raises a PermissionError.
        """
        abs_path = os.path.abspath(path)
        if os.path.commonpath([FileManagementTools.SAFE_ROOT, abs_path]) != FileManagementTools.SAFE_ROOT:
            raise PermissionError(f"Security Violation: Access to path {path} is forbidden. Path is outside the safe root.")
        return abs_path

    @staticmethod
    def _normalize_firestore_entry(entry):
        """Recursively converts Firestore-specific types (e.g., timestamps) into JSON-serializable data."""
        if isinstance(entry, dict):
            return {k: FileManagementTools._normalize_firestore_entry(v) for k, v in entry.items()}
        if isinstance(entry, list):
            return [FileManagementTools._normalize_firestore_entry(item) for item in entry]
        if hasattr(entry, "isoformat"):
            try:
                return entry.isoformat()
            except Exception:
                return str(entry)
        return entry

    @staticmethod
    async def upload_document(local_path: str, destination_folder: str, session_id: str, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Delegates the file upload and ingestion to the System Kernel as a background process.
        """
        try:
            # Security: Validate path before delegating
            safe_local_path = FileManagementTools._validate_safe_path(local_path)
            
            # Define the actual work to be done by the Kernel
            async def upload_task():
                from src.memory.knowledge_memory import knowledge_memory
                import asyncio
                
                filename = os.path.basename(safe_local_path)
                remote_path = f"{destination_folder.strip('/')}/{filename}"
                
                # 1. Physical Upload
                url = await storage_manager.upload_file(safe_local_path, remote_path)
                
                # 2. Semantic Ingestion
                firestore_client = await db_manager.get_firestore_db()
                doc_id = remote_path.replace("/", "_").replace(".", "_")
                import datetime
                import pytz
                tz = pytz.timezone('America/Argentina/Buenos_Aires')
                now_local = datetime.datetime.now(tz)
                
                # Basic validation for RAG
                if filename.lower().endswith(('.txt', '.md', '.json', '.csv')):
                    with open(safe_local_path, 'r', encoding='utf-8', errors='ignore') as f:
                        text = f.read()
                    if text.strip():
                        await knowledge_memory.ingest_document(
                            text=text, 
                            metadata={"title": filename, "source": "agent_upload"}, 
                            storage_path=remote_path
                        )
                        firestore_client.collection("documents").document(doc_id).set({
                            "ingestion_status": "completed",
                            "updated_at": firestore.SERVER_TIMESTAMP,
                            "uploaded_at_local": now_local.isoformat()
                        }, merge=True)
                    else:
                        firestore_client.collection("documents").document(doc_id).set({
                            "ingestion_status": "created",
                            "uploaded_at_local": now_local.isoformat()
                        }, merge=True)
                
                return {"url": url, "remote_path": remote_path, "status": "completed"}

            # Delegate to Kernel
            pid = kernel.spawn_process(session_id, "upload_document", upload_task, user_role=user_role, user_id=user_id)
            return {
                "success": True, 
            "status": "DELEGATED",
                "pid": pid, 
                "message": f"Upload process started in background (PID: {pid}). I will notify you when it's complete."
            }
        except PermissionError as e:
            return {"success": False, "error": str(e)}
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
                files = [FileManagementTools._normalize_firestore_entry(f) for f in await storage_manager.list_files(prefix="")]
            else:
                # Specific folder listing
                prefix = path + "/"
                files = [FileManagementTools._normalize_firestore_entry(f) for f in await storage_manager.list_files(prefix=prefix)]
                
            return {
                "success": True,
                "folder": path if path else "root",
                "files": files,
                "is_recursive": not path
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    @staticmethod
    async def delete_document(remote_path: str, session_id: str, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Delegates the file deletion to the System Kernel as a background process.
        """
        try:
            # Security: Basic validation to prevent obvious path traversal in the remote path string
            if ".." in remote_path or remote_path.startswith("/etc") or remote_path.startswith("C:\\Windows"):
                return {"success": False, "error": "Security Violation: Invalid remote path."}

            async def delete_task():
                success = await storage_manager.delete_file(remote_path)
                return {"success": success, "remote_path": remote_path, "status": "completed"}

            pid = kernel.spawn_process(session_id, "delete_document", delete_task, user_role=user_role, user_id=user_id)
            return {
                "success": True, 
                "status": "DELEGATED",
                "pid": pid, 
                "message": f"Deletion process started in background (PID: {pid}). I will notify you when it's complete."
            }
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
    async def download_document(remote_path: str, local_destination_dir: str, session_id: str, user_role: str = "USER", user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Delegates the file download to the System Kernel as a background process.
        """
        try:
            # Security: Validate destination directory before delegating
            safe_dest_dir = FileManagementTools._validate_safe_path(local_destination_dir)
            
            async def download_task():
                if not os.path.exists(safe_dest_dir):
                    os.makedirs(safe_dest_dir)
                
                filename = os.path.basename(remote_path)
                local_path = os.path.join(safe_dest_dir, filename)
                
                success = await storage_manager.download_file(remote_path, local_path)
                return {"success": success, "local_path": local_path, "status": "completed"}

            pid = kernel.spawn_process(session_id, "download_document", download_task, user_role=user_role, user_id=user_id)
            return {
                "success": True, 
                "status": "DELEGATED",
                "pid": pid, 
                "message": f"Download process started in background (PID: {pid}). I will notify you when it's complete."
            }
        except PermissionError as e:
            return {"success": False, "error": str(e)}
        except Exception as e:
            return {"success": False, "error": str(e)}

# Global instance
file_tools = FileManagementTools()
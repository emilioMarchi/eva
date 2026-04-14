import os
import json
from typing import Dict, Any, Optional
from src.memory.knowledge_memory import knowledge_memory

class DocumentLoader:
    """
    Utility to load documents from different file formats and ingest them 
    into the KnowledgeMemory system.
    """

    @staticmethod
    async def load_and_ingest(file_path: str, metadata: Optional[Dict[str, Any]] = None):
        """
        Detects file type, reads content, and ingests it into the RAG system.
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        file_extension = os.path.splitext(file_path)[1].lower()
        filename = os.path.basename(file_path)
        
        # Default metadata if none provided
        final_metadata = metadata or {}
        final_metadata["filename"] = filename
        if "title" not in final_metadata:
            final_metadata["title"] = filename

        print(f"📖 Loading file: {file_path}")
        
        if file_extension == '.txt':
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
        
        elif file_extension == '.json':
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                # If JSON is a list of dicts, combine them. If it's a single dict, convert to string.
                if isinstance(data, list):
                    content = "\n\n".join([str(item) for item in data])
                elif isinstance(data, dict):
                    # Try to find a 'content' or 'text' field, otherwise dump everything
                    content = data.get("content", data.get("text", json.dumps(data, indent=2, ensure_ascii=False)))
                else:
                    content = str(data)
        else:
            raise ValueError(f"Unsupported file extension: {file_extension}. Only .txt and .json are supported.")

        print(f"✅ File read successfully. Size: {len(content)} characters.")
        
        # Ingest into the Two-Stage RAG system
        doc_ids = await knowledge_memory.ingest_document(
            text=content, 
            metadata=final_metadata
        )
        
        return doc_ids

# Global instance
document_loader = DocumentLoader()
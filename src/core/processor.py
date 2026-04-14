import re
import asyncio
from typing import List, Dict, Any
from src.core.llm import llm_manager

class TextProcessor:
    """
    Handles text cleaning, chunking, and semantic enrichment for RAG pipelines.
    Uses LLM to extract keywords and entities to improve embedding precision.
    """
    
    def __init__(self, chunk_size: int = 400, chunk_overlap: int = 100):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def clean_text(self, text: str) -> str:
        """
        Performs basic cleaning to remove noise from text documents.
        """
        text = re.sub(r'\n\s*\n', '\n\n', text)
        text = re.sub(r' +', ' ', text)
        text = "".join(char for char in text if char.isprintable() or char in '\n\r\t')
        return text.strip()

    def chunk_text(self, text: str) -> List[str]:
        """
        Splits text into overlapping chunks to maintain context.
        """
        text = self.clean_text(text)
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + self.chunk_size
            chunk = text[start:end]
            chunks.append(chunk)
            start += (self.chunk_size - self.chunk_overlap)
            if end >= len(text):
                break
                
        return chunks

    async def analyze_document_full(self, text: str) -> Dict[str, Any]:
        """
        Optimized semantic analysis: Extracts document essence and chunk enrichment 
        in a single (or minimized) LLM call to economize tokens and time.
        """
        chunks = self.chunk_text(text)
        
        # Prepare a formatted string of chunks for the LLM
        chunks_formatted = "\n".join([f"Chunk {i}: {c}" for i, c in enumerate(chunks)])
        
        system_prompt = (
            "You are a high-efficiency semantic analyzer. Your goal is to process a document "
            "and extract its global essence AND a detailed analysis of its chunks in ONE response.\n\n"
            "Return ONLY a JSON object with this structure:\n"
            "{\n"
            "  \"document_essence\": {\n"
            "    \"summary\": \"Global summary of the whole document\",\n"
            "    \"keywords\": [\"global_kw1\", \"global_kw2\"],\n"
            "    \"entities\": [\"global_ent1\", \"global_ent2\"]\n"
            "  },\n"
            "  \"chunks\": [\n"
            "    {\n"
            "      \"index\": 0,\n"
            "      \"keywords\": [\"kw1\", \"kw2\"],\n"
            "      \"entities\": [\"ent1\"],\n"
            "      \"summary\": \"Short summary of this chunk\"\n"
            "    }, ...\n"
            "  ]\n"
            "}"
        )
        
        messages = [{"role": "user", "content": f"Document Content:\n\n{chunks_formatted}"}]
        
        try:
            response = await llm_manager.call_llm(
                messages=messages,
                model_type="interaction",
                system_prompt=system_prompt
            )
            
            clean_json = response.replace("```json", "").replace("```", "").strip()
            import json
            return json.loads(clean_json)
        except Exception as e:
            print(f"⚠️ Full analysis failed, falling back to basic: {str(e)}")
            # Fallback: minimal data to avoid breaking the pipeline
            return {
                "document_essence": {"summary": text[:200], "keywords": [], "entities": []},
                "chunks": [{"index": i, "keywords": [], "entities": [], "summary": ""} for i in range(len(chunks))]
            }

    async def enrich_chunk(self, chunk: str) -> Dict[str, Any]:
        """
        Fallback/Legacy method for single chunk enrichment.
        """
        # ... (keeping original for compatibility)
        system_prompt = (
            "You are a semantic analysis expert. Your task is to extract the core essence of a text fragment. "
            "Return ONLY a JSON object with the following keys: "
            "'keywords' (list of 3-5 core concepts), "
            "'entities' (list of people, projects, technologies, or organizations), "
            "and 'summary' (a one-sentence ultra-condensed version of the chunk)."
        )
        messages = [{"role": "user", "content": f"Analyze this text:\n\n{chunk}"}]
        try:
            response = await llm_manager.call_llm(messages=messages, model_type="interaction", system_prompt=system_prompt)
            clean_json = response.replace("```json", "").replace("```", "").strip()
            import json
            data = json.loads(clean_json)
            return {"original_text": chunk, "keywords": data.get("keywords", []), "entities": data.get("entities", []), "summary": data.get("summary", "")}
        except Exception as e:
            return {"original_text": chunk, "keywords": [], "entities": [], "summary": ""}

# Global instance for easy access
text_processor = TextProcessor()

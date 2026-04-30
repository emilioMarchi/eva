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
        Análisis semántico optimizado: Extrae la esencia global y el enriquecimiento de fragmentos.
        Usa el modelo de razonamiento (Pro) para asegurar máxima calidad y consistencia de idioma.
        """
        chunks = self.chunk_text(text)
        chunks_formatted = "\n".join([f"Fragmento {i}: {c}" for i, c in enumerate(chunks)])
        
        system_prompt = (
            "Eres un analista semántico de alta precisión. Tu objetivo es procesar un documento "
            "y extraer su esencia global Y un análisis detallado de sus fragmentos en una sola respuesta.\n\n"
            "REGLAS CRÍTICAS:\n"
            "1. El idioma de salida (resumen y keywords) DEBE SER EL MISMO que el idioma del documento original.\n"
            "2. Si el documento está en Español, responde en Español.\n\n"
            "Devuelve ÚNICAMENTE un objeto JSON con esta estructura:\n"
            "{\n"
            "  \"document_essence\": {\n"
            "    \"summary\": \"Resumen global detallado de todo el documento\",\n"
            "    \"keywords\": [\"keyword1\", \"keyword2\"],\n"
            "    \"entities\": [\"entidad1\", \"entidad2\"]\n"
            "  },\n"
            "  \"chunks\": [\n"
            "    {\n"
            "      \"index\": 0,\n"
            "      \"keywords\": [\"kw1\", \"kw2\"],\n"
            "      \"entities\": [\"ent1\"],\n"
            "      \"summary\": \"Resumen corto de este fragmento\"\n"
            "    }, ...\n"
            "  ]\n"
            "}"
        )
        
        messages = [{"role": "user", "content": f"Contenido del Documento:\n\n{chunks_formatted}"}]
        
        try:
            # Structured doc index: Flash by default (reasoning tier); override via llm_config if needed
            response = await llm_manager.call_llm(
                messages=messages,
                model_type="reasoning",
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

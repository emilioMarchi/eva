import os
from typing import List
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

class EmbeddingManager:
    """
    Manager for generating vector embeddings using Google Generative AI directly.
    Bypasses LiteLLM for embeddings to avoid API versioning issues (404 errors).
    """
    
    def __init__(self, model: str = "models/gemini-embedding-2-preview"):
        self.model = model
        # Configure the SDK with the API Key from environment
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise EnvironmentError("Missing GOOGLE_API_KEY in .env file")
        genai.configure(api_key=api_key)

    async def generate_embedding(self, text: str) -> List[float]:
        """
        Generates a vector embedding for the given text using the Google AI SDK.
        """
        try:
            # The SDK call is synchronous, so we wrap it if necessary or just call it.
            # For MVP, a direct call is fine as embedding is fast.
            result = genai.embed_content(
                model=self.model,
                content=text,
                task_type="retrieval_document",
                output_dimensionality=1024
            )
            return result['embedding']
        except Exception as e:
            print(f"❌ Embedding Error: {str(e)}")
            raise e

# Global instance for easy access
embedding_manager = EmbeddingManager()
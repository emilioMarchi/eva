import os
from typing import List
from google import genai
from dotenv import load_dotenv

load_dotenv()

class EmbeddingManager:
    """
    Manager for generating vector embeddings using the modern Google GenAI SDK.
    Migrated from google-generativeai to google-genai for Python 3.14 compatibility.
    """
    
    def __init__(self, model: str = "gemini-embedding-001"):
        self.model = model
        # Configure the Client with the API Key from environment
        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise EnvironmentError("Missing GOOGLE_API_KEY in .env file")
        
        self.client = genai.Client(api_key=api_key)

    async def generate_embedding(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> List[float]:
        """
        Generates a vector embedding for the given text using the new Google GenAI SDK.
        Allows specifying task_type (e.g., RETRIEVAL_QUERY, RETRIEVAL_DOCUMENT) for better precision.
        """
        try:
            # Use the new client.models.embed_content syntax
            result = self.client.models.embed_content(
                model=self.model,
                contents=text,
                config={
                    "task_type": task_type,
                    "output_dimensionality": 1024
                }
            )
            # The new SDK returns a response object where embeddings are in a list
            return result.embeddings[0].values
        except Exception as e:
            print(f"❌ Embedding Error: {str(e)}")
            raise e

# Global instance for easy access
embedding_manager = EmbeddingManager()
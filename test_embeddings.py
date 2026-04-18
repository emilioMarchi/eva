import asyncio
from src.core.embeddings import embedding_manager

async def test():
    print("🧪 Testing Embedding Generation with gemini-embedding-001...")
    try:
        text = "Prueba de embeddings para Eva"
        vector = await embedding_manager.generate_embedding(text)
        print(f"✅ Success! Vector generated.")
        print(f"Vector length: {len(vector)}")
        print(f"First 5 values: {vector[:5]}")
    except Exception as e:
        print(f"❌ Failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test())
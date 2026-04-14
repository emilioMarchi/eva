import os
import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

def list_embedding_models():
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("Missing GOOGLE_API_KEY")
        return
    
    genai.configure(api_key=api_key)
    
    print("Listing available models that support 'embedContent'...")
    try:
        for m in genai.list_models():
            if 'embedContent' in m.supported_generation_methods:
                print(f"Model Name: {m.name}")
    except Exception as e:
        print(f"Error listing models: {e}")

if __name__ == "__main__":
    list_embedding_models()
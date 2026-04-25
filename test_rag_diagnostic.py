import asyncio
import os
import sys

# Añadir el directorio raíz al path para poder importar src
sys.path.append(os.getcwd())

from src.memory.knowledge_memory import knowledge_memory
from src.core.database import db_manager

async def run_diagnostic():
    print("🧪 Iniciando Diagnóstico de RAG...")
    
    queries = [
        "documentacion de ovnistudio",
        "desarrollo",
        "quien es emilio",
        "identidad manual ovni"
    ]
    
    for query in queries:
        print(f"\n🔍 Probando consulta: '{query}'")
        print("-" * 50)
        
        # Llamamos directamente a la función de recuperación
        # Nota: He añadido prints internos en knowledge_memory.py que veremos en la consola
        context = await knowledge_memory.retrieve_knowledge(query, top_k=5)
        
        print(f"\n📄 RESULTADO RECUPERADO:")
        if context == "No relevant semantic knowledge found.":
            print("❌ No se encontró nada.")
        else:
            print(context)
        print("-" * 50)

if __name__ == "__main__":
    asyncio.run(run_diagnostic())

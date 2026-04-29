import asyncio
import os
import sys
import json

# Añadir el directorio raíz al path para poder importar src
sys.path.append(os.getcwd())

from src.core.processor import text_processor

async def test_extraction():
    file_path = "identidad-manual-ovni.txt"
    if not os.path.exists(file_path):
        print(f"❌ No se encuentra el archivo {file_path}")
        return

    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    print(f"🧠 Analizando calidad de extracción para: {file_path}...")
    print("-" * 50)
    
    analysis = await text_processor.analyze_document_full(text)
    
    print("\n💎 ESENCIA DEL DOCUMENTO (Lo que se usa para buscar):")
    print(json.dumps(analysis.get("document_essence"), indent=2, ensure_ascii=False))
    
    print(f"\n🧩 NÚMERO DE CHUNKS ANALIZADOS: {len(analysis.get('chunks', []))}")
    if analysis.get('chunks'):
        print("\nEjemplo de análisis de Chunk 0:")
        print(json.dumps(analysis.get('chunks')[0], indent=2, ensure_ascii=False))

if __name__ == "__main__":
    asyncio.run(test_extraction())

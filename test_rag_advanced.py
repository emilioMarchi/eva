import asyncio
from src.memory.knowledge_memory import knowledge_memory

async def test_advanced_rag():
    print("🚀 Starting Advanced Cognitive RAG Test...\n")
    
    # 1. Documento complejo con múltiples entidades y conceptos
    complex_doc = """
    El Sistema de Control de Energía (SCE) fue desarrollado por la División de Robótica de Neo-Tokyo en 2024. 
    Utiliza un protocolo de comunicación llamado 'Quantum-Link' que permite latencias inferiores a 1ms. 
    El ingeniero jefe, Kenji Sato, implementó un sistema de redundancia basado en nodos distribuidos.
    
    Por otro lado, la interfaz de usuario de Eva utiliza un motor de renderizado llamado 'Lumina-UI', 
    que optimiza la visualización de grafos en tiempo real usando WebGL 2.0. 
    Lumina-UI fue diseñado para reducir la carga de CPU en un 40% comparado con versiones anteriores.
    
    Finalmente, la seguridad del sistema se gestiona mediante el módulo 'Sentry-Guard', 
    que emplea cifrado post-cuántico y autenticación biométrica multifactor.
    """
    
    print("📥 Step 1: Ingesting complex document with semantic enrichment...")
    try:
        doc_ids = await knowledge_memory.ingest_document(
            text=complex_doc, 
            metadata={"source": "advanced_test", "version": "1.0"}
        )
        print(f"✅ Successfully ingested. IDs: {doc_ids}")
    except Exception as e:
        print(f"❌ Ingestion failed: {str(e)}")
        return

    # 2. Definir consultas específicas para probar la precisión
    test_queries = [
        {
            "query": "¿Cuál es la latencia del protocolo Quantum-Link y quién lo implementó?",
            "expected": ["Quantum-Link", "1ms", "Kenji Sato"]
        },
        {
            "query": "¿En qué consiste la optimización de Lumina-UI y qué tecnología usa?",
            "expected": ["Lumina-UI", "CPU", "40%", "WebGL 2.0"]
        },
        {
            "query": "¿Cómo funciona la seguridad de Sentry-Guard?",
            "expected": ["Sentry-Guard", "cifrado post-cuántico", "biométrica"]
        }
    ]

    print("\n🔍 Step 2: Testing precision retrieval...")
    for i, test in enumerate(test_queries):
        print(f"\n--- Test {i+1} ---")
        print(f"Query: {test['query']}")
        
        try:
            context = await knowledge_memory.retrieve_knowledge(test['query'])
            print(f"Retrieved Context:\n{context}")
            
            # Verificar si las palabras clave esperadas están en el contexto
            found = [word for word in test['expected'] if word.lower() in context.lower()]
            print(f"Matches found: {len(found)}/{len(test['expected'])} {found}")
            
            if len(found) == len(test['expected']):
                print("✨ RESULT: PERFECT MATCH")
            elif len(found) > 0:
                print("⚠️ RESULT: PARTIAL MATCH")
            else:
                print("❌ RESULT: NO MATCH")
                
        except Exception as e:
            print(f"❌ Retrieval failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test_advanced_rag())
import asyncio
import os
from src.memory.cognitive_graph import cognitive_graph
from src.core.database import db_manager

async def seed_memory():
    print("✨ Sembrando el Génesis de la Memoria de Eva (v2 - Memoria Real Emilio)...")
    
    # UID REAL sincronizado con Firestore
    user_id = "emilio"
    session_id = "genesis_session_real_001"
    user_name = "Emilio"
    
    # 0. Limpieza Profunda Inicial para el usuario real
    print(f"🧹 Limpiando datos previos en Neo4j para el usuario: {user_id}...")
    async_driver = await db_manager.get_neo4j_driver()
    async with async_driver.session() as session:
        await session.run("MATCH (n {user_id: $user_id}) DETACH DELETE n", user_id=user_id)
        await session.run("MATCH (s:Sesion {user_id: $user_id}) DETACH DELETE s", user_id=user_id)

    facts = [
        "Emilio es desarrollador y el dueño de Ovni Studio, un estudio de desarrollo de software.",
        "Eva es una agente cognitiva creada por Emilio. Eva es un proyecto fundamental dentro de Ovni Studio.",
        "Dana es la novia de Emilio. Dana y Emilio se gustan mucho.",
        "Dana es morocha y es una mujer muy linda."
    ]
    
    try:
        # 1. Carga de hechos
        for fact in facts:
            print(f"🧠 Aprendiendo: {fact}")
            await cognitive_graph.record_event(fact, user_id, session_id, user_name)
        
        print("\n✅ Génesis completado con éxito.")
        
        # 2. Verificación de la red cognitiva
        print("\n🔍 Verificando red de Emilio:")
        print(await cognitive_graph.query_memory("Emilio", user_id))
        
        print("\n🔍 Verificando red de Eva:")
        print(await cognitive_graph.query_memory("Eva", user_id))
        
        print("\n🔍 Verificando red de Dana:")
        print(await cognitive_graph.query_memory("Dana", user_id))

    except Exception as e:
        print(f"❌ Error durante la siembra: {str(e)}")
    finally:
        await db_manager.close_connections()

if __name__ == "__main__":
    asyncio.run(seed_memory())

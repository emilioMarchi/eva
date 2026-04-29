import asyncio
import os
from src.memory.cognitive_graph import cognitive_graph
from src.core.database import db_manager

async def test_dynamic_memory():
    print("🚀 Iniciando Test de Dinámica Cognitiva v2...")
    
    user_id = "emilio_test_id"
    session_id = "test_session_002"
    
    # 0. Limpieza inicial para empezar de cero
    print("🧹 Limpiando base de pruebas...")
    async_driver = await db_manager.get_neo4j_driver()
    async with async_driver.session() as session:
        await session.run("MATCH (n {user_id: $user_id}) DETACH DELETE n", user_id=user_id)

    try:
        # PASO 1: Creación Inicial (Peso base)
        print("\n--- PASO 1: Creación Inicial ---")
        await cognitive_graph.record_event("Jancho vive en Buenos Aires.", user_id, session_id)
        res1 = await cognitive_graph.query_memory("Jancho", user_id)
        print(res1)

        # PASO 2: Refuerzo (El peso debería subir)
        print("\n--- PASO 2: Refuerzo de Información ---")
        await asyncio.sleep(1) # Para diferenciar timestamps
        await cognitive_graph.record_event("Me encanta que Jancho viva en Buenos Aires.", user_id, session_id)
        res2 = await cognitive_graph.query_memory("Jancho", user_id)
        print(res2)

        # PASO 3: Nueva Información (Diferente Categoría)
        print("\n--- PASO 3: Nueva Información (Acción) ---")
        await cognitive_graph.record_event("Jancho fundó la productora Carromato.", user_id, session_id)
        res3 = await cognitive_graph.query_memory("Carromato", user_id)
        print(res3)

        # PASO 4: Actualización / Cambio de Realidad
        print("\n--- PASO 4: Cambio de Situación (Mudanza) ---")
        # Aquí el LLM debería detectar un nuevo VINCULO_ESPACIAL hacia un nuevo lugar
        await cognitive_graph.record_event("Jancho se mudó, ahora vive en Madrid.", user_id, session_id)
        res4 = await cognitive_graph.query_memory("Jancho", user_id)
        print(res4)

    except Exception as e:
        print(f"❌ Error en el test dinámico: {str(e)}")
    finally:
        await db_manager.close_connections()

if __name__ == "__main__":
    asyncio.run(test_dynamic_memory())

import asyncio
from src.memory.cognitive_graph import cognitive_graph
from src.core.database import db_manager

async def fix_and_reload():
    """
    Limpia los datos anteriores y recarga con el nuevo prompt mejorado.
    """
    print("=" * 80)
    print("🔧 FIX: Limpiando y Recargando Memoria con Prompt Mejorado")
    print("=" * 80)
    
    user_id = "emilio"
    user_name = "Emilio"
    session_id = "test_session_fix"
    
    # 1. Limpieza total
    print("\n🗑️  Paso 1: Limpiando memoria existente...")
    try:
        async_driver = await db_manager.get_neo4j_driver()
        async with async_driver.session() as session:
            await session.run(
                "MATCH (n {user_id: $user_id}) DETACH DELETE n",
                user_id=user_id
            )
        print("✅ Memoria limpia exitosamente.")
    except Exception as e:
        print(f"⚠️  Error al limpiar: {str(e)}")
    
    # 2. Datos mejorados
    test_events = [
        "Emilio es dueño de Ovni Studio.",
        "Emilio es de Santa Fe, Argentina.",
        "Emilio tiene 28 años.",
        "Emilio es desarrollador y diseñador de software y gráfico.",
        "Emilio es baterista, empezó con la percusión a los 8 años.",
        "Emilio le gusta dibujar.",
        "Emilio es el creador de Eva, una agente cognitiva.",
        "Dana es la novia de Emilio.",
        "Dana es morocha y muy linda.",
        "Emilio quiere mucho a Dana.",
        "Ovni Studio es un estudio de desarrollo tecnológico.",
        "Eva es un proyecto fundamental dentro de Ovni Studio.",
        "Las bandas favoritas de Emilio son Snarky Puppy, Eruca Sativa, Carajo, entre otras.",
    ]
    
    # 3. Carga
    print(f"\n📥 Paso 2: Cargando {len(test_events)} eventos...")
    for i, event in enumerate(test_events, 1):
        try:
            result = await cognitive_graph.record_event(
                text=event,
                user_id=user_id,
                session_id=session_id,
                user_name=user_name
            )
            print(f"  [{i}/{len(test_events)}] ✅ {event[:50]}...")
        except Exception as e:
            print(f"  [{i}/{len(test_events)}] ❌ Error: {str(e)}")
    
    # 4. Verificación
    print("\n🔍 Paso 3: Verificando datos cargados...")
    try:
        print("\n📌 Emilio:")
        print(await cognitive_graph.query_memory("Emilio", user_id))
        
        print("\n📌 Dana:")
        print(await cognitive_graph.query_memory("Dana", user_id))
        
        print("\n📌 Ovni Studio:")
        print(await cognitive_graph.query_memory("Ovni Studio", user_id))
        
        print("\n📌 Emilio y Dana:")
        print(await cognitive_graph.query_memory("Emilio Dana", user_id))
        
    except Exception as e:
        print(f"❌ Error: {str(e)}")
    
    print("\n" + "=" * 80)
    print("✅ Fix completado")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(fix_and_reload())

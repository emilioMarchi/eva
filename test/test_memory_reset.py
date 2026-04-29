import asyncio
from src.memory.cognitive_graph import cognitive_graph
from src.core.database import db_manager

async def test_reset_and_load_memory():
    """
    Limpia la memoria relacional y carga datos de prueba sobre Emilio, Dana y Ovni Studio.
    """
    print("=" * 80)
    print("🧹 TESTING: Reset y Carga de Memoria Relacional")
    print("=" * 80)
    
    # Usar el UID real del admin (emilio) para que coincida con la autenticación
    user_id = "emilio"
    user_name = "Emilio"
    session_id = "test_session_reset"
    
    # 1. Limpieza de memoria existente (opcional, si querés empezar desde cero)
    print("\n🗑️  Paso 1: Limpiando memoria existente...")
    try:
        async_driver = await db_manager.get_neo4j_driver()
        async with async_driver.session() as session:
            # Eliminar nodos y relaciones del usuario de prueba
            await session.run(
                "MATCH (n {user_id: $user_id}) DETACH DELETE n",
                user_id=user_id
            )
        print("✅ Memoria limpia exitosamente.")
    except Exception as e:
        print(f"⚠️  Error al limpiar: {str(e)}")
    
    # 2. Datos de prueba a cargar (datos reales del usuario)
    test_events = [
        # Sobre Emilio
        "Emilio es dueño de Ovni Studio.",
        "Emilio es de Santa Fe, Argentina.",
        "Emilio tiene 28 años.",
        "Emilio es desarrollador y diseñador de software y gráfico.",
        "Emilio es baterista, empezó con la percusión a los 8 años.",
        "Emilio le gusta dibujar.",
        "Emilio es el creador de Eva, una agente cognitiva.",
        
        # Sobre Dana
        "Dana es la novia de Emilio.",
        "Dana es morocha y muy linda.",
        "Emilio quiere mucho a Dana.",
        
        # Sobre Ovni Studio
        "Ovni Studio es un estudio de desarrollo tecnológico.",
        "Eva es un proyecto fundamental dentro de Ovni Studio.",
        
        # Bandas favoritas
        "Las bandas favoritas de Emilio son Snarky Puppy, Eruca Sativa, Carajo, entre otras.",
    ]
    
    # 3. Carga de datos en el grafo
    print(f"\n📥 Paso 2: Cargando {len(test_events)} eventos en el grafo cognitivo...")
    for i, event in enumerate(test_events, 1):
        try:
            result = await cognitive_graph.record_event(
                text=event,
                user_id=user_id,
                session_id=session_id,
                user_name=user_name
            )
            print(f"  [{i}/{len(test_events)}] ✅ {event[:60]}...")
        except Exception as e:
            print(f"  [{i}/{len(test_events)}] ❌ Error: {str(e)}")
    
    # 4. Verificación de datos cargados
    print("\n🔍 Paso 3: Verificando datos cargados...")
    try:
        # Consultar sobre Emilio
        print("\n📌 Consultando sobre 'Emilio':")
        emilio_context = await cognitive_graph.query_memory("Emilio", user_id)
        print(emilio_context)
        
        # Consultar sobre Dana
        print("\n📌 Consultando sobre 'Dana':")
        dana_context = await cognitive_graph.query_memory("Dana", user_id)
        print(dana_context)
        
        # Consultar sobre Ovni Studio
        print("\n📌 Consultando sobre 'Ovni Studio':")
        ovni_context = await cognitive_graph.query_memory("Ovni Studio", user_id)
        print(ovni_context)
        
        # Consultar sobre la relación
        print("\n📌 Consultando sobre 'Emilio y Dana':")
        relation_context = await cognitive_graph.query_memory("Emilio Dana", user_id)
        print(relation_context)
        
    except Exception as e:
        print(f"❌ Error al verificar: {str(e)}")
    
    print("\n" + "=" * 80)
    print("✅ Test completado. Revisá los outputs para verificar la integridad de los datos.")
    print("=" * 80)

if __name__ == "__main__":
    asyncio.run(test_reset_and_load_memory())

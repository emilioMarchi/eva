import asyncio
from src.memory.cognitive_graph import cognitive_graph
from src.core.database import db_manager

async def debug_dana_data():
    print("🔍 [DEBUG] Iniciando inspección profunda de datos de Dana...")
    
    user_id = "emilio_alpha"
    
    try:
        # 1. Consulta Estándar (Lo que ve el LLM)
        print("\n--- 1. Vista del LLM (YAML) ---")
        yaml_context = await cognitive_graph.query_memory("Dana", user_id)
        print(yaml_context)
        
        # 2. Inspección Técnica de Propiedades (Lo que hay en la DB)
        print("\n--- 2. Inspección Técnica de Propiedades ---")
        async_driver = await db_manager.get_neo4j_driver()
        async with async_driver.session() as session:
            # Buscamos el nodo Dana y sus atributos internos
            query = """
            MATCH (n {user_id: $user_id})
            WHERE toLower(n.id) CONTAINS 'dana'
            RETURN n.id as id, labels(n) as labels, properties(n) as props
            """
            result = await session.run(query, user_id=user_id)
            records = await result.data()
            
            if not records:
                print("❌ No se encontró el nodo de Dana.")
            else:
                for rec in records:
                    print(f"ID: {rec['id']}")
                    print(f"Etiquetas: {rec['labels']}")
                    print(f"Propiedades Internas: {rec['props']}")

            # 3. Verificación de Vínculos Sociales con Emilio
            print("\n--- 3. Verificación de Vínculos Dana <-> Emilio ---")
            query_rels = """
            MATCH (d {id: 'Dana', user_id: $user_id})-[r]-(e {id: 'Emilio', user_id: $user_id})
            RETURN type(r) as rel_type, r.details as details, r.peso as peso, r.status as status
            """
            result_rels = await session.run(query_rels, user_id=user_id)
            rels = await result_rels.data()
            for rel in rels:
                print(f"Relación: {rel['rel_type']} | Detalle: {rel['details']} | Peso: {rel['peso']} | Estado: {rel['status']}")

    except Exception as e:
        print(f"❌ Error durante el debug: {str(e)}")
    finally:
        await db_manager.close_connections()

if __name__ == "__main__":
    # Para ejecutarlo manualmente: python debug_dana_memory.py
    asyncio.run(debug_dana_data())
    # print("Script listo. Para ejecutar, descomenta la línea 'asyncio.run' al final del archivo.")

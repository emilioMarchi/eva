import asyncio
from src.core.database import db_manager

async def purge_corrupted_memory():
    print("Starting Cognitive Memory Purge...")
    user_id = "emilio"
    
    try:
        async_driver = await db_manager.get_neo4j_driver()
        async with async_driver.session() as session:
            # 1. Clean relationship evidences
            print("Cleaning relationship evidences...")
            # We find relationships where any evidence contains 'User:' or 'Eva:'
            # Since Cypher doesn't have a simple 'remove element from list' for all versions,
            # we filter the list in Python and set it back.
            
            rel_result = await session.run(
                "MATCH ()-[r]->() WHERE r.user_id = $user_id AND any(ev IN r.evidencias WHERE ev CONTAINS 'User:' OR ev CONTAINS 'Eva:') RETURN id(r) as rel_id, r.evidencias as evs",
                user_id=user_id
            )
            
            count_rels = 0
            async for record in rel_result:
                rel_id = record["rel_id"]
                evs = record["evs"]
                cleaned_evs = [ev for ev in evs if "User:" not in ev and "Eva:" not in ev]
                
                await session.run(
                    "MATCH ()-[r]->() WHERE id(r) = $rel_id SET r.evidencias = $new_evs",
                    rel_id=rel_id, new_evs=cleaned_evs
                )
                count_rels += 1
            print(f"Cleaned {count_rels} relationships.")

            # 2. Clean node mentions
            print("Cleaning node mentions...")
            node_result = await session.run(
                "MATCH (n {user_id: $user_id}) WHERE any(m IN n.menciones WHERE m CONTAINS 'User:' OR m CONTAINS 'Eva:') RETURN id(n) as node_id, n.menciones as mentions",
                user_id=user_id
            )
            
            count_nodes = 0
            async for record in node_result:
                node_id = record["node_id"]
                mentions = record["mentions"]
                cleaned_mentions = [m for m in mentions if "User:" not in m and "Eva:" not in m]
                
                await session.run(
                    "MATCH (n) WHERE id(n) = $node_id SET n.menciones = $new_mentions",
                    node_id=node_id, new_mentions=cleaned_mentions
                )
                count_nodes += 1
            print(f"Cleaned {count_nodes} nodes.")

            # 3. Delete empty/useless nodes
            # Nodes that have no mentions and no profile, or only had chat fragments
            print("Removing empty nodes...")
            await session.run(
                "MATCH (n {user_id: $user_id}) WHERE (n.perfil_descriptivo IS NULL OR n.perfil_descriptivo = '') AND (n.menciones IS NULL OR size(n.menciones) = 0) DETACH DELETE n",
                user_id=user_id
            )
            print("Purge complete.")

    except Exception as e:
        print(f"❌ Purge failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(purge_corrupted_memory())
import asyncio
from src.agents.tools.file_tools import file_tools

async def test_storage_agent_action():
    # El archivo que usaremos para la prueba
    test_file = "identidad-manual-ovni.txt"
    # La "carpeta" de destino que queremos que Eva cree (como prefijo)
    target_folder = "ovnistudio/manuales/agente"
    
    print(f"🚀 Iniciando Test de Agente de Gestión de Archivos...")
    print(f"📄 Archivo local: {test_file}")
    print(f"📂 Carpeta destino: {target_folder}\n")

    # 1. Simular la acción de la agente: Subir el documento
    print("🤖 [Simulación Agente] Ejecutando: upload_document...")
    upload_result = await file_tools.upload_document(
        local_path=test_file, 
        destination_folder=target_folder
    )

    if upload_result["success"]:
        print(f"✅ ¡ÉXITO! El archivo fue subido.")
        print(f"🔗 URL Pública: {upload_result['url']}")
        print(f"📍 Ruta en Storage: {upload_result['remote_path']}")
        
        # 2. Verificar la existencia listando los archivos en esa carpeta
        print(f"\n🔍 [Simulación Agente] Verificando contenido en '{target_folder}'...")
        list_result = await file_tools.list_files_in_folder(target_folder)
        
        if list_result["success"]:
            print(f"📂 Archivos encontrados en '{target_folder}':")
            for f in list_result["files"]:
                print(f"   - {f['name']} ({f['size']} bytes)")
            
            # Validar que el archivo que subimos esté en la lista (usando coincidencia parcial del nombre)
            target_filename = "identidad-manual-ovni.txt"
            found = any(target_filename in f['name'] for f in list_result["files"])
            if found:
                print(f"\n✨ TEST PASADO: El archivo '{target_filename}' está correctamente almacenado y visible.")
            else:
                print(f"\n❌ TEST FALLIDO: El archivo '{target_filename}' no aparece en la lista de la carpeta.")
        else:
            print(f"❌ Error al listar archivos: {list_result['error']}")
    else:
        print(f"❌ Error en la subida: {upload_result['error']}")

if __name__ == "__main__":
    asyncio.run(test_storage_agent_action())
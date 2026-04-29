import asyncio
from src.agents.tools.file_tools import file_tools

async def test_list_files():
    print("🧪 Testing list_files_in_folder...")
    try:
        # Probamos con una carpeta que sabemos que debería existir o la raíz
        folder_path = "ovnistudio" 
        print(f"Listing files in: {folder_path}")
        result = await file_tools.list_files_in_folder(folder_path=folder_path)
        print(f"✅ Result: {result}")
    except Exception as e:
        print(f"❌ Error: {str(e)}")

if __name__ == "__main__":
    asyncio.run(test_list_files())
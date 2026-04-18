import asyncio
import sys

async def validate_environment():
    print(f"🧪 Validating Environment for Python {sys.version.split()[0]}...")
    
    tests = [
        ("bcrypt", "import bcrypt"),
        ("google-genai", "from google import genai"),
        ("eva_graph", "from src.agents.graph import eva_graph"),
        ("pydantic", "import pydantic"),
    ]
    
    all_passed = True
    for lib_name, import_stmt in tests:
        try:
            exec(import_stmt, globals())
            print(f"✅ {lib_name}: IMPORT SUCCESSFUL")
        except Exception as e:
            print(f"❌ {lib_name}: IMPORT FAILED -> {str(e)}")
            all_passed = False
            
    if all_passed:
        print("\n🚀 ENVIRONMENT STABLE: All critical components loaded correctly.")
    else:
        print("\n🚨 ENVIRONMENT UNSTABLE: Some components failed to load.")

if __name__ == "__main__":
    asyncio.run(validate_environment())
import asyncio
import os
from src.core.database import db_manager
from src.core.auth import auth_manager

async def init_database():
    print("🚀 Initializing Eva's Security and Personality Base...")
    
    try:
        db = await db_manager.get_firestore_db()
        
        # 1. Create System Personality Configuration
        # This is the global personality that Eva loads into her CognitiveContext
        personality_data = {
            "traits": {
                "technicality": 0.8,
                "proactivity": 0.6,
                "empathy": 0.4,
                "conciseness": 0.9
            },
            "last_updated_by": "ADMIN"
        }
        db.collection("system_config").document("personality").set(personality_data)
        print("✅ Personality Matrix configured in /system_config/personality")

        # 2. Create the Primary Admin User (Emilio)
        admin_username = "Emilio"
        admin_password = "admin_password_change_me" # This can be changed later
        admin_hashed_pw = auth_manager.hash_password(admin_password)
        
        admin_data = {
            "username": admin_username,
            "password_hash": admin_hashed_pw,
            "role": "ADMIN",
            "permissions": ["can_read", "can_write", "can_manage_system"],
            "profile": {
                "name": "Emilio",
                "preferences": {
                    "language": "Spanish",
                    "technicality": 0.9,
                    "detail_level": "maximum"
                }
            },
            "context": "System Administrator and Creator of Eva."
        }
        db.collection("users").document(admin_username).set(admin_data)
        print(f"✅ Admin user '{admin_username}' created.")

        # 3. Create a Test Guest User
        username = "invitado"
        password = "password123"
        hashed_pw = auth_manager.hash_password(password)
        
        user_data = {
            "username": username,
            "password_hash": hashed_pw,
            "role": "USER",
            "permissions": ["can_read"],
            "profile": {
                "name": "Invitado",
                "preferences": {
                    "language": "Spanish",
                    "detail_level": "standard"
                }
            },
            "context": "Guest user for testing auth flow."
        }
        
        # Use username as document ID for easier lookup
        db.collection("users").document(username).set(user_data)
        print(f"✅ Guest user '{username}' created with password: {password}")
        
        print("\n" + "="*50)
        print("🔐 SECURITY SETUP COMPLETE")
        print("IMPORTANT: Set EVA_ADMIN_SECRET in your .env file to enable Admin access.")
        print("="*50)

    except Exception as e:
        print(f"❌ Initialization failed: {str(e)}")

if __name__ == "__main__":
    asyncio.run(init_database())
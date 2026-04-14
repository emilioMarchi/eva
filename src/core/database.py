import os
from typing import Optional, Any
from neo4j import AsyncGraphDatabase, AsyncDriver
import firebase_admin
from firebase_admin import credentials, firestore
from pinecone import Pinecone
from dotenv import load_dotenv

load_dotenv()

class DatabaseManager:
    """
    Singleton Manager for handling all database connections.
    Ensures that only one instance of each driver exists throughout the application lifecycle.
    """
    _instance: Optional['DatabaseManager'] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(DatabaseManager, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        
        # Neo4j Configuration
        self.neo4j_uri = os.getenv("NEO4J_URI")
        self.neo4j_user = os.getenv("NEO4J_USERNAME")
        self.neo4j_password = os.getenv("NEO4J_PASSWORD")
        self._neo4j_driver: Optional[AsyncDriver] = None
        
        # Pinecone Configuration
        self.pinecone_api_key = os.getenv("PINECONE_API_KEY")
        self._pinecone_client: Optional[Any] = None
        
        # Firebase Configuration
        self.firebase_key_path = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH")
        self._firestore_db: Optional[Any] = None
        
        self._initialized = True

    async def get_neo4j_driver(self) -> AsyncDriver:
        """Returns the Neo4j async driver, initializing it if necessary."""
        if self._neo4j_driver is None:
            if not all([self.neo4j_uri, self.neo4j_user, self.neo4j_password]):
                raise EnvironmentError("Missing Neo4j configuration in .env file")
            
            self._neo4j_driver = AsyncGraphDatabase.driver(
                self.neo4j_uri, 
                auth=(self.neo4j_user, self.neo4j_password)
            )
            print("✅ Async Neo4j Driver initialized successfully.")
        return self._neo4j_driver

    async def get_pinecone_client(self) -> Any:
        """Returns the Pinecone client, initializing it if necessary."""
        if self._pinecone_client is None:
            if not self.pinecone_api_key:
                raise EnvironmentError("Missing PINECONE_API_KEY in .env file")
            
            self._pinecone_client = Pinecone(api_key=self.pinecone_api_key)
            print("✅ Pinecone Client initialized successfully.")
        return self._pinecone_client

    async def get_firestore_db(self) -> Any:
        """Returns the Firestore database instance, initializing it if necessary."""
        if self._firestore_db is None:
            if not self.firebase_key_path:
                raise EnvironmentError("Missing FIREBASE_SERVICE_ACCOUNT_PATH in .env file")
            
            try:
                # Use a safer way to check if the app is already initialized
                try:
                    firebase_admin.get_app()
                except ValueError:
                    cred = credentials.Certificate(self.firebase_key_path)
                    firebase_admin.initialize_app(cred)
                
                self._firestore_db = firestore.client()
                print("✅ Firestore DB initialized successfully.")
            except Exception as e:
                print(f"❌ Firebase initialization failed: {str(e)}")
                raise e
        return self._firestore_db

    async def close_connections(self):
        """Gracefully closes all active database connections."""
        if self._neo4j_driver:
            await self._neo4j_driver.close()
            print("🔌 Neo4j connection closed.")
        # Pinecone and Firestore use stateless/managed connections

# Global instance for easy access
db_manager = DatabaseManager()
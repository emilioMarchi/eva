import os
import jwt
import datetime
from typing import Dict, Any, Optional
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from src.core.database import db_manager

# Password hashing configuration
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class UserContext(BaseModel):
    """
    Represents the authenticated user's identity and profile.
    """
    uid: str
    name: str
    role: str = "USER"
    permissions: list[str] = Field(default_factory=list)
    preferences: Dict[str, Any] = Field(default_factory=dict)
    context: str = ""

class AuthManager:
    """
    Handles authentication, password hashing, and JWT token management.
    """
    def __init__(self):
        self.secret_key = os.getenv("JWT_SECRET", "eva_super_secret_key_change_me")
        self.algorithm = "HS256"
        self.token_expiry_hours = 24

    def hash_password(self, password: str) -> str:
        """Creates a secure bcrypt hash of a password."""
        return pwd_context.hash(password)

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Verifies a plain password against a stored hash."""
        return pwd_context.verify(plain_password, hashed_password)

    def create_access_token(self, user_context: UserContext) -> str:
        """Generates a signed JWT token for the user."""
        expire = datetime.datetime.utcnow() + datetime.timedelta(hours=self.token_expiry_hours)
        to_encode = {
            "exp": expire,
            "sub": user_context.uid,
            "role": user_context.role
        }
        return jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)

    async def decode_token(self, token: str) -> Optional[UserContext]:
        """Decodes a JWT token and retrieves the user profile from Firestore."""
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            uid = payload.get("sub")
            if not uid:
                return None
            
            # Retrieve full profile from Firestore
            user_data = await self.get_user_profile(uid)
            if not user_data:
                return None
                
            return UserContext(**user_data)
        except (jwt.ExpiredSignatureError, jwt.InvalidTokenError, Exception):
            return None

    async def get_user_profile(self, uid: str) -> Optional[Dict[str, Any]]:
        """Fetches user data from the 'users' collection in Firestore."""
        try:
            db = await db_manager.get_firestore_db()
            doc = db.collection("users").document(uid).get()
            if doc.exists:
                return doc.to_dict()
        except Exception as e:
            print(f"❌ Error fetching user profile: {str(e)}")
        return None

    async def authenticate_user(self, email: str, password: str) -> Optional[UserContext]:
        """
        Validates user credentials and returns the UserContext if successful.
        """
        try:
            db = await db_manager.get_firestore_db()
            # Find user by email
            users_ref = db.collection("users")
            query = users_ref.where("email", "==", email).limit(1).stream()
            
            user_doc = None
            async for doc in query:
                user_doc = doc.to_dict()
                uid = doc.id
                break
            
            if not user_doc:
                return None
            
            # Verify password
            if not self.verify_password(password, user_doc.get("password_hash", "")):
                return None
            
            # Construct UserContext
            return UserContext(
                uid=uid,
                name=user_doc.get("name", "Unknown"),
                role=user_doc.get("role", "USER"),
                permissions=user_doc.get("permissions", []),
                preferences=user_doc.get("preferences", {}),
                context=user_doc.get("context", "")
            )
        except Exception as e:
            print(f"❌ Authentication error: {str(e)}")
            return None

# Global instance
auth_manager = AuthManager()
</write_to_file>
<task_progress>
- [ ] Tarea 1: Matriz de Personalidad Dinámica
    - [x] Definir estructura de `PersonalityMatrix` en `CognitiveContext`
    - [ ] Implementar carga desde Firestore (`system_config`)
    - [ ] Integrar rasgos en el `SYSTEM_MATRIX` del LLM
- [ ] Tarea 2: Guardián de Herramientas (Permission Middleware)
- [ ] Tarea 3: Aislamiento de Memoria Relacional (Neo4j/Pinecone)
- [ ] Tarea 4: Perfil de Usuario y Handshake JWT
    - [x] Instalar dependencias de seguridad
    - [x] Crear `src/core/auth.py` (Corregido)
    - [ ] Modificar `src/server.py` para requerir JWT
</task_progress>
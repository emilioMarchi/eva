import os
import jwt
import datetime
import bcrypt
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from src.core.database import db_manager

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
        """Creates a secure bcrypt hash of a password using the bcrypt library directly."""
        salt = bcrypt.gensalt()
        hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
        return hashed.decode('utf-8')

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Verifies a plain password against a stored hash using the bcrypt library."""
        try:
            return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))
        except Exception:
            return False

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

    async def authenticate_session(self, input_text: str, password: Optional[str] = None) -> Optional[UserContext]:
        """
        Hybrid Authentication Logic:
        1. Check if input_text is the EVA_ADMIN_SECRET (Admin Magic Word).
        2. If not, treat input_text as a username/email and verify with password.
        """
        # 1. Check for Admin Magic Word (Master Key)
        admin_secret = os.getenv("EVA_ADMIN_SECRET")
        if admin_secret and input_text == admin_secret:
            print("🔑 Admin Master Key recognized. Fetching admin profile...")
            # Instead of hardcoded context, fetch the actual admin profile from Firestore
            admin_profile = await self.get_user_profile("emilio")
            if admin_profile:
                return UserContext(**admin_profile)
            
            # Fallback if Firestore doc is missing
            return UserContext(
                uid="admin_root",
                name="Emilio",
                role="ADMIN",
                permissions=["can_read", "can_write", "can_manage_system"],
                preferences={"technicality": 0.9, "detail_level": "maximum"},
                context="System Administrator / Creator"
            )

        # 2. Standard User Authentication
        if not password:
            return None # Password required for non-admin login

        try:
            db = await db_manager.get_firestore_db()
            # We search for the user by username (doc ID) or email
            user_doc_ref = db.collection("users").document(input_text)
            doc = user_doc_ref.get()
            
            if not doc.exists:
                # Try searching by email if username lookup failed
                users_ref = db.collection("users")
                query = users_ref.where("email", "==", input_text).limit(1).stream()
                
                # Fix: .stream() returns a synchronous generator in this version of the SDK
                docs = list(query)
                if docs:
                    doc = docs[0]
                else:
                    doc = None
                
                if not doc or not doc.exists:
                    return None
            
            user_data = doc.to_dict()
            uid = doc.id
            
            # Verify password hash
            if not self.verify_password(password, user_data.get("password_hash", "")):
                return None
            
            return UserContext(
                uid=uid,
                name=user_data.get("name", "Unknown"),
                role=user_data.get("role", "USER"),
                permissions=user_data.get("permissions", []),
                preferences=user_data.get("preferences", {}),
                context=user_data.get("context", "")
            )
        except Exception as e:
            print(f"❌ Authentication error: {str(e)}")
            return None

# Global instance
auth_manager = AuthManager()

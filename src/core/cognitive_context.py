import datetime
from typing import Any, Dict, Optional
from src.core.database import db_manager

class CognitiveContext:
    """
    The 'Heart of Consciousness' for Eva.
    Manages the agent's internal state, configurations, and real-time operational data.
    This module allows the agent to have a structured self-awareness.
    """
    
    def __init__(self):
        # Default initial state
        self.state: Dict[str, Any] = {
            "system": {
                "version": "2.0.0-beta",
                "mode": "active_presence",
                "timezone": "America/Buenos_Aires",
                "last_boot": datetime.datetime.now().isoformat(),
            },
            "personality": {
                "technicality": 0.7,
                "proactivity": 0.5,
                "empathy": 0.5,
                "conciseness": 0.8
            },
            "operational": {
                "current_goal": None,
                "active_step": None,
                "active_files": [],
                "active_entities": [],
                "pending_tasks": [],
            },
            "telemetry": {
                "last_error": None,
                "confidence_level": 1.0,
                "turn_count": 0,
            },
            "metacognition": {
                "internal_notes": [],
                "uncertainties": [],
                "reasoning_strategy": "standard"
            },
            "session_config": {
                "preferred_language": "Spanish",
                "detail_level": "technical"
            }
        }

    def update(self, category: str, key: str, value: Any):
        """Updates a specific value in the cognitive context."""
        if category in self.state:
            self.state[category][key] = value
        else:
            # Create category if it doesn't exist
            self.state[category] = {key: value}

    def get(self, category: str, key: Optional[str] = None) -> Any:
        """Retrieves a value or an entire category from the context."""
        category_data = self.state.get(category, {})
        if key:
            return category_data.get(key)
        return category_data

    def add_note(self, note: str):
        """Adds a metacognitive note to the internal memory."""
        timestamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.state["metacognition"]["internal_notes"].append(f"[{timestamp}] {note}")
        # Keep only last 10 notes to avoid context overflow
        self.state["metacognition"]["internal_notes"] = self.state["metacognition"]["internal_notes"][-10:]

    def to_prompt_summary(self) -> str:
        """
        Converts the current cognitive state into a concise string 
        to be injected into the LLM's system prompt.
        """
        op = self.state["operational"]
        sys = self.state["system"]
        meta = self.state["metacognition"]
        tel = self.state["telemetry"]
        per = self.state.get("personality", {})

        summary = (
            f"--- COGNITIVE STATE ---\n"
            f"System: v{sys['version']} | Mode: {sys['mode']}\n"
            f"Personality: Technicality={per.get('technicality', 0.7):.1f}, Proactivity={per.get('proactivity', 0.5):.1f}, "
            f"Empathy={per.get('empathy', 0.5):.1f}, Conciseness={per.get('conciseness', 0.8):.1f}\n"
            f"Goal: {op['current_goal'] or 'None'}\n"
            f"Active Step: {op['active_step'] or 'None'}\n"
            f"Active Files: {', '.join(op['active_files']) if op['active_files'] else 'None'}\n"
            f"Last Error: {tel['last_error'] or 'None'}\n"
            f"Internal Notes: {'; '.join(meta['internal_notes']) if meta['internal_notes'] else 'None'}\n"
            f"----------------------"
        )
        return summary

    async def load_personality_from_config(self) -> None:
        """
        Loads the personality configuration from the 'system_config' collection in Firestore.
        If not found, keeps the default values.
        """
        try:
            db = await db_manager.get_firestore_db()
            config_doc = db.collection("system_config").document("personality").get()
            if config_doc.exists:
                config = config_doc.to_dict()
                traits = config.get("traits", {})
                self.state["personality"] = {
                    "technicality": traits.get("technicality", 0.7),
                    "proactivity": traits.get("proactivity", 0.5),
                    "empathy": traits.get("empathy", 0.5),
                    "conciseness": traits.get("conciseness", 0.8)
                }
                print(f"✅ Personality loaded from system_config: {self.state['personality']}")
        except Exception as e:
            print(f"⚠️ Using default personality config (load error: {str(e)})")

# Global instance removed to prevent state leakage between users.
# This class should now be instantiated within the AgentState.

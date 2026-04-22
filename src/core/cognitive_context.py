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
            "system_resources": {
                "cpu_load": "Unknown",
                "active_pids": [],
                "memory_status": "Unknown",
                "kernel_status": "STABLE"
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
            "directives": {
                "persona": "default",
                "always_include_time": False,
                "preferred_salutation": "",
                "custom_rules": []
            },
            "session_config": {
                "preferred_language": "Spanish",
                "detail_level": "technical"
            },
            "llm_config": {
                "reasoning_model": "gemini/gemini-2.5-flash",
                "interaction_model": "gemini/gemini-2.5-flash",
                "narrator_model": "gemma/gemma-4-26b-a4b",
                "temperature": 0.2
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

    def _dict_to_yaml(self, data: Any, indent: int = 0) -> str:
        """Helper to convert a dictionary to a telegraphic YAML-like string."""
        lines = []
        spacing = "  " * indent
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, (dict, list)):
                    lines.append(f"{spacing}{k}:")
                    lines.append(self._dict_to_yaml(v, indent + 1))
                else:
                    lines.append(f"{spacing}{k}: {v}")
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, (dict, list)):
                    lines.append(f"{spacing}-")
                    lines.append(self._dict_to_yaml(item, indent + 1))
                else:
                    lines.append(f"{spacing}- {item}")
        else:
            lines.append(f"{spacing}{data}")
        return "\n".join(lines)

    def to_prompt_summary(self) -> str:
        """
        Converts the current cognitive state into a telegraphic YAML summary 
        to be injected into the LLM's system prompt.
        """
        manifest = {
            "system": self.state["system"],
            "personality": self.state["personality"],
            "operational": self.state["operational"],
            "resources": self.state.get("system_resources", {}),
            "telemetry": self.state["telemetry"],
            "metacognition": {"notes": self.state["metacognition"]["internal_notes"]},
            "directives": self.state["directives"],
            "llm": self.state["llm_config"]
        }
        
        yaml_content = self._dict_to_yaml(manifest)
        return f"--- COGNITIVE MANIFEST (YAML) ---\n{yaml_content}\n--------------------------------"

    async def sync_with_db(self) -> None:
        """
        Synchronizes the entire cognitive state with Firestore 'system_config' collection.
        This ensures that changes in DB (models, temperature, personality) reflect in real-time.
        """
        try:
            db = await db_manager.get_firestore_db()
            
            # 1. Sync Personality
            p_doc = db.collection("system_config").document("personality").get()
            if p_doc.exists:
                traits = p_doc.to_dict().get("traits", {})
                self.state["personality"].update({
                    "technicality": traits.get("technicality", 0.7),
                    "proactivity": traits.get("proactivity", 0.5),
                    "empathy": traits.get("empathy", 0.5),
                    "conciseness": traits.get("conciseness", 0.8)
                })

            # 2. Sync LLM Config
            l_doc = db.collection("system_config").document("llm_config").get()
            if l_doc.exists:
                l_cfg = l_doc.to_dict()
                self.state["llm_config"].update(l_cfg)

            # 3. Sync Global Directives
            d_doc = db.collection("system_config").document("directives").get()
            if d_doc.exists:
                d_cfg = d_doc.to_dict()
                self.state["directives"].update(d_cfg)

            print("🔄 [CognitiveContext] Synchronized with Firestore system_config.")
        except Exception as e:
            print(f"⚠️ [CognitiveContext] Sync with DB failed: {str(e)}")

    async def load_personality_from_config(self) -> None:
        """Deprecated: Use sync_with_db instead."""
        await self.sync_with_db()

# Global instance removed to prevent state leakage between users.
# This class should now be instantiated within the AgentState.

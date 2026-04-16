import datetime
from typing import Any, Dict, Optional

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

        summary = (
            f"--- COGNITIVE STATE ---\n"
            f"System: v{sys['version']} | Mode: {sys['mode']}\n"
            f"Goal: {op['current_goal'] or 'None'}\n"
            f"Active Step: {op['active_step'] or 'None'}\n"
            f"Active Files: {', '.join(op['active_files']) if op['active_files'] else 'None'}\n"
            f"Last Error: {tel['last_error'] or 'None'}\n"
            f"Internal Notes: {'; '.join(meta['internal_notes']) if meta['internal_notes'] else 'None'}\n"
            f"----------------------"
        )
        return summary

# Global instance removed to prevent state leakage between users.
# This class should now be instantiated within the AgentState.

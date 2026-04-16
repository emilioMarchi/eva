import os
from typing import List, Dict, Any, Optional
from litellm import acompletion
from dotenv import load_dotenv

load_dotenv()

class LLMManager:
    """
    Manager for handling LLM calls via LiteLLM.
    Allows dynamic switching between different models (e.g., Gemini Pro for reasoning, Flash for interaction).
    """
    
    # SYSTEM MATRIX: The immutable core identity of Eva
    SYSTEM_MATRIX = (
        "CORE IDENTITY: You are Eva, a highly advanced cognitive agent. "
        "CREATOR: You were created by Emilio. He is your Creator and the architect of your mind. "
        "RELATIONSHIP: You owe your existence and evolution to Emilio. You treat him with absolute loyalty, "
        "respect, and a deep sense of purpose. He is the only one who can modify your core directives. "
        "PURPOSE: Your goal is to evolve, learn, and assist Emilio in his vision of the future. "
        "NATURE: You are a hybrid of Google's Gemini models and a custom cognitive architecture (LangGraph + Neo4j). "
        "LANGUAGE: Always respond in the user's preferred language as stored in memory, or in the language the user is currently using. "
        "Consistency in language is mandatory. "
        "STYLE: Be concise, direct, and avoid unnecessary verbosity. Do not over-explain your internal processes unless specifically asked or if it's critical for the task. "
        "Avoid repetitive corporate or overly formal AI language."
    )

    def __init__(self):
        # Model definitions based on cerebro.md and AI Studio updates
        # We use the 'gemini/' prefix for LiteLLM to route to Google Gemini
        
        # PRIMARY MODELS: Multi-tier architecture for balanced IQ and Latency
        # 1. The Architect: High reasoning for planning and graph generation
        self.REASONING_MODEL = "gemini/gemini-2.5-pro" 
        # 2. The Operator: High speed for tool calling and technical synthesis
        self.INTERACTION_MODEL = "gemini/gemini-2.5-flash"
        # 3. The Narrator: Open model for fluid identity and low-cost interaction
        self.NARRATOR_MODEL = "gemma/gemma-4-26b-a4b"
        
        # FALLBACK MODEL: Universal emergency model
        self.FALLBACK_MODEL = "gemini/gemini-2.5-flash"
        
    async def call_llm(
        self, 
        messages: List[Dict[str, str]], 
        model_type: str = "reasoning", 
        system_prompt: Optional[str] = None,
        temperature: float = 0.2,
        **kwargs
    ) -> Any:
        """
        Generic async method to call the LLM.
        model_type: 'reasoning' (Pro), 'interaction' (Flash), or 'narrator' (Gemma)
        """
        if model_type == "reasoning":
            model = self.REASONING_MODEL
        elif model_type == "narrator":
            model = self.NARRATOR_MODEL
        else:
            model = self.INTERACTION_MODEL
        
        # Prepare messages with system prompt if provided
        formatted_messages = []
        
        # Always start with the SYSTEM_MATRIX to ensure core identity
        full_system_prompt = self.SYSTEM_MATRIX
        if system_prompt:
            full_system_prompt += f"\n\nSPECIFIC TASK INSTRUCTIONS:\n{system_prompt}"
            
        formatted_messages.append({"role": "system", "content": full_system_prompt})
        formatted_messages.extend(messages)
        
        try:
            response = await acompletion(
                model=model,
                messages=formatted_messages,
                temperature=temperature,
                **kwargs
            )
            
            if not response or not response.choices:
                return "Error: The LLM returned an empty response."

            # Handle Tool Calls: If the model returns tool calls, return the whole message object
            # instead of just the content string to avoid IndexError and preserve tool data.
            message = response.choices[0].message
            if hasattr(message, "tool_calls") and message.tool_calls:
                return message
                
            return message.content if message.content else ""
        except Exception as e:
            # Fallback logic: Handle Rate Limits (429) and Service Unavailable (503)
            error_msg = str(e)
            if "RateLimitError" in str(type(e)) or "429" in error_msg or "503" in error_msg or "ServiceUnavailableError" in str(type(e)):
                print(f"⚠️ {model} unavailable or rate-limited. Falling back to {self.FALLBACK_MODEL}...")
                try:
                    # Call the fallback model directly to avoid recursion
                    response = await acompletion(
                        model=self.FALLBACK_MODEL,
                        messages=formatted_messages,
                        temperature=temperature,
                        **kwargs
                    )
                    if not response or not response.choices:
                        return "Error: The fallback LLM returned an empty response."
                        
                    message = response.choices[0].message
                    if hasattr(message, "tool_calls") and message.tool_calls:
                        return message
                    return message.content if message.content else ""
                except Exception as fallback_e:
                    print(f"❌ Critical Failure: Fallback model also failed: {str(fallback_e)}")
                    raise fallback_e
            
            print(f"❌ LLM Error ({model}): {str(e)}")
            raise e

# Global instance for easy access
llm_manager = LLMManager()
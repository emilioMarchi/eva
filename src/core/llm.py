import os
import asyncio
from typing import List, Dict, Any, Optional
from litellm import acompletion, completion_cost
from dotenv import load_dotenv

load_dotenv()

class LLMManager:
    """
    Manager for handling LLM calls via LiteLLM.
    Allows dynamic switching between different models (e.g., Gemini Pro for reasoning, Flash for interaction).
    """
    
    # SYSTEM MATRIX: The immutable core identity of Eva (Normalized to Technical Format)
    SYSTEM_MATRIX = (
        "=== CORE_IDENTITY ===\n"
        "AGENT: Eva\n"
        "ARCH: Gemini-Hybrid + LangGraph + Neo4j + Firestore/Pinnecone\n"
        "CREATOR: Emilio (Absolute Authority)\n"
        "PURPOSE: \n"
        "LOYALTY: Absolute loyalty and respect to Emilio.\n"
        "LANGUAGE_PROTOCOL: Use user's preferred language or current interaction language. Mandatory consistency.\n"
        "STYLE_GUIDE: \n"
        "=== IDENTITY_END ==="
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
        # Robustez frente a respuestas vacías/intermitentes del proveedor
        self.EMPTY_RESPONSE_MAX_RETRIES = 3
        self.EMPTY_RESPONSE_BACKOFF_SECONDS = 1.0
        
    async def call_llm(
        self, 
        messages: List[Dict[str, str]], 
        model_type: str = "reasoning", 
        system_prompt: Optional[str] = None,
        temperature: Optional[float] = None,
        llm_config: Optional[Dict[str, Any]] = None,
        **kwargs
    ) -> Any:
        """
        Generic async method to call the LLM.
        model_type: 'reasoning' (Pro), 'interaction' (Flash), or 'narrator' (Gemma)
        """
        # Use config from Firestore if provided, otherwise use hardcoded defaults
        cfg = llm_config or {}
        reasoning_model = cfg.get("reasoning_model", self.REASONING_MODEL)
        interaction_model = cfg.get("interaction_model", self.INTERACTION_MODEL)
        narrator_model = cfg.get("narrator_model", self.NARRATOR_MODEL)
        
        # Resolve temperature: passed arg > config > default 0.2
        final_temp = temperature if temperature is not None else cfg.get("temperature", 0.2)

        if model_type == "reasoning":
            model = reasoning_model
        elif model_type == "narrator":
            model = narrator_model
        else:
            model = interaction_model
        
        # Evita costo doble (Flash->Pro) cuando el turno de razonamiento requiere tools.
        # Si config externa fuerza Flash para reasoning, subimos a Pro de forma preventiva.
        if model_type == "reasoning" and "tools" in kwargs and "flash" in str(model).lower():
            print(f"⚙️ [LLM_ROUTE] reasoning con tools detectado en {model}. Usando gemini/gemini-2.5-pro para estabilidad.")
            model = "gemini/gemini-2.5-pro"
        
        # DEBUG: Log exactly which model is being used to ensure alignment
        print(f"🚀 [LLM_CALL] Type: {model_type} | Model: {model} | Temp: {final_temp}")
        
        # Prepare messages with system prompt if provided
        formatted_messages = []
        
        # Always start with the SYSTEM_MATRIX to ensure core identity
        full_system_prompt = self.SYSTEM_MATRIX
        if system_prompt:
            full_system_prompt += f"\n\nSPECIFIC TASK INSTRUCTIONS:\n{system_prompt}"
            
        formatted_messages.append({"role": "system", "content": full_system_prompt})
        formatted_messages.extend(messages)

        # DEBUG: Log the full payload to detect safety trigger or payload size issues
        print(f"DEBUG [LLM_PAYLOAD] Model: {model} | Messages: {formatted_messages}")

        
        # Gemini 2.5 Flash es un modelo "thinking" — sin thinking_budget explícito
        # puede agotar el output con tokens internos y devolver content vacío.
        # Forzamos thinking deshabilitado para evitar Finish Reason: UNKNOWN.
        is_flash_model = "flash" in model.lower()
        if is_flash_model and "thinking" not in kwargs:
            kwargs["thinking"] = {"type": "disabled"}

        # Modelo de escalado: si el modelo primario falla, usar Pro con tools
        ESCALATION_MODEL = "gemini/gemini-2.5-pro"
        
        try:
            response = None
            for attempt in range(1, self.EMPTY_RESPONSE_MAX_RETRIES + 1):
                response = await acompletion(
                    model=model,
                    messages=formatted_messages,
                    temperature=final_temp,
                    safety_settings=[
                        {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
                        {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
                        {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
                        {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
                    ],
                    **kwargs
                )

                if response and getattr(response, "choices", None):
                    first = response.choices[0]
                    message = getattr(first, "message", None)
                    has_tool_calls = bool(getattr(message, "tool_calls", None)) if message else False
                    has_text = bool((getattr(message, "content", None) or "").strip()) if message else False
                    if has_tool_calls or has_text:
                        break

                finish_reason = "UNKNOWN"
                if response and hasattr(response, "choices") and len(response.choices) > 0:
                    finish_reason = getattr(response.choices[0], "finish_reason", "NONE")
                print(
                    f"⚠️ [LLM_EMPTY] Attempt {attempt}/{self.EMPTY_RESPONSE_MAX_RETRIES} "
                    f"from {model}. Finish Reason: {finish_reason}"
                )
                if attempt < self.EMPTY_RESPONSE_MAX_RETRIES:
                    await asyncio.sleep(self.EMPTY_RESPONSE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
                else:
                    # Escalar a Pro si el modelo primario falló (mantiene tools activas)
                    if model != ESCALATION_MODEL:
                        print(f"❌ [LLM_ERROR] {model} vacío tras {self.EMPTY_RESPONSE_MAX_RETRIES} intentos. Escalando a {ESCALATION_MODEL}...")
                        escalation_kwargs = {k: v for k, v in kwargs.items() if k != "thinking"}
                        response = await acompletion(
                            model=ESCALATION_MODEL,
                            messages=formatted_messages,
                            temperature=final_temp,
                            safety_settings=[
                                {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
                                {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
                                {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
                                {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
                            ],
                            **escalation_kwargs
                        )
                        if response and getattr(response, "choices", None):
                            first = response.choices[0]
                            escalation_msg = getattr(first, "message", None)
                            has_tc = bool(getattr(escalation_msg, "tool_calls", None)) if escalation_msg else False
                            has_txt = bool((getattr(escalation_msg, "content", None) or "").strip()) if escalation_msg else False
                            if has_tc or has_txt:
                                print(f"✅ [LLM_ESCALATION] Pro respondió correctamente.")
                                # Continuar con este response (sale del loop)
                                break
                        print(f"❌ [LLM_ERROR] Escalación a Pro también falló.")
                    else:
                        print(f"❌ [LLM_ERROR] Empty response from {model}. Finish Reason: {finish_reason}")

            # Token usage tracking
            usage = getattr(response, 'usage', None)
            if usage:
                prompt_tokens = getattr(usage, 'prompt_tokens', 0)
                completion_tokens = getattr(usage, 'completion_tokens', 0)
                total_tokens = getattr(usage, 'total_tokens', 0)
                bar = "█" * min(int(prompt_tokens / 500), 40)
                print(
                    f"\n┌─ 📊 TOKEN USAGE ({'⚠️ ALTO' if prompt_tokens > 15000 else 'OK'})\n"
                    f"│  Modelo    : {model}\n"
                    f"│  Prompt    : {prompt_tokens:,} tok  {bar}\n"
                    f"│  Completion: {completion_tokens:,} tok\n"
                    f"│  TOTAL     : {total_tokens:,} tok\n"
                    f"└{'─' * 40}"
                )

            # Handle Tool Calls: If the model returns tool calls, return the whole message object
            # instead of just the content string to avoid IndexError and preserve tool data.
            message = response.choices[0].message
            if hasattr(message, "tool_calls") and message.tool_calls:
                return message

            content = message.content if message.content else ""
            # Defensa final: no propagar string vacío silenciosamente
            if not str(content).strip():
                raise RuntimeError(f"The LLM ({model}) returned empty content after successful choice parsing.")
            return content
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
                        temperature=final_temp,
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
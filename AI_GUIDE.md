# 🤖 Guía para Agentes de IA: Proyecto Eva

Este documento sirve como punto de entrada y manual de instrucciones para cualquier IA de desarrollo que colabore en la construcción de **Eva**. El objetivo es mantener la coherencia arquitectónica y garantizar la seguridad del sistema.

## 📂 Mapa de Documentación

Para entender el proyecto, los agentes deben leer los archivos en el siguiente orden:

1.  **`cerebro.md` (El Blueprint):** Es la "fuente de verdad" arquitectónica. Define la visión, las capas del sistema (Percepción, Ejecución, Interacción) y la estrategia de memoria (GraphRAG). **Cualquier cambio estructural debe ser validado contra este documento.**
2.  **`planificacion_mvp.md` (El Roadmap):** Define el orden de implementación y las fases del MVP. Sirve para saber en qué etapa se encuentra el proyecto y qué es prioridad actual.
3.  **`AI_GUIDE.md` (Este documento):** Reglas de convivencia, seguridad y estándares de código.

---

## 🛠️ Reglas de Desarrollo y Estándares

### 1. Arquitectura Obligatoria
*   **Flujo de Capas:** No se debe saltar la arquitectura de tres capas. El flujo siempre debe ser: `Input` $\rightarrow$ `Percepción (Queue)` $\rightarrow$ `Ejecución (Director)` $\rightarrow$ `Interacción (Narrador)`.
*   **Gestión de Estado:** El único punto de verdad es el `AgentState` de LangGraph. No crear estados globales paralelos.
*   **Abstracción de Modelos:** Prohibido llamar a las APIs de Gemini o OpenAI directamente. Se debe utilizar **LiteLLM** para permitir el cambio dinámico de modelos.

### 2. Estándares de Código
*   **Lenguaje:** Python 3.11+.
*   **Tipado:** Uso obligatorio de `typing` y **Pydantic** para la validación de datos y estados.
*   **Asincronismo:** Todo el núcleo debe ser `async/await`. Evitar funciones bloqueantes en el hilo principal.

---

## 🛡️ Protocolos de Seguridad y Privacidad

Cualquier agente de IA que escriba código debe adherirse estrictamente a estas reglas:

### 1. Gestión de Secretos
*   **PROHIBIDO** hardcodear claves API, contraseñas o tokens en cualquier archivo `.py`, `.js` o `.md`.
*   Todos los secretos deben cargarse mediante variables de entorno (`.env`) utilizando `python-dotenv`.

### 2. Manejo de PII (Información Personal Identificable)
*   **Ley 25.326:** El sistema opera bajo la Ley de Protección de Datos Personales de Argentina.
*   **Regla de Oro:** Ningún dato sensible del usuario puede ser enviado a un LLM externo sin pasar primero por el **Middleware de Anonimización**.
*   Se debe priorizar la detección y enmascaramiento de nombres, emails y documentos antes del envío de prompts.

### 3. Seguridad en Base de Datos
*   **Neo4j:** Queda prohibida la concatenación de strings para crear queries Cypher. Se deben utilizar **consultas parametrizadas** para evitar ataques de inyección de Cypher.
*   **Firebase:** Implementar reglas de seguridad estrictas en Firestore para asegurar que solo el backend tenga acceso administrativo.

---

## 🔄 Flujo de Trabajo Recomendado para la IA

Cuando inicies una tarea en este proyecto:
1.  Lee `cerebro.md` para entender el **propósito**.
2.  Lee `planificacion_mvp.md` para entender el **contexto actual**.
3.  Verifica si la tarea implica manejo de datos personales $\rightarrow$ Aplica reglas de **PII**.
4.  Implementa la funcionalidad siguiendo el patrón de **Capas Asíncronas**.
5.  Actualiza el `task_progress` detalladamente para que el usuario y otros agentes sigan el rastro.
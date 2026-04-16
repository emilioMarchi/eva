# 🧠 Cerebro de Eva: Documentación de Arquitectura Cognitiva

Este documento describe la arquitectura interna, los flujos de datos y la lógica de razonamiento del Agente Cognitivo Eva.

## 🌟 1. Identidad y Propósito
Eva es un agente autónomo diseñado bajo el paradigma de **Presencia Activa**. No es un simple chatbot, sino un sistema cíclico de razonamiento capaz de gestionar su propio conocimiento, interactuar con el sistema de archivos local y mantener una autoconciencia operativa.

---

## 🧠 2. Arquitectura de Memoria y Conciencia

Eva utiliza una arquitectura híbrida que combina persistencia a largo plazo con una memoria de trabajo dinámica.

### 2.1 La Trinidad de Memoria (Persistencia)
1. **Memoria Relacional (Neo4j):** 
   - **Función:** Almacena la ontología del usuario, preferencias y relaciones complejas.
   - **Uso:** Personalización profunda y razonamiento basado en grafos.
2. **Memoria Semántica (Pinecone):** 
   - **Función:** Almacena vectores de conocimiento extraídos de documentos.
   - **RAG de Alta Fidelidad:** Implementa búsqueda multi-documento y expansión de fragmentos, asegurando que la información no sea filtrada agresivamente y se mantenga la densidad de datos.
3. **Memoria Documental (Firestore):** 
   - **Función:** Almacena el contenido bruto de los archivos, el historial de chat y la trazabilidad del estado de ingesta.

### 2.2 El Núcleo de Conciencia (`CognitiveContext`)
Es la "memoria de trabajo" de Eva, un espacio de estado interno que le permite tener autoconciencia operativa:
- **Pulso de Conciencia:** Sincronización en tiempo real de fecha, hora y estado al inicio de cada turno.
- **Metacognición:** Capacidad de anotar reflexiones internas sobre su propio razonamiento.
- **Telemetría:** Rastreo de errores, niveles de confianza y metas activas.
- **Autogestión:** Herramientas (`context_tools`) que permiten al agente actualizar su propio estado mental.

---

## ⚙️ 3. Flujo de Razonamiento (LangGraph)

El ciclo de pensamiento de Eva sigue un grafo cíclico de estados:

1. **Context Retrieval (Pulso de Conciencia):**
   - Actualiza la hora y fecha actual.
   - Recupera contexto relacional (Neo4j).
   - **RAG Proactivo:** Realiza una búsqueda semántica automática basada en la consulta para inyectar conocimiento antes de que el agente decida buscar.
2. **Planner (Planificador):**
   - Analiza la entrada y el contexto cognitivo.
   - Crea un plan paso a paso.
   - Actualiza la meta actual en el `CognitiveContext`.
3. **Executor (Ejecutor):**
   - Ejecuta los pasos del plan utilizando herramientas.
   - Si la respuesta es sustancial, puede marcar la tarea como completada anticipadamente para evitar redundancias.
4. **Reflection (Reflexión):**
   - Valida si el resultado es satisfactorio o si se requiere volver al ejecutor para sintetizar la respuesta final.
5. **Memory Extraction:**
   - Extrae nuevas entidades y relaciones de la conversación para alimentar el grafo de Neo4j.

---

## 📂 4. Gestión de Activos Cognitivos (DAM)

Eva puede gestionar archivos locales y transformarlos en conocimiento:
- **Ingesta Paralela:** Utiliza hilos (`threading`) para procesar documentos en segundo plano sin bloquear la interacción con el usuario.
- **Análisis Unificado:** Realiza una sola llamada al LLM para generar resúmenes, palabras clave y fragmentos enriquecidos.
- **Trazabilidad:** Cada documento tiene un estado de ingesta (`processing` $\rightarrow$ `vectorizing` $\rightarrow$ `completed`) visible para el agente.

---

## 🛠️ 5. Stack Técnico
- **Orquestación:** LangGraph + Python Asyncio.
- **LLMs:** Gemini 2.5 Pro (Razonamiento) y Gemini 2.5 Flash (Interacción) vía LiteLLM.
- **Bases de Datos:** Neo4j AuraDB, Pinecone Serverless, Firebase Firestore.
- **Embeddings:** Google Generative AI Embeddings.
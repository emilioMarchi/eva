# 📅 Plan de Desarrollo MVP: Proyecto Eva

Este documento detalla la hoja de ruta para la construcción del Producto Mínimo Viable (MVP) del Agente Cognitivo Multitarea. El objetivo es consolidar la **lógica del grafo (la estructura de conocimiento)** y el ciclo de razonamiento antes de avanzar hacia la visualización compleja.

## 🎯 Objetivo del MVP
Implementar un ciclo cerrado y funcional de: 
`Input` $\rightarrow$ `Razonamiento (LangGraph)` $\rightarrow$ `Memoria (Neo4j/Pinecone/Firestore)` $\rightarrow$ `Respuesta Streaming`.

---

## 🛠️ Servicios y Stack Tecnológico Necesario

### 1. Inteligencia Artificial (Cerebro)
*   **Google AI Studio / Vertex AI:** Acceso a Gemini 2.5 Pro (Director) y Gemini 2.5 Flash (Narrador).
*   **Gemma 4:** Modelos 31B (Razonamiento) y 26B A4B (Interacción/Velocidad).
*   **LiteLLM:** Capa de abstracción para gestionar los prompts y el cambio de modelos.

### 2. Almacenamiento de Datos (La Trinidad)
*   **Neo4j AuraDB (Free Tier):** Para la Memoria Relacional y la Ontología del usuario (El "Grafo").
*   **Pinecone Serverless:** Para la Memoria Semántica (Vectores).
*   **Firebase Firestore:** Para persistencia de sesiones, logs y documentos extensos.

### 3. Orquestación y Backend
*   **Python 3.11+:** Lenguaje base.
*   **LangGraph:** Orquestador del grafo de estados cíclico.
*   **FastAPI:** Servidor para manejar WebSockets y el flujo asíncrono.
*   **Pydantic:** Validación estricta del `AgentState`.

---

## 🗺️ Hoja de Ruta (Roadmap) del MVP

### Fase 1: El Esqueleto (Conectividad e Infraestructura)
*   [x] Configuración de entorno virtual y dependencias.
*   [x] Setup de claves API (Gemini, Neo4j, Pinecone, Firebase).
*   [x] Implementación de la clase `DatabaseManager` (Singleton) para conexiones persistentes (Async).
*   [x] Definición del `AgentState` inicial usando Pydantic.

### Fase 2: El Director (Lógica de Razonamiento)
*   [x] Construcción del grafo básico en LangGraph: `Planificador` $\rightarrow$ `Ejecutor` $\rightarrow$ `Reflexión`.
*   [x] Implementación de la primera herramienta (`Tool`) de prueba.
*   [x] Configuración de LiteLLM para alternar entre Gemini Pro y Flash.
*   [x] Implementación de sistema de Fallback multi-modelo (Pro $\rightarrow$ Gemma 4 $\rightarrow$ Flash).
*   [x] Validación del ciclo de razonamiento en consola (Test Bench exitoso).

### Fase 3: El Grafo de Conocimiento (Consolidación "Gráfica")
*   [x] Diseño de la Ontología básica (Nodos: Persona, Concepto, Preferencia, Tarea; Relaciones: CONOCE, PREFIERE, RELACIONADO_CON, ASIGNADO_A).
*   [x] Implementación del nodo de **Extracción de Entidades**: Transformar texto $\rightarrow$ Cypher (Neo4j).
*   [x] Implementación del nodo de **Consulta de Contexto**: Recuperar relaciones del grafo para alimentar el prompt.
*   [x] Validación del ciclo de memoria y aprendizaje dinámico.

### Fase 3.1: Optimización y Estabilidad (Post-Fase 3)
*   [x] Eliminación de doble ejecución en `main.py`.
*   [x] Inyección de contexto de Neo4j en prompts de Planificador y Ejecutor.
*   [x] Implementación de la **Matriz de Sistema** (Identidad inamovible de Eva).
*   [x] Implementación de **Sistema de Roles** (ADMIN/Creador vs USER).
*   [x] Dinamización de identidad de usuario en queries de Neo4j (Soporte para múltiples usuarios).
*   [x] Forzado de coherencia idiomática (Español) en la salida final.
*   [x] Optimización de latencia: Implementación de **Gemma 4 26B A4B** como modelo principal de interacción.
*   [x] Reducción de verborragia y redundancia en respuestas técnicas.
*   [ ] Implementar consolidación de respuestas finales (evitar fragmentación en consola).

### Fase 4: Memoria Híbrida y Gestión de Activos (Trinidad Completa)
*   [x] Integración de Pinecone: Implementación de **Búsqueda Semántica Jerárquica (Two-Stage Retrieval)**.
*   [x] Integración de Firestore: Persistencia de historial de chat y estados del agente.
*   [x] Lógica de Sincronización: Orquestador de memoria (Neo4j $\leftrightarrow$ Pinecone $\leftrightarrow$ Firestore).
*   [x] **Gestión de Activos Cognitivos (DAM):** Implementación de módulo de manipulación de archivos con ingesta asíncrona paralela (Threading) y trazabilidad de estado en tiempo real.
*   [x] **Sistemas de Conciencia Operativa:** Implementación del `CognitiveContext` para autogestión de metas, telemetría interna y memoria de trabajo.
*   [x] **RAG de Alta Fidelidad y Proactivo:** Evolución hacia búsqueda multi-documento, expansión de fragmentos y pre-inyección de contexto en el flujo del grafo.
*   [x] **Tool Calling Avanzado:** Implementación de herramientas de gestión de archivos y autogestión de la propia conciencia del agente.

### 🚀 Hitos de Evolución Cognitiva (Logros Extra-MVP)
*   **Pulso de Conciencia:** Sincronización temporal y situacional automática al inicio de cada turno.
*   **Anclaje de Realidad Local:** Eliminación del "sesgo de nube" mediante prompts de entorno, permitiendo acceso directo al sistema de archivos del servidor.
*   **Síntesis Anticipada:** Optimización del flujo de ejecución para evitar redundancias en las respuestas finales.

### Fase 5: El Narrador y Flujo Asíncrono
*   [ ] Implementación de `asyncio.Queue` para la Capa de Percepción.
*   [ ] Configuración de `stream_mode="updates"` en LangGraph.
*   [ ] Creación del nodo **Narrador**: Transformar actualizaciones técnicas en lenguaje natural.
*   [ ] Setup de FastAPI con WebSockets para enviar el streaming al cliente.

### Fase 6: Interfaz de Validación (UI Básica)
*   [ ] Frontend simple en React: Chat interactivo + Log de procesos.
*   [ ] **Cortex Visual:** Visualización 3D del grafo de memoria (`react-force-graph-3d`).
*   [ ] Pruebas de estrés y validación de memoria a largo plazo.

---

## 🚫 Fuera del Alcance del MVP (Post-MVP)
*   **Middleware PII Avanzado:** Optimización con Microsoft Presidio.
*   **Soporte de Voz (STT/TTS):** El MVP será estrictamente basado en texto.

## 📈 Criterios de Aceptación del MVP
1. El agente puede extraer una preferencia del usuario y guardarla en Neo4j.
2. El agente puede recuperar esa preferencia en una sesión posterior para personalizar su respuesta.
3. El usuario recibe actualizaciones en tiempo real (streaming) sobre qué paso del razonamiento se está ejecutando.
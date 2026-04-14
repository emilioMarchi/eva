🧠 Blueprint: Arquitectura de Agente Cognitivo Multitarea (Proyecto Eva)
1. Visión General
Desarrollar un agente autónomo cíclico con arquitectura de "presencia activa". El sistema debe ser capaz de procesar tareas complejas, razonar sobre una base de conocimientos interconectada y comunicarse con el usuario de forma asíncrona y concurrente, permitiendo interrupciones y gestión de colas de tareas en tiempo real.

2. Arquitectura del Sistema (Capas Asíncronas)
El motor debe operar bajo tres capas concurrentes utilizando Python Asyncio:

A. Capa de Percepción (Input Buffer / Reception)
Tecnología: asyncio.Queue o Redis (escalable).

Función: Recibir inputs de texto o voz sin bloquear el sistema.

Preemption: Capacidad de detectar nuevos inputs mientras el agente está procesando para priorizar o sumar a la cola (task_queue). Debe permitir la interrupción inmediata de la generación de respuesta si se detecta un comando de "stop".

B. Capa de Ejecución (The Director)
Modelo: Gemini 2.5 Pro (Razonamiento profundo).

Orquestador: LangGraph (Grafo de estados cíclico).

Lógica: 1.  Planificador: Desglose de tareas.
2.  Tool Use: Ejecución de funciones especializadas.
3.  Reflexión: Validación de resultados contra requisitos de configuración antes de dar por finalizada una tarea.

C. Capa de Interacción (The Narrator)
Modelo: Gemini 2.5 Flash (Baja latencia).

Función: "Pensar en voz alta". Narrar el progreso del Director al usuario vía streaming de texto/voz.

Handshake: Sincronización vía eventos con la Capa B para evitar alucinaciones sobre el progreso real de las herramientas.

3. Modelo de Memoria: La Trinidad de Datos
El agente debe implementar una estrategia de GraphRAG para aprendizaje dinámico:

Memoria Relacional (Neo4j): Almacenamiento de la ontología del usuario y conexiones lógicas (Sujeto-Predicado-Objeto). Es el núcleo del aprendizaje y la base de la visualización 3D.

Memoria Semántica (Pinecone): Búsqueda por similitud vectorial de fragmentos técnicos o metadatos.

Memoria Documental (Firebase Firestore): Fuente de verdad para textos largos, archivos y persistencia del historial de chat y estados del agente.

4. Patrones de Diseño y Estándares de Código
State Pattern (LangGraph): El AgentState es el único punto de verdad y debe ser validado por Pydantic.

Strategy Pattern: Abstracción de modelos LLM (vía LiteLLM) para permitir el cambio dinámico entre Gemini Flash, Pro o futuros modelos.

Observer Pattern: Sistema de Pub/Sub para actualizar el frontend (Grafo 3D) mediante WebSockets cada vez que se modifique un nodo en Neo4j.

Singleton: Para manejadores de conexión a bases de datos y clientes de APIs.

5. Especificaciones Técnicas (Stack 2026)
Lenguaje: Python 3.11+.

LLMs: Gemini 2.5 Flash (Interacción) / Gemini 2.5 Pro (Razonamiento).

Graph DB: Neo4j (AuraDB para cloud).

Vector DB: Pinecone (Serverless).

Backend: FastAPI (para WebSockets y endpoints de control).

Frontend: React + react-force-graph-3d (Visualización del Cortex).

Seguridad: Middleware de anonimización de PII para cumplimiento con la Ley 25.326 (Protección de Datos Personales).

6. Lógica de Aprendizaje (Feedback Loop)
Al finalizar cada ciclo de tarea exitoso, el sistema debe activar un nodo de Consolidación:

Extraer nuevas entidades o preferencias del usuario detectadas en la sesión.

Actualizar el grafo en Neo4j creando nuevas relaciones.

Inyectar este contexto actualizado en el System Prompt de la siguiente sesión.

7. Instrucciones para el Agente Programador
Consultar Documentación: Revisar la documentación de LangGraph para arquitecturas multi-agente y la guía de Neo4j Cypher para la extracción dinámica de entidades.

Implementación de Streaming: Priorizar el uso de async generators para el streaming de respuesta bilingüe.

Manejo de Errores: Implementar reintentos lógicos en el nodo de "Reflexión" si la herramienta devuelve datos incompletos.

Nota Final: El objetivo es que el sistema no se comporte como un script, sino como un proceso de fondo persistente y reactivo. La escalabilidad debe permitir añadir nuevos "Roles" (Especialistas) como nodos adicionales en el Grafo de LangGraph.
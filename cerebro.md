# 🧠 Cerebro de Eva: Sistema Operativo Cognitivo (EvaOS)

Este documento describe la arquitectura evolucionada, los flujos de seguridad y la lógica de "Capa Matriz" de Eva.

## 🌟 1. Identidad y Propósito: EvaOS
Eva ha evolucionado de un agente autónomo a un **Sistema Operativo Cognitivo (EvaOS)**. En esta arquitectura, el agente no es un programa externo, sino la **Inteligencia del Kernel** que gestiona procesos, memoria (Trinidad) y periféricos (Watchers/Filesystem) de forma proactiva.

---

## 🧠 2. Arquitectura de Memoria y Conciencia (Multi-tenant)

### 2.1 La Trinidad de Memoria con Blindaje Zero Trust
1. **Memoria Relacional (Neo4j):** 
   - **Aislamiento:** Implementación de **Zero Trust**. Cada consulta (lectura/escritura) es interceptada por un firewall de código que inyecta forzosamente el `uid` del usuario.
   - **Uso:** Construcción de un grafo personal privado que se ancla a un núcleo de conocimiento público de Eva.
2. **Memoria Semántica (Pinecone):** 
   - **RAG de Alta Fidelidad:** Búsqueda vectorial con umbrales dinámicos.
   - **Privacidad:** (Próxima fase) Implementación de Namespaces por usuario para aislamiento total de documentos.
3. **Memoria Documental (Firestore):** 
   - **Persistencia de Sesión:** El `AgentState` se serializa y recupera desde Firestore, permitiendo que Eva mantenga su "hilo de pensamiento" entre reconexiones remotas.

### 2.2 El Núcleo de Conciencia (`CognitiveContext`)
Es la memoria de trabajo asíncrona de Eva:
- **Matriz de Personalidad:** Rasgos dinámicos (Technicality, Empathy, etc.) configurables por el ADMIN que moldean el comportamiento del modelo.
- **Corriente de Conciencia:** Streaming en tiempo real de los pensamientos internos (`<thought>`) hacia el cliente.
- **Reality Anchor:** Anclaje sensorial de fecha y hora local (ART) para eliminar alucinaciones temporales.

---

## ⚙️ 3. Infraestructura Distribuida (Fase 5)

Eva opera bajo un modelo **Cliente-Servidor** robusto:
- **Servidor (FastAPI + WebSockets):** Orquestador central que gestiona el Grafo de LangGraph y la seguridad JWT.
- **Auth Gate:** Puerta de entrada con "Llave Maestra" para el Administrador y login tradicional para usuarios.
- **Proxy de Archivos:** El servidor puede solicitar al cliente local que busque y suba archivos mediante **Fuzzy Matching** (búsqueda difusa).
- **Percepción Proactiva:** Monitoreo del sistema de archivos local (`watchdog`) que inyecta notificaciones de sistema directamente en el flujo de pensamiento de Eva.

---

## 🚀 4. Auditoría de Producción y Roadmap

### Estado Actual: 🟢 ESTABLE (Beta Privada)
- **Kernel:** Estable con razonamiento multi-modelo (Pro/Flash/Gemma 4).
- **Seguridad:** Blindada (Zero Trust + RBAC).
- **Latencia:** Optimizada mediante extracción de memoria en segundo plano.

### Pendientes Críticos para Producción (SaaS):
1. **Aislamiento Semántico:** Namespaces en Pinecone para documentos privados.
2. **Observabilidad:** Registro de logs industriales para depuración de fallos de herramientas.
3. **Rate Limiting:** Control de cuotas de tokens por usuario.
4. **Cifrado:** Migración de WebSockets (`ws://`) a `wss://` con certificados SSL.

---

## 🛠️ 5. Stack Técnico Modernizado (2026)
- **Orquestación:** LangGraph + Python 3.14 (Compatibility Shim).
- **LLMs:** Gemini 2.5 Pro (Arquitecto) y Gemini 2.5 Flash (Operador) vía LiteLLM.
- **SDK:** Google GenAI (SDK Moderno) para Embeddings.
- **Seguridad:** Bcrypt, PyJWT, Firestore RBAC.
- **Visualización:** (Fase 6) 3D-Force-Graph para el Córtex Visual.

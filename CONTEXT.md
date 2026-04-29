# CONTEXT.md — EvaOS: Sistema Operativo Cognitivo

Documento de contexto técnico para agentes de IA y colaboradores. Describe la arquitectura viva del proyecto.

---

## 1. ¿Qué es esta app?

**Eva** es un agente de IA conversacional avanzado que opera como un **Sistema Operativo Cognitivo (EvaOS)**. No es un chatbot simple: es un kernel inteligente con memoria persistente, razonamiento multi-paso, herramientas externas (MCP), y conciencia de su entorno (archivos, procesos del sistema).

El usuario interactúa con Eva a través de una terminal WebSocket. Eva corre en un servidor FastAPI y mantiene su estado entre sesiones usando una trinidad de bases de datos.

**Estado actual:** 🟢 Beta Privada — estable.

---

## 2. Arquitectura General

```
[Terminal Cliente (main.py)]
        ↕ WebSocket (ws://127.0.0.1:8000/ws/eva)
[Servidor FastAPI (src/server.py)]
        ↕ LangGraph
[Grafo Cognitivo EvaOS (src/agents/graph.py)]
        ↓
  os_controller → context_retrieval → agent ⇄ tools → reflection → memory_extraction → END
        ↕                   ↕                                 ↕
  SystemKernel         Trinidad de Memoria            Background: Firestore
  (MCP, procesos)   (Neo4j + Pinecone + Firestore)
```

### Modelo Cliente-Servidor

| Componente | Archivo | Rol |
|---|---|---|
| Cliente Terminal | `main.py` | Input/output del usuario, fuzzy file search, watchdog local |
| Servidor | `src/server.py` | FastAPI + WebSocket, Auth Gate, agent loop, session persistence |
| Grafo LangGraph | `src/agents/graph.py` | Orquestación del flujo cognitivo |
| Kernel del Sistema | `src/core/system_kernel.py` | Gestión de procesos, eventos proactivos |
| Kernel MCP | `src/core/mcp_kernel.py` | Cliente MCP stateless para herramientas externas |

---

## 3. Flujo de Ejecución (por mensaje)

1. **Auth Gate** — El servidor exige login antes de cualquier operación. Soporta Master Key (admin) y usuario/contraseña (bcrypt).
2. **Input Queue** — El mensaje del usuario entra a una `asyncio.Queue` desacoplada del WebSocket (permite reconexiones sin perder estado).
3. **LangGraph astream_events** — El grafo corre en modo streaming, emitiendo tokens en tiempo real al cliente.
4. **Nodos del grafo:**
   - `os_controller` — Vacía el buffer del Kernel (resultados de procesos background) e inyecta notificaciones de sistema en el historial.
   - `context_retrieval` — Consulta Neo4j para recuperar memoria relacional del usuario.
   - `agent` — LLM principal (Gemini 2.5 Pro via LiteLLM). Recibe: historial limpio + memoria relacional + manifiesto cognitivo YAML + índice de herramientas disponibles. Decide si usar herramientas o responder directamente.
   - `tools` — Ejecuta herramientas vía `EvaSystemKernel.execute_service()` (incluye RBAC). Vuelve al agente con el resultado.
   - `reflection` — Valida si la tarea está completa (`is_complete`). Si no, reenvía al agente.
   - `memory_extraction` — Extrae hechos del usuario y los persiste en Neo4j (background task).
5. **Output Queue** — Respuesta final (`chat`) + tokens intermedios + estados de nodos fluyen al WebSocket.
6. **Session Save** — `AgentState` se serializa y persiste en Firestore al finalizar cada turno.

---

## 4. Estado del Agente (`AgentState`)

Definido en `src/agents/state.py`. Es el único punto de verdad. Contiene:

| Campo | Tipo | Descripción |
|---|---|---|
| `messages` | `List[BaseMessage]` | Historial de conversación (append-only via LangGraph) |
| `cognitive_context` | `CognitiveContext` | Conciencia interna: personalidad, pensamientos (`<thought>`), fecha/hora |
| `context` | `Dict` | Contexto recuperado de la Trinidad de Memoria |
| `plan` | `List[str]` | Pasos del plan actual |
| `artifacts` | `Dict` | Resultados intermedios de herramientas |
| `background_jobs` | `Dict[pid, desc]` | Procesos kernel delegados en background |
| `last_trigger` | `str` | `"user"` o `"system"` (origen del ciclo actual) |
| `is_complete` | `bool` | Señal de fin de ciclo de razonamiento |
| `session_id` | `str` | ID de sesión para coordinación con el kernel |

---

## 5. Trinidad de Memoria

| Capa | Tecnología | Uso |
|---|---|---|
| **Relacional/Grafo** | Neo4j | Grafo personal privado (Zero Trust por `uid`). Relaciones entre conceptos, personas, eventos. |
| **Semántica/Vectorial** | Pinecone | RAG de alta fidelidad. Búsqueda semántica con umbrales dinámicos. |
| **Documental/Sesión** | Firestore | Persistencia del `AgentState` entre sesiones. Config de personalidad. RBAC. |

Módulos en `src/memory/`: `graph_memory.py`, `knowledge_memory.py`, `cognitive_graph.py`.

---

## 6. Herramientas (Toolbox + MCP)

### Toolbox Nativo
Definido en `src/agents/toolbox.py` y `tools_registry.py`. Herramientas Python registradas como singleton al importar el módulo. Se pasan al LLM en cada llamada como JSON specs (function calling API). El agente también recibe un índice compacto de nombres en el system prompt para tener conciencia activa de sus capacidades.

### Ecosistema MCP (Model Context Protocol)
Servidores externos en `tools/mcp_servers/`. El `MCPKernel` (`src/core/mcp_kernel.py`) los gestiona en modo **stateless** (conecta, ejecuta, desconecta por llamada). Se inicializan en el startup del servidor vía `init_mcp_servers()` y sus herramientas se inyectan al toolbox nativo automáticamente.

| Servidor MCP | Tipo | Descripción |
|---|---|---|
| `filesystem` | Node.js | Acceso al sistema de archivos del proyecto |
| `fetch` | Python | Fetching de URLs / web scraping |
| `environment` | Python | Variables de entorno y configuración del sistema |
| `system` | Python | Información del sistema operativo |
| `gui` | Python | Automatización de interfaz gráfica (screenshot, clicks) |

### Flujo completo de herramientas

```
Startup servidor
  → kernel.register_services()   # Carga toolbox estático
  → init_mcp_servers()           # Conecta servidores MCP, inyecta tools al toolbox
  → kernel.register_services()   # Re-registra para incluir tools MCP

Por cada turno del agente:
  agent_node: LLM recibe tools=[JSON specs filtrados por rol/permisos]
            + system prompt con índice de nombres de herramientas
  → LLM emite tool_call
  tool_execution_node: kernel.execute_service(name, args)
            → RBAC check → Tool.execute() → ToolMessage con resultado
  → Vuelve a agent_node para procesar resultado
```

---

## 7. Seguridad

- **Auth Gate:** JWT + Bcrypt. Master Key para admin, usuario/contraseña para usuarios regulares.
- **Zero Trust en Neo4j:** Cada query inyecta forzosamente el `uid` del usuario. Sin excepción.
- **Path Traversal Guard:** El cliente valida `commonpath` antes de leer y enviar archivos.
- **Queries Parametrizadas:** Prohibida la concatenación de strings en Cypher (Neo4j).
- **Secretos:** Solo vía `.env` / `python-dotenv`. Nunca hardcodeados.
- **PII:** Middleware de anonimización antes de enviar datos sensibles al LLM (Ley 25.326, Argentina).

---

## 8. Stack Técnico

| Categoría | Tecnología |
|---|---|
| Lenguaje | Python 3.11+ |
| Servidor | FastAPI + Uvicorn + WebSockets |
| Orquestación IA | LangGraph + LangChain Core |
| LLMs | Gemini 2.5 Pro (arquitecto) + Flash (operador) vía LiteLLM |
| Embeddings | Google GenAI SDK |
| Grafo | Neo4j |
| Vector DB | Pinecone |
| NoSQL/Auth | Firebase Admin (Firestore) |
| Auth | PyJWT + Bcrypt + Passlib |
| Validación | Pydantic v2 |
| MCP | `mcp` (Python SDK) |
| File Fuzzy Search | `thefuzz` |
| File Watching | `watchdog` |
| Colores terminal | `colorama` |

---

## 9. Estructura de Archivos Clave

```
cerebro/
├── main.py                    # Cliente terminal WebSocket
├── src/
│   ├── server.py              # Servidor FastAPI, Auth Gate, agent loop
│   ├── agents/
│   │   ├── graph.py           # Definición del LangGraph (EvaOS v3.0)
│   │   ├── nodes.py           # Implementación de cada nodo del grafo
│   │   ├── state.py           # AgentState (único punto de verdad)
│   │   ├── toolbox.py         # Registro y ejecución de herramientas
│   │   └── tools_registry.py  # Toolbox nativo global
│   ├── core/
│   │   ├── auth.py            # AuthManager (JWT, Master Key, RBAC)
│   │   ├── cognitive_context.py  # Conciencia interna, personalidad, Reality Anchor
│   │   ├── database.py        # Conexiones a Neo4j y Firestore
│   │   ├── embeddings.py      # Google GenAI embeddings
│   │   ├── llm.py             # LiteLLM wrapper multi-modelo
│   │   ├── mcp_kernel.py      # Cliente MCP stateless
│   │   ├── processor.py       # Procesamiento de inputs
│   │   ├── storage_manager.py # Firebase Storage (subida de archivos)
│   │   └── system_kernel.py   # Kernel de sistema (procesos, eventos proactivos)
│   └── memory/
│       ├── graph_memory.py    # Neo4j: grafo de relaciones personales
│       ├── knowledge_memory.py # Pinecone: RAG semántico
│       └── cognitive_graph.py # Grafo cognitivo combinado
├── tools/
│   └── mcp_servers/           # Servidores MCP (Python + Node.js)
├── init_mcp.py                # Inicialización e inyección del ecosistema MCP
├── requirements.txt
├── cerebro.md                 # Blueprint arquitectónico (fuente de verdad)
├── AI_GUIDE.md                # Reglas para agentes de IA colaboradores
└── CONTEXT.md                 # Este archivo
```

---

## 10. Cómo correr el proyecto

### Forma recomendada — lanzador unificado

```bash
# Inicia servidor + cliente en una sola ejecución
python run.py

# Con cliente en modo debug
python run.py --debug

# O directamente desde el .bat (Windows)
eva.bat
```

`run.py` hace:
1. Arranca el servidor (`src.server`) como proceso en background, mostrando sus logs con prefijo `[SERVER]`.
2. Hace polling a `http://127.0.0.1:8000/health` hasta que responde (máx. 90 s).
3. Lanza el cliente (`main.py`) en primer plano con stdin/stdout directos.
4. Cuando el usuario escribe `exit` o hace Ctrl+C, apaga servidor y cliente limpiamente.

### Forma manual (legacy)

```bash
# Terminal 1 — Servidor
.venv\Scripts\python.exe -m src.server

# Terminal 2 — Cliente
.venv\Scripts\python.exe main.py --debug
```

El servidor escucha en `ws://127.0.0.1:8000/ws/eva`.  
El cliente se conecta y pide autenticación automáticamente.

---

## 11. Pendientes Críticos (hacia producción SaaS)

1. **Namespaces Pinecone** — Aislamiento semántico por usuario para documentos privados.
2. **Observabilidad** — Logs industriales para depuración de fallos de herramientas.
3. **Rate Limiting** — Cuotas de tokens por usuario.
4. **WSS** — Migrar de `ws://` a `wss://` con certificados SSL.

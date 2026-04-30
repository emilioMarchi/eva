from src.agents.toolbox import Toolbox, Tool
from src.agents.tools.file_tools import FileManagementTools
from src.agents.tools.knowledge_tools import KnowledgeTools
from src.agents.tools.context_tools import ContextManagementTools
from src.agents.tools.desktop_tools import DesktopTools

def register_all_tools():
    """
    Registra todas las herramientas en la Toolbox unificada.
    """
    tb = Toolbox()
    
    # File Tools
    ft = FileManagementTools()
    tools_map = {
        "upload_document": (
            ft.upload_document,
            "Disco local → nube: sube un archivo del PC del usuario al almacenamiento (ruta local relativa al proyecto o absoluta según política). No abre navegador.",
            "user",
        ),
        "list_files_in_folder": (
            ft.list_files_in_folder,
            "Lista archivos en una carpeta de la nube (metadata, ingestion_status, etc.).",
            "all",
        ),
        "delete_document": (ft.delete_document, "Elimina un archivo del almacenamiento en la nube.", "system"),
        "download_document": (
            ft.download_document,
            "Nube → disco local: descarga un archivo que YA está en la nube (mismo nombre que create_document, ej. prospectos-test.txt) a local_destination_dir. Requiere session_id. NO uses Chrome+Ctrl+S ni desktop_run_sequence para esto: es frágil y no es la API de archivos.",
            "user",
        ),
        "request_local_file": (
            ft.request_local_file,
            "Pide al cliente que busque un archivo en la máquina del usuario por patrón y lo suba a la nube.",
            "all",
        ),
        "create_document": (
            ft.create_document,
            "Crea un documento de TEXTO en la nube (content + remote_path, ej. prospectos-test.txt). Devuelve URL pública. No guarda automáticamente en el disco local: si el usuario quiere el archivo en su PC, llamá download_document después con el mismo remote_path.",
            "user",
        ),
    }
    for name, (func, desc, access) in tools_map.items():
        tb.register(Tool(name=name, func=func, description=desc, access=access, requires_permission="can_write"))

    # Knowledge Tools
    kt = KnowledgeTools()
    knowledge_tools = {
        "search_knowledge": (kt.search_knowledge, "Searches the semantic knowledge base for specific facts, technical details, or documentation.", "all"),
        "retrieve_relational_memory": (kt.retrieve_relational_memory, "Retrieves relational memory context (people, projects, preferences) from the knowledge graph.", "all"),
    }
    for name, (func, desc, access) in knowledge_tools.items():
        tb.register(Tool(name=name, func=func, description=desc, access=access))

    # Context Tools
    ct = ContextManagementTools()
    context_tools = {
        "query_cognitive_context": (ct.query_cognitive_context, "Queries the internal cognitive state (directives, preferences, current status).", "all"),
        "save_relational_fact": (ct.save_relational_fact, "Persists a specific fact or relationship into the relational memory (Neo4j).", "all"),
        "register_as_program": (ct.register_as_program, "Saves a successful sequence of steps as a 'System Program' (Recipe).", "system"),
        "update_cognitive_context": (ct.update_cognitive_context, "Updates a specific value in the internal cognitive state.", "system"),
        "add_cognitive_note": (ct.add_cognitive_note, "Adds a short metacognitive note to the internal stream of consciousness.", "all"),
        "query_relational_memory": (ct.query_relational_memory, "Retrieves relational memory context from Neo4j based on a query.", "all"),
        "set_directive": (ct.set_directive, "Sets or updates a directive in the persistent persona/rules configuration.", "all"),
        "clear_directives": (ct.clear_directives, "Clears all persona directives, reverting to defaults.", "all"),
        "set_llm_config": (ct.set_llm_config, "Overrides LLM model names or temperature for the session.", "system"),
        "simulate_heavy_task": (ct.simulate_heavy_task, "Delegates a 60-second simulation task to the System Kernel as a background process.", "all"),
        "get_system_processes": (ct.get_system_processes, "Retrieves the current state of all processes managed by the System Kernel.", "all"),
        "list_available_tools": (ct.list_available_tools, "Lists all tools available to the agent, including their descriptions and required permissions.", "all"),
        "describe_tool": (ct.describe_tool, "Returns full usage details for one tool (description, parameters/schema, access, source). Use this when unsure how to call a specific tool.", "all"),
    }
    for name, (func, desc, access) in context_tools.items():
        tb.register(Tool(name=name, func=func, description=desc, access=access))

    # Desktop Tools (Persistent Service)
    dt = DesktopTools()
    
    # Schemas explícitos para arrays (Gemini requiere el campo 'items')
    desktop_run_sequence_schema = {
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "description": "Lista de pasos a ejecutar en secuencia",
                "items": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "description": "Acción: open, focus, type, key, hotkey, save_as, assert_file_exists, wait, screenshot, close, assert_foreground_contains"},
                        "app": {"type": "string", "description": "Nombre de la aplicación (notepad, chrome, etc.)"},
                        "name": {"type": "string", "description": "Nombre de la app para enfocar/interactuar"},
                        "text": {"type": "string", "description": "Texto a escribir"},
                        "key": {"type": "string", "description": "Tecla a presionar (enter, tab, etc.)"},
                        "keys": {"type": "array", "items": {"type": "string"}, "description": "Lista de teclas para hotkey (ej: ['ctrl','s'])"},
                        "seconds": {"type": "number", "description": "Segundos de espera"},
                        "path": {"type": "string", "description": "RUTA COMPLETA para screenshot o save_as (ej: D:\\carpeta\\archivo.txt)"},
                        "wait_dialog": {"type": "number", "description": "Segundos a esperar para que aparezca el diálogo (solo save_as)"},
                        "verify_timeout": {"type": "number", "description": "Timeout de verificación en disco para save_as/assert_file_exists"},
                        "wait_after_enter": {"type": "number", "description": "Espera tras Enter en save_as antes de verificar"},
                        "min_size": {"type": "integer", "description": "Tamaño mínimo esperado del archivo en bytes"}
                    }
                }
            },
            "default_app": {
                "type": "string",
                "description": "App por defecto si los pasos no especifican 'name'"
            },
            "stop_on_error": {
                "type": "boolean",
                "description": "Detener secuencia si un paso falla"
            }
        },
        "required": ["steps"]
    }
    
    desktop_hotkey_schema = {
        "type": "object",
        "properties": {
            "keys": {
                "type": "array",
                "description": "Lista de teclas a presionar simultáneamente (ej: ['ctrl','s'])",
                "items": {"type": "string"}
            },
            "app": {
                "type": "string",
                "description": "Nombre de la aplicación donde presionar el hotkey"
            }
        },
        "required": ["keys"]
    }

    desktop_web_search_schema = {
        "type": "object",
        "properties": {
            "target": {
                "type": "string",
                "description": "Destino web: google | youtube | instagram | facebook"
            },
            "query": {
                "type": "string",
                "description": "Texto de búsqueda o username (ej: 'zapatillas', '@nasa')"
            },
            "browser": {
                "type": "string",
                "description": "Navegador a usar (por defecto chrome)"
            },
            "new_tab": {
                "type": "boolean",
                "description": "Si true, abre nueva pestaña antes de navegar"
            }
        },
        "required": ["target"]
    }
    desktop_web_search_links_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Consulta de búsqueda"},
            "engine": {
                "type": "string",
                "description": "google | duckduckgo | bing | startpage: alias; el SERP real es Startpage HTML, luego RSS Bing si hace falta.",
            },
            "max_results": {"type": "integer", "description": "Máximo de enlaces a devolver (1-20)"},
            "prefer_html_serp": {
                "type": "boolean",
                "description": "Default true: prioriza SERP HTML (mezcla Bing cuando hace falta) y deja el RSS multi-query solo como último recurso. false = comportamiento anterior más agresivo con RSS.",
            },
        },
        "required": ["query"]
    }
    desktop_web_open_result_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "Consulta de búsqueda"},
            "index": {"type": "integer", "description": "Índice 1-based del resultado a abrir"},
            "engine": {"type": "string", "description": "Buscador: google, duckduckgo o bing"},
            "browser": {"type": "string", "description": "Navegador a usar (default chrome)"},
            "new_tab": {"type": "boolean", "description": "Abrir en pestaña nueva si navegador está abierto"}
        },
        "required": ["query"]
    }

    desktop_web_open_url_schema = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "URL completa https://... devuelta por desktop_web_search_links"},
            "browser": {"type": "string", "description": "Navegador (default chrome)"},
            "new_tab": {"type": "boolean", "description": "Abrir en nueva pestaña si el navegador ya está abierto"}
        },
        "required": ["url"]
    }
    
    desktop_tools = {
        "desktop_open": (dt.desktop_open, "Abre una aplicación de escritorio y la MANTIENE ABIERTA persistentemente. Soporta: notepad, chrome, edge, explorer, cmd, powershell, paint, calc, wordpad. La app sigue viva entre turnos de conversación.", "all", None),
        "desktop_run_sequence": (dt.desktop_run_sequence, "Automatización de UI (open, type, hotkey, save_as con path COMPLETO, wait, etc.). Para bajar un archivo que create_document ya subió a la nube usá download_document, NO Chrome+Ctrl+S. save_as solo cuando haya que escribir bytes/UI en una ruta local explícita.", "all", desktop_run_sequence_schema),
        "desktop_type": (dt.desktop_type, "Escribe texto en una app de escritorio abierta. Usa el registro persistente para encontrar la ventana correcta.", "all", None),
        "desktop_hotkey": (dt.desktop_hotkey, "Presiona una combinación de teclas en una app (ej: ctrl+s para guardar, ctrl+z para deshacer).", "all", desktop_hotkey_schema),
        "desktop_list_apps": (dt.desktop_list_apps, "Lista todas las apps de escritorio abiertas y registradas, con su PID, título y estado vivo/cerrado. USAR antes de interactuar con apps para saber qué está disponible.", "all", None),
        "desktop_screenshot": (dt.desktop_screenshot, "Toma una captura de pantalla del escritorio completo.", "all", None),
        "desktop_close": (dt.desktop_close, "Cierra una aplicación registrada por su nombre.", "all", None),
        "desktop_find_program": (dt.desktop_find_program, "Busca un programa en el sistema Windows (registro, PATH, Program Files). Retorna si existe y su ruta completa. USAR antes de intentar abrir un programa desconocido.", "all", None),
        "desktop_web_search": (dt.desktop_web_search, "Navegación web dinámica: construye URLs correctas para google/youtube/instagram/facebook y navega de forma robusta. Si el navegador no está abierto lo abre; si ya está abierto lo reutiliza. Opcionalmente abre nueva pestaña.", "all", desktop_web_search_schema),
        "desktop_web_search_links": (dt.desktop_web_search_links, "Lista resultados (título + URL). Hasta 20. SERP principal: Startpage (google/ddg/bing son alias). Si Startpage no devuelve enlaces, RSS Bing. prefer_html_serp=false amplía RSS legal. Siguiente paso: desktop_web_open_url.", "all", desktop_web_search_links_schema),
        "desktop_web_open_result": (dt.desktop_web_open_result, "Vuelve a buscar y abre un resultado por índice. Si ya tenés la lista, usá desktop_web_open_url para no repetir la búsqueda.", "all", desktop_web_open_result_schema),
        "desktop_web_open_url": (dt.desktop_web_open_url, "Abre una URL en Chrome/Edge del sistema pasando la URL al ejecutable (sin tipear en la barra; evita fallos con teclado ES-LATAM). Ideal después de desktop_web_search_links. Playwright abre Chromium aparte, no tu Chrome habitual.", "all", desktop_web_open_url_schema),
    }
    for name, (func, desc, access, schema) in desktop_tools.items():
        tb.register(Tool(name=name, func=func, description=desc, access=access, input_schema=schema))

    return tb

# Carga automática al importar
_toolbox = register_all_tools()
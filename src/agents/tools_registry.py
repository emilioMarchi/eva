from src.agents.toolbox import Toolbox, Tool
from src.agents.tools.file_tools import FileManagementTools
from src.agents.tools.knowledge_tools import KnowledgeTools
from src.agents.tools.context_tools import ContextManagementTools

def register_all_tools():
    """
    Registra todas las herramientas en la Toolbox unificada.
    """
    tb = Toolbox()
    
    # File Tools
    ft = FileManagementTools()
    tools_map = {
        "upload_document": (ft.upload_document, "Uploads a file from the local filesystem to cloud storage. Use paths relative to the project root.", "user"),
        "list_files_in_folder": (ft.list_files_in_folder, "Lists files in a specific cloud storage folder. Includes metadata such as 'ingestion_status' (processing, completed, failed).", "all"),
        "delete_document": (ft.delete_document, "Deletes a file from cloud storage.", "system"),
        "download_document": (ft.download_document, "Downloads a file from cloud storage to a local directory.", "user"),
        "request_local_file": (ft.request_local_file, "Requests a file from the user's local machine using a search pattern. The client will find the best match and upload it.", "all"),
        "create_document": (ft.create_document, "Creates a new document in cloud storage with provided content.", "user"),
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
    }
    for name, (func, desc, access) in context_tools.items():
        tb.register(Tool(name=name, func=func, description=desc, access=access))

    return tb

# Carga automática al importar
_toolbox = register_all_tools()
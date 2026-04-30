"""
Desktop Tools — Herramientas nativas para automatización de escritorio.

Se comunican con el DesktopService singleton que persiste en memoria
mientras el servidor está corriendo. A diferencia de las herramientas
MCP (stateless), estas mantienen el registro de aplicaciones abiertas
entre turnos de LangGraph.
"""

from typing import Any, Dict, List


class DesktopTools:
    """Wrapper de herramientas nativas para el DesktopService."""

    def __init__(self):
        # Import lazy para no fallar si pyautogui no está disponible en testing
        from src.services.desktop_service import desktop_service
        self._svc = desktop_service

    async def desktop_open(self, app: str, args: str = "") -> Dict[str, Any]:
        """
        Abre una aplicación de escritorio y la registra en el servicio persistente.
        La app queda viva aunque terminen otros turnos de conversación.
        Soporta alias: notepad, chrome, edge, explorer, cmd, powershell, paint, calc.
        También acepta rutas absolutas o nombres de ejecutable.
        """
        return await self._svc.open_app(app, args)

    async def desktop_run_sequence(
        self,
        steps: List[Dict[str, Any]],
        default_app: str = "",
        stop_on_error: bool = True,
    ) -> Dict[str, Any]:
        """
        Ejecuta una secuencia de acciones de escritorio. Las apps abiertas
        PERSISTEN después de que la secuencia termina (el servicio las mantiene vivas).

        Pasos disponibles (lista de dicts):
          {"action":"open",       "app":"notepad"}
          {"action":"focus",      "name":"notepad"}
          {"action":"type",       "text":"hola mundo", "name":"notepad"}
          {"action":"key",        "key":"enter",       "name":"notepad"}
          {"action":"hotkey",     "keys":["ctrl","s"], "name":"notepad"}
          {"action":"save_as",    "path":"D:\\ruta\\completa\\archivo.txt", "name":"notepad"}
          {"action":"assert_file_exists", "path":"D:\\ruta\\completa\\archivo.txt", "min_size":1}
          {"action":"assert_foreground_contains", "text":"youtube", "name":"chrome"}
          {"action":"wait",       "seconds":1.0}
          {"action":"screenshot", "path":"captura.png"}
          {"action":"close",      "name":"notepad"}

        IMPORTANTE: Para guardar archivos, usar "save_as" con la ruta COMPLETA del archivo.
        Ejemplo: {"action":"save_as", "path":"D:\\Emi\\cerebro\\mi-archivo.txt"}

        El campo 'name' en cada paso es opcional si solo hay una app abierta.
        'default_app' se usa cuando ningún paso especifica 'name'.
        """
        return await self._svc.execute_sequence(steps, default_app, stop_on_error)

    async def desktop_type(
        self, text: str, app: str = "", press_enter: bool = False
    ) -> Dict[str, Any]:
        """
        Escribe texto en la ventana activa o en la app especificada.
        Usa el registro del servicio para encontrar la ventana correcta.
        Si 'app' está vacío, usa la última app abierta.
        """
        return await self._svc.type_text(text, name=app, press_enter=press_enter)

    async def desktop_hotkey(
        self, keys: List[str], app: str = ""
    ) -> Dict[str, Any]:
        """
        Presiona una combinación de teclas en la app indicada.
        Ejemplos: keys=["ctrl","s"] para guardar, keys=["ctrl","z"] para deshacer.
        """
        return await self._svc.hotkey(keys, name=app)

    async def desktop_list_apps(self) -> Dict[str, Any]:
        """
        Lista todas las aplicaciones abiertas y registradas en el servicio.
        Muestra nombre, PID, título de ventana y si están vivas.
        Usar antes de interactuar con una app para saber qué está disponible.
        """
        return await self._svc.list_apps()

    async def desktop_screenshot(self, path: str = "desktop_capture.png") -> Dict[str, Any]:
        """
        Toma una captura de pantalla y la guarda en 'path'.
        Útil para verificar el estado visual del escritorio.
        """
        return await self._svc.screenshot(path)

    async def desktop_close(self, app: str) -> Dict[str, Any]:
        """
        Cierra una aplicación registrada por su nombre (ej: 'notepad', 'chrome').
        """
        return await self._svc.close_app(name=app)

    async def desktop_find_program(self, program_name: str) -> Dict[str, Any]:
        """
        Busca un programa en el sistema Windows y retorna su ruta completa.
        
        Busca en:
        1. Aliases predefinidos (notepad, chrome, etc.)
        2. Registro de Windows (App Paths)
        3. PATH del sistema
        4. Ubicaciones comunes (Program Files, etc.)
        
        Retorna información sobre si se encontró y dónde está ubicado.
        Útil para saber si un programa está instalado antes de intentar abrirlo.
        """
        return await self._svc.find_program_path(program_name)

    async def desktop_web_search(
        self,
        target: str,
        query: str = "",
        browser: str = "chrome",
        new_tab: bool = False,
    ) -> Dict[str, Any]:
        """
        Navegación web robusta y dinámica.
        target soportados: google, youtube, instagram, facebook.
        - Si navegador no está abierto: lo abre y navega directo.
        - Si ya está abierto: lo enfoca y navega en pestaña actual.
        - new_tab=True: crea nueva pestaña antes de navegar.
        """
        return await self._svc.web_search(
            target=target,
            query=query,
            browser=browser,
            new_tab=new_tab,
        )

    async def desktop_web_search_links(
        self,
        query: str,
        engine: str = "google",
        max_results: int = 5,
        prefer_html_serp: bool = True,
    ) -> Dict[str, Any]:
        """
        Lista enlaces de resultados (título + URL) para que el agente
        o el usuario elija el correcto antes de abrirlo.
        """
        return await self._svc.web_search_links(
            query=query,
            engine=engine,
            max_results=max_results,
            prefer_html_serp=prefer_html_serp,
        )

    async def desktop_web_open_result(
        self,
        query: str,
        index: int = 1,
        engine: str = "google",
        browser: str = "chrome",
        new_tab: bool = True,
    ) -> Dict[str, Any]:
        """
        Busca enlaces y abre uno por índice (1-based).
        """
        return await self._svc.web_open_result(
            query=query,
            index=index,
            engine=engine,
            browser=browser,
            new_tab=new_tab,
        )

    async def desktop_web_open_url(
        self,
        url: str,
        browser: str = "chrome",
        new_tab: bool = True,
    ) -> Dict[str, Any]:
        """
        Abre una URL ya conocida (ej. devuelta por desktop_web_search_links).
        No vuelve a ejecutar la búsqueda.
        """
        return await self._svc.web_open_url(url=url, browser=browser, new_tab=new_tab)

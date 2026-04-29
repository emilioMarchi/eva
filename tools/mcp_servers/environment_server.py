
import asyncio
import httpx
from datetime import datetime
import pytz
from mcp.server.fastmcp import FastMCP
from typing import Optional

mcp = FastMCP("EnvironmentServer")

# Mapeo de códigos WMO a descripciones en español
WMO_CODES = {
    0: "Cielo despejado",
    1: "Principalmente despejado", 2: "Parcialmente nublado", 3: "Nublado",
    45: "Niebla", 48: "Niebla con escarcha",
    51: "Llovizna ligera", 53: "Llovizna moderada", 55: "Llovizna densa",
    61: "Lluvia ligera", 63: "Lluvia moderada", 65: "Lluvia fuerte",
    71: "Nieve ligera", 73: "Nieve moderada", 75: "Nieve fuerte",
    77: "Granos de nieve",
    80: "Chubascos ligeros", 81: "Chubascos moderados", 82: "Chubascos violentos",
    95: "Tormenta ligera", 96: "Tormenta con granizo ligero", 99: "Tormenta con granizo fuerte"
}

@mcp.tool()
async def get_environment_context(
    include_location: bool = True, 
    include_time: bool = True, 
    include_weather: bool = True
) -> str:
    """
    Obtiene contexto ambiental. 
    Parámetros:
    - include_location: Si se debe incluir la ciudad y país.
    - include_time: Si se debe incluir la hora y fecha local.
    - include_weather: Si se debe incluir el clima actual y pronóstico.
    """
    async with httpx.AsyncClient() as client:
        try:
            # 1. Localización y Zona Horaria (Base necesaria para el tiempo)
            geo_res = await client.get("http://ip-api.com/json/", timeout=10.0)
            geo_data = geo_res.json()
            
            if geo_data.get("status") != "success":
                return "Error: No se pudo determinar la ubicación base."
            
            city = geo_data.get("city")
            timezone_str = geo_data.get("timezone", "UTC")
            lat, lon = geo_data.get("lat"), geo_data.get("lon")

            output_sections = []

            # SECCIÓN: UBICACIÓN
            if include_location:
                output_sections.append(f"📍 Ubicación: {city} ({geo_data.get('regionName')}, {geo_data.get('country')})")

            # SECCIÓN: HORA
            if include_time:
                tz = pytz.timezone(timezone_str)
                now = datetime.now(tz)
                output_sections.append(f"🕒 Hora Local: {now.strftime('%H:%M:%S')} | Fecha: {now.strftime('%d/%m/%Y')}")

            # SECCIÓN: CLIMA
            if include_weather:
                weather_url = (
                    f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                    f"&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m"
                    f"&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
                    f"&timezone={timezone_str.replace('/', '%2F')}"
                )
                weather_res = await client.get(weather_url, timeout=10.0)
                w_data = weather_res.json()
                
                current = w_data.get("current", {})
                desc = WMO_CODES.get(current.get("weather_code"), "Desconocido")
                daily = w_data.get("daily", {})
                
                weather_block = (
                    f"🌡️ Clima: {desc} ({current.get('temperature_2m')}°C, Humedad: {current.get('relative_humidity_2m')}%)\n"
                    f"📅 Pronóstico Hoy: Máx {daily.get('temperature_2m_max', [0])[0]}°C / Mín {daily.get('temperature_2m_min', [0])[0]}°C. "
                    f"Lluvia: {daily.get('precipitation_probability_max', [0])[0]}%"
                )
                output_sections.append(weather_block)

            return "\n".join(output_sections) if output_sections else "No se solicitó ninguna información."
            
        except Exception as e:
            return f"Error en sensores: {str(e)}"

if __name__ == "__main__":
    mcp.run()

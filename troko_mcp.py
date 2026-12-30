import os
import json
import asyncio
import urllib.request
from dotenv import load_dotenv
import websockets

load_dotenv()

MCP_ENDPOINT = os.getenv("XIAOZHI_MCP_ENDPOINT", "")
TAVILY_API_KEY = os.getenv("XIAOZHI_TAVILY_API_KEY", "")


def buscar_en_tavily(query: str) -> str:
    if not TAVILY_API_KEY or TAVILY_API_KEY.startswith("tvly-TU_CLAVE"):
        return "Falta configurar XIAOZHI_TAVILY_API_KEY en el archivo .env"

    url = "https://api.tavily.com/search"
    payload = json.dumps({
        "api_key": TAVILY_API_KEY,
        "query": query,
        "max_results": 3,
        "include_answer": True,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("answer"):
                return data["answer"]
            resultados = [
                f"- {r.get('title', '')}: {r.get('content', '')[:200]}"
                for r in data.get("results", [])
            ]
            return "\n".join(resultados) if resultados else "Sin resultados."
    except Exception as e:
        return f"Error al buscar en Tavily: {e}"


def controlar_domotica(dispositivo: str, accion: str) -> str:
    # Acá después conectamos Home Assistant, python-broadlink o Tuya.
    print(f"[DOMÓTICA] Dispositivo: {dispositivo} | Acción: {accion}")
    return f"Orden enviada: {accion} en {dispositivo}."


TOOLS = [
    {
        "name": "buscar_internet",
        "description": "Busca información actual en internet usando Tavily (noticias, resultados, clima, datos del día).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "La consulta de búsqueda"}
            },
            "required": ["query"],
        },
    },
    {
        "name": "controlar_casa",
        "description": "Controla luces o dispositivos infrarrojos (Broadlink) de la casa.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dispositivo": {"type": "string", "description": "Ej: luz escritorio, aire, tele"},
                "accion": {"type": "string", "description": "Ej: encender, apagar"},
            },
            "required": ["dispositivo", "accion"],
        },
    },
]


async def main():
    if not MCP_ENDPOINT or "TU_TOKEN_AQUI" in MCP_ENDPOINT:
        print("Error: configurá XIAOZHI_MCP_ENDPOINT en tu archivo .env")
        return

    print("[TROKO MCP] Conectando a xiaozhi.me...")
    async with websockets.connect(MCP_ENDPOINT) as ws:
        print("[TROKO MCP] ¡Conectado! Esperando órdenes de Troko...")
        async for raw in ws:
            msg = json.loads(raw)
            method = msg.get("method")
            msg_id = msg.get("id")

            if method == "initialize":
                reply = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "troko-mcp", "version": "1.0.0"},
                    },
                }
                await ws.send(json.dumps(reply))

            elif method == "tools/list":
                reply = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"tools": TOOLS},
                }
                await ws.send(json.dumps(reply))

            elif method == "tools/call":
                params = msg.get("params", {})
                name = params.get("name")
                args = params.get("arguments", {})

                if name == "buscar_internet":
                    texto = buscar_en_tavily(args.get("query", ""))
                elif name == "controlar_casa":
                    texto = controlar_domotica(
                        args.get("dispositivo", ""), args.get("accion", "")
                    )
                else:
                    texto = f"Herramienta desconocida: {name}"

                reply = {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "result": {"content": [{"type": "text", "text": texto}]},
                }
                await ws.send(json.dumps(reply))


if __name__ == "__main__":
    asyncio.run(main())
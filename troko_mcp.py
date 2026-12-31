import os
import json
import asyncio
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from dotenv import load_dotenv
import websockets

try:
    import tinytuya
except ImportError:
    tinytuya = None

load_dotenv()

MCP_ENDPOINT = os.getenv("XIAOZHI_MCP_ENDPOINT", "")
TAVILY_API_KEY = os.getenv("XIAOZHI_TAVILY_API_KEY", "")

# Variables de Tuya Cloud (opcional, se configuran en Render -> Environment)
TUYA_REGION = os.getenv("TUYA_REGION", "us")
TUYA_ACCESS_ID = os.getenv("TUYA_ACCESS_ID", "")
TUYA_ACCESS_SECRET = os.getenv("TUYA_ACCESS_SECRET", "")
TUYA_DEVICE_ID = os.getenv("TUYA_DEVICE_ID", "")


class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Troko MCP OK")

    def log_message(self, format, *args):
        # Evita llenar los logs con peticiones de healthcheck
        return


def iniciar_servidor_http():
    puerto = int(os.getenv("PORT", "10000"))
    server = HTTPServer(("0.0.0.0", puerto), HealthCheckHandler)
    print(f"[TROKO MCP] Servidor HTTP activo en puerto {puerto} (Render OK)")
    server.serve_forever()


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
    if tinytuya is None:
        return "Tuya no está instalado todavía (falta agregar tinytuya a requirements.txt)."
    if not (TUYA_ACCESS_ID and TUYA_ACCESS_SECRET and TUYA_DEVICE_ID):
        return (
            "Faltan configurar TUYA_ACCESS_ID, TUYA_ACCESS_SECRET o "
            "TUYA_DEVICE_ID en las variables de entorno de Render."
        )

    accion_lower = accion.strip().lower()
    encender = any(p in accion_lower for p in ["encend", "prend", "on", "activ"])
    apagar = any(p in accion_lower for p in ["apag", "off", "desactiv"])

    if not encender and not apagar:
        return f"No entendí la acción '{accion}'. Probá decir encender o apagar."

    valor = True if encender else False

    try:
        cloud = tinytuya.Cloud(
            apiRegion=TUYA_REGION,
            apiKey=TUYA_ACCESS_ID,
            apiSecret=TUYA_ACCESS_SECRET,
            apiDeviceID=TUYA_DEVICE_ID,
        )

        # Códigos más comunes en Tuya:
        # 'switch_led' (luces), 'switch_1' (enchufes/interruptores), 'basic_private' (privacidad cámara)
        codigo = "switch_led"
        if "cam" in dispositivo.lower() or "cám" in dispositivo.lower():
            codigo = "basic_private"
            valor = not encender  # En cámaras Tuya, privacidad True = cámara apagada

        comandos = {"commands": [{"code": codigo, "value": valor}]}
        res = cloud.sendcommand(TUYA_DEVICE_ID, comandos)
        print(f"[TUYA] Respuesta para {dispositivo} ({codigo}={valor}): {res}")

        if res.get("success"):
            estado_txt = "encendido/activado" if encender else "apagado/desactivado"
            return f"Listo, {dispositivo} {estado_txt} correctamente."
        return f"Tuya devolvió un error: {res.get('msg', res)}"
    except Exception as e:
        return f"Error al comunicarse con Tuya Cloud: {e}"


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
        "description": "Controla luces, enchufes o la cámara Tuya de la casa.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dispositivo": {"type": "string", "description": "Ej: luz escritorio, camara, enchufe"},
                "accion": {"type": "string", "description": "Ej: encender, apagar"},
            },
            "required": ["dispositivo", "accion"],
        },
    },
]


async def main():
    # Inicia el mini servidor HTTP en segundo plano para que Render detecte el puerto abierto
    threading.Thread(target=iniciar_servidor_http, daemon=True).start()

    if not MCP_ENDPOINT or "TU_TOKEN_AQUI" in MCP_ENDPOINT:
        print("Error: configurá XIAOZHI_MCP_ENDPOINT en tus variables de entorno.")
        return

    while True:
        try:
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
        except Exception as e:
            print(f"[TROKO MCP] Conexión perdida ({e}). Reintentando en 5s...")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
import os
import requests
from flask import Flask, jsonify, request

app = Flask(__name__)
app.logger.manager.getLogger('werkzeug').disabled = True

CENTRAL = os.getenv("CENTRAL_URL", "http://127.0.0.1:8081").rstrip("/")

app.config["MAX_CONTENT_LENGTH"] = 16 * 1024


def consultar(recurso, datos=None):
    ip_cliente = request.headers.get("X-Forwarded-For", request.remote_addr).split(",")[0].strip()
    try:
        respuesta = requests.request(
            "GET" if datos is None else "POST",
            f"{CENTRAL}/internal/{recurso}",
            json=datos,
            headers={"X-Forwarded-For": ip_cliente},
            timeout=(1, 3),
        )
        return jsonify(respuesta.json()), respuesta.status_code
    except requests.Timeout:
        return jsonify(msg="WM_Central ha tardado demasiado en responder"), 504
    except (requests.RequestException, ValueError):
        return jsonify(msg="WM_Central no está disponible"), 503


@app.get("/api/stations")
def estaciones():
    return consultar("stations")


@app.get("/api/operators")
def operarios():
    return consultar("operators")


@app.get("/api/irrigations")
def riegos_en_curso():
    return consultar("irrigations")


@app.get("/api/weather")
def clima():
    return consultar("weather")

@app.get("/api/errors")
def errores():
    return consultar("errors")

@app.get("/api/audit")
def auditoria():
    return consultar("audit")

@app.get("/api/events")
def eventos():
    return consultar("audit")

@app.post("/api/action")
@app.post("/api/weather/alert")
def enviar():
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not isinstance(datos.get("ws_id"), str) or not datos["ws_id"].strip():
        return jsonify(msg="Se requiere un objeto JSON con ws_id"), 400
    if request.path == "/api/action":
        return consultar("action", datos)
    if not isinstance(datos.get("alert"), bool):
        return jsonify(msg="alert debe ser true o false"), 400
    return consultar("weather/alert", datos)


if __name__ == "__main__":
    puerto = int(os.getenv("PORT") or os.getenv("API_PORT", 8080))
    app.run(host="0.0.0.0", port=puerto, use_reloader=False, debug=False)
import sys
import os
import secrets
import requests
from flask import Flask, request, jsonify

try:
    import database
except ImportError:
    from WM_Central import database

app = Flask(__name__)
CENTRAL_URL = os.environ.get("CENTRAL_URL")


def ip_cliente():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "desconocida").split(",")[0].strip()


@app.route('/api/registry', methods=['POST', 'PUT'])
def registrar_ws():
    datos = request.get_json(silent=True)
    ip_origen = ip_cliente()
    if not datos or 'ws_id' not in datos or 'location' not in datos:
        if not CENTRAL_URL:
            database.registrarAuditoria(actor="DESCONOCIDO", ip_address=ip_origen, event_type="REGISTRY_FAIL", description="Intento de registro con invalidez")
        return jsonify({"error": "Se requieren los campos 'ws_id' y 'location'"}), 400

    ws_id = datos['ws_id'].strip()
    location = datos['location'].strip()
    auth_token = secrets.token_hex(16)
    ttl = int(datos.get('ttl_minutes', 30))

    if CENTRAL_URL:
        try:
            r = requests.post(
                f"{CENTRAL_URL}/internal/registry/alta",
                json={"ws_id": ws_id, "location": location, "auth_token": auth_token, "ttl_minutes": ttl, "ip_address": ip_origen},
                timeout=5
            )
            if r.status_code != 201:
                return jsonify({"error": "Error interno al registrar"}), 500
            expira = r.json().get("expira")
        except Exception as e:
            return jsonify({"error": f"No se pudo contactar con Central: {e}"}), 502
    else:
        expira = database.altaRegistroEstacion(ws_id, location, auth_token, ttl)
        if expira:
            database.registrarAuditoria(actor=ws_id, ip_address=ip_origen, event_type="REGISTRY_SUCCESS", description=f"Estación {ws_id} dada de alta en '{location}' por HTTPS.")

    if expira:
        print(f"[REGISTRY] Estación {ws_id} registrada exitosamente en '{location}' con token emitido.")
        return jsonify({
            "status": "REGISTERED",
            "ws_id": ws_id,
            "location": location,
            "auth_token": auth_token,
            "token_expiration": expira,
            "msg": f"Estación {ws_id} registrada correctamente (caduca: {expira})"
        }), 201
    return jsonify({"error": "Error interno al registrar"}), 500


@app.route('/api/registry/<ws_id>', methods=['DELETE'])
def dar_baja_ws(ws_id):
    ws_id = ws_id.strip()
    ip_origen = ip_cliente()
    if CENTRAL_URL:
        try:
            r = requests.delete(f"{CENTRAL_URL}/internal/registry/baja/{ws_id}", json={"ip_address": ip_origen}, timeout=5)
            exito = (r.status_code == 200)
        except Exception as e:
            return jsonify({"error": f"No se pudo contactar con Central: {e}"}), 502
    else:
        exito = database.bajaRegistroEstacion(ws_id)
        if exito:
            database.registrarAuditoria(actor=ws_id, ip_address=ip_origen, event_type="UNREGISTRY_SUCCESS", description=f"Estación {ws_id} dada de baja del sistema")
        else:
            database.registrarAuditoria(actor=ws_id, ip_address=ip_origen, event_type="UNREGISTRY_FAIL", description=f"Intento fallido de baja, estación {ws_id} no encontrada")

    if exito:
        print(f"[REGISTRY] Baja exitosa: {ws_id}")
        return jsonify({"status": "UNREGISTERED", "ws_id": ws_id, "msg": f"Estación {ws_id} dada de baja correctamente"}), 200
    return jsonify({"error": f"Estación {ws_id} no encontrada"}), 404


@app.route('/api/registry/<ws_id>', methods=['GET'])
def consultar_ws(ws_id):
    ws_id = ws_id.strip()
    if CENTRAL_URL:
        try:
            r = requests.get(f"{CENTRAL_URL}/internal/registry/consulta/{ws_id}", timeout=5)
            return jsonify(r.json()), r.status_code
        except Exception as e:
            return jsonify({"error": f"No se pudo contactar con Central: {e}"}), 502

    estacion = database.obtenerEstacion(ws_id)
    if not estacion:
        return jsonify({"registered": False, "error": f"Estación {ws_id} no encontrada"}), 404
    return jsonify({"ws_id": estacion[0], "location": estacion[1], "status": estacion[2], "registered": bool(estacion[6])}), 200


if __name__ == '__main__':
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 5001))
    if not CENTRAL_URL:
        database.iniciarBD()
    if os.environ.get("RAILWAY_ENVIRONMENT"):
        print(f"[REGISTRY] Iniciando en modo Railway detrás de proxy HTTPS en puerto {puerto}...")
        app.run(host='0.0.0.0', port=puerto)
    else:
        cert_file = "cert.pem"
        key_file = "key.pem"
        ssl_ctx = (cert_file, key_file) if os.path.exists(cert_file) and os.path.exists(key_file) else 'adhoc'
        app.run(host='0.0.0.0', port=puerto, ssl_context=ssl_ctx)
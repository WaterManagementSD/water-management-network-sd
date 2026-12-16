import sys
import os
import secrets
from flask import Flask, request, jsonify

try:
    import database
except ImportError:
    from WM_Central import database

app = Flask(__name__)

@app.route('/api/registry', methods=['POST', 'PUT'])
def registrar_ws():
    datos = request.get_json(silent=True)
    if not datos or 'ws_id' not in datos or 'location' not in datos:
        database.registrarAuditoria(actor="DESCONOCIDO", ip_address=request.remote_addr, event_type="REGISTRY_FAIL", description="Intento de registro con invalidez")
        return jsonify({"error": "Se requieren los campos 'ws_id' y 'location'"}), 400
    ws_id = datos['ws_id'].strip()
    location = datos['location'].strip()
    auth_token = secrets.token_hex(16)
    ttl = int(datos.get('ttl_minutes', 30))
    expira = database.altaRegistroEstacion(ws_id, location, auth_token, ttl)
    if expira:
        database.registrarAuditoria(actor=ws_id, ip_address=request.remote_addr, event_type="REGISTRY_SUCCESS", description=f"Estación {ws_id} dada de alta en '{location}' por HTTPS.")
        print(f"[REGISTRY] Estación {ws_id} registrada exitosamente en '{location}' con token emitido.")
        return jsonify({"status": "REGISTERED", "ws_id": ws_id, "location": location, "auth_token": auth_token, "token_expiration": expira, "msg": f"Estación {ws_id} registrada correctamente (caduca: {expira})"}), 201
    else:
        return jsonify({"error": "Error interno al registrar"}), 500

@app.route('/api/registry/<ws_id>', methods=['DELETE'])
def dar_baja_ws(ws_id):
    ws_id = ws_id.strip()
    exito = database.bajaRegistroEstacion(ws_id)
    if exito:
        database.registrarAuditoria(actor=ws_id, ip_address=request.remote_addr, event_type="UNREGISTRY_SUCCESS", description=f"Estación {ws_id} dada de baja del sistema")
        print(f"[REGISTRY] Baja exitosa: {ws_id}")
        return jsonify({"status": "UNREGISTERED", "ws_id": ws_id, "msg": f"Estación {ws_id} dada de baja correctamente"}), 200
    else:
        database.registrarAuditoria(actor=ws_id, ip_address=request.remote_addr, event_type="UNREGISTRY_FAIL", description=f"Intento fallido de baja, estación {ws_id} no encontrada")
        return jsonify({"error": f"Estación {ws_id} no encontrada"}), 404


@app.route('/api/registry/<ws_id>', methods=['GET'])
def consultar_ws(ws_id):
    estacion = database.obtenerEstacion(ws_id.strip())
    if not estacion:
         return jsonify({"registered": False, "error": f"Estación {ws_id} no encontrada"}), 404
    return jsonify({"ws_id": estacion[0], "location": estacion[1], "status": estacion[2], "registered": bool(estacion[6])}), 200

if __name__ == '__main__':
    puerto = int(sys.argv[1]) if len(sys.argv) > 1 else 5001
    database.iniciarBD()
    cert_file = "cert.pem"
    key_file = "key.pem"
    if os.path.exists(cert_file) and os.path.exists(key_file):
        print(f"[REGISTRY] Iniciando servidor HTTPS seguro en el puerto {puerto} con certificados propios...")
        app.run(host='0.0.0.0', port=puerto, ssl_context=(cert_file, key_file))
    else:
        print(f"[REGISTRY] Certificados no encontrados. Iniciando servidor HTTPS con certificado adhoc en el puerto {puerto}...")
        app.run(host='0.0.0.0', port=puerto, ssl_context='adhoc')



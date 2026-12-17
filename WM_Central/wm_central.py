import sys
import os
import ssl
import socket
import threading
import time
import json
import database
import protocol
import crypto_utils
from confluent_kafka import Producer, Consumer, KafkaException, KafkaError
from confluent_kafka.admin import AdminClient, NewTopic
from flask import Flask, jsonify, request
import logging

central_instance = None
log = logging.getLogger('werkzeug')
log.setLevel(logging.ERROR)
app = Flask(__name__)

def obtener_ip_http():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "desconocida").split(",")[0].strip()

@app.route('/internal/action', methods=['POST'])
def handle_action():
    datos = request.get_json(silent=True) or {}
    
    ws_id = datos.get("ws_id")
    action = datos.get("action")
    ip_origen = obtener_ip_http()
    if action == "START":
        duracion = int(datos.get("duration", 60))
        caudal = float(datos.get("flow", 10.0))
        central_instance.forzar_inicio_riego(ws_id, "WEB_ADMIN", duracion, caudal, ip_origen)
        msg = f"Riego iniciado en {ws_id} por {duracion} segundos."
    elif action == "STOP":
        central_instance.forzar_bloqueo_estacion(ws_id, ip_origen)
        msg = f"Riego detenido y estación {ws_id} bloqueada."
    elif action == "ACTIVATE":
        central_instance.forzar_activación_estacion(ws_id, ip_origen)
        msg = f"Estación {ws_id} activada."
    elif action == "SET_FLOW":
        flowNuevo = float(datos.get("flow", 10.0))
        central_instance.enviar_orden_a_estacion(ws_id, "SET_FLOW", flow=flowNuevo)
        database.registrarAuditoria("WEB_ADMIN", ip_origen, "SET_FLOW", f"Caudal ajustado en {ws_id} a {flowNuevo} L/min")
        msg = f"Orden enviada: Caudal ajustado en {ws_id} a {flowNuevo} L/min."
    elif action == "REVOKE_KEY":
        msg = central_instance.revocar_clave_estacion(ws_id, ip_origen)
    elif action == "DELETE":
        ok, msg = central_instance.eliminar_estacion(ws_id, ip_origen)
        if not ok:
            return jsonify({"msg": msg}), 400
    else:
        return jsonify({"msg": "Acción desconocida"}), 400
    return jsonify({"msg": msg})


@app.route('/internal/stations', methods=['GET'])
def get_stations():
    estacionesBD = database.obtenerEstaciones()
    estaciones = []
    with central_instance.lock_clima:
        clima_copia = dict(central_instance.clima_estaciones)

    for ws in estacionesBD:
        token_bd = ws[7]
        token_enmascarado = (
            f"{token_bd[:4]}****{token_bd[-4:]}"
            if token_bd and len(token_bd) >= 8
            else ("****" if token_bd else None)
        )
        estaciones.append({
            "id": ws[0],
            "location": ws[1],
            "status": ws[2],
            "flow": ws[3],
            "accumulated_volume": ws[4],
            "operator": ws[5],
            "registered": bool(ws[6]),
            "active": bool(ws[9]),
            "token": token_enmascarado,
            "token_status": "Activo" if ws[7] else "Sin token",
            "token_expiration": ws[8],
            "weather": clima_copia.get(ws[0])
        })
    return jsonify(estaciones)

@app.route('/internal/operators', methods=['GET'])
def get_operators():
    operarios = []
    for ws in database.obtenerEstaciones():
        if ws[5] and ws[2] == "WATERING":
            operarios.append({
                "id": ws[5],
                "operator_id": ws[5],
                "status": "WATERING",
                "ws_id": ws[0],
                "location": ws[1],
                "flow": ws[3]
            })
    return jsonify(operarios)

@app.route('/internal/irrigations', methods=['GET'])
def get_irrigations():
    riegos = []
    for ws in database.obtenerEstaciones():
        if ws[2] == "WATERING":
            riegos.append({
                "id": ws[0],
                "location": ws[1],
                "flow": ws[3],
                "operator": ws[5]
            })

    return jsonify(riegos)

@app.route('/internal/weather', methods=['GET'])
def get_weather():
    with central_instance.lock_clima:
        return jsonify(central_instance.clima_estaciones)
    
@app.route('/internal/weather/alert', methods=['POST'])
def post_weather_alert():
    datos = request.get_json(silent=True) or {}
    ws_id = datos.get("ws_id")
    if not ws_id:
        return jsonify({"msg": "Falta ws_id"}), 400

    city = datos.get("city", "")
    temp_c = float(datos.get("temp_c", 20.0))
    condition = datos.get("condition", "Despejado")
    alert = bool(datos.get("alert", False))
    ip_origen = obtener_ip_http()

    ok, msg = central_instance.procesar_clima_estacion(ws_id, city, temp_c, condition, alert, ip_origen)
    if not ok:
        return jsonify({"msg": msg}), 404
    return jsonify({"msg": msg}), 200


@app.route('/internal/registry/alta', methods=['POST'])
def internal_registry_alta():
    datos = request.get_json(silent=True) or {}
    ws_id = datos.get('ws_id')
    location = datos.get('location')
    auth_token = datos.get('auth_token')
    ttl = int(datos.get('ttl_minutes', 30))
    ip_origen = datos.get('ip_address', request.remote_addr)

    expira = database.altaRegistroEstacion(ws_id, location, auth_token, ttl)
    if expira:
        database.registrarAuditoria(
            actor=ws_id,
            ip_address=ip_origen,
            event_type="REGISTRY_SUCCESS",
            description=f"Estación {ws_id} dada de alta en '{location}' por HTTPS."
        )
        return jsonify({"expira": expira}), 201
    return jsonify({"error": "Error interno al registrar"}), 500


@app.route('/internal/registry/baja/<ws_id>', methods=['DELETE'])
def internal_registry_baja(ws_id):
    datos = request.get_json(silent=True) or {}
    ip_origen = datos.get('ip_address', request.remote_addr)
    exito = database.bajaRegistroEstacion(ws_id)
    if exito:
        database.registrarAuditoria(
            actor=ws_id,
            ip_address=ip_origen,
            event_type="UNREGISTRY_SUCCESS",
            description=f"Estación {ws_id} dada de baja del sistema"
        )
        return jsonify({"ok": True}), 200
    database.registrarAuditoria(
        actor=ws_id,
        ip_address=ip_origen,
        event_type="UNREGISTRY_FAIL",
        description=f"Intento fallido de baja, estación {ws_id} no encontrada"
    )
    return jsonify({"ok": False}), 404


@app.route('/internal/registry/consulta/<ws_id>', methods=['GET'])
def internal_registry_consulta(ws_id):
    estacion = database.obtenerEstacion(ws_id)
    if not estacion:
        return jsonify({"registered": False, "error": f"Estación {ws_id} no encontrada"}), 404
    return jsonify({
        "ws_id": estacion[0],
        "location": estacion[1],
        "status": estacion[2],
        "registered": bool(estacion[6])
    }), 200

@app.route('/internal/errors', methods=['GET'])
def get_errors():
    with central_instance.lock_errores:
        return jsonify(list(central_instance.errores_activos))

@app.route('/internal/audit', methods=['GET'])
def get_audit():
    logs = database.obtenerAuditoria(50)
    return jsonify([
        {"id": l[0], "timestamp": l[1], "actor": l[2], "ip": l[3], "event_type": l[4], "description": l[5]} for l in logs
    ])

def iniciar_http_interno(puerto=8081):
    app.run(host='0.0.0.0', port=puerto, debug=False, use_reloader=False)


class WM_Central:
    def __init__(self, socket_port, broker_address):
        self.socket_port = socket_port
        self.broker_address = broker_address
        self.server_socket = None
        self.running = False
        self.producer = None

        self.lock_clima = threading.Lock()
        self.bloqueo_climatico_pendiente = set() 
        self.bloqueadas_por_clima = set()        
        self.clima_estaciones = {}
        self.errores_activos = []
        self.ultimo_stop_ts = {}
        self.hilo_peticiones = None
        self.hilo_telemetria = None
        self.lock_errores = threading.Lock()
        self.ip_estaciones = {}

    def registrar_error_sistema(self, mensaje_error: str):
        print(f"[ALERTA SISTEMA] {mensaje_error}")
        entrada = {"timestamp": time.strftime("%H:%M:%S"), "message": mensaje_error}
        with self.lock_errores:
            if not any(e["message"] == mensaje_error for e in self.errores_activos):
                self.errores_activos.insert(0, entrada)
                self.errores_activos = self.errores_activos[:20]
                database.registrarAuditoria("CENTRAL", "127.0.0.1", "SYSTEM_ERROR", mensaje_error)

    def limpiar_error_ws(self, ws_id: str, texto: str = None):
        with self.lock_errores:
            if texto:
                self.errores_activos = [
                    e for e in self.errores_activos
                    if not (f"WS {ws_id}" in e["message"] and texto in e["message"])
                ]
            else:
                self.errores_activos = [
                    e for e in self.errores_activos
                    if f"WS {ws_id}" not in e["message"]
                ]
    def iniciar(self):
        self.running = True
        database.iniciarBD()
        database.registrarAuditoria("CENTRAL", "127.0.0.1", "SYSTEM_START", "Servidor WM_Central iniciado.")
        print(f"[CENTRAL] Base de datos inicializada")
        self.configurar_productor()
        threading.Thread(target=self.escuchar_sockets, daemon=True).start()
        self.hilo_peticiones = threading.Thread(target=self.consumir_peticiones, daemon=True)
        self.hilo_telemetria = threading.Thread(target=self.consumir_telemetria, daemon=True)
        self.hilo_peticiones.start()
        self.hilo_telemetria.start()
        threading.Thread(target=iniciar_http_interno, daemon=True).start()
        print("[CENTRAL] API interna activa en http://0.0.0.0:8081")
        self.menu_administracion()
        
    def menu_administracion(self):
        time.sleep(1)
        while self.running:
            try:
                print("\n--- MENÚ CENTRAL (Seguridad y Control) ---")
                print("1. Listar estaciones y estado de seguridad")
                print("2. Revocar / Restaurar clave simétrica de una WS")
                print("3. Ver últimos eventos de auditoría")
                print("4. Salir")
                op = input("Selecciona opción: ").strip()
                if op == "1":
                    for ws in database.obtenerEstaciones():
                        clave_st = "ACTIVA" if ws[9] else "SIN CLAVE"
                        print(f" - {ws[0]} | Ciudad: {ws[1]} | Estado: {ws[2]} | Reg: {bool(ws[6])} | Clave: {clave_st}")
                elif op == "2":
                    ws_id = input("Introduce el ID de la WS a revocar (ej. WS-01): ").strip()
                    print(self.revocar_clave_estacion(ws_id, "CONSOLA_CENTRAL"))
                elif op == "3":
                    for l in database.obtenerAuditoria(10):
                        print(f"[{l[1]}] ({l[2]} @ {l[3]}) {l[4]}: {l[5]}")
                elif op == "4":
                    self.running = False
            except KeyboardInterrupt:
                print("[CENTRAL] Apagando servidor central...")
                self.running = False
            except EOFError:
                print("[CENTRAL] Sin consola interactiva (modo nube). Servidor activo en segundo plano.")
                while self.running:
                    time.sleep(1)
        if self.server_socket:
            self.server_socket.close()
        if self.producer:
            self.producer.flush()

        if self.hilo_peticiones:
            self.hilo_peticiones.join(timeout=2.0)
        if self.hilo_telemetria:
            self.hilo_telemetria.join(timeout=2.0)

    def revocar_clave_estacion(self, ws_id: str, origen: str):
        estacion = database.obtenerEstacion(ws_id)
        if not estacion:
            return f"No se encontró la estación {ws_id}"
        self.enviar_orden_a_estacion(ws_id, "STOP")
        database.revocarClaveSimetrica(ws_id)
        database.registrarAuditoria(ws_id, origen, "KEY_REVOKED", f"Clave simétrica revocada para {ws_id}. Estación fuera de servicio")
        self.registrar_error_sistema(f"WS {ws_id} no disponible. WS fuera de servicio (Clave revocada)")
        return f"Clave de {ws_id} revocada. Estación marcada como OUT_OF_SERVICE"

    def eliminar_estacion(self, ws_id: str, origen: str):
        estacion = database.obtenerEstacion(ws_id)
        if not estacion:
            return False, f"Estación {ws_id} no encontrada."
        if estacion[2] != "DISCONNECTED":
            return False, f"Solo se puede eliminar {ws_id} si está DISCONNECTED (estado actual: {estacion[2]})."
        exito = database.bajaRegistroEstacion(ws_id)
        if exito:
            with self.lock_clima:
                self.clima_estaciones.pop(ws_id, None)
                self.bloqueadas_por_clima.discard(ws_id)
                self.bloqueo_climatico_pendiente.discard(ws_id)
            self.limpiar_error_ws(ws_id)
            database.registrarAuditoria(ws_id, origen, "WS_DELETED", f"Estación {ws_id} eliminada desde el panel web.")
            return True, f"Estación {ws_id} eliminada de la base de datos."
        return False, f"No se pudo eliminar la estación {ws_id}."
    
    def escuchar_sockets(self):
        raw_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        raw_socket.bind(('', self.socket_port))
        raw_socket.listen(20)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        if os.path.exists("cert.pem") and os.path.exists("key.pem"):
            context.load_cert_chain(certfile="cert.pem", keyfile="key.pem")
            print(f"[CENTRAL] Escuchando conexiones SSL seguras en el puerto {self.socket_port}...")
        else:    
            print(f"[CENTRAL] ADVERTENCIA: Sin certificados SSL. Escuchando en claro en el puerto {self.socket_port}...")
            context = None
        self.server_socket = raw_socket
        while self.running:
            try:
                client_socket, addr = self.server_socket.accept()
                if context:
                    try:
                        client_socket = context.wrap_socket(client_socket, server_side=True)
                    except ssl.SSLError as e:
                        print(f"[CENTRAL] Error handshake SSL con {addr}: {e}")
                        client_socket.close()
                        continue
                print(f"[CENTRAL] Conexión segura entrante desde {addr}")
                threading.Thread(target=self.manejar_estacion, args=(client_socket, addr), daemon=True).start()
            except Exception as e:
                if self.running:
                    print(f"[CENTRAL] Error al aceptar conexión: {e}")
                break

    def manejar_estacion(self, client_socket, addr):
        ws_id = None
        ip_cliente = addr[0]
        try:
            while self.running:
                datos = client_socket.recv(1024)
                if not datos:
                    print(f"[CENTRAL] La estación en {addr} se ha desconectado.")
                    break

                mensaje = protocol.extraerMensaje(datos)
                if mensaje is None:
                    print(f"[CENTRAL] Mensaje corrupto (LRC inválido) desde {addr}. Enviando NACK.")
                    client_socket.sendall(protocol.NACK)
                    continue

                client_socket.sendall(protocol.ACK)
                print(f"[CENTRAL] Mensaje recibido de {addr}: {mensaje}")

                respuesta, id_detectado = self.procesar_mensaje(mensaje, addr[0])
                if id_detectado:
                    ws_id = id_detectado

                if respuesta:
                    trama_respuesta = protocol.empaquetarCadena(respuesta)
                    client_socket.sendall(trama_respuesta)

        except (ConnectionResetError, BrokenPipeError, ssl.SSLError):
            print(f"[CENTRAL] Conexión perdida con {addr}.")
        except Exception as e:
            print(f"[CENTRAL] Error con la estación {addr}: {e}")
        finally:
            if ws_id:
                database.actualizarEstado(ws_id, "DISCONNECTED")
                database.registrarAuditoria(ws_id, ip_cliente, "WS_DISCONNECTED", f"Estación {ws_id} desconectada")
                print(f"[CENTRAL] Estación {ws_id} marcada como DISCONNECTED en la BD.")
            client_socket.close()
        
    def procesar_mensaje(self, mensaje: str, ip_cliente: str):
        partesMensaje = mensaje.split(protocol.SEP)
        comando = partesMensaje[0]

        if comando == "AUTH" and len(partesMensaje) >= 3:
            ws_id = partesMensaje[1]
            token = partesMensaje[2]
            valido, motivo = database.validarCredencialesWS(ws_id, token)
            if not valido:
                database.registrarAuditoria(ws_id, ip_cliente, "AUTH_FAILED", f"Autenticación denegada para {ws_id}: {motivo}")
                self.registrar_error_sistema(f"Autenticación fallida de WS {ws_id}: {motivo}")
                return f"AUTH_DENIED{protocol.SEP}{motivo}", None
            estacion = database.obtenerEstacion(ws_id)
            clave_simetrica = estacion[9] if (estacion and estacion[9]) else crypto_utils.generar_clave_simetrica()
            database.guardarClaveSimetrica(ws_id, clave_simetrica)
            with self.lock_clima:
                if ws_id in self.bloqueadas_por_clima or (estacion and estacion[10] == 1):
                    self.bloqueadas_por_clima.add(ws_id)
                    database.actualizarEstado(ws_id, "OUT_OF_SERVICE")
            self.limpiar_error_ws(ws_id)
            database.registrarAuditoria(ws_id, ip_cliente, "AUTH_SUCCESS", f"Estación {ws_id} autenticada. Clave simétrica asignada")
            print(f"[CENTRAL] Estación '{ws_id}' autenticada. Clave simétrica enviada")
            self.ip_estaciones[ws_id] = ip_cliente
            return f"AUTH_OK{protocol.SEP}{clave_simetrica}", ws_id
        
        elif comando == "LEAK" and len(partesMensaje) >= 2:
            ws_id = partesMensaje[1]
            estacion = database.obtenerEstacion(ws_id)
            if estacion and estacion[2] == "WATERING":
                op_actual = estacion[5]
                vol_actual = estacion[4] or 0
                database.finalizarRiegoEstacion(ws_id, status="LEAK")
                if op_actual and self.producer:
                    resumen = {
                        "operator_id": op_actual,
                        "ws_id": ws_id,
                        "status": "FINISHED",
                        "msg": f"Riego interrumpido por avería en {ws_id}. Volumen: {vol_actual} L."
                    }
                    self.producer.produce('wm-responses', value=json.dumps(resumen).encode('utf-8'), callback=self.delivery_report)
                    self.producer.poll(0)
            else:
                database.actualizarEstado(ws_id, "LEAK")
            database.registrarAuditoria(ws_id, ip_cliente, "LEAK_DETECTED", f"Fuga detectada en {ws_id}")
            self.registrar_error_sistema(f"WS {ws_id} no disponible. Fuga detectada")
            return f"ACK_LEAK{protocol.SEP}{ws_id}", ws_id
        
        elif comando == "OK" and len(partesMensaje) >= 2:
            ws_id = partesMensaje[1]
            estacion = database.obtenerEstacion(ws_id)
            with self.lock_clima:
                bloqueada_clima = ws_id in self.bloqueadas_por_clima
            if estacion and estacion[9] and not bloqueada_clima and estacion[2] in ("LEAK", "DISCONNECTED"):
                database.actualizarEstado(ws_id, "AVAILABLE")
                self.limpiar_error_ws(ws_id)
                database.registrarAuditoria(ws_id, ip_cliente, "WS_RECOVERED", f"Avería resuelta en {ws_id}. Estado -> AVAILABLE")
            return f"ACK_OK{protocol.SEP}{ws_id}", ws_id
        else:
            return "ERROR#COMANDO_DESCONOCIDO", None

    def descifrar_de_ws(self, sobre_kafka: dict) -> dict | None:
        ws_id = sobre_kafka.get("ws_id")
        payload_cifrado = sobre_kafka.get("encrypted_payload")
        if not ws_id or not payload_cifrado:
            return None
        clave = database.obtenerClaveSimetrica(ws_id)
        if not clave:
            self.registrar_error_sistema(f"WS {ws_id} no disponible. WS fuera de servicio (Sin clave activa)")
            return None
        texto = crypto_utils.descifrar_mensaje(payload_cifrado, clave)
        if texto is None:
            msg_error = f"Imposible conectar con WS {ws_id}. Mensajes no comprensibles"
            self.registrar_error_sistema(msg_error)
            ip_ws = self.ip_estaciones.get(ws_id, "KAFKA")
            database.registrarAuditoria(ws_id, ip_ws, "DECRYPT_ERROR", msg_error)
            return None
        self.limpiar_error_ws(ws_id, "Mensajes no comprensibles")
        self.limpiar_error_ws(ws_id, "Sin clave activa")
        return json.loads(texto)

    def configurar_productor(self):
        try:
            admin = AdminClient({'bootstrap.servers': self.broker_address})
            topics = [NewTopic(t, num_partitions=1, replication_factor=1) for t in ['wm-requests', 'wm-responses', 'wm-orders', 'wm-telemetry', 'wm-telemetry-fo']]
            fs = admin.create_topics(topics)
            for topic, f in fs.items():
                try:
                    f.result()
                    print(f"[CENTRAL] Tópico '{topic}' creado en Kafka.")
                except Exception as e:
                    print(f"[CENTRAL] Tópico '{topic}' listo ({e}).")
            self.producer = Producer({'bootstrap.servers': self.broker_address})
            print(f"[CENTRAL] Productor Kafka conectado a {self.broker_address}")
        except Exception as e:
            print(f"[CENTRAL] Error conectando Productor Kafka: {e}")
            sys.exit(1)

    def delivery_report(self, err, msg):
        if err is not None:
            print(f"Message delivery failed: {err}")
        else:
            print(f"Message delivered to {msg.topic()} [{msg.partition()}]")

    def consumir_peticiones(self):
        consumer = Consumer({
            'bootstrap.servers': self.broker_address,
            'group.id': 'central-requests-group',
            'auto.offset.reset': 'latest',
            'enable.auto.commit': True,
            'session.timeout.ms': 6000,
            'heartbeat.interval.ms': 2000
        })
        consumer.subscribe(['wm-requests'])
        try:
            while self.running:
                msg = consumer.poll(timeout=0.5)
                if msg is None:
                    continue
                if msg.error():
                    if msg.error().code() in (KafkaError._PARTITION_EOF, KafkaError.UNKNOWN_TOPIC_OR_PART):
                        time.sleep(1)
                        continue
                    print(f"[CENTRAL] Error Kafka en consumir_peticiones: {msg.error()}")
                    time.sleep(1)
                    continue
                else:
                    raw_data = json.loads(msg.value().decode('utf-8'))
                    if "encrypted_payload" in raw_data:
                        datos = self.descifrar_de_ws(raw_data)
                        if datos is None:
                            continue
                    else:
                        datos = raw_data
                    
                    accion = datos.get("action", "REQUEST")
                    ws_id = datos.get("ws_id")
                    operator_id = datos.get("operator_id")
                    
                    if accion == "REQUEST":
                        duracion = datos.get("duration", 60)
                        caudal = datos.get("flow", 10.0)
                        ip_origen = datos.get("ip") or self.ip_estaciones.get(ws_id, "KAFKA_FO")
                        database.registrarAuditoria(operator_id, ip_origen, "WATER_REQUEST", f"Operario {operator_id} solicita riego en {ws_id} ({duracion}s, {caudal}L/min)")
                        self.manejar_peticion_riego(operator_id, ws_id, duracion, caudal, ip_origen)
                    elif accion == "LIST":
                        estacionesBD = database.obtenerEstaciones()
                        lista = [{"id": ws[0], "location": ws[1], "status": ws[2]} for ws in estacionesBD]
                        resumen = {"operator_id": operator_id, "status": "LIST", "data": lista}
                        if self.producer:
                            self.producer.produce('wm-responses', value=json.dumps(resumen).encode('utf-8'), callback=self.delivery_report)
                            self.producer.poll(0)
                    elif accion == "START_REJECTED":
                        motivo = datos["reason"]
                        ip_ws = datos.get("ip") or self.ip_estaciones.get(ws_id, "KAFKA_WS")
                        database.registrarRechazoInicio(ws_id, operator_id, motivo)
                        database.registrarAuditoria(ws_id, ip_ws, "START_REJECTED", f"Estación {ws_id} rechazó riego: {motivo}")
                        print(f"\n[CENTRAL] Riego RECHAZADO en {ws_id} | Operario: {operator_id} | Motivo: {motivo}")
                        motivos = {
                            "DISCONNECTED": "Monitor desconectado",
                            "LEAK": "avería en la estación",
                            "BUSY": "estación ocupada",
                        }
                        respuesta = {
                            "operator_id": operator_id,
                            "ws_id": ws_id,
                            "status": "DENIED",
                            "msg": f"Riego rechazado: {motivos.get(motivo, motivo)}.",
                        }
                        self.producer.produce(
                            "wm-responses",
                            value=json.dumps(respuesta).encode("utf-8"),
                            callback=self.delivery_report,
                        )
                        self.producer.poll(0)
                    
                    elif accion == "STOP":
                        ts_stop = datos.get("ts")
                        if ts_stop and ws_id:
                            self.ultimo_stop_ts[ws_id] = ts_stop
                        volumen = datos.get("accumulated_volume", 0)
                        reason = datos.get("reason", "COMPLETED")
                        ip_ws = datos.get("ip") or self.ip_estaciones.get(ws_id, "KAFKA_WS")

                        if reason == "DISCONNECTED":
                            database.finalizarRiegoEstacion(ws_id, status="DISCONNECTED")
                            msg_fo = (
                                f"Riego interrumpido en {ws_id}: Monitor desconectado. "
                                f"Volumen suministrado: {volumen:.2f} L."
                            )
                        else:
                            estacion = database.obtenerEstacion(ws_id)
                            estado = estacion[2] if estacion else "AVAILABLE"
                            if estado == "WATERING":
                                estado = "LEAK" if reason == "LEAK" else "AVAILABLE"

                            with self.lock_clima:
                                if ws_id in self.bloqueo_climatico_pendiente:
                                    self.bloqueo_climatico_pendiente.remove(ws_id)
                                    self.bloqueadas_por_clima.add(ws_id)
                                    estado = "OUT_OF_SERVICE"
                                    print(f"[CENTRAL - CLIMA] Riego finalizado en {ws_id}. "
                                          f"Aplicando parada por alerta climática -> OUT_OF_SERVICE.")

                                    
                            database.finalizarRiegoEstacion(ws_id, status=estado)
                            if reason == "LEAK":
                                msg_fo = f"Riego interrumpido por fuga. Volumen: {volumen:.2f} L."
                            else:
                                msg_fo = f"Riego completado. Volumen: {volumen:.2f} L."

                        database.registrarAuditoria(ws_id, ip_ws, "WATER_STOP", msg_fo)
                        print(f"\n[CENTRAL] Riego FINALIZADO en {ws_id} | Operario: {operator_id} | Motivo: {reason} | Volumen: {volumen:.2f} L")
                        resumen = {
                            "operator_id": operator_id,
                            "ws_id": ws_id,
                            "status": "FINISHED",
                            "msg": msg_fo
                        }
                        if self.producer:
                            self.producer.produce('wm-responses', value=json.dumps(resumen).encode('utf-8'), callback=self.delivery_report)
                            self.producer.poll(0)
        finally:
            consumer.close()

    def consumir_telemetria(self):
        consumer = Consumer({
            'bootstrap.servers': self.broker_address,
            'group.id': f'central-telemetry-{int(time.time())}',
            'auto.offset.reset': 'latest',
            'enable.auto.commit': False
        })
        consumer.subscribe(['wm-telemetry'])
        try:
            while self.running:
                msg = consumer.poll(timeout=0.5)
                if msg is None or msg.error():
                    continue
                else:
                    raw_data = json.loads(msg.value().decode('utf-8'))
                    datos = self.descifrar_de_ws(raw_data)
                    if datos is None:
                        continue

                    ws_id = datos.get("ws_id")
                    flow = datos.get("flow")
                    accumulated_volume = datos.get("accumulated_volume")
                    operator_id = datos.get("operator_id")
                    ts_tel = datos.get("ts")
                    if ts_tel and ts_tel <= self.ultimo_stop_ts.get(ws_id, 0):
                        continue
                    database.actualizarTelemetria(ws_id, flow, accumulated_volume, operator_id)
                    if self.producer:
                        self.producer.produce('wm-telemetry-fo', value=json.dumps(datos).encode('utf-8'))
                        self.producer.poll(0)
        finally:
            consumer.close()

    def manejar_peticion_riego(self, operator_id: str, ws_id: str, duracion: int, caudal: float = 10.0, ip_origen: str = "KAFKA_FO"):
        estacion = database.obtenerEstacion(ws_id)
        respuesta_fo = {"operator_id": operator_id, "ws_id": ws_id, "status": "DENIED", "msg": ""}
        if not estacion:
            motivo = f"Estación {ws_id} no encontrada."
            respuesta_fo["msg"] = motivo
        elif not estacion[6] or not estacion[9]:
            respuesta_fo["msg"] = f"Estación {ws_id} no registrada o sin clave de seguridad activa"
        else:
            estado_actual = estacion[2]    
            if estado_actual != "AVAILABLE":
                motivo = f"La estación '{ws_id}' no está disponible. Estado actual: {estado_actual}"
                respuesta_fo["msg"] = motivo
            else:
                database.iniciarRiegoEstacion(ws_id, operator_id, initial_flow=caudal)
                respuesta_fo["status"] = "APPROVED"
                motivo = f"Riego autorizado para {operator_id} en {ws_id} durante {duracion} segundos."
                respuesta_fo["msg"] = motivo
                self.enviar_orden_a_estacion(ws_id, "START", duration=duracion, operator_id=operator_id, flow=caudal)
                print(f"\n[CENTRAL] Riego INICIADO en {ws_id} | Operario: {operator_id} | Caudal: {caudal} L/min | Duración: {duracion}s")

        if respuesta_fo["status"] == "APPROVED":
            database.registrarAuditoria(operator_id, ip_origen, "WATER_APPROVED", respuesta_fo["msg"])
        else:
            database.registrarAuditoria(operator_id, ip_origen, "WATER_DENIED", respuesta_fo["msg"])

        if self.producer:
            self.producer.produce('wm-responses', value=json.dumps(respuesta_fo).encode('utf-8'), callback=self.delivery_report)
            self.producer.poll(0)

    def enviar_orden_a_estacion(self, ws_id: str, orden: str, **kafkaargs):
        clave = database.obtenerClaveSimetrica(ws_id)
        if not clave:
            print(f"[CENTRAL] No se puede enviar orden {orden} a {ws_id}: sin clave simétrica activa")
            return
        
        payload = {"ws_id": ws_id, "order": orden}
        payload.update(kafkaargs)
        cifrado = crypto_utils.cifrar_mensaje(json.dumps(payload), clave)
        sobre = {
            "ws_id": ws_id,
            "encrypted_payload": cifrado
        }
        if self.producer:
            self.producer.produce('wm-orders', value=json.dumps(sobre).encode('utf-8'), callback=self.delivery_report)
            self.producer.poll(0)

    def forzar_inicio_riego(self, ws_id: str, operator_id: str, duracion: int = 60, caudal: float = 10.0, ip_origen: str = "API_CENTRAL"):
        self.manejar_peticion_riego("CENTRAL_ADMIN", ws_id, duracion, caudal, ip_origen)

    def forzar_bloqueo_estacion(self, ws_id: str, ip_origen: str = "API_CENTRAL"):
        estacion = database.obtenerEstacion(ws_id)
        if not estacion:
            return f"Error: Estación {ws_id} no encontrada."
        estado_actual = estacion[2]
        if estado_actual in ["AVAILABLE", "WATERING", "LEAK"]:
            database.finalizarRiegoEstacion(ws_id, status="OUT_OF_SERVICE")
            database.registrarAuditoria("ADMIN", ip_origen, "WS_BLOCKED", f"Estación {ws_id} bloqueada manualmente")
            self.enviar_orden_a_estacion(ws_id, "STOP")
            return f"Estación {ws_id} bloqueada correctamente."
        else:
            return f"Acción denegada: La estación ya está {estado_actual}."

    def forzar_activación_estacion(self, ws_id: str, ip_origen: str = "API_CENTRAL"):
        estacion = database.obtenerEstacion(ws_id)
        if not estacion:
            return f"Error: Estación {ws_id} no encontrada."
        estado_actual = estacion[2]
        if estado_actual == "OUT_OF_SERVICE" and estacion[9]:
            database.actualizarEstado(ws_id, "AVAILABLE")
            database.registrarAuditoria("ADMIN", ip_origen, "WS_ACTIVATED", f"Estación {ws_id} reactivada manualmente.")
            self.enviar_orden_a_estacion(ws_id, "ACTIVATE")
            return f"Estación {ws_id} activada correctamente."
        else:
            return f"Acción denegada: Solo se puede activar desde OUT_OF_SERVICE con clave válida."

    def procesar_clima_estacion(self, ws_id: str, city: str, temp_c: float, condition: str, alert: bool, ip_origen: str = "WM_W"):
            estacion = database.obtenerEstacion(ws_id)
            if not estacion:
                return False, f"Estación {ws_id} no encontrada"

            database.actualizarClimaEstacion(ws_id, alert, temp_c, condition, city if city else None)
            with self.lock_clima:
                self.clima_estaciones[ws_id] = {
                    "city": city,
                    "temp_c": round(temp_c, 2),
                    "condition": condition,
                    "alert": alert
                }

                estado_actual = estacion[2]

                if alert:
                    database.registrarAuditoria("WM_W", ip_origen, "WEATHER_ALERT", f"Alerta en {ws_id} ({city}: {temp_c:.1f}ºC, {condition})")
                    self.registrar_error_sistema(f"WS {ws_id} no disponible. Alerta climática ({temp_c:.1f}ºC, {condition})")
                    if estado_actual == "WATERING":
                        self.bloqueo_climatico_pendiente.add(ws_id)
                    elif estado_actual in ["AVAILABLE", "LEAK"]:
                        database.actualizarEstado(ws_id, "OUT_OF_SERVICE")
                        self.bloqueadas_por_clima.add(ws_id)
                        self.enviar_orden_a_estacion(ws_id, "STOP")
                else:
                    self.bloqueo_climatico_pendiente.discard(ws_id)
                    if ws_id in self.bloqueadas_por_clima:
                        self.bloqueadas_por_clima.remove(ws_id)
                        self.limpiar_error_ws(ws_id)
                        database.registrarAuditoria("WM_W", ip_origen, "WEATHER_CLEAR", f"Clima favorable restaurado en {ws_id} ({city})")
                        if estado_actual == "OUT_OF_SERVICE" and estacion[9]:
                            database.actualizarEstado(ws_id, "AVAILABLE")
                            self.enviar_orden_a_estacion(ws_id, "ACTIVATE")

            return True, "Clima procesado correctamente"

def main():
        if len(sys.argv) < 3:
            print("Uso: python wm_central.py <puerto_sockets> <ip:puerto_broker>")
            sys.exit(1)

        socket_port = int(sys.argv[1])
        broker_address = sys.argv[2]

        central = WM_Central(socket_port, broker_address)
        global central_instance
        central_instance = central 
        central.iniciar()

if __name__ == "__main__":
    main()
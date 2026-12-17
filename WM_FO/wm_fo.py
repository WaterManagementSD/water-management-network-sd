import sys
import threading
import time
import json
from confluent_kafka import Producer, Consumer, KafkaError, KafkaException
import socket

class WM_FO:
    def __init__(self, broker_address: str, operator_id:str):
        self.broker_address = broker_address
        self.operator_id = operator_id
        self.running = False
        self.producer = None
        self.consumer = None
        self.estacion = None
        self.evento_fin_riego = threading.Event()
        self.evento_respuesta_inicio = threading.Event()
        self.evento_lista = threading.Event()
        self.ultimo_estado_respuesta = None
        self.ignorar_telemetria = False
        self.hilo_kafka = None
        self.ip_local = self.obtener_ip_local()

    def iniciar(self):
        self.running = True
        self.configurar_kafka()
        self.hilo_kafka = threading.Thread(target=self.escuchar_kafka, daemon=True)
        self.hilo_kafka.start()
        self.mostrar_menu()

    def obtener_ip_local(self) -> str:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
        except OSError:
            return socket.gethostbyname(socket.gethostname())
    
    def configurar_kafka(self):
        try:
            self.producer = Producer({'bootstrap.servers': self.broker_address})
            self.consumer = Consumer({
                'bootstrap.servers': self.broker_address,
                'group.id': f'fo-group-{self.operator_id}',
                'auto.offset.reset': 'latest',
                'enable.auto.commit': False,
                'session.timeout.ms': 6000,
                'heartbeat.interval.ms': 2000
            })
            self.consumer.subscribe(['wm-responses', 'wm-telemetry-fo'])
            print(f"[OPERARIO {self.operator_id}] Conectado a Kafka en {self.broker_address}")
        except Exception as e:
            print(f"[OPERARIO {self.operator_id}] Error inicializando Kafka: {e}")
            sys.exit(1)

    def delivery_report(self, err, msg):
        if err is not None:
            print(f"Message delivery failed: {err}")
        else:
            pass
            #print(f"Message delivered to {msg.topic()} [{msg.partition()}]")

    def escuchar_kafka(self):
        try:
            while self.running:
                msg = self.consumer.poll(timeout=0.5)
                if msg is None:
                    continue

                if msg.error():
                    if msg.error().code() in (KafkaError._PARTITION_EOF, KafkaError.UNKNOWN_TOPIC_OR_PART):
                        time.sleep(0.5)
                        continue
                    print(f"[OPERARIO {self.operator_id}] Error Kafka: {msg.error()}")
                    time.sleep(1)
                    continue

                datos = json.loads(msg.value().decode('utf-8'))
                topic = msg.topic()

                if topic == 'wm-responses':
                    if datos.get("operator_id") == self.operator_id:
                        estado = datos.get("status")
                        if estado == "LIST":
                            print("\n--- Estaciones disponibles ---")
                            for st in datos.get("data", []):
                                print(f"ID: {st['id']} | Ubicación: {st['location']} | Estado: {st['status']}")
                            print("------------------------------")
                            self.evento_lista.set()
                        else:
                            mensaje = datos.get("msg")
                            ws_id = datos.get("ws_id")
                            print(f"\n>[RESPUESTA CENTRAL] {estado}: {mensaje} (Estación {ws_id})<")
                            self.ultimo_estado_respuesta = estado
                            if estado == "APPROVED":
                                self.estacion = ws_id
                                self.ignorar_telemetria = False
                                self.evento_respuesta_inicio.set()
                            elif estado == "DENIED":
                                self.estacion = None
                                self.evento_respuesta_inicio.set()
                                self.evento_fin_riego.set()
                            elif estado == "FINISHED":
                                self.estacion = None
                                self.ignorar_telemetria = True
                                self.evento_fin_riego.set()
                    self.consumer.commit(message=msg, asynchronous=False)

                elif topic == 'wm-telemetry-fo':
                    if datos.get("operator_id") == self.operator_id and not self.ignorar_telemetria:
                        ws_tel = datos.get("ws_id")
                        if self.estacion is None:
                            self.estacion = ws_tel
                        if ws_tel == self.estacion:
                            caudal = datos.get("flow")
                            acumulado = datos.get("accumulated_volume")
                            print(f"[TELEMETRIA {self.estacion}] Regando... Caudal: {caudal}L/min | Total acumulado: {acumulado}L ")
                    self.consumer.commit(message=msg, asynchronous=False)
        finally:
            if self.consumer:
                self.consumer.close()

    def imprimir_menu(self):
        print("\nElige una opción (1. Regar | 2. Listar estaciones | 3. Salir): ")

    def mostrar_menu(self):
        time.sleep(1)
        while self.running:
            try:
                self.imprimir_menu()
                opcion = input().strip()
                if opcion == "1":
                    ws_id = input("Introduce el ID de la estación (ej. WS-01): \n").strip()
                    caudal_str = input("Introduce el caudal deseado en L/min (ej. 10.0): \n").strip()
                    duracion_str = input("Introduce la duración en segundos: \n").strip()
                    try:
                        caudal = float(caudal_str)
                        duracion = int(duracion_str)
                        if caudal <= 0 or duracion <= 0:
                            raise ValueError
                    except ValueError:
                        print("Duración o caudal inválidos. Deben ser números positivos.")
                        continue

                    self.ultimo_estado_respuesta = None
                    self.ignorar_telemetria = False
                    self.evento_respuesta_inicio.clear()
                    self.evento_fin_riego.clear()
                    self.solicitar_riego(ws_id, duracion, caudal)

                    if not self.evento_respuesta_inicio.wait(timeout=5.0):
                        print("[OPERARIO] Error: Imposible conectar con WM_Central (tiempo de espera agotado).")
                        continue

                    if self.ultimo_estado_respuesta == "APPROVED":
                        if not self.evento_fin_riego.wait(timeout=duracion + 8.0):
                            print("[OPERARIO] Aviso: WM_Central no ha enviado el resumen final aún (puede estar caída).")
                            self.estacion = None
                    time.sleep(0.5)

                elif opcion == "2":
                    self.evento_lista.clear()
                    self.listar_estaciones()
                    if not self.evento_lista.wait(timeout=5.0):
                        print("[OPERARIO] Error: Imposible conectar con WM_Central.")

                elif opcion == "3":
                    print("Saliendo de la aplicación...")
                    self.running = False
                else:
                    print("Opción no válida.")
            except EOFError:
                break
            except KeyboardInterrupt:
                self.running = False
        if self.producer:
            self.producer.flush()
        if self.hilo_kafka:
            self.hilo_kafka.join(timeout=2.0)

    def solicitar_riego(self, ws_id: str, duracion: int, caudal: float):
        peticion = {
            "operator_id": self.operator_id,
            "ws_id": ws_id,
            "duration": duracion,
            "flow": caudal,
            "ip": self.ip_local
        }
        self.producer.produce('wm-requests', value=json.dumps(peticion).encode('utf-8'), callback=self.delivery_report)
        self.producer.flush()
        print(f"[OPERARIO] Petición enviada a Central. Esperando validación...")

    def listar_estaciones(self):
        peticion = {"action": "LIST", "operator_id": self.operator_id, "ip": self.ip_local}
        self.producer.produce('wm-requests', value=json.dumps(peticion).encode('utf-8'), callback=self.delivery_report)
        self.producer.flush()
        print(f"[OPERARIO] Solicitud de listado de estaciones enviada a Central.")

def main():
    if (len(sys.argv) != 3):
        print("Uso: python wm_fo.py <ip:puerto_broker> <id_operario>")
        sys.exit(1)
    broker_address = sys.argv[1]
    operator_id = sys.argv[2]
    fo = WM_FO(broker_address, operator_id)
    fo.iniciar()

if __name__ == "__main__":
    main()



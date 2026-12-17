import sys
import socket
import time
import threading
import protocol
import ssl
import requests
from pathlib import Path

class WM_WS_M:
    def __init__(self, engine_port, central_address, registry_url, ws_id, location):
        self.engine_port = engine_port
        self.central_address = central_address
        self.registry_url = registry_url.rstrip('/')
        self.ws_id = ws_id
        self.location = location
        self.central_socket = None
        self.running = False
        self.server_socket = None
        self.estado_anterior = "KO"
        self.token = None
        self.clave_simetrica = None
        self.autenticado = False
        self.engine_socket = None
        self.reautenticar_manual = False
    

    def iniciar(self):
        self.running = True
        threading.Thread(target=self.mantener_conexion_central, daemon=True).start()
        threading.Thread(target=self.escuchar_sockets_engine, daemon=True).start()
        self.mostrar_menu()

    def mostrar_menu(self):
        time.sleep(0.5)
        while self.running:
            try:
                print(f"\n=== MONITOR {self.ws_id} ({self.location}) ===")
                print(f"Token Registry: {'SÍ' if self.token else 'NO'} | Autenticado Central: {'SÍ' if self.autenticado else 'NO'}")
                print("1. Registrarse (Alta) en WM_Registry (HTTPS)")
                print("2. Darse de baja en WM_Registry (HTTPS)")
                print("3. Autenticarse / Renovar claves en WM_Central (SSL)")
                print("4. Salir")
                op = input("Elige una opción: ").strip()

                if op == "1":
                    self.registrarse_en_registry()
                elif op == "2":
                    self.baja_en_registry()
                elif op == "3":
                    self.forzar_reautenticacion_central()
                elif op == "4":
                    self.running = False
            except (EOFError, KeyboardInterrupt):
                self.running = False
        if self.server_socket:
            self.server_socket.close()
        if self.central_socket:
            self.central_socket.close()
        if self.engine_socket:
            try:
                self.engine_socket.close()
            except OSError:
                pass

    def registrarse_en_registry(self):
        try:
            resp = requests.post(
                f"{self.registry_url}/api/registry",
                json={"ws_id": self.ws_id, "location": self.location},
                verify=False, timeout=4
            )
            if resp.status_code == 201:
                data = resp.json()
                self.token = data.get("auth_token")
                print(f"[MONITOR] Registro HTTPS exitoso. Token recibido (caduca: {data.get('token_expiration')})")
            else:
                print(f"[MONITOR] Error en registro: {resp.text}")
        except requests.exceptions.RequestException:
            print("[MONITOR] ERROR: WM_Registry no responde.")

    def baja_en_registry(self):
        try:
            resp = requests.delete(f"{self.registry_url}/api/registry/{self.ws_id}", verify=False, timeout=4)
            if resp.status_code == 200:
                self.token = None
                self.clave_simetrica = None
                self.autenticado = False
                if self.central_socket:
                    try:
                        self.central_socket.close()
                    except Exception:
                        pass
                print("[MONITOR] Baja completada en WM_Registry.")
            else:
                print(f"[MONITOR] Error al dar de baja: {resp.text}")
        except requests.exceptions.RequestException:
            print("[MONITOR] ERROR: WM_Registry no responde.")

    def forzar_reautenticacion_central(self):
        if not self.token:
            print("[MONITOR] No hay token asignado. Regístrese primero en WM_Registry.")
            return
        self.reautenticar_manual = True
        self.autenticado = False
        self.clave_simetrica = None
        if self.central_socket:
            try:
                self.central_socket.close()
            except Exception:
                pass
        print("[MONITOR] Reconectando y autenticando con WM_Central...")

    def mantener_conexion_central(self):
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE

        while self.running:
            if not self.token:
                time.sleep(1)
                continue
            
            self.reautenticar_manual = False
            try:
                with socket.create_connection(self.central_address, timeout=4) as raw, \
                        ssl_context.wrap_socket(raw, server_hostname=self.central_address[0]) as sock:
                    self.central_socket = sock
                    respuesta = self.enviar_a_central(f"AUTH#{self.ws_id}#{self.token}")
                    if respuesta.startswith("AUTH_DENIED"):
                        motivo = respuesta.split("#", 1)[1] if "#" in respuesta else "Denegado"
                        print(f"[MONITOR] Autenticación rechazada por Central: {motivo}")
                        self.autenticado = False
                        self.token = None
                        continue

                    prefijo, _, clave = respuesta.partition("#")
                    if prefijo != "AUTH_OK" or not clave:
                        raise ConnectionError("Autenticación sin confirmar")

                    self.clave_simetrica = clave
                    self.autenticado = True
                    print(f"[MONITOR] {self.ws_id} autenticada en WM_Central. Clave simétrica recibida.")

                    ultimo = None
                    while self.running and self.autenticado:
                        estado = self.estado_anterior
                        if estado is not None and estado != ultimo:
                            comando = "OK" if estado == "OK" else "LEAK"
                            if self.enviar_a_central(f"{comando}#{self.ws_id}") != f"ACK_{comando}#{self.ws_id}":
                                raise ConnectionError("Estado sin confirmar")
                            ultimo = estado
                        sock.settimeout(0.5)
                        try:
                            datos = sock.recv(1)
                        except socket.timeout:
                            continue
                        finally:
                            sock.settimeout(4)
                        if not datos:
                            raise ConnectionError("Central cerró la conexión")
            except OSError:
                if self.running:
                    self.autenticado = False
                    self.clave_simetrica = None
                    if self.reautenticar_manual or not self.token:
                        self.reautenticar_manual = False
                    else:
                        print("[MONITOR] ERROR: Imposible conectar con WM_Central.")
                        time.sleep(3)
            finally:
                self.central_socket = None

    def enviar_a_central(self, msg):
        sock = self.central_socket
        sock.sendall(protocol.empaquetarCadena(msg))
        if sock.recv(1) != protocol.ACK:
            raise ConnectionError("Central no confirmó la recepción")
        datos = bytearray()
        while len(datos) < 8192:
            fragmento = sock.recv(1024)
            if not fragmento:
                raise ConnectionError("Central cerró la conexión")
            datos.extend(fragmento)
            if len(datos) >= 4 and datos[-2:-1] == protocol.ETX:
                respuesta = protocol.extraerMensaje(bytes(datos))
                if respuesta is not None:
                    return respuesta
        raise ConnectionError("Respuesta de Central inválida")

    def escuchar_sockets_engine(self):
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind(('', self.engine_port))
        self.server_socket.listen(20)
        print(f"[MONITOR] Escuchando conexiones del Engine en el puerto {self.engine_port}...")
        while self.running:
            try:
                client_socket, addr = self.server_socket.accept()
                self.engine_socket = client_socket
                print(f"[MONITOR] Engine conectado desde {addr}")
                self.manejar_engine(client_socket, addr)
            except Exception as e:
                if self.running:
                    print(f"[MONITOR] Error al aceptar conexión: {e}")

    def manejar_engine(self, client_socket, addr):
        client_socket.settimeout(2.0)
        clave_enviada = None
        try:
            while self.running:
                if self.clave_simetrica and self.clave_simetrica != clave_enviada:
                    client_socket.sendall(protocol.empaquetarCadena(f"KEY#{self.clave_simetrica}"))
                    clave_enviada = self.clave_simetrica
                    time.sleep(0.05)

                msg = protocol.empaquetarCadena("CHECK_HEALTH")
                client_socket.sendall(msg)

                try:
                    datos = client_socket.recv(1024)
                except socket.timeout:
                    if self.estado_anterior != "KO":
                        print(f"[MONITOR] Timeout esperando respuesta de {addr}. Notificando LEAK a CENTRAL...")
                        self.estado_anterior = "KO"
                    continue

                if not datos:
                    print(f"[MONITOR] El engine {addr} se ha desconectado.")
                    break

                respuesta = protocol.extraerMensaje(datos)
                if respuesta is None:
                    client_socket.sendall(protocol.NACK)
                    continue

              
                if respuesta == "OK" and self.estado_anterior != "OK":
                    print(f"[MONITOR] Engine en {addr} funcionando correctamente (OK). Notificando AVAILABLE a CENTRAL...")
                    self.estado_anterior = "OK"
                    

                
                elif respuesta == "KO" and self.estado_anterior != "KO":
                    print(f"[MONITOR] Avería (KO) detectada en {addr}. Notificando LEAK a CENTRAL...")
                    self.estado_anterior = "KO"

                time.sleep(1)

        except ConnectionResetError:
            print(f"[MONITOR] Conexión perdida con {addr}.")
        except Exception as e:
            print(f"[MONITOR] Error con el engine {addr}: {e}")
        finally:
            client_socket.close()
            self.engine_socket = None
            self.estado_anterior = "KO"
            print(f"[MONITOR] Engine en {addr} desconectado. Notificando LEAK a CENTRAL...")

def main():
    if len(sys.argv) == 6:
        engine_port = int(sys.argv[1])
        central_address = sys.argv[2]
        url_registry = sys.argv[3]
        ws_id = sys.argv[4]

        central_ip, central_port = central_address.split(":")
        central_address = (central_ip, int(central_port))
        location = sys.argv[5]

        monitor = WM_WS_M(engine_port, central_address, url_registry, ws_id, location)
        monitor.iniciar()
    else:
        print("Uso: python wm_ws_m.py <puerto_engine> <ip:puerto_central> <url_registry> <ws_id> <location>")
        sys.exit(1)

if __name__ == "__main__":
    main()
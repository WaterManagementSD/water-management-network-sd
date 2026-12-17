import sys
import threading
import time

import requests


OPENWEATHER_URL = "https://api.openweathermap.org/data/2.5/weather"
CONDICIONES_LLUVIA = {"Rain", "Drizzle", "Thunderstorm"}


class WM_W:
    def __init__(self, central_url: str, api_key: str):
        self.central_url = central_url.rstrip("/")
        self.api_key = api_key
        self.running = False
        self.lock = threading.Lock()

        self.ciudades_override = {}
        self.estado_clima = {}
        self.ultimo_envio = {}

    def iniciar(self):
        self.running = True
        threading.Thread(target=self.bucle_monitorizacion, daemon=True).start()

        try:
            self.mostrar_menu()
        except (KeyboardInterrupt, EOFError):
            print("\n[WM_W] Cerrando módulo meteorológico...")
        finally:
            self.running = False

    def obtener_estaciones_central(self):
        try:
            resp = requests.get(f"{self.central_url}/api/stations", timeout=4)
            resp.raise_for_status()
            estaciones = resp.json()
        except Exception as e:
            print(f"\n[WM_W] Error al consultar las estaciones en API_Central: {e}")
            return None

        if not isinstance(estaciones, list) or not all(
            isinstance(ws, dict)
            and isinstance(ws.get("id"), str)
            and isinstance(ws.get("location"), str)
            for ws in estaciones
        ):
            print("\n[WM_W] Error: API_Central devolvió una lista de estaciones inválida.")
            return None

        return estaciones

    def estacion_existe(self, ws_id):
        if not ws_id:
            print("[WM_W] Error: introduce un ID de estación.")
            return False

        estaciones = self.obtener_estaciones_central()
        if estaciones is None:
            # La consulta ya ha mostrado el error de conexión o de respuesta.
            return False

        if any(ws["id"] == ws_id for ws in estaciones):
            return True

        print(f"[WM_W] Error: la estación '{ws_id}' no existe en API_Central.")
        return False

    def consultar_openweather(self, ciudad: str):
        params = {
            "q": ciudad,
            "appid": self.api_key,
            "units": "metric",
        }

        try:
            resp = requests.get(OPENWEATHER_URL, params=params, timeout=4)
        except requests.Timeout:
            print(f"\n[WM_W] Error: OpenWeather tardó demasiado al consultar '{ciudad}'.")
            return None
        except requests.RequestException:
            print(f"\n[WM_W] Error de conexión con OpenWeather al consultar '{ciudad}'.")
            return None

        if resp.status_code == 404:
            print(f"[WM_W] Error: OpenWeather no reconoce la ciudad '{ciudad}'.")
            return None

        if resp.status_code == 401:
            print("[WM_W] Error: OpenWeather ha rechazado la clave API.")
            return None

        if resp.status_code != 200:
            print(f"[WM_W] Error al consultar '{ciudad}' en OpenWeather (HTTP {resp.status_code}).")
            return None

        try:
            datos = resp.json()
            temp_c = float(datos["main"]["temp"])
            condicion = datos["weather"][0]["main"]
            llueve = condicion in CONDICIONES_LLUVIA or "rain" in datos
        except Exception:
            print(f"[WM_W] Error: OpenWeather devolvió datos inválidos para '{ciudad}'.")
            return None

        return {
            "city": ciudad,
            "temp_c": round(temp_c, 2),
            "condition": condicion,
            "rain": llueve,
            "alert": temp_c < 0.0 or llueve,
        }

    def notificar_central(self, ws_id: str, info_clima: dict):
        payload = {
            "ws_id": ws_id,
            "city": info_clima["city"],
            "temp_c": info_clima["temp_c"],
            "condition": info_clima["condition"],
            "alert": info_clima["alert"],
        }

        try:
            resp = requests.post(
                f"{self.central_url}/api/weather/alert",
                json=payload,
                timeout=4,
            )
        except requests.RequestException as error:
            print(f"\n[WM_W] Error al enviar el clima de {ws_id} a API_Central: {error}")
            return False

        if 200 <= resp.status_code < 300:
            return True

        print(f"\n[WM_W] API_Central rechazó el envío de {ws_id} (HTTP {resp.status_code}): {resp.text}")
        return False

    def bucle_monitorizacion(self):
        while self.running:
            estaciones = self.obtener_estaciones_central()
            cache_ciclo = {}

            for ws in estaciones or []:
                ws_id = ws["id"]

                with self.lock:
                    ciudad = self.ciudades_override.get(ws_id, ws["location"])

                clave_ciudad = ciudad.casefold()
                if clave_ciudad not in cache_ciclo:
                    cache_ciclo[clave_ciudad] = self.consultar_openweather(ciudad)

                info_clima = cache_ciclo[clave_ciudad]
                if info_clima is None:
                    continue

                with self.lock:
                    if ciudad != self.ciudades_override.get(ws_id, ws["location"]):
                        continue
                    self.estado_clima[ws_id] = info_clima
                    confirmado = self.ultimo_envio.get(ws_id)

                if confirmado == info_clima and ws.get("weather") is not None:
                    continue

                if self.notificar_central(ws_id, info_clima):
                    with self.lock:
                        self.ultimo_envio[ws_id] = info_clima

                    if confirmado is None or confirmado["alert"] != info_clima["alert"]:
                        estado = "ALERTA ACTIVADA" if info_clima["alert"] else "CLIMA FAVORABLE"
                        print(
                            f"\n[WM_W] {ws_id} ({ciudad}): {estado} | "
                            f"Temp: {info_clima['temp_c']} °C | "
                            f"Clima: {info_clima['condition']}"
                        )

            time.sleep(4)

    def mostrar_estado(self):
        with self.lock:
            if not self.estado_clima:
                print("[WM_W] Todavía no hay datos meteorológicos.")
                return

            print("\n--- Estado meteorológico de las estaciones ---")
            for ws_id, info in self.estado_clima.items():
                marca = " [CIUDAD MODIFICADA]" if ws_id in self.ciudades_override else ""
                estado = "ALERTA" if info["alert"] else "OK"
                pendiente = self.ultimo_envio.get(ws_id) != info
                envio = " [PENDIENTE DE ENVÍO]" if pendiente else ""

                print(
                    f"{ws_id} | Ciudad: {info['city']}{marca} | "
                    f"Temp: {info['temp_c']} °C | Clima: {info['condition']} | "
                    f"Estado: {estado}{envio}"
                )

    def cambiar_ciudad(self):
        ws_id = input("Introduce el ID de la estación (ej. WS-01): ").strip()
        if not self.estacion_existe(ws_id):
            return

        nueva_ciudad = input("Introduce la nueva ciudad (ej. Alicante): ").strip()
        if not nueva_ciudad:
            print("[WM_W] Error: introduce una ciudad.")
            return

        if self.consultar_openweather(nueva_ciudad) is None:
            return

        with self.lock:
            self.ciudades_override[ws_id] = nueva_ciudad

        print(
            f"[WM_W] Ciudad de {ws_id} cambiada a '{nueva_ciudad}'. "
            "Se aplicará en el próximo ciclo."
        )


    def mostrar_menu(self):
        while self.running:
            print("\n=== OFICINA METEOROLÓGICA (WM_W) ===")
            print("1. Ver estado meteorológico de las estaciones")
            print("2. Cambiar ciudad de una estación")
            print("3. Salir")

            opcion = input("Selecciona una opción: ").strip()

            if opcion == "1":
                self.mostrar_estado()
            elif opcion == "2":
                self.cambiar_ciudad()
            elif opcion == "3":
                print("[WM_W] Cerrando módulo meteorológico...")
                self.running = False
            else:
                print("[WM_W] Opción no válida. Elige 1, 2 o 3.")


def main():
    if len(sys.argv) != 3:
        print("Uso: python3 wm_w.py <url_api_central> <openweather_api_key>")
        sys.exit(1)

    oficina = WM_W(sys.argv[1], sys.argv[2])
    oficina.iniciar()


if __name__ == "__main__":
    main()
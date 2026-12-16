import sqlite3
import os
from datetime import datetime, timedelta
DB_FILE=os.getenv("DB_FILE", "water_management.db")

def iniciarBD():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS watering_stations (
            id TEXT PRIMARY KEY,
            location TEXT NOT NULL,
            status TEXT NOT NULL, 
            flow REAL DEFAULT 0.0,
            accumulated_volume INTEGER DEFAULT 0,
            operator TEXT,
            registered INTEGER DEFAULT 0,
            auth_token TEXT,
            token_expiration TEXT,
            symmetric_key TEXT,
            weather_alert INTEGER DEFAULT 0,
            temp_c REAL,
            weather_condition TEXT DEFAULT 'Sin datos'
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS operators (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            actor TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            event_type TEXT NOT NULL,
            description TEXT NOT NULL
        )
    ''')

    cursor.execute("UPDATE watering_stations SET status = 'DISCONNECTED', flow = 0.0, operator = NULL")
    conn.commit()
    conn.close()

def registrarEstacion(ws_id: str, location: str):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO watering_stations (id, location, status, flow, accumulated_volume)
            VALUES (?, ?, 'AVAILABLE', 0.0, 0)
            ON CONFLICT(id) DO UPDATE SET location=excluded.location, status='AVAILABLE', flow=0.0
        ''', (ws_id, location))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE] Error al registrar la estación: {e}")
    finally:
        if conn:
            conn.close()

def actualizarEstado(ws_id: str, status: str):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            
        UPDATE watering_stations
        SET status = ?
        WHERE id = ?
        ''', (status, ws_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE] Error al actualizar el estado de la estación: {e}")
    finally:
        if conn:
            conn.close()


def actualizarTelemetria(ws_id: str, flow: float, accumulated_volume: int, operator_id: str = None):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE watering_stations
            SET flow = ?,
                accumulated_volume = ?,
                operator = ?,
                status = CASE WHEN status IN ('AVAILABLE', 'WATERING') THEN 'WATERING' ELSE status END
            WHERE id = ?
        ''', (flow, accumulated_volume, operator_id, ws_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE] Error al actualizar la telemetría de la estación: {e}")
    finally:
        if conn:
            conn.close()

def obtenerEstaciones():
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM watering_stations')
        estaciones = cursor.fetchall()
        conn.close()
        return estaciones
    except Exception as e:
        print(f"[DATABASE] Error al obtener las estaciones: {e}")
        return []
    finally:
        if conn:
            conn.close()

def obtenerEstacion(ws_id: str):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM watering_stations WHERE id = ?', (ws_id,))
        estacion = cursor.fetchone()
        conn.close()
        return estacion
    except Exception as e:
        print(f"[DATABASE] Error al obtener la estación: {e}")
        return None
    finally:
        if conn:
            conn.close()

def iniciarRiegoEstacion(ws_id: str, operator_id: str, initial_flow: float = 10.0):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE watering_stations
            SET status = 'WATERING', operator = ?, flow = ?
            WHERE id = ?
        ''', (operator_id, initial_flow, ws_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE] Error al iniciar el riego de la estación: {e}")
    finally:
        if conn:
            conn.close()

def finalizarRiegoEstacion(ws_id: str, status: str = "AVAILABLE"):
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE watering_stations
            SET status = ?, flow = 0.0, operator = NULL
            WHERE id = ?
        ''', (status, ws_id))
        conn.commit()
        conn.close()
    except Exception as e:
        print(f"[DATABASE] Error al finalizar el riego de la estación: {e}")
    finally:
        if conn:
            conn.close()

def registrarRechazoInicio(ws_id: str, operator_id: str, motivo: str):
    if motivo not in ("DISCONNECTED", "LEAK"):
        return

    try:
        conn = sqlite3.connect(DB_FILE)
        with conn:
            conn.execute("""
                UPDATE watering_stations
                SET status = ?, operator = NULL, flow = 0
                WHERE id = ? AND operator = ? AND status = 'WATERING'
            """, (motivo, ws_id, operator_id))
    finally:
        conn.close()


def registrarAuditoria(actor: str, ip_address: str, event_type: str, description: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        tiempoAhora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute('''
            INSERT INTO audit_logs (timestamp, actor, ip_address, event_type, description) VALUES (?, ?, ?, ?, ?)
        ''', (tiempoAhora, actor, ip_address, event_type, description))
        conn.commit()
    except Exception as e:
        print(f"[DATABASE] Error al registrar auditoría: {e}")
    finally:
        if conn:
            conn.close()

def obtenerAuditoria(limite: int = 50):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?
        ''', (limite,))
        return cursor.fetchall()
    except Exception as e:
        print(f"[DATABASE] Error al obtener auditoría: {e}")
        return []
    finally:
        if conn:
            conn.close()

def altaRegistroEstacion(ws_id: str, location: str, auth_token: str, validez_mins: int = 30):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        expira = (datetime.now() + timedelta(minutes=validez_mins)).strftime("%Y-%m-%d %H:%M:%S")
        cursor.execute('''
            INSERT INTO watering_stations (id, location, status, registered, auth_token, token_expiration) VALUES (?, ?, 'DISCONNECTED', 1, ?, ?)
            ON CONFLICT(id) DO UPDATE SET location = excluded.location, registered = 1, auth_token = excluded.auth_token, token_expiration = excluded.token_expiration, symmetric_key = NULL
        ''', (ws_id, location, auth_token, expira))
        conn.commit()
        return expira
    except Exception as e:
        print(f"[DATABASE] Error en alta de registro: {e}")
        return None
    finally:
        if conn:
            conn.close()

def bajaRegistroEstacion(ws_id: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            DELETE FROM watering_stations WHERE id = ?
        ''', (ws_id,))
        filas = cursor.rowcount
        conn.commit()
        return filas > 0
    except Exception as e:
        print(f"[DATABASE] Error en baja de registro: {e}")
        return False
    finally:
        if conn:
            conn.close()

def validarCredencialesWS(ws_id: str, auth_token: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT registered, auth_token, token_expiration FROM watering_stations WHERE id = ?
        ''', (ws_id,))
        fila = cursor.fetchone()
        if not fila or fila[0] != 1:
            return (False, "Estación no registrada en WM_Registry")
        elif fila[1] != auth_token:
            return (False, "Token de autenticación inválido")
        elif fila[2]:
            expira = datetime.strptime(fila[2], "%Y-%m-%d %H:%M:%S")
            if datetime.now() > expira:
                return (False, "Token de autenticación caducado. Renueve registro en WM_Registry.")
        return (True, "OK")
    except Exception as e:
        return (False, f"Error interno validando credenciales: {e}")
    finally:
        if conn:
            conn.close()

def guardarClaveSimetrica(ws_id: str, sym_key: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE watering_stations
            SET symmetric_key = ?,
                status = CASE WHEN status = 'WATERING' THEN 'WATERING' ELSE 'AVAILABLE' END
            WHERE id = ?
        ''', (sym_key, ws_id))
        conn.commit()
    except Exception as e:
        print(f"[DATABASE] Error guardando clave simétrica: {e}")
    finally:
        if conn:
            conn.close()

def obtenerClaveSimetrica(ws_id: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            SELECT symmetric_key FROM watering_stations WHERE id = ?
        ''', (ws_id,))
        fila = cursor.fetchone()
        return fila[0] if fila else None
    except Exception as e:
        print(f"[DATABASE] Error obteniendo clave simétrica: {e}")
        return None
    finally:
        if conn:
            conn.close()

def revocarClaveSimetrica(ws_id: str):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE watering_stations SET symmetric_key = NULL, status = 'OUT_OF_SERVICE', flow = 0.0, operator = NULL WHERE id = ?
        ''', (ws_id,))
        filas = cursor.rowcount
        conn.commit()
        return filas > 0
    except Exception as e:
        print(f"[DATABASE] Error revocando clave simétrica: {e}")
        return False
    finally:
        if conn:
            conn.close()

def actualizarClimaEstacion(ws_id: str, alerta: bool, temp_c: float | None, condition: str, nueva_ciudad: str = None):
    conn = None
    try:
        conn = sqlite3.connect(DB_FILE)
        cursor = conn.cursor()
        if nueva_ciudad:
            cursor.execute('''
                UPDATE watering_stations SET weather_alert = ?, temp_c = ?, weather_condition = ?, location = ? WHERE id = ?
            ''', (1 if alerta else 0, temp_c, condition, nueva_ciudad, ws_id))
        else:
            cursor.execute('''
                UPDATE watering_stations SET weather_alert = ?, temp_c = ?, weather_condition = ? WHERE id = ?
            ''', (1 if alerta else 0, temp_c, condition, ws_id))
        conn.commit()
    except Exception as e:
        print(f"[DATABASE] Error actualizando clima de la estación: {e}")
    finally:
        if conn:
            conn.close()
#!/usr/bin/env bash
set -e

# === DIRECTORIO BASE DEL PROYECTO ===
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# === CONFIGURACIÓN POR DEFECTO ===
DEFAULT_KAFKA="yamabiko.proxy.rlwy.net:43328"
DEFAULT_API_CENTRAL="https://apicentral-production-8c02bce5.up.railway.app"
DEFAULT_CENTRAL="junction.proxy.rlwy.net:51226"
DEFAULT_REGISTRY="https://vmregistry-production.up.railway.app"
DEFAULT_WEB="https://front-production-29381b29.up.railway.app"
DEFAULT_BASE_PORT=6000

CIUDADES_DEFECTO=("Alicante" "Madrid" "Valencia" "Barcelona" "Sevilla" "Bilbao" "Malaga" "Zaragoza")

# === DETECTAR DOCKER (CON O SIN SUDO) ===
if ! command -v docker >/dev/null 2>&1; then
    echo "[ERROR] Docker no está instalado."
    exit 1
fi

if docker info >/dev/null 2>&1; then
    DOCKER="docker"
else
    DOCKER="sudo docker"
    echo "[INFO] Se usará 'sudo docker'. Solicitando permisos si es necesario..."
    sudo -v
fi

# === DETECTAR TERMINAL CON PESTAÑAS ===
if command -v gnome-terminal >/dev/null 2>&1; then
    TERM_TYPE="gnome"
elif command -v xfce4-terminal >/dev/null 2>&1; then
    TERM_TYPE="xfce"
else
    echo "[ERROR] No se encontró 'gnome-terminal' ni 'xfce4-terminal' para abrir pestañas."
    exit 1
fi

# === FUNCIONES AUXILIARES ===
asegurar_imagen() {
    local imagen="$1"
    local carpeta="$2"
    local reconstruir="$3"

    if [[ ! -d "$ROOT_DIR/$carpeta" ]]; then
        echo "[ERROR] No se encuentra la carpeta $ROOT_DIR/$carpeta"
        exit 1
    fi

    if [[ "$reconstruir" == "s" ]] || ! $DOCKER image inspect "$imagen" >/dev/null 2>&1; then
        echo ""
        echo "[DOCKER] Construyendo imagen '$imagen' desde '$carpeta'..."
        $DOCKER build -t "$imagen" "$ROOT_DIR/$carpeta"
    else
        echo "[DOCKER] Imagen '$imagen' lista."
    fi
}

pedir_entero() {
    local mensaje="$1"
    local defecto="$2"
    local minimo="$3"
    local valor
    while true; do
        read -rp "$mensaje [$defecto]: " valor
        valor="${valor:-$defecto}"
        if [[ "$valor" =~ ^[0-9]+$ ]] && (( valor >= minimo )); then
            echo "$valor"
            return
        fi
        echo "Introduce un número entero mayor o igual que $minimo." >&2
    done
}

# Abre UNA ventana de terminal con múltiples pestañas.
# Recibe pares de argumentos: "Titulo 1" "Comando 1" "Titulo 2" "Comando 2" ...
abrir_ventana_pestanas() {
    local total_args=$#
    if (( total_args == 0 )); then
        return
    fi

    local args=()
    local primero=1

    while (( $# >= 2 )); do
        local titulo="$1"
        local cmd="$2"
        shift 2

        # Escapar comillas simples si las hubiera
        local cmd_safe="${cmd//\'/\'\\\'\'}"
        local bash_cmd="bash -c '${cmd_safe}; echo; echo \"[Proceso finalizado]\"; exec bash'"

        if [[ "$TERM_TYPE" == "gnome" ]]; then
            if (( primero == 1 )); then
                args+=(--window --title="$titulo" --command="$bash_cmd")
                primero=0
            else
                args+=(--tab --title="$titulo" --command="$bash_cmd")
            fi
        else
            if (( primero == 1 )); then
                args+=(--title="$titulo" -e "$bash_cmd")
                primero=0
            else
                args+=(--tab --title="$titulo" -e "$bash_cmd")
            fi
        fi
    done

    if [[ "$TERM_TYPE" == "gnome" ]]; then
        gnome-terminal "${args[@]}" 2>/dev/null &
    else
        xfce4-terminal "${args[@]}" 2>/dev/null &
    fi
}

configurar_parametros() {
    KAFKA="$DEFAULT_KAFKA"
    API_CENTRAL="$DEFAULT_API_CENTRAL"
    CENTRAL="$DEFAULT_CENTRAL"
    REGISTRY="$DEFAULT_REGISTRY"
    WEB="$DEFAULT_WEB"
    OPENWEATHER_KEY=""
    BASE_PORT="$DEFAULT_BASE_PORT"
    MODO_MANUAL=0

    echo ""
    echo "--- MODO DE CONFIGURACIÓN ---"
    echo "1. Automático (usar direcciones por defecto)"
    echo "2. Manual (introducir direcciones y API Key manualmente)"

    local modo
    while true; do
        read -rp "Selecciona modo [1]: " modo
        modo="${modo:-1}"
        if [[ "$modo" == "1" || "$modo" == "2" ]]; then
            break
        fi
        echo "Opción no válida. Elige 1 o 2."
    done

    if [[ "$modo" == "2" ]]; then
        MODO_MANUAL=1
        echo ""
        echo "Introduce los parámetros (pulsa Enter para mantener el valor por defecto):"
        read -rp "  Kafka (host:puerto) [$KAFKA]: " tmp; KAFKA="${tmp:-$KAFKA}"
        read -rp "  Central Sockets (host:puerto) [$CENTRAL]: " tmp; CENTRAL="${tmp:-$CENTRAL}"
        read -rp "  WM_Registry URL [$REGISTRY]: " tmp; REGISTRY="${tmp:-$REGISTRY}"
        read -rp "  API_Central URL [$API_CENTRAL]: " tmp; API_CENTRAL="${tmp:-$API_CENTRAL}"
        read -rp "  Front Web URL [$WEB]: " tmp; WEB="${tmp:-$WEB}"
        read -rp "  OpenWeather API Key: " OPENWEATHER_KEY
        BASE_PORT=$(pedir_entero "  Puerto inicial para Monitores" "$BASE_PORT" 1024)
    fi
}

preparar_pc1() {
    PESTANAS_PC1=()
    NECESITA_FO=0
    NECESITA_W=0

    echo ""
    echo "--- CONFIGURACIÓN PC 1 (Operarios y Meteorología) ---"
    local num_fo
    num_fo=$(pedir_entero "¿Cuántos Operarios de campo (WM_FO) quieres lanzar?" 2 0)

    local lanzar_w
    read -rp "¿Lanzar Oficina Meteorológica (WM_W)? [S/n]: " lanzar_w
    lanzar_w="${lanzar_w:-S}"

    if (( num_fo > 0 )); then
        NECESITA_FO=1
        for (( i=1; i<=num_fo; i++ )); do
            local fo_id
            fo_id=$(printf "FO-%02d" "$i")
            local cmd="$DOCKER run -it --rm wm_fo_img wm_fo.py \"$KAFKA\" \"$fo_id\""
            PESTANAS_PC1+=("Operario $fo_id" "$cmd")
        done
    fi

    if [[ "${lanzar_w,,}" == "s" || "${lanzar_w,,}" == "si" || "${lanzar_w,,}" == "y" ]]; then
        NECESITA_W=1
        while [[ -z "$OPENWEATHER_KEY" ]]; do
            read -rp "Introduce la OpenWeather API Key: " OPENWEATHER_KEY
            if [[ -z "$OPENWEATHER_KEY" ]]; then
                echo "La API Key no puede estar vacía."
            fi
        done
        # WM_W/Dockerfile ya tiene ENTRYPOINT ["python", "wm_w.py"]
        local cmd="$DOCKER run -it --rm wm_w_img \"$API_CENTRAL\" \"$OPENWEATHER_KEY\""
        PESTANAS_PC1+=("Meteorología WM_W" "$cmd")
    fi
}

preparar_pc2() {
    PESTANAS_MONITORES=()
    PESTANAS_ENGINES=()

    echo ""
    echo "--- CONFIGURACIÓN PC 2 (Estaciones de Riego) ---"
    local num_ws
    num_ws=$(pedir_entero "¿Cuántas Estaciones de Riego (WS) quieres lanzar?" 2 1)

    local num_ciudades=${#CIUDADES_DEFECTO[@]}

    for (( i=1; i<=num_ws; i++ )); do
        local ws_id
        ws_id=$(printf "WS-%02d" "$i")
        local puerto=$(( BASE_PORT + i - 1 ))
        local ciudad_def="${CIUDADES_DEFECTO[(i - 1) % num_ciudades]}"
        local ciudad="$ciudad_def"

        if (( MODO_MANUAL == 1 )); then
            read -rp "  Ciudad para $ws_id [$ciudad_def]: " tmp
            ciudad="${tmp:-$ciudad_def}"
        fi

        local cmd_monitor="$DOCKER run -it --rm --network host wm_ws_img wm_ws_m.py $puerto \"$CENTRAL\" \"$REGISTRY\" \"$ws_id\" \"$ciudad\""
        local cmd_engine="$DOCKER run -it --rm --network host wm_ws_img wm_ws_e.py \"$KAFKA\" \"127.0.0.1:$puerto\" \"$ws_id\""

        PESTANAS_MONITORES+=("Monitor $ws_id ($ciudad)" "$cmd_monitor")
        PESTANAS_ENGINES+=("Engine $ws_id" "$cmd_engine")
    done
}

# === MENÚ PRINCIPAL ===
echo "====================================================="
echo "   WATER MANAGEMENT NETWORK - LANZADOR LINUX DOCKER  "
echo "====================================================="
echo "1. PC 1 -> Operarios de campo (WM_FO) y Oficina Meteorológica (WM_W)"
echo "2. PC 2 -> Estaciones de Riego (Ventana Monitores + Ventana Engines)"
echo "3. Todo en un solo PC -> PC 1 + PC 2"
echo "4. Salir"

while true; do
    read -rp $'\nElige una opción (1-4): ' OPCION
    if [[ "$OPCION" =~ ^[1-4]$ ]]; then
        break
    fi
    echo "Opción no válida."
done

if [[ "$OPCION" == "4" ]]; then
    echo "Saliendo..."
    exit 0
fi

configurar_parametros

read -rp $'\n¿Forzar reconstrucción de imágenes Docker (docker build)? [s/N]: ' RECONSTRUIR
RECONSTRUIR="${RECONSTRUIR,,}"
[[ "$RECONSTRUIR" != "s" && "$RECONSTRUIR" != "si" ]] && RECONSTRUIR="n" || RECONSTRUIR="s"

case "$OPCION" in
    1)
        preparar_pc1
        (( NECESITA_FO == 1 )) && asegurar_imagen "wm_fo_img" "WM_FO" "$RECONSTRUIR"
        (( NECESITA_W == 1 )) && asegurar_imagen "wm_w_img" "WM_W" "$RECONSTRUIR"

        echo ""
        echo "[INFO] Lanzando ventana de PC 1..."
        abrir_ventana_pestanas "${PESTANAS_PC1[@]}"
        ;;
    2)
        preparar_pc2
        asegurar_imagen "wm_ws_img" "WM_WS" "$RECONSTRUIR"

        echo ""
        echo "[INFO] Lanzando ventana de Monitores (WM_WS_M)..."
        abrir_ventana_pestanas "${PESTANAS_MONITORES[@]}"
        sleep 1
        echo "[INFO] Lanzando ventana de Engines (WM_WS_E)..."
        abrir_ventana_pestanas "${PESTANAS_ENGINES[@]}"
        ;;
    3)
        preparar_pc1
        preparar_pc2

        asegurar_imagen "wm_ws_img" "WM_WS" "$RECONSTRUIR"
        (( NECESITA_FO == 1 )) && asegurar_imagen "wm_fo_img" "WM_FO" "$RECONSTRUIR"
        (( NECESITA_W == 1 )) && asegurar_imagen "wm_w_img" "WM_W" "$RECONSTRUIR"

        echo ""
        echo "[INFO] Lanzando ventana de Monitores (WM_WS_M)..."
        abrir_ventana_pestanas "${PESTANAS_MONITORES[@]}"
        sleep 1
        echo "[INFO] Lanzando ventana de Engines (WM_WS_E)..."
        abrir_ventana_pestanas "${PESTANAS_ENGINES[@]}"
        if (( ${#PESTANAS_PC1[@]} > 0 )); then
            sleep 1
            echo "[INFO] Lanzando ventana de Operarios y Meteorología..."
            abrir_ventana_pestanas "${PESTANAS_PC1[@]}"
        fi
        ;;
esac

echo ""
echo "====================================================="
echo "  Módulos lanzados correctamente."
echo "  Panel Web: $WEB"
echo "====================================================="
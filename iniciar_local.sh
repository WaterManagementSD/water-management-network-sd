#!/usr/bin/env bash
# Water Management | Lanzador local para Linux con escritorio
# Guardar junto a compose.yml. Uso: bash iniciar_local.sh [N] [--simular] [--registry]
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
raiz=$PWD
if [[ ${1:-} == --ejecutar-modulo ]]; then
    shift
    set +e
    cd -- "$1" || exit 1
    shift
    trap ":" INT
    meteo=0
    if [[ $1 == meteorologia ]]; then meteo=1; shift; fi
    while :; do
        if ((meteo)); then
            clave="${OPENWEATHER_API_KEY:-}"
            if [[ -z $clave ]]; then
                read -rsp "Introduce la API key de OpenWeather (Enter para usar la por defecto): " clave
                echo
                clave="${clave:-252b02b4dea7fd4d120b774264320897}"
            fi
            "$@" "$clave"
            resultado=$?
            unset clave
        else
            "$@"
            resultado=$?
        fi
        echo
        echo "Proceso terminado (código $resultado)."
        while :; do
            read -rp "Intro para reiniciar este módulo; q para cerrar: " opcion || exit 0
            case "$opcion" in "") break ;; q|Q) exit 0 ;; esac
        done
    done
fi

simular=0
registry=1
numero=''
api_key=${OPENWEATHER_API_KEY:-}
fallo() { printf 'Error: %s\n' "$*" >&2; exit 1; }

while (($#)); do
    case "$1" in
        --simular) simular=1 ;;
        --registry) registry=1 ;;
        --api-key)
            shift
            [[ -n ${1:-} ]] || fallo "Falta el valor tras --api-key."
            api_key=$1 ;;
        --api-key=*)
            api_key=${1#*=}
            [[ -n $api_key ]] || fallo "Falta el valor tras --api-key=." ;;
        -h|--help)
            echo 'Uso: bash iniciar_local.sh [número] [--simular] [--registry]'
            echo 'Sin número pregunta cuántas estaciones iniciar. Pulsa Intro para aceptar cada ciudad.'
            echo '--api-key   Clave de OpenWeather (también acepta la variable OPENWEATHER_API_KEY).'
            echo '--simular   Muestra el plan sin iniciar servicios ni solicitar credenciales.'
            echo '--registry  Registry arranca siempre (opción conservada por compatibilidad).'
            exit 0 ;;
        *) [[ -z $numero ]] || fallo "Argumento inesperado: $1"; numero=$1 ;;
    esac
    shift
done

if [[ -z $numero ]]; then
    read -rp '¿Cuántas estaciones quieres iniciar? [1] ' numero
    numero=${numero:-1}
fi
[[ $numero =~ ^[1-9][0-9]{0,4}$ ]] && ((numero <= 59536)) || fallo 'Indica un entero positivo sin ceros iniciales y con puertos disponibles.'

if ((!simular)) && [[ -z $api_key ]]; then
    read -rsp 'API key de OpenWeather: ' api_key
    echo
    [[ -n $api_key ]] || fallo 'Debes indicar una API key de OpenWeather.'
fi

export OPENWEATHER_API_KEY="$api_key"
export DB_FILE="$raiz/WM_Central/water_management.db"

broker=127.0.0.1:9092
api=http://127.0.0.1:8080
python=$(command -v python3) || fallo 'Falta python3.'
ciudades=(Alicante Elche Murcia Valencia Orihuela Cartagena Alcoy Torrevieja)
declare -a ids lugares puertos
for ((i=0;i<numero;i++)); do
    printf -v id 'WS-%02d' "$((i+1))"
    puerto=$((6000+i))
    case $puerto in 8080|8081|9092) fallo "El puerto $puerto está reservado para otro módulo.";; esac
    ciudad=${ciudades[i % ${#ciudades[@]}]}
    read -rp "Ciudad de $id [$ciudad]: " entrada
    ids+=("$id")
    puertos+=("$puerto")
    lugares+=("${entrada:-$ciudad}")
done

# Localizar los dos scripts aunque estén en subcarpetas distintas de WM_WS.
buscar_ws() {
    local -a rutas
    if [[ -f WM_WS/$1 ]]; then printf '%s' "$raiz/WM_WS"; return; fi
    if [[ -d WM_WS ]]; then
        mapfile -d '' -t rutas < <(find WM_WS -type f -name "$1" -print0)
        if ((${#rutas[@]} == 1)); then
            printf '%s' "$raiz/${rutas[0]%/*}"; return
        fi
    fi
    if ((simular)); then printf '%s' "$raiz/WM_WS"; return; fi
    fallo "Debe haber una copia de $1 dentro de WM_WS."
}
monitor=$(buscar_ws wm_ws_m.py)
engine=$(buscar_ws wm_ws_e.py)

# Leer los puertos en escucha sin abrir conexiones de prueba al Monitor.
escucha() {
    local hex
    printf -v hex '%04X' "$1"
    awk -v p=":$hex" '$2 ~ (p "$") && $4 == "0A" {ok=1} END{exit !ok}' "${tablas[@]}"
}
esperar() {
    if ((simular)); then return; fi
    local limite=$((SECONDS+35))
    until escucha "$1"; do
        (( SECONDS < limite )) || fallo "$2 no escucha en $1. Revisa su terminal. Las ventanas abiertas siguen activas."
        sleep 0.4
    done
}

# Las órdenes viajan como argumentos separados, incluso con espacios en la ciudad.
ventana() {
    local titulo=$1 dir=$2
    shift 2
    printf '  %-24s %s\n' "$titulo" "${dir#"$raiz/"}"
    if ((simular)); then printf '    '; printf '%q ' "$@"; printf '\n'; return; fi
    local -a cmd=(bash "$raiz/iniciar_local.sh" --ejecutar-modulo "$dir" "$@")
    case "$terminal" in
        gnome-terminal) gnome-terminal --window --title="$titulo" -- "${cmd[@]}" ;;
        konsole) konsole --separate -p "tabtitle=$titulo" -e "${cmd[@]}" & ;;
        xfce4-terminal) xfce4-terminal --window --title="$titulo" --execute "${cmd[@]}" & ;;
        xterm) xterm -T "$titulo" -e "${cmd[@]}" & ;;
        x-terminal-emulator) x-terminal-emulator -e "${cmd[@]}" & ;;
    esac
}

if ((simular)); then
    echo 'SIMULACIÓN. No se iniciará ningún proceso.'
else
    [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] || fallo 'Abre una terminal desde un escritorio Linux.'
    terminal=''
    for t in gnome-terminal konsole xfce4-terminal xterm x-terminal-emulator; do
        if command -v "$t" >/dev/null; then terminal=$t; break; fi
    done
    [[ -n $terminal ]] || fallo 'No se encontró un emulador de terminal compatible.'
    for programa in docker node npm awk; do
        command -v "$programa" >/dev/null || fallo "Falta $programa."
    done
    node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 18 ? 1 : 0)' || fallo 'El Front requiere Node.js 18 o posterior.'
    "$python" -c 'import requests, flask, confluent_kafka, cryptography' || fallo 'Activa el entorno Python que usas para los módulos.'
    archivos=(compose.yml WM_Central/wm_central.py API_Central/api_central.py WM_W/wm_w.py WM_FO/wm_fo.py Front/package.json Front/server.js)
    if ((registry)); then archivos+=(WM_Registry/wm_registry.py); fi
    for archivo in "${archivos[@]}"; do
        [[ -f $archivo ]] || fallo "No se encuentra $archivo. Coloca el lanzador junto a compose.yml."
    done
    tablas=(/proc/net/tcp)
    if [[ -r /proc/net/tcp6 ]]; then tablas+=(/proc/net/tcp6); fi
    for p in 5000 5001 8081 8080 3000 "${puertos[@]}"; do
        if escucha "$p"; then fallo "El puerto $p ya está ocupado. No se ha iniciado ningún módulo."; fi
    done
    echo "Se abrirán $((5+registry+2*numero)) terminales. Kafka se ejecutará en Docker."
    read -rp '¿Iniciar? [S/n] ' confirmar
    case "$confirmar" in ''|s|S|si|sí|Si|Sí) ;; *) exit 0;; esac
    docker_cmd=(docker)
    if ! docker info >/dev/null 2>&1; then
        command -v sudo >/dev/null || fallo 'Docker no está accesible y no se encontró sudo.'
        docker_cmd=(sudo docker)
    fi
    echo 'Iniciando Kafka con Docker Compose…'
    "${docker_cmd[@]}" compose up -d broker
    topics=("${docker_cmd[@]}" exec broker /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092)
    limite=$((SECONDS+100))
    until timeout 15 "${topics[@]}" --list >/dev/null 2>&1; do
        ((SECONDS < limite)) || fallo 'Kafka no responde. Comprueba el contenedor broker y el puerto 9092.'
        sleep 2
    done
    for topic in wm-requests wm-responses wm-orders wm-telemetry wm-telemetry-fo; do
        "${topics[@]}" --create --if-not-exists --topic "$topic" --partitions 1 --replication-factor 1
    done
    "${topics[@]}" --list
fi

ventana "WM Registry" "$raiz/WM_Central" env "PYTHONPATH=$raiz${PYTHONPATH:+:$PYTHONPATH}" "$python" "$raiz/WM_Registry/wm_registry.py" 5001
esperar 5001 WM_Registry
ventana "WM Central" "$raiz/WM_Central" "$python" wm_central.py 5000 "$broker"
esperar 5000 WM_Central
esperar 8081 WM_Central
ventana "API Central" "$raiz/API_Central" env CENTRAL_URL=http://127.0.0.1:8081 CENTRAL_INTERNAL_URL=http://127.0.0.1:8081 "$python" api_central.py
esperar 8080 API_Central
for ((i=0;i<numero;i++)); do
    ventana "${ids[i]} · Monitor" "$monitor" "$python" wm_ws_m.py "${puertos[i]}" 127.0.0.1:5000 https://127.0.0.1:5001 "${ids[i]}" "${lugares[i]}"
    esperar "${puertos[i]}" "Monitor ${ids[i]}"
    ventana "${ids[i]} · Engine" "$engine" "$python" wm_ws_e.py "$broker" "127.0.0.1:${puertos[i]}" "${ids[i]}"
done
ventana 'Operario FO-01' "$raiz/WM_FO" "$python" wm_fo.py "$broker" FO-01
ventana 'Front' "$raiz/Front" env API_CENTRAL_URL="$api" PORT=3000 npm start
esperar 3000 Front
ventana 'WM_W · OpenWeather' "$raiz/WM_W" meteorologia "$python" wm_w.py "$api"
if ((simular)); then
    echo 'Fin de la simulación.'
else
    echo 'Abre http://localhost:3000'
    echo 'Para parar, termina cada módulo con Ctrl+C o su menú. Kafka sigue en Docker.'
    echo "Para detener los servicios del compose: ${docker_cmd[*]} compose stop broker"
fi
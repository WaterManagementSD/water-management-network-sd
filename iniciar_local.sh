#!/usr/bin/env bash
# Water Management | Lanzador local para Linux con escritorio
# Guardar junto a compose.yml. Uso: bash iniciar_local.sh [N] [--modo 1|2|3|4] [--simular] [--registry]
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

if [[ ${1:-} == --lanzar-pestanas ]]; then
    shift
    declare -a tabs_titulos=() tabs_dirs=() tabs_cmds=()
    cur_titulo=''
    cur_dir=''
    cur_cmd=()
    while (($#)); do
        if [[ $1 == --TAB-- ]]; then
            tabs_titulos+=("$cur_titulo")
            tabs_dirs+=("$cur_dir")
            printf -v cmd_q '%q ' "${cur_cmd[@]}"
            tabs_cmds+=("$cmd_q")
            cur_titulo=''
            cur_dir=''
            cur_cmd=()
        elif [[ -z $cur_titulo ]]; then
            cur_titulo=$1
        elif [[ -z $cur_dir ]]; then
            cur_dir=$1
        else
            cur_cmd+=("$1")
        fi
        shift
    done
    if [[ -n $cur_titulo ]]; then
        tabs_titulos+=("$cur_titulo")
        tabs_dirs+=("$cur_dir")
        printf -v cmd_q '%q ' "${cur_cmd[@]}"
        tabs_cmds+=("$cmd_q")
    fi
    for ((idx=1; idx<${#tabs_titulos[@]}; idx++)); do
        eval "set -- ${tabs_cmds[idx]}"
        gnome-terminal --tab --title="${tabs_titulos[idx]}" -- bash "$raiz/iniciar_local.sh" --ejecutar-modulo "${tabs_dirs[idx]}" "$@"
        sleep 0.12
    done
    eval "set -- ${tabs_cmds[0]}"
    exec bash "$raiz/iniciar_local.sh" --ejecutar-modulo "${tabs_dirs[0]}" "$@"
fi

simular=0
registry=1
numero=''
num_operarios=''
modo=''
api_key=${OPENWEATHER_API_KEY:-}
fallo() { printf 'Error: %s\n' "$*" >&2; exit 1; }

while (($#)); do
    case "$1" in
        --simular) simular=1 ;;
        --registry) registry=1 ;;
        --modo)
            shift
            [[ -n ${1:-} ]] || fallo "Falta el número de modo tras --modo."
            modo=$1 ;;
        --modo=*)
            modo=${1#*=} ;;
        --api-key)
            shift
            [[ -n ${1:-} ]] || fallo "Falta el valor tras --api-key."
            api_key=$1 ;;
        --api-key=*)
            api_key=${1#*=}
            [[ -n $api_key ]] || fallo "Falta el valor tras --api-key=." ;;
        -h|--help)
            echo 'Uso: bash iniciar_local.sh [número_estaciones] [--modo 1|2|3|4] [--simular] [--api-key CLAVE]'
            echo 'Modos:'
            echo '  1. Despliegue total en local (Core + Estaciones + Operarios + Oficina)'
            echo '  2. Solo Operarios (en pestañas) y Oficina meteorológica (PC Lab 1)'
            echo '  3. Solo Estaciones: Monitores (1 ventana) y Engines (1 ventana) (PC Lab 2)'
            echo '  4. Operarios + Oficina + Estaciones (sin Core local -> contra Cloud/Remoto)'
            exit 0 ;;
        *) [[ -z $numero ]] || fallo "Argumento inesperado: $1"; numero=$1 ;;
    esac
    shift
done

if [[ -z $modo ]]; then
    while :; do
        echo
        echo '========================================================='
        echo '           WATER MANAGEMENT - MENÚ DE DESPLIEGUE         '
        echo '========================================================='
        echo '  1. Despliegue total en local (Core + Estaciones + FO + WM_W)'
        echo '  2. Solo Operarios (pestañas) y Oficina WM_W (PC 1)'
        echo '  3. Solo Estaciones: Monitores y Engines (PC 2)'
        echo '  4. Operarios + Oficina + Estaciones (sin Core local)'
        echo '  0. Salir'
        echo '========================================================='
        read -rp 'Elige una opción [1]: ' modo
        modo=${modo:-1}
        case "$modo" in
            1|2|3|4) break ;;
            0|q|Q) echo 'Saliendo.'; exit 0 ;;
            *) echo 'Opción no válida. Elige 1, 2, 3, 4 o 0.' ;;
        esac
    done
fi
[[ $modo =~ ^[1-4]$ ]] || fallo 'Modo no válido. Elige 1, 2, 3 o 4.'

necesita_core=0
necesita_estaciones=0
necesita_operarios=0
necesita_oficina=0

case "$modo" in
    1) necesita_core=1; necesita_estaciones=1; necesita_operarios=1; necesita_oficina=1 ;;
    2) necesita_operarios=1; necesita_oficina=1 ;;
    3) necesita_estaciones=1 ;;
    4) necesita_estaciones=1; necesita_operarios=1; necesita_oficina=1 ;;
esac

normalizar_host_puerto() {
    local val=$1 def_port=$2
    if [[ $val == *:* ]]; then
        printf '%s' "$val"
    else
        printf '%s:%s' "$val" "$def_port"
    fi
}

normalizar_url() {
    local val=$1 scheme=$2 def_port=$3
    val=${val%/}
    if [[ $val != http://* && $val != https://* ]]; then
        val=$(normalizar_host_puerto "$val" "$def_port")
        val="$scheme://$val"
    fi
    printf '%s' "$val"
}

broker='127.0.0.1:9092'
api='http://127.0.0.1:8080'
central_addr='127.0.0.1:5000'
registry_url='https://127.0.0.1:5001'

if ((!necesita_core)); then
    read -rp 'IP (o IP:puerto) de Kafka [127.0.0.1:9092]: ' entrada_kafka
    broker=$(normalizar_host_puerto "${entrada_kafka:-127.0.0.1:9092}" 9092)
fi

if ((necesita_oficina)) && ((!necesita_core)); then
    read -rp 'IP o URL de API_Central [http://127.0.0.1:8080]: ' entrada_api
    api=$(normalizar_url "${entrada_api:-http://127.0.0.1:8080}" http 8080)
fi

if ((necesita_estaciones)) && ((!necesita_core)); then
    read -rp 'IP (o IP:puerto) de WM_Central (sockets) [127.0.0.1:5000]: ' entrada_central
    central_addr=$(normalizar_host_puerto "${entrada_central:-127.0.0.1:5000}" 5000)
    read -rp 'IP o URL de WM_Registry [https://127.0.0.1:5001]: ' entrada_reg
    registry_url=$(normalizar_url "${entrada_reg:-https://127.0.0.1:5001}" https 5001)
fi

declare -a operarios=()
if ((necesita_operarios)); then
    if [[ -z $num_operarios ]]; then
        read -rp '¿Cuántos operarios quieres iniciar? [1] ' num_operarios
        num_operarios=${num_operarios:-1}
    fi
    [[ $num_operarios =~ ^[1-9][0-9]{0,3}$ ]] || fallo 'Indica un número entero positivo de operarios.'
    for ((i=0; i<num_operarios; i++)); do
        printf -v op_id 'FO-%02d' "$((i+1))"
        operarios+=("$op_id")
    done
fi

declare -a ids=() lugares=() puertos=()
if ((necesita_estaciones)); then
    if [[ -z $numero ]]; then
        read -rp '¿Cuántas estaciones quieres iniciar? [1] ' numero
        numero=${numero:-1}
    fi
    [[ $numero =~ ^[1-9][0-9]{0,4}$ ]] && ((numero <= 59536)) || fallo 'Indica un entero positivo sin ceros iniciales y con puertos disponibles.'

    ciudades=(Alicante Elche Murcia Valencia Orihuela Cartagena Alcoy Torrevieja)
    for ((i=0; i<numero; i++)); do
        printf -v id 'WS-%02d' "$((i+1))"
        puerto=$((6000+i))
        case $puerto in 8080|8081|9092) fallo "El puerto $puerto está reservado para otro módulo.";; esac
        ciudad=${ciudades[i % ${#ciudades[@]}]}
        read -rp "Ciudad de $id [$ciudad]: " entrada
        ids+=("$id")
        puertos+=("$puerto")
        lugares+=("${entrada:-$ciudad}")
    done
fi

if ((necesita_oficina)) && ((!simular)) && [[ -z $api_key ]]; then
    read -rsp 'API key de OpenWeather: ' api_key
    echo
    [[ -n $api_key ]] || fallo 'Debes indicar una API key de OpenWeather.'
fi

export OPENWEATHER_API_KEY="$api_key"
export DB_FILE="$raiz/WM_Central/water_management.db"

python=$(command -v python3) || fallo 'Falta python3.'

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

monitor=''
engine=''
if ((necesita_estaciones)); then
    monitor=$(buscar_ws wm_ws_m.py)
    engine=$(buscar_ws wm_ws_e.py)
fi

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

# Abre una ventana individual.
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

# Abre varias pestañas en una misma ventana (recibe bloques separados por --TAB--: titulo dir cmd...).
ventana_pestanas() {
    local nombre_ventana=$1
    shift
    if ((simular)); then
        printf '  [Ventana: %s]\n' "$nombre_ventana"
        local cur_t='' cur_d=''
        local -a cur_c=()
        for a in "$@"; do
            if [[ $a == --TAB-- ]]; then
                printf '    %-22s %s -> ' "$cur_t" "${cur_d#"$raiz/"}"
                printf '%q ' "${cur_c[@]}"; printf '\n'
                cur_t=''; cur_d=''; cur_c=()
            elif [[ -z $cur_t ]]; then
                cur_t=$a
            elif [[ -z $cur_d ]]; then
                cur_d=$a
            else
                cur_c+=("$a")
            fi
        done
        if [[ -n $cur_t ]]; then
            printf '    %-22s %s -> ' "$cur_t" "${cur_d#"$raiz/"}"
            printf '%q ' "${cur_c[@]}"; printf '\n'
        fi
        return
    fi

    local primer_titulo=$1
    case "$terminal" in
        gnome-terminal)
            gnome-terminal --window --title="$primer_titulo" -- bash "$raiz/iniciar_local.sh" --lanzar-pestanas "$@"
            ;;
        xfce4-terminal)
            local -a xfce_args=(--window)
            local cur_t='' cur_d='' cmd_str=''
            local -a cur_c=()
            for a in "$@"; do
                if [[ $a == --TAB-- ]]; then
                    printf -v cmd_str '%q ' bash "$raiz/iniciar_local.sh" --ejecutar-modulo "$cur_d" "${cur_c[@]}"
                    xfce_args+=(--tab --title="$cur_t" --command="$cmd_str")
                    cur_t=''; cur_d=''; cur_c=()
                elif [[ -z $cur_t ]]; then cur_t=$a
                elif [[ -z $cur_d ]]; then cur_d=$a
                else cur_c+=("$a")
                fi
            done
            if [[ -n $cur_t ]]; then
                printf -v cmd_str '%q ' bash "$raiz/iniciar_local.sh" --ejecutar-modulo "$cur_d" "${cur_c[@]}"
                xfce_args+=(--tab --title="$cur_t" --command="$cmd_str")
            fi
            xfce4-terminal "${xfce_args[@]}" &
            ;;
        konsole)
            local tmp_tabs
            tmp_tabs=$(mktemp)
            local cur_t='' cur_d='' cmd_str=''
            local -a cur_c=()
            for a in "$@"; do
                if [[ $a == --TAB-- ]]; then
                    printf -v cmd_str '%q ' bash "$raiz/iniciar_local.sh" --ejecutar-modulo "$cur_d" "${cur_c[@]}"
                    printf 'title: %s;; command: %s\n' "$cur_t" "$cmd_str" >> "$tmp_tabs"
                    cur_t=''; cur_d=''; cur_c=()
                elif [[ -z $cur_t ]]; then cur_t=$a
                elif [[ -z $cur_d ]]; then cur_d=$a
                else cur_c+=("$a")
                fi
            done
            if [[ -n $cur_t ]]; then
                printf -v cmd_str '%q ' bash "$raiz/iniciar_local.sh" --ejecutar-modulo "$cur_d" "${cur_c[@]}"
                printf 'title: %s;; command: %s\n' "$cur_t" "$cmd_str" >> "$tmp_tabs"
            fi
            konsole --separate --tabs-from-file "$tmp_tabs" &
            ;;
        *)
            # xterm / x-terminal-emulator no soportan pestañas nativas: se abren como ventanas.
            local cur_t='' cur_d=''
            local -a cur_c=()
            for a in "$@"; do
                if [[ $a == --TAB-- ]]; then
                    ventana "$cur_t" "$cur_d" "${cur_c[@]}"
                    cur_t=''; cur_d=''; cur_c=()
                elif [[ -z $cur_t ]]; then cur_t=$a
                elif [[ -z $cur_d ]]; then cur_d=$a
                else cur_c+=("$a")
                fi
            done
            if [[ -n $cur_t ]]; then
                ventana "$cur_t" "$cur_d" "${cur_c[@]}"
            fi
            ;;
    esac
}

if ((simular)); then
    echo "SIMULACIÓN (Modo $modo). No se iniciará ningún proceso."
else
    [[ -n ${DISPLAY:-}${WAYLAND_DISPLAY:-} ]] || fallo 'Abre una terminal desde un escritorio Linux.'
    terminal=''
    for t in gnome-terminal konsole xfce4-terminal xterm x-terminal-emulator; do
        if command -v "$t" >/dev/null; then terminal=$t; break; fi
    done
    [[ -n $terminal ]] || fallo 'No se encontró un emulador de terminal compatible.'

    command -v awk >/dev/null || fallo 'Falta awk.'
    if ((necesita_core)); then
        for programa in docker node npm; do
            command -v "$programa" >/dev/null || fallo "Falta $programa."
        done
        node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 18 ? 1 : 0)' || fallo 'El Front requiere Node.js 18 o posterior.'
        "$python" -c 'import requests, flask, confluent_kafka, cryptography' || fallo 'Activa el entorno Python que usas para los módulos.'
    elif ((necesita_estaciones)); then
        "$python" -c 'import requests, confluent_kafka, cryptography' || fallo 'Faltan dependencias Python (requests, confluent_kafka, cryptography).'
    else
        "$python" -c 'import requests, confluent_kafka' || fallo 'Faltan dependencias Python (requests, confluent_kafka).'
    fi

    declare -a archivos=()
    if ((necesita_core)); then
        archivos+=(compose.yml WM_Central/wm_central.py API_Central/api_central.py Front/package.json Front/server.js)
        if ((registry)); then archivos+=(WM_Registry/wm_registry.py); fi
    fi
    if ((necesita_operarios)); then archivos+=(WM_FO/wm_fo.py); fi
    if ((necesita_oficina)); then archivos+=(WM_W/wm_w.py); fi
    for archivo in "${archivos[@]}"; do
        [[ -f $archivo ]] || fallo "No se encuentra $archivo. Coloca el lanzador junto a compose.yml."
    done

    tablas=(/proc/net/tcp)
    if [[ -r /proc/net/tcp6 ]]; then tablas+=(/proc/net/tcp6); fi
    declare -a puertos_comprobar=()
    if ((necesita_core)); then puertos_comprobar+=(5000 5001 8081 8080 3000); fi
    if ((necesita_estaciones)); then puertos_comprobar+=("${puertos[@]}"); fi
    for p in "${puertos_comprobar[@]}"; do
        if escucha "$p"; then fallo "El puerto $p ya está ocupado. No se ha iniciado ningún módulo."; fi
    done

    echo "Modo $modo seleccionado."
    read -rp '¿Iniciar? [S/n] ' confirmar
    case "$confirmar" in ''|s|S|si|sí|Si|Sí) ;; *) exit 0;; esac

    if ((necesita_core)); then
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
fi

if ((necesita_core)); then
    ventana "WM Registry" "$raiz/WM_Central" env "PYTHONPATH=$raiz${PYTHONPATH:+:$PYTHONPATH}" "$python" "$raiz/WM_Registry/wm_registry.py" 5001
    esperar 5001 WM_Registry
    ventana "WM Central" "$raiz/WM_Central" "$python" wm_central.py 5000 "$broker"
    esperar 5000 WM_Central
    esperar 8081 WM_Central
    ventana "API Central" "$raiz/API_Central" env CENTRAL_URL=http://127.0.0.1:8081 CENTRAL_INTERNAL_URL=http://127.0.0.1:8081 "$python" api_central.py
    esperar 8080 API_Central
    ventana 'Front' "$raiz/Front" env API_CENTRAL_URL="$api" PORT=3000 npm start
    esperar 3000 Front
fi

if ((necesita_estaciones)); then
    declare -a args_monitores=() args_engines=()
    for ((i=0; i<numero; i++)); do
        ((i > 0)) && args_monitores+=(--TAB--) && args_engines+=(--TAB--)
        args_monitores+=("${ids[i]} · Monitor" "$monitor" "$python" wm_ws_m.py "${puertos[i]}" "$central_addr" "$registry_url" "${ids[i]}" "${lugares[i]}")
        args_engines+=("${ids[i]} · Engine" "$engine" "$python" wm_ws_e.py "$broker" "127.0.0.1:${puertos[i]}" "${ids[i]}")
    done
    ventana_pestanas "Monitores (${numero})" "${args_monitores[@]}"
    for ((i=0; i<numero; i++)); do
        esperar "${puertos[i]}" "Monitor ${ids[i]}"
    done
    ventana_pestanas "Engines (${numero})" "${args_engines[@]}"
fi

if ((necesita_operarios)); then
    declare -a args_operarios=()
    for ((i=0; i<${#operarios[@]}; i++)); do
        ((i > 0)) && args_operarios+=(--TAB--)
        args_operarios+=("Operario ${operarios[i]}" "$raiz/WM_FO" "$python" wm_fo.py "$broker" "${operarios[i]}")
    done
    ventana_pestanas "Operarios (${#operarios[@]})" "${args_operarios[@]}"
fi

if ((necesita_oficina)); then
    ventana 'WM_W · OpenWeather' "$raiz/WM_W" meteorologia "$python" wm_w.py "$api"
fi

if ((simular)); then
    echo 'Fin de la simulación.'
else
    if ((necesita_core)); then
        echo 'Abre http://localhost:3000'
        echo "Para detener Kafka del compose: ${docker_cmd[*]} compose stop broker"
    fi
    echo 'Para parar los módulos, termina cada pestaña/ventana con Ctrl+C o su menú.'
fi
#!/bin/bash
KAFKA="yamabiko.proxy.rlwy.net:43328"
CENTRAL="junction.proxy.rlwy.net:51226"
REGISTRY="https://vmregistry-production.up.railway.app"

CIUDADES=("Alicante" "Madrid" "Barcelona" "Valencia" "Sevilla" "Murcia" "Elche")

for i in 0 1 2 3 4 5 6; do
  NUM=$((i + 1))
  ID=$(printf "WS-%02d" $NUM)
  PORT=$((6000 + i))
  CIUDAD="${CIUDADES[$i]}"

  # Monitor
  gnome-terminal --title="Monitor $ID ($CIUDAD)" -- bash -c "docker run -it --rm --network host wm_ws_img wm_ws_m.py $PORT $CENTRAL $REGISTRY $ID \"$CIUDAD\"; exec bash"
  sleep 0.3

  # Engine
  gnome-terminal --title="Engine $ID" -- bash -c "docker run -it --rm --network host wm_ws_img wm_ws_e.py $KAFKA 127.0.0.1:$PORT $ID; exec bash"
  sleep 0.3
done
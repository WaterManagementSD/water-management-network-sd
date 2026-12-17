#!/bin/bash
KAFKA="yamabiko.proxy.rlwy.net:43328"
API_URL="https://apicentral-production-8c02bce5.up.railway.app"
OW_KEY="252b02b4dea7fd4d120b774264320897"

# 5 Operarios de campo (FO-01 a FO-05)
for i in 1 2 3 4 5; do
  ID=$(printf "FO-%02d" $i)
  gnome-terminal --title="$ID" -- bash -c "docker run -it --rm wm_fo_img wm_fo.py $KAFKA $ID; exec bash"
done

# Oficina meteorológica (WM_W)
gnome-terminal --title="WM_W" -- bash -c "docker run -it --rm wm_w_img $API_URL $OW_KEY; exec bash"
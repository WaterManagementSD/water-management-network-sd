# water-management-network-sd

**Integrantes:**
- Adrián Cantó Pascual del Pobil
- Pedro Pérez Mendoza

kafka:
yamabiko.proxy.rlwy.net:43328

API_Central:
https://apicentral-production-8c02bce5.up.railway.app

Central:
junction.proxy.rlwy.net:51226

Registry:
https://vmregistry-production.up.railway.app

WEB:
https://front-production-29381b29.up.railway.app

Clave OpenWeather:
252b02b4dea7fd4d120b774264320897



PC 1:
docker build -t wm_fo_img ./WM_FO
docker build -t wm_w_img ./WM_W

docker run -it --rm wm_fo_img wm_fo.py yamabiko.proxy.rlwy.net:43328 FO-01
docker run -it --rm wm_w_img https://apicentral-production-8c02bce5.up.railway.app 252b02b4dea7fd4d120b774264320897

PC 2:
docker build -t wm_ws_img ./WM_WS

docker run -it --rm --network host wm_ws_img wm_ws_m.py 6000 junction.proxy.rlwy.net:51226 https://vmregistry-production.up.railway.app WS-01 "Alicante"
docker run -it --rm --network host wm_ws_img wm_ws_e.py yamabiko.proxy.rlwy.net:43328 127.0.0.1:6000 WS-01

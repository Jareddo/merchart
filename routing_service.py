import json
import math
import urllib.request
import urllib.error
from typing import List, Tuple, Dict, Any

OSRM_BASE_URL = "https://router.project-osrm.org"
FACTOR_CALLES_URBANAS = 1.30   # Ajuste realista entre línea recta y trama vial urbana
VELOCIDAD_MOTO_KMH = 28.0      # Velocidad promedio urbana para respaldo offline
TIMEOUT_OSRM_SEG = 3.5         # Si OSRM no responde rápido, pasa a modo offline sin colgar la demo


def distancia_haversine_urbana(lat1: float, lon1: float, lat2: float, lon2: float) -> Tuple[float, float]:
    """
    Calcula distancia estimada por calles (km) y tiempo (min) 100% offline.
    """
    r_tierra = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))

    distancia_km = round(r_tierra * c * FACTOR_CALLES_URBANAS, 2)
    tiempo_min = round((distancia_km / VELOCIDAD_MOTO_KMH) * 60.0, 1)
    return distancia_km, tiempo_min


def calcular_matriz_distancias(
    origenes: List[Tuple[float, float]],
    destinos: List[Tuple[float, float]],
    forzar_offline: bool = False
) -> Dict[str, Any]:
    """
    Obtiene la matriz completa M x N de distancias (km) y tiempos (min).
    - Intenta primero con OSRM Table API (una sola petición HTTP para toda la matriz).
    - Si forzar_offline=True o falla la red, usa el respaldo offline automáticamente.
    """
    n_orig = len(origenes)
    n_dest = len(destinos)

    if not forzar_offline:
        try:
            # OSRM exige el formato longitud,latitud (al revés que Leaflet)
            todos_los_puntos = origenes + destinos
            coords_str = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in todos_los_puntos)
            sources_str = ";".join(str(i) for i in range(n_orig))
            dests_str = ";".join(str(n_orig + j) for j in range(n_dest))

            url = (
                f"{OSRM_BASE_URL}/table/v1/driving/{coords_str}"
                f"?sources={sources_str}&destinations={dests_str}&annotations=distance,duration"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "MerchArt-IO-NUR/1.0"})

            with urllib.request.urlopen(req, timeout=TIMEOUT_OSRM_SEG) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            if data.get("code") == "Ok":
                distancias_km = []
                tiempos_min = []
                for i in range(n_orig):
                    fila_d = []
                    fila_t = []
                    for j in range(n_dest):
                        d_m = data["distances"][i][j]
                        t_s = data["durations"][i][j]
                        if d_m is None or t_s is None:
                            d_fb, t_fb = distancia_haversine_urbana(*origenes[i], *destinos[j])
                            fila_d.append(d_fb)
                            fila_t.append(t_fb)
                        else:
                            fila_d.append(round(d_m / 1000.0, 2))
                            fila_t.append(round(t_s / 60.0, 1))
                    distancias_km.append(fila_d)
                    tiempos_min.append(fila_t)

                return {
                    "fuente": "OSRM_CALLES_REALES",
                    "distancias_km": distancias_km,
                    "tiempos_min": tiempos_min
                }
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            pass

    # Respaldo Offline Automático
    distancias_km = []
    tiempos_min = []
    for orig in origenes:
        fila_d = []
        fila_t = []
        for dest in destinos:
            d_km, t_min = distancia_haversine_urbana(orig[0], orig[1], dest[0], dest[1])
            fila_d.append(d_km)
            fila_t.append(t_min)
        distancias_km.append(fila_d)
        tiempos_min.append(fila_t)

    return {
        "fuente": "OFFLINE_HAVERSINE",
        "distancias_km": distancias_km,
        "tiempos_min": tiempos_min
    }


def obtener_geometria_ruta(
    orig_lat: float,
    orig_lon: float,
    dest_lat: float,
    dest_lon: float,
    forzar_offline: bool = False
) -> List[List[float]]:
    """
    Devuelve la lista de puntos [[lat, lon], ...] por calles reales para dibujar
    la polilínea en el mapa Leaflet. En modo offline devuelve el tramo directo.
    """
    if not forzar_offline:
        try:
            url = (
                f"{OSRM_BASE_URL}/route/v1/driving/"
                f"{orig_lon:.6f},{orig_lat:.6f};{dest_lon:.6f},{dest_lat:.6f}"
                f"?overview=full&geometries=geojson"
            )
            req = urllib.request.Request(url, headers={"User-Agent": "MerchArt-IO-NUR/1.0"})
            with urllib.request.urlopen(req, timeout=TIMEOUT_OSRM_SEG) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            if data.get("code") == "Ok" and data.get("routes"):
                coords_lon_lat = data["routes"][0]["geometry"]["coordinates"]
                # Convertir de [lon, lat] a [lat, lon] para Leaflet
                return [[lat, lon] for lon, lat in coords_lon_lat]
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
            pass

    return [[orig_lat, orig_lon], [dest_lat, dest_lon]]
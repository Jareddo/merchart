from fastapi import APIRouter, HTTPException, Depends, Query, status
from pydantic import BaseModel
from typing import List, Literal
import psycopg2

from database import get_db_cursor
from auth import requerir_administrador
from hungaro import comparar_optimo_vs_actual
from routing_service import calcular_matriz_distancias, obtener_geometria_ruta

router = APIRouter(prefix="/logistica", tags=["IO: Logística (Método Húngaro A12)"])


# --- Modelos de Entrada ---

class ConfirmarAsignacionDTO(BaseModel):
    id_pedido: int
    id_repartidor: int
    distancia_km: float
    tiempo_estimado_min: float
    costo_estimado_bob: float
    metodo_calculo: str = "HUNGARO_OSRM"

class NuevoPedidoDemoDTO(BaseModel):
    direccion_entrega: str
    latitud: float
    longitud: float
    talla: str = "L"

class DisponibilidadRepartidorDTO(BaseModel):
    disponible: bool

class MatrizManualDTO(BaseModel):
    matriz_costos: List[List[float]]


# ============================================================================
# 1. ESTADO ACTUAL DE REPARTIDORES Y PEDIDOS LISTOS
# ============================================================================

@router.get("/estado")
def obtener_estado_logistico():
    """Lista repartidores disponibles y pedidos listos desde la vista de PostgreSQL."""
    with get_db_cursor() as cursor:
        cursor.execute("""
            SELECT id_repartidor, nombre_completo, telefono, vehiculo,
                   costo_por_km, tarifa_base_bob, latitud_actual, longitud_actual, disponible
            FROM repartidores
            ORDER BY id_repartidor ASC;
        """)
        repartidores = cursor.fetchall()

        cursor.execute("SELECT * FROM vista_pedidos_para_reparto;")
        pedidos_pendientes = cursor.fetchall()

    return {
        "repartidores": repartidores,
        "pedidos_listos_para_reparto": pedidos_pendientes
    }


# ============================================================================
# 2. OPTIMIZACIÓN CON MÉTODO HÚNGARO + COMPARACIÓN DE AHORRO
# ============================================================================

@router.get("/optimizar")
def optimizar_asignacion_repartos(
    criterio: Literal["costo", "distancia", "tiempo"] = Query(
        "costo", description="Criterio a minimizar: costo (Bs), distancia (km) o tiempo (min)"
    ),
    modo_offline: bool = Query(
        False, description="Activar respaldo geodésico offline si no hay internet en el aula"
    ),
    incluir_geometrias: bool = Query(
        True, description="Traer geometría de calles para dibujar rutas en el mapa Leaflet"
    )
):
    """
    Lee repartidores disponibles y pedidos listos en PostgreSQL, arma la matriz de costos
    con OSRM (o modo offline), ejecuta el Método Húngaro propio y compara el ahorro
    frente al plan actual (asignación por orden de llegada).
    """
    with get_db_cursor() as cursor:
        cursor.execute("""
            SELECT id_repartidor, nombre_completo, vehiculo,
                   costo_por_km, tarifa_base_bob, latitud_actual, longitud_actual
            FROM repartidores
            WHERE disponible = TRUE
            ORDER BY id_repartidor ASC;
        """)
        repartidores = cursor.fetchall()

        cursor.execute("SELECT * FROM vista_pedidos_para_reparto;")
        pedidos = cursor.fetchall()

    if not repartidores or not pedidos:
        raise HTTPException(
            status_code=400,
            detail="Se requiere al menos 1 repartidor disponible y 1 pedido en estado LISTO_ENTREGA con coordenadas."
        )

    origenes = [(float(r["latitud_actual"]), float(r["longitud_actual"])) for r in repartidores]
    destinos = [(float(p["latitud"]), float(p["longitud"])) for p in pedidos]

    rutas_info = calcular_matriz_distancias(origenes, destinos, forzar_offline=modo_offline)
    distancias = rutas_info["distancias_km"]
    tiempos = rutas_info["tiempos_min"]
    fuente = rutas_info["fuente"]

    # Construir matriz de costos en Bs y la matriz objetivo según el criterio elegido
    matriz_costos_bob = []
    matriz_objetivo = []
    for i, rep in enumerate(repartidores):
        fila_bob = []
        fila_obj = []
        tarifa_base = float(rep["tarifa_base_bob"])
        costo_km = float(rep["costo_por_km"])
        for j in range(len(pedidos)):
            d_km = distancias[i][j]
            t_min = tiempos[i][j]
            c_bob = round(tarifa_base + (d_km * costo_km), 2)
            fila_bob.append(c_bob)

            if criterio == "costo":
                fila_obj.append(c_bob)
            elif criterio == "distancia":
                fila_obj.append(d_km)
            else:
                fila_obj.append(t_min)
        matriz_costos_bob.append(fila_bob)
        matriz_objetivo.append(fila_obj)

    # Ejecutar nuestro Método Húngaro propio vs. Plan Actual
    comparativa = comparar_optimo_vs_actual(matriz_objetivo)
    unidad = {"costo": "Bs", "distancia": "km", "tiempo": "min"}[criterio]

    def enriquecer_asignaciones(lista_asig, traer_rutas: bool):
        detalle = []
        total_km = 0.0
        total_bob = 0.0
        total_min = 0.0
        for r_idx, p_idx, valor_obj in lista_asig:
            rep = repartidores[r_idx]
            ped = pedidos[p_idx]
            d_km = distancias[r_idx][p_idx]
            t_min = tiempos[r_idx][p_idx]
            c_bob = matriz_costos_bob[r_idx][p_idx]
            total_km += d_km
            total_bob += c_bob
            total_min += t_min

            geom = []
            if traer_rutas:
                geom = obtener_geometria_ruta(
                    float(rep["latitud_actual"]), float(rep["longitud_actual"]),
                    float(ped["latitud"]), float(ped["longitud"]),
                    forzar_offline=(fuente == "OFFLINE_HAVERSINE")
                )

            detalle.append({
                "id_repartidor": rep["id_repartidor"],
                "repartidor": rep["nombre_completo"],
                "vehiculo": rep["vehiculo"],
                "origen": [float(rep["latitud_actual"]), float(rep["longitud_actual"])],
                "id_pedido": ped["id_pedido"],
                "cliente": ped["cliente"],
                "direccion_entrega": ped["direccion_entrega"],
                "destino": [float(ped["latitud"]), float(ped["longitud"])],
                "distancia_km": d_km,
                "tiempo_estimado_min": t_min,
                "costo_estimado_bob": c_bob,
                "valor_criterio": valor_obj,
                "ruta_geometria": geom
            })
        return {
            "asignaciones": detalle,
            "totales": {
                "distancia_total_km": round(total_km, 2),
                "tiempo_total_min": round(total_min, 1),
                "costo_total_bob": round(total_bob, 2)
            }
        }

    plan_optimo = enriquecer_asignaciones(
        comparativa["plan_optimo_hungaro"]["asignaciones"],
        traer_rutas=incluir_geometrias
    )
    plan_actual = enriquecer_asignaciones(
        comparativa["plan_actual"]["asignaciones"],
        traer_rutas=False
    )

    # Detectar elementos no asignados cuando la matriz es rectangular (desbalanceada)
    reps_asignados = {a["id_repartidor"] for a in plan_optimo["asignaciones"]}
    peds_asignados = {a["id_pedido"] for a in plan_optimo["asignaciones"]}

    repartidores_libres = [r["nombre_completo"] for r in repartidores if r["id_repartidor"] not in reps_asignados]
    # pedidos_en_espera = [
    #    {"id_pedido": p["id_pedido"], "direccion": p["direccion_entrega"]}
    #   for p in pedidos if p["id_pedido"] not in peds_asignados
    # ]

    pedidos_en_espera = [
    {
        "id_pedido": p["id_pedido"],
        "direccion": p["direccion_entrega"],
        "latitud": float(p["latitud"]),
        "longitud": float(p["longitud"])
    }
    for p in pedidos if p["id_pedido"] not in peds_asignados
]

    return {
        "fuente_distancias": fuente,
        "criterio_optimizacion": criterio,
        "unidad": unidad,
        "es_matriz_balanceada": comparativa["es_balanceada"],
        "dimensiones": comparativa["dimensiones"],
        "matriz_para_solver": {
            "filas_repartidores": [r["nombre_completo"] for r in repartidores],
            "columnas_pedidos": [f"Pedido #{p['id_pedido']} ({p['direccion_entrega']})" for p in pedidos],
            "valores": matriz_objetivo
        },
        "plan_optimo_hungaro": plan_optimo,
        "plan_actual_orden_llegada": plan_actual,
        "resumen_ahorro": {
            "ahorro_criterio": comparativa["ahorro"]["absoluto"],
            "ahorro_porcentaje": comparativa["ahorro"]["porcentaje"],
            "ahorro_bob": round(plan_actual["totales"]["costo_total_bob"] - plan_optimo["totales"]["costo_total_bob"], 2),
            "ahorro_km": round(plan_actual["totales"]["distancia_total_km"] - plan_optimo["totales"]["distancia_total_km"], 2)
        },
        "sin_asignar": {
            "repartidores_en_espera": repartidores_libres,
            "pedidos_en_cola_siguiente_ola": pedidos_en_espera
        }
    }


# ============================================================================
# 3. CONFIRMAR ASIGNACIÓN EN POSTGRESQL (STORED PROCEDURE TRANSACCIONAL)
# ============================================================================

@router.post("/confirmar", status_code=status.HTTP_201_CREATED)
def confirmar_asignacion_reparto(
    datos: ConfirmarAsignacionDTO,
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Invoca sp_confirmar_asignacion_reparto con bloqueo FOR UPDATE."""
    try:
        with get_db_cursor() as cursor:
            cursor.execute(
                "CALL sp_confirmar_asignacion_reparto(%s, %s, %s, %s, %s, %s);",
                (
                    datos.id_pedido,
                    datos.id_repartidor,
                    datos.distancia_km,
                    datos.tiempo_estimado_min,
                    datos.costo_estimado_bob,
                    datos.metodo_calculo
                )
            )
        return {
            "mensaje": f"Pedido #{datos.id_pedido} asignado y bloqueado al repartidor #{datos.id_repartidor}.",
            "autorizado_por": admin["nombre"]
        }
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=f"Fallo transaccional en BD: {e.pgerror or str(e)}")


# ============================================================================
# 4. SIMULACIÓN EN VIVO: NUEVO PEDIDO / REHABILITAR REPARTIDOR (PARA DEMO A12)
# ============================================================================

@router.post("/pedidos-demo", status_code=status.HTTP_201_CREATED)
def agregar_pedido_en_mapa(
    datos: NuevoPedidoDemoDTO,
    admin: dict = Depends(requerir_administrador)
):
    """
    Solo ADMINISTRADOR. Crea un pedido pagado y listo en una nueva coordenada del mapa
    para demostrar en tiempo casi real cómo el Método Húngaro reasigna los repartidores.
    """
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT id_prenda, precio_base FROM prendas WHERE disponible = TRUE LIMIT 1;")
            prenda = cursor.fetchone()
            if not prenda:
                raise HTTPException(status_code=400, detail="No hay prendas disponibles en catálogo.")

            cursor.execute("""
                INSERT INTO pedidos (
                    id_usuario, total, estado_pago, estado_produccion,
                    comprobante_referencia, direccion_entrega, latitud, longitud
                )
                VALUES (%s, %s, 'VERIFICADO', 'LISTO_ENTREGA', 'QR-DEMO-MAPA', %s, %s, %s)
                RETURNING id_pedido;
            """, (admin["id_usuario"], prenda["precio_base"], datos.direccion_entrega, datos.latitud, datos.longitud))
            id_pedido = cursor.fetchone()["id_pedido"]

            cursor.execute("""
                INSERT INTO detalle_pedidos (id_pedido, id_prenda, talla, cantidad, precio_unitario, subtotal)
                VALUES (%s, %s, %s, 1, %s, %s);
            """, (id_pedido, prenda["id_prenda"], datos.talla, prenda["precio_base"], prenda["precio_base"]))

        return {"mensaje": "Pedido agregado al mapa y listo para reasignación", "id_pedido": id_pedido}
    except psycopg2.Error as e:
        raise HTTPException(status_code=400, detail=f"Error en BD: {e.pgerror or str(e)}")


@router.patch("/repartidores/{id_repartidor}/disponibilidad")
def cambiar_disponibilidad_repartidor(
    id_repartidor: int,
    body: DisponibilidadRepartidorDTO,
    admin: dict = Depends(requerir_administrador)
):
    """Solo ADMINISTRADOR. Libera o pausa un repartidor (útil al terminar un reparto)."""
    with get_db_cursor() as cursor:
        cursor.execute(
            "UPDATE repartidores SET disponible = %s WHERE id_repartidor = %s;",
            (body.disponible, id_repartidor)
        )
        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Repartidor no encontrado.")
    return {"id_repartidor": id_repartidor, "disponible": body.disponible}


# ============================================================================
# 5. PROBADOR DE MATRICES ARBITRARIAS (PARA PRUEBAS CRUZADAS DE CLASE 7)
# ============================================================================

@router.post("/resolver-matriz-manual")
def resolver_matriz_manual(body: MatrizManualDTO):
    """
    Permite ingresar cualquier matriz de costos (cuadrada, rectangular, con empates o ceros)
    para validar el algoritmo propio contra Solver de Excel / LINGO en pruebas cruzadas.
    """
    try:
        return comparar_optimo_vs_actual(body.matriz_costos)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
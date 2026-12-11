from typing import List, Tuple, Dict, Any


def validar_matriz(matriz_costos: List[List[float]]) -> Tuple[int, int]:
    """Valida estructura y no negatividad (protección para pruebas cruzadas)."""
    if not matriz_costos or not matriz_costos[0]:
        raise ValueError("La matriz de costos no puede estar vacía.")

    n_filas = len(matriz_costos)
    n_cols = len(matriz_costos[0])

    for i, fila in enumerate(matriz_costos):
        if len(fila) != n_cols:
            raise ValueError(f"La fila {i} tiene {len(fila)} columnas; se esperaban {n_cols}.")
        for j, valor in enumerate(fila):
            if valor is None or valor < 0:
                raise ValueError(f"Costo inválido en [{i}][{j}]: el Método Húngaro requiere costos >= 0.")

    return n_filas, n_cols


def resolver_hungaro(matriz_costos: List[List[float]]) -> Tuple[List[Tuple[int, int, float]], float]:
    """
    Implementación propia del Método Húngaro (Kuhn-Munkres O(n^3)) para minimización.
    - Balancea automáticamente matrices rectangulares con filas/columnas ficticias de costo 0.
    - Garantiza solución óptima global incluso con empates o ceros repetidos.

    Retorna:
        (asignaciones, costo_total)
        donde asignaciones es una lista de tuplas (indice_fila, indice_columna, costo).
    """
    n_filas, n_cols = validar_matriz(matriz_costos)

    # 1. Balanceo a matriz cuadrada (n x n) con costos ficticios = 0
    dim = max(n_filas, n_cols)
    matriz = [[0.0] * dim for _ in range(dim)]
    for i in range(n_filas):
        for j in range(n_cols):
            matriz[i][j] = float(matriz_costos[i][j])

    # 2. Potenciales duales (u para filas, v para columnas) y emparejamiento (1-indexado)
    u = [0.0] * (dim + 1)
    v = [0.0] * (dim + 1)
    p = [0] * (dim + 1)       # p[j] = fila asignada actualmente a la columna j
    way = [0] * (dim + 1)     # rastreo del camino aumentante

    for i in range(1, dim + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (dim + 1)
        usado = [False] * (dim + 1)

        while True:
            usado[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0

            for j in range(1, dim + 1):
                if not usado[j]:
                    costo_reducido = matriz[i0 - 1][j - 1] - u[i0] - v[j]
                    if costo_reducido < minv[j]:
                        minv[j] = costo_reducido
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j

            # Actualizar potenciales duales (equivalente al ajuste del mínimo no cubierto)
            for j in range(dim + 1):
                if usado[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta

            j0 = j1
            if p[j0] == 0:
                break

        # Invertir el camino aumentante para ampliar la asignación óptima
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    # 3. Filtrar asignaciones reales (descartando filas/columnas ficticias)
    asignaciones = []
    costo_total = 0.0
    for j in range(1, dim + 1):
        fila_idx = p[j] - 1
        col_idx = j - 1
        if fila_idx < n_filas and col_idx < n_cols:
            costo_real = float(matriz_costos[fila_idx][col_idx])
            asignaciones.append((fila_idx, col_idx, round(costo_real, 2)))
            costo_total += costo_real

    asignaciones.sort(key=lambda x: x[0])
    return asignaciones, round(costo_total, 2)


def resolver_plan_actual_orden_llegada(matriz_costos: List[List[float]]) -> Tuple[List[Tuple[int, int, float]], float]:
    """
    Simula el 'Plan Actual' sin Investigación Operativa (heurística golosa):
    conforme entra cada pedido (columna), se le asigna el repartidor libre más cercano
    en ese momento, sin optimizar el conjunto completo.
    """
    n_repartidores, n_pedidos = validar_matriz(matriz_costos)
    repartidores_ocupados = set()
    asignaciones = []
    costo_total = 0.0

    for j in range(n_pedidos):
        mejor_i = None
        mejor_costo = float("inf")
        for i in range(n_repartidores):
            if i not in repartidores_ocupados and matriz_costos[i][j] < mejor_costo:
                mejor_costo = float(matriz_costos[i][j])
                mejor_i = i

        if mejor_i is not None:
            repartidores_ocupados.add(mejor_i)
            asignaciones.append((mejor_i, j, round(mejor_costo, 2)))
            costo_total += mejor_costo

    asignaciones.sort(key=lambda x: x[0])
    return asignaciones, round(costo_total, 2)


def comparar_optimo_vs_actual(matriz_costos: List[List[float]]) -> Dict[str, Any]:
    """Ejecuta ambos métodos y devuelve el análisis comparativo de ahorro."""
    asig_optima, total_optimo = resolver_hungaro(matriz_costos)
    asig_actual, total_actual = resolver_plan_actual_orden_llegada(matriz_costos)

    ahorro_absoluto = round(total_actual - total_optimo, 2)
    ahorro_porcentaje = round((ahorro_absoluto / total_actual) * 100, 2) if total_actual > 0 else 0.0

    return {
        "es_balanceada": len(matriz_costos) == len(matriz_costos[0]),
        "dimensiones": {"repartidores": len(matriz_costos), "pedidos": len(matriz_costos[0])},
        "plan_actual": {
            "asignaciones": asig_actual,
            "costo_total": total_actual
        },
        "plan_optimo_hungaro": {
            "asignaciones": asig_optima,
            "costo_total": total_optimo
        },
        "ahorro": {
            "absoluto": ahorro_absoluto,
            "porcentaje": ahorro_porcentaje
        }
    }


if __name__ == "__main__":
    # Prueba local rápida para validar el algoritmo en consola
    matriz_ejemplo = [
        [8.0,  9.0,  25.0, 30.0],
        [9.0,  28.0, 15.0, 22.0],
        [20.0, 12.0, 11.0, 24.0],
        [35.0, 30.0, 12.0, 14.0]
    ]
    resultado = comparar_optimo_vs_actual(matriz_ejemplo)
    print("=== VALIDACIÓN MÉTODO HÚNGARO PROPIO ===")
    print("Plan Actual (orden de llegada):", resultado["plan_actual"])
    print("Plan Óptimo (Método Húngaro):  ", resultado["plan_optimo_hungaro"])
    print(f"Ahorro obtenido: {resultado['ahorro']['absoluto']} Bs ({resultado['ahorro']['porcentaje']}%)")
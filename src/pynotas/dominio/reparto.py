"""Sugerir cuántos grupos de cada tamaño formar (Python puro).

Problema de optimización entera: con ``n`` estudiantes y grupos de entre
``minimo`` y ``maximo`` integrantes, todos llenos, minimizar la cantidad de
grupos. Entre las soluciones con la menor cantidad, se elige la más pareja
(la menor suma de cuadrados de los tamaños): 20 en grupos de 4 a 6 → 5, 5, 5, 5
y no 6, 6, 4, 4.

Se resuelve exacto con programación dinámica (como el cambio de monedas): para
los tamaños de un curso es instantáneo y no necesita un solver externo.
"""

from collections import Counter

MAXIMO_ESTUDIANTES = 2000


def sugerir_grupos(n: int, minimo: int, maximo: int) -> list[tuple[int, int]] | None:
    """Bloques ``(cantidad, integrantes)``, del tamaño mayor al menor; ``None`` si no hay forma.

    >>> sugerir_grupos(36, 4, 5)
    [(4, 5), (4, 4)]
    """
    if minimo < 1 or maximo < minimo:
        raise ValueError(
            "Los integrantes deben ser al menos 1 y el mínimo no puede superar al máximo"
        )
    if n < 0 or n > MAXIMO_ESTUDIANTES:
        raise ValueError(f"La cantidad de estudiantes debe estar entre 0 y {MAXIMO_ESTUDIANTES}")
    if n == 0:
        return []

    tamanos = range(minimo, maximo + 1)
    # mejor[t] = (grupos, suma de cuadrados) para repartir exactamente t estudiantes
    mejor: list[tuple[int, int] | None] = [None] * (n + 1)
    ultimo: list[int] = [0] * (n + 1)
    mejor[0] = (0, 0)
    for t in range(1, n + 1):
        for s in tamanos:
            if s > t or mejor[t - s] is None:
                continue
            grupos, cuadrados = mejor[t - s]
            candidato = (grupos + 1, cuadrados + s * s)
            if mejor[t] is None or candidato < mejor[t]:
                mejor[t], ultimo[t] = candidato, s
    if mejor[n] is None:
        return None

    usados = Counter()
    t = n
    while t:
        usados[ultimo[t]] += 1
        t -= ultimo[t]
    return [(usados[s], s) for s in sorted(usados, reverse=True)]


def describir(bloques: list[tuple[int, int]]) -> str:
    """«4 grupos de 5 y 4 grupos de 4»."""
    partes = [
        f"{cantidad} {'grupo' if cantidad == 1 else 'grupos'} de {integrantes}"
        for cantidad, integrantes in bloques
    ]
    if len(partes) <= 1:
        return "".join(partes)
    return ", ".join(partes[:-1]) + " y " + partes[-1]

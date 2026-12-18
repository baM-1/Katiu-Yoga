"""Círculos de dependencias: componentes fuertemente conexos (algoritmo de Tarjan, sin recursión).

Un "componente" es un grupo de archivos en el que, saliendo de cualquiera, puedes llegar a todos
los demás siguiendo imports. Si el grupo tiene 2 o más, hay un círculo (de 2, 3 o más saltos).
"""


def componentes(grafo: dict[str, set[str]]) -> list[set[str]]:
    indice: dict[str, int] = {}
    bajo: dict[str, int] = {}
    en_pila: set[str] = set()
    pila: list[str] = []
    salida: list[set[str]] = []
    contador = 0
    for inicio in sorted(grafo):
        if inicio in indice:
            continue
        trabajo = [(inicio, iter(sorted(grafo.get(inicio, ()))))]
        indice[inicio] = bajo[inicio] = contador
        contador += 1
        pila.append(inicio)
        en_pila.add(inicio)
        while trabajo:
            nodo, vecinos = trabajo[-1]
            siguiente = next(vecinos, None)
            if siguiente is None:
                trabajo.pop()
                if trabajo:
                    padre = trabajo[-1][0]
                    bajo[padre] = min(bajo[padre], bajo[nodo])
                if bajo[nodo] == indice[nodo]:
                    grupo = set()
                    while True:
                        x = pila.pop()
                        en_pila.discard(x)
                        grupo.add(x)
                        if x == nodo:
                            break
                    salida.append(grupo)
            elif siguiente not in indice:
                indice[siguiente] = bajo[siguiente] = contador
                contador += 1
                pila.append(siguiente)
                en_pila.add(siguiente)
                trabajo.append((siguiente, iter(sorted(grafo.get(siguiente, ())))))
            elif siguiente in en_pila:
                bajo[nodo] = min(bajo[nodo], indice[siguiente])
    return salida

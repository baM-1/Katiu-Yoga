"""El trinquete: compara la medida de hoy con los topes y, si se pide, solo los BAJA.

Topes = la peor cifra que aceptamos. Pueden bajar (mejoramos) pero nunca subir solos.
"""

import json
import subprocess
from pathlib import Path

BLOQUEAN = [
    ("cruces_tabla", "Cruces entre temas por tablas"),
    ("cruces_codigo", "Cruces entre temas por código"),
    ("circulos", "Círculos entre archivos"),
    ("circulos_temas", "Círculos entre temas"),
    ("circulos_nucleo", "Círculos que pasan por el núcleo"),
    ("nucleo_temas", "Temas de los que depende el núcleo"),
    ("archivos_con_sql", "Archivos con SQL fuera de repositorios"),
]
AVISAN = [
    ("anidamiento", "Funciones con más de 4 niveles de bloques"),
    ("imports_sin_usar", "Imports sin usar"),
    ("puertas_sin_uso", "Puertas que nadie llama"),
    ("clases_un_metodo", "Clases de un solo método"),
]


def contar(m: dict) -> dict[str, int]:
    """De la medida completa a los números que van en la tabla."""
    numeros = {
        "cruces_tabla": sum(1 for c in m["cruces"] if c[2] == "tabla"),
        "cruces_codigo": sum(1 for c in m["cruces"] if c[2] != "tabla"),
        "circulos": len(m["circulos"]),
        "circulos_temas": len(m["circulos_temas"]),
        "circulos_nucleo": len(m["circulos_nucleo"]),
        "nucleo_temas": len(m["nucleo_depende_de"]),
        "archivos_con_sql": len(m["archivos_con_sql"]),
    }
    numeros |= {clave: len(m["avisos"][clave]) for clave, _ in AVISAN}
    return numeros


def renombres(raiz: Path, base: str) -> dict[str, list[str]]:
    """Nombre viejo → nombres nuevos, según git (R = mudanza, C = copia/partido en dos)."""
    try:
        salida = subprocess.run(
            ["git", "-C", str(raiz), "diff", "-M", "-C", "--name-status", base],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {}
    mudanzas: dict[str, list[str]] = {}
    for linea in salida.splitlines():
        partes = linea.split("\t")
        if partes[0][:1] in {"R", "C"} and len(partes) == 3:
            mudanzas.setdefault(partes[1], []).append(partes[2])
    return mudanzas


def seguir_mudanzas(topes: dict, mudanzas: dict[str, list[str]]) -> dict:
    """El tope sigue al archivo: si `a.py` pasa a `b.py`, su tope pasa con él.
    Si se parte en dos, cada pedazo hereda el tope del original."""
    nuevo = json.loads(json.dumps(topes))
    for seccion in ("archivos_grandes", "funciones_largas"):
        movido: dict[str, int] = {}
        for clave, valor in topes[seccion].items():
            ruta, _, resto = clave.partition("::")
            destinos = mudanzas.get(ruta, [])
            for d in destinos:
                movido[d + (f"::{resto}" if resto else "")] = valor
            movido.setdefault(clave, valor)  # el viejo se queda; --bajar-topes lo limpia
        nuevo[seccion] = movido
    return nuevo


def comparar(medida: dict, topes: dict) -> list[dict]:
    """Una fila por medida: hoy, tope, y si está bien (✓) o se pasa (✗)."""
    hoy = contar(medida)
    filas = []
    for clave, texto in BLOQUEAN + AVISAN:
        tope = topes["numeros"].get(clave, 0)
        bloquea = (clave, texto) in BLOQUEAN
        filas.append(
            {"clave": clave, "texto": texto, "hoy": hoy[clave], "tope": tope, "bloquea": bloquea}
            | {"ok": hoy[clave] <= tope}
        )
    filas.append(_fila_por_archivo("archivos", "Archivos de más de 300 líneas", medida, topes))
    filas.append(_fila_por_archivo("funciones", "Funciones de más de 40 líneas", medida, topes))
    return filas


def _fila_por_archivo(tipo: str, texto: str, medida: dict, topes: dict) -> dict:
    seccion = "archivos_grandes" if tipo == "archivos" else "funciones_largas"
    hoy, conocidos = medida[seccion], topes[seccion]
    faltas = [
        f"{k} ({v} líneas, {'tope ' + str(conocidos[k]) if k in conocidos else 'nuevo'})"
        for k, v in hoy.items()
        if v > conocidos.get(k, 0)
    ]
    sobra = sum(max(0, v - medida["_funcion_max"]) for v in hoy.values())
    detalle = f" · se pasan {sobra} líneas" if tipo == "funciones" else ""
    return {
        "clave": seccion,
        "texto": texto + detalle,
        "hoy": len(hoy),
        "tope": len(conocidos),
        "bloquea": True,
        "ok": not faltas,
        "faltas": faltas,
    }


def nuevos_cruces(medida: dict, topes: dict) -> list[str]:
    conocidos = {tuple(c) for c in topes.get("cruces", [])}
    return [f"{o} → {t} ({k})" for o, t, k in medida["cruces"] if (o, t, k) not in conocidos]


def bajar(medida: dict, topes: dict) -> dict:
    """Solo baja: cada número nuevo es el menor entre el tope y lo de hoy. Nunca sube."""
    hoy = contar(medida)
    nuevo = json.loads(json.dumps(topes))
    nuevo["numeros"] = {k: min(int(v), hoy.get(k, int(v))) for k, v in topes["numeros"].items()}
    for seccion in ("archivos_grandes", "funciones_largas"):
        nuevo[seccion] = {
            k: min(v, medida[seccion][k]) for k, v in topes[seccion].items() if k in medida[seccion]
        }
    actuales = {tuple(c) for c in medida["cruces"]}
    nuevo["cruces"] = [c for c in topes.get("cruces", []) if tuple(c) in actuales]
    return nuevo


def foto_inicial(medida: dict) -> dict:
    """Primera foto: lo de hoy se vuelve el tope. Solo se usa una vez, al crear topes.json."""
    foto = {
        "numeros": contar(medida),
        "cruces": medida["cruces"],
        "archivos_grandes": medida["archivos_grandes"],
        "funciones_largas": medida["funciones_largas"],
    }
    return json.loads(json.dumps(foto))  # copia: tocar los topes nunca cambia la medida

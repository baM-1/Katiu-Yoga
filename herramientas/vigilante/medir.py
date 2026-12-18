"""Junta lo leído de cada archivo y saca las medidas: cruces, círculos, núcleo, SQL, tamaños."""

import json
from fnmatch import fnmatch
from pathlib import Path

from herramientas.vigilante.grafos import componentes
from herramientas.vigilante.leer import Archivo, leer_archivo

NUCLEO = "nucleo"
ARRANQUE = "arranque"  # main.py y el registro de modelos: conectan todo, a propósito


def cargar_mapa(ruta: Path) -> dict:
    return json.loads(ruta.read_text(encoding="utf-8"))


def tema_de(ruta: str, mapa: dict) -> str | None:
    """El primer patrón que encaja manda (por eso los casos especiales van arriba)."""
    for regla in mapa["temas"]:
        if fnmatch(ruta, regla["patron"]):
            return regla["tema"]
    return None


def leer_todo(raiz: Path, mapa: dict) -> dict[str, Archivo]:
    fuente = raiz / mapa["fuente"]
    archivos = {}
    for ruta in sorted(fuente.rglob("*.py")):
        a = leer_archivo(ruta, raiz, fuente)
        archivos[a.modulo] = a
    return archivos


def _resolver(modulo: str, nombre: str | None, archivos: dict[str, Archivo]) -> str | None:
    """¿A qué archivo nuestro apunta este import? (None si es de fuera: fastapi, stdlib...)."""
    if nombre and nombre != "*" and f"{modulo}.{nombre}" in archivos:
        return f"{modulo}.{nombre}"
    partes = modulo.split(".")
    while partes:  # `import katiu.a.b` también carga katiu.a: nos quedamos con el más largo
        if ".".join(partes) in archivos:
            return ".".join(partes)
        partes.pop()
    return None


def _enlaces(archivos: dict[str, Archivo], mapa: dict):
    """Cada import interno → (origen, destino, ¿es una tabla?, nombre)."""
    clases_tabla = {c for a in archivos.values() for c in a.clases_tabla}
    for a in archivos.values():
        for modulo, nombre in a.imports:
            destino = _resolver(modulo, nombre, archivos)
            if destino is None or destino == a.modulo:
                continue
            d = archivos[destino]
            apunta_a_modulo = nombre is None or destino.endswith(f".{nombre}")
            es_tabla = (nombre in clases_tabla) or (apunta_a_modulo and bool(d.clases_tabla))
            yield a, d, es_tabla, nombre or destino


def medir(raiz: Path, mapa: dict) -> dict:
    archivos = leer_todo(raiz, mapa)
    temas = {a.ruta: tema_de(a.ruta, mapa) for a in archivos.values()}
    dueno = mapa.get("tablas", {})
    grafo: dict[str, set[str]] = {a.ruta: set() for a in archivos.values()}
    cruces: set[tuple[str, str, str]] = set()
    nucleo_a: set[str] = set()
    for a, d, es_tabla, _ in _enlaces(archivos, mapa):
        grafo[a.ruta].add(d.ruta)
        ta, td = temas[a.ruta], temas[d.ruta]
        if ta == NUCLEO and td != NUCLEO:
            nucleo_a.add(td or d.ruta)
        if _es_cruce(ta, td):
            cruces.add((a.ruta, td, "tabla" if es_tabla else "código"))  # type: ignore[arg-type]
    for a in archivos.values():
        for tabla in a.tablas_sql:
            td = dueno.get(tabla)
            if td and _es_cruce(temas[a.ruta], td):
                cruces.add((a.ruta, td, "tabla"))
    return _resumen(archivos, temas, grafo, cruces, nucleo_a, mapa)


def _es_cruce(ta: str | None, td: str | None) -> bool:
    fuera = {None, NUCLEO, ARRANQUE}
    return ta not in fuera and td not in fuera and ta != td


def _resumen(archivos, temas, grafo, cruces, nucleo_a, mapa) -> dict:
    circulos = [c for c in componentes(grafo) if len(c) > 1]
    grafo_temas: dict[str, set[str]] = {}
    for origen, td, _ in cruces:
        grafo_temas.setdefault(temas[origen], set()).add(td)
        grafo_temas.setdefault(td, set())
    circulos_temas = [c for c in componentes(grafo_temas) if len(c) > 1]
    repos = mapa.get("repositorios", ["*/repository.py"])
    con_sql = sorted(
        a.ruta for a in archivos.values() if a.tiene_sql and not _encaja(a.ruta, repos)
    )
    tope_func, tope_arch = mapa.get("funcion_max", 40), mapa.get("archivo_max", 300)
    largas = {
        f"{a.ruta}::{f.nombre}": f.lineas
        for a in archivos.values()
        for f in a.funciones
        if f.lineas > tope_func
    }
    return {
        "cruces": sorted([list(c) for c in cruces]),
        "circulos": [sorted(c) for c in circulos],
        "circulos_temas": [sorted(c) for c in circulos_temas],
        "circulos_nucleo": [sorted(c) for c in circulos if any(temas[r] == NUCLEO for r in c)],
        "nucleo_depende_de": sorted(nucleo_a),
        "archivos_con_sql": con_sql,
        "funciones_largas": dict(sorted(largas.items())),
        "archivos_grandes": {
            a.ruta: a.lineas
            for a in sorted(archivos.values(), key=lambda x: x.ruta)
            if a.lineas > tope_arch
        },
        "sin_tema": sorted(r for r, t in temas.items() if t is None),
        "avisos": _avisos(archivos, mapa),
        "_funcion_max": tope_func,
    }


def _encaja(ruta: str, patrones: list[str]) -> bool:
    return any(fnmatch(ruta, p) for p in patrones)


def _avisos(archivos: dict[str, Archivo], mapa: dict) -> dict:
    """Lo que solo avisa: no bloquea, pero dice dónde hay cosas que limpiar."""
    nido = mapa.get("anidamiento_max", 4)
    usados_fuera = _usos_externos(archivos, mapa)
    sin_usar, puertas, un_metodo, anidadas = [], [], [], []
    for a in archivos.values():
        if not a.ruta.endswith("__init__.py"):
            for local, linea in a.imports_arriba.items():
                if local not in a.nombres_usados and local not in a.todo:
                    sin_usar.append(f"{a.ruta}:{linea} {local}")
        for nombre, linea in a.publicas.items():
            if nombre not in usados_fuera.get(a.ruta, set()) and nombre not in a.todo:
                puertas.append(f"{a.ruta}:{linea} {nombre}")
        un_metodo += [f"{a.ruta} {c}" for c in a.clases_un_metodo]
        anidadas += [f"{a.ruta}::{f.nombre}" for f in a.funciones if f.anidamiento > nido]
    return {
        "anidamiento": sorted(anidadas),
        "imports_sin_usar": sorted(sin_usar),
        "puertas_sin_uso": sorted(puertas),
        "clases_un_metodo": sorted(un_metodo),
    }


def _usos_externos(archivos: dict[str, Archivo], mapa: dict) -> dict[str, set[str]]:
    """Para cada archivo: qué nombres suyos se usan desde OTRO archivo (app, tests o scripts)."""
    raiz = Path(mapa["_raiz"])
    textos = [
        (p.relative_to(raiz).as_posix(), p.read_text(encoding="utf-8"))
        for carpeta in mapa.get("usuarios_extra", [])
        for p in (raiz / carpeta).rglob("*.py")
    ]
    por_nombre: dict[str, set[str]] = {}
    for a in archivos.values():
        for n in a.nombres_usados | {nombre for _, nombre in a.imports if nombre}:
            por_nombre.setdefault(n, set()).add(a.ruta)
    usos: dict[str, set[str]] = {}
    for a in archivos.values():
        for nombre in a.publicas:
            otros = por_nombre.get(nombre, set()) - {a.ruta}
            if otros or any(nombre in t for r, t in textos if r != a.ruta):
                usos.setdefault(a.ruta, set()).add(nombre)
    return usos

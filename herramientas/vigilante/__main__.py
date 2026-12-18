"""El vigilante de arquitectura de Katiu.

    uv run python -m herramientas.vigilante                 # mide y compara con los topes
    uv run python -m herramientas.vigilante --bajar-topes   # guarda las mejoras (solo baja)
    uv run python -m herramientas.vigilante --detalle       # además, lista cada cosa medida

Sale con código 1 si una medida que bloquea se pasa de su tope (así el CI frena el merge).
"""

import argparse
import json
import sys
from pathlib import Path

from herramientas.vigilante import medir, topes

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent


def argumentos(lista: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="vigilante", description="Mide la arquitectura de Katiu.")
    p.add_argument("--raiz", type=Path, default=RAIZ, help="Raíz del repo a medir.")
    p.add_argument("--mapa", type=Path, default=AQUI / "mapa.json")
    p.add_argument("--topes", type=Path, default=AQUI / "topes.json")
    p.add_argument("--foto", type=Path, default=AQUI / "ultima-foto.json", help="JSON de salida.")
    p.add_argument("--base", default="origin/main", help="Rama contra la que buscar mudanzas.")
    p.add_argument("--bajar-topes", action="store_true", help="Guarda mejoras. Nunca sube.")
    p.add_argument("--primera-foto", action="store_true", help="Crea topes.json (una vez).")
    p.add_argument("--detalle", action="store_true", help="Lista cada cruce, círculo, etc.")
    return p.parse_args(lista)


def main(lista: list[str] | None = None) -> int:
    args = argumentos(lista)
    mapa = medir.cargar_mapa(args.mapa) | {"_raiz": str(args.raiz)}
    medida = medir.medir(args.raiz, mapa)
    args.foto.write_text(json.dumps(medida, indent=2, ensure_ascii=False) + "\n", "utf-8")

    if args.primera_foto:
        if args.topes.exists():
            print("topes.json ya existe: los topes solo se bajan (--bajar-topes).")
            return 1
        _guardar(args.topes, topes.foto_inicial(medida))
        print(f"Primera foto guardada en {args.topes}.")
        return 0

    guardados = json.loads(args.topes.read_text("utf-8"))
    mudanzas = topes.renombres(args.raiz, args.base)
    vigentes = topes.seguir_mudanzas(guardados, mudanzas)

    if args.bajar_topes:
        _guardar(args.topes, topes.bajar(medida, vigentes))
        print("Topes actualizados (solo pueden bajar).")

    filas = topes.comparar(medida, vigentes)
    _imprimir(filas, medida, vigentes, args.detalle)
    if vigentes != guardados and not args.bajar_topes:
        print("\nNota: moviste archivos con tope. Corre --bajar-topes para guardar la mudanza.")
    return 0 if all(f["ok"] for f in filas if f["bloquea"]) else 1


def _guardar(ruta: Path, datos: dict) -> None:
    ruta.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", "utf-8")


def _imprimir(filas: list[dict], medida: dict, vigentes: dict, detalle: bool) -> None:
    ancho = max(len(f["texto"]) for f in filas)
    print(f"\n{'Medida':<{ancho}}   Hoy  Tope")
    print("─" * (ancho + 14))
    for f in filas:
        marca = "✓" if f["ok"] else ("✗" if f["bloquea"] else "!")
        aviso = "" if f["bloquea"] else "  (solo avisa)"
        print(f"{f['texto']:<{ancho}}  {f['hoy']:>4}  {f['tope']:>4}  {marca}{aviso}")
    malas = [f for f in filas if f["bloquea"] and not f["ok"]]
    if any(f["clave"].startswith("cruces") for f in malas):
        print("\n✗ Cruces nuevos entre temas (archivo → tema que usa):")
        for cruce in topes.nuevos_cruces(medida, vigentes):
            print(f"   · {cruce}")
    for f in malas:
        if f.get("faltas"):
            print(f"\n✗ {f['texto']}:")
            for falta in f["faltas"]:
                print(f"   · {falta}")
    if medida["sin_tema"]:
        print(f"\n! Archivos sin tema en mapa.json: {', '.join(medida['sin_tema'])}")
    if detalle:
        print("\nDetalle completo en ultima-foto.json. Lo principal:")
        for clave in ("circulos", "circulos_temas", "nucleo_depende_de", "archivos_con_sql"):
            print(f"\n{clave}:")
            for x in medida[clave]:
                print(f"  · {x}")
    print("\nTodo bien." if not malas else "\nEl vigilante frena: algo creció. Mira arriba.")


if __name__ == "__main__":
    sys.exit(main())

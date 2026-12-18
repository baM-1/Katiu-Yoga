"""Pruebas con trampas: una mini app de mentiras (trampas/) con cada truco escondido.

Si el vigilante no encuentra alguna trampa, la prueba falla. Así sabemos que mide de verdad.
"""

import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from herramientas.vigilante import medir, topes
from herramientas.vigilante.__main__ import main

TRAMPAS = Path(__file__).parent / "trampas"
A = "src/mini/a"


@pytest.fixture(scope="module")
def medida() -> dict:
    mapa = medir.cargar_mapa(TRAMPAS / "mapa.json") | {"_raiz": str(TRAMPAS)}
    return medir.medir(TRAMPAS, mapa)


def cruces_de(medida: dict, archivo: str) -> set[tuple[str, str]]:
    return {(t, k) for o, t, k in medida["cruces"] if o == f"{A}/{archivo}"}


@pytest.mark.parametrize(
    ("archivo", "esperado"),
    [
        ("escondidos.py", ("b", "código")),  # importlib.import_module("mini.b.oculto")
        ("dunder.py", ("c", "código")),  # __import__("mini.c.todo")
        ("alias.py", ("b", "tabla")),  # import mini.b.models as bm
        ("estrella.py", ("c", "código")),  # from mini.c.todo import *
        ("dentro.py", ("c", "código")),  # import dentro de una función
        ("relativo.py", ("c", "código")),  # from ..c import todo
        ("reexport.py", ("b", "código")),  # from mini.b import Ayudante (b lo trae de c)
        ("escondidos.py", ("c", "tabla")),  # "SELECT ... FROM cosas_c" (tabla del tema c)
    ],
)
def test_encuentra_cada_import_escondido(medida, archivo, esperado):
    assert esperado in cruces_de(medida, archivo)


def test_el_reexport_tambien_cuenta(medida):
    assert ["src/mini/b/__init__.py", "c", "código"] in medida["cruces"]


def test_circulo_de_tres_saltos(medida):
    trio = sorted(f"src/mini/{t}" for t in ("a/uno.py", "b/dos.py", "c/tres.py"))
    assert trio in medida["circulos"]
    assert ["a", "b", "c"] in medida["circulos_temas"]


def test_circulo_por_el_nucleo_y_nucleo_que_depende(medida):
    assert ["src/mini/a/usa_nucleo.py", "src/mini/nucleo/base.py"] in medida["circulos_nucleo"]
    assert medida["nucleo_depende_de"] == ["a"]


def test_sql_y_tamanos(medida):
    assert f"{A}/escondidos.py" in medida["archivos_con_sql"]
    assert medida["funciones_largas"] == {f"{A}/escondidos.py::larga": 41}
    assert medida["archivos_grandes"] == {f"{A}/grande.py": 301}


def test_avisos(medida):
    avisos = medida["avisos"]
    assert f"{A}/avisos.py::profunda" in avisos["anidamiento"]
    assert f"{A}/avisos.py SoloUno" in avisos["clases_un_metodo"]
    assert "src/mini/c/tres.py:1 mini" in avisos["imports_sin_usar"]


def test_bajar_topes_nunca_sube(medida):
    base = topes.foto_inicial(medida)
    azar = random.Random(7)
    for _ in range(50):
        prueba = json.loads(json.dumps(base))
        prueba["numeros"] = {k: azar.randint(0, 20) for k in prueba["numeros"]}
        prueba["archivos_grandes"] = {k: azar.randint(250, 400) for k in base["archivos_grandes"]}
        nuevo = topes.bajar(medida, prueba)
        for k, v in nuevo["numeros"].items():
            assert v <= prueba["numeros"][k]
        for k, v in nuevo["archivos_grandes"].items():
            assert v <= prueba["archivos_grandes"][k]
        assert set(nuevo["funciones_largas"]) <= set(prueba["funciones_largas"])


def test_una_medida_que_sube_frena(medida):
    apretados = topes.foto_inicial(medida)
    apretados["numeros"]["cruces_codigo"] -= 1
    apretados["archivos_grandes"][f"{A}/grande.py"] = 300
    filas = {f["clave"]: f for f in topes.comparar(medida, apretados)}
    assert not filas["cruces_codigo"]["ok"]
    assert not filas["archivos_grandes"]["ok"]


def _git(carpeta: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


def test_el_tope_sigue_al_archivo_renombrado(tmp_path):
    repo = tmp_path / "repo"
    shutil.copytree(TRAMPAS, repo)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", ".")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base")
    rutas = ["--raiz", str(repo), "--mapa", str(repo / "mapa.json"), "--base", "main"]
    rutas += ["--topes", str(tmp_path / "topes.json"), "--foto", str(tmp_path / "foto.json")]
    assert main([*rutas, "--primera-foto"]) == 0
    _git(repo, "mv", f"{A}/grande.py", f"{A}/enorme.py")
    _git(repo, "mv", f"{A}/escondidos.py", f"{A}/ocultos.py")

    assert main(rutas) == 0  # mismo tamaño con otro nombre: no es un archivo nuevo
    assert main([*rutas, "--bajar-topes"]) == 0
    guardados = json.loads((tmp_path / "topes.json").read_text())
    assert guardados["archivos_grandes"] == {f"{A}/enorme.py": 301}
    assert guardados["funciones_largas"] == {f"{A}/ocultos.py::larga": 41}

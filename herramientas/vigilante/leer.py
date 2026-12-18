"""Lee cada archivo Python con `ast` y anota lo que importa, qué tablas toca y cómo de largo es.

No ejecuta nada de la app: solo lee el texto. Por eso puede medir sin base de datos ni servidor.
"""

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

# Palabras SQL que van justo antes del nombre de una tabla.
SQL_TABLA = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE)\s+[\"`\[]?([A-Za-z_]\w*)", re.I)
SQL_PISTA = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\b", re.I)
# Funciones de SQLModel/SQLAlchemy que construyen una consulta.
CONSULTAS = {"select", "text", "delete", "update", "insert"}
METODOS_BD = {"exec", "execute", "scalars", "scalar"}
BLOQUES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)


@dataclass
class Funcion:
    nombre: str
    lineas: int
    anidamiento: int


@dataclass
class Archivo:
    ruta: str  # relativa a la raíz del repo, con "/"
    modulo: str  # nombre de import, p. ej. katiu.students.service
    lineas: int
    imports: list[tuple[str, str | None]] = field(default_factory=list)  # (módulo, nombre)
    imports_arriba: dict[str, int] = field(default_factory=dict)  # nombre local → línea
    nombres_usados: set[str] = field(default_factory=set)
    tablas_sql: set[str] = field(default_factory=set)
    tiene_sql: bool = False
    tablas_definidas: set[str] = field(default_factory=set)  # __tablename__
    clases_tabla: set[str] = field(default_factory=set)
    publicas: dict[str, int] = field(default_factory=dict)  # puertas: nombre → línea
    clases_un_metodo: list[str] = field(default_factory=list)
    funciones: list[Funcion] = field(default_factory=list)
    todo: set[str] = field(default_factory=set)  # __all__


def nombre_modulo(ruta: Path, raiz_fuente: Path) -> str:
    partes = list(ruta.relative_to(raiz_fuente).with_suffix("").parts)
    if partes[-1] == "__init__":
        partes.pop()
    return ".".join(partes)


def _absoluto(modulo_actual: str, es_paquete: bool, nivel: int, destino: str | None) -> str:
    """Convierte `from ..b import x` en `paquete.b`."""
    if nivel == 0:
        return destino or ""
    base = modulo_actual.split(".")
    if not es_paquete:
        base = base[:-1]
    base = base[: len(base) - (nivel - 1)] if nivel > 1 else base
    return ".".join([*base, destino] if destino else base)


def _texto_fijo(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


class _Lector(ast.NodeVisitor):
    def __init__(self, archivo: Archivo, es_paquete: bool) -> None:
        self.a = archivo
        self.es_paquete = es_paquete
        self.pila: list[str] = []  # clases/funciones en las que estamos
        self.de_sqlmodel: set[str] = set()

    # ---------- imports (todas las formas) ----------
    def _anotar_arriba(self, local: str, linea: int) -> None:
        if not self.pila:
            self.a.imports_arriba[local] = linea

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.a.imports.append((alias.name, None))
            self._anotar_arriba(alias.asname or alias.name.split(".")[0], node.lineno)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        origen = _absoluto(self.a.modulo, self.es_paquete, node.level, node.module)
        for alias in node.names:
            self.a.imports.append((origen, alias.name))
            if origen.split(".")[0] in {"sqlmodel", "sqlalchemy"}:
                self.de_sqlmodel.add(alias.asname or alias.name)
            if alias.name != "*":
                self._anotar_arriba(alias.asname or alias.name, node.lineno)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        texto = _texto_fijo(node.args[0]) if node.args else None
        es_importlib = isinstance(func, ast.Attribute) and func.attr == "import_module"
        es_importlib |= isinstance(func, ast.Name) and func.id == "import_module"
        if texto and (es_importlib or (isinstance(func, ast.Name) and func.id == "__import__")):
            self.a.imports.append((texto, None))
        if isinstance(func, ast.Name) and func.id in CONSULTAS & self.de_sqlmodel:
            self.a.tiene_sql = True
        if isinstance(func, ast.Attribute) and func.attr in METODOS_BD:
            self.a.tiene_sql = True
        self.generic_visit(node)

    # ---------- nombres y SQL en texto ----------
    def visit_Name(self, node: ast.Name) -> None:
        self.a.nombres_usados.add(node.id)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self.a.nombres_usados.add(node.attr)
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and SQL_PISTA.search(node.value):
            tablas = set(SQL_TABLA.findall(node.value))
            if tablas:
                self.a.tiene_sql = True
                self.a.tablas_sql |= tablas

    def visit_Assign(self, node: ast.Assign) -> None:
        for objetivo in node.targets:
            nombre = objetivo.id if isinstance(objetivo, ast.Name) else ""
            valor = _texto_fijo(node.value)
            if nombre == "__tablename__" and valor:
                self.a.tablas_definidas.add(valor)
                if self.pila:
                    self.a.clases_tabla.add(self.pila[-1])
            lista = isinstance(node.value, ast.List | ast.Tuple)
            if nombre == "__all__" and not self.pila and lista:
                elementos = node.value.elts  # type: ignore[attr-defined]
                self.a.todo |= {t for e in elementos if (t := _texto_fijo(e))}
        self.generic_visit(node)

    # ---------- clases y funciones ----------
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if any(k.arg == "table" for k in node.keywords):
            self.a.clases_tabla.add(node.name)
        if not self.pila and not node.name.startswith("_"):
            self.a.publicas[node.name] = node.lineno
        cuerpo = [n for n in node.body if not (isinstance(n, ast.Expr) and _texto_fijo(n.value))]
        defs = [n for n in cuerpo if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
        if len(cuerpo) == 1 and len(defs) == 1:
            self.a.clases_un_metodo.append(node.name)
        for extra in [*node.decorator_list, *node.bases, *node.keywords, *node.type_params]:
            self.visit(extra)
        self.pila.append(node.name)
        for hijo in node.body:
            self.visit(hijo)
        self.pila.pop()

    def _funcion(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        if not self.pila and not node.name.startswith("_") and not node.decorator_list:
            self.a.publicas[node.name] = node.lineno
        nombre = ".".join([*self.pila, node.name])
        lineas = (node.end_lineno or node.lineno) - node.lineno + 1
        self.a.funciones.append(Funcion(nombre, lineas, _profundidad(node.body)))
        for extra in [*node.decorator_list, *node.type_params]:
            self.visit(extra)
        self.visit(node.args)
        if node.returns:
            self.visit(node.returns)
        self.pila.append(node.name)
        for hijo in node.body:
            self.visit(hijo)
        self.pila.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._funcion(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._funcion(node)


def _profundidad(cuerpo: list[ast.stmt]) -> int:
    """Cuántos bloques (if/for/with/try...) hay uno dentro de otro, como máximo."""
    mayor = 0
    for node in cuerpo:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue  # cada función se mide por su cuenta
        hijos = [h for campo in ("body", "orelse", "finalbody") for h in getattr(node, campo, [])]
        hijos += [h for m in getattr(node, "handlers", []) for h in m.body]
        hijos += [h for c in getattr(node, "cases", []) for h in c.body]
        extra = 1 if isinstance(node, BLOQUES) else 0
        mayor = max(mayor, extra + _profundidad(hijos))
    return mayor


def leer_archivo(ruta: Path, raiz_repo: Path, raiz_fuente: Path) -> Archivo:
    texto = ruta.read_text(encoding="utf-8")
    archivo = Archivo(
        ruta=ruta.relative_to(raiz_repo).as_posix(),
        modulo=nombre_modulo(ruta, raiz_fuente),
        lineas=len(texto.splitlines()),
    )
    _Lector(archivo, ruta.name == "__init__.py").visit(ast.parse(texto, filename=str(ruta)))
    return archivo

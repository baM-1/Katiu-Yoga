# Arquitectura

## En una frase
Un **monolito modular**: una sola app desplegable, dividida por dominios (alumnos, clases,
asistencia, pagos...), y dentro de cada dominio, tres capas con responsabilidades separadas.

## Capas

```mermaid
flowchart TD
    K[📱 Kat en el móvil] -->|toque / HTMX| R[routes.py<br/>HTTP → HTML]
    R --> S[service.py<br/>reglas del negocio]
    S --> Rep[repository.py<br/>consultas]
    Rep --> DB[(SQLite)]
    Sch[⏰ Recordatorios programados] --> S
```

| Capa | Responsabilidad | Prohibido |
|---|---|---|
| `routes.py` | Recibir la petición, validar la entrada, llamar al service y devolver HTML o un fragmento HTMX | Tocar la BD, calcular reglas de negocio |
| `service.py` | Reglas del negocio: "¿cuánto debe?", "genera las clases de la semana" | Importar nada de FastAPI |
| `repository.py` | Leer y escribir en la BD | Decidir reglas |

**Por qué:** si la lógica no sabe nada de HTTP, se prueba con un test de una línea y sin
servidor, y la puede reutilizar cualquier otro "cliente" (el programador de recordatorios, un
script, una futura API JSON) sin copiar código.

**Dirección de las dependencias:** siempre hacia abajo. `routes` conoce a `service`, `service`
conoce a `repository`, y nunca al revés. `core/` puede ser usado por todos, pero `core/` no
importa ningún módulo de dominio.

## Módulos (por dominio, no por tipo de archivo)
Agrupar por dominio (`students/` con sus modelos, rutas y plantillas) en lugar de por tipo
(`models/`, `routes/`...) hace que una funcionalidad viva en una sola carpeta. Si algún día un
módulo necesitara vivir aparte (por ejemplo, `reminders` como un worker), ya tiene sus fronteras
dibujadas: se mueve la carpeta y se cambia la llamada directa por una cola o una API.

## Camino de escalado
1. **Hoy:** un proceso + SQLite (WAL) + un servidor pequeño.
2. **Varias profes o ubicaciones:** `teacher_id` / `location_id` y PostgreSQL (con SQLModel el
   cambio es casi solo la `DATABASE_URL`).
3. **App nativa o integraciones:** los mismos services expuestos como API JSON (FastAPI genera
   la documentación OpenAPI sola).

Decisiones: [ADR-0001](adr/0001-monolito-modular.md).

## El vigilante
Una herramienta que **mide** si la arquitectura de arriba se cumple, para que no se vaya
estropeando sin darnos cuenta. Vive en `herramientas/vigilante/` (fuera de la app: no se
despliega) y solo lee el código con `ast`; no arranca nada ni toca la base de datos.

```bash
uv run python -m herramientas.vigilante                # tabla: medida · hoy · tope · ✓/✗
uv run python -m herramientas.vigilante --detalle      # además, cada cruce y círculo
uv run python -m herramientas.vigilante --bajar-topes  # guarda mejoras (solo baja)
```

**Temas** (`herramientas/vigilante/mapa.json`): cada carpeta de `src/katiu/` es un tema
(hoy, clases, asistencia, flow, alumnos, dinero, ajustes, acceso, admin, bitácora, importar,
recordatorios). `core/` es el **núcleo**. `main.py` y `core/all_models.py` son el **arranque**:
enchufan todo a propósito y no cuentan.

**Qué mide:** cruces entre temas (por tablas: usar el modelo o el SQL de otro tema; por código:
importar algo de otro tema), círculos (archivos o temas que se necesitan en redondo), de qué
temas depende el núcleo (debería ser 0), archivos con SQL fuera de un `repository.py`,
archivos de más de 300 líneas y funciones de más de 40. Avisa (sin frenar) de anidamiento > 4,
imports sin usar, funciones públicas que nadie usa desde fuera y clases de un solo método.

**Topes (trinquete):** `topes.json` guarda la peor cifra aceptada. Si una medida que bloquea
sube, el comando sale con error y **el CI frena el merge**. Bloquean: cruces, círculos, núcleo →
temas, SQL fuera de repositorios, archivos nuevos > 300 o viejos que crecen, funciones nuevas
> 40 o viejas que crecen. `--bajar-topes` nunca sube un número. Si mueves un archivo, su tope
lo sigue (lo detecta `git diff -M` contra `origin/main`); corre `--bajar-topes` para guardarlo.
**Subir un tope es una decisión:** se edita `topes.json` a mano y se explica en el PR.

Las trampas de `tests/vigilante/trampas/` comprueban que encuentra imports escondidos
(`importlib`, `__import__`, alias, `import *`, dentro de funciones, relativos, re-exports),
círculos de 3 saltos, círculos por el núcleo, SQL a tablas ajenas y tamaños límite.

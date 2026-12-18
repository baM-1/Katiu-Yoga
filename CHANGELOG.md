# Changelog

Todos los cambios relevantes de este proyecto se documentan aquí.
Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) ·
Versionado: [SemVer](https://semver.org/lang/es/).

## [Sin publicar]

### Cambiado (petición de Kat, 18 dic)
- **Quitar clases, pasadas o futuras** (ADR-0011). Botón «Quitar esta clase» en cada clase
  particular y «Cambiar o quitar» en cada clase de Flow. La clase desaparece de Hoy, Clases
  pasadas, Flow y Dinero. Si tenía gente apuntada se borra su lista; si había cobros, la app
  avisa antes y pide «Sí, quitarla». Solo esa clase; para todas las semanas, «Pausar horario».
- **Más → Clases quitadas** para recuperarlas. Migración `c3d4e5f6a7b8`
  (`flow_classes.removed`).

### Añadido (vigilante de arquitectura)
- **`herramientas/vigilante/`**: mide cruces entre temas, círculos, núcleo, SQL fuera de
  repositorios y tamaños, con topes que solo bajan. Corre en el CI. No cambia nada de la app.

### Cambiado (mejoras pedidas por Kat, 6 dic)
- **Nada se marca solo.** Las clases de Flow ya no cuentan como dadas al pasar: Kat toca «Di»
  o «No di». Las que ya pasaron y siguen sin marcar salen en Hoy → **Por apuntar**.
- **Clase extra de Flow desde la pestaña Flow** (otro día u otra hora), con precio y minutos
  opcionales. Las extra se pueden borrar; las del contrato no (para eso está «No di»).
- **Clases pasadas** (Hoy → botón abajo, y «Por apuntar»): abrir una clase particular de los
  últimos 60 días y marcar a quien vino y lo que pagó. Lo no pagado queda en «Me deben».
- **Precio de Flow en Más → Tarifas**, editable. Cambia solo las clases futuras sin marcar.
  Se guarda en la tabla nueva `app_settings` (migración `b2c3d4e5f6a7`).
- **Pantalla en blanco al abrir en el móvil:** las fuentes ya no vienen de Google (bloqueaban
  el pintado con mala cobertura); el service worker espera la red 8 s como mucho y si no,
  enseña «Despertando la app…» y reintenta solo; al volver tras 20 min fuera, la app se
  recarga sola si no hay un formulario abierto.

### Añadido (Dinero con desglose)
- **Pestaña Dinero** arriba con los mismos bloques que Hoy (Particulares y Flow: Cobré · Me
  deben · Si cobro todo). Debajo: quién debe de los alumnos (como antes) y **Flow · cortes**,
  cada corte con sus clases dadas, pagos, lo que falta y «Flow me pagó» ahí mismo.

### Añadido (Flow y panel de Hoy)
- **Pestaña Flow** (nueva, abajo): las clases de martes, miércoles y jueves a las 9:00 (45 min,
  20 €) salen solas. Kat marca «Di» o «No di»; hora y precio se cambian por clase. Corte del 25
  al 24 con su total, «Flow me pagó» (fecha y cantidad) y la lista de cortes pagados o
  pendientes. ADR-0010.
- **Hoy es un panel:** la clase más próxima (particular o Flow) resaltada con **Confirmo**,
  próximas particulares y de Flow por separado, y "Tu mes en números": ingresos totales
  (particulares + Flow) y, por separado, clases dadas, asistencias, media por clase, alumnos
  activos, ingresos y lo que Flow debe, todo con ↑↓ frente al mismo tramo del mes anterior.
  Aniversarios de los próximos 30 días.
- **Refresco visual** según las referencias de Lalo: bloque oscuro con curvas de nivel, números
  grandes en coral, botón píldora coral, baldosas menta/coral/sol y barra inferior flotante.
- Las clases de Flow que ya terminaron cuentan solas como dadas; Kat solo marca «No di».
- **Dinero por fuente** en Hoy, particulares y Flow por separado: Cobré (con ↑↓), Me deben y
  Si cobro todo, con una barra de lo cobrado frente a lo pendiente.
- **«+ Nueva clase»** en Hoy: clase esporádica, particular o de Flow, con su precio y duración.
- Migración `9e3f4a5b6c7d`: tablas `flow_classes` y `flow_payments`, y `class_sessions.confirmed`.
- Migración `a1b2c3d4e5f6`: `flow_classes.extra` (varias clases de Flow el mismo día) y
  `class_sessions.price_fixed`.

### Añadido (cambios de horario)
- **Cancelar una clase concreta** desde Pasar lista ("Cancelar o mover esta clase"). Se marca
  como cancelada (no se borra), sale tachada en Hoy y se puede reactivar. ADR-0009.
- **Mover una clase solo esa semana** a otro día u hora. El horario fijo no cambia.
- **Cambiar día u hora de una clase fija** en Más → Horario. Vale de hoy en adelante.
- Migración `8d2e3f4a5b6c`: columna `class_sessions.cancelled` y nuevas acciones de auditoría.

### Añadido (Dinero: quién debe)
- **Pestaña Dinero** deja de ser un cartel "próximamente": muestra cuánto le deben a Kat en
  total y la lista de alumnos que vinieron a clase y la tienen en «€ Pendiente», de quien más
  debe a quien menos (incluye inactivos). El importe es el mismo que "Debe X €" de la ficha.
- Al tocar un alumno: sus clases sin pagar (fecha, hora, precio), **Cobrar** una a una o
  **Cobrar todo**, y **Recordar** por WhatsApp con el mensaje ya escrito (Kat lo revisa y envía).
- Los cobros desde Dinero quedan en el registro de actividad (sin datos personales).

### Corregido (tarifa por alumno)
- **Al pasar lista se cobraba el precio de la clase, no la tarifa del alumno.** Ahora manda la
  tarifa de grupo de cada alumno (Reggio 21 €, Normal 30 €…). Solo hacia adelante. ADR-0008.
- Los errores de formularios HTMX (422) ya se muestran en pantalla (htmx 2 no los pintaba).

### Añadido (tarifa por alumno)
- **Más → Tarifas:** crear, cambiar nombre/precio y archivar tarifas desde la app.
- **Precio puntual** en Pasar lista ("cambiar precio") mientras la clase está pendiente.
- Etiqueta de tarifa (p. ej. "Grupo Reggio") en la tarjeta de Pasar lista.
- Ficha: el campo pasa a llamarse **Tarifa de grupo** y ofrece primero las de grupo.
- Alumno nuevo → tarifa Normal por defecto.
- Migración `7c1d2e3f4a5b`: 7 alumnos del Excel pasan a "Grupo Reggio · clase suelta" y los que
  no tenían tarifa, a Normal. Nuevas acciones de auditoría de precios y tarifas.

### Añadido (Panel de Admin)
- **Panel de Admin** en `/admin`, solo para usuarios con `is_admin` (los demás ven un 404).
  Se llega desde Más → Panel de Admin. ADR-0007.
- **Usuarios:** alta, contraseña nueva, activar/desactivar. Nadie puede desactivarse a sí mismo
  y siempre queda un admin activo.
- **Registro de actividad** (`audit_events`, solo añadir): entradas y fallos, fichas, asistencia,
  cobros, horario, usuarios y exportaciones. Sin datos personales ni de salud.
- **Estado de la copia de seguridad** leyendo las métricas de Litestream (`127.0.0.1:9090`).
- **Exportar a Excel** (alumnos, clases, asistencias, pagos, bonos, tarifas, horario). Las notas
  de salud solo si se marcan.
- `scripts/make_admin.py` para dar acceso de admin desde la terminal del servidor.

### Añadido (primeras observaciones de Kat)
- **Editar ficha de alumno**: nombre, teléfono, email, fechas, ubicación, tarifa habitual,
  salud, notas, activo/inactivo y consentimiento de WhatsApp (guarda la fecha; se borra al
  retirarlo). Valida antes de guardar y conserva lo escrito si hay un error.
- **Manual de una hoja (A4)** para Kat en `docs/manual/` (HTML fuente + PDF).

### Cambiado (primeras observaciones de Kat)
- Textos sin surf: yoga y sánscrito con humor. La ola decorativa pasa a ser un divisor con la
  estrella del logo.
- Logo en SVG (nítido a cualquier tamaño).
- Service worker: estáticos con *stale-while-revalidate* y versión `katiu-v2`, para que los
  cambios de diseño lleguen al móvil sin reinstalar.

### Añadido (piloto)
- **Despliegue en Fly.io** (París): `Dockerfile` multietapa sin datos ni secretos, `fly.toml`
  con health check en `/salud` y apagado automático. ADR-0006.
- **Copia continua con Litestream** a Cloudflare R2 (UE) y restauración automática al arrancar
  en un disco vacío (`deploy/start.sh`).
- **Despliegue continuo** con GitHub Actions cuando la CI pasa en `main` (requiere
  `FLY_API_TOKEN`).
- Guía paso a paso en `docs/DEPLOY.md`.

### Cambiado (piloto)
- SQLite espera hasta 5 s al candado (`busy_timeout`) para convivir con Litestream.

### Cambiado
- Tarifa especial **Grupo Reggio · clase suelta (21 €)** como plan activo. El resto de clases
  grupales siguen a 30 €.

### Añadido (Fase 2: pasar lista en 3 toques)
- **Login** con argon2id, sesión en una cookie firmada (30 días), CSRF en todos los POST, límite
  de 5 intentos cada 15 minutos y cabeceras de seguridad (CSP estricta, HSTS en producción).
  ADR-0004.
- **Hoy**: las clases del día y las próximas, generadas solas a partir del horario fijo.
- **Pasar lista**: un toque marca "vino", otro marca "pagado" (en efectivo por defecto),
  habituales de la franja primero, buscador instantáneo, alta rápida sin salir de la pantalla y
  totales en vivo (cobrado y pendiente).
- **Alumnos**: lista con buscador, ficha (datos, salud protegida, saldo, historial) y botón de
  WhatsApp.
- **Más → Horario**: añadir o pausar clases fijas y crear clases extra puntuales. ADR-0005.
- **Contraseña**: cambiarla desde la app.
- **PWA instalable**: manifest, service worker (estáticos en caché, páginas con la red primero,
  aviso sin conexión) e iconos.
- Paleta **"Marea turquesa"** con tokens de marca y roles, modo oscuro "mar de noche",
  componentes documentados en `docs/DESIGN_SYSTEM.md` y página `/_estilo`.
- Scripts `bootstrap.py` (tarifas, horario de viernes a las 9:00 y a las 10:15, y usuario) y
  `seed_demo.py` (datos ficticios).
- 85 tests.


### Añadido (Fase 1: cimientos y datos limpios)
- Modelo de datos con SQLModel: planes, horario recurrente, clases, alumnos, asistencias, pagos,
  bonos y registro de recordatorios. Diagrama ER en `docs/DATA_MODEL.md` y ADR-0003.
- Catálogo de tarifas 2026: individual presencial y online, y grupal, con clase suelta y bonos de
  4 y 8 clases (60 días).
- `core/money.py` (céntimos y formato en euros), `core/db.py` (SQLite en modo WAL con claves
  foráneas activadas) y un repositorio base con repositorios por módulo.
- Migraciones con Alembic (esquema inicial) y un test que comprueba que coinciden con los modelos.
- `scripts/import_excel.py`: importación idempotente del Excel con limpieza de teléfonos
  (E.164), nombres, fechas en texto y filas corridas, más un informe de anomalías y un cuadre con
  RESUMEN_MENSUAL.
- 51 tests (reglas de limpieza, dinero, importación, idempotencia y migraciones) sobre un Excel
  ficticio.

### Corregido
- La lectura de CATALOGOS mezclaba sus dos tablas porque repiten la cabecera "Tipo_de_clase".

## Fase 0

### Añadido
- Fase 0: esqueleto del proyecto con uv y Python 3.13, organizado como monolito modular
  (`core`, `students`, `classes`, `attendance`, `payments`, `dashboard`, `reminders`).
- App FastAPI con la página "Hola Kat 🌊" y el endpoint `/salud`.
- Identidad visual de Katiu Yoga (ADR-0002): paleta oficial, logo y tipografías Newsreader + Inter,
  con modo oscuro "bosque de noche".
- Configuración con pydantic-settings y `.env.example`.
- Calidad: ruff (lint + formato), pyright, pytest y pre-commit, con un hook que bloquea
  Excel, CSV, bases de datos y `.env`.
- CI en GitHub Actions: lint, formato, tipos y tests en cada PR.
- Documentación: README, `docs/ARCHITECTURE.md`, ADR-0001 y ADR-0002.

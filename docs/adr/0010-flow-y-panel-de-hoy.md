# ADR-0010: Flow (clases por contrato) y panel de Hoy

- **Estado:** aceptada (valores por defecto pendientes de confirmar con Kat)
- **Fecha:** 2026-12-02

## Contexto
Kat da clases por contrato en el recinto **Flow**: 20 € por clase, 45 min, martes, miércoles y
jueves de 9:00 a 9:45. Flow le paga por periodos que van **del día 25 al 24** del mes siguiente.
Esas clases no tienen alumnos que paguen: paga el recinto. Además, Lalo pidió que Hoy sea un
panel: lo próximo (con un botón «Confirmo») y los números del mes comparados con el anterior.

## Decisión
- **Módulo propio `flow/`** con dos tablas: `flow_classes` (una por día, con estado
  pendiente / di / no di, precio y hora copiados al crearla) y `flow_payments` («Flow me pagó»:
  periodo, fecha y cantidad). No reutiliza `class_sessions` porque allí todo gira alrededor de
  alumnos y asistencias; aquí no hay ni unos ni otras.
- **Las clases salen solas** (martes, miércoles y jueves) desde el inicio del periodo actual
  hasta dos semanas por delante, igual que el horario. Kat marca «Di» o «No di». Un festivo es
  simplemente «No di». Hora y precio se pueden cambiar clase a clase.
- **Una clase de Flow que ya terminó cuenta sola como dada** (Lalo, 2026-12-02: Kat da
  siempre mar/mié/jue). Kat solo marca las excepciones con «No di»; esas no se tocan.
- **«+ Nueva clase» en Hoy:** clase esporádica particular o de Flow, con fecha, hora, minutos y
  precio. En Flow queda como `extra` (no frena la generación de la de las 9:00). En una
  particular, si Kat pone precio, se guarda con `price_fixed` y manda sobre la tarifa de cada
  alumno (ADR-0008); sin precio, todo sigue igual que antes.
- **Periodo = mes en que termina:** del 25 nov al 24 dic es "diciembre". El 24 es el último día
  que cuenta; el 25 empieza el siguiente.
- **Lo que Flow debe no se guarda:** se calcula (clases dadas × precio − pagos), como el saldo
  de los alumnos. "Por cobrar" en Hoy solo suma **cortes cerrados**: el periodo en curso aún
  no se le puede reclamar a Flow.
- **«Confirmo»** en la clase más próxima: en una particular marca `class_sessions.confirmed`
  (solo informativo, no toca cobros). En una de Flow equivale a «Di» (cuenta para el corte; si
  al final no se da, Kat la cambia a «No di» en la pestaña Flow).
- **Comparación justa con el mes anterior:** el mes en curso se compara con el **mismo tramo**
  del anterior (1–2 dic contra 1–2 nov), no con el mes entero. Particulares por mes natural;
  Flow por su corte, para que el número de Hoy y el de la pestaña Flow sean siempre el mismo.
  Ingresos totales = particulares + Flow.
- **El dinero en tres cajones** (Lalo, 2026-12-02), sin mezclarlos:
  **Cobré** (lo que entró este mes por fecha de pago, alumnos + Flow, con ↑↓),
  **Me deben** (clases dadas sin pagar: el total de Dinero + cortes de Flow cerrados sin pagar)
  y **Espero cobrar** (me deben + el corte de Flow en curso entero: dadas y por dar, menos lo
  ya pagado). Por eso las clases de Flow se generan siempre hasta el final del corte.
- **Cinco pestañas abajo** (Hoy, Flow, Alumnos, Dinero, Más): caben en 360 px de ancho con
  objetivos táctiles de más de 64 px.

## Alternativas descartadas
- **Flow como un plan más del horario:** mezclaría el dinero del recinto con el de los alumnos
  en Dinero y en los saldos.
- **Guardar el total del corte:** dos números que se pueden contradecir.
- **Sin auditoría todavía:** marcar Flow no entra en el registro de actividad (no hay datos
  personales y añadir acciones exige migrar el enum). Se puede añadir si hace falta.

# ADR-0011: Quitar clases (pasadas o futuras) y recuperarlas

- **Estado:** aceptada (sustituye la parte de «cancelar» de ADR-0009)
- **Fecha:** 2026-12-18

## Contexto
Kat: «Quiero poder quitar clases de mi app, tanto pasadas que ya di o no di como futuras que no
daré». Antes, una particular cancelada seguía tachada en Hoy y solo se podía cancelar si nadie
estaba marcado. En Flow, «No di» la dejaba en la lista y solo las extra se podían borrar.

## Decisión (acordada con Lalo)
- **Un botón «Quitar esta clase»** visible en cada clase particular (dentro de la clase) y en
  cada clase de Flow («Cambiar o quitar»). Sirve para pasadas y futuras.
- **Quitar marca, no borra** (`class_sessions.cancelled`, `flow_classes.removed`): si se
  borrara, el horario o el contrato la volverían a crear solos.
- **Desaparece** de Hoy, Clases pasadas, Flow y Dinero.
- **Particulares con gente:** se borra su lista. Si nadie pagó, sin preguntar. Si había cobros,
  la app avisa («Había 30 € cobrados… ¿Sí, quitarla?») y, con el sí, borra también esos cobros.
  Así Dinero y los saldos de cada alumna siguen cuadrando (el saldo se calcula, no se guarda).
- **Solo esa clase.** Para quitar todas las semanas, el enlace lleva a «Pausar horario».
- **Más → Clases quitadas** (90 días atrás y futuras) con «Recuperar». Una particular vuelve
  vacía; una de Flow vuelve tal como estaba (Di / No di / sin marcar).
- Una extra de Flow quitada no impide crear otra a la misma hora (se sustituye).
- Todo queda en el registro de actividad.

## Alternativas descartadas
- **Borrar la fila de verdad:** el generador la recrearía y no habría «deshacer».
- **Seguir bloqueando si hay gente marcada:** obligaba a Kat a desmarcar una a una.

# Spec — Pilares Diferenciadores v1.2 (`contacto_optimo`, `resiliencia` y `delta_cambio_regla`)

**Triage Label:** `ready-for-agent`  
**Rama objetivo:** `data/ml`  
**Versión de contrato:** `schema_version: "1.2"` (100% aditivo y retrocompatible)

---

## Problem Statement

Los gestores de cobranzas de Millennium (Lizzo / Lima Bikes) enfrentan tres cuellos de botella operativos incluso cuando ya cuentan con un ranking de probabilidad de atraso ($\ge 7$ días) en 3 carriles:

1. **Baja contactabilidad y riesgo vial:** Al no saber en qué bloque del horario comercial suele estar detenida cada unidad ni en qué día de la semana liquida habitualmente su cuota, los gestores llaman en horas pico mientras el vehículo está en movimiento (`drive`), reduciendo la tasa de contacto efectivo y exponiendo al conductor y pasajero a riesgo vial.
2. **Ofertas financieras genéricas:** Tratar por igual a un contrato nuevo en curva de adaptación (`1–12` cuotas) y a un contrato veterano (`53+` cuotas, con alto patrimonio invertido y acuerdos previos cumplidos) desperdicia oportunidades de recuperación rápida sin penalidades ni bloqueos.
3. **Opacidad ante cambios de política en vivo:** Cuando el área de negocio modifica un umbral de cobranzas (como el cambio de regla anunciado durante la hackathon), el equipo no ve de inmediato cuántas alertas subieron, bajaron o cambiaron de carril frente a la corrida anterior.

---

## Solution

Incorporar una **capa diferenciadora post-modelo** (sin alterar las features del LightGBM ni arriesgar sobreajuste en el `Recall@20%`) que enriquece los artefactos de salida `v1.2` con tres bloques aditivos:

1. **Ventana de Baja Operación Vehicular — Seguridad Vial (`contacto_optimo`):** Agrupa la telemetría GPS únicamente en 4 bloques comerciales amplios (`08:00-11:00`, `11:00-14:00`, `14:00-17:00`, `17:00-19:00`, hora `America/Lima`), exige cobertura GPS válida (candado contra `offline_duration` que emite `"SIN_VENTANA_CONFIABLE"`), selecciona automáticamente el canal (`LLAMADA_PREVENTIVA` si el movimiento en la franja es `< 20%`, o `WHATSAPP_CORTO_1_DIGITO` con respuestas `1/2/3`), y lo combina con el `dia_habitual_pago` calculado estrictamente desde el historial de pagos previo al corte.
2. **Score de Resiliencia y Patrimonio en Juego (`resiliencia`):** Clasifica cada contrato en `NUEVO_1_12`, `CONSOLIDADO_13_52` o `VETERANO_53_PLUS`, reporta sus `cuotas_pagadas` y `acuerdos_completados` al corte, y asigna una `oferta_sugerida` configurable según el patrimonio invertido.
3. **Delta del Cambio de Regla en Vivo (`delta_cambio_regla`):** Al re-ejecutar el pipeline tras cambiar parámetros de negocio, compara automáticamente el resumen actual contra el previo y exporta el delta de alertas, protegidos y distribución por carril.

---

## User Stories

1. As a collections agent, I want to see the commercial-hours low-operation window (`08:00-11:00`, `11:00-14:00`, `14:00-17:00`, `17:00-19:00`) for each alerted vehicle, so that I avoid calling while the unit is actively driving and protect road safety.
2. As a collections agent, I want the system to tell me whether to place a `LLAMADA_PREVENTIVA` or send a `WHATSAPP_CORTO_1_DIGITO`, so that I do not interrupt continuous shifts with unanswered phone calls.
3. As a collections agent, I want the short WhatsApp channel to provide a 1-digit quick-reply prompt (`1: Todo bien / 2: Vehículo en taller / 3: Solicitar acuerdo`), so that the driver can reply safely when stopped.
4. As a collections agent, I want to see each contract's `dia_habitual_pago` alongside its contact window, so that I reach out 24–48 hours before the day the contract actually settles its installment.
5. As a collections agent, I want contracts without reliable GPS coverage to display `SIN_VENTANA_CONFIABLE` instead of a fabricated time slot, so that I am never misled into treating telemetry silence as vehicle inactivity.
6. As a collections agent, I want to filter the Top 20% queue by current commercial time slot (`Llamar AHORA`, `08-11`, `11-14`, `14-17`, `17-19`, `Solo WhatsApp`), so that I immediately know who to call right now without opening dozens of individual cards.
7. As a collections agent, I want to see each contract's `segmento_antiguedad`, `cuotas_pagadas`, and `acuerdos_completados`, so that I understand how much equity the customer has built in the vehicle before negotiating.
8. As a collections agent, I want an actionable `oferta_sugerida` tailored to the contract's resilience and tenure, so that I offer an express split-payment plan to veteran contracts (`53+` installments) instead of harsh penalties.
9. As a collections agent, I want new contracts (`1–12` installments) to receive an early accompaniment offer, so that drivers transitioning from renting to leasing stay on track during their adaptation curve.
10. As a collections agent, I want consolidated contracts (`13–52` installments) to receive a preventive rescheduling plus Rescue Target offer, so that temporary cash-flow dips do not turn into 7+ day arrears.
11. As a risk analyst, I want `contacto_optimo`, `resiliencia`, and `delta_cambio_regla` to run strictly post-model, so that the LightGBM `Recall@20%` and uplift metrics remain unaffected by heuristic features.
12. As a risk analyst, I want `pct_tiempo_en_movimiento_franja` normalized fairly across 2-hour (`17:00-19:00`) and 3-hour blocks using valid GPS-covered duration, so that the evening block is never artificially favored just for being shorter.
13. As a risk analyst, I want `dia_habitual_pago`, `cuotas_pagadas`, and `acuerdos_completados` computed strictly up to the cutoff timestamp, so that zero future payment information leaks into any historical or final evaluation.
14. As a risk analyst, I want contracts with fewer than 2 completed payments to fall back transparently to their habitual due day (`fecha_esperada`) for `dia_habitual_pago`, so that every contract has a valid day recommendation without nulls or leakage.
15. As a risk analyst, I want the pipeline to emit `delta_cambio_regla` automatically when rules change between consecutive runs, so that I can quantify the exact operational impact (`+/-` alerts, `+/-` protected, `+/-` per lane) in under 60 seconds.
16. As a risk analyst, I want the first run (when no previous summary exists) to emit `delta_cambio_regla: null` cleanly, so that initial execution never fails or invents baseline deltas.
17. As a business / QA owner, I want the channel threshold (`< 20%` movement for preventive call), minimum GPS coverage days per block, and resilience offers to be configurable in the business rules file, so that policy adjustments require zero code edits.
18. As a business / QA owner, I want an automated output validator to reject any alert containing a time slot outside commercial hours (`08:00–19:00`), a non-`null` movement percentage on `SIN_VENTANA_CONFIABLE`, or missing `contacto_optimo`/`resiliencia` fields, so that broken artifacts never reach Backend or Frontend.
19. As a privacy / compliance reviewer (Ley N.° 29733), I want contact windows restricted exclusively to 4 broad commercial-hour blocks computed on vehicle telemetry without coordinates, addresses, exact minutes, or nighttime routines, so that no personal routine or home location can ever be reconstructed.
20. As a frontend developer, I want `contacto_optimo` and `resiliencia` to be present even in `BASELINE_SOLO_PAGOS` mode (with real `dia_habitual_pago` and `resiliencia` from Excel, and `SIN_VENTANA_CONFIABLE` / `SIN_GPS` for GPS fields), so that I can build and test the live agenda tabs immediately without waiting for GPS parquets.
21. As a backend developer, I want the new fields to be strictly additive under `schema_version: "1.2"`, so that existing API endpoints keep working without breaking changes while enabling optional `franja` and `canal` query filters.
22. As a hackathon judge, I want to see a live rule threshold change re-run in one command and display the exact `delta_cambio_regla` alongside the live agenda tabs, so that I can verify operational readiness beyond a static CSV.

---

## Implementation Decisions

* **Separación arquitectónica Modelo vs. Post-Modelo:** El entrenamiento y scoring del clasificador LightGBM (Bloques A–D) permanece intacto. Los tres pilares diferenciadores se calculan en los módulos existentes de ingeniería de señales (pagos y GPS), reglas de cobranza configurables, explicabilidad/triage, exportación de artefactos y auditoría de salidas.
* **Cálculo de `dia_habitual_pago` y atributos de `resiliencia` (módulo de features de pagos):**
  * Todo cálculo opera estrictamente sobre la fotografía *anti-leakage* al corte (`<= fecha_corte`), excluyendo cuotas `Refinanciada`.
  * `cuotas_pagadas`: conteo de cuotas completadas al corte (`pagada_al_corte == True`).
  * `acuerdos_completados`: conteo de cuotas `Fraccionada` completadas al corte.
  * `dia_habitual_pago`: nombre del día en español (`Lunes`..`Domingo`) correspondiente a la moda del día de semana de `fecha_completo` (si existen $\ge 2$ pagos completados al corte); si hay $< 2$ pagos completados, usa la moda del día de semana de `fecha_esperada` del historial/ventana del contrato (desempate determinista por orden semanal).
* **Cálculo de franjas comerciales de baja operación vehicular (módulo de features GPS):**
  * Considera únicamente tramos válidos (excluyendo `gps_spike`) con timestamp en `America/Lima` `<= fecha_corte` dentro de los últimos 30 días y estrictamente dentro de `08:00–19:00`:
    * `08:00-11:00` (`[8, 11)`)
    * `11:00-14:00` (`[11, 14)`)
    * `14:00-17:00` (`[14, 17)`)
    * `17:00-19:00` (`[17, 19)`)
  * Por cada bloque, calcula la cobertura en días distintos con reporte GPS válido (`duracion_mov_seg + duracion_detenido_seg > 0`) y el porcentaje normalizado de movimiento: `pct_mov = (sum(duracion_mov_seg) / sum(duracion_mov_seg + duracion_detenido_seg)) * 100`. Esta razón elimina cualquier sesgo entre el bloque de 2 h (`17:00-19:00`) y los bloques de 3 h.
  * **Candado contra `offline_duration` / baja cobertura:** Un bloque solo es elegible si cumple el mínimo de días con cobertura válida configurado (por defecto `>= 3` días en 30 d) y no está dominado por `SIN_SENAL`. Si ningún bloque cumple cobertura válida (o en modo `BASELINE_SOLO_PAGOS`), se emite `franja_horaria = "SIN_VENTANA_CONFIABLE"`, `pct_tiempo_en_movimiento_franja = null`, `canal_sugerido = "WHATSAPP_CORTO_1_DIGITO"` y `confianza_ventana = "SIN_GPS"` (si `estado_gps == "SIN_SENAL"`) o `"BAJA"` (si hubo GPS pero cobertura insuficiente).
  * Si hay bloques elegibles, se selecciona el bloque con menor `pct_mov` (desempate determinista por orden cronológico):
    * Si `pct_mov < umbral_llamada_pct` (configurable, por defecto `20.0`) $\rightarrow$ `canal_sugerido = "LLAMADA_PREVENTIVA"`.
    * En caso contrario $\rightarrow$ `canal_sugerido = "WHATSAPP_CORTO_1_DIGITO"`.
    * `confianza_ventana = "ALTA"` si el bloque ganador tiene $\ge 7$ días de cobertura válida; `"MEDIA"` si tiene entre el mínimo (`3`) y `6` días.
* **Reglas configurables (módulo de configuración de cobranzas):**
  * Extender la configuración de reglas con parámetros con valores por defecto (retrocompatibles): `umbral_movimiento_llamada_pct` (`20.0`), `min_dias_cobertura_ventana` (`3`), `dias_cobertura_alta_ventana` (`7`), `ofertas_resiliencia` por segmento (`NUEVO_1_12`, `CONSOLIDADO_13_52`, `VETERANO_53_PLUS`) y plantilla de guion corto de 1 dígito para `WHATSAPP_CORTO_1_DIGITO`.
* **Delta del cambio de regla en vivo (módulo de exportación y orquestador):**
  * Antes de sobrescribir el resumen del modelo en el directorio de serving, leer el resumen anterior (si existe y tiene esquema `1.2`) y calcular `delta_cambio_regla` con `delta_total_alertas`, `delta_total_protegidos` y `delta_por_carril` (`TELEMETRIA_RIESGO`, `SALUD_ACTIVO`, `ESTRES_FLUJO`). Si no existe corrida previa, exportar `delta_cambio_regla: null`.
* **Contrato JSON aditivo `v1.2`** *(forma congelada desde el prototipo de diseño en `documentacion-proyecto.md` v1.2)*:

```json
{
  "contacto_optimo": {
    "franja_horaria": "14:00-17:00",
    "canal_sugerido": "LLAMADA_PREVENTIVA",
    "pct_tiempo_en_movimiento_franja": 12.4,
    "dia_habitual_pago": "Miércoles",
    "confianza_ventana": "ALTA"
  },
  "resiliencia": {
    "segmento_antiguedad": "VETERANO_53_PLUS",
    "cuotas_pagadas": 64,
    "acuerdos_completados": 2,
    "oferta_sugerida": "Acuerdo fraccionado exprés (alto patrimonio invertido)"
  }
}
```

* **Auditoría automatizada (módulo validador de salidas):**
  * Verificar en cada alerta: `contacto_optimo.franja_horaria` perteneciente únicamente al conjunto permitido (`08:00-11:00`, `11:00-14:00`, `14:00-17:00`, `17:00-19:00`, `SIN_VENTANA_CONFIABLE`), `contacto_optimo.canal_sugerido` en `{LLAMADA_PREVENTIVA, WHATSAPP_CORTO_1_DIGITO}`, `pct_tiempo_en_movimiento_franja is None` cuando `franja_horaria == "SIN_VENTANA_CONFIABLE"`, y presencia de todos los campos de `resiliencia` con `segmento_antiguedad` válido.

---

## Testing Decisions

* **Qué define una buena prueba:** Todas las pruebas verifican únicamente comportamiento observable a través de las interfaces públicas (artefactos exportados, reportes de validación e invariantes anti-leakage), nunca funciones privadas ni detalles internos de implementación.
* **Seams confirmados bajo prueba (priorizando seams existentes de alto nivel):**
  1. **Orquestador End-to-End del Pipeline (`run_pipeline`):**
     * Modo `BASELINE_SOLO_PAGOS`: confirma `resiliencia` y `dia_habitual_pago` reales desde Excel, degradación elegante de `contacto_optimo` a `SIN_VENTANA_CONFIABLE` / `WHATSAPP_CORTO_1_DIGITO` / `pct_tiempo_en_movimiento_franja: null` / `confianza_ventana: "SIN_GPS"`, y `delta_cambio_regla: null` en la primera corrida.
     * Modo `PAGOS_Y_GPS` (con fixtures sintéticos de tramos y eventos): confirma selección correcta de bloque de baja operación (`< 20%` $\rightarrow$ `LLAMADA_PREVENTIVA`), selección de `WHATSAPP_CORTO_1_DIGITO` cuando todos los bloques comerciales superan `20%`, normalización justa del bloque `17:00-19:00` (2 h), exclusión de horas fuera de `08:00–19:00` y candado `SIN_VENTANA_CONFIABLE` ante baja cobertura u `offline_duration`.
     * Cambio de regla en vivo (dos corridas consecutivas sobre el mismo directorio de serving modificando un umbral): confirma emisión no nula y exacta de `delta_cambio_regla`.
  2. **Compuerta de Auditoría QA (`validate_all_outputs`):**
     * Confirma que una corrida válida pasa `ok: true` y que el validador rechaza con `ValueError` franjas fuera del horario comercial (`08:00–19:00`), métricas no-`null` en `SIN_VENTANA_CONFIABLE`, canales inválidos o bloques `resiliencia`/`contacto_optimo` incompletos.
  3. **Invariante Anti-Leakage (`build_payment_features` y `build_gps_features`):**
     * Mutar pagos y tramos GPS posteriores a `fecha_corte` produce salidas idénticas en `dia_habitual_pago`, `cuotas_pagadas`, `acuerdos_completados` y porcentajes por franja comercial.
* **Arte previo en el repositorio:** Sigue exactamente el patrón de pruebas comportamentales con fixtures sintéticos temporales (`tmp_path`) ya establecido en la suite de pruebas del pipeline, triage y validador.

---

## Out of Scope

* Detección de "posible subarriendo" o "doble turno" (prohibido perfilar conducta personal del titular sin identidad de conductor).
* Estimación de "eficiencia productiva / rentabilidad económica" sin datos reales de ingresos por carrera de aplicativos (Yango/Uber).
* Inferencia de horarios nocturnos, domicilios, ubicaciones (`lat`/`lng`/`address`) o granularidad menor a bloques comerciales de 2–3 horas.
* Cambios en la interfaz visual del Frontend (Rol 3) o nuevos endpoints de Backend (Rol 1), más allá de dejar el contrato JSON `v1.2` aditivo listo para su consumo.
* Incorporar estas heurísticas como features de entrenamiento del LightGBM.

---

## Further Notes

* Alineado directamente con la versión `1.2` de la documentación consolidada del equipo (`documentacion-proyecto.md`).
* Mantiene el presupuesto de ejecución local `< 60 s` en CPU y cumplimiento estricto de la Ley N.° 29733.
* Listo para ejecutarse por tickets o directamente mediante `/implement` en la rama `data/ml`.

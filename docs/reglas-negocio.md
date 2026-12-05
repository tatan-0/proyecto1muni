# Reglas de negocio y fórmulas — SGR La Serena

Todas las cifras de negocio son **parámetros del período de medición** (`PeriodoMedicion`), salvo el valor del reclamo, que depende del cargo (`Cargo.valor_reclamo_pct`). La lógica está en [`gestion/services/calculos.py`](../gestion/services/calculos.py) y se prueba en `gestion/tests/test_calculos.py` y `gestion/tests/test_demo.py`.

## Parámetros (valores por defecto)

| Parámetro | Defecto | Uso |
|---|---|---|
| `tope_item_pct` | 120 | Tope del % de cumplimiento de cada ítem (regla 7). |
| `tope_total_pct` | 150 | Tope del cumplimiento total que se muestra. |
| `valor_felicitacion_pct` | 10 | Cada felicitación suma este % (regla 8). |
| `max_felicitaciones` | 3 | Felicitaciones que cuentan por período. |
| `Cargo.valor_reclamo_pct` | 30 (20 Coordinador SS CC) | Cada reclamo por mala atención resta este %. |
| `umbral_colectivo_pct` | 80 | Meta del ítem "% del tubo" y umbral del resultado colectivo (regla 10). |
| `umbral_ambar_pct` | 60 | Semáforo ÁMBAR si el avance es al menos este % del esperado. |
| `max_gestiones_diarias` | 7 | Máximo de gestiones que un funcionario registra por día. |
| `dias_alerta_vencimiento` | 3 | Días antes del plazo para "próximo a vencer". |
| `dias_alerta_sin_ingreso` | 5 | Días sin registrar para alertar al supervisor. |

## Fórmulas

1. **Qué suma (RN-009, RN-010):** solo una `Gestion` APROBADA y contabilizable (con nombre y teléfono del usuario, o generada desde una tarea), con fecha dentro del período y cuyo ítem pertenece al cargo del funcionario.
2. **Días computables:** días hábiles (lunes a viernes) del período menos las ausencias del funcionario.
3. **Meta ajustada (regla 9, solo ítems de conteo):** `meta × días disponibles ÷ días hábiles del período`, redondeada al entero más cercano.
4. **Avance por tipo de ítem:**
   - CONTEO: número de gestiones que suman;
   - % DEL TUBO: compromisos REALIZADOS ÷ compromisos del período donde es responsable × 100, con meta = `umbral_colectivo_pct`;
   - CUMPLIMIENTO DIRECTO (emergencia): 1 si hay al menos una gestión aprobada y 0 si no, con meta 1.
5. **Cumplimiento del ítem:** `min(avance ÷ meta × 100, tope_item_pct)`.
6. **Aporte ponderado:** `ponderador × cumplimiento ÷ 100`. El **cumplimiento de gestión** es la suma de los aportes.
7. **Cumplimiento total (regla 8):** `gestión + felicitaciones × valor − reclamos × valor_reclamo`. Se guarda el valor real y se muestra acotado entre 0 y `tope_total_pct`.
8. **Meta esperada al día (RN-007):** `días computables transcurridos ÷ días computables totales × 100`, con tope 100.
9. **Semáforo (RN-008):** VERDE si `total ≥ esperado`; ÁMBAR si `total ≥ esperado × umbral_ambar_pct ÷ 100`; ROJO si es menor. Siempre se muestra con color **y** texto.
10. **Resultado colectivo (regla 10):** % realizado del tubo de la delegación frente a `umbral_colectivo_pct`.
11. **RN-001:** los ponderadores de cada cargo suman 100 % por período; otra suma exige una excepción con motivo. Sin ella el período no se puede cerrar.

## Ejemplo numérico verificable (dataset demo)

Funcionaria ficticia **Valentina Demo Rojas**, Territorial OO.CC. de la Delegación Rural, período abierto 01-10-2026 a 31-12-2026, calculado al **05-12-2026** (`load_demo_data`). El resultado está fijado en `test_demo.DemoDataTests.test_calculo_verificable_territorial_demo`.

- Días hábiles del período: 22 (octubre) + 21 (noviembre) + 23 (diciembre) = **66**. Tiene 5 días de vacaciones (16 al 20 de noviembre), así que le quedan **61** disponibles.
- Días transcurridos al 05-12: 22 + 21 + 4 = 47, menos 5 de ausencia = **42**. Esperado = 42 ÷ 61 × 100 = **68,85 %**.

| Ítem | Pond. | Meta base | Meta ajustada | Avance | Cumplimiento | Aporte |
|---|---|---|---|---|---|---|
| Atención usuario teléfono y presencial | 15 | 60 | 60 × 61 ÷ 66 = **55** | 30 | 54,55 % | 8,18 |
| Visitas y reuniones con organizaciones | 15 | 24 | **22** | 12 | 54,55 % | 8,18 |
| Conformación de organizaciones | 25 | 1 | 1 | 0 (la gestión fue RECHAZADA) | 0 % | 0,00 |
| Gestión de talleres y actividades | 15 | 6 | 6 | 1 (la otra está PENDIENTE) | 16,67 % | 2,50 |
| Emergencia (directo) | 5 | 1 | 1 | 1 | 100 % | 5,00 |
| Soluciones al ingreso al tubo | 25 | 80 % | 80 % | 5 de 7 realizados = 71,43 % | 89,29 % | 22,32 |
| **Cumplimiento de gestión** | | | | | | **46,18 %** |

- Felicitaciones: 1 × 10 % = +10 %. Reclamos: 0.
- **Total = 46,18 + 10 = 56,18 %.**
- Semáforo: 56,18 < 68,85, pero ≥ 68,85 × 60 % = 41,31, así que queda **ÁMBAR (En riesgo)**.

Con el mismo dataset, el reclamo del Coordinador de Servicios Comunitarios resta **20 %** (no 30 %), porque ese es el valor de su cargo.

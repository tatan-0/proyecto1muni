# Pruebas de carga del SGR

Todos los datos de estas pruebas son **ficticios**. Los genera el comando `cargar_datos_volumen`: no hay nombres, teléfonos ni RUT reales.

## 1. Cómo reproducirlas

```bash
# Base vacía y migrada
python manage.py migrate
python manage.py load_demo_data                 # catálogos, matriz SGR, período cerrado (T3) y abierto (T4)
export SGR_DEMO_PASSWORD='una-clave-de-prueba'  # opcional: contraseña de las cuentas vol_*
python manage.py cargar_datos_volumen --funcionarios 60 --semilla 42
# Para volver a cargar o retirar los datos de volumen:
python manage.py cargar_datos_volumen --limpiar
```

Opciones de `cargar_datos_volumen`:

| Opción | Por defecto | Qué hace |
|---|---|---|
| `--funcionarios N` | 60 | Funcionarios ficticios. Se reparten entre las 6 delegaciones y los cargos con matriz. |
| `--semilla S` | 42 | Con la misma semilla se generan los mismos datos (prueba repetible). |
| `--periodo NOMBRE` | período vigente hoy | Período **abierto** que se llena. También se llena el período cerrado inmediatamente anterior. |
| `--limpiar` | — | Borra solo lo creado por el comando: usuarios `vol_*` y todo lo asociado a ellos. |

Qué carga, con 60 funcionarios y semilla 42 (`load_demo_data` corrido el 07-12-2026):

- **7.915 gestiones** en el T3 cerrado y el T4 hasta hoy. La carga demoró 10,6 s con `bulk_create`.
- Seis perfiles de funcionario: destacado, regular, irregular, rezagado, con rechazos y con ausencia (una semana de vacaciones).
- **Reglas respetadas:**
  - nunca más de `max_gestiones_diarias` por funcionario y fecha (regla 3);
  - solo días hábiles y nunca en el futuro;
  - nunca en días de ausencia;
  - alrededor del 10 % no suma: coordinación (regla 2), "otra gestión" (regla 1) o sin teléfono (regla 5);
  - lo registrado en los últimos 4 días queda pendiente de validar;
  - el resto queda aprobado o rechazado según el perfil.
- Compromisos del tubo para los cargos que tienen ese ítem, en sus cuatro estados.
- Foto `ResultadoPeriodo` del T3 para los funcionarios nuevos, igual a la que genera `cerrar_periodo`.
- Una cuenta por rol: `vol_admin`, `vol_coordinador`, `vol_delegado`, `vol_verificador`, `vol_consulta` y un funcionario con perfil "regular" (el comando muestra su usuario). Las de delegado y funcionario quedan en la Delegación Avenida del Mar. Sin `SGR_DEMO_PASSWORD`, las cuentas se crean sin contraseña utilizable.

## 2. Medición

El script mide cada página con el cliente de pruebas de Django y `CaptureQueriesContext`. La caché se vacía antes de cada medición y cada página se pide una vez antes de medir para calentarla. Entorno: SQLite en un portátil con Windows 11 y Python 3.12. Los tiempos sirven para comparar antes y después; en PostgreSQL con Gunicorn las cifras absolutas serán otras.

| Página | URL | Consultas antes | Consultas después | ms antes | ms después |
|---|---|---:|---:|---:|---:|
| Resumen (administración) | `/` | 3.581 | 123 | 5.536 | 331 |
| Resumen territorial global | `/resumen/` | 2.401 | 114 | 3.786 | 265 |
| Resumen de una delegación | `/resumen/?delegacion=…` | 1.421 | 89 | 2.234 | 220 |
| Resumen (delegado) | `/` | 630 | 46 | 1.018 | 99 |
| Alertas (delegado) | `/alertas/` | 447 | 32 | 652 | 66 |
| Resumen (funcionario) | `/` | 125 | 53 | 168 | 101 |
| Ficha (funcionario) | `/ficha/` | 143 | 52 | 179 | 113 |
| Registrar gestión | `/gestiones/nueva/` | 61 | 34 | 69 | 48 |
| Vista por cargos | `/resumen/cargos/` | 2.169 | 33 | 3.645 | 141 |

## 3. Qué se cambió

1. **El cálculo en lote (`calculos.Precarga`)**:
   - `resultado_funcionario` hacía unas 20 consultas por funcionario.
   - Ahora una precarga lee, con **6 consultas en total** para cualquier número de funcionarios, todo lo que usa el cálculo: ítems del período, metas individuales, ausencias, gestiones que suman (agrupadas), compromisos (agrupados) y felicitaciones o reclamos.
   - Las fórmulas siguen siendo las mismas funciones puras. El cálculo de un solo funcionario usa la misma precarga, así que sigue habiendo un único camino de cálculo.
   - `resultados_funcionarios(...)` lo usan:
     - el resumen de delegación;
     - las alertas de supervisión;
     - la vista por cargos;
     - los rezagados.
2. **Informar a RRHH en lote**: `ajustes.alertas_rrhh(funcionarios, periodo)` resuelve con 2 consultas lo que antes costaba 2 por funcionario.
3. **Tubo por responsable**: `tubo.resumen_colectivo` agrupa en una consulta lo que antes hacía una consulta por colaborador.
4. **La campana del menú no recalcula**: `alertas_para` deja el número de alertas en caché, y el menú de la misma página lo reutiliza. Antes, en el resumen de administración las alertas se calculaban dos veces.
5. **Grupos del usuario**: se leen una vez por petición en `permissions._grupos`. Antes se leían en cada comprobación de rol, unas 40 veces por página. Se olvidan si cambian los grupos de ese usuario (señal `m2m_changed`).
6. **Ficha**: las actividades traen al funcionario con `select_related`. Antes se cargaba una vez por fila al revisar si la gestión es contabilizable.
7. **Índices** (migración 0026):
   - `Gestion(funcionario, fecha)`, porque el cálculo, el cupo diario, los ingresos y las series filtran por funcionario y rango de fechas;
   - `Compromiso(periodo, responsable)`, para el tubo por período.

## 4. Pruebas automáticas (`gestion/tests/test_volumen.py`)

- `assertNumQueries(6)` sobre `resultados_funcionarios` con 3 y con 12 funcionarios, con el mismo resultado que el cálculo individual.
- El resumen de delegación hace el mismo número de consultas con 3 que con todos los funcionarios.
- El resumen, el resumen territorial y la vista por cargos responden con menos de 200 consultas sobre los datos de volumen.
- El comando de volumen respeta las reglas:
  - máximo diario;
  - días hábiles;
  - sin fechas futuras;
  - sin gestiones en días de ausencia;
  - estados variados;
  - códigos únicos.
- Se puede limpiar y volver a cargar con el mismo resultado. Se niega a cargar dos veces.

## 5. Lo que queda por mejorar

- Los gráficos de delegación calculan la serie diaria por funcionario: unas 4 consultas cada uno, solo en el resumen de una delegación.
- El resumen global recorre las delegaciones y hace una precarga por cada una: unas 15 consultas por delegación. Con 6 delegaciones el costo es razonable. Si crecen mucho, conviene una precarga única para todas.
- En producción con varios workers de Gunicorn, la caché local de la campana no se comparte (ver D-047). Una caché compartida, en la base de datos o en Redis, aprovecharía mejor el conteo.

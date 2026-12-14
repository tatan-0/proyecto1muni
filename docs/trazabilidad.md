# Matriz de trazabilidad — SGR Etapa 3

Relaciona cada historia de usuario con sus requisitos, el código y commit que la implementan, sus casos de prueba (IDs de [plan-pruebas-unitarias.md](plan-pruebas-unitarias.md)) y el resultado. Fecha de ejecución: **2026-12-05**, rama `feat/sgr-etapa-3`.

**Commits por fase:** F1 `39102b7` roles · F2 `37adffe` períodos · F3 `42a37a2` evidencia y validación · F4 `e65b0ed` tubo · F5 `dcc63d4` cálculos · F6 `1958d28` tableros · F7 `d9bd222` atención social · F8 `206b64c` auditoría, exportación, comentarios y alertas · F9 datos demo, documentación y seguridad (commit de esta entrega).

> **Nota:** el prompt de trabajo nombra explícitamente HU-01 a HU-03, HU-06, HU-08 a HU-21, HU-24 y HU-29 a HU-31. El texto de HU-04, HU-05, HU-07 y HU-22 a HU-28 **no está en el repositorio ni en el prompt**. Esas filas indican qué funcionalidad relacionada existe, pero **la QA del equipo debe contrastarlas con la Guía del Proyecto** antes de la entrega. No se inventó su contenido.

| HU | Requisitos | Implementación (archivos · commit) | Casos de prueba | Resultado | Responsable |
|---|---|---|---|---|---|
| HU-01 Registrar gestión con evidencia | RF-009–RF-014, RN-009, RN-010 | `services/gestiones.py`, `views/dashboard.registrar_gestion`, `registrar_gestion.html` · F3 | CP-VAL-001…, CP-TAB (CA-01) | PASS | Desarrollo; revisión QA |
| HU-02 Agenda colectiva / tubo | RF-016–RF-021 | `services/tubo.py`, `views/tubo.py`, `tubo.html` · F4 | CP-TUB-* | PASS | Desarrollo; revisión QA |
| HU-03 Atención social | RF-015, RN-012, RNF-009 | `services/social.py`, `views/social.py`, modelos `CasoSocial`/`GestionCaso` · F7 | CP-SOC-* (CA-04) | PASS | Desarrollo; revisión QA |
| HU-04 | Por confirmar con la Guía | Funcionalidad relacionada: roles y permisos por delegación (`permissions.py`) · F1 | CP-ROL-* | Por confirmar | QA del equipo |
| HU-05 | Por confirmar con la Guía | Funcionalidad relacionada: períodos y parámetros (`services/periodos.py`) · F2 | CP-PER-* | Por confirmar | QA del equipo |
| HU-06 Ficha personal | RF-008, RF-028 | `views/dashboard.ficha`, `ficha_funcionario.html` · F6 | CP-TAB-* | PASS | Desarrollo; revisión QA |
| HU-07 | Por confirmar con la Guía | Funcionalidad relacionada: ausencias y meta ajustada (`calculos.meta_ajustada`) · F5 | CP-CAL-* | Por confirmar | QA del equipo |
| HU-08 Tablero por rol | RF-029 | `views/dashboard.dashboard`, `dashboard.html` · F6 | CP-TAB-*, CP-ROL-* | PASS | Desarrollo; revisión QA |
| HU-09 Validar evidencia | RF-012, RN-010 | `services/gestiones.validar`, `bandeja_validacion.html` · F3 | CP-VAL-* | PASS | Desarrollo; revisión QA |
| HU-10 Buscar por código de evidencia | RF-011 | `views/gestiones.buscar_gestion` · F3 | CP-VAL-* | PASS | Desarrollo; revisión QA |
| HU-11 Corregir evidencia rechazada | RF-013, CA-02, RNF-003 | `services/gestiones.corregir` · F3 | CP-VAL-* (CA-02, CA-08) | PASS | Desarrollo; revisión QA |
| HU-12 Ingresar compromiso | RF-016, RF-017 | `services/tubo.crear`, `compromiso_form.html` · F4 | CP-TUB-* | PASS | Desarrollo; revisión QA |
| HU-13 Cambiar estado del compromiso | RF-018 | `services/tubo.cambiar_estado` · F4 | CP-TUB-* | PASS | Desarrollo; revisión QA |
| HU-14 Plazos y vencidos | RF-019, CA-03 | `services/tubo.situacion`, `services/alertas.py` · F4/F6 | CP-TUB-*, CP-CTL-* | PASS | Desarrollo; revisión QA |
| HU-15 Reasignar responsable | RF-018 | `services/tubo.reasignar` · F4 | CP-TUB-* | PASS | Desarrollo; revisión QA |
| HU-16 Resumen de delegación | RF-030, CA-06 | `services/resumen.py`, `resumen.html` · F6 | CP-TAB-* | PASS | Desarrollo; revisión QA |
| HU-17 Resultado colectivo | RF-021, regla 10 | `services/resumen.resumen_delegacion` · F6 | CP-TAB-* | PASS | Desarrollo; revisión QA |
| HU-18 Semáforo | RN-007, RN-008, CA-05 | `services/calculos.py`, `semaforo.html` · F5 | CP-CAL-* | PASS | Desarrollo; revisión QA |
| HU-19 Felicitaciones y reclamos | RF-024–RF-026, regla 8 | `services/ajustes.py`, `ajuste_form.html` · F5 | CP-CAL-* | PASS | Desarrollo; revisión QA |
| HU-20 Exportar informes | RF-033 | `services/exportacion.py`, `views/control.exportar` · F8 | CP-CTL-* | PASS | Desarrollo; revisión QA |
| HU-21 Rezagados | RF-031 | `services/resumen.rezagados`, `rezagados.html` · F6 | CP-TAB-* | PASS | Desarrollo; revisión QA |
| HU-22 | Por confirmar con la Guía | Funcionalidad relacionada: vista global por cargos (`resumen_cargos.html`) · F6 | CP-TAB-* | Por confirmar | QA del equipo |
| HU-23 | Por confirmar con la Guía | Funcionalidad relacionada: metas individuales por período (`views/metas.py`) · F2/F8 | CP-CTL-* | Por confirmar | QA del equipo |
| HU-24 Comentarios | RF-035 | `services/comentarios.py`, `_comentarios.html` · F8 | CP-CTL-* | PASS | Desarrollo; revisión QA |
| HU-25 | Por confirmar con la Guía | Funcionalidad relacionada: cierre y reapertura de período (CA-10) · F2 | CP-PER-* | Por confirmar | QA del equipo |
| HU-26 | Por confirmar con la Guía | Funcionalidad relacionada: catálogos con borrado lógico (maestros) · F1/F7 | CRUD-*, CP-SOC-* | Por confirmar | QA del equipo |
| HU-27 | Por confirmar con la Guía | Funcionalidad relacionada: tareas con evidencia generan una gestión (D-017) · F3 | CP-VAL-* | Por confirmar | QA del equipo |
| HU-28 | Por confirmar con la Guía | Sin funcionalidad relacionada identificada | — | Por confirmar | QA del equipo |
| HU-29 Búsqueda y filtros | RF-032 | `services/gestiones.filtrar`, `views/tubo.filtrar`, `_filtros_gestiones.html` · F6/F8 | CP-TAB-*, CP-CTL-* | PASS | Desarrollo; revisión QA |
| HU-30 Auditoría | RF-036, RNF-008, CA-09 | `services/auditoria.py`, `views/control.auditoria` · F2/F8 | CP-CTL-*, CP-PER-* | PASS | Desarrollo; revisión QA |
| HU-31 Alertas | RF-037 | `services/alertas.py`, `alertas.html` · F6/F8 | CP-CTL-* | PASS | Desarrollo; revisión QA |

## Panel del funcionario, gráficos, mensajes y datos de carga (rama `feat/panel-funcionario`)

Ejecutado el **2026-12-07**. Cada fase tiene su commit y su decisión en [decisiones.md](decisiones.md).

| Sección del prompt | Implementación (archivos · commit) | Pruebas | Resultado |
|---|---|---|---|
| §1 Chart.js local y `graficos.js` | `static/gestion/vendor/chart.umd.min.js`, `static/gestion/js/graficos.js`, `_grafico.html`, `services/graficos.py` · `04e752f` (D-056) | `test_graficos` | PASS |
| §2 Mis metas del período | `services/panel.py`, `_mis_metas.html`, resumen y ficha · `8853e7c` (D-057) | `test_panel` | PASS |
| §3 Gráficos del funcionario, la delegación y globales | `services/series.py`, `services/graficos.py`, `_graficos_*.html` · `dc5e652` (D-058) | `test_series` (fechas fijas) | PASS |
| §4 Mensajes explícitos | `services/mensajes.py`, `_mensaje.html` · `a9c7727` (D-059) | `test_mensajes` (uno por tipo) | PASS |
| §5 Alertas del funcionario y campana | `services/alertas.py` (`alertas_funcionario`, `contar_pendientes`), migración 0024 · `870f5c5` (D-060) | `test_alertas_funcionario` | PASS |
| §6 Máximo diario visible y endpoint | `services/gestiones.cupo_diario`, `views/dashboard.cupo_diario`, `cupo_diario.js` · `814c78e` (D-061) | `test_cupo_diario` (6/7/8 y endpoint) | PASS |
| §7 Mensajes del delegado | `MensajeDelegado`, `LecturaMensaje` (migración 0025), `services/mensajeria.py`, `views/mensajeria.py` · `593e2ae` (D-062) | `test_mensajeria` (permisos y acuses) | PASS |
| §8 Análisis y conclusiones | `services/analisis.py`, `_analisis_*.html` · `c1229ed` (D-063) | `test_analisis` (puras e integración) | PASS |
| §9 Datos de volumen y rendimiento | `cargar_datos_volumen`, `calculos.Precarga`, migración 0026 · `77eb795` (D-064) | `test_volumen` (`assertNumQueries`) | PASS |
| §10 Documentación | `guion-presentacion.md`, `pruebas-carga.md`, este archivo y README · fase 10 | — | PASS |

Permisos verificados en las pruebas:
- el funcionario ve solo sus datos (el endpoint del cupo ignora `?funcionario=`);
- el delegado ve y escribe solo dentro de su delegación;
- un mensaje ajeno responde 404;
- coordinación y administración ven todo.

## Creación de actividades: campos obligatorios, solicitante y corto/largo plazo (rama `feat/actividades-obligatorias`)

Ejecutado el **2026-12-07**, con TDD: los tests de cada fase se escribieron antes que el código. Casos `CP-ACT-001` a `CP-ACT-043` en [plan-pruebas-unitarias.md](plan-pruebas-unitarias.md).

| Sección del prompt | Implementación (archivos · commit) | Pruebas | Resultado |
|---|---|---|---|
| §2 Tests sin `collectstatic` | `config/settings.py` (`TESTING`, `StaticFilesStorage`) · `de8cae9` (D-066) | `test_settings.TestStorageTests`; suite completa sin `staticfiles/` | PASS |
| §3 Validador de teléfonos y solicitante | `validators.validar_telefono_cl` / `normalizar_telefono`; campos del solicitante en `Tarea`; `Compromiso.solicitante_correo` y obligatorios; `gestion_desde_tarea`; migración 0027 · `45911ab` (D-067, D-068, D-069) | `TelefonoTests`, `GestionDesdeTareaTests`, `CompromisoObligatoriosTests` | PASS |
| §4 Todos los campos obligatorios en la tarea | `Tarea.clean()`, `TareaForm` por secciones, `permissions.revisores_de_sector`, `tarea_form.html`, `_tarea_personas.html` · `4eb3f44` (D-070) | `TareaObligatoriosTests`, `DatosAntiguosTests`, `DatosEnPantallasTests` | PASS |
| §5 Corto plazo o tubo | `dias_max_corto_plazo`, `Tarea.Estado.DERIVADA_TUBO`, `Tarea.compromiso` (migración 0028), `services/actividades.py`, `views/actividades.py`, `nueva_actividad.html`, `pasar_al_tubo.html` · `5916c94` (D-071, D-072) | `PlazoCortoTests`, `NuevaActividadTests`, `PasarAlTuboTests` | PASS |
| §7 Datos demo | `load_demo_data` y `cargar_datos_volumen` con tareas completas y derivadas · `06efb6a` | `test_demo`, `test_volumen` | PASS |

Permisos verificados en el servidor:
- solo el funcionario crea tareas de corto plazo, asignadas a él (D-051);
- el tubo mantiene `tubo.puede_crear`; CONSULTA no ve ninguna opción de "Nueva actividad";
- "Pasar al tubo" es POST con CSRF y solo para el funcionario a cargo (otro recibe 403).

## Mejoras del informe final (rama `feat/mejoras-informe`)

Ejecutado el **2026-12-13**, con TDD. Casos `CP-INF-001` a `CP-INF-037` en [plan-pruebas-unitarias.md](plan-pruebas-unitarias.md). Ninguna cambia el diseño de las pantallas: lo nuevo son dos botones chicos en la barra superior y "Imprimir" junto a "Exportar".

| Mejora | Implementación (archivos · commit) | Pruebas | Resultado |
|---|---|---|---|
| Cierre de sesión por inactividad | `config/settings.py` (`SGR_SESION_MINUTOS`) · `955d5ff` (D-073) | `SesionTests` | PASS |
| Evidencia en PDF comprobada por su firma | `validators.validar_evidencia` / `tipo_por_firma`, `Evidencia.imagen` y `Gestion.foto_evidencia` como `FileField` (migración 0029), enlaces "Ver PDF" · `955d5ff` (D-074) | `EvidenciaPorFirmaTests`, `EvidenciaPdfEnTareaTests` | PASS |
| Auditoría de accesos denegados | `middleware.AuditarAccesoDenegadoMiddleware` · `c873803` (D-075) | `AccesoDenegadoAuditadoTests` | PASS |
| Accesibilidad (letra grande, modo oscuro) | `base.html`, `cuenta_base.html`, `sgr-ui.js`, `sgr-pro.css` · `9f2e1f9` (D-076), modo oscuro (D-083) | `AccesibilidadTests` + revisión visual | PASS |
| Imprimir resumen, tubo y ficha | `_exportar.html`, `ficha_funcionario.html`, `@media print` · `9f2e1f9` (D-077) | `ImprimirTests` + revisión visual | PASS |
| Respaldo | `services/respaldo.py`, comando `respaldo` · `ba812ee` (D-078) | `RespaldoTests` + restauración de la base de volumen | PASS |
| Evidencias con permisos | `services/archivos.py`, `views/archivos.py`, `/archivos/<tipo>/<id>/`; sin `/media/` público (D-080) | `EvidenciaProtegidaTests` | PASS |
| Enlace de recuperación de 1 hora | `PASSWORD_RESET_TIMEOUT`, `recuperar_correo.html` (D-081) | `RecuperarClaveTests` | PASS |
| Buscar en el tubo | `views/tubo.filtrar` (`q`), `tubo.html` (D-082) | `BusquedaTuboTests` | PASS |
| Menú del usuario (ficha, contraseña, salida) | `base.html`, `sgr-pro.css`, `sgr-ui.js` (D-084) | `MenuUsuarioTests` (CP-INF-034) + revisión visual | PASS |
| Buscar en períodos de medición | `periodos_lista.html`, `views/periodos.py`, `services/periodos.py` (D-085) | `BuscarPeriodosTests` (CP-INF-035 a 037) + revisión visual | PASS |
| Integración continua | `.github/workflows/pruebas.yml` · `f55b0f2` (D-079) | suite completa en serie y en paralelo (383 pruebas) | PASS |

## Funcionalidades opcionales no implementadas

| Funcionalidad | Prioridad | Estado | Motivo |
|---|---|---|---|
| Tubo de cartas (`Carta`) | P2 | **No implementada** | Opcional "solo si queda tiempo" en el prompt y sin criterio de aceptación asociado (D-044). |

## Criterios de aceptación globales

| CA | Evidencia |
|---|---|
| CA-01 | `test_tableros` (gestión aprobada sube una sola vez en ficha, semáforo y resumen) |
| CA-02 | `test_validacion` (rechazada conserva observación y no suma) |
| CA-03 | `test_tubo` + `test_control.AlertasTests` (vencido destacado, historial y alerta) |
| CA-04 | `test_social.CasoGestionesTests.test_ca04_caso_con_tres_gestiones_suma_sin_doble_conteo` |
| CA-05 | `test_calculos` (cambiar fecha o avance recalcula esperado y semáforo) |
| CA-06 | `test_tableros` (totales del resumen = suma del detalle) |
| CA-07 | `test_seguridad.AccesoHorizontalTests`, `test_social`, `test_control` |
| CA-08 | `test_validacion` (concurrencia: versión desactualizada da advertencia, no sobrescribe) |
| CA-09 | `test_control.AuditoriaTests`, `test_periodos` |
| CA-10 | `test_periodos` (cerrado inmutable; reabrir solo ADMINISTRADOR, auditado) |

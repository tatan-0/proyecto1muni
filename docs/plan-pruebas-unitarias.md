# Plan de pruebas unitarias — SGR La Serena

**Alcance:** configuración Django, modelos, permisos, CRUD de catálogos, perfiles del descriptor, persistencia básica de gestiones y reglas de ausencias. Las pruebas corren sobre la base temporal que crea Django; no usan la base local ni datos de producción. Esta suite automatizada no reemplaza el protocolo funcional completo exigido por la Evaluación 3.

**Responsables:** `Desarrollo` mantiene y corrige las pruebas. `QA del equipo` revisa los casos, repite la ejecución y completa sus nombres antes de la entrega final.

**Criterio general de aprobación:** el caso termina en el resultado esperado, sin excepciones inesperadas ni cambios de datos fuera del alcance indicado. La columna de ejecución se completa después de correr la suite.

## Casos de prueba

| ID / prueba | Objetivo | Precondiciones | Datos | Pasos | Resultado esperado | Criterio de aprobación | Responsable | Resultado de ejecución |
|---|---|---|---|---|---|---|---|---|
| CFG-01 `test_development_settings_use_sqlite_by_default` | Confirmar la configuración local. | Python y dependencias instaladas. | Variables de producción retiradas; `DJANGO_DEBUG=True`. | Importar `config.settings` en un proceso aislado. | La base predeterminada es SQLite. | El proceso termina con código 0 y devuelve el motor SQLite. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CFG-02 `test_production_settings_reject_missing_secret_and_hosts` | Rechazar configuración insegura de producción. | Python y dependencias instaladas. | Falta `DJANGO_SECRET_KEY` o `DJANGO_ALLOWED_HOSTS`. | Importar settings en modo producción para cada ausencia. | Django informa cuál variable obligatoria falta y no inicia. | Ambos escenarios terminan con error de configuración explícito. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CFG-03 `test_production_settings_load_with_proxy_configuration` | Confirmar proxy HTTPS y exclusión de health check en producción. | Variables de producción de prueba. | `DJANGO_DEBUG=False`, clave temporal y host local. | Importar settings en proceso aislado. | Settings define `SECURE_PROXY_SSL_HEADER` y excluye `/health/` de redirect. | Se detectan el encabezado esperado y la ruta de salud exenta. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CFG-04 `test_mysql_settings_reject_missing_connection_variables` | Rechazar una conexión MySQL incompleta. | Python y dependencias instaladas. | `DB_ENGINE=mysql` sin datos de conexión. | Importar settings en proceso aislado. | Django informa configuración MySQL incompleta y no inicia. | El proceso termina con error que identifica variables faltantes. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CFG-05 `test_static_files_use_compressed_manifest_storage_and_whitenoise` | Verificar almacenamiento versionado y middleware para estáticos. | WhiteNoise instalado. | Configuración local por defecto. | Importar settings en proceso aislado. | WhiteNoise aparece en middleware y almacenamiento estático manifest. | Ambos componentes están configurados. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CFG-06 `test_production_settings_reject_missing_or_sqlite_database_engine` | Impedir iniciar producción con persistencia local efímera. | Configuración de producción de prueba. | `DJANGO_DEBUG=False`; `DB_ENGINE` ausente o `sqlite`. | Importar settings con ambas variantes. | Django rechaza el arranque y exige MySQL. | Cada variante termina con error de configuración que identifica `DB_ENGINE=mysql`. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| MOD-01 `test_master_catalog_names_are_unique` | Evitar nombres duplicados en delegaciones, cargos y servicios. | Base temporal Django migrada. | Crear una fila y luego un nombre repetido por catálogo. | Ejecutar `full_clean()` sobre cada duplicado. | Cada duplicado produce un error de validación. | Ninguna entidad acepta un nombre ya usado en su catálogo. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| MOD-02 `test_indicator_rejects_invalid_weight_and_target` | Validar ponderador y meta trimestral. | Existe un cargo. | Ponderador `100.01`; meta `0`. | Validar cada indicador con `full_clean()`. | Ambos indicadores son rechazados. | El campo que incumple recibe `ValidationError`. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| MOD-03 `test_indicator_requires_existing_cargo` | Mantener la relación obligatoria con un cargo existente. | Base temporal Django migrada. | Indicador con `cargo_id` inexistente. | Ejecutar `full_clean()`. | El indicador no puede validarse. | Se informa el error de relación. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| MOD-04 `test_weight_sum_is_calculated_per_cargo` | Calcular ponderadores activos por cargo. | Existen dos cargos. | Dos indicadores del mismo cargo (uno inactivo) y uno de otro cargo. | Consultar el total para cada cargo. | Se suman únicamente los activos del cargo solicitado. | Los totales coinciden con los ponderadores activos insertados. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| MOD-05 `test_demo_data_command_is_idempotent` | Cargar datos ficticios sin duplicados ni credenciales. | Base temporal Django migrada. | Ejecutar `load_demo_data` dos veces. | Comparar nombres y cantidades después de ambas ejecuciones. | Quedan seis delegaciones y doce funcionarios ficticios; ninguna cuenta cargada tiene contraseña utilizable. | La segunda carga no duplica registros. | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| MOD-06 `test_descriptor_roles_are_loaded_with_responsibilities` | Cargar cargos y funciones del Descriptor 2026 mediante migración. | Base temporal Django migrada. | Consultar los siete perfiles de cargo. | Validar nombres y responsabilidades no vacías. | Están disponibles los siete cargos descritos y cada uno conserva sus funciones. | El administrador puede asignarlos a funcionarios y mantener sus responsabilidades. | Desarrollo; revisión QA del equipo | PASS — 2026-11-21 |
| PER-01 `test_anonymous_user_cannot_open_dashboard` | Exigir inicio de sesión al resumen. | Cliente Django anónimo. | Solicitud GET a `/`. | Consultar el resumen. | Respuesta redirige a `/login/`. | El dashboard no responde como contenido público. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-02 `test_user_without_sgr_group_has_no_dashboard_access` | Denegar cuentas sin rol SGR. | Usuario autenticado sin grupos SGR. | Solicitud GET al resumen. | Autenticar al usuario y consultar `/`. | Respuesta HTTP 403. | La cuenta no obtiene contenido del sistema. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-03 `test_admin_sees_all_staff` | Permitir al administrador consultar todas las fichas. | Usuario del grupo `ADMINISTRADOR`; tres perfiles de funcionario. | Funcionarios de distintas delegaciones. | Aplicar `funcionarios_visibles`. | El administrador obtiene las tres fichas. | La consulta contiene todo el conjunto de prueba. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-04 `test_delegate_cannot_read_other_delegation_staff` | Restringir al delegado a su territorio. | Usuario `DELEGADO` con perfil asignado. | Dos funcionarios de su delegación y uno de otra. | Aplicar la consulta visible. | Solo se devuelven los dos perfiles de su delegación. | No aparece el perfil de otra delegación. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-05 `test_dashboard_renders_only_current_delegation_staff` | Verificar el alcance también en la página renderizada. | Delegado autenticado y perfiles en dos delegaciones. | Nombre ficticio externo al territorio. | Abrir el resumen como delegado. | La página muestra su equipo y omite el nombre externo. | El contenido HTML no revela funcionarios ajenos. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-06 `test_employee_sees_only_own_profile` | Limitar al funcionario a su ficha. | Usuario `FUNCIONARIO` con perfil asociado. | Perfil propio y otros perfiles de prueba. | Aplicar `funcionarios_visibles`. | La consulta devuelve solo el perfil del usuario. | No se devuelven otras fichas. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| PER-07 `test_login_view_renders_username_and_password_inputs` | Comprobar el formulario de acceso. | Cliente anónimo. | GET a `/login/`. | Renderizar el formulario. | Aparecen controles de usuario y contraseña. | Respuesta HTTP 200 con ambos campos. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-01 `test_admin_can_create_each_master_record` | Crear registros de los seis catálogos maestros. | Administrador autenticado; catálogos relacionados disponibles. | Delegación, cargo, funcionario, indicador, servicio y organización ficticios. | Enviar un POST válido por entidad. | Cada formulario crea una fila y redirige a su listado. | Las seis filas guardadas contienen los valores enviados. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-02 `test_admin_can_list_each_master_record` | Consultar los seis catálogos maestros. | Administrador autenticado; una fila activa por entidad. | Registros ficticios base. | Abrir cada listado. | Cada listado devuelve 200 y muestra su fila. | Se encuentra el registro esperado en las seis listas. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-03 `test_admin_can_update_each_master_record` | Modificar registros de los seis catálogos. | Administrador autenticado; una fila por entidad. | Valores actualizados ficticios. | Enviar POST de edición por entidad. | Cada fila conserva su ID y refleja el nuevo nombre. | Los seis registros actualizados siguen activos. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-04 `test_admin_can_deactivate_each_master_record` | Aplicar baja lógica a cada entidad. | Administrador autenticado; una fila activa por entidad. | Registros base de prueba. | Abrir confirmación, confirmar la baja y revisar ambas listas. | La fila se oculta de activos y aparece en la vista completa. | `activo=False`; no se ejecuta un borrado físico. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-05 `test_invalid_and_duplicate_forms_do_not_persist` | Rechazar duplicados e indicadores inválidos. | Administrador autenticado; nombre duplicado y cargo válidos. | Nombre repetido; ponderador `101`. | Enviar ambos formularios inválidos. | La página vuelve con errores y la cantidad de filas no cambia. | No se persisten los dos intentos. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-06 `test_non_admin_cannot_create_master_record` | Proteger escrituras de catálogo. | Usuario autenticado con rol `DELEGADO`. | POST válido de una delegación. | Enviar la solicitud al endpoint de creación. | Respuesta HTTP 403. | No existe la fila enviada. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-07 `test_crud_post_requires_csrf_token` | Exigir token CSRF en escrituras. | Administrador autenticado y cliente con verificación CSRF habilitada. | POST válido sin token. | Enviar la solicitud. | Respuesta HTTP 403. | El registro no se crea. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| CRUD-08 `test_deactivation_preserves_relations_and_hides_from_active_lists` | Conservar integridad referencial en una baja. | Cargo asociado a funcionario e indicador. | Desactivación lógica del cargo. | Desactivar y consultar ambas relaciones. | Las relaciones mantienen el ID del cargo; el cargo sale del listado activo. | No se borran ni reasignan las referencias existentes. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| VST-01 `test_each_sgr_template_renders_for_authenticated_user` | Renderizar las cinco pantallas de consulta SGR. | Funcionario autenticado con cargo, delegación e indicador. | Datos ficticios de cada módulo. | Abrir dashboard, ficha, agenda, semáforo y resumen territorial. | Cada vista devuelve 200 y su título esperado. | Se renderizan las cinco vistas. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| VST-02 `test_sgr_views_use_persisted_data_without_demo_label` | Verificar que las vistas actuales no presenten datos persistidos como una demostración estática. | Usuario SGR autenticado. | Cinco vistas SGR. | Revisar cada respuesta HTML. | Las páginas no muestran la etiqueta “Datos de demostración”. | La interfaz no contradice la persistencia implementada. | Desarrollo; revisión QA del equipo | PASS — 2026-11-21 |
| VST-03 `test_anonymous_users_cannot_open_sgr_views` | Exigir autenticación en todas las vistas SGR. | Cliente anónimo. | Solicitud GET a las cinco rutas. | Abrir cada ruta sin sesión. | Cada respuesta redirige a inicio de sesión. | No se muestra contenido privado. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| VST-04 `test_employee_cannot_open_another_employees_ficha_by_changing_url` | Evitar acceso horizontal mediante URL manipulada. | Funcionario autenticado; existe otro perfil en distinta delegación. | ID del perfil externo en query string. | Solicitar `ficha?funcionario=<id-ajeno>`. | Se mantiene la ficha propia y no aparece el nombre externo. | El identificador manipulado no revela datos ajenos. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |
| VST-05 `test_ficha_displays_functions_for_the_assigned_cargo` | Mostrar en la ficha las responsabilidades del cargo. | Funcionario con cargo que tenga funciones configuradas. | Consultar su ficha. | Revisar el apartado de funciones principales. | La ficha muestra las funciones guardadas para su cargo. | Las responsabilidades son visibles y se mantienen junto al perfil. | Desarrollo; revisión QA del equipo | PASS — 2026-11-21 |
| VST-06 `test_operational_views_reject_transaction_posts` | Rechazar escrituras en las vistas de consulta y exigir rol para registrar ausencias. | Funcionario autenticado. | POST a las vistas GET-only y al semáforo como funcionario. | Enviar solicitudes POST a las rutas probadas. | Las vistas GET-only devuelven 405 y el semáforo devuelve 403. | No se aceptan operaciones fuera de los flujos habilitados. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |

| VST-07 `test_health_check_is_public_and_get_only` | Comprobar salud del proceso para el balanceador. | Aplicación configurada con redirect HTTPS. | GET y POST anónimos a `/health/`. | Consultar la ruta con ambos métodos. | GET devuelve `ok` y 200 sin redirigir; POST devuelve 405. | Ruta pública, de solo lectura, exenta del redirect y sin acceso a sesión. | Desarrollo; revisión QA del equipo | PASS — 2026-10-19 |

## Ejecución

Comando de la suite completa:

```powershell
python manage.py test -v 2
```

**Fecha de ejecución:** 21 de noviembre de 2026 (America/Santiago).

**Resultado global:** 46/46 pruebas automatizadas aprobadas con `python manage.py test`; 0 errores y 0 fallos. Este resultado corresponde a la suite unitaria disponible, no a la ejecución de todos los flujos funcionales de la evaluación.

### Brechas frente a la Evaluación 3

La suite todavía no cubre ni demuestra: asignación de metas por funcionario y trimestre; tope de 120% con registros aprobados; estados pendiente/aprobada/rechazada/más antecedentes; bloqueo de edición después de aprobar; carga y autorización de evidencias; Tubo persistente con búsqueda y filtros; Tubo de cartas; CRUD de territorios, vecinos/juntas, hitos y tipos/subtipos; felicitaciones con respaldo formal; contraseña temporal, cambio inicial y recuperación; filtros y gráficos del dashboard; pruebas de despliegue, respaldo/restauración y correo; ni comparación formal de defectos, correcciones y reejecuciones.

Para la entrega debe añadirse un protocolo funcional con prioridad, requerimiento asociado, pasos numerados, perfil y datos previos, resultado esperado y obtenido, evidencia, responsable, defecto y reejecución. También falta la matriz de trazabilidad y el informe final exigidos por la guía.

**Revisión QA del equipo:** pendiente de firma; asignar los nombres de quienes mantendrán y revisarán la suite antes de entregar.

### Chequeos adicionales

- python manage.py check: sin errores ni avisos.
- python manage.py check --deploy con DJANGO_DEBUG=False, DJANGO_SECRET_KEY de prueba y DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1: sin errores; un aviso security.W021 porque SECURE_HSTS_PRELOAD permanece desactivado hasta confirmar dominio propio y HTTPS de producción.

## Casos de la Etapa 3 (fases 1 a 9)

Identificador `CP-<MÓDULO>-NNN`. Módulos: ROL roles y permisos · PER períodos y parámetros · MIG migración de datos · VAL código de evidencia y validación · TUB agenda/tubo · CAL cálculos y semáforo · TAB ficha, tableros y resumen · SOC atención social · CTL auditoría, alertas, comentarios y exportación · DEM dataset demo · SEG seguridad.

Todos se ejecutan con `python manage.py test` sobre la base temporal de Django, con datos ficticios creados en cada prueba. **Criterio de aprobación:** el test termina sin fallas ni errores. El objetivo se toma del docstring del test o de su nombre.

| ID | Prueba | Objetivo | Responsable | Resultado de ejecución |
|---|---|---|---|---|
| CP-ROL-001 | `test_permissions.SGRPermissionTests.test_anonymous_user_cannot_open_dashboard` | Anonymous user cannot open dashboard | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-002 | `test_permissions.SGRPermissionTests.test_login_view_renders_username_and_password_inputs` | Login view renders username and password inputs | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-003 | `test_permissions.SGRPermissionTests.test_user_without_sgr_group_has_no_dashboard_access` | User without sgr group has no dashboard access | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-004 | `test_permissions.SGRPermissionTests.test_coordinator_sees_every_delegation_on_dashboard` | D-001: el coordinador tiene vista de todas las delegaciones. | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-005 | `test_permissions.SGRPermissionTests.test_admin_sees_all_staff` | Admin sees all staff | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-006 | `test_permissions.SGRPermissionTests.test_delegate_cannot_read_other_delegation_staff` | Delegate cannot read other delegation staff | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-007 | `test_permissions.SGRPermissionTests.test_dashboard_renders_only_current_delegation_staff` | Dashboard renders only current delegation staff | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-008 | `test_permissions.SGRPermissionTests.test_employee_sees_only_own_profile` | Employee sees only own profile | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-009 | `test_permissions.RolesVerificadorConsultaTests.test_roles_de_reconoce_verificador_y_consulta` | Roles de reconoce verificador y consulta | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-010 | `test_permissions.RolesVerificadorConsultaTests.test_verificador_y_consulta_solo_ven_su_delegacion` | Verificador y consulta solo ven su delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-011 | `test_permissions.RolesVerificadorConsultaTests.test_puede_verificar_incluye_delegado_y_verificador_pero_no_consulta` | Puede verificar incluye delegado y verificador pero no consulta | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-012 | `test_permissions.RolesVerificadorConsultaTests.test_consulta_lee_tableros_pero_no_registra_gestiones` | Consulta lee tableros pero no registra gestiones | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-013 | `test_permissions.RolesVerificadorConsultaTests.test_formulario_de_usuario_exige_sector_para_verificador` | Formulario de usuario exige sector para verificador | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-ROL-014 | `test_permissions.CrearUsuariosDemoTests.test_crea_una_cuenta_por_rol_con_delegacion` | Crea una cuenta por rol con delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-001 | `test_periodos.PeriodoModeloTests.test_termino_anterior_al_inicio_es_error_de_validacion` | Termino anterior al inicio es error de validacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-002 | `test_periodos.PeriodoModeloTests.test_periodos_no_se_cruzan` | Periodos no se cruzan | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-003 | `test_periodos.PeriodoModeloTests.test_dias_computables_son_dias_habiles` | Dias computables son dias habiles | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-004 | `test_periodos.PeriodoModeloTests.test_parametros_tienen_valores_iniciales` | Parametros tienen valores iniciales | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-005 | `test_periodos.PeriodoModeloTests.test_crear_copia_indicadores_activos_y_cambios_de_catalogo_no_alteran_el_periodo` | Crear copia indicadores activos y cambios de catalogo no alteran el periodo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-006 | `test_periodos.PonderacionTests.test_rn001_suma_distinta_de_100_requiere_excepcion_con_motivo` | Rn001 suma distinta de 100 requiere excepcion con motivo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-007 | `test_periodos.CierreReaperturaTests.test_cierre_guarda_snapshot_y_auditoria` | Cierre guarda snapshot y auditoria | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-008 | `test_periodos.CierreReaperturaTests.test_periodo_cerrado_no_admite_gestiones_ausencias_ni_indicadores` | Periodo cerrado no admite gestiones ausencias ni indicadores | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-009 | `test_periodos.CierreReaperturaTests.test_solo_admin_reabre_con_motivo_y_queda_auditado` | Solo admin reabre con motivo y queda auditado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-010 | `test_periodos.CierreReaperturaTests.test_maximo_diario_sale_del_periodo` | Maximo diario sale del periodo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-011 | `test_periodos.PeriodoVistasTests.test_funcionario_no_accede_a_periodos` | Funcionario no accede a periodos | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-012 | `test_periodos.PeriodoVistasTests.test_coordinador_crea_y_cierra_pero_no_reabre` | Coordinador crea y cierra pero no reabre | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-013 | `test_periodos.PeriodoVistasTests.test_formulario_rechaza_termino_antes_de_inicio` | Formulario rechaza termino antes de inicio | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-PER-014 | `test_periodos.AuditoriaInmutableTests.test_registro_de_auditoria_no_se_modifica_ni_se_borra` | Registro de auditoria no se modifica ni se borra | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-MIG-001 | `test_migracion_periodos.MigracionMetasAPeriodoTests.test_crea_periodos_trimestrales_y_enlaza_metas` | Crea periodos trimestrales y enlaza metas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-001 | `test_validacion.ValidacionTests.test_codigo_con_prefijo_mes_dia_y_correlativo_unico` | Codigo con prefijo mes dia y correlativo unico | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-002 | `test_validacion.ValidacionTests.test_codigo_es_inmutable_y_sin_prefijo_usa_ges` | Codigo es inmutable y sin prefijo usa ges | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-003 | `test_validacion.ValidacionTests.test_foto_se_guarda_con_nombre_seguro_y_valida_tipo` | Foto se guarda con nombre seguro y valida tipo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-004 | `test_validacion.ValidacionTests.test_solo_aprobada_suma_y_rechazada_conserva_observacion_hasta_corregir` | Solo aprobada suma y rechazada conserva observacion hasta corregir | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-005 | `test_validacion.ValidacionTests.test_aprobada_es_inmutable` | Aprobada es inmutable | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-006 | `test_validacion.ValidacionTests.test_edicion_concurrente_avisa_y_no_sobrescribe` | Edicion concurrente avisa y no sobrescribe | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-007 | `test_validacion.ValidacionTests.test_bandeja_respeta_delegacion_y_no_permite_validar_otra` | Bandeja respeta delegacion y no permite validar otra | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-008 | `test_validacion.ValidacionTests.test_nadie_valida_su_propia_gestion` | Nadie valida su propia gestion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-009 | `test_validacion.ValidacionTests.test_consulta_y_funcionario_no_acceden_a_la_bandeja` | Consulta y funcionario no acceden a la bandeja | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-010 | `test_validacion.ValidacionTests.test_busqueda_por_codigo_respeta_permisos` | Busqueda por codigo respeta permisos | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-VAL-011 | `test_validacion.ValidacionTests.test_no_se_valida_en_periodo_cerrado` | No se valida en periodo cerrado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-001 | `test_tubo.CompromisoReglasTests.test_numero_correlativo_por_delegacion_e_historial_inicial` | Numero correlativo por delegacion e historial inicial | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-002 | `test_tubo.CompromisoReglasTests.test_responsable_debe_ser_de_la_delegacion` | Responsable debe ser de la delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-003 | `test_tubo.CompromisoReglasTests.test_transiciones_historial_y_reapertura_solo_delegado` | Transiciones historial y reapertura solo delegado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-004 | `test_tubo.CompromisoReglasTests.test_solo_responsable_o_delegado_editan` | Solo responsable o delegado editan | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-005 | `test_tubo.CompromisoReglasTests.test_plazos_vencido_por_vencer_y_fuera_de_plazo` | Plazos vencido por vencer y fuera de plazo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-006 | `test_tubo.CompromisoReglasTests.test_reasignacion_por_delegado_queda_en_historial` | Reasignacion por delegado queda en historial | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-007 | `test_tubo.CompromisoReglasTests.test_periodo_cerrado_bloquea_cambios` | Periodo cerrado bloquea cambios | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-008 | `test_tubo.ResumenYMedicionTests.test_resumen_coincide_con_el_detalle_filtrado` | Resumen coincide con el detalle filtrado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-009 | `test_tubo.ResumenYMedicionTests.test_item_porcentaje_tubo_usa_umbral_colectivo_como_meta` | Item porcentaje tubo usa umbral colectivo como meta | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-010 | `test_tubo.TuboVistasTests.test_funcionario_ve_el_tubo_de_su_delegacion_y_no_el_de_otra` | Funcionario ve el tubo de su delegacion y no el de otra | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-011 | `test_tubo.TuboVistasTests.test_vencidos_se_destacan` | Vencidos se destacan | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-012 | `test_tubo.TuboVistasTests.test_filtros_por_estado_y_fechas` | Filtros por estado y fechas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-013 | `test_tubo.TuboVistasTests.test_consulta_no_crea_compromisos` | Consulta no crea compromisos | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-014 | `test_tubo.TuboVistasTests.test_gestion_con_ingreso_a_tubo_ofrece_crear_y_vincula` | Gestion con ingreso a tubo ofrece crear y vincula | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TUB-015 | `test_tubo.TuboVistasTests.test_edicion_concurrente_de_compromiso_avisa` | Edicion concurrente de compromiso avisa | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-001 | `test_calculos.FuncionesPurasTests.test_regla7_tope_por_item_120` | Regla7 tope por item 120 | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-002 | `test_calculos.FuncionesPurasTests.test_ponderado` | Ponderado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-003 | `test_calculos.FuncionesPurasTests.test_tope_total_150_y_piso_cero_guardando_el_real` | Tope total 150 y piso cero guardando el real | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-004 | `test_calculos.FuncionesPurasTests.test_esperado_al_dia_no_supera_100` | Esperado al dia no supera 100 | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-005 | `test_calculos.FuncionesPurasTests.test_semaforo_tres_bandas` | Semaforo tres bandas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-006 | `test_calculos.FuncionesPurasTests.test_regla9_meta_ajustada_por_ausencias` | Regla9 meta ajustada por ausencias | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-007 | `test_calculos.FuncionesPurasTests.test_caso_territorial_ooc_ilustrativo_con_tope` | Ponderadores y metas reales del cargo (matriz SGR); avances ILUSTRATIVOS (ver D-028). | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-008 | `test_calculos.ResultadoFuncionarioTests.test_emergencia_es_cumplimiento_directo` | Emergencia es cumplimiento directo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-009 | `test_calculos.ResultadoFuncionarioTests.test_solo_gestiones_aprobadas_suman` | Solo gestiones aprobadas suman | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-010 | `test_calculos.ResultadoFuncionarioTests.test_semaforo_tres_bandas_con_fecha_fija_y_recalculo_al_cambiar_fecha` | Semaforo tres bandas con fecha fija y recalculo al cambiar fecha | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-011 | `test_calculos.ResultadoFuncionarioTests.test_ausencias_reducen_meta_y_objetivo_al_dia` | Ausencias reducen meta y objetivo al dia | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-012 | `test_calculos.ResultadoFuncionarioTests.test_tope_por_item_y_total` | Tope por item y total | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-013 | `test_calculos.FelicitacionesReclamosTests.test_regla8_felicitacion_numero_4_rechazada` | Regla8 felicitacion numero 4 rechazada | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-014 | `test_calculos.FelicitacionesReclamosTests.test_regla8_solo_delegado_de_la_delegacion_o_coordinador` | Regla8 solo delegado de la delegacion o coordinador | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-015 | `test_calculos.FelicitacionesReclamosTests.test_reclamo_descuenta_segun_cargo_y_exige_mala_atencion` | Reclamo descuenta segun cargo y exige mala atencion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-016 | `test_calculos.FelicitacionesReclamosTests.test_reclamos_dos_periodos_seguidos_alertan_rrhh` | Reclamos dos periodos seguidos alertan rrhh | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-017 | `test_calculos.FelicitacionesReclamosTests.test_vista_solo_para_delegado_o_coordinador` | Vista solo para delegado o coordinador | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CAL-018 | `test_calculos.SemaforoVistaTests.test_semaforo_muestra_color_y_texto` | Semaforo muestra color y texto | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-001 | `test_tableros.TablerosTests.test_ficha_muestra_items_totales_semaforo_y_enlace_al_detalle` | Ficha muestra items totales semaforo y enlace al detalle | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-002 | `test_tableros.TablerosTests.test_ficha_permite_ver_periodos_anteriores` | Ficha permite ver periodos anteriores | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-003 | `test_tableros.TablerosTests.test_resumen_delegacion_ingresos_promedios_y_colectivo` | Resumen delegacion ingresos promedios y colectivo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-004 | `test_tableros.TablerosTests.test_resumen_de_delegado_no_incluye_otra_delegacion` | Resumen de delegado no incluye otra delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-005 | `test_tableros.TablerosTests.test_vista_por_cargos_solo_coordinacion` | Vista por cargos solo coordinacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-006 | `test_tableros.TablerosTests.test_rezagados_lista_a_quien_esta_en_rojo` | Rezagados lista a quien esta en rojo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-007 | `test_tableros.TablerosTests.test_dashboard_por_rol` | Dashboard por rol | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-008 | `test_tableros.TablerosTests.test_lista_de_gestiones_filtra_y_respeta_ambito` | Lista de gestiones filtra y respeta ambito | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-TAB-009 | `test_tableros.CA01FlujoCompletoTests.test_flujo_completo` | Flujo completo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-001 | `test_social.CatalogoTests.test_catalogo_sembrado_por_migracion` | Catalogo sembrado por migracion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-002 | `test_social.CatalogoTests.test_mantenedor_solo_admin_y_borrado_logico` | Mantenedor solo admin y borrado logico | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-003 | `test_social.CatalogoTests.test_subatencion_debe_corresponder_al_tipo` | Subatencion debe corresponder al tipo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-004 | `test_social.CasoGestionesTests.test_maximo_tres_gestiones_numeradas` | Maximo tres gestiones numeradas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-005 | `test_social.CasoGestionesTests.test_diferencia_de_dias` | Diferencia de dias | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-006 | `test_social.CasoGestionesTests.test_ca04_caso_con_tres_gestiones_suma_sin_doble_conteo` | CA-04: el caso no suma por sí mismo; cada gestión vinculada suma una vez tras validarse. | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-007 | `test_social.CasoGestionesTests.test_gestion_generada_lleva_datos_del_caso` | Gestion generada lleva datos del caso | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-008 | `test_social.CasoGestionesTests.test_item_que_suma_exige_fecha_realizada` | Item que suma exige fecha realizada | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-009 | `test_social.CasoGestionesTests.test_registrar_realizacion_posterior_genera_una_sola_gestion` | Registrar realizacion posterior genera una sola gestion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-010 | `test_social.CasoGestionesTests.test_gestion_aprobada_bloquea_edicion` | Gestion aprobada bloquea edicion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-011 | `test_social.CasoGestionesTests.test_periodo_cerrado_bloquea_registro` | Periodo cerrado bloquea registro | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-012 | `test_social.PrivacidadYPermisosTests.test_enmascarar` | Enmascarar | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-013 | `test_social.PrivacidadYPermisosTests.test_identificador_visible_solo_para_gestor_delegado_y_admin` | Identificador visible solo para gestor delegado y admin | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-014 | `test_social.PrivacidadYPermisosTests.test_pantalla_enmascara_para_verificador` | Pantalla enmascara para verificador | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-015 | `test_social.PrivacidadYPermisosTests.test_acceso_horizontal_bloqueado` | Acceso horizontal bloqueado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-016 | `test_social.PrivacidadYPermisosTests.test_consulta_y_verificador_no_editan` | Consulta y verificador no editan | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-017 | `test_social.PrivacidadYPermisosTests.test_funcionario_no_crea_casos_para_otro` | Funcionario no crea casos para otro | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-018 | `test_social.PrivacidadYPermisosTests.test_flujo_web_completo` | Flujo web completo | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SOC-019 | `test_social.PrivacidadYPermisosTests.test_caso_con_tubo_redirige_a_compromiso_precargado` | Caso con tubo redirige a compromiso precargado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-001 | `test_control.AuditoriaTests.test_solo_admin_y_coordinador_consultan` | Solo admin y coordinador consultan | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-002 | `test_control.AuditoriaTests.test_filtros_por_entidad_y_usuario` | Filtros por entidad y usuario | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-003 | `test_control.AuditoriaTests.test_registro_no_se_modifica_ni_borra` | Registro no se modifica ni borra | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-004 | `test_control.AuditoriaTests.test_operativo_no_modifica_auditoria_en_admin` | Operativo no modifica auditoria en admin | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-005 | `test_control.AuditoriaTests.test_metas_quedan_auditadas` | Metas quedan auditadas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-006 | `test_control.AuditoriaTests.test_cambio_de_clave_auditado_sin_contrasena` | Cambio de clave auditado sin contrasena | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-007 | `test_control.AlertasTests.test_marcar_revisada_la_oculta_solo_para_ese_usuario` | Marcar revisada la oculta solo para ese usuario | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-008 | `test_control.AlertasTests.test_clave_inexistente_o_ajena_no_se_guarda` | Clave inexistente o ajena no se guarda | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-009 | `test_control.AlertasTests.test_consulta_no_marca_y_get_no_permitido` | Consulta no marca y get no permitido | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-010 | `test_control.AlertasTests.test_vista_de_alertas_y_csrf` | Vista de alertas y csrf | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-011 | `test_control.ComentariosTests.test_comentar_gestion_y_compromiso_visibles` | Comentar gestion y compromiso visibles | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-012 | `test_control.ComentariosTests.test_acceso_horizontal_y_solo_lectura` | Acceso horizontal y solo lectura | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-013 | `test_control.ComentariosTests.test_comentario_vacio_se_rechaza` | Comentario vacio se rechaza | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-014 | `test_control.ExportacionTests.test_gestiones_xlsx_solo_ambito_y_metadatos` | Gestiones xlsx solo ambito y metadatos | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-015 | `test_control.ExportacionTests.test_csv_con_filtros_y_sin_inyeccion_de_formulas` | Csv con filtros y sin inyeccion de formulas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-016 | `test_control.ExportacionTests.test_ficha_de_otra_delegacion_404` | Ficha de otra delegacion 404 | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-017 | `test_control.ExportacionTests.test_resumen_tubo_y_formato_invalido` | Resumen tubo y formato invalido | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-018 | `test_control.ExportacionTests.test_casos_exportan_identificador_enmascarado` | Casos exportan identificador enmascarado | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-CTL-019 | `test_control.ExportacionTests.test_anonimo_redirigido` | Anonimo redirigido | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-DEM-001 | `test_demo.DemoDataTests.test_idempotente_y_matriz_real` | Idempotente y matriz real | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-DEM-002 | `test_demo.DemoDataTests.test_periodos_y_estados` | Periodos y estados | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-DEM-003 | `test_demo.DemoDataTests.test_calculo_verificable_territorial_demo` | Valor documentado en docs/reglas-negocio.md (ejemplo con el dataset demo). | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-001 | `test_seguridad.LimiteLoginTests.test_bloquea_tras_intentos_fallidos_incluso_con_clave_correcta` | Bloquea tras intentos fallidos incluso con clave correcta | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-002 | `test_seguridad.LimiteLoginTests.test_login_correcto_reinicia_el_contador` | Login correcto reinicia el contador | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-003 | `test_seguridad.LimiteLoginTests.test_limite_por_ip_frente_a_rociado_de_usuarios` | Limite por ip frente a rociado de usuarios | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-004 | `test_seguridad.AccesoHorizontalTests.test_no_ve_registros_de_otra_delegacion` | No ve registros de otra delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-005 | `test_seguridad.AccesoHorizontalTests.test_no_modifica_registros_de_otra_delegacion` | No modifica registros de otra delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-006 | `test_seguridad.AccesoHorizontalTests.test_listados_no_filtran_datos_ajenos` | Listados no filtran datos ajenos | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-007 | `test_seguridad.AccionesSoloPostTests.test_get_en_acciones_responde_405` | Get en acciones responde 405 | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-008 | `test_seguridad.ErroresYArchivosTests.test_404_sin_trazas_tecnicas` | 404 sin trazas tecnicas | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-009 | `test_seguridad.ErroresYArchivosTests.test_nombres_de_archivo_no_conservan_el_original` | Nombres de archivo no conservan el original | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |
| CP-SEG-010 | `test_seguridad.ErroresYArchivosTests.test_rutas_nuevas_exigen_sesion` | Rutas nuevas exigen sesion | Desarrollo; revisión QA del equipo | PASS — 2026-12-05 |


## Casos de creación de actividades (rama `feat/actividades-obligatorias`)

Módulo **ACT**: campos obligatorios de la tarea, datos del solicitante, teléfonos chilenos, corto o largo plazo, paso de una tarea al tubo y datos demo. Todos con datos ficticios. Se ejecutan con `python manage.py test`, **sin** `collectstatic` (D-066).

| ID | Prueba | Objetivo | Responsable | Resultado de ejecución |
|---|---|---|---|---|
| CP-ACT-001 | `test_actividades.TelefonoTests.test_telefonos_validos_se_normalizan` | Telefonos validos se normalizan | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-002 | `test_actividades.TelefonoTests.test_telefonos_invalidos` | Telefonos invalidos | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-003 | `test_actividades.GestionDesdeTareaTests.test_usa_los_datos_del_solicitante_y_suma` | Usa los datos del solicitante y suma | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-004 | `test_actividades.GestionDesdeTareaTests.test_solicitante_delegado_no_suma` | Solicitante delegado no suma | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-005 | `test_actividades.CompromisoObligatoriosTests.test_campos_obligatorios` | Campos obligatorios | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-006 | `test_actividades.CompromisoObligatoriosTests.test_se_crea_con_los_datos_y_normaliza_el_telefono` | Se crea con los datos y normaliza el telefono | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-007 | `test_actividades.CompromisoObligatoriosTests.test_telefono_invalido_se_rechaza` | Telefono invalido se rechaza | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-008 | `test_actividades.CompromisoObligatoriosTests.test_modelo_exige_los_campos_al_crear_por_servicio` | Modelo exige los campos al crear por servicio | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-009 | `test_actividades.TareaObligatoriosTests.test_falta_cualquier_campo_obligatorio` | Falta cualquier campo obligatorio | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-010 | `test_actividades.TareaObligatoriosTests.test_solo_espacios_no_cuentan` | Solo espacios no cuentan | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-011 | `test_actividades.TareaObligatoriosTests.test_crea_con_datos_validos` | Crea con datos validos | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-012 | `test_actividades.TareaObligatoriosTests.test_fechas_limite_pasada_y_solicitud_futura` | Fechas limite pasada y solicitud futura | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-013 | `test_actividades.TareaObligatoriosTests.test_telefono_con_formato_invalido` | Telefono con formato invalido | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-014 | `test_actividades.TareaObligatoriosTests.test_indicador_de_otro_cargo_o_inactivo` | Indicador de otro cargo o inactivo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-015 | `test_actividades.TareaObligatoriosTests.test_modelo_rechaza_indicador_de_otro_cargo` | Modelo rechaza indicador de otro cargo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-016 | `test_actividades.TareaObligatoriosTests.test_revisor_de_otra_delegacion` | Revisor de otra delegacion | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-017 | `test_actividades.TareaObligatoriosTests.test_coordinacion_puede_ser_revisora` | Coordinacion puede ser revisora | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-018 | `test_actividades.TareaObligatoriosTests.test_formulario_marca_obligatorios_y_no_preselecciona_prioridad` | Formulario marca obligatorios y no preselecciona prioridad | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-019 | `test_actividades.TareaObligatoriosTests.test_error_conserva_lo_escrito_y_muestra_resumen` | Error conserva lo escrito y muestra resumen | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-020 | `test_actividades.TareaObligatoriosTests.test_cargo_sin_matriz_no_exige_indicador` | Cargo sin matriz no exige indicador | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-021 | `test_actividades.DatosAntiguosTests.test_tarea_y_compromiso_antiguos_se_muestran` | Tarea y compromiso antiguos se muestran | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-022 | `test_actividades.DatosEnPantallasTests.test_detalle_revision_y_lista_muestran_solicitante_y_responsable` | Detalle revision y lista muestran solicitante y responsable | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-023 | `test_actividades.PlazoCortoTests.test_parametro_por_defecto_y_editable` | Parametro por defecto y editable | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-024 | `test_actividades.PlazoCortoTests.test_limite_dentro_del_plazo_se_acepta` | Limite dentro del plazo se acepta | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-025 | `test_actividades.PlazoCortoTests.test_supera_el_plazo_y_ofrece_el_tubo_precargado` | Supera el plazo y ofrece el tubo precargado | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-026 | `test_actividades.PlazoCortoTests.test_el_maximo_sale_del_periodo` | El maximo sale del periodo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-027 | `test_actividades.PlazoCortoTests.test_compromiso_con_fecha_corta_se_crea_con_aviso` | Compromiso con fecha corta se crea con aviso | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-028 | `test_actividades.NuevaActividadTests.test_funcionario_ve_ambas_opciones` | Funcionario ve ambas opciones | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-029 | `test_actividades.NuevaActividadTests.test_delegado_y_coordinacion_solo_el_tubo` | Delegado y coordinacion solo el tubo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-030 | `test_actividades.NuevaActividadTests.test_consulta_no_ve_ninguna` | Consulta no ve ninguna | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-031 | `test_actividades.NuevaActividadTests.test_entrada_en_menu_mis_tareas_y_tubo` | Entrada en menu mis tareas y tubo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-032 | `test_actividades.PasarAlTuboTests.test_crea_un_compromiso_vinculado_y_auditado` | Crea un compromiso vinculado y auditado | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-033 | `test_actividades.PasarAlTuboTests.test_fecha_de_compromiso_obligatoria` | Fecha de compromiso obligatoria | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-034 | `test_actividades.PasarAlTuboTests.test_dos_veces_no_duplica` | Dos veces no duplica | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-035 | `test_actividades.PasarAlTuboTests.test_otro_funcionario_recibe_403` | Otro funcionario recibe 403 | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-036 | `test_actividades.PasarAlTuboTests.test_aprobada_o_en_revision_no_se_deriva` | Aprobada o en revision no se deriva | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-037 | `test_actividades.PasarAlTuboTests.test_exige_csrf` | Exige csrf | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-038 | `test_actividades.PasarAlTuboTests.test_derivada_no_admite_evidencia_ni_cuenta_como_pendiente` | Derivada no admite evidencia ni cuenta como pendiente | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-039 | `test_actividades.PasarAlTuboTests.test_lista_muestra_el_tipo` | Lista muestra el tipo | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-040 | `test_settings.TestStorageTests.test_tests_usan_storage_sin_manifiesto` | La suite no depende de collectstatic | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-041 | `test_settings.TestStorageTests.test_runserver_mantiene_manifiesto` | Desarrollo y producción mantienen el manifiesto | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-042 | `test_demo.DemoDataTests.test_tareas_completas_y_una_derivada_al_tubo` | Demo con tareas completas y una derivada | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |
| CP-ACT-043 | `test_volumen.CargarDatosVolumenTests.test_tareas_y_compromisos_con_datos_completos` | Volumen con tareas y compromisos completos | Desarrollo; revisión QA del equipo | PASS — 2026-12-07 |

## Casos de las mejoras del informe final (rama `feat/mejoras-informe`)

Módulo **INF**: cierre de sesión por inactividad, evidencia en PDF, auditoría de accesos denegados, accesibilidad, impresión y respaldo (D-073 a D-078). La integración continua (D-079) corre toda la suite en GitHub Actions. Datos ficticios.

| ID | Prueba | Objetivo | Responsable | Resultado de ejecución |
|---|---|---|---|---|
| CP-INF-001 | `test_mejoras_informe.SesionTests.test_parametros_de_sesion` | 30 minutos, renovación por petición y cierre con el navegador | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-002 | `test_mejoras_informe.SesionTests.test_sin_actividad_vuelve_al_login` | Sesión vencida vuelve al inicio de sesión | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-003 | `test_mejoras_informe.SesionTests.test_cookie_de_sesion_no_persistente` | Cookie de sesión de navegador y HttpOnly | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-004 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_detecta_el_tipo_real` | Detecta JPG, PNG, WEBP y PDF por sus bytes | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-005 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_pdf_aceptado_y_renombrado` | PDF válido aceptado con nombre neutro | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-006 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_archivo_disfrazado_se_rechaza` | Archivo con extensión falsa rechazado | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-007 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_extension_sigue_al_contenido` | La extensión guardada sigue al contenido real | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-008 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_tamano_maximo` | Más de 5 MB rechazado | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-009 | `test_mejoras_informe.EvidenciaPorFirmaTests.test_validar_foto_no_acepta_pdf` | Foto de perfil sigue siendo solo imagen | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-010 | `test_mejoras_informe.EvidenciaPdfEnTareaTests.test_funcionario_sube_pdf_y_el_revisor_lo_abre` | Flujo completo con evidencia PDF | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-011 | `test_mejoras_informe.AccesoDenegadoAuditadoTests.test_403_queda_registrado_sin_query_string` | 403 auditado sin parámetros de la URL | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-012 | `test_mejoras_informe.AccesoDenegadoAuditadoTests.test_respuesta_permitida_no_se_registra` | Acceso permitido no se audita como denegado | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-013 | `test_mejoras_informe.AccesoDenegadoAuditadoTests.test_se_filtra_en_la_pantalla_de_auditoria` | Se filtra en la pantalla de Auditoría | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-014 | `test_mejoras_informe.AccesibilidadTests.test_botones_en_la_barra_superior` | Botones A+ y modo oscuro en la barra superior | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-015 | `test_mejoras_informe.AccesibilidadTests.test_por_defecto_html_sin_clases_de_accesibilidad` | Por defecto la página no cambia | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-016 | `test_mejoras_informe.AccesibilidadTests.test_estilos_solo_bajo_las_clases` | El CSS nuevo solo actúa con las clases activas | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-017 | `test_mejoras_informe.ImprimirTests.test_boton_en_resumen_y_tubo` | Botón Imprimir en resumen y tubo | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-018 | `test_mejoras_informe.ImprimirTests.test_boton_en_ficha` | Botón Imprimir en la ficha | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-019 | `test_mejoras_informe.ImprimirTests.test_css_de_impresion` | La impresión oculta barra, menú, pie y botones | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-020 | `test_mejoras_informe.RespaldoTests.test_zip_con_datos_archivos_e_instrucciones` | ZIP con datos, archivos e instrucciones | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-021 | `test_mejoras_informe.RespaldoTests.test_conserva_solo_los_ultimos` | Conserva solo los últimos N respaldos | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-022 | `test_mejoras_informe.RespaldoTests.test_sin_archivos_cuando_estan_en_s3` | Con S3 no copia archivos y lo explica | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-023 | `test_informe_pendientes.EvidenciaProtegidaTests.test_el_funcionario_y_su_delegado_la_ven` | Dueño, delegado y administración ven la evidencia | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-024 | `test_informe_pendientes.EvidenciaProtegidaTests.test_otra_delegacion_recibe_404_y_anonimo_va_al_login` | Otra delegación recibe 404 y anónimo va al login | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-025 | `test_informe_pendientes.EvidenciaProtegidaTests.test_pdf_con_su_tipo` | El PDF se entrega como PDF | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-026 | `test_informe_pendientes.EvidenciaProtegidaTests.test_sin_archivo_o_tipo_desconocido_es_404` | Sin archivo o tipo desconocido: 404 | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-027 | `test_informe_pendientes.EvidenciaProtegidaTests.test_las_pantallas_no_muestran_la_ruta_de_media` | Las pantallas no muestran la ruta de media | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-028 | `test_informe_pendientes.EvidenciaProtegidaTests.test_evidencia_de_tarea` | Evidencia de tarea con el mismo alcance | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-029 | `test_informe_pendientes.RecuperarClaveTests.test_vence_en_una_hora_y_el_correo_lo_dice` | Enlace de recuperación de 1 hora, avisado en el correo | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-030 | `test_informe_pendientes.RecuperarClaveTests.test_token_vencido_no_sirve` | Un enlace vencido no sirve | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-031 | `test_informe_pendientes.BusquedaTuboTests.test_busca_por_texto_numero_y_telefono` | Búsqueda por texto, N° y teléfono | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-032 | `test_informe_pendientes.BusquedaTuboTests.test_campo_visible_y_filtro_aplicado` | Campo visible y filtro aplicado | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-033 | `test_informe_pendientes.BusquedaTuboTests.test_no_salta_el_alcance_de_la_delegacion` | La búsqueda respeta la delegación | Desarrollo; revisión QA del equipo | PASS — 2026-12-13 |
| CP-INF-034 | `test_informe_pendientes.MenuUsuarioTests.test_menu_con_ficha_clave_y_salida` | El menú del usuario enlaza a su ficha, al cambio de contraseña y cierra sesión por POST | Desarrollo; revisión visual | PASS — 2026-12-13 |
| CP-INF-035 | `test_informe_pendientes.BuscarPeriodosTests.test_buscar_por_nombre` | Busca períodos por nombre | Desarrollo; revisión visual | PASS — 2026-12-13 |
| CP-INF-036 | `test_informe_pendientes.BuscarPeriodosTests.test_buscar_por_anio_o_estado` | Busca períodos por año y por estado | Desarrollo; revisión visual | PASS — 2026-12-13 |
| CP-INF-037 | `test_informe_pendientes.BuscarPeriodosTests.test_sin_texto_muestra_todos_y_hay_campo` | Sin texto muestra todos; sin resultados muestra aviso | Desarrollo; revisión visual | PASS — 2026-12-13 |

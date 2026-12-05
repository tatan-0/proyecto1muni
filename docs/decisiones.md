# Registro de decisiones — SGR Etapa 3

Cada ambigüedad del enunciado se resuelve aquí, no en silencio. Si un requerimiento formal contradice una historia, manda el requerimiento.

| ID | Tema | Decisión tomada | Fuente | Pendiente de confirmar con docente |
|---|---|---|---|---|
| D-001 | Acceso del COORDINADOR a tableros SGR | Hoy el coordinador es redirigido a "Mis tareas" (test `test_coordinator_without_sgr_access_is_redirected_to_mis_tareas`). El prompt de etapa 3 le da vista de todas las delegaciones, administración de períodos e ingreso de felicitaciones. Se le dará acceso global de lectura en la fase 6 y se actualizará ese test. | Prompt etapa 3 §7.5, §3; regla Octubre 8 | No |
| D-002 | Ámbito de VERIFICADOR y CONSULTA | Ambos ven solo su delegación, la de su ficha SGR o, si no tienen ficha, el sector de su cuenta. CONSULTA es solo lectura: no registra gestiones ni ve el enlace "Registrar gestión". Un usuario con CONSULTA y otro rol operativo conserva los permisos del otro rol. | Prompt §2.5 | No |
| D-003 | Sector obligatorio por rol | El formulario de usuarios exige sector para DELEGADO, VERIFICADOR, CONSULTA, FUNCIONARIO y PROFESIONAL. Solo ADMINISTRADOR y COORDINADOR pueden quedar sin delegación, porque su ámbito es global. | Prompt §2.5, §12.3 (acceso horizontal) | No |
| D-004 | Cuentas demo | `crear_usuarios_demo` crea una cuenta por rol, todas en "Delegación Rural": `admin_sgr`, `coord_sgr`, `delegado_sgr`, `verificador_sgr`, `prof_sgr` (ahora grupo FUNCIONARIO; PROFESIONAL sigue como alias) y `consulta_sgr`. La contraseña sale de `SGR_DEMO_PASSWORD`. | Prompt §2.5 | No |
| D-005 | Hasher de contraseñas en pruebas | Al ejecutar `manage.py test` se usa `MD5PasswordHasher` para que la suite no tarde minutos. No afecta la ejecución normal ni producción. | Higiene de desarrollo | No |
| D-006 | `collectstatic` antes de las pruebas | Las vistas usan `CompressedManifestStaticFilesStorage`; en un clon nuevo hay que ejecutar `collectstatic` antes de `test`, como ya indica el README. | README §Pruebas | No |

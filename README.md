# Sistema de Gestión de Resultados (SGR) — Municipalidad de La Serena

Aplicación académica (INACAP) para medir y acompañar el trabajo territorial de las delegaciones municipales de La Serena: registro de gestiones con código de evidencia y validación, agenda colectiva ("tubo de trabajo"), atención social, cálculo de cumplimiento con la matriz SGR y las reglas de Octubre 2026, tableros por rol, auditoría y exportación. **Todos los datos de demostración son ficticios.**

Stack: Django 5.2 · Python 3.11+ · plantillas Django con Tailwind/DaisyUI compilado · SQLite en local y MySQL en producción · WhiteNoise · Gunicorn y Nginx en AWS EC2.

## Inicio rápido en Windows

1. Instala Python 3.11 o posterior.
2. Descarga este repositorio y abre PowerShell en su carpeta.
3. (Opcional, recomendado para la demo) Define la contraseña de las cuentas demo por rol **solo en esa ventana**:

   ```powershell
   $env:SGR_DEMO_PASSWORD = "elige-una-clave-segura"
   ```

4. Ejecuta:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\iniciar_sgr_local.ps1
   ```

El script crea un entorno Python local, instala las dependencias, migra la base SQLite, ejecuta `collectstatic`, carga los datos demo (`load_demo_data`) y, si definiste `SGR_DEMO_PASSWORD`, crea una cuenta por rol (`crear_usuarios_demo`). La primera vez también pide crear una cuenta administradora. Luego abre la aplicación en <http://127.0.0.1:8000/>. Deja la ventana abierta mientras la usas; `Ctrl+C` detiene el servidor.

## Cuentas demo por rol

`crear_usuarios_demo` crea estas cuentas en la **Delegación Rural**, con la contraseña de `SGR_DEMO_PASSWORD`. La contraseña nunca se guarda en el repositorio.

| Usuario | Rol | Qué puede hacer |
|---|---|---|
| `admin_sgr` | ADMINISTRADOR | Todo: catálogos, usuarios, períodos (crear, cerrar y reabrir con motivo), parámetros, auditoría. |
| `coord_sgr` | COORDINADOR | Vista de todas las delegaciones, vista por cargos, períodos, metas, felicitaciones y reclamos, auditoría. |
| `delegado_sgr` | DELEGADO | Su delegación: valida evidencias, gestiona el tubo y reasigna, ingresa felicitaciones, reclamos y ausencias, ve rezagados y alertas. |
| `verificador_sgr` | VERIFICADOR | Valida evidencias de su delegación (nunca las propias). |
| `prof_sgr` | FUNCIONARIO (Territorial OO.CC.) | Registra sus gestiones con foto, sus compromisos y casos; ve su ficha y su semáforo. |
| `consulta_sgr` | CONSULTA | Solo lectura de los tableros e informes de su delegación. |

`load_demo_data` agrega además un equipo ficticio completo en la Delegación Rural (un funcionario por cargo de la matriz) y un funcionario ficticio en cada una de las otras cinco delegaciones. Esas cuentas **no tienen contraseña utilizable**: sirven para poblar los tableros. El dataset trae un período cerrado (T3 2026) y uno abierto (01-10-2026 a 31-12-2026), gestiones en los cuatro estados de validación, compromisos en los cuatro estados (con vencidos), ausencias, una felicitación, un reclamo y un caso social con 3 gestiones. El cálculo de ejemplo de la funcionaria Territorial OO.CC. se explica paso a paso en [docs/reglas-negocio.md](docs/reglas-negocio.md).

## Datos de volumen para pruebas de carga y la presentación

```powershell
python manage.py load_demo_data
$env:SGR_DEMO_PASSWORD = "una-clave-de-prueba"
python manage.py cargar_datos_volumen --funcionarios 60 --semilla 42   # ~7.900 gestiones ficticias
python manage.py cargar_datos_volumen --limpiar                         # las retira
```

El comando crea las cuentas `vol_admin`, `vol_coordinador`, `vol_delegado`, `vol_verificador`, `vol_consulta` y un funcionario `vol_func_NNN`, cuyo nombre muestra al terminar. Mediciones y detalles: [docs/pruebas-carga.md](docs/pruebas-carga.md). Guion de la demostración: [docs/guion-presentacion.md](docs/guion-presentacion.md).

## Módulos

- **Roles y permisos por delegación**: ADMINISTRADOR, COORDINADOR, DELEGADO, VERIFICADOR, CONSULTA y FUNCIONARIO (PROFESIONAL es un alias). Los permisos se validan en el servidor.
- **Períodos de medición** con parámetros editables, ítems versionados por período, excepción de ponderación con motivo, y cierre inmutable con snapshot (la reapertura es solo del administrador y queda auditada).
- **Gestiones** con código de evidencia (`PREFIJO+MMDD-NNNN`), foto validada, bandeja de validación (aprobar, rechazar o pedir corrección), búsqueda por código y concurrencia optimista.
- **Agenda colectiva / tubo de trabajo**: compromisos correlativos por delegación, estados, plazos con color y texto, historial, reasignación y resumen colectivo.
- **Cálculos**: meta ajustada por ausencias, tope por ítem, felicitaciones y reclamos, meta esperada al día y semáforo.
- **Ficha personal, dashboard por rol, resumen de delegación, vista por cargos y rezagados.**
- **Atención social**: catálogo de tipos y subatenciones, casos con identificador enmascarado y hasta 3 gestiones por caso, sin doble conteo.
- **Auditoría** de solo lectura, **exportación CSV/XLSX** según el ámbito, **comentarios** y **alertas** que se pueden marcar como revisadas.
- **Panel del funcionario**: "Mis metas del período", con una tarjeta por ítem que tiene barra, estado y un mensaje con números (cuánto falta, ritmo por día, margen hasta el tope).
- **Gráficos accesibles** con Chart.js **local**, sin CDN: medidor, avance acumulado con proyección, cumplimiento por ítem, gestiones por día, tortas, gráficos del equipo y comparación de delegaciones. Cada gráfico trae su tabla de datos.
- **Alertas del funcionario** (sin ingreso, cierre semanal, proyección, fin de período y mensaje nuevo) y una **campana** con contador en el menú.
- **Máximo diario visible**: el formulario muestra "Hoy llevas X de 7" y hay un endpoint JSON protegido, `/gestiones/cupo-diario/`.
- **Mensajes del delegado** a un funcionario o a toda la delegación, con prioridad, plantillas, acuses de lectura y auditoría.
- **Análisis** del funcionario y del equipo, con un párrafo de conclusiones automáticas.
- **Nueva actividad** (`/actividades/nueva/`): elige **corto plazo** (tarea que hace el propio funcionario, hasta `dias_max_corto_plazo` = 15 días) o **largo plazo** (compromiso del tubo de la delegación). Todos los campos de la tarea son obligatorios: detalle, indicador del cargo, **datos del solicitante** y responsables. Los teléfonos se validan y se guardan como `+56XXXXXXXXX`. Una tarea que supera el plazo se ofrece al tubo con los datos precargados, y una tarea ya creada puede **pasar al tubo** (queda "Derivada al tubo", vinculada a su compromiso).
- Se conservan: tareas con evidencia, catálogos con borrado lógico, importación de organizaciones, recuperación y cambio obligatorio de contraseña.

## Inicio manual

Requiere Python 3.11 o posterior. Node.js/npm solo hace falta para recompilar el CSS.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py collectstatic --noinput
.\.venv\Scripts\python.exe manage.py load_demo_data
$env:SGR_DEMO_PASSWORD = "elige-una-clave-segura"
.\.venv\Scripts\python.exe manage.py crear_usuarios_demo
.\.venv\Scripts\python.exe manage.py runserver
```

Si modificas estilos de Tailwind: `npm ci` y `npm run build:css`. La aplicación ya incluye el CSS compilado.

La configuración local usa SQLite y valores de desarrollo. En producción se deben definir `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DJANGO_ALLOWED_HOSTS` y los parámetros de base de datos (`DB_ENGINE=mysql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`). La aplicación no arranca si faltan el secreto o los hosts permitidos. No guardes secretos ni credenciales en el repositorio.

## Cargar las organizaciones desde el Excel

La base de juntas de vecinos y organizaciones está en `datos/base_datos_JJVV_sin_verificar.xlsx` (2.709 filas, sin verificar). Se carga en la tabla de organizaciones comunitarias con:

```powershell
python manage.py migrate
python manage.py importar_organizaciones datos\base_datos_JJVV_sin_verificar.xlsx
```

El script `iniciar_sgr_local.ps1` ya ejecuta estos pasos si el Excel está en `datos/`.

- **Es repetible**: una organización que ya existe (mismo nombre y delegación) se omite, así que volver a ejecutarlo no duplica nada ni pisa lo que se editó en el sistema. Con `--actualizar` se refrescan sus datos del Excel (domicilio, socios, fechas y registros; no cambia tipo, descripción ni estado).
- **`--simular`** muestra el resumen sin guardar nada.
- **Delegaciones**: `CIAS`, `CENTRO`, `PAMPA`, `RURAL`, `ANTENA` y `AV DEL MAR` se asignan a las delegaciones del sistema. Las organizaciones de `ALFALFARES` y las que no tienen territorio quedan sin delegación.
- **Tipo**: el Excel no lo trae, por eso todas quedan como "Sin clasificar" hasta que se edite cada una.
- **Datos dudosos** (fechas del año 1900 o futuras, "6 CLUBES" en la columna de socios, registros como `352-BIS`) no se inventan ni se descartan en silencio: el campo queda vacío o con el texto original y el motivo se anota en "observaciones de la carga de datos" de cada organización.
- En producción, ejecuta `migrate` e `importar_organizaciones` una sola vez con las variables de MySQL definidas.

## Pruebas

Las pruebas **no necesitan** `collectstatic`: al ejecutar `manage.py test`, `config/settings.py` cambia el almacenamiento de estáticos a `StaticFilesStorage` (sin manifiesto, D-066). En desarrollo y producción se sigue usando el de WhiteNoise con manifiesto, así que antes de desplegar sí hay que ejecutar `collectstatic`.

```powershell
python manage.py makemigrations --check --dry-run
python manage.py check
python manage.py test
```

En GitHub, cada push y pull request corre estas mismas revisiones y la suite completa (GitHub Actions, `.github/workflows/pruebas.yml`, D-079).

El plan de casos (IDs `CP-<MÓDULO>-NNN`) está en [docs/plan-pruebas-unitarias.md](docs/plan-pruebas-unitarias.md) y la matriz HU ↔ requisito ↔ prueba en [docs/trazabilidad.md](docs/trazabilidad.md).

## Documentación

- [Reglas de negocio y fórmulas, con un ejemplo verificable](docs/reglas-negocio.md)
- [Modelo de datos (diagrama ER)](docs/modelo-datos.md)
- [Registro de decisiones](docs/decisiones.md): cada ambigüedad resuelta, con lo que queda por confirmar con el docente.
- [Pruebas de carga y rendimiento](docs/pruebas-carga.md)
- [Guion de la presentación](docs/guion-presentacion.md)
- Gráficos: Chart.js 4.6.3 se copia a `gestion/static/gestion/vendor/` con `npm ci && npm run vendor:chart` (D-056). No se carga desde ningún CDN.

## Limitaciones conocidas

- **Caso real "Territorial OO.CC. 2" (≈77,4 %)**: la matriz Excel real no está en el repositorio. El test usa avances ilustrativos (D-028) y hay que reemplazarlos por los de la planilla.
- **Tope por ítem**: el sistema aplica el 120 % por ítem (regla 7); la planilla Excel no lo aplicaba, así que los resultados pueden diferir (D-029).
- **Días hábiles**: se cuentan de lunes a viernes; los feriados no se descuentan automáticamente (se pueden registrar como ausencia).
- **Límite de intentos de login**: usa la caché de Django. Con varios workers de Gunicorn conviene configurar una caché compartida (D-047).
- **Alertas y mensajes**: se calculan al cargar la página; no se envían correos ni notificaciones push. La campana guarda su conteo 2 minutos en caché.
- **Proyección al cierre**: es lineal (el ritmo de hoy se mantiene); no anticipa estacionalidad (D-058).
- **Tubo de cartas (P2)**: no implementado (D-044).
- Las HU cuyo texto no estaba disponible se marcan "por confirmar" en la trazabilidad.

## Respaldo

```powershell
python manage.py respaldo                      # ZIP en respaldos/, conserva los últimos 7
python manage.py respaldo --destino D:\SGR --conservar 14
```

Cada ZIP trae `datos.json`, las fotos y PDF (si están en el disco) y un `LEEME.txt` con los pasos para restaurar (D-078). Contiene datos personales: guárdalo con acceso restringido y nunca en el repositorio.

## Accesibilidad e impresión

- **A+** y **◐** en la barra superior activan letra más grande y modo oscuro (fondo negro); cada navegador recuerda la elección (D-076, D-083).
- **Imprimir** (junto a "Exportar") imprime o guarda en PDF el resumen, el tubo, la ficha, las gestiones o los casos sin el menú ni los botones (D-077).
- La sesión se cierra tras 30 minutos sin actividad y al cerrar el navegador (D-073).

## Seguridad y arquitectura

- [Estándares de seguridad](SECURITY.md)
- [Arquitectura 4+1](docs/arquitectura-4mas1.md)
- [Preparación de despliegue AWS](docs/despliegue-aws.md)

## Paquete para Elastic Beanstalk

El repositorio incluye `Procfile`, `.ebextensions/01_django.config` y `.env.example` como base de configuración. `collectstatic` prepara los archivos servidos por WhiteNoise; Gunicorn inicia `config.wsgi:application`. `.env.example` es una plantilla de referencia: Django no carga archivos `.env` automáticamente, así que define las variables en tu terminal local. En AWS define las variables en la configuración protegida del entorno, sin subir `.env`. Las migraciones se ejecutan manualmente una vez tras verificar el destino. En el servidor EC2 los comandos de administración se ejecutan con `./manage.sh` (por ejemplo `./manage.sh migrate`), que carga `/etc/sgr.env` y se niega a seguir si la base no es MySQL; ver `docs/despliegue-aws.md`.

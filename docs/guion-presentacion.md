# Guion de presentación — SGR Municipalidad de La Serena

Duración sugerida: **15 minutos de demostración y 5 de preguntas**. Todos los datos que se muestran son **ficticios**: los generan `load_demo_data` y `cargar_datos_volumen`.

## 0. Preparación (el día antes y 10 minutos antes)

1. **Cargar los datos** en la base de la presentación:
   ```bash
   python manage.py migrate
   python manage.py load_demo_data
   export SGR_DEMO_PASSWORD='(la clave acordada por el equipo)'
   python manage.py crear_usuarios_demo
   python manage.py cargar_datos_volumen --funcionarios 60 --semilla 42
   ```
   Anota el usuario funcionario que muestra el comando, por ejemplo `vol_func_007`.
2. **Abrir cuatro ventanas privadas**, cada una con su sesión iniciada:
   - `vol_func_007` (funcionario);
   - `vol_delegado` (delegado de la Delegación Avenida del Mar);
   - `vol_coordinador`;
   - `vol_admin`.
3. **Plan sin internet**:
   - Chart.js está dentro del proyecto (`static/gestion/vendor/`), así que los gráficos funcionan sin conexión.
   - Si el servidor de AWS no responde, presenta desde `python manage.py runserver` en el portátil con la misma base.
4. **Cifras con la carga del 07-12-2026, de referencia**:
   - Las cifras cambian según el día en que se carguen los datos. Antes de presentar, revisa las de ese día.
   - `vol_func_007` (Planificación y Control): **79,1 %** frente a 72,7 % esperado, semáforo verde, proyección al cierre **108,8 %**.
   - Delegación Avenida del Mar: 12 funcionarios, promedio 48,9 %, tubo al 37,5 %, semáforos 2 verde, 3 ámbar y 6 rojo.

## 1. El problema (1 minuto)

> "Hoy el cumplimiento se calcula a mano en una planilla al final del trimestre. El funcionario no sabe cómo va hasta que ya es tarde, y el delegado no ve a tiempo quién necesita apoyo. El SGR registra cada gestión con evidencia, la valida y calcula el avance **todos los días** con las mismas reglas de la matriz SGR."

## 2. El funcionario: "¿cómo voy?" (5 minutos) — ventana `vol_func_007`

1. **Resumen → Mis metas del período**:
   - Muestra el semáforo con texto ("En meta"), los días hábiles restantes y la fecha de cierre.
   - Lee en voz alta los dos mensajes del recuadro, por ejemplo: *"Semáforo verde: llevas 79,1 % y lo esperado a hoy es 72,7 %…"*.
   - Resalta que **el sistema dice cuánto falta en números**, no solo un color.
2. **Una tarjeta de ítem**:
   - La barra marca la meta (100 %), lo esperado a hoy y, en gris, lo pendiente de validar.
   - Lee el mensaje de la tarjeta: cuántas gestiones faltan, el ritmo por día y qué pasaría si se aprueban las pendientes.
3. **Cómo voy avanzando**, los gráficos:
   - **Avance acumulado**: la línea real, el esperado y la proyección punteada al cierre.
   - **Cumplimiento por ítem**: muestra el tope de 120 % y explica que pasado el tope ya no suma.
   - **Gestiones por día**: la línea roja es el máximo diario de 7.
   - Abre **"Ver los datos"** para mostrar que cada gráfico tiene su tabla (accesibilidad).
4. **Mi análisis del período**: lee el párrafo de conclusiones. Destaca "dónde más rinde una gestión" y la comparación con el período anterior, que ya está cerrado.
5. **Registrar gestión**:
   - Muestra el contador "Hoy llevas X de 7".
   - Explica que con 6 aparece un aviso ámbar y que con 7 el botón se bloquea.
   - Muestra que las ayudas de los campos explican qué no suma (reglas 1, 2 y 5).
   - Cambia la fecha y comenta que el contador se actualiza solo.
6. **Campana de alertas**: según el día aparecen "ayer no registraste", el cierre semanal del lunes, la proyección o el fin de período.

### 2 bis. Nueva actividad: corto plazo o tubo (2 minutos) — ventana `vol_func_007`

1. Menú **Tareas y evidencias → Nueva actividad**: muestra las dos opciones y lee la línea de cada una ("se resuelve en hasta 15 días" / "requiere coordinación con otras áreas o más de 15 días").
2. Elige **Corto plazo · Tarea**. Muestra las cuatro secciones (tipo y plazo, detalle, solicitante, responsables) y los `*` de obligatorio.
3. Pulsa **Crear** con el formulario vacío: aparece el resumen de errores arriba y cada error junto a su campo.
4. Completa con datos ficticios (solicitante "Vecina Ficticia", teléfono `9 1234 5678`) y pon una fecha límite a **20 días**. Al guardar aparece: *"Esta actividad supera los 15 días de corto plazo. Ingrésala al tubo de trabajo (largo plazo)."*
5. Pulsa **Ingresar al tubo con estos datos →**: el formulario del tubo se abre con la actividad, el solicitante, el teléfono y el territorio ya escritos. Ingresa el compromiso.
6. Otra variante: en "Mis tareas", abre una tarea pendiente → **Pasar al tubo (largo plazo)** → elige la fecha de compromiso. La tarea queda "Derivada al tubo", sin opción de subir evidencia y con enlace al compromiso.
7. Abre **Agenda de compromisos**: el compromiso aparece con la etiqueta "Desde tarea N° …" en la agenda colectiva de la delegación.

## 3. El delegado: "¿quién necesita apoyo?" (4 minutos) — ventana `vol_delegado`

1. **Resumen territorial**, en la delegación del delegado:
   - **Análisis del equipo**: lee las conclusiones (quiénes requieren apoyo, el ítem más débil, cuánto le falta al tubo y la carga de validación).
   - **Gráficos**: semáforos del equipo, cumplimiento por funcionario con la línea del 80 % colectivo, estado del tubo y el promedio del equipo en el tiempo.
2. **Mensajes → Nuevo mensaje**:
   - Elige la plantilla "Cierre del período", luego toda la delegación y prioridad alta.
   - Envía y muestra **"Acuses de lectura · 0 de N"**.
3. Pasa a la ventana del funcionario y recarga:
   - Aparece el aviso del mensaje y el contador en "Mensajes".
   - Ábrelo, vuelve al delegado y recarga: **"1 de N"** leído.
4. **Bandeja de validación**: aprueba una gestión. Explica que solo las aprobadas y contabilizables suman.

## 4. Coordinación y administración: "la foto completa" (3 minutos) — ventanas `vol_coordinador` y `vol_admin`

1. **Resumen territorial sin delegación**:
   - El gráfico compara las 6 delegaciones (promedio de cumplimiento y % del tubo, con la línea del 80 %).
   - La torta muestra las gestiones por cargo.
2. **Vista por cargos y Rezagados.**
3. **Rendimiento** (con `vol_admin`): con 60 funcionarios y unas 7.900 gestiones, el resumen de administración pasó de **3.581 consultas y 5,5 s a 123 consultas y 0,33 s** (`docs/pruebas-carga.md`).
4. **Auditoría**: muestra el registro `enviar_mensaje` del paso 3. Cada envío y cada validación quedan auditados.

## 5. Cierre (1 minuto)

> "Lo que antes se veía a fin de trimestre, el funcionario lo ve hoy, con números: cuánto lleva, cuánto le falta y a qué ritmo. El delegado sabe a quién apoyar y lo puede contactar desde el sistema. Todo se calcula con las reglas de la matriz SGR, con pruebas automáticas que lo verifican."

Cifras para cerrar:
- más de 300 pruebas automáticas;
- reglas 1 a 10 implementadas;
- datos 100 % ficticios.

## 6. Preguntas probables

| Pregunta | Respuesta corta |
|---|---|
| ¿Cómo se calcula la proyección? | Lineal: cumplimiento de hoy ÷ días hábiles transcurridos × días hábiles del período, descontando las ausencias (D-058). |
| ¿Qué es un "día sin ingreso"? | Un día hábil sin gestiones con esa fecha de realización. No cuentan las ausencias, los fines de semana ni los días anteriores al período (D-060). |
| ¿Por qué no suma una gestión aprobada? | Porque no cumple las reglas 1, 2 o 5: es de coordinación, es "otra gestión", le falta el teléfono o el usuario es delegado. La gestión lo explica en su detalle (D-059). |
| ¿Funciona sin internet? | Sí: Chart.js está dentro del proyecto, sin CDN (D-056). |
| ¿Un funcionario puede ver los datos de otro? | No. El funcionario ve solo lo suyo, el delegado ve su delegación, y coordinación y administración ven todo. Se valida en el servidor y hay pruebas de permisos. |
| ¿Se pueden cambiar los umbrales? | Sí. El máximo diario, los días de aviso, el umbral colectivo, etc. son parámetros del período, con un valor por defecto. |
| ¿Los datos son reales? | No. Todo es ficticio; los Excel reales están excluidos del repositorio. |

from decimal import Decimal
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone

from gestion.validators import EXTENSIONES_EVIDENCIA, es_pdf, es_txt, normalizar_telefono, validar_telefono_cl


class TipoCalculo(models.TextChoices):
    CONTEO = "CONTEO", "Conteo de gestiones aprobadas"
    PORCENTAJE_TUBO = "PORCENTAJE_TUBO", "% de compromisos del tubo realizados"
    CUMPLIMIENTO_DIRECTO = "CUMPLIMIENTO_DIRECTO", "Cumplimiento directo (emergencia)"


class OrigenSolicitud(models.TextChoices):
    """Origen de quien pide una actividad; lo comparten la tarea y el compromiso del tubo."""

    INTERNO = "INT", "Interno"
    EXTERNO = "EXT", "Externo"


def normalizar_telefonos(instancia, campos):
    """Deja cada teléfono válido como `+56XXXXXXXXX`. Los inválidos ya los reportó `clean_fields`."""
    for campo in campos:
        valor = getattr(instancia, campo, "")
        if valor:
            try:
                setattr(instancia, campo, normalizar_telefono(valor))
            except ValidationError:
                pass


class Tarea(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        EN_PROGRESO = "en_progreso", "En progreso"
        EN_REVISION = "en_revision", "En revisión"
        APROBADA = "aprobada", "Aprobada"
        RECHAZADA = "rechazada", "Rechazada"
        MAS_ANTECEDENTES = "mas_antecedentes", "Más antecedentes"
        DERIVADA_TUBO = "derivada_tubo", "Derivada al tubo"

    # Estados en que la tarea sigue en manos del funcionario (cuentan como pendientes).
    ESTADOS_PENDIENTES = ("pendiente", "en_progreso", "rechazada", "mas_antecedentes")

    class Prioridad(models.TextChoices):
        ALTA = "alta", "Alta"
        MEDIA = "media", "Media"
        BAJA = "baja", "Baja"

    titulo = models.CharField(max_length=200)
    descripcion = models.TextField()
    sector = models.ForeignKey(
        "Delegacion", null=True, blank=True, on_delete=models.PROTECT,
        related_name="tareas", verbose_name="Sector",
    )
    ubicacion = models.CharField("Calle o dirección", max_length=200, blank=True)
    prioridad = models.CharField(max_length=10, choices=Prioridad.choices, default=Prioridad.MEDIA)
    fecha_limite = models.DateField()
    estado = models.CharField(max_length=16, choices=Estado.choices, default=Estado.PENDIENTE)

    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tareas_creadas"
    )
    profesional = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tareas_asignadas",
        blank=True, null=True,
        limit_choices_to={"groups__name__in": ("PROFESIONAL", "FUNCIONARIO")},
    )
    delegado = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="tareas_a_revisar",
        limit_choices_to=(
            models.Q(groups__name__in=("DELEGADO", "COORDINADOR", "ADMINISTRADOR"))
            | models.Q(is_superuser=True)
        ),
    )
    indicador = models.ForeignKey(
        "Indicador", null=True, blank=True, on_delete=models.PROTECT,
        related_name="tareas", verbose_name="Indicador al que aporta",
    )
    creada_en = models.DateTimeField(auto_now_add=True)

    @property
    def derivada(self):
        return self.estado == self.Estado.DERIVADA_TUBO

    @property
    def derivable(self):
        """Puede pasar al tubo: aún no se aprobó, no espera revisión y no se derivó antes."""
        return not self.cumplida and not self.compromiso_id and self.estado not in (
            self.Estado.APROBADA, self.Estado.EN_REVISION, self.Estado.DERIVADA_TUBO,
        )

    @property
    def lugar(self):
        partes = [str(self.sector) if self.sector_id else "", self.ubicacion]
        return " · ".join(p for p in partes if p)

    cumplida = models.BooleanField(default=False)
    validada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tareas_validadas",
    )
    validada_en = models.DateTimeField(null=True, blank=True)
    observaciones_revision = models.TextField(blank=True)
    responsable_nombre = models.CharField("Nombre del responsable a cumplir la petición", max_length=160, blank=True)
    responsable_telefono = models.CharField(
        "Teléfono del responsable", max_length=40, blank=True, validators=[validar_telefono_cl]
    )
    responsable_correo = models.EmailField("Correo del responsable", blank=True)

    # Quien pide la actividad (vecino, organización o área municipal). Los registros antiguos los
    # tienen vacíos: la obligatoriedad se exige en el formulario y en clean() (D-067).
    solicitante_nombre = models.CharField("Nombre del solicitante", max_length=160, blank=True)
    solicitante_telefono = models.CharField(
        "Teléfono del solicitante", max_length=40, blank=True, validators=[validar_telefono_cl]
    )
    solicitante_correo = models.EmailField("Correo del solicitante", blank=True)
    solicitante_origen = models.CharField(
        "Origen de la solicitud", max_length=3, choices=OrigenSolicitud.choices, blank=True
    )
    solicitante_es_delegado = models.BooleanField(
        "El solicitante es delegado", default=False,
        help_text="Si quien pide la actividad es delegado, al aprobarse no suma avance (regla 5).",
    )
    fecha_solicitud = models.DateField("Fecha de solicitud", null=True, blank=True)
    compromiso = models.ForeignKey(
        "Compromiso", null=True, blank=True, on_delete=models.SET_NULL, related_name="tareas_derivadas",
        verbose_name="Compromiso del tubo",
        help_text="Si la tarea pasó al tubo (largo plazo), el compromiso que la reemplaza. Uno por tarea (D-072).",
    )

    CAMPOS_TELEFONO = ("responsable_telefono", "solicitante_telefono")

    class Meta:
        ordering = ["fecha_limite", "-creada_en"]

    def _estado_guardado(self):
        if not self.pk:
            return None
        return Tarea.objects.filter(pk=self.pk).values_list("estado", flat=True).first()

    # Obligatorios al crear y al editar (D-067). El indicador depende del cargo (ver clean()).
    CAMPOS_OBLIGATORIOS = (
        "titulo", "descripcion", "ubicacion", "prioridad", "fecha_limite", "solicitante_nombre",
        "solicitante_telefono", "solicitante_origen", "fecha_solicitud", "delegado", "responsable_nombre",
        "responsable_telefono", "responsable_correo",
    )

    def _guardado(self):
        """Valores ya guardados de los campos con reglas que dependen del contexto."""
        if not self.pk:
            return {}
        return Tarea.objects.filter(pk=self.pk).values("fecha_limite", "indicador_id", "delegado_id").first() or {}

    def cargo_del_profesional(self):
        try:
            return self.profesional.perfil_sgr.cargo if self.profesional_id else None
        except Funcionario.DoesNotExist:
            return None

    def indicadores_permitidos(self):
        """Indicadores activos del cargo del funcionario a cargo (los únicos que suman al aprobar)."""
        cargo = self.cargo_del_profesional()
        if cargo is None:
            return Indicador.objects.none()
        return Indicador.objects.filter(cargo=cargo, activo=True)

    def clean(self):
        errores = {}
        for campo in self.CAMPOS_OBLIGATORIOS:
            valor = getattr(self, f"{campo}_id" if campo == "delegado" else campo)
            if isinstance(valor, str):
                valor = valor.strip()
                setattr(self, campo, valor)
            if valor in (None, ""):
                errores[campo] = "Este campo es obligatorio."
        normalizar_telefonos(self, self.CAMPOS_TELEFONO)

        hoy = timezone.localdate()
        antes = self._guardado()
        if self.fecha_solicitud and self.fecha_solicitud > hoy:
            errores["fecha_solicitud"] = "La fecha de solicitud no puede ser posterior a hoy."
        if self.fecha_limite and self.fecha_limite != antes.get("fecha_limite"):
            from gestion.services.periodos import parametro

            maximo = parametro("dias_max_corto_plazo", fecha=hoy)
            if self.fecha_limite < hoy:
                errores["fecha_limite"] = "La fecha límite debe ser hoy o posterior."
            elif (self.fecha_limite - hoy).days > maximo:
                errores["fecha_limite"] = ValidationError(
                    f"Esta actividad supera los {maximo} días de corto plazo. "
                    "Ingrésala al tubo de trabajo (largo plazo).",
                    code="supera_corto_plazo",
                )
            elif self.fecha_solicitud and self.fecha_limite < self.fecha_solicitud:
                errores["fecha_limite"] = "La fecha límite no puede ser anterior a la fecha de solicitud."

        permitidos = self.indicadores_permitidos()
        if self.indicador_id:
            if self.indicador_id != antes.get("indicador_id") and not permitidos.filter(pk=self.indicador_id).exists():
                errores["indicador"] = (
                    "Elige un indicador activo de tu cargo: una tarea con un indicador de otro cargo no suma."
                )
        elif permitidos.exists():
            errores["indicador"] = "Este campo es obligatorio."

        if self.delegado_id and self.delegado_id != antes.get("delegado_id"):
            from gestion.permissions import revisores_de_sector

            if not revisores_de_sector(self.sector_id).filter(pk=self.delegado_id).exists():
                errores["delegado"] = (
                    "El revisor debe ser el delegado de tu delegación o una persona de coordinación o administración."
                )
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self._estado_guardado() == self.Estado.APROBADA:
            raise ValidationError("Una tarea aprobada no se puede modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self._estado_guardado() == self.Estado.APROBADA:
            raise ValidationError("Una tarea aprobada no se puede eliminar.")
        return super().delete(*args, **kwargs)

    def __str__(self):
        return self.titulo


def ruta_evidencia_tarea(instance, filename):
    """Nombre seguro y aleatorio: nunca se conserva el nombre original del archivo subido."""
    import secrets

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    if extension not in EXTENSIONES_EVIDENCIA:
        extension = "jpg"
    return f"evidencias/{timezone.localdate():%Y/%m}/{secrets.token_hex(12)}.{extension}"


class Evidencia(models.Model):
    class Tipo(models.TextChoices):
        EJECUCION = "ejecucion", "Evidencia de ejecución"
        VERIFICACION = "verificacion", "Verificación del delegado"
        ANTECEDENTE = "antecedente", "Antecedente de la solicitud"

    tarea = models.ForeignKey(Tarea, on_delete=models.CASCADE, related_name="evidencias")
    # FileField: acepta fotos y PDF; el tipo real lo comprueba validators.validar_evidencia (D-074).
    imagen = models.FileField("foto o PDF de evidencia", upload_to=ruta_evidencia_tarea)

    @property
    def es_pdf(self):
        return es_pdf(self.imagen.name)

    @property
    def es_txt(self):
        return es_txt(self.imagen.name)
    descripcion = models.CharField(max_length=200, blank=True)
    tipo = models.CharField(max_length=15, choices=Tipo.choices, default=Tipo.EJECUCION)
    subida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    subida_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-subida_en"]

    def _tarea_aprobada(self):
        return Tarea.objects.filter(
            pk=self.tarea_id, estado=Tarea.Estado.APROBADA
        ).exists()

    def save(self, *args, **kwargs):
        if self._tarea_aprobada():
            raise ValidationError("La tarea está aprobada: sus evidencias ya no se pueden modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self._tarea_aprobada():
            raise ValidationError("La tarea está aprobada: sus evidencias ya no se pueden modificar.")
        return super().delete(*args, **kwargs)


class Delegacion(models.Model):
    nombre = models.CharField("nombre", max_length=120, unique=True)
    descripcion_territorial = models.TextField("descripción territorial", blank=True)
    activo = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "delegación"
        verbose_name_plural = "delegaciones"

    def __str__(self):
        return self.nombre


class Cargo(models.Model):
    nombre = models.CharField("nombre", max_length=120, unique=True)
    area = models.CharField("área", max_length=120, blank=True)
    funciones = models.TextField("funciones y responsabilidades", blank=True)
    prefijo = models.CharField(
        "prefijo de código de evidencia", max_length=4, unique=True, null=True, blank=True,
        validators=[RegexValidator(r"^[A-Z]{3,4}$", "Usa de 3 a 4 letras mayúsculas, sin tildes.")],
        help_text="Ej.: PYG. Se antepone al código de cada gestión (PYG0708-0001).",
    )
    valor_reclamo_pct = models.PositiveSmallIntegerField(
        "descuento por reclamo (%)", default=30, validators=[MaxValueValidator(100)],
        help_text="Puntos que resta cada reclamo formal. Por defecto 30; Coordinador de Servicios Comunitarios 20.",
    )
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "cargo"
        verbose_name_plural = "cargos"

    def __str__(self):
        return self.nombre


class Funcionario(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="perfil_sgr",
        verbose_name="usuario",
    )
    nombre = models.CharField("nombre visible", max_length=160)
    cargo = models.ForeignKey(Cargo, on_delete=models.PROTECT, related_name="funcionarios", verbose_name="cargo")
    delegacion = models.ForeignKey(
        Delegacion,
        on_delete=models.PROTECT,
        related_name="funcionarios",
        verbose_name="delegación",
    )
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "funcionario"
        verbose_name_plural = "funcionarios"

    def __str__(self):
        return self.nombre


class Indicador(models.Model):
    nombre = models.CharField("nombre", max_length=160)
    cargo = models.ForeignKey(Cargo, on_delete=models.PROTECT, related_name="indicadores", verbose_name="cargo")
    ponderador = models.DecimalField(
        "ponderador (%)",
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("100.00"))],
    )
    meta_trimestral = models.PositiveIntegerField("meta trimestral", validators=[MinValueValidator(1)])
    unidad_medida = models.CharField("unidad de medida", max_length=80)
    tipo_calculo = models.CharField(
        "tipo de cálculo", max_length=24, choices=TipoCalculo.choices, default=TipoCalculo.CONTEO,
    )
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["cargo__nombre", "nombre"]
        constraints = [
            models.UniqueConstraint(fields=["cargo", "nombre"], name="uniq_indicador_nombre_cargo"),
            models.CheckConstraint(condition=models.Q(ponderador__gte=0, ponderador__lte=100), name="indicador_ponderador_0_100"),
            models.CheckConstraint(condition=models.Q(meta_trimestral__gte=1), name="indicador_meta_positiva"),
        ]
        verbose_name = "indicador / función"
        verbose_name_plural = "indicadores / funciones"

    def __str__(self):
        return f"{self.nombre} ({self.cargo})"

    @classmethod
    def porcentaje_ponderadores(cls, cargo_id):
        total = cls.objects.filter(cargo_id=cargo_id, activo=True).aggregate(total=Sum("ponderador"))["total"]
        return total if total is not None else Decimal("0.00")


class Servicio(models.Model):
    nombre = models.CharField("nombre", max_length=160, unique=True)
    descripcion = models.TextField("descripción", blank=True)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "servicio"
        verbose_name_plural = "servicios"

    def __str__(self):
        return self.nombre


class PerfilUsuario(models.Model):
    """Sector (delegación) al que pertenece una cuenta; sirve para asignar funcionarios por sector."""

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil_sector",
    )
    sector = models.ForeignKey(
        "Delegacion", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="usuarios_asignados", verbose_name="sector",
    )
    debe_cambiar_clave = models.BooleanField("debe cambiar la contraseña", default=False)

    def __str__(self):
        return f"{self.usuario} · {self.sector or 'sin sector'}"


class MetaIndividual(models.Model):
    """Meta de un funcionario para un indicador de su cargo en un período de medición."""

    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.CASCADE,
        related_name="metas_individuales", verbose_name="funcionario",
    )
    indicador = models.ForeignKey(
        Indicador, on_delete=models.PROTECT,
        related_name="metas_individuales", verbose_name="indicador",
    )
    periodo = models.ForeignKey(
        "PeriodoMedicion", on_delete=models.PROTECT,
        related_name="metas_individuales", verbose_name="período",
    )
    meta = models.PositiveIntegerField("meta", validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["-periodo__fecha_inicio", "funcionario__nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["funcionario", "indicador", "periodo"],
                name="uniq_meta_individual_por_periodo",
            ),
            models.CheckConstraint(
                condition=models.Q(meta__gte=1),
                name="meta_individual_meta_positiva",
            ),
        ]
        verbose_name = "meta individual"
        verbose_name_plural = "metas individuales"

    def __str__(self):
        return f"{self.funcionario} · {self.indicador.nombre} · {self.periodo}: {self.meta}"

    def clean(self):
        if self.funcionario_id and self.indicador_id:
            if self.funcionario.cargo_id != self.indicador.cargo_id:
                raise ValidationError(
                    {"indicador": "El indicador debe pertenecer al cargo del funcionario."}
                )
        if self.periodo_id and self.periodo.cerrado:
            raise ValidationError({"periodo": "El período está cerrado: no admite metas nuevas ni cambios."})


class OrganizacionComunitaria(models.Model):
    class Tipo(models.TextChoices):
        FUNCIONAL = "funcional", "Organización comunitaria funcional"
        ADULTO_MAYOR = "adulto_mayor", "Club de adulto mayor"
        DEPORTIVA = "deportiva", "Organización deportiva"
        CULTURAL_JUVENIL = "cultural_juvenil", "Centro cultural, de madres o agrupación juvenil"
        COMITE = "comite", "Comité vecinal, de allegados o de seguridad"
        SIN_CLASIFICAR = "sin_clasificar", "Sin clasificar"

    nombre = models.CharField("nombre", max_length=160)
    tipo = models.CharField("tipo", max_length=24, choices=Tipo.choices)
    descripcion = models.TextField("descripción", blank=True)
    delegacion = models.ForeignKey(
        Delegacion,
        on_delete=models.PROTECT,
        related_name="organizaciones",
        verbose_name="delegación de referencia",
        null=True,
        blank=True,
    )
    domicilio_legal = models.CharField("domicilio legal", max_length=200, blank=True)
    socios_activos = models.PositiveIntegerField("socios activos", null=True, blank=True)
    fecha_constitucion = models.DateField("fecha de constitución", null=True, blank=True)
    numero_registro_pj = models.CharField("Nº de registro de personalidad jurídica", max_length=40, blank=True)
    fecha_inscripcion_registro = models.DateField("fecha de inscripción en el registro", null=True, blank=True)
    numero_registro_directiva = models.PositiveIntegerField("Nº de registro de directiva", null=True, blank=True)
    observaciones_origen = models.TextField("observaciones de la carga de datos", blank=True)
    activo = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "organización comunitaria"
        verbose_name_plural = "organizaciones comunitarias"
        constraints = [
            models.UniqueConstraint(fields=["nombre", "delegacion"], name="uniq_organizacion_delegacion"),
        ]

    def __str__(self):
        return self.nombre


class GestionQuerySet(models.QuerySet):
    def contabilizables(self):
        """Misma regla que la propiedad `contabilizable`, expresada como filtro de base de datos."""
        return (
            self.exclude(tipo=Gestion.Tipo.OTRA)
            .filter(
                accion=Gestion.Accion.REALIZACION,
                indicador__isnull=False,
                indicador__cargo_id=models.F("funcionario__cargo_id"),
                usuario_es_delegado=False,
            )
            .filter(
                models.Q(tarea__isnull=False)
                | (~models.Q(usuario_nombre="") & ~models.Q(usuario_telefono=""))
            )
        )

    def aprobadas(self):
        return self.filter(estado_validacion=Gestion.EstadoValidacion.APROBADA)

    def que_suman(self):
        """Solo una gestión APROBADA y contabilizable suma avance."""
        return self.contabilizables().aprobadas()


PREFIJO_CODIGO_POR_DEFECTO = "GES"
EXTENSIONES_FOTO = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def ruta_foto_gestion(instance, filename):
    """Nombre seguro: nunca se usa el nombre original subido, solo el código de evidencia."""
    import secrets

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    if extension not in EXTENSIONES_EVIDENCIA:
        extension = "jpg"
    fecha = instance.fecha or timezone.localdate()
    return f"gestiones/{fecha:%Y/%m}/{instance.codigo_evidencia}-{secrets.token_hex(4)}.{extension}"


class Gestion(models.Model):
    objects = GestionQuerySet.as_manager()

    class EstadoValidacion(models.TextChoices):
        PENDIENTE = "PENDIENTE", "Pendiente de validación"
        APROBADA = "APROBADA", "Aprobada"
        RECHAZADA = "RECHAZADA", "Rechazada"
        CORRECCION = "CORRECCION", "Requiere corrección"

    ESTADOS_EDITABLES = (EstadoValidacion.PENDIENTE, EstadoValidacion.RECHAZADA, EstadoValidacion.CORRECCION)

    class Tipo(models.TextChoices):
        ACTIVIDAD = "actividad", "Actividad"
        SOLICITUD = "solicitud", "Solicitud"
        OTRA = "otra", "Otra gestión"

    class Accion(models.TextChoices):
        REALIZACION = "realizacion", "Acción realizada"
        COORDINACION = "coordinacion", "Coordinación o preparación"

    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.PROTECT, related_name="gestiones", verbose_name="responsable"
    )
    indicador = models.ForeignKey(
        Indicador,
        on_delete=models.PROTECT,
        related_name="gestiones",
        verbose_name="indicador",
        null=True,
        blank=True,
    )
    organizacion = models.ForeignKey(
        OrganizacionComunitaria,
        on_delete=models.PROTECT,
        related_name="gestiones",
        verbose_name="organización comunitaria",
        null=True,
        blank=True,
    )
    tipo = models.CharField("tipo de gestión", max_length=12, choices=Tipo.choices, default=Tipo.ACTIVIDAD)
    accion = models.CharField("tipo de acción", max_length=16, choices=Accion.choices, default=Accion.REALIZACION)
    fecha = models.DateField("fecha de realización")
    titulo = models.CharField("acción realizada", max_length=180)
    descripcion = models.TextField("detalle", blank=True)
    usuario_nombre = models.CharField("nombre del usuario", max_length=160, blank=True)
    usuario_telefono = models.CharField(
        "teléfono del usuario", max_length=40, blank=True, validators=[validar_telefono_cl]
    )
    usuario_es_delegado = models.BooleanField("el usuario es delegado", default=False)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="gestiones_creadas",
        verbose_name="ingresado por",
    )
    creado_en = models.DateTimeField("fecha de ingreso", auto_now_add=True)

    codigo_evidencia = models.CharField(
        "código de evidencia", max_length=24, unique=True, null=True, blank=True, editable=False,
    )
    foto_evidencia = models.FileField("foto o PDF de evidencia", upload_to=ruta_foto_gestion, blank=True)

    @property
    def evidencia_es_pdf(self):
        return es_pdf(self.foto_evidencia.name)
    estado_validacion = models.CharField(
        "estado de validación", max_length=10, choices=EstadoValidacion.choices,
        default=EstadoValidacion.PENDIENTE, db_index=True,
    )
    validada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="gestiones_validadas", verbose_name="validada por",
    )
    validada_en = models.DateTimeField("validada en", null=True, blank=True)
    observacion_validacion = models.TextField("observación de validación", blank=True)
    ingreso_a_tubo = models.BooleanField("ingresa al tubo de trabajo", default=False)
    compromiso = models.ForeignKey(
        "Compromiso", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="gestiones", verbose_name="compromiso del tubo",
    )
    tarea = models.OneToOneField(
        "Tarea", null=True, blank=True, on_delete=models.PROTECT,
        related_name="gestion", verbose_name="tarea de origen",
    )
    version = models.PositiveIntegerField("versión", default=1)

    class Meta:
        ordering = ["-fecha", "-creado_en"]
        verbose_name = "gestión"
        verbose_name_plural = "gestiones"
        indexes = [
            # Cálculo, cupo diario, ingresos y series: siempre filtran por funcionario y rango de fechas.
            models.Index(fields=["funcionario", "fecha"], name="gestion_func_fecha_idx"),
        ]

    def __str__(self):
        return f"{self.codigo_evidencia or 'sin código'} · {self.titulo} ({self.fecha})"

    def clean(self):
        normalizar_telefonos(self, ("usuario_telefono",))

    @property
    def aprobada(self):
        return self.estado_validacion == self.EstadoValidacion.APROBADA

    @property
    def editable(self):
        return self.estado_validacion in self.ESTADOS_EDITABLES

    @property
    def suma_avance(self):
        return self.aprobada and self.contabilizable

    def _estado_guardado(self):
        if not self.pk:
            return None
        return Gestion.objects.filter(pk=self.pk).values_list("estado_validacion", flat=True).first()

    def _generar_codigo(self):
        prefijo = (self.funcionario.cargo.prefijo if self.funcionario_id else None) or PREFIJO_CODIGO_POR_DEFECTO
        fecha = self.fecha or timezone.localdate()
        codigos = Gestion.objects.filter(codigo_evidencia__startswith=prefijo).values_list(
            "codigo_evidencia", flat=True
        )
        correlativo = max(
            (int(c.rsplit("-", 1)[1]) for c in codigos if c and c.rsplit("-", 1)[-1].isdigit()), default=0
        ) + 1
        return f"{prefijo}{fecha:%m%d}-{correlativo:04d}"

    def save(self, *args, **kwargs):
        if self._estado_guardado() == self.EstadoValidacion.APROBADA:
            raise ValidationError("Una gestión aprobada no se puede modificar.")
        if not self.codigo_evidencia:
            from django.db import IntegrityError, transaction

            for _ in range(5):
                self.codigo_evidencia = self._generar_codigo()
                try:
                    with transaction.atomic():
                        return super().save(*args, **kwargs)
                except IntegrityError:
                    if Gestion.objects.filter(codigo_evidencia=self.codigo_evidencia).exists():
                        self.codigo_evidencia = None
                        continue
                    raise
            raise ValidationError("No se pudo generar un código de evidencia único; intenta nuevamente.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if self._estado_guardado() == self.EstadoValidacion.APROBADA:
            raise ValidationError("Una gestión aprobada no se puede eliminar.")
        return super().delete(*args, **kwargs)

    @property
    def contabilizable(self):
        """Cumple las reglas de Octubre 1-5 (no depende de la validación)."""
        datos_usuario = bool(self.tarea_id) or bool(
            self.usuario_nombre.strip() and self.usuario_telefono.strip()
        )
        return bool(
            self.tipo != self.Tipo.OTRA
            and self.accion == self.Accion.REALIZACION
            and self.indicador_id
            and self.funcionario_id
            and self.indicador.cargo_id == self.funcionario.cargo_id
            and datos_usuario
            and not self.usuario_es_delegado
        )

    @staticmethod
    def periodo_semanal_abierto(fecha, hoy=None):
        hoy = hoy or timezone.localdate()
        inicio_semana_actual = hoy - timedelta(days=hoy.weekday())
        inicio_semana_gestion = fecha - timedelta(days=fecha.weekday())
        if fecha.weekday() > 4 or fecha > hoy:
            return False
        if inicio_semana_gestion == inicio_semana_actual:
            return True
        return hoy.weekday() == 0 and inicio_semana_gestion == inicio_semana_actual - timedelta(days=7)


class Ausencia(models.Model):
    class Tipo(models.TextChoices):
        DIA_LIBRE = "dia_libre", "Día libre"
        VACACIONES = "vacaciones", "Vacaciones"
        ADMINISTRATIVO = "administrativo", "Día administrativo"
        LICENCIA = "licencia", "Licencia"

    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.PROTECT, related_name="ausencias", verbose_name="funcionario"
    )
    tipo = models.CharField("tipo de ausencia", max_length=16, choices=Tipo.choices)
    fecha_desde = models.DateField("desde")
    fecha_hasta = models.DateField("hasta")
    observacion = models.CharField("observación", max_length=240, blank=True)
    ingresado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="ausencias_ingresadas",
        verbose_name="ingresado por",
    )
    creado_en = models.DateTimeField("fecha de ingreso", auto_now_add=True)

    class Meta:
        ordering = ["-fecha_desde"]
        verbose_name = "ausencia"
        verbose_name_plural = "ausencias"

    def __str__(self):
        return f"{self.get_tipo_display()}: {self.funcionario} ({self.fecha_desde}–{self.fecha_hasta})"

    def clean(self):
        from django.core.exceptions import ValidationError

        errors = {}
        if self.fecha_desde and self.fecha_hasta and self.fecha_desde > self.fecha_hasta:
            errors["fecha_hasta"] = "La fecha de término debe ser igual o posterior al inicio."
        if self.fecha_desde and self.fecha_hasta and self.fecha_desde.weekday() > 4:
            errors["fecha_desde"] = "Las ausencias deben comenzar en un día hábil."
        if self.fecha_desde and self.fecha_hasta and self.fecha_hasta.weekday() > 4:
            errors["fecha_hasta"] = "Las ausencias deben terminar en un día hábil."
        if self.funcionario_id and self.fecha_desde and self.fecha_hasta:
            overlapping = Ausencia.objects.filter(
                funcionario_id=self.funcionario_id,
                fecha_desde__lte=self.fecha_hasta,
                fecha_hasta__gte=self.fecha_desde,
            )
            if self.pk:
                overlapping = overlapping.exclude(pk=self.pk)
            if overlapping.exists():
                errors["fecha_desde"] = "Este período se cruza con otra ausencia del funcionario."
        if errors:
            raise ValidationError(errors)


# --- Período de medición y parámetros (RF-005, RF-007, RF-038, RN-013) -------
def _pct(maximo=1000):
    return [MinValueValidator(0), MaxValueValidator(maximo)]


class PeriodoMedicion(models.Model):
    class Estado(models.TextChoices):
        ABIERTO = "ABIERTO", "Abierto"
        CERRADO = "CERRADO", "Cerrado"

    nombre = models.CharField("nombre", max_length=80, unique=True)
    fecha_inicio = models.DateField("fecha de inicio")
    fecha_termino = models.DateField("fecha de término")
    estado = models.CharField("estado", max_length=8, choices=Estado.choices, default=Estado.ABIERTO)

    tope_item_pct = models.PositiveSmallIntegerField("tope por ítem (%)", default=120, validators=_pct())
    tope_total_pct = models.PositiveSmallIntegerField("tope total (%)", default=150, validators=_pct())
    umbral_colectivo_pct = models.PositiveSmallIntegerField(
        "umbral colectivo del tubo (%)", default=80, validators=_pct(100)
    )
    umbral_ambar_pct = models.PositiveSmallIntegerField(
        "umbral ámbar (% del esperado)", default=60, validators=_pct(100)
    )
    valor_felicitacion_pct = models.PositiveSmallIntegerField(
        "valor de cada felicitación (%)", default=10, validators=_pct(100)
    )
    max_felicitaciones = models.PositiveSmallIntegerField("máximo de felicitaciones", default=3)
    max_gestiones_diarias = models.PositiveSmallIntegerField(
        "máximo de gestiones por día", default=7, validators=[MinValueValidator(1)]
    )
    dias_alerta_vencimiento = models.PositiveSmallIntegerField("días de alerta antes del vencimiento", default=3)
    dias_alerta_sin_ingreso = models.PositiveSmallIntegerField("días de alerta sin ingresos", default=5)
    dias_habiles_sin_ingreso = models.PositiveSmallIntegerField(
        "días hábiles sin ingreso para alerta grave al funcionario", default=3, validators=[MinValueValidator(1)],
        help_text="Con 1 día hábil sin registrar (ayer) se avisa; desde este número de días hábiles la alerta es grave.",
    )
    dias_aviso_fin_periodo = models.PositiveSmallIntegerField(
        "días hábiles de aviso antes del cierre", default=10,
        help_text="Desde cuántos días hábiles antes del cierre se avisa al funcionario lo que le falta.",
    )
    dias_minimos_proyeccion = models.PositiveSmallIntegerField(
        "días hábiles mínimos para alertar por proyección", default=5,
        help_text="Antes de estos días transcurridos la proyección al cierre es poco confiable y no genera alerta.",
    )
    dias_max_corto_plazo = models.PositiveSmallIntegerField(
        "días máximos de una tarea de corto plazo", default=15, validators=[MinValueValidator(1)],
        help_text="Una tarea con fecha límite más lejana debe ingresarse al tubo de trabajo (largo plazo).",
    )

    creado_en = models.DateTimeField("creado en", auto_now_add=True)
    cerrado_en = models.DateTimeField("cerrado en", null=True, blank=True)
    cerrado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="periodos_cerrados", verbose_name="cerrado por",
    )

    PARAMETROS = (
        "tope_item_pct", "tope_total_pct", "umbral_colectivo_pct", "umbral_ambar_pct",
        "valor_felicitacion_pct", "max_felicitaciones", "max_gestiones_diarias",
        "dias_alerta_vencimiento", "dias_alerta_sin_ingreso", "dias_habiles_sin_ingreso",
        "dias_aviso_fin_periodo", "dias_minimos_proyeccion", "dias_max_corto_plazo",
    )

    class Meta:
        ordering = ["-fecha_inicio"]
        verbose_name = "período de medición"
        verbose_name_plural = "períodos de medición"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(fecha_termino__gte=models.F("fecha_inicio")),
                name="periodo_termino_posterior_inicio",
            ),
        ]

    def __str__(self):
        return self.nombre

    @property
    def cerrado(self):
        return self.estado == self.Estado.CERRADO

    @property
    def dias_computables(self):
        from gestion.periodos import dias_habiles

        return dias_habiles(self.fecha_inicio, self.fecha_termino)

    def contiene(self, fecha):
        return self.fecha_inicio <= fecha <= self.fecha_termino

    def clean(self):
        if self.fecha_inicio and self.fecha_termino:
            if self.fecha_termino < self.fecha_inicio:
                raise ValidationError(
                    {"fecha_termino": "La fecha de término debe ser igual o posterior a la de inicio."}
                )
            cruce = PeriodoMedicion.objects.filter(
                fecha_inicio__lte=self.fecha_termino, fecha_termino__gte=self.fecha_inicio
            )
            if self.pk:
                cruce = cruce.exclude(pk=self.pk)
            if cruce.exists():
                raise ValidationError(f"Las fechas se cruzan con el período «{cruce.first()}».")


class IndicadorPeriodo(models.Model):
    """Versión congelada de un indicador para un período: los cálculos leen este modelo."""

    periodo = models.ForeignKey(
        PeriodoMedicion, on_delete=models.CASCADE, related_name="indicadores", verbose_name="período"
    )
    indicador = models.ForeignKey(
        Indicador, on_delete=models.PROTECT, related_name="versiones", verbose_name="indicador"
    )
    cargo = models.ForeignKey(
        Cargo, on_delete=models.PROTECT, related_name="indicadores_periodo", verbose_name="cargo"
    )
    nombre = models.CharField("nombre", max_length=160)
    ponderador = models.DecimalField(
        "ponderador (%)", max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00")), MaxValueValidator(Decimal("100.00"))],
    )
    meta = models.PositiveIntegerField("meta del período", validators=[MinValueValidator(1)])
    tipo_calculo = models.CharField(
        "tipo de cálculo", max_length=24, choices=TipoCalculo.choices, default=TipoCalculo.CONTEO
    )

    class Meta:
        ordering = ["cargo__nombre", "nombre"]
        verbose_name = "indicador del período"
        verbose_name_plural = "indicadores del período"
        constraints = [
            models.UniqueConstraint(fields=["periodo", "indicador"], name="uniq_indicador_periodo"),
        ]

    def __str__(self):
        return f"{self.nombre} · {self.periodo}"

    @property
    def unidad_medida(self):
        if self.tipo_calculo == TipoCalculo.PORCENTAJE_TUBO:
            return "% del tubo"
        return self.indicador.unidad_medida

    def save(self, *args, **kwargs):
        if self.periodo_id and PeriodoMedicion.objects.filter(
            pk=self.periodo_id, estado=PeriodoMedicion.Estado.CERRADO
        ).exists():
            raise ValidationError("El período está cerrado: sus indicadores no se pueden modificar.")
        super().save(*args, **kwargs)


class ExcepcionPonderacion(models.Model):
    """Permite que la suma de ponderadores de un cargo en un período sea distinta de 100 % (RN-001)."""

    periodo = models.ForeignKey(PeriodoMedicion, on_delete=models.CASCADE, related_name="excepciones")
    cargo = models.ForeignKey(Cargo, on_delete=models.PROTECT, related_name="excepciones_ponderacion")
    motivo = models.TextField("motivo")
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "excepción de ponderación"
        verbose_name_plural = "excepciones de ponderación"
        constraints = [
            models.UniqueConstraint(fields=["periodo", "cargo"], name="uniq_excepcion_ponderacion"),
        ]

    def clean(self):
        if not (self.motivo or "").strip():
            raise ValidationError({"motivo": "La excepción de ponderación requiere un motivo."})

    def __str__(self):
        return f"{self.cargo} · {self.periodo}"


class ResultadoPeriodo(models.Model):
    """Snapshot del resultado al cerrar un período: no cambia aunque cambien los datos después."""

    periodo = models.ForeignKey(PeriodoMedicion, on_delete=models.CASCADE, related_name="resultados")
    funcionario = models.ForeignKey(Funcionario, on_delete=models.PROTECT, related_name="resultados")
    indicador_periodo = models.ForeignKey(IndicadorPeriodo, on_delete=models.CASCADE, related_name="resultados")
    meta = models.DecimalField("meta ajustada", max_digits=10, decimal_places=2)
    avance = models.DecimalField("avance", max_digits=10, decimal_places=2)
    cumplimiento_pct = models.DecimalField("cumplimiento (%)", max_digits=7, decimal_places=2)
    ponderado = models.DecimalField("cumplimiento ponderado", max_digits=7, decimal_places=2)
    generado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["funcionario__nombre", "indicador_periodo__nombre"]
        verbose_name = "resultado del período"
        verbose_name_plural = "resultados del período"
        constraints = [
            models.UniqueConstraint(
                fields=["periodo", "funcionario", "indicador_periodo"], name="uniq_resultado_periodo"
            ),
        ]


# --- Auditoría (RF-036, RNF-008) ----------------------------------------------
class RegistroAuditoria(models.Model):
    """Registro inmutable: se crea, no se edita ni se borra."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="auditorias", verbose_name="usuario",
    )
    fecha = models.DateTimeField("fecha", auto_now_add=True, db_index=True)
    accion = models.CharField("acción", max_length=40, db_index=True)
    entidad = models.CharField("entidad", max_length=60, db_index=True)
    entidad_id = models.CharField("id", max_length=40, blank=True)
    valor_anterior = models.JSONField("valor anterior", null=True, blank=True)
    valor_nuevo = models.JSONField("valor nuevo", null=True, blank=True)
    detalle = models.TextField("detalle o motivo", blank=True)
    ip = models.GenericIPAddressField("IP", null=True, blank=True)

    class Meta:
        ordering = ["-fecha", "-pk"]
        verbose_name = "registro de auditoría"
        verbose_name_plural = "registros de auditoría"

    def __str__(self):
        return f"{self.fecha:%Y-%m-%d %H:%M} · {self.accion} · {self.entidad} {self.entidad_id}"

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Los registros de auditoría no se pueden modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Los registros de auditoría no se pueden eliminar.")


# --- Agenda colectiva / tubo de trabajo (RF-016 a RF-021) ---------------------
class AreaApoyo(models.Model):
    nombre = models.CharField("nombre", max_length=80, unique=True)
    descripcion = models.CharField("descripción", max_length=200, blank=True)
    activo = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "área de apoyo"
        verbose_name_plural = "áreas de apoyo"

    def __str__(self):
        return self.nombre


class CompromisoQuerySet(models.QuerySet):
    def vigentes(self):
        """Sin los rechazados por el delegado: no se trabajan ni cuentan en el avance (D-091)."""
        return self.exclude(aprobacion=Compromiso.Aprobacion.RECHAZADO)


class Compromiso(models.Model):
    Origen = OrigenSolicitud

    class Aprobacion(models.TextChoices):
        POR_APROBAR = "POR_APROBAR", "Por aprobar"
        APROBADO = "APROBADO", "Aprobado"
        RECHAZADO = "RECHAZADO", "Rechazado"

    class Estado(models.TextChoices):
        INGRESADO = "INGRESADO", "Ingresado"
        PENDIENTE = "PENDIENTE", "Pendiente"
        EN_PROCESO = "EN_PROCESO", "En proceso"
        REALIZADO = "REALIZADO", "Realizado"

    numero = models.PositiveIntegerField("N°", editable=False)
    fecha_solicitud = models.DateField("fecha de solicitud")
    actividad_solicitud_problema = models.TextField("actividad, solicitud o problema")
    origen = models.CharField("origen", max_length=3, choices=Origen.choices, default=Origen.EXTERNO)
    solicitante = models.CharField("solicitante", max_length=160, blank=True)
    telefono_solicitante = models.CharField(
        "teléfono del solicitante", max_length=40, blank=True, validators=[validar_telefono_cl]
    )
    solicitante_correo = models.EmailField("correo del solicitante", blank=True)
    territorio = models.CharField("territorio o sector", max_length=160, blank=True)
    delegacion = models.ForeignKey(
        Delegacion, on_delete=models.PROTECT, related_name="compromisos", verbose_name="delegación"
    )
    responsable = models.ForeignKey(
        Funcionario, on_delete=models.PROTECT, related_name="compromisos", verbose_name="responsable"
    )
    fecha_compromiso = models.DateField("fecha de compromiso")
    area_apoyo = models.ForeignKey(
        AreaApoyo, null=True, blank=True, on_delete=models.PROTECT,
        related_name="compromisos", verbose_name="área de apoyo",
    )
    observaciones_avance = models.TextField("observaciones de avance", blank=True)
    estado = models.CharField("estado", max_length=10, choices=Estado.choices, default=Estado.INGRESADO)
    fecha_realizado = models.DateField("fecha en que se realizó", null=True, blank=True, editable=False)
    organizacion = models.ForeignKey(
        OrganizacionComunitaria, null=True, blank=True, on_delete=models.PROTECT,
        related_name="compromisos", verbose_name="organización comunitaria",
    )
    periodo = models.ForeignKey(
        "PeriodoMedicion", null=True, blank=True, on_delete=models.PROTECT,
        related_name="compromisos", verbose_name="período",
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="compromisos_creados",
        verbose_name="ingresado por",
    )
    creado_en = models.DateTimeField("ingresado en", auto_now_add=True)
    version = models.PositiveIntegerField("versión", default=1)
    # Aprobación del delegado al ingresar (D-091). Los registros anteriores quedan aprobados; los nuevos
    # entran "Por aprobar" desde services.tubo.crear.
    aprobacion = models.CharField(
        "aprobación", max_length=12, choices=Aprobacion.choices, default=Aprobacion.APROBADO, db_index=True,
    )
    aprobacion_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, editable=False,
        related_name="compromisos_revisados", verbose_name="aprobado o rechazado por",
    )
    aprobacion_en = models.DateTimeField("aprobado o rechazado en", null=True, blank=True, editable=False)
    motivo_rechazo = models.TextField("motivo del rechazo", blank=True, editable=False)

    objects = CompromisoQuerySet.as_manager()

    class Meta:
        ordering = ["fecha_compromiso", "numero"]
        verbose_name = "compromiso"
        verbose_name_plural = "compromisos"
        indexes = [models.Index(fields=["periodo", "responsable"], name="compromiso_periodo_resp_idx")]
        constraints = [
            models.UniqueConstraint(fields=["delegacion", "numero"], name="uniq_compromiso_numero_delegacion"),
        ]

    def __str__(self):
        return f"N° {self.numero} · {self.actividad_solicitud_problema[:60]}"

    @property
    def realizado(self):
        return self.estado == self.Estado.REALIZADO

    @property
    def por_aprobar(self):
        return self.aprobacion == self.Aprobacion.POR_APROBAR

    @property
    def rechazado(self):
        return self.aprobacion == self.Aprobacion.RECHAZADO

    CAMPOS_OBLIGATORIOS = ("solicitante", "telefono_solicitante", "territorio")

    def clean(self):
        errores = {}
        # Obligatorios al crear y al editar; los registros antiguos vacíos se siguen mostrando (D-067).
        for campo in self.CAMPOS_OBLIGATORIOS:
            setattr(self, campo, (getattr(self, campo) or "").strip())
            if not getattr(self, campo):
                errores[campo] = "Este campo es obligatorio."
        normalizar_telefonos(self, ("telefono_solicitante",))
        if self.responsable_id and self.delegacion_id and self.responsable.delegacion_id != self.delegacion_id:
            errores["responsable"] = "El responsable debe pertenecer a la delegación del compromiso."
        if self.fecha_solicitud and self.fecha_compromiso and self.fecha_compromiso < self.fecha_solicitud:
            errores["fecha_compromiso"] = "La fecha de compromiso no puede ser anterior a la solicitud."
        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if not self.numero:
            from django.db.models import Max

            ultimo = Compromiso.objects.filter(delegacion_id=self.delegacion_id).aggregate(m=Max("numero"))["m"]
            self.numero = (ultimo or 0) + 1
        super().save(*args, **kwargs)


class CompromisoHistorial(models.Model):
    compromiso = models.ForeignKey(Compromiso, on_delete=models.CASCADE, related_name="historial")
    estado_anterior = models.CharField("estado anterior", max_length=10, blank=True)
    estado_nuevo = models.CharField("estado nuevo", max_length=10)
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="autor")
    fecha = models.DateTimeField("fecha", auto_now_add=True)
    observacion = models.TextField("observación", blank=True)

    class Meta:
        ordering = ["fecha", "pk"]
        verbose_name = "historial de compromiso"
        verbose_name_plural = "historial de compromisos"


def ruta_evidencia_compromiso(instance, filename):
    """Igual que `ruta_evidencia_tarea`: nombre aleatorio, nunca el original (D-086)."""
    import secrets

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "jpg"
    if extension not in EXTENSIONES_EVIDENCIA:
        extension = "jpg"
    return f"evidencias_tubo/{timezone.localdate():%Y/%m}/{secrets.token_hex(12)}.{extension}"


class EvidenciaCompromiso(models.Model):
    """Foto, PDF o TXT de un compromiso del tubo (D-086). No se borra desde la aplicación."""

    compromiso = models.ForeignKey(
        Compromiso, on_delete=models.PROTECT, related_name="evidencias", verbose_name="compromiso",
    )
    # El tipo real lo comprueba validators.validar_evidencia(permitir_txt=True) (D-074).
    archivo = models.FileField("foto, PDF o TXT", upload_to=ruta_evidencia_compromiso)
    descripcion = models.CharField("descripción", max_length=200, blank=True)
    subida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, verbose_name="subida por")
    subida_en = models.DateTimeField("subida en", auto_now_add=True)

    class Meta:
        ordering = ["-subida_en", "-pk"]
        verbose_name = "evidencia de compromiso"
        verbose_name_plural = "evidencias de compromisos"

    def __str__(self):
        return f"Evidencia {self.pk} del compromiso {self.compromiso_id}"

    @property
    def es_pdf(self):
        return es_pdf(self.archivo.name)

    @property
    def es_txt(self):
        return es_txt(self.archivo.name)



# --- Felicitaciones y reclamos (RF-024, RF-025, RN-005, RN-006) ---------------
def ruta_adjunto_ajuste(instance, filename):
    import secrets

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else "bin"
    if extension not in {"pdf", "jpg", "jpeg", "png", "webp"}:
        extension = "bin"
    return f"ajustes/{timezone.localdate():%Y/%m}/{secrets.token_hex(8)}.{extension}"


class AjusteDesempeno(models.Model):
    class Tipo(models.TextChoices):
        FELICITACION = "FELICITACION", "Felicitación"
        RECLAMO = "RECLAMO", "Reclamo"

    class Medio(models.TextChoices):
        CORREO = "CORREO", "Correo al delegado"
        WHATSAPP = "WHATSAPP", "WhatsApp al delegado"
        LIBRO = "LIBRO", "Libro de observaciones"
        CARTA = "CARTA", "Carta o documento escrito"

    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.PROTECT, related_name="ajustes", verbose_name="funcionario"
    )
    periodo = models.ForeignKey(
        "PeriodoMedicion", on_delete=models.PROTECT, related_name="ajustes", verbose_name="período"
    )
    tipo = models.CharField("tipo", max_length=12, choices=Tipo.choices)
    fecha = models.DateField("fecha del respaldo")
    medio = models.CharField("medio de respaldo", max_length=10, choices=Medio.choices)
    descripcion = models.TextField("descripción")
    por_mala_atencion = models.BooleanField(
        "el reclamo es por mala atención del funcionario", default=False,
    )
    adjunto = models.FileField("adjunto (opcional)", upload_to=ruta_adjunto_ajuste, blank=True)
    valor_pct = models.DecimalField("valor aplicado (%)", max_digits=5, decimal_places=2, editable=False)
    ingresado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="ajustes_ingresados",
        verbose_name="ingresado por",
    )
    creado_en = models.DateTimeField("ingresado en", auto_now_add=True)

    class Meta:
        ordering = ["-fecha", "-creado_en"]
        verbose_name = "felicitación o reclamo"
        verbose_name_plural = "felicitaciones y reclamos"

    def __str__(self):
        return f"{self.get_tipo_display()} · {self.funcionario} · {self.fecha}"


# --- Atención social (RF-015, RN-012, HU-03) ----------------------------------
class TipoAtencion(models.Model):
    nombre = models.CharField("nombre", max_length=80, unique=True)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "tipo de atención social"
        verbose_name_plural = "tipos de atención social"

    def __str__(self):
        return self.nombre


class SubAtencion(models.Model):
    tipo = models.ForeignKey(TipoAtencion, on_delete=models.PROTECT, related_name="subatenciones", verbose_name="tipo")
    nombre = models.CharField("nombre", max_length=80)
    activo = models.BooleanField("activo", default=True)

    class Meta:
        ordering = ["tipo__nombre", "nombre"]
        verbose_name = "subatención"
        verbose_name_plural = "subatenciones"
        constraints = [models.UniqueConstraint(fields=["tipo", "nombre"], name="uniq_subatencion_tipo")]

    def __str__(self):
        return f"{self.tipo} · {self.nombre}"


def enmascarar(valor):
    """Muestra solo los 2 primeros y el último carácter: «12.345.678-5» → «12••••••••-5»."""
    valor = (valor or "").strip()
    if len(valor) <= 3:
        return "•" * len(valor)
    return valor[:2] + "•" * (len(valor) - 3) + valor[-1]


class CasoSocial(models.Model):
    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.PROTECT, related_name="casos_sociales", verbose_name="gestor social"
    )
    fecha_ingreso = models.DateField("fecha de ingreso")
    tipo = models.ForeignKey(TipoAtencion, on_delete=models.PROTECT, related_name="casos", verbose_name="tipo de atención")
    subatencion = models.ForeignKey(
        SubAtencion, null=True, blank=True, on_delete=models.PROTECT, related_name="casos", verbose_name="subatención"
    )
    usuario_nombre = models.CharField("nombre del usuario", max_length=160)
    usuario_telefono = models.CharField(
        "teléfono del usuario", max_length=40, blank=True, validators=[validar_telefono_cl]
    )
    identificador_usuario = models.CharField(
        "identificador del usuario (RUT u otro)", max_length=20, blank=True,
        help_text="Opcional. Se muestra enmascarado; solo lo ven el gestor social, el delegado y el administrador.",
    )
    requiere_visita = models.BooleanField("requiere visita", default=False)
    ingreso_a_tubo = models.BooleanField("ingresa al tubo de trabajo", default=False)
    observaciones = models.TextField("observaciones", blank=True)
    creado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="casos_creados")
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-fecha_ingreso", "-pk"]
        verbose_name = "caso social"
        verbose_name_plural = "casos sociales"

    def __str__(self):
        return f"Caso {self.pk} · {self.usuario_nombre}"

    @property
    def identificador_enmascarado(self):
        return enmascarar(self.identificador_usuario)

    def clean(self):
        normalizar_telefonos(self, ("usuario_telefono",))
        if self.subatencion_id and self.tipo_id and self.subatencion.tipo_id != self.tipo_id:
            raise ValidationError({"subatencion": "La subatención no corresponde al tipo de atención elegido."})


class GestionCaso(models.Model):
    MAXIMO_POR_CASO = 3

    class Tipo(models.TextChoices):
        ATENCION = "ATENCION", "Atención social a usuario presencial"
        VISITA = "VISITA", "Visita a terreno"
        INFORME = "INFORME", "Entrega de informe"
        BENEFICIO = "BENEFICIO", "Entrega de beneficio"
        DERIVACION = "DERIVACION", "Derivación"
        OTRA = "OTRA", "Otra gestión social"

    caso = models.ForeignKey(CasoSocial, on_delete=models.CASCADE, related_name="gestiones_caso", verbose_name="caso")
    orden = models.PositiveSmallIntegerField(
        "orden", validators=[MinValueValidator(1), MaxValueValidator(MAXIMO_POR_CASO)], editable=False,
    )
    tipo = models.CharField("tipo de gestión", max_length=10, choices=Tipo.choices)
    unidad = models.CharField("unidad", max_length=120, blank=True)
    fecha_programada_visita = models.DateField("fecha programada de visita", null=True, blank=True)
    fecha_realizada = models.DateField("fecha realizada", null=True, blank=True)
    resultado = models.TextField("resultado", blank=True)
    gestion = models.OneToOneField(
        Gestion, null=True, blank=True, on_delete=models.PROTECT, related_name="gestion_caso",
        verbose_name="gestión contabilizable",
    )
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["caso", "orden"]
        verbose_name = "gestión del caso"
        verbose_name_plural = "gestiones del caso"
        constraints = [
            models.UniqueConstraint(fields=["caso", "orden"], name="uniq_gestion_caso_orden"),
            models.CheckConstraint(condition=models.Q(orden__gte=1, orden__lte=3), name="gestion_caso_orden_1_3"),
        ]

    @property
    def diferencia_dias(self):
        if self.fecha_programada_visita and self.fecha_realizada:
            return (self.fecha_realizada - self.fecha_programada_visita).days
        return None


# --- Alertas revisadas y comentarios (RF-037, RF-038) --------------------------------
class AlertaRevisada(models.Model):
    """Una alerta calculada que el usuario marcó como revisada (por usuario, no global)."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="alertas_revisadas")
    clave = models.CharField("clave de la alerta", max_length=120)
    revisada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "alerta revisada"
        verbose_name_plural = "alertas revisadas"
        constraints = [models.UniqueConstraint(fields=["usuario", "clave"], name="uniq_alerta_revisada")]

    def __str__(self):
        return f"{self.usuario} · {self.clave}"


class Comentario(models.Model):
    """Comentario sobre una gestión o un compromiso. No se edita ni se borra (trazabilidad)."""

    gestion = models.ForeignKey(Gestion, null=True, blank=True, on_delete=models.CASCADE, related_name="comentarios")
    compromiso = models.ForeignKey(
        Compromiso, null=True, blank=True, on_delete=models.CASCADE, related_name="comentarios"
    )
    autor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="comentarios_sgr")
    texto = models.TextField("comentario", max_length=1000)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en", "pk"]
        verbose_name = "comentario"
        verbose_name_plural = "comentarios"
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(gestion__isnull=False, compromiso__isnull=True)
                    | models.Q(gestion__isnull=True, compromiso__isnull=False)
                ),
                name="comentario_un_solo_objeto",
            )
        ]

    def __str__(self):
        return f"Comentario de {self.autor} ({self.creado_en:%d-%m-%Y})"


# --- Mensajes del delegado al funcionario (fase 7) ------------------------------------
class MensajeDelegado(models.Model):
    """Mensaje de un delegado (o coordinación) a un funcionario o a toda su delegación.

    Al enviarlo se crea una `LecturaMensaje` por destinatario: así el remitente ve quién lo leyó y
    los funcionarios que se sumen después a la delegación no reciben mensajes antiguos.
    """

    class Prioridad(models.TextChoices):
        NORMAL = "normal", "Normal"
        ALTA = "alta", "Alta"

    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="mensajes_enviados", verbose_name="autor"
    )
    delegacion = models.ForeignKey(
        Delegacion, on_delete=models.PROTECT, related_name="mensajes", verbose_name="delegación"
    )
    destinatario = models.ForeignKey(
        Funcionario, null=True, blank=True, on_delete=models.PROTECT, related_name="mensajes_directos",
        verbose_name="funcionario destinatario", help_text="Vacío: el mensaje es para toda la delegación.",
    )
    asunto = models.CharField("asunto", max_length=120)
    cuerpo = models.TextField("mensaje", max_length=2000)
    prioridad = models.CharField("prioridad", max_length=8, choices=Prioridad.choices, default=Prioridad.NORMAL)
    plantilla = models.CharField("plantilla usada", max_length=30, blank=True)
    creado_en = models.DateTimeField("enviado en", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name = "mensaje del delegado"
        verbose_name_plural = "mensajes del delegado"

    def __str__(self):
        return f"{self.asunto} ({self.creado_en:%d-%m-%Y})"

    @property
    def para_toda_la_delegacion(self):
        return self.destinatario_id is None


class LecturaMensaje(models.Model):
    """Entrega de un mensaje a un funcionario; `leido_en` vacío = aún no lo abre (acuse de lectura)."""

    mensaje = models.ForeignKey(MensajeDelegado, on_delete=models.CASCADE, related_name="lecturas", verbose_name="mensaje")
    funcionario = models.ForeignKey(
        Funcionario, on_delete=models.CASCADE, related_name="lecturas_mensajes", verbose_name="funcionario"
    )
    leido_en = models.DateTimeField("leído en", null=True, blank=True)

    class Meta:
        ordering = ["funcionario__nombre"]
        verbose_name = "lectura de mensaje"
        verbose_name_plural = "lecturas de mensajes"
        constraints = [
            models.UniqueConstraint(fields=["mensaje", "funcionario"], name="lectura_unica_por_funcionario"),
        ]
        indexes = [models.Index(fields=["funcionario", "leido_en"], name="lectura_pendientes_idx")]

    def __str__(self):
        return f"{self.funcionario} · {'leído' if self.leido_en else 'sin leer'}"

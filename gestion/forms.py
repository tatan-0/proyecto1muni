from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q

from gestion.models import (
    CasoSocial,
    GestionCaso,
    SubAtencion,
    TipoAtencion,
    AjusteDesempeno,
    AreaApoyo,
    Ausencia,
    Cargo,
    Compromiso,
    Delegacion,
    Evidencia,
    Funcionario,
    Gestion,
    Indicador,
    OrganizacionComunitaria,
    Servicio,
    PeriodoMedicion,
    Tarea,
    TipoCalculo,
)
from gestion.services.periodos import exigir_fecha_editable
from gestion.validators import (
    ACCEPT_EVIDENCIA, ACCEPT_EVIDENCIA_CON_TXT, normalizar_telefono, validar_evidencia, validar_telefono_cl,
)


AYUDA_EVIDENCIAS = (
    "JPG, PNG, WebP o PDF hasta 5 MB; TXT hasta 1 MB. Máximo 5 archivos por envío y 10 por registro."
)


class EntradaVariosArchivos(forms.ClearableFileInput):
    allow_multiple_selected = True


class CampoEvidencias(forms.FileField):
    """Varios archivos de evidencia en un envío (D-086): fotos, PDF o TXT, hasta 5.

    Cada archivo pasa por `validar_evidencia(permitir_txt=True)`. Si uno falla, el envío completo se
    rechaza y el error dice cuál fue. Devuelve la lista de archivos ya validados (vacía si no hay).
    """

    def __init__(self, *args, **kwargs):
        from gestion.services.evidencias import MAXIMO_POR_ENVIO

        self.maximo = MAXIMO_POR_ENVIO
        kwargs.setdefault("widget", EntradaVariosArchivos(attrs={
            "accept": ACCEPT_EVIDENCIA_CON_TXT, "class": "input w-full", "data-sgr-adjuntos": str(MAXIMO_POR_ENVIO),
        }))
        kwargs.setdefault("help_text", AYUDA_EVIDENCIAS)
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        archivos = [a for a in data if a] if isinstance(data, (list, tuple)) else ([data] if data else [])
        if not archivos:
            if self.required:
                raise ValidationError(self.error_messages["required"], code="required")
            return []
        if len(archivos) > self.maximo:
            raise ValidationError(f"Puedes adjuntar hasta {self.maximo} archivos por envío.", code="demasiados")
        limpios = []
        for numero, archivo in enumerate(archivos, start=1):
            nombre = str(getattr(archivo, "name", ""))[:80]
            try:
                limpios.append(validar_evidencia(super().clean(archivo, initial), permitir_txt=True))
            except ValidationError as error:
                raise ValidationError(
                    f"El archivo {numero} («{nombre}») no se puede adjuntar: {' '.join(error.messages)}",
                    code="archivo_invalido",
                )
        return limpios


class SGRModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            existing = widget.attrs.get("class", "")
            if isinstance(widget, forms.Select):
                component = "select w-full"
            elif isinstance(widget, forms.CheckboxInput):
                component = "checkbox"
            elif isinstance(widget, forms.Textarea):
                component = "textarea w-full"
            else:
                component = "input w-full"
            widget.attrs["class"] = f"{existing} {component}".strip()
            field.error_messages.setdefault("required", "Este campo es obligatorio.")

    def add_error(self, field, error):
        """El formulario y `Model.clean()` validan lo mismo (D-067): no repite un mensaje ya mostrado."""
        if field is None and isinstance(error, ValidationError) and hasattr(error, "error_dict"):
            pendientes = {}
            for campo, errores in error.error_dict.items():
                ya = set(self._errors.get(campo, [])) if self._errors else set()
                nuevos = [e for e in errores if not set(e.messages) <= ya]
                if nuevos:
                    pendientes[campo] = nuevos
            if not pendientes:
                return
            error = ValidationError(pendientes)
        super().add_error(field, error)


class DelegacionForm(SGRModelForm):
    class Meta:
        model = Delegacion
        fields = ("nombre", "descripcion_territorial", "activo")


class CargoForm(SGRModelForm):
    class Meta:
        model = Cargo
        fields = ("nombre", "area", "prefijo", "valor_reclamo_pct", "funciones", "activo")
        labels = {"funciones": "Funciones principales"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["funciones"].help_text = "Responsabilidades del cargo según el Descriptor de Funciones 2026."
        # Se acepta en minúsculas: se convierte a mayúsculas y el modelo valida el formato final.
        self.fields["prefijo"].validators = []

        self.fields["valor_reclamo_pct"].required = False

    def clean_valor_reclamo_pct(self):
        valor = self.cleaned_data.get("valor_reclamo_pct")
        return 30 if valor is None else valor

    def clean_prefijo(self):
        prefijo = (self.cleaned_data.get("prefijo") or "").strip().upper()
        return prefijo or None


class FuncionarioForm(SGRModelForm):
    class Meta:
        model = Funcionario
        fields = ("usuario", "nombre", "cargo", "delegacion", "activo")
        labels = {"usuario": "Cuenta de acceso", "nombre": "Nombre visible"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        User = get_user_model()
        available_users = User.objects.filter(is_active=True, perfil_sgr__isnull=True)
        if self.instance.pk:
            available_users = User.objects.filter(Q(pk=self.instance.usuario_id) | Q(perfil_sgr__isnull=True, is_active=True))
        self.fields["usuario"].queryset = available_users.order_by("username")
        self.fields["cargo"].queryset = _active_or_current(Cargo.objects.all(), self.instance, "cargo_id")
        self.fields["delegacion"].queryset = _active_or_current(Delegacion.objects.all(), self.instance, "delegacion_id")


class IndicadorForm(SGRModelForm):
    class Meta:
        model = Indicador
        fields = ("nombre", "cargo", "ponderador", "meta_trimestral", "unidad_medida", "tipo_calculo", "activo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["cargo"].queryset = _active_or_current(Cargo.objects.all(), self.instance, "cargo_id")
        self.fields["ponderador"].help_text = "Porcentaje entre 0 y 100. La suma del cargo se revisa en el catálogo."
        self.fields["meta_trimestral"].help_text = "Debe ser un número entero mayor que cero."
        self.fields["tipo_calculo"].required = False
        self.fields["tipo_calculo"].help_text = (
            "Conteo: gestiones aprobadas. % del tubo: compromisos realizados (meta en %). "
            "Directo: 100 % con al menos una gestión aprobada (emergencias)."
        )

    def clean_tipo_calculo(self):
        return self.cleaned_data.get("tipo_calculo") or TipoCalculo.CONTEO


class ServicioForm(SGRModelForm):
    class Meta:
        model = Servicio
        fields = ("nombre", "descripcion", "activo")


class OrganizacionComunitariaForm(SGRModelForm):
    class Meta:
        model = OrganizacionComunitaria
        fields = (
            "nombre",
            "tipo",
            "descripcion",
            "delegacion",
            "domicilio_legal",
            "socios_activos",
            "fecha_constitucion",
            "numero_registro_pj",
            "fecha_inscripcion_registro",
            "numero_registro_directiva",
            "observaciones_origen",
            "activo",
        )
        widgets = {
            "fecha_constitucion": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_inscripcion_registro": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observaciones_origen": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["delegacion"].queryset = Delegacion.objects.filter(activo=True)
        self.fields["delegacion"].required = False


class GestionForm(SGRModelForm):
    class Meta:
        model = Gestion
        fields = (
            "tipo",
            "accion",
            "fecha",
            "indicador",
            "organizacion",
            "titulo",
            "descripcion",
            "usuario_nombre",
            "usuario_telefono",
            "usuario_es_delegado",
            "foto_evidencia",
            "ingreso_a_tubo",
        )
        widgets = {
            "foto_evidencia": forms.ClearableFileInput(attrs={"accept": ACCEPT_EVIDENCIA}),
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descripcion": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "tipo": "Tipo de gestión",
            "accion": "Tipo de acción",
            "fecha": "Fecha de realización",
            "indicador": "Indicador asociado",
            "organizacion": "Organización comunitaria",
            "titulo": "Acción realizada",
            "descripcion": "Detalle de la acción",
            "usuario_nombre": "Nombre del usuario",
            "usuario_telefono": "Teléfono del usuario",
            "usuario_es_delegado": "El usuario es delegado",
            "foto_evidencia": "Foto o PDF de evidencia (opcional)",
            "ingreso_a_tubo": "La solicitud ingresa al tubo de trabajo",
        }

    def __init__(self, *args, funcionario, **kwargs):
        self.funcionario = funcionario
        super().__init__(*args, **kwargs)
        self.fields["indicador"].queryset = Indicador.objects.filter(cargo=funcionario.cargo, activo=True)
        self.fields["indicador"].required = False
        self.fields["organizacion"].queryset = OrganizacionComunitaria.objects.filter(activo=True).filter(
            Q(delegacion__isnull=True) | Q(delegacion=funcionario.delegacion)
        )
        self.fields["organizacion"].required = False
        self.fields["usuario_nombre"].required = False
        self.fields["usuario_telefono"].required = False
        self.fields["tipo"].help_text = "«Otra gestión» se guarda como respaldo, pero no suma a ningún ítem (regla 1)."
        self.fields["accion"].help_text = (
            "Solo suma la acción realizada; la coordinación o preparación se guarda, pero no suma (regla 2)."
        )
        self.fields["fecha"].help_text = (
            "Fecha en que hiciste la gestión. Se pueden registrar hasta el máximo diario por fecha (regla 3) y solo de "
            "la semana actual; la semana anterior cierra el lunes (regla 4)."
        )
        self.fields["usuario_es_delegado"].help_text = "Si atendiste a un delegado, la gestión no suma (regla 5)."
        self.fields["usuario_nombre"].help_text = "Sin nombre y teléfono la gestión se guarda, pero no suma avance (regla 5)."
        self.fields["usuario_telefono"].help_text = "Se requiere un teléfono de contacto para contabilizarla."
        self.fields["titulo"].widget.attrs["placeholder"] = "Ej.: Orientación realizada a vecino/a"
        self.fields["descripcion"].widget.attrs["placeholder"] = "Describe brevemente la acción efectivamente realizada."
        self.fields["usuario_nombre"].widget.attrs.update(
            {"autocomplete": "name", "placeholder": "Nombre y apellido"}
        )
        self.fields["usuario_telefono"].widget.attrs.update(
            {"autocomplete": "tel", "inputmode": "tel", "placeholder": "+56 9 1234 5678"}
        )

    def clean_foto_evidencia(self):
        foto = self.cleaned_data.get("foto_evidencia")
        if foto and hasattr(foto, "content_type"):
            validar_evidencia(foto)
        return foto

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("usuario_es_delegado"):
            cleaned_data["tipo"] = Gestion.Tipo.OTRA
            cleaned_data["indicador"] = None

        fecha = cleaned_data.get("fecha")
        if fecha and not Gestion.periodo_semanal_abierto(fecha):
            self.add_error("fecha", "Solo se puede ingresar la semana actual; la semana anterior cierra el lunes.")
        if fecha:
            try:
                exigir_fecha_editable(fecha)
            except ValidationError as error:
                self.add_error("fecha", error.messages[0])

        indicador = cleaned_data.get("indicador")
        if indicador and indicador.cargo_id != self.funcionario.cargo_id:
            self.add_error("indicador", "El indicador no corresponde al cargo de este funcionario.")

        if fecha:
            from gestion.services.gestiones import cupo_diario

            cupo = cupo_diario(self.funcionario, fecha, excluir_pk=self.instance.pk)
            if not cupo["restantes"]:
                self.add_error("fecha", f"Ya se alcanzó el máximo de {cupo['maximo']} gestiones para este día.")
        return cleaned_data

    def save(self, commit=True):
        gestion = super().save(commit=False)
        gestion.funcionario = self.funcionario
        if commit:
            gestion.save()
            self.save_m2m()
        return gestion


class GestionCorregirForm(GestionForm):
    """Edición por el propio funcionario; `version` detecta ediciones concurrentes (CA-08)."""

    version = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["version"].initial = self.instance.version


class CompromisoForm(SGRModelForm):
    version = forms.IntegerField(widget=forms.HiddenInput, required=False)
    # Solo al crear (D-086); al editar se quita en __init__ y la evidencia se agrega desde el detalle.
    antecedentes = CampoEvidencias(
        label="Antecedentes (opcional)", required=False,
        help_text="Fotos, PDF o TXT que respaldan la solicitud: carta del vecino, foto del problema, correo. "
                  + AYUDA_EVIDENCIAS,
    )

    class Meta:
        model = Compromiso
        fields = (
            "delegacion", "fecha_solicitud", "origen", "actividad_solicitud_problema", "solicitante",
            "telefono_solicitante", "solicitante_correo", "territorio", "organizacion", "responsable",
            "fecha_compromiso", "area_apoyo", "observaciones_avance",
        )
        widgets = {
            "fecha_solicitud": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_compromiso": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "actividad_solicitud_problema": forms.Textarea(attrs={"rows": 3}),
            "observaciones_avance": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, delegacion=None, puede_elegir_delegacion=False, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields.pop("antecedentes")
            delegacion = self.instance.delegacion
            self.fields.pop("delegacion")
            self.fields["version"].initial = self.instance.version
            self.fields["responsable"].help_text = "Para cambiar de responsable usa «Reasignar»."
            self.fields["responsable"].disabled = True
        elif puede_elegir_delegacion:
            self.fields["delegacion"].queryset = Delegacion.objects.filter(activo=True)
        else:
            self.fields.pop("delegacion")
        if delegacion is not None:
            self.fields["responsable"].queryset = Funcionario.objects.filter(
                Q(delegacion=delegacion, activo=True) | Q(pk=self.instance.responsable_id)
            ).select_related("cargo")
            self.fields["organizacion"].queryset = OrganizacionComunitaria.objects.filter(activo=True).filter(
                Q(delegacion__isnull=True) | Q(delegacion=delegacion)
            )
        else:
            self.fields["responsable"].queryset = Funcionario.objects.filter(activo=True).select_related("delegacion")
            self.fields["organizacion"].queryset = OrganizacionComunitaria.objects.filter(activo=True)
        self.fields["organizacion"].required = False
        self.fields["area_apoyo"].queryset = AreaApoyo.objects.filter(activo=True)
        self.fields["area_apoyo"].required = False
        for campo in Compromiso.CAMPOS_OBLIGATORIOS:
            self.fields[campo].required = True
        self.fields["solicitante"].widget.attrs.update({"placeholder": "Nombre del vecino, organización o área"})
        self.fields["telefono_solicitante"].widget.attrs.update(
            {"inputmode": "tel", "autocomplete": "off", "placeholder": "+56 9 1234 5678"}
        )
        self.fields["telefono_solicitante"].help_text = "Se guarda como +56XXXXXXXXX."
        self.fields["solicitante_correo"].label = "Correo del solicitante (opcional)"
        self.fields["territorio"].widget.attrs["placeholder"] = "Sector, calle o lugar"
        self.delegacion = delegacion

    def clean(self):
        data = super().clean()
        delegacion = data.get("delegacion") or self.delegacion
        responsable = data.get("responsable")
        if delegacion and responsable and responsable.delegacion_id != delegacion.pk:
            self.add_error("responsable", "El responsable debe pertenecer a la delegación del compromiso.")
        if delegacion is not None:
            self.instance.delegacion = delegacion
        return data


class AjusteDesempenoForm(SGRModelForm):
    class Meta:
        model = AjusteDesempeno
        fields = ("funcionario", "tipo", "fecha", "medio", "descripcion", "por_mala_atencion", "adjunto")
        widgets = {
            "fecha": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descripcion": forms.Textarea(attrs={"rows": 3}),
            "adjunto": forms.ClearableFileInput(attrs={"accept": "application/pdf,image/jpeg,image/png,image/webp"}),
        }

    def __init__(self, *args, funcionarios, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["funcionario"].queryset = funcionarios
        self.fields["descripcion"].help_text = "Resume el respaldo formal: quién lo envió, cuándo y qué dice."
        self.fields["por_mala_atencion"].help_text = "Obligatorio para reclamos: solo cuentan los escritos por mala atención."

    def clean_adjunto(self):
        adjunto = self.cleaned_data.get("adjunto")
        if adjunto and hasattr(adjunto, "content_type"):
            if adjunto.size > 5 * 1024 * 1024:
                raise forms.ValidationError("El adjunto no puede superar 5 MB.")
            if adjunto.content_type not in ("application/pdf", "image/jpeg", "image/png", "image/webp"):
                raise forms.ValidationError("Adjunta un PDF o una imagen JPG, PNG o WebP.")
        return adjunto


class AreaApoyoForm(SGRModelForm):
    class Meta:
        model = AreaApoyo
        fields = ("nombre", "descripcion", "activo")


class AusenciaForm(SGRModelForm):
    class Meta:
        model = Ausencia
        fields = ("funcionario", "tipo", "fecha_desde", "fecha_hasta", "observacion")
        widgets = {
            "fecha_desde": forms.DateInput(attrs={"type": "date"}),
            "fecha_hasta": forms.DateInput(attrs={"type": "date"}),
            "observacion": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, delegacion, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["funcionario"].queryset = Funcionario.objects.filter(
            delegacion=delegacion,
            activo=True,
        ).select_related("cargo")

    def clean(self):
        cleaned_data = super().clean()
        for campo in ("fecha_desde", "fecha_hasta"):
            fecha = cleaned_data.get(campo)
            if fecha:
                try:
                    exigir_fecha_editable(fecha)
                except ValidationError as error:
                    self.add_error(campo, error.messages[0])
        return cleaned_data


class PeriodoMedicionForm(SGRModelForm):
    class Meta:
        model = PeriodoMedicion
        fields = ("nombre", "fecha_inicio", "fecha_termino") + PeriodoMedicion.PARAMETROS
        widgets = {
            "fecha_inicio": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_termino": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nombre"].widget.attrs["placeholder"] = "Ej.: 2026 · T4 (octubre a diciembre)"
        self.fields["fecha_termino"].help_text = "Debe ser igual o posterior a la fecha de inicio."


def _active_or_current(queryset, instance, field_name):
    active = queryset.filter(activo=True)
    current_id = getattr(instance, field_name, None)
    if instance.pk and current_id:
        return queryset.filter(Q(activo=True) | Q(pk=current_id)).distinct()
    return active
class TareaForm(SGRModelForm):
    """Tarea de corto plazo que el funcionario crea para sí mismo (D-051, D-067, D-070)."""

    antecedentes = CampoEvidencias(label="Archivos de antecedentes", required=False)

    SECCIONES = (
        ("plazo", "Tipo y plazo", "Corto plazo: la haces tú y subes la evidencia.", ("fecha_limite",)),
        ("detalle", "Detalle de la actividad", "", ("titulo", "descripcion", "ubicacion", "prioridad", "indicador")),
        ("solicitante", "Datos del solicitante", "Quién pide la actividad (vecino, organización o área municipal).",
         ("solicitante_nombre", "solicitante_telefono", "solicitante_correo", "solicitante_origen",
          "fecha_solicitud", "solicitante_es_delegado")),
        ("responsables", "Responsables", "", ("delegado", "responsable_nombre", "responsable_telefono",
                                              "responsable_correo")),
        ("antecedentes", "Antecedentes (opcional)",
         "Fotos, PDF o TXT que respaldan la solicitud: carta del vecino, foto del problema, correo. "
         "Hasta 5 archivos.", ("antecedentes",)),
    )

    class Meta:
        model = Tarea
        fields = (
            "fecha_limite", "titulo", "descripcion", "ubicacion", "prioridad", "indicador",
            "solicitante_nombre", "solicitante_telefono", "solicitante_correo", "solicitante_origen",
            "fecha_solicitud", "solicitante_es_delegado", "delegado", "responsable_nombre",
            "responsable_telefono", "responsable_correo",
        )
        labels = {
            "titulo": "Título",
            "descripcion": "Descripción",
            "prioridad": "Prioridad",
            "fecha_limite": "Fecha límite",
            "indicador": "Indicador al que aporta",
            "solicitante_nombre": "Nombre del solicitante",
            "solicitante_origen": "Origen de la solicitud",
            "delegado": "Revisor responsable",
            "responsable_nombre": "Nombre del responsable de cumplir la petición",
            "responsable_correo": "Correo del responsable",
        }
        widgets = {
            "fecha_limite": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_solicitud": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "descripcion": forms.Textarea(attrs={"rows": 4}),
            "ubicacion": forms.TextInput(attrs={
                "list": "lista-calles", "autocomplete": "off",
                "placeholder": "Ej: Av. Francisco de Aguirre 450, entre Los Carrera y Brasil",
            }),
        }

    def __init__(self, *args, funcionario, **kwargs):
        super().__init__(*args, **kwargs)
        from django.utils import timezone

        from .permissions import revisores_de_sector, sector_id_de_usuario

        self.funcionario = funcionario
        if not self.instance.pk:
            # El funcionario que crea es el responsable (D-051): se fija antes de validar el modelo.
            self.instance.creada_por = funcionario
            self.instance.profesional = funcionario
            self.instance.sector_id = sector_id_de_usuario(funcionario)
            self.initial.pop("prioridad", None)
            self.initial.setdefault("fecha_solicitud", timezone.localdate())
        for campo in Tarea.CAMPOS_OBLIGATORIOS:
            self.fields[campo].required = True
        vacio = ("", "Selecciona…")
        self.fields["prioridad"].choices = [vacio, *Tarea.Prioridad.choices]
        self.fields["prioridad"].initial = None
        self.fields["solicitante_origen"].choices = [vacio, *Compromiso.Origen.choices]

        indicadores = self.instance.indicadores_permitidos()
        self.sin_matriz = not indicadores.exists()
        if self.sin_matriz:
            # Cargo sin matriz SGR (D-050): la tarea no aporta a un indicador.
            self.fields.pop("indicador")
        else:
            self.fields["indicador"].queryset = indicadores
            self.fields["indicador"].required = True
            self.fields["indicador"].empty_label = "Selecciona…"
            self.fields["indicador"].help_text = "Solo los ítems activos de tu cargo: al aprobarse, suma ahí."

        self.fields["delegado"].queryset = revisores_de_sector(self.instance.sector_id)
        self.fields["delegado"].empty_label = "Selecciona…"
        self.fields["delegado"].help_text = (
            "Quién revisará la evidencia: el delegado de tu delegación o alguien de coordinación o administración."
        )
        self.fields["ubicacion"].help_text = (
            "Escribe la calle o dirección exacta. Si no está en la lista, escríbela y quedará disponible para "
            "próximas tareas."
        )
        self.fields["solicitante_origen"].help_text = (
            "Interno: lo pide un área o funcionario municipal. Externo: un vecino, vecina u organización."
        )
        self.fields["solicitante_correo"].label = "Correo del solicitante (opcional)"
        self.fields["solicitante_correo"].help_text = "Muchos vecinos no tienen correo: déjalo vacío si no hay."
        self.fields["fecha_solicitud"].help_text = "Cuándo te pidieron la actividad. Hoy o antes."
        self.fields["fecha_limite"].help_text = "Hoy o una fecha posterior."
        for campo in ("solicitante_telefono", "responsable_telefono"):
            self.fields[campo].widget.attrs.update(
                {"inputmode": "tel", "autocomplete": "off", "placeholder": "+56 9 1234 5678"}
            )
            self.fields[campo].help_text = "Celular o fijo chileno; se guarda como +56XXXXXXXXX."
        for campo in ("solicitante_nombre", "responsable_nombre"):
            self.fields[campo].widget.attrs.update({"autocomplete": "off", "placeholder": "Nombre y apellido"})

    def secciones(self):
        """Campos agrupados para la plantilla, en el orden de `SECCIONES`."""
        return [
            {"id": clave, "titulo": titulo, "ayuda": ayuda,
             "campos": [self[nombre] for nombre in campos if nombre in self.fields]}
            for clave, titulo, ayuda, campos in self.SECCIONES
        ]


class EvidenciaCompromisoForm(forms.Form):
    """Evidencia que se agrega a un compromiso del tubo después de crearlo (D-086)."""

    archivos = CampoEvidencias(label="Fotos, PDF o TXT")
    descripcion = forms.CharField(
        label="Descripción (opcional)", max_length=200, required=False,
        widget=forms.TextInput(attrs={"class": "input w-full", "placeholder": "Ej: foto del trabajo terminado"}),
    )


class EvidenciaForm(forms.Form):
    """Evidencia de ejecución de una tarea: hasta 5 archivos por envío (D-086)."""

    imagen = CampoEvidencias(label="Fotos, PDF o TXT de evidencia")
    descripcion = forms.CharField(
        label="Descripción (opcional)", max_length=200, required=False,
        widget=forms.TextInput(attrs={"class": "input w-full"}),
    )


# --- Atención social -----------------------------------------------------------------
class TipoAtencionForm(SGRModelForm):
    class Meta:
        model = TipoAtencion
        fields = ("nombre", "activo")


class SubAtencionForm(SGRModelForm):
    class Meta:
        model = SubAtencion
        fields = ("tipo", "nombre", "activo")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["tipo"].queryset = TipoAtencion.objects.filter(activo=True)


class CasoSocialForm(SGRModelForm):
    class Meta:
        model = CasoSocial
        fields = (
            "funcionario", "fecha_ingreso", "tipo", "subatencion", "usuario_nombre", "usuario_telefono",
            "identificador_usuario", "requiere_visita", "ingreso_a_tubo", "observaciones",
        )
        widgets = {
            "fecha_ingreso": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "observaciones": forms.Textarea(attrs={"rows": 3}),
            "identificador_usuario": forms.TextInput(attrs={"autocomplete": "off"}),
        }

    def __init__(self, *args, funcionarios=None, mostrar_identificador=True, **kwargs):
        super().__init__(*args, **kwargs)
        if funcionarios is not None:
            self.fields["funcionario"].queryset = funcionarios
        self.fields["tipo"].queryset = TipoAtencion.objects.filter(activo=True)
        self.fields["subatencion"].queryset = SubAtencion.objects.filter(activo=True).select_related("tipo")
        self.fields["subatencion"].help_text = "Debe corresponder al tipo de atención elegido."
        if not mostrar_identificador:
            del self.fields["identificador_usuario"]
        if self.instance.pk:
            self.fields["funcionario"].disabled = True

    def clean(self):
        datos = super().clean()
        tipo, sub = datos.get("tipo"), datos.get("subatencion")
        if tipo and sub and sub.tipo_id != tipo.pk:
            self.add_error("subatencion", "La subatención no corresponde al tipo de atención elegido.")
        return datos


class GestionCasoForm(SGRModelForm):
    indicador = forms.ModelChoiceField(
        label="ítem que suma (opcional)", queryset=None, required=False,
        help_text="Si eliges un ítem de tu cargo y la gestión está realizada, se crea una gestión "
        "contabilizable que pasa por validación. Se crea una sola por gestión del caso.",
    )

    class Meta:
        model = GestionCaso
        fields = ("tipo", "unidad", "fecha_programada_visita", "fecha_realizada", "resultado")
        widgets = {
            "fecha_programada_visita": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "fecha_realizada": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "resultado": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, cargo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["indicador"].queryset = Indicador.objects.filter(cargo=cargo, activo=True) if cargo else Indicador.objects.none()
        self.fields["indicador"].widget.attrs["class"] = "select w-full"
        if self.instance.pk and self.instance.gestion_id:
            self.fields["indicador"].initial = self.instance.gestion.indicador_id

    def clean(self):
        datos = super().clean()
        if datos.get("indicador") and not datos.get("fecha_realizada"):
            self.add_error("fecha_realizada", "Para que sume avance, indica la fecha en que se realizó.")
        programada, realizada = datos.get("fecha_programada_visita"), datos.get("fecha_realizada")
        if datos.get("tipo") == GestionCaso.Tipo.VISITA and not (programada or realizada):
            self.add_error("fecha_programada_visita", "Una visita necesita fecha programada o realizada.")
        return datos


class MensajeDelegadoForm(forms.Form):
    """Mensaje del delegado: destino (un funcionario o toda la delegación), prioridad y plantilla opcional."""

    destino = forms.ChoiceField(label="Para")
    prioridad = forms.ChoiceField(label="Prioridad", choices=())
    plantilla = forms.ChoiceField(label="Plantilla (opcional)", required=False, choices=())
    asunto = forms.CharField(label="Asunto", max_length=120, required=False)
    cuerpo = forms.CharField(label="Mensaje", max_length=2000, required=False, widget=forms.Textarea(attrs={"rows": 6}))

    def __init__(self, *args, user, **kwargs):
        from gestion.models import MensajeDelegado
        from gestion.services import mensajeria

        super().__init__(*args, **kwargs)
        self.user = user
        self.funcionarios = {f.pk: f for f in mensajeria.destinatarios_posibles(user)}
        self.delegaciones = {d.pk: d for d in mensajeria.delegaciones_posibles(user)}
        grupos = []
        for d in self.delegaciones.values():
            opciones = [(f"d:{d.pk}", f"Toda la {d.nombre}")]
            opciones += [(f"f:{f.pk}", f.nombre) for f in self.funcionarios.values() if f.delegacion_id == d.pk]
            grupos.append((d.nombre, opciones))
        self.fields["destino"].choices = [("", "Elige destinatario")] + grupos
        self.fields["prioridad"].choices = MensajeDelegado.Prioridad.choices
        self.fields["plantilla"].choices = [("", "Sin plantilla")] + list(mensajeria.ETIQUETAS_PLANTILLAS.items())
        self.fields["plantilla"].help_text = "Rellena el asunto y el mensaje; puedes editarlos antes de enviar."
        self.fields["prioridad"].help_text = "La prioridad alta aparece como alerta urgente para el funcionario."
        for field in self.fields.values():
            w = field.widget
            w.attrs["class"] = ("select w-full" if isinstance(w, forms.Select) else
                                "textarea w-full" if isinstance(w, forms.Textarea) else "input w-full")

    def clean(self):
        from gestion.services import mensajeria

        datos = super().clean()
        plantilla = datos.get("plantilla") or ""
        if plantilla in mensajeria.PLANTILLAS:
            asunto, cuerpo = mensajeria.PLANTILLAS[plantilla]
            datos["asunto"] = datos.get("asunto") or asunto
            datos["cuerpo"] = datos.get("cuerpo") or cuerpo
        if not datos.get("asunto"):
            self.add_error("asunto", "Escribe un asunto o elige una plantilla.")
        if not datos.get("cuerpo"):
            self.add_error("cuerpo", "Escribe el mensaje o elige una plantilla.")
        destino = datos.get("destino") or ""
        tipo, _, pk = destino.partition(":")
        datos["destinatario"] = self.funcionarios.get(int(pk)) if tipo == "f" and pk.isdigit() else None
        datos["delegacion"] = self.delegaciones.get(int(pk)) if tipo == "d" and pk.isdigit() else None
        if destino and datos["destinatario"] is None and datos["delegacion"] is None:
            self.add_error("destino", "Destinatario no válido.")
        return datos


class PasarAlTuboForm(forms.Form):
    """Datos que faltan para convertir una tarea en compromiso del tubo (D-072)."""

    fecha_compromiso = forms.DateField(
        label="Nueva fecha de compromiso", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Cuándo se compromete el tubo a resolverla. Hoy o después.",
    )
    solicitante = forms.CharField(label="Solicitante", max_length=160)
    telefono_solicitante = forms.CharField(
        label="Teléfono del solicitante", max_length=40, validators=[validar_telefono_cl],
        widget=forms.TextInput(attrs={"inputmode": "tel", "placeholder": "+56 9 1234 5678"}),
    )
    territorio = forms.CharField(label="Territorio o sector", max_length=160)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "input w-full"
            field.error_messages["required"] = "Este campo es obligatorio."

    def clean_fecha_compromiso(self):
        from django.utils import timezone

        fecha = self.cleaned_data["fecha_compromiso"]
        if fecha < timezone.localdate():
            raise forms.ValidationError("La fecha de compromiso debe ser hoy o posterior.")
        return fecha

    def clean_telefono_solicitante(self):
        return normalizar_telefono(self.cleaned_data["telefono_solicitante"])

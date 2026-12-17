import secrets

from django.contrib import admin, messages
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (
    AjusteDesempeno,
    AreaApoyo,
    Compromiso,
    CompromisoHistorial,
    Ausencia,
    Cargo,
    Delegacion,
    Evidencia,
    EvidenciaCompromiso,
    ExcepcionPonderacion,
    Funcionario,
    Gestion,
    Indicador,
    IndicadorPeriodo,
    MetaIndividual,
    OrganizacionComunitaria,
    PerfilUsuario,
    PeriodoMedicion,
    RegistroAuditoria,
    ResultadoPeriodo,
    Servicio,
    Tarea,
    AlertaRevisada,
    CasoSocial,
    Comentario,
    GestionCaso,
    SubAtencion,
    TipoAtencion,
)

User = get_user_model()


# --- Usuarios: acción para asignar contraseña temporal -----------------------
admin.site.unregister(User)


@admin.register(User)
class UsuarioAdmin(BaseUserAdmin):
    actions = ["asignar_clave_temporal"]
    list_display = BaseUserAdmin.list_display + ("clave_temporal_pendiente",)

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("perfil_sector")

    @admin.display(boolean=True, description="Clave temporal pendiente")
    def clave_temporal_pendiente(self, obj):
        perfil = getattr(obj, "perfil_sector", None)
        return bool(perfil and perfil.debe_cambiar_clave)

    @admin.action(description="Asignar contraseña temporal (obliga a cambiarla al ingresar)")
    def asignar_clave_temporal(self, request, queryset):
        for user in queryset:
            if user == request.user:
                self.message_user(
                    request,
                    f"{user.username}: no se cambió, es tu propia cuenta.",
                    level=messages.WARNING,
                )
                continue
            clave = secrets.token_urlsafe(9)
            user.set_password(clave)
            user.save(update_fields=["password"])
            PerfilUsuario.objects.update_or_create(
                usuario=user, defaults={"debe_cambiar_clave": True}
            )
            self.message_user(
                request,
                f"{user.username}: contraseña temporal {clave} (se muestra solo ahora).",
                level=messages.SUCCESS,
            )


@admin.register(PerfilUsuario)
class PerfilUsuarioAdmin(admin.ModelAdmin):
    list_display = ("usuario", "sector", "debe_cambiar_clave")
    list_filter = ("debe_cambiar_clave", "sector")
    search_fields = ("usuario__username",)


# --- Tareas y evidencias (una tarea aprobada queda en solo lectura) ----------
@admin.register(Tarea)
class TareaAdmin(admin.ModelAdmin):
    list_display = ("titulo", "profesional", "delegado", "estado", "cumplida", "fecha_limite")
    list_filter = ("estado", "cumplida", "prioridad")

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.estado == Tarea.Estado.APROBADA:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.estado == Tarea.Estado.APROBADA:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Evidencia)
class EvidenciaAdmin(admin.ModelAdmin):
    list_display = ("tarea", "subida_por", "subida_en")

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.tarea.estado == Tarea.Estado.APROBADA:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.tarea.estado == Tarea.Estado.APROBADA:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(EvidenciaCompromiso)
class EvidenciaCompromisoAdmin(admin.ModelAdmin):
    """Solo lectura (D-086): nadie agrega ni modifica aquí; solo un superusuario puede borrar."""

    list_display = ("compromiso", "descripcion", "subida_por", "subida_en")
    readonly_fields = ("compromiso", "archivo", "descripcion", "subida_por", "subida_en")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser


# --- Catálogos ---------------------------------------------------------------
@admin.register(Delegacion)
class DelegacionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")
    list_filter = ("activo",)
    search_fields = ("nombre", "descripcion_territorial")


@admin.register(Cargo)
class CargoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "area", "prefijo", "valor_reclamo_pct", "activo")
    list_filter = ("activo", "area")
    search_fields = ("nombre", "area", "funciones")


@admin.register(Funcionario)
class FuncionarioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "usuario", "cargo", "delegacion", "activo")
    list_filter = ("activo", "cargo", "delegacion")
    search_fields = ("nombre", "usuario__username", "usuario__email")
    list_select_related = ("usuario", "cargo", "delegacion")


@admin.register(Indicador)
class IndicadorAdmin(admin.ModelAdmin):
    list_display = ("nombre", "cargo", "ponderador", "meta_trimestral", "unidad_medida", "activo")
    list_filter = ("activo", "cargo")
    search_fields = ("nombre", "cargo__nombre")
    list_select_related = ("cargo",)


@admin.register(Servicio)
class ServicioAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")
    list_filter = ("activo",)
    search_fields = ("nombre", "descripcion")


@admin.register(MetaIndividual)
class MetaIndividualAdmin(admin.ModelAdmin):
    list_display = ("funcionario", "indicador", "periodo", "meta")
    list_filter = ("periodo",)
    search_fields = ("funcionario__nombre", "indicador__nombre")
    list_select_related = ("funcionario", "indicador", "periodo")


@admin.register(OrganizacionComunitaria)
class OrganizacionComunitariaAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "delegacion", "socios_activos", "numero_registro_pj", "activo")
    list_filter = ("tipo", "delegacion", "activo")
    search_fields = ("nombre", "descripcion", "domicilio_legal", "numero_registro_pj")
    list_select_related = ("delegacion",)


@admin.register(Gestion)
class GestionAdmin(admin.ModelAdmin):
    list_display = ("codigo_evidencia", "titulo", "fecha", "funcionario", "indicador", "estado_validacion")
    list_filter = ("estado_validacion", "tipo", "accion", "fecha", "funcionario__delegacion")
    search_fields = ("codigo_evidencia", "titulo", "usuario_nombre", "usuario_telefono", "funcionario__nombre")
    list_select_related = ("funcionario", "indicador", "organizacion", "creado_por")
    readonly_fields = (
        "codigo_evidencia", "creado_por", "creado_en", "estado_validacion", "validada_por",
        "validada_en", "observacion_validacion", "tarea", "version",
    )

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.aprobada:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.aprobada:
            return False
        return super().has_delete_permission(request, obj)


@admin.register(Ausencia)
class AusenciaAdmin(admin.ModelAdmin):
    list_display = ("funcionario", "tipo", "fecha_desde", "fecha_hasta", "ingresado_por")
    list_filter = ("tipo", "fecha_desde", "funcionario__delegacion")
    list_select_related = ("funcionario", "ingresado_por")
    readonly_fields = ("ingresado_por", "creado_en")


# --- Períodos de medición -------------------------------------------------------
class IndicadorPeriodoInline(admin.TabularInline):
    model = IndicadorPeriodo
    extra = 0
    fields = ("nombre", "cargo", "ponderador", "meta", "tipo_calculo")
    readonly_fields = ("nombre", "cargo")


@admin.register(PeriodoMedicion)
class PeriodoMedicionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "fecha_inicio", "fecha_termino", "estado")
    list_filter = ("estado",)
    readonly_fields = ("estado", "cerrado_en", "cerrado_por", "creado_en")
    inlines = [IndicadorPeriodoInline]

    def has_change_permission(self, request, obj=None):
        if obj is not None and obj.cerrado:
            return False
        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExcepcionPonderacion)
class ExcepcionPonderacionAdmin(admin.ModelAdmin):
    list_display = ("periodo", "cargo", "motivo", "creado_por", "creado_en")
    readonly_fields = ("creado_por", "creado_en")


@admin.register(ResultadoPeriodo)
class ResultadoPeriodoAdmin(admin.ModelAdmin):
    list_display = ("periodo", "funcionario", "indicador_periodo", "meta", "avance", "cumplimiento_pct", "ponderado")
    list_filter = ("periodo",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    """Solo lectura: nadie, ni siquiera un superusuario, cambia o borra la auditoría."""

    list_display = ("fecha", "usuario", "accion", "entidad", "entidad_id", "ip")
    list_filter = ("accion", "entidad")
    search_fields = ("entidad", "entidad_id", "detalle", "usuario__username")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# --- Tubo de trabajo ------------------------------------------------------------------
@admin.register(AreaApoyo)
class AreaApoyoAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")


class CompromisoHistorialInline(admin.TabularInline):
    model = CompromisoHistorial
    extra = 0
    can_delete = False
    readonly_fields = ("estado_anterior", "estado_nuevo", "autor", "fecha", "observacion")

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Compromiso)
class CompromisoAdmin(admin.ModelAdmin):
    list_display = ("numero", "delegacion", "responsable", "fecha_compromiso", "estado")
    list_filter = ("estado", "delegacion", "origen")
    search_fields = ("actividad_solicitud_problema", "solicitante", "territorio")
    readonly_fields = ("numero", "estado", "fecha_realizado", "creado_por", "creado_en", "version")
    inlines = [CompromisoHistorialInline]


@admin.register(AjusteDesempeno)
class AjusteDesempenoAdmin(admin.ModelAdmin):
    list_display = ("funcionario", "periodo", "tipo", "fecha", "medio", "valor_pct", "ingresado_por")
    list_filter = ("tipo", "periodo")
    readonly_fields = ("valor_pct", "ingresado_por", "creado_en")


@admin.register(TipoAtencion)
class TipoAtencionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "activo")
    list_filter = ("activo",)


@admin.register(SubAtencion)
class SubAtencionAdmin(admin.ModelAdmin):
    list_display = ("nombre", "tipo", "activo")
    list_filter = ("tipo", "activo")


class GestionCasoInline(admin.TabularInline):
    model = GestionCaso
    extra = 0
    readonly_fields = ("orden", "gestion")
    can_delete = False


@admin.register(CasoSocial)
class CasoSocialAdmin(admin.ModelAdmin):
    list_display = ("pk", "fecha_ingreso", "funcionario", "tipo", "usuario_nombre", "requiere_visita")
    list_filter = ("tipo", "requiere_visita", "funcionario__delegacion")
    search_fields = ("usuario_nombre",)
    inlines = [GestionCasoInline]


@admin.register(Comentario)
class ComentarioAdmin(admin.ModelAdmin):
    list_display = ("creado_en", "autor", "gestion", "compromiso")
    readonly_fields = ("gestion", "compromiso", "autor", "texto", "creado_en")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AlertaRevisada)
class AlertaRevisadaAdmin(admin.ModelAdmin):
    list_display = ("usuario", "clave", "revisada_en")

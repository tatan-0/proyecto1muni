"""Serializers de la API del SGR.

Estrategia de protección de datos sensibles: **serializers diferenciados por rol**.

- ``*AdminSerializer``: todos los campos (perfil Administrador).
- ``*UsuarioSerializer``: solo campos públicos/operacionales (Delegado y Funcionario).
  Los datos personales (teléfono y nombre del vecino atendido, correo/usuario del
  funcionario, domicilio y registros de la organización) nunca se devuelven.
"""

import re

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from gestion.models import Cargo, Delegacion, Funcionario, Gestion, Indicador, OrganizacionComunitaria, Servicio
from gestion.permissions import usuario_es_admin

User = get_user_model()

TELEFONO_RE = re.compile(r"^\+?[\d\s\-()]{7,25}$")


# ---------------------------------------------------------------- Errores (solo documentación)
class ErrorSerializer(serializers.Serializer):
    status = serializers.IntegerField(help_text="Código HTTP de la respuesta.")
    error = serializers.CharField(help_text="Código corto del error (validacion, prohibido, no_encontrado...).")
    mensaje = serializers.CharField(help_text="Mensaje descriptivo para el consumidor de la API.")
    detalle = serializers.JSONField(required=False, help_text="Detalle por campo cuando aplica.")


# ---------------------------------------------------------------- Catálogos simples
class DelegacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Delegacion
        fields = ("id", "nombre", "descripcion_territorial", "activo")


class CargoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Cargo
        fields = ("id", "nombre", "area", "funciones", "activo")


class ServicioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Servicio
        fields = ("id", "nombre", "descripcion", "activo")


class IndicadorSerializer(serializers.ModelSerializer):
    cargo_nombre = serializers.CharField(source="cargo.nombre", read_only=True)

    class Meta:
        model = Indicador
        fields = ("id", "nombre", "cargo", "cargo_nombre", "ponderador", "meta_trimestral", "unidad_medida", "activo")
        validators = []  # la unicidad (cargo, nombre) se valida explícitamente más abajo

    def validate_cargo(self, cargo):
        cambia = self.instance is None or self.instance.cargo_id != cargo.pk
        if cambia and not cargo.activo:
            raise serializers.ValidationError("El cargo seleccionado está desactivado.")
        return cargo

    def validate(self, attrs):
        cargo = attrs.get("cargo") or (self.instance.cargo if self.instance else None)
        nombre = attrs.get("nombre", getattr(self.instance, "nombre", None))
        if cargo is not None and nombre:
            repetidos = Indicador.objects.filter(cargo=cargo, nombre=nombre)
            if self.instance:
                repetidos = repetidos.exclude(pk=self.instance.pk)
            if repetidos.exists():
                raise serializers.ValidationError({"nombre": "Ya existe un indicador con este nombre para el cargo."})
        return attrs


# ---------------------------------------------------------------- Funcionarios (Mantenedor 1)
class FuncionarioAdminSerializer(serializers.ModelSerializer):
    """Vista completa: incluye la cuenta de acceso (usuario y correo)."""

    usuario_username = serializers.CharField(source="usuario.username", read_only=True)
    usuario_email = serializers.EmailField(source="usuario.email", read_only=True)
    cargo_nombre = serializers.CharField(source="cargo.nombre", read_only=True)
    delegacion_nombre = serializers.CharField(source="delegacion.nombre", read_only=True)

    class Meta:
        model = Funcionario
        fields = (
            "id",
            "usuario",
            "usuario_username",
            "usuario_email",
            "nombre",
            "cargo",
            "cargo_nombre",
            "delegacion",
            "delegacion_nombre",
            "activo",
        )

    def validate_usuario(self, usuario):
        if not usuario.is_active:
            raise serializers.ValidationError("La cuenta de usuario está inactiva.")
        return usuario

    def validate_cargo(self, cargo):
        if (self.instance is None or self.instance.cargo_id != cargo.pk) and not cargo.activo:
            raise serializers.ValidationError("El cargo seleccionado está desactivado.")
        return cargo

    def validate_delegacion(self, delegacion):
        if (self.instance is None or self.instance.delegacion_id != delegacion.pk) and not delegacion.activo:
            raise serializers.ValidationError("La delegación seleccionada está desactivada.")
        return delegacion


class FuncionarioUsuarioSerializer(serializers.ModelSerializer):
    """Vista pública: sin cuenta de acceso, usuario ni correo."""

    cargo_nombre = serializers.CharField(source="cargo.nombre", read_only=True)
    delegacion_nombre = serializers.CharField(source="delegacion.nombre", read_only=True)

    class Meta:
        model = Funcionario
        fields = ("id", "nombre", "cargo", "cargo_nombre", "delegacion", "delegacion_nombre", "activo")
        read_only_fields = fields


# ---------------------------------------------------------------- Organizaciones (Mantenedor 2)
class OrganizacionAdminSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)

    class Meta:
        model = OrganizacionComunitaria
        fields = (
            "id",
            "nombre",
            "tipo",
            "tipo_display",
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
        validators = []  # la unicidad (nombre, delegación) se valida explícitamente más abajo
        extra_kwargs = {"delegacion": {"required": False, "allow_null": True}}

    def validate_delegacion(self, delegacion):
        cambia = self.instance is None or self.instance.delegacion_id != getattr(delegacion, "pk", None)
        if delegacion is not None and cambia and not delegacion.activo:
            raise serializers.ValidationError("La delegación seleccionada está desactivada.")
        return delegacion

    def validate_fecha_constitucion(self, valor):
        if valor and valor > timezone.localdate():
            raise serializers.ValidationError("La fecha de constitución no puede ser futura.")
        return valor

    def validate_fecha_inscripcion_registro(self, valor):
        if valor and valor > timezone.localdate():
            raise serializers.ValidationError("La fecha de inscripción no puede ser futura.")
        return valor

    def validate(self, attrs):
        nombre = attrs.get("nombre", getattr(self.instance, "nombre", None))
        if "delegacion" in attrs:
            delegacion = attrs["delegacion"]
        else:
            delegacion = getattr(self.instance, "delegacion", None)
        if nombre:
            repetidas = OrganizacionComunitaria.objects.filter(nombre=nombre, delegacion=delegacion)
            if self.instance:
                repetidas = repetidas.exclude(pk=self.instance.pk)
            if repetidas.exists():
                raise serializers.ValidationError(
                    {"nombre": "Ya existe una organización con este nombre en la misma delegación."}
                )
        return attrs


class OrganizacionUsuarioSerializer(serializers.ModelSerializer):
    """Vista pública: sin domicilio legal, registros de personalidad jurídica ni observaciones de carga."""

    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)

    class Meta:
        model = OrganizacionComunitaria
        fields = (
            "id",
            "nombre",
            "tipo",
            "tipo_display",
            "descripcion",
            "delegacion",
            "socios_activos",
            "fecha_constitucion",
            "activo",
        )
        read_only_fields = fields


# ---------------------------------------------------------------- Transacción: Gestión
class GestionBaseSerializer(serializers.ModelSerializer):
    """Validaciones de negocio compartidas (las mismas del formulario web ``GestionForm``)."""

    contabilizable = serializers.BooleanField(
        read_only=True,
        help_text="Indica si la gestión suma avance al indicador (requiere datos completos del usuario atendido).",
    )
    funcionario_nombre = serializers.CharField(source="funcionario.nombre", read_only=True)

    def validate_usuario_telefono(self, valor):
        valor = (valor or "").strip()
        if valor and not TELEFONO_RE.match(valor):
            raise serializers.ValidationError("Formato de teléfono inválido. Ej.: +56 9 1234 5678.")
        return valor

    def validate_usuario_nombre(self, valor):
        return (valor or "").strip()

    def _valor(self, attrs, campo, defecto=None):
        if campo in attrs:
            return attrs[campo]
        if self.instance is not None:
            return getattr(self.instance, campo)
        return defecto

    def _funcionario(self, attrs, es_admin):
        if es_admin:
            return self._valor(attrs, "funcionario")
        if self.instance is not None:
            return self.instance.funcionario
        return self.context["request"].user.perfil_sgr

    def validate(self, attrs):
        request = self.context["request"]
        es_admin = usuario_es_admin(request.user)
        funcionario = self._funcionario(attrs, es_admin)
        errores = {}

        if funcionario is None:
            raise serializers.ValidationError({"funcionario": "Este campo es obligatorio."})
        if "funcionario" in attrs and not funcionario.activo:
            errores["funcionario"] = "El funcionario seleccionado está inactivo."

        if self._valor(attrs, "usuario_es_delegado", False):
            attrs["tipo"] = Gestion.Tipo.OTRA
            attrs["indicador"] = None

        fecha = self._valor(attrs, "fecha")
        indicador = self._valor(attrs, "indicador")
        organizacion = self._valor(attrs, "organizacion")

        if fecha and not es_admin and ("fecha" in attrs or self.instance is None):
            if not Gestion.periodo_semanal_abierto(fecha):
                errores["fecha"] = "Solo se puede ingresar la semana actual; la semana anterior cierra el lunes."

        if indicador is not None:
            if indicador.cargo_id != funcionario.cargo_id:
                errores["indicador"] = "El indicador no corresponde al cargo de este funcionario."
            elif "indicador" in attrs and not indicador.activo:
                errores["indicador"] = "El indicador seleccionado está desactivado."

        if organizacion is not None and "organizacion" in attrs:
            if not organizacion.activo:
                errores["organizacion"] = "La organización seleccionada está desactivada."
            elif organizacion.delegacion_id and organizacion.delegacion_id != funcionario.delegacion_id:
                errores["organizacion"] = "La organización pertenece a otra delegación."

        if fecha and "fecha" not in errores:
            existentes = Gestion.objects.filter(funcionario=funcionario, fecha=fecha)
            if self.instance is not None:
                existentes = existentes.exclude(pk=self.instance.pk)
            if existentes.count() >= 7:
                errores["fecha"] = "Ya se alcanzó el máximo de siete gestiones para este día."

        if errores:
            raise serializers.ValidationError(errores)
        return attrs


_GESTION_COMUN = (
    "id",
    "funcionario",
    "funcionario_nombre",
    "indicador",
    "organizacion",
    "tipo",
    "accion",
    "fecha",
    "titulo",
    "descripcion",
    "usuario_nombre",
    "usuario_telefono",
    "usuario_es_delegado",
    "contabilizable",
    "creado_en",
)


class GestionAdminSerializer(GestionBaseSerializer):
    """Perfil Administrador: todos los campos, incluidos teléfono y nombre del usuario atendido."""

    creado_por_username = serializers.CharField(source="creado_por.username", read_only=True)

    class Meta:
        model = Gestion
        fields = _GESTION_COMUN + ("creado_por", "creado_por_username")
        read_only_fields = ("creado_por", "creado_en")


class GestionUsuarioSerializer(GestionBaseSerializer):
    """Delegado/Funcionario.

    ``usuario_nombre`` y ``usuario_telefono`` son *solo escritura*: se aceptan para
    registrar la gestión, pero nunca se devuelven en ninguna respuesta.
    El responsable siempre es el funcionario autenticado.
    """

    class Meta:
        model = Gestion
        fields = tuple(campo for campo in _GESTION_COMUN)
        read_only_fields = ("funcionario", "creado_en")
        extra_kwargs = {
            "usuario_nombre": {"write_only": True},
            "usuario_telefono": {"write_only": True},
        }


# ---------------------------------------------------------------- Perfil de la sesión
class PerfilSerializer(serializers.Serializer):
    username = serializers.CharField()
    rol = serializers.CharField(help_text="ADMINISTRADOR, DELEGADO o FUNCIONARIO.")
    funcionario = FuncionarioUsuarioSerializer(allow_null=True)

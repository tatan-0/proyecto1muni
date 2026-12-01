"""Vistas de la API RESTful del SGR (Django REST Framework)."""

from django.db import transaction
from django.db.models import Q
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiExample, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import (
    TokenBlacklistView,
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from api import docs
from api.permissions import AdminWriteOrReadOnly, GestionPermission, IsSGRUser
from api.serializers import (
    CargoSerializer,
    DelegacionSerializer,
    ErrorSerializer,
    FuncionarioAdminSerializer,
    FuncionarioUsuarioSerializer,
    GestionAdminSerializer,
    GestionUsuarioSerializer,
    IndicadorSerializer,
    OrganizacionAdminSerializer,
    OrganizacionUsuarioSerializer,
    PerfilSerializer,
    ServicioSerializer,
)
from gestion.models import Cargo, Delegacion, Funcionario, Gestion, Indicador, OrganizacionComunitaria, Servicio
from gestion.permissions import funcionarios_visibles, usuario_es_admin, usuario_tiene_acceso_sgr


def rol_de(user):
    if usuario_es_admin(user):
        return "ADMINISTRADOR"
    if user.groups.filter(name="DELEGADO").exists():
        return "DELEGADO"
    return "FUNCIONARIO"


# =============================================================== JWT
class SGRTokenObtainPairSerializer(TokenObtainPairSerializer):
    """Agrega el rol al token (nunca correo, teléfono ni otros datos sensibles)."""

    @classmethod
    def get_token(cls, user):
        # Se valida antes de emitir el token para no dejar tokens huérfanos de cuentas sin rol.
        if not usuario_tiene_acceso_sgr(user):
            raise PermissionDenied("La cuenta no tiene un rol autorizado en el SGR.")
        token = super().get_token(user)
        token["rol"] = rol_de(user)
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        data["rol"] = rol_de(self.user)
        return data


class TokenParSerializer(serializers.Serializer):
    access = serializers.CharField(help_text="Access token JWT (vida corta). Se envía como `Authorization: Bearer <access>`.")
    refresh = serializers.CharField(help_text="Refresh token JWT (vida larga). Solo sirve para renovar el access token.")
    rol = serializers.CharField(help_text="Rol del usuario en el SGR.")


class TokenRenovadoSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField(help_text="Nuevo refresh token (rotación activa); el anterior queda invalidado.")


class TokenVerifyResponseSerializer(serializers.Serializer):
    pass


class TokenBlacklistResponseSerializer(serializers.Serializer):
    pass


@extend_schema_view(
    post=extend_schema(
        tags=["Autenticación JWT"],
        summary="Obtener access y refresh token",
        description="Entrega las credenciales (usuario y contraseña) y recibe un par de tokens JWT. Limitado a 10 intentos por minuto.",
        request=SGRTokenObtainPairSerializer,
        responses={200: TokenParSerializer, 400: ErrorSerializer, 401: ErrorSerializer, 429: ErrorSerializer},
        auth=[],
        examples=[
            OpenApiExample("Solicitud", value={"username": "admin_sgr", "password": "********"}, request_only=True),
            OpenApiExample(
                "Respuesta",
                value={"access": "eyJhbGciOi...", "refresh": "eyJhbGciOi...", "rol": "ADMINISTRADOR"},
                response_only=True,
            ),
            docs.ejemplo_error(
                401, "no_autenticado", "Credenciales ausentes, inválidas o token expirado. Inicia sesión en /api/token/."
            ),
        ],
    )
)
class SGRTokenObtainPairView(TokenObtainPairView):
    serializer_class = SGRTokenObtainPairSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"


@extend_schema_view(
    post=extend_schema(
        tags=["Autenticación JWT"],
        summary="Renovar el access token con el refresh token",
        description="Con rotación activa devuelve un access y un refresh nuevos; el refresh anterior queda en lista negra.",
        responses={200: TokenRenovadoSerializer, 401: ErrorSerializer, 429: ErrorSerializer},
        auth=[],
        examples=[OpenApiExample("Solicitud", value={"refresh": "eyJhbGciOi..."}, request_only=True)],
    )
)
class SGRTokenRefreshView(TokenRefreshView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"


@extend_schema_view(
    post=extend_schema(
        tags=["Autenticación JWT"],
        summary="Verificar un token",
        responses={200: TokenVerifyResponseSerializer, 401: ErrorSerializer},
        auth=[],
    )
)
class SGRTokenVerifyView(TokenVerifyView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"


@extend_schema_view(
    post=extend_schema(
        tags=["Autenticación JWT"],
        summary="Cerrar sesión (invalidar refresh token)",
        description="Agrega el refresh token a la lista negra: ya no podrá usarse para obtener nuevos access tokens.",
        responses={200: TokenBlacklistResponseSerializer, 401: ErrorSerializer},
        auth=[],
    )
)
class SGRTokenBlacklistView(TokenBlacklistView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "token"


class MeView(APIView):
    """Datos de la sesión autenticada."""

    permission_classes = [IsSGRUser]

    @extend_schema(
        tags=["Autenticación JWT"],
        summary="Perfil del usuario autenticado",
        description="Endpoint protegido de ejemplo: devuelve el usuario, su rol y su perfil público de funcionario.",
        responses={200: PerfilSerializer, 401: ErrorSerializer, 403: ErrorSerializer},
    )
    def get(self, request):
        try:
            funcionario = request.user.perfil_sgr
        except Funcionario.DoesNotExist:
            funcionario = None
        datos = {"username": request.user.get_username(), "rol": rol_de(request.user), "funcionario": funcionario}
        return Response(PerfilSerializer(datos).data)


# =============================================================== Base de ViewSets
class RolSerializerMixin:
    """Selecciona el serializer según el rol: Administrador (completo) o Usuario (público)."""

    serializer_admin = None
    serializer_usuario = None

    def get_serializer_class(self):
        if getattr(self, "swagger_fake_view", False) or usuario_es_admin(self.request.user):
            return self.serializer_admin
        return self.serializer_usuario


def _entero(parametro, valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        raise ValidationError({parametro: "Debe ser un número entero."})


class FiltrosMixin:
    """Búsqueda (?q=) y filtros exactos validados, sin dependencias externas."""

    search_fields = ()
    filtros_enteros = {}  # parámetro -> lookup
    filtros_texto = {}

    def aplicar_filtros(self, queryset):
        params = self.request.query_params
        termino = params.get("q", "").strip()
        if termino and self.search_fields:
            condicion = Q()
            for campo in self.search_fields:
                condicion |= Q(**{f"{campo}__icontains": termino})
            queryset = queryset.filter(condicion)
        for parametro, lookup in self.filtros_enteros.items():
            if params.get(parametro) not in (None, ""):
                queryset = queryset.filter(**{lookup: _entero(parametro, params.get(parametro))})
        for parametro, lookup in self.filtros_texto.items():
            if params.get(parametro):
                queryset = queryset.filter(**{lookup: params.get(parametro)})
        return queryset


class CatalogoViewSet(RolSerializerMixin, FiltrosMixin, ModelViewSet):
    """Mantenedor: CRUD completo para el Administrador, solo lectura de registros activos para los demás.

    DELETE realiza una baja lógica (igual que la aplicación web), conservando el historial.
    """

    permission_classes = [AdminWriteOrReadOnly]
    modelo = None

    def base_queryset(self):
        return self.modelo.objects.all()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.modelo.objects.none()
        queryset = self.base_queryset()
        if usuario_es_admin(self.request.user):
            activo = self.request.query_params.get("activo", "").strip().lower()
            if activo in {"true", "1"}:
                queryset = queryset.filter(activo=True)
            elif activo in {"false", "0"}:
                queryset = queryset.filter(activo=False)
        else:
            queryset = queryset.filter(activo=True)
        return self.aplicar_filtros(queryset)

    def perform_destroy(self, instance):
        if instance.activo:
            instance.activo = False
            instance.save(update_fields=["activo"])


# =============================================================== Catálogos
@docs.crud_schema(
    "Delegaciones",
    DelegacionSerializer,
    "delegaciones",
    {"nombre": "Delegación Norte", "descripcion_territorial": "Sector norte de la comuna.", "activo": True},
    {"id": 7, "nombre": "Delegación Norte", "descripcion_territorial": "Sector norte de la comuna.", "activo": True},
    [docs.PARAM_BUSQUEDA, docs.PARAM_ACTIVO],
)
class DelegacionViewSet(CatalogoViewSet):
    modelo = Delegacion
    serializer_admin = serializer_usuario = DelegacionSerializer
    search_fields = ("nombre", "descripcion_territorial")


@docs.crud_schema(
    "Cargos",
    CargoSerializer,
    "cargos",
    {"nombre": "Coordinación territorial", "area": "Territorial", "funciones": "Coordina actividades vecinales.", "activo": True},
    {"id": 3, "nombre": "Coordinación territorial", "area": "Territorial", "funciones": "Coordina actividades vecinales.", "activo": True},
    [docs.PARAM_BUSQUEDA, docs.PARAM_ACTIVO],
)
class CargoViewSet(CatalogoViewSet):
    modelo = Cargo
    serializer_admin = serializer_usuario = CargoSerializer
    search_fields = ("nombre", "area")


@docs.crud_schema(
    "Servicios",
    ServicioSerializer,
    "servicios",
    {"nombre": "Orientación municipal", "descripcion": "Atención de consultas.", "activo": True},
    {"id": 2, "nombre": "Orientación municipal", "descripcion": "Atención de consultas.", "activo": True},
    [docs.PARAM_BUSQUEDA, docs.PARAM_ACTIVO],
)
class ServicioViewSet(CatalogoViewSet):
    modelo = Servicio
    serializer_admin = serializer_usuario = ServicioSerializer
    search_fields = ("nombre", "descripcion")


@docs.crud_schema(
    "Indicadores",
    IndicadorSerializer,
    "indicadores",
    {"nombre": "Actividades comunitarias", "cargo": 2, "ponderador": "40.00", "meta_trimestral": 12, "unidad_medida": "acciones", "activo": True},
    {"id": 5, "nombre": "Actividades comunitarias", "cargo": 2, "cargo_nombre": "Gestión comunitaria", "ponderador": "40.00", "meta_trimestral": 12, "unidad_medida": "acciones", "activo": True},
    [docs.PARAM_BUSQUEDA, docs.PARAM_ACTIVO, docs.parametro("cargo", docs.OpenApiTypes.INT, "Filtra por id de cargo.")],
)
class IndicadorViewSet(CatalogoViewSet):
    modelo = Indicador
    serializer_admin = serializer_usuario = IndicadorSerializer
    search_fields = ("nombre", "cargo__nombre", "unidad_medida")
    filtros_enteros = {"cargo": "cargo_id"}

    def base_queryset(self):
        return Indicador.objects.select_related("cargo")


# =============================================================== Mantenedor 1: Funcionarios
@docs.crud_schema(
    "Funcionarios (Mantenedor 1)",
    FuncionarioAdminSerializer,
    "funcionarios",
    {"usuario": 12, "nombre": "María González", "cargo": 2, "delegacion": 4, "activo": True},
    {
        "id": 9,
        "usuario": 12,
        "usuario_username": "mgonzalez",
        "usuario_email": "mgonzalez@laserena.cl",
        "nombre": "María González",
        "cargo": 2,
        "cargo_nombre": "Gestión comunitaria",
        "delegacion": 4,
        "delegacion_nombre": "Delegación Centro",
        "activo": True,
    },
    [docs.PARAM_BUSQUEDA, docs.PARAM_ACTIVO, docs.parametro("delegacion", docs.OpenApiTypes.INT, "Filtra por id de delegación.")],
)
class FuncionarioViewSet(CatalogoViewSet):
    """Administrador: ve usuario y correo. Delegado/Funcionario: solo nombre, cargo y delegación de su alcance."""

    modelo = Funcionario
    serializer_admin = FuncionarioAdminSerializer
    serializer_usuario = FuncionarioUsuarioSerializer
    search_fields = ("nombre", "cargo__nombre", "delegacion__nombre")
    filtros_enteros = {"delegacion": "delegacion_id", "cargo": "cargo_id"}

    def base_queryset(self):
        queryset = Funcionario.objects.select_related("usuario", "cargo", "delegacion")
        if usuario_es_admin(self.request.user):
            return queryset
        # Delegado: su delegación; Funcionario: solo él mismo (misma regla que la web).
        return queryset.filter(pk__in=funcionarios_visibles(self.request.user).values("pk"))


# =============================================================== Mantenedor 2: Organizaciones
@docs.crud_schema(
    "Organizaciones comunitarias (Mantenedor 2)",
    OrganizacionAdminSerializer,
    "organizaciones comunitarias",
    {
        "nombre": "Junta de Vecinos Las Rosas",
        "tipo": "funcional",
        "descripcion": "Organización territorial.",
        "delegacion": 2,
        "domicilio_legal": "Av. Francisco de Aguirre 123",
        "socios_activos": 85,
        "fecha_constitucion": "2015-03-12",
        "numero_registro_pj": "1234-BIS",
        "activo": True,
    },
    {
        "id": 31,
        "nombre": "Junta de Vecinos Las Rosas",
        "tipo": "funcional",
        "tipo_display": "Organización comunitaria funcional",
        "descripcion": "Organización territorial.",
        "delegacion": 2,
        "domicilio_legal": "Av. Francisco de Aguirre 123",
        "socios_activos": 85,
        "fecha_constitucion": "2015-03-12",
        "numero_registro_pj": "1234-BIS",
        "fecha_inscripcion_registro": None,
        "numero_registro_directiva": None,
        "observaciones_origen": "",
        "activo": True,
    },
    [
        docs.PARAM_BUSQUEDA,
        docs.PARAM_ACTIVO,
        docs.parametro("delegacion", docs.OpenApiTypes.INT, "Filtra por id de delegación."),
        docs.parametro("tipo", docs.OpenApiTypes.STR, "Filtra por tipo de organización."),
    ],
)
class OrganizacionViewSet(CatalogoViewSet):
    """Administrador: todos los campos. Delegado/Funcionario: sin domicilio, registros ni observaciones."""

    modelo = OrganizacionComunitaria
    serializer_admin = OrganizacionAdminSerializer
    serializer_usuario = OrganizacionUsuarioSerializer
    filtros_enteros = {"delegacion": "delegacion_id"}
    filtros_texto = {"tipo": "tipo"}

    @property
    def search_fields(self):
        """La búsqueda también se limita por rol: no se puede buscar en campos sensibles."""
        if usuario_es_admin(self.request.user):
            return ("nombre", "tipo", "descripcion", "delegacion__nombre", "domicilio_legal", "numero_registro_pj")
        return ("nombre", "descripcion", "delegacion__nombre")

    def base_queryset(self):
        return OrganizacionComunitaria.objects.select_related("delegacion")


# =============================================================== Transacción: Gestiones
EJEMPLO_GESTION_PETICION = {
    "tipo": "actividad",
    "accion": "realizacion",
    "fecha": "2026-11-30",
    "indicador": 5,
    "organizacion": 31,
    "titulo": "Reunión con directiva de la junta de vecinos",
    "descripcion": "Se coordinó la actividad de fin de mes.",
    "usuario_nombre": "Pedro Soto",
    "usuario_telefono": "+56 9 1234 5678",
    "usuario_es_delegado": False,
}


@extend_schema_view(
    list=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Listar gestiones",
        description=(
            "Administrador: todas. Delegado: las de su delegación. Funcionario: solo las propias. "
            "Delegado/Funcionario **no** reciben `usuario_nombre` ni `usuario_telefono`."
        ),
        parameters=[
            docs.PARAM_PAGINA,
            docs.PARAM_TAMANO,
            docs.parametro("funcionario", docs.OpenApiTypes.INT, "Filtra por id de funcionario."),
            docs.parametro("indicador", docs.OpenApiTypes.INT, "Filtra por id de indicador."),
            docs.parametro("tipo", docs.OpenApiTypes.STR, "actividad, solicitud u otra."),
            docs.parametro("desde", docs.OpenApiTypes.DATE, "Fecha mínima (AAAA-MM-DD)."),
            docs.parametro("hasta", docs.OpenApiTypes.DATE, "Fecha máxima (AAAA-MM-DD)."),
        ],
        responses={200: GestionAdminSerializer(many=True), 401: ErrorSerializer, 403: ErrorSerializer},
    ),
    retrieve=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Obtener una gestión",
        responses={200: GestionAdminSerializer, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer},
    ),
    create=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Registrar una gestión",
        description=(
            "Transacción atómica del negocio. Reglas: semana abierta (la anterior cierra el lunes), "
            "indicador del mismo cargo del funcionario, máximo 7 gestiones por día y organización de su delegación. "
            "Para Delegado/Funcionario el responsable es siempre el usuario autenticado."
        ),
        request=GestionAdminSerializer,
        responses={201: GestionAdminSerializer, 400: ErrorSerializer, 401: ErrorSerializer, 403: ErrorSerializer},
        examples=[
            OpenApiExample("Solicitud (Funcionario/Delegado)", value=EJEMPLO_GESTION_PETICION, request_only=True),
            docs.ejemplo_error(
                400,
                "validacion",
                "Los datos enviados no son válidos.",
                {"fecha": ["Solo se puede ingresar la semana actual; la semana anterior cierra el lunes."]},
            ),
        ],
    ),
    update=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Reemplazar una gestión (PUT)",
        description="Administrador, o el autor mientras la semana de la gestión siga abierta.",
        request=GestionAdminSerializer,
        responses={200: GestionAdminSerializer, **{c: ErrorSerializer for c in (400, 401, 403, 404)}},
    ),
    partial_update=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Modificar parcialmente una gestión (PATCH)",
        description="Administrador, o el autor mientras la semana de la gestión siga abierta.",
        request=GestionAdminSerializer,
        responses={200: GestionAdminSerializer, **{c: ErrorSerializer for c in (400, 401, 403, 404)}},
    ),
    destroy=extend_schema(
        tags=["Gestiones (Transacción)"],
        summary="Eliminar una gestión",
        description="Eliminación definitiva. Administrador, o el autor mientras la semana siga abierta.",
        responses={204: None, **{c: ErrorSerializer for c in (401, 403, 404)}},
    ),
)
class GestionViewSet(RolSerializerMixin, ModelViewSet):
    permission_classes = [GestionPermission]
    serializer_admin = GestionAdminSerializer
    serializer_usuario = GestionUsuarioSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Gestion.objects.none()
        user = self.request.user
        queryset = Gestion.objects.select_related("funcionario", "indicador", "organizacion", "creado_por")
        if not usuario_es_admin(user):
            queryset = queryset.filter(funcionario_id__in=funcionarios_visibles(user).values("pk"))
        params = self.request.query_params
        for parametro, lookup in (("funcionario", "funcionario_id"), ("indicador", "indicador_id")):
            if params.get(parametro) not in (None, ""):
                queryset = queryset.filter(**{lookup: _entero(parametro, params.get(parametro))})
        if params.get("tipo"):
            queryset = queryset.filter(tipo=params.get("tipo"))
        for parametro, lookup in (("desde", "fecha__gte"), ("hasta", "fecha__lte")):
            if params.get(parametro):
                fecha = parse_date(params.get(parametro))
                if fecha is None:
                    raise ValidationError({parametro: "Fecha inválida. Usa el formato AAAA-MM-DD."})
                queryset = queryset.filter(**{lookup: fecha})
        return queryset

    def perform_create(self, serializer):
        """Registro transaccional: bloquea al funcionario y revalida el tope diario antes de guardar."""
        usuario = self.request.user
        with transaction.atomic():
            if usuario_es_admin(usuario):
                funcionario = serializer.validated_data["funcionario"]
            else:
                funcionario = usuario.perfil_sgr
            Funcionario.objects.select_for_update().get(pk=funcionario.pk)
            if Gestion.objects.filter(funcionario=funcionario, fecha=serializer.validated_data["fecha"]).count() >= 7:
                raise ValidationError({"fecha": "Ya se alcanzó el máximo de siete gestiones para este día."})
            extra = {"creado_por": usuario}
            if not usuario_es_admin(usuario):
                extra["funcionario"] = funcionario
            serializer.save(**extra)

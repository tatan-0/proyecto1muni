"""Ayudas para documentar la API en Swagger/OpenAPI (drf-spectacular)."""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema, extend_schema_view

from api.serializers import ErrorSerializer

RESPUESTAS_AUTH = {401: ErrorSerializer, 403: ErrorSerializer}


def ejemplo_error(codigo, error, mensaje, detalle=None):
    valor = {"status": codigo, "error": error, "mensaje": mensaje}
    if detalle:
        valor["detalle"] = detalle
    return OpenApiExample(f"Error {codigo}", value=valor, response_only=True, status_codes=[str(codigo)])


def parametro(nombre, tipo, descripcion):
    return OpenApiParameter(nombre, type=tipo, location=OpenApiParameter.QUERY, description=descripcion, required=False)


PARAM_BUSQUEDA = parametro("q", OpenApiTypes.STR, "Texto a buscar (coincidencia parcial).")
PARAM_ACTIVO = parametro("activo", OpenApiTypes.BOOL, "Solo Administrador: `true` o `false` para filtrar por estado. Los demás roles solo ven registros activos.")
PARAM_PAGINA = parametro("page", OpenApiTypes.INT, "Número de página (20 registros por página por defecto).")
PARAM_TAMANO = parametro("page_size", OpenApiTypes.INT, "Registros por página (máximo 100).")


def crud_schema(tag, serializer, recurso, ejemplo_peticion, ejemplo_respuesta, parametros=(), baja_logica=True):
    """Construye la documentación de las seis operaciones de un ViewSet."""

    parametros = [PARAM_PAGINA, PARAM_TAMANO, *parametros]
    nota_borrado = (
        "Realiza una **baja lógica** (`activo=false`): el registro se conserva para no romper el historial."
        if baja_logica
        else "Elimina el registro de forma definitiva."
    )
    ex_peticion = OpenApiExample("Ejemplo de solicitud", value=ejemplo_peticion, request_only=True)
    def ex_respuesta(codigo):
        return OpenApiExample(
            "Ejemplo de respuesta", value=ejemplo_respuesta, response_only=True, status_codes=[str(codigo)]
        )

    err_validacion = ejemplo_error(
        400, "validacion", "Los datos enviados no son válidos.", {"campo": ["Mensaje descriptivo del error."]}
    )
    err_404 = ejemplo_error(404, "no_encontrado", "El recurso solicitado no existe o no tienes acceso a él.")
    err_403 = ejemplo_error(
        403, "prohibido", "Solo el perfil Administrador puede crear, modificar o eliminar este recurso."
    )
    err_401 = ejemplo_error(
        401, "no_autenticado", "Credenciales ausentes, inválidas o token expirado. Inicia sesión en /api/token/."
    )
    return extend_schema_view(
        list=extend_schema(
            tags=[tag],
            summary=f"Listar {recurso}",
            description="Requiere token JWT. Los campos devueltos dependen del rol del usuario autenticado.",
            parameters=parametros,
            responses={200: serializer(many=True), 401: ErrorSerializer, 403: ErrorSerializer},
            examples=[err_401],
        ),
        retrieve=extend_schema(
            tags=[tag],
            summary=f"Obtener {recurso} por id",
            responses={200: serializer, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer},
            examples=[ex_respuesta(200), err_404],
        ),
        create=extend_schema(
            tags=[tag],
            summary=f"Crear {recurso}",
            request=serializer,
            responses={201: serializer, 400: ErrorSerializer, 401: ErrorSerializer, 403: ErrorSerializer},
            examples=[ex_peticion, ex_respuesta(201), err_validacion, err_403],
        ),
        update=extend_schema(
            tags=[tag],
            summary=f"Reemplazar {recurso} (PUT)",
            request=serializer,
            responses={200: serializer, **{c: ErrorSerializer for c in (400, 401, 403, 404)}},
            examples=[ex_peticion, ex_respuesta(200), err_validacion, err_404],
        ),
        partial_update=extend_schema(
            tags=[tag],
            summary=f"Modificar parcialmente {recurso} (PATCH)",
            request=serializer,
            responses={200: serializer, **{c: ErrorSerializer for c in (400, 401, 403, 404)}},
            examples=[err_validacion, err_404],
        ),
        destroy=extend_schema(
            tags=[tag],
            summary=f"Eliminar {recurso}",
            description=nota_borrado,
            responses={204: None, **{c: ErrorSerializer for c in (401, 403, 404, 409)}},
            examples=[err_404],
        ),
    )

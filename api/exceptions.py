"""Manejo centralizado y seguro de errores: toda respuesta de error es JSON.

Formato uniforme::

    {"status": 400, "error": "validacion", "mensaje": "...", "detalle": {...}}

Nunca se exponen trazas ni detalles internos; los errores inesperados solo se
registran en el log del servidor.
"""

import logging

from django.core.exceptions import PermissionDenied, ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import Http404, JsonResponse
from django.views.defaults import page_not_found, server_error
from rest_framework import status
from rest_framework.exceptions import (
    AuthenticationFailed,
    MethodNotAllowed,
    NotAuthenticated,
    NotFound,
    ParseError,
    PermissionDenied as DRFPermissionDenied,
    Throttled,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("api")


def _body(codigo_http, error, mensaje, detalle=None):
    cuerpo = {"status": codigo_http, "error": error, "mensaje": mensaje}
    if detalle:
        cuerpo["detalle"] = detalle
    return cuerpo


def custom_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        detalle = exc.message_dict if hasattr(exc, "error_dict") else {"non_field_errors": exc.messages}
        exc = ValidationError(detalle)
    elif isinstance(exc, ProtectedError):
        return Response(
            _body(
                status.HTTP_409_CONFLICT,
                "conflicto",
                "No se puede eliminar el registro porque tiene información asociada. Desactívalo en su lugar.",
            ),
            status=status.HTTP_409_CONFLICT,
        )
    elif isinstance(exc, IntegrityError):
        logger.warning("Conflicto de integridad en la API: %s", exc)
        return Response(
            _body(
                status.HTTP_409_CONFLICT,
                "conflicto",
                "La operación entra en conflicto con datos existentes (por ejemplo, un valor duplicado).",
            ),
            status=status.HTTP_409_CONFLICT,
        )
    elif isinstance(exc, Http404):
        exc = NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = DRFPermissionDenied()

    response = exception_handler(exc, context)
    if response is None:
        logger.exception("Error no controlado en la API", exc_info=exc)
        return Response(
            _body(
                status.HTTP_500_INTERNAL_SERVER_ERROR,
                "error_interno",
                "Ocurrió un error interno. Intenta nuevamente o contacta al administrador.",
            ),
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    codigo = response.status_code
    if isinstance(exc, ValidationError):
        cuerpo = _body(codigo, "validacion", "Los datos enviados no son válidos.", response.data)
    elif isinstance(exc, (NotAuthenticated, AuthenticationFailed)):
        cuerpo = _body(
            codigo,
            "no_autenticado",
            "Credenciales ausentes, inválidas o token expirado. Inicia sesión en /api/token/.",
        )
    elif isinstance(exc, DRFPermissionDenied):
        mensaje = str(exc.detail) if exc.detail else "No tienes permiso para realizar esta acción."
        cuerpo = _body(codigo, "prohibido", mensaje)
    elif isinstance(exc, NotFound):
        cuerpo = _body(codigo, "no_encontrado", "El recurso solicitado no existe o no tienes acceso a él.")
    elif isinstance(exc, MethodNotAllowed):
        cuerpo = _body(codigo, "metodo_no_permitido", "El método HTTP no está permitido en este endpoint.")
    elif isinstance(exc, ParseError):
        cuerpo = _body(codigo, "json_invalido", "El cuerpo de la solicitud no es un JSON válido.")
    elif isinstance(exc, Throttled):
        cuerpo = _body(codigo, "limite_excedido", "Demasiadas solicitudes. Intenta nuevamente en unos segundos.")
    else:
        cuerpo = _body(codigo, "error", "No se pudo procesar la solicitud.")
    response.data = cuerpo
    return response


# --- Handlers de Django para rutas /api/ que no llegan a DRF (404 y 500) ---

def json_not_found(request, exception=None):
    if request.path.startswith("/api/"):
        return JsonResponse(
            _body(404, "no_encontrado", "La ruta solicitada no existe."),
            status=404,
        )
    return page_not_found(request, exception)


def json_server_error(request):
    if request.path.startswith("/api/"):
        return JsonResponse(
            _body(500, "error_interno", "Ocurrió un error interno. Intenta nuevamente o contacta al administrador."),
            status=500,
        )
    return server_error(request)

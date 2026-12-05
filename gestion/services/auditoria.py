"""Registro de auditoría (RF-036, RNF-008): quién cambió qué, cuándo, y con qué valores."""
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Model
from django.db.models.fields.files import FieldFile
from django.forms.models import model_to_dict

from gestion.models import RegistroAuditoria


def _json(valor):
    if isinstance(valor, (Decimal,)):
        return str(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, FieldFile):
        return valor.name or ""
    if isinstance(valor, Model):
        return valor.pk
    if isinstance(valor, (list, tuple, set)):
        return [_json(v) for v in valor]
    if isinstance(valor, dict):
        return {k: _json(v) for k, v in valor.items()}
    return valor


def instantanea(obj, campos=None):
    """Diccionario serializable con los campos del objeto (para valor anterior/nuevo)."""
    if obj is None:
        return None
    return _json(model_to_dict(obj, fields=campos))


def ip_de(request):
    if request is None:
        return None
    return request.META.get("REMOTE_ADDR") or None


def auditar(usuario, accion, obj=None, *, entidad=None, entidad_id=None,
            antes=None, despues=None, detalle="", request=None):
    """Crea un registro inmutable. `antes`/`despues` son diccionarios (usar `instantanea`)."""
    if obj is not None:
        entidad = entidad or obj._meta.model_name
        entidad_id = entidad_id if entidad_id is not None else obj.pk
    return RegistroAuditoria.objects.create(
        usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        accion=accion,
        entidad=entidad or "",
        entidad_id="" if entidad_id is None else str(entidad_id),
        valor_anterior=_json(antes),
        valor_nuevo=_json(despues),
        detalle=detalle,
        ip=ip_de(request),
    )

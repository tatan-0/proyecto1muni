"""Creación de actividades: corto plazo (tarea) o largo plazo (tubo de trabajo). D-071, D-072."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from gestion.models import Compromiso, Funcionario, Tarea
from gestion.permissions import roles_de, sector_id_de_usuario, usuario_tiene_acceso_sgr
from gestion.services import tubo
from gestion.services.auditoria import auditar
from gestion.services.periodos import parametro

CLAVE_PRECARGA = "precarga_tubo"


def puede_crear_tarea(user):
    """D-051: solo el funcionario crea tareas de corto plazo, y necesita un sector."""
    return "profesional" in roles_de(user) and bool(sector_id_de_usuario(user))


def puede_crear_en_tubo(user):
    return (usuario_tiene_acceso_sgr(user) or tubo.es_global(user)) and tubo.puede_crear(user)


def opciones(user, hoy=None):
    """Opciones de "Nueva actividad" que el usuario puede usar, con su explicación en una línea."""
    dias = parametro("dias_max_corto_plazo", fecha=hoy or timezone.localdate())
    resultado = []
    if puede_crear_tarea(user):
        resultado.append({
            "clave": "corto", "titulo": "Corto plazo · Tarea", "url": reverse("gestion:crear_tarea"),
            "explicacion": f"Se resuelve en hasta {dias} días. La haces tú y subes la evidencia.",
        })
    if puede_crear_en_tubo(user):
        resultado.append({
            "clave": "largo", "titulo": "Largo plazo · Tubo de trabajo", "url": reverse("gestion:compromiso_crear"),
            "explicacion": (
                f"Requiere coordinación con otras áreas o más de {dias} días. "
                "Queda en la agenda colectiva de la delegación."
            ),
        })
    return resultado


def _territorio(sector, ubicacion):
    return " · ".join(p for p in (str(sector) if sector else "", (ubicacion or "").strip()) if p)[:160]


def precarga_desde_tarea(datos, usuario):
    """Datos escritos en el formulario de tarea, traducidos al formulario del tubo.

    Se guardan en la sesión (no en la URL) para no dejar teléfonos en los registros del servidor.
    """
    from gestion.models import Delegacion

    sector = Delegacion.objects.filter(pk=sector_id_de_usuario(usuario)).first()
    titulo, descripcion = (datos.get("titulo") or "").strip(), (datos.get("descripcion") or "").strip()
    precarga = {
        "actividad_solicitud_problema": ". ".join(p for p in (titulo, descripcion) if p),
        "solicitante": (datos.get("solicitante_nombre") or "").strip(),
        "telefono_solicitante": (datos.get("solicitante_telefono") or "").strip(),
        "solicitante_correo": (datos.get("solicitante_correo") or "").strip(),
        "territorio": _territorio(sector, datos.get("ubicacion")),
        "fecha_compromiso": datos.get("fecha_limite") or "",
    }
    if datos.get("solicitante_origen") in Compromiso.Origen.values:
        precarga["origen"] = datos["solicitante_origen"]
    if datos.get("fecha_solicitud"):
        precarga["fecha_solicitud"] = datos["fecha_solicitud"]
    funcionario = Funcionario.objects.filter(usuario=usuario).first()
    if funcionario:
        precarga["responsable"] = funcionario.pk
    return {k: v for k, v in precarga.items() if v}


def datos_iniciales_tubo(tarea):
    """Valores con que se abre "Pasar al tubo" para una tarea existente."""
    return {
        "solicitante": tarea.solicitante_nombre,
        "telefono_solicitante": tarea.solicitante_telefono,
        "territorio": _territorio(tarea.sector, tarea.ubicacion),
    }


@transaction.atomic
def pasar_al_tubo(tarea_id, usuario, fecha_compromiso, solicitante, telefono, territorio, request=None):
    """Deriva una tarea propia al tubo: crea un compromiso con sus datos y la deja DERIVADA_TUBO.

    Una sola vez por tarea: si ya tiene compromiso, lo devuelve sin crear otro.
    """
    tarea = Tarea.objects.select_for_update().select_related("sector").get(pk=tarea_id)
    if tarea.profesional_id != usuario.pk:
        raise PermissionDenied("Solo el funcionario a cargo puede pasar esta tarea al tubo.")
    if tarea.compromiso_id:
        return tarea.compromiso, False
    if not tarea.derivable:
        raise ValidationError("Esta tarea ya está en revisión, aprobada o derivada: no se puede pasar al tubo.")
    funcionario = Funcionario.objects.filter(usuario=usuario, activo=True).select_related("delegacion").first()
    if funcionario is None:
        raise ValidationError("Necesitas una ficha SGR activa para ser responsable de un compromiso del tubo.")
    fecha_solicitud = tarea.fecha_solicitud or timezone.localtime(tarea.creada_en).date()
    compromiso = Compromiso(
        fecha_solicitud=fecha_solicitud,
        actividad_solicitud_problema=". ".join(p for p in (tarea.titulo.strip(), tarea.descripcion.strip()) if p),
        origen=tarea.solicitante_origen or Compromiso.Origen.EXTERNO,
        solicitante=solicitante, telefono_solicitante=telefono, solicitante_correo=tarea.solicitante_correo,
        territorio=territorio, delegacion=funcionario.delegacion, responsable=funcionario,
        fecha_compromiso=fecha_compromiso,
    )
    compromiso = tubo.crear(
        compromiso, usuario, request=request,
        observacion=f"Ingreso al tubo desde la tarea N° {tarea.pk} (pasó de corto a largo plazo).",
    )
    estado_anterior = tarea.estado
    Tarea.objects.filter(pk=tarea.pk).update(compromiso=compromiso, estado=Tarea.Estado.DERIVADA_TUBO)
    auditar(
        usuario, "derivar_al_tubo", tarea,
        antes={"estado": estado_anterior}, despues={"estado": Tarea.Estado.DERIVADA_TUBO, "compromiso": compromiso.pk},
        detalle=f"Compromiso N° {compromiso.numero}", request=request,
    )
    return compromiso, True

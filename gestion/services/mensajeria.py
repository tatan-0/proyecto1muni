"""Mensajes del delegado al funcionario (fase 7): permisos, envío auditado, bandeja y acuses de lectura."""
from django.db import transaction
from django.db.models import Case, Count, Q, Value, When
from django.utils import timezone

from gestion.models import Delegacion, LecturaMensaje, MensajeDelegado
from gestion.permissions import funcionarios_visibles, roles_de
from gestion.services.auditoria import auditar

ROLES_REMITENTES = {"delegado", "coordinador", "admin"}

# Plantillas: asunto y texto base que el delegado puede editar antes de enviar.
PLANTILLAS = {
    "registro_atrasado": (
        "Registro de gestiones al día",
        "Hola. Veo que llevas algunos días sin registrar gestiones. Recuerda registrarlas el mismo día: "
        "la semana anterior se cierra el lunes y el máximo es de 7 por día. Si tuviste una ausencia, avísame "
        "para que quede ingresada.",
    ),
    "evidencia": (
        "Gestiones con observación",
        "Hola. Tienes gestiones rechazadas o con corrección pendiente. Revisa la observación en cada una y "
        "corrígela para que se pueda validar y sume a tu avance.",
    ),
    "cierre_periodo": (
        "Se acerca el cierre del período",
        "Hola. Quedan pocos días hábiles para el cierre del período. Revisa en «Mis metas» qué ítems te faltan "
        "y prioriza los que están atrasados.",
    ),
    "felicitacion": (
        "¡Buen trabajo!",
        "Hola. Quería reconocer tu avance en este período: vas sobre lo esperado. ¡Sigue así!",
    ),
    "reunion": (
        "Reunión de equipo",
        "Hola. Los cito a reunión de equipo el día ___ a las ___ en la delegación. Traigan sus casos pendientes.",
    ),
}
ETIQUETAS_PLANTILLAS = {
    "registro_atrasado": "Registro atrasado",
    "evidencia": "Gestiones por corregir",
    "cierre_periodo": "Cierre del período",
    "felicitacion": "Felicitación",
    "reunion": "Citación a reunión",
}


def puede_enviar(user):
    return bool(roles_de(user) & ROLES_REMITENTES)


def destinatarios_posibles(user):
    """Funcionarios activos con cuenta a los que el usuario puede escribir (su delegación; coordinación, todos)."""
    if not puede_enviar(user):
        return funcionarios_visibles(user).none()
    # Nunca uno mismo: el delegado con ficha no se escribe a sí mismo al enviar a toda la delegación.
    return (funcionarios_visibles(user).filter(activo=True, usuario__isnull=False).exclude(usuario=user)
            .order_by("delegacion__nombre", "nombre"))


def delegaciones_posibles(user):
    return Delegacion.objects.filter(pk__in=destinatarios_posibles(user).values("delegacion_id")).order_by("nombre")


@transaction.atomic
def enviar(user, *, asunto, cuerpo, prioridad, delegacion=None, destinatario=None, plantilla="", request=None):
    """Crea el mensaje y una lectura por destinatario; queda auditado. Valida el ámbito del remitente."""
    from django.core.exceptions import PermissionDenied

    posibles = destinatarios_posibles(user)
    if destinatario is not None:
        if not posibles.filter(pk=destinatario.pk).exists():
            raise PermissionDenied("No puedes escribir a ese funcionario.")
        delegacion = destinatario.delegacion
        destinos = [destinatario]
    else:
        if delegacion is None or not posibles.filter(delegacion=delegacion).exists():
            raise PermissionDenied("No puedes escribir a esa delegación.")
        destinos = list(posibles.filter(delegacion=delegacion))
    mensaje = MensajeDelegado.objects.create(
        autor=user, delegacion=delegacion, destinatario=destinatario, asunto=asunto, cuerpo=cuerpo,
        prioridad=prioridad, plantilla=plantilla,
    )
    LecturaMensaje.objects.bulk_create([LecturaMensaje(mensaje=mensaje, funcionario=f) for f in destinos])
    auditar(user, "enviar_mensaje", mensaje, despues={
        "asunto": asunto, "prioridad": prioridad, "delegacion": delegacion.nombre,
        "destinatario": destinatario.nombre if destinatario else "toda la delegación",
        "destinatarios": len(destinos), "plantilla": plantilla,
    }, request=request)
    return mensaje


def bandeja(funcionario):
    """Lecturas del funcionario (mensajes recibidos), las no leídas primero."""
    return (
        LecturaMensaje.objects.filter(funcionario=funcionario)
        .select_related("mensaje__autor", "mensaje__delegacion")
        .annotate(leido=Case(When(leido_en__isnull=True, then=Value(0)), default=Value(1)))
        .order_by("leido", "-mensaje__creado_en")
    )


def no_leidos(funcionario):
    return LecturaMensaje.objects.filter(funcionario=funcionario, leido_en__isnull=True)


def enviados(user):
    """Mensajes visibles para el remitente o la supervisión, con conteo de lecturas en una consulta."""
    if roles_de(user) & {"coordinador", "admin"}:
        qs = MensajeDelegado.objects.all()
    else:
        qs = MensajeDelegado.objects.filter(autor=user)
    return qs.select_related("autor", "delegacion", "destinatario").annotate(
        total=Count("lecturas"), leidos=Count("lecturas", filter=Q(lecturas__leido_en__isnull=False))
    )


def puede_ver_acuses(user, mensaje):
    return mensaje.autor_id == user.pk or bool(roles_de(user) & {"coordinador", "admin"})


def marcar_leido(lectura):
    if lectura.leido_en is None:
        lectura.leido_en = timezone.now()
        lectura.save(update_fields=["leido_en"])
    return lectura

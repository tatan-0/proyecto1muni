"""Archivos adjuntos de tareas y del tubo de trabajo (D-086).

Los archivos ya llegan validados por `validators.validar_evidencia(permitir_txt=True)` desde el formulario.
Aquí solo se controla el cupo por registro y se guardan todos juntos, en una sola transacción.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

MAXIMO_POR_ENVIO = 5
MAXIMO_POR_REGISTRO = 10


def exigir_cupo(existentes, nuevos):
    if existentes + nuevos > MAXIMO_POR_REGISTRO:
        disponibles = max(MAXIMO_POR_REGISTRO - existentes, 0)
        raise ValidationError(
            f"Cada registro admite hasta {MAXIMO_POR_REGISTRO} archivos: ya tiene {existentes}, "
            f"así que puedes agregar {disponibles} más."
        )


def tipos_de(archivos):
    """Resumen sin contenido para la auditoría, por ejemplo {"png": 1, "txt": 2}."""
    resumen = {}
    for archivo in archivos:
        extension = str(archivo.name).rsplit(".", 1)[-1].lower()
        resumen[extension] = resumen.get(extension, 0) + 1
    return resumen


@transaction.atomic
def adjuntar_a_tarea(tarea, archivos, usuario, tipo, descripcion=""):
    """Guarda los archivos como `Evidencia` de la tarea. Todo o nada."""
    from gestion.models import Evidencia, Tarea

    Tarea.objects.select_for_update().filter(pk=tarea.pk).first()  # una subida a la vez por tarea
    exigir_cupo(Evidencia.objects.filter(tarea=tarea).count(), len(archivos))
    return [
        Evidencia.objects.create(tarea=tarea, imagen=a, descripcion=descripcion, tipo=tipo, subida_por=usuario)
        for a in archivos
    ]


def agrupar_tarea(evidencias):
    """Evidencias de una tarea por tipo, en el orden en que ocurren: antecedentes, ejecución, verificación."""
    from gestion.models import Evidencia

    orden = (
        (Evidencia.Tipo.ANTECEDENTE, "Antecedentes"),
        (Evidencia.Tipo.EJECUCION, "Ejecución"),
        (Evidencia.Tipo.VERIFICACION, "Verificación"),
    )
    lista = list(evidencias)
    return [{"titulo": titulo, "items": [e for e in lista if e.tipo == tipo]} for tipo, titulo in orden]


@transaction.atomic
def adjuntar_a_compromiso(compromiso, archivos, usuario, descripcion="", request=None, momento="seguimiento"):
    """Guarda los archivos del compromiso y deja constancia en la auditoría (cantidad y tipos, sin contenido).

    Un compromiso Realizado sigue aceptando evidencia (por ejemplo, la foto del trabajo terminado).
    """
    from gestion.models import Compromiso, EvidenciaCompromiso
    from gestion.services.auditoria import auditar

    Compromiso.objects.select_for_update().filter(pk=compromiso.pk).first()  # una subida a la vez
    exigir_cupo(EvidenciaCompromiso.objects.filter(compromiso=compromiso).count(), len(archivos))
    guardadas = [
        EvidenciaCompromiso.objects.create(
            compromiso=compromiso, archivo=a, descripcion=descripcion, subida_por=usuario,
        )
        for a in archivos
    ]
    auditar(
        usuario, "subir_evidencia", compromiso, entidad="compromiso",
        despues={"cantidad": len(guardadas), "tipos": tipos_de(e.archivo for e in guardadas)},
        detalle=f"Evidencia del compromiso N° {compromiso.numero} ({momento})", request=request,
    )
    return guardadas


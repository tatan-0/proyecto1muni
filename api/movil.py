"""API para la app Android del funcionario (rol PROFESIONAL).

Reutiliza las mismas reglas que la web (gestion/views/tareas.py):
- solo el funcionario asignado a la tarea puede ver y subir evidencia;
- no se sube evidencia si la tarea esta cumplida o ya en revision;
- no se sube evidencia si la tarea se derivo al tubo de trabajo;
- al subir, la tarea pasa a "en_revision" y el revisor recibe el aviso (D-087);
- cada tarea admite hasta 10 archivos (D-086).

Las fotos no se entregan por /media/ (D-080): cada evidencia trae un enlace firmado que vence en
`VIGENCIA_ENLACE` segundos y funciona sin cabecera Authorization, para que la app pueda mostrarlo con
cualquier cargador de imagenes (D-088).
"""

from django.core import signing
from django.core.exceptions import ValidationError as ErrorDjango
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_GET
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from gestion.models import Evidencia, Tarea
from gestion.permissions import roles_de
from gestion.services import alertas as servicio_alertas
from gestion.services import evidencias as servicio_evidencias
from gestion.validators import es_pdf, es_txt, validar_evidencia
from gestion.views.archivos import responder_archivo

SAL_ENLACE = "api.movil.evidencia"
VIGENCIA_ENLACE = 60 * 60  # 1 hora: alcanza para ver la tarea sin dejar enlaces validos por dias
ESTADOS_SIN_EVIDENCIA = (Tarea.Estado.EN_REVISION, Tarea.Estado.APROBADA, Tarea.Estado.DERIVADA_TUBO)


def puede_subir(tarea):
    """Mismas reglas que la web (gestion/views/tareas.subir_evidencia)."""
    return not tarea.cumplida and tarea.estado not in ESTADOS_SIN_EVIDENCIA


def enlace_firmado(request, evidencia):
    firma = signing.dumps(evidencia.pk, salt=SAL_ENLACE)
    url = reverse("api:archivo_evidencia", args=[firma])
    return request.build_absolute_uri(url) if request else url


class EsFuncionario(BasePermission):
    """Solo usuarios con el rol FUNCIONARIO (grupo interno PROFESIONAL)."""

    message = "Esta funcion es solo para funcionarios."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and "profesional" in roles_de(user)
        )


class EvidenciaMovilSerializer(serializers.ModelSerializer):
    imagen = serializers.SerializerMethodField(help_text="Enlace firmado al archivo; vence en 1 hora.")
    formato = serializers.SerializerMethodField(help_text="imagen, pdf o txt.")

    class Meta:
        model = Evidencia
        fields = ["id", "imagen", "formato", "descripcion", "tipo", "subida_en"]

    def get_imagen(self, obj):
        return enlace_firmado(self.context.get("request"), obj)

    def get_formato(self, obj):
        if es_pdf(obj.imagen.name):
            return "pdf"
        return "txt" if es_txt(obj.imagen.name) else "imagen"


class TareaMovilSerializer(serializers.ModelSerializer):
    lugar = serializers.CharField(read_only=True)
    delegado_nombre = serializers.SerializerMethodField()
    puede_subir_evidencia = serializers.SerializerMethodField()

    class Meta:
        model = Tarea
        fields = [
            "id", "titulo", "descripcion", "lugar", "prioridad",
            "fecha_limite", "estado", "cumplida", "delegado_nombre",
            "observaciones_revision", "puede_subir_evidencia",
        ]

    def get_delegado_nombre(self, obj):
        return obj.delegado.get_full_name() or obj.delegado.get_username()

    def get_puede_subir_evidencia(self, obj):
        return puede_subir(obj)


class TareaMovilDetalleSerializer(TareaMovilSerializer):
    evidencias = EvidenciaMovilSerializer(many=True, read_only=True)

    class Meta(TareaMovilSerializer.Meta):
        fields = TareaMovilSerializer.Meta.fields + ["evidencias"]


class SubirEvidenciaSerializer(serializers.Serializer):
    imagen = serializers.ImageField()
    descripcion = serializers.CharField(
        max_length=200, required=False, allow_blank=True
    )

    def validate_imagen(self, imagen):
        # Misma comprobacion que la web: firma real del archivo, 5 MB e integridad (D-074).
        try:
            return validar_evidencia(imagen, permitir_pdf=False)
        except ErrorDjango as error:
            raise serializers.ValidationError(error.messages) from error


class MisTareasView(APIView):
    """Lista las tareas asignadas al funcionario que inicio sesion."""

    permission_classes = [EsFuncionario]

    @extend_schema(responses=TareaMovilSerializer(many=True))
    def get(self, request):
        tareas = Tarea.objects.filter(profesional=request.user).select_related(
            "delegado", "sector"
        )
        data = TareaMovilSerializer(
            tareas, many=True, context={"request": request}
        ).data
        return Response(data)


class MiTareaDetalleView(APIView):
    """Detalle de una tarea del funcionario, con sus evidencias."""

    permission_classes = [EsFuncionario]

    @extend_schema(responses=TareaMovilDetalleSerializer)
    def get(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk, profesional=request.user)
        data = TareaMovilDetalleSerializer(
            tarea, context={"request": request}
        ).data
        return Response(data)


class SubirEvidenciaView(APIView):
    """Sube una foto como evidencia y deja la tarea en revision."""

    permission_classes = [EsFuncionario]
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        request={"multipart/form-data": SubirEvidenciaSerializer},
        responses=EvidenciaMovilSerializer,
    )
    def post(self, request, pk):
        tarea = get_object_or_404(Tarea, pk=pk, profesional=request.user)
        if not puede_subir(tarea):
            return Response(
                {"detail": "Esta tarea ya no admite mas evidencia por ahora."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        entrada = SubirEvidenciaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                # Mismo servicio que la web: bloquea la tarea y respeta el maximo por registro (D-086).
                (evidencia,) = servicio_evidencias.adjuntar_a_tarea(
                    tarea, [entrada.validated_data["imagen"]], request.user, Evidencia.Tipo.EJECUCION,
                    entrada.validated_data.get("descripcion", ""),
                )
                tarea.estado = Tarea.Estado.EN_REVISION
                tarea.save(update_fields=["estado"])
        except ErrorDjango as error:
            return Response({"detail": " ".join(error.messages)}, status=status.HTTP_400_BAD_REQUEST)
        servicio_alertas.olvidar_conteo(tarea.delegado)  # la campana del revisor se actualiza al tiro (D-087)
        return Response(
            EvidenciaMovilSerializer(evidencia, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


@require_GET
def archivo_evidencia(request, firma):
    """Entrega el archivo de un enlace firmado vigente; cualquier otro caso responde 404 (D-088)."""
    try:
        pk = signing.loads(firma, salt=SAL_ENLACE, max_age=VIGENCIA_ENLACE)
    except signing.BadSignature:  # incluye SignatureExpired
        raise Http404
    evidencia = get_object_or_404(Evidencia, pk=pk)
    respuesta = responder_archivo(evidencia.imagen)
    respuesta["Referrer-Policy"] = "no-referrer"
    return respuesta

"""API para la app Android del funcionario (rol PROFESIONAL).

Reutiliza las mismas reglas que la web (gestion/views/tareas.py):
- solo el funcionario asignado a la tarea puede ver y subir evidencia;
- no se sube evidencia si la tarea esta cumplida o ya en revision;
- al subir, la tarea pasa a "en_revision" para que la vea el delegado.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from gestion.models import Evidencia, Tarea
from gestion.permissions import roles_de


class EsFuncionario(BasePermission):
    """Solo usuarios con el rol FUNCIONARIO (grupo interno PROFESIONAL)."""

    message = "Esta funcion es solo para funcionarios."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and "profesional" in roles_de(user)
        )


class EvidenciaMovilSerializer(serializers.ModelSerializer):
    imagen = serializers.SerializerMethodField()

    class Meta:
        model = Evidencia
        fields = ["id", "imagen", "descripcion", "tipo", "subida_en"]

    def get_imagen(self, obj):
        request = self.context.get("request")
        url = obj.imagen.url
        return request.build_absolute_uri(url) if request else url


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
        return not obj.cumplida and obj.estado not in ("en_revision", "aprobada")


class TareaMovilDetalleSerializer(TareaMovilSerializer):
    evidencias = EvidenciaMovilSerializer(many=True, read_only=True)

    class Meta(TareaMovilSerializer.Meta):
        fields = TareaMovilSerializer.Meta.fields + ["evidencias"]


class SubirEvidenciaSerializer(serializers.Serializer):
    imagen = serializers.ImageField()
    descripcion = serializers.CharField(
        max_length=200, required=False, allow_blank=True
    )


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
        if tarea.cumplida or tarea.estado in ("en_revision", "aprobada"):
            return Response(
                {"detail": "Esta tarea ya no admite mas evidencia por ahora."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        entrada = SubirEvidenciaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        with transaction.atomic():
            evidencia = Evidencia(
                tarea=tarea,
                imagen=entrada.validated_data["imagen"],
                descripcion=entrada.validated_data.get("descripcion", ""),
                tipo="ejecucion",
                subida_por=request.user,
            )
            evidencia.save()
            tarea.estado = "en_revision"
            tarea.save(update_fields=["estado"])
        return Response(
            EvidenciaMovilSerializer(evidencia, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )
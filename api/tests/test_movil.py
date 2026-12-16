import shutil
import tempfile
from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from gestion.models import Evidencia, Tarea

MEDIA_TEMPORAL = tempfile.mkdtemp()


def foto_falsa(nombre="foto.png"):
    buffer = BytesIO()
    Image.new("RGB", (10, 10), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class ApiMovilFuncionarioTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def setUp(self):
        for nombre in ("PROFESIONAL", "DELEGADO", "COORDINADOR"):
            Group.objects.get_or_create(name=nombre)
        self.funcionario = User.objects.create_user("func_movil", password="Clave-Segura-123")
        self.funcionario.groups.add(Group.objects.get(name="PROFESIONAL"))
        self.otro = User.objects.create_user("func_otro", password="Clave-Segura-123")
        self.otro.groups.add(Group.objects.get(name="PROFESIONAL"))
        self.delegado = User.objects.create_user("deleg_movil", password="Clave-Segura-123")
        self.delegado.groups.add(Group.objects.get(name="DELEGADO"))
        self.tarea = self.crear_tarea(self.funcionario)
        self.tarea_ajena = self.crear_tarea(self.otro)

    def crear_tarea(self, profesional):
        return Tarea.objects.create(
            titulo="Limpiar plaza",
            descripcion="Retirar basura",
            fecha_limite=date.today() + timedelta(days=5),
            creada_por=self.delegado,
            profesional=profesional,
            delegado=self.delegado,
        )

    def test_sin_login_no_entra(self):
        respuesta = self.client.get(reverse("api:mis_tareas"))
        self.assertEqual(respuesta.status_code, 401)

    def test_delegado_no_puede_usar_la_app_del_funcionario(self):
        self.client.force_authenticate(self.delegado)
        respuesta = self.client.get(reverse("api:mis_tareas"))
        self.assertEqual(respuesta.status_code, 403)

    def test_funcionario_ve_solo_sus_tareas(self):
        self.client.force_authenticate(self.funcionario)
        respuesta = self.client.get(reverse("api:mis_tareas"))
        self.assertEqual(respuesta.status_code, 200)
        ids = [t["id"] for t in respuesta.json()]
        self.assertEqual(ids, [self.tarea.pk])

    def test_no_ve_el_detalle_de_tarea_ajena(self):
        self.client.force_authenticate(self.funcionario)
        respuesta = self.client.get(reverse("api:mi_tarea", args=[self.tarea_ajena.pk]))
        self.assertEqual(respuesta.status_code, 404)

    def test_subir_evidencia_deja_tarea_en_revision(self):
        self.client.force_authenticate(self.funcionario)
        respuesta = self.client.post(
            reverse("api:subir_evidencia", args=[self.tarea.pk]),
            {"imagen": foto_falsa(), "descripcion": "Plaza limpia"},
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 201)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, "en_revision")
        evidencia = Evidencia.objects.get(tarea=self.tarea)
        self.assertEqual(evidencia.tipo, "ejecucion")
        self.assertEqual(evidencia.subida_por, self.funcionario)

    def test_no_sube_evidencia_si_ya_esta_en_revision(self):
        self.tarea.estado = "en_revision"
        self.tarea.save()
        self.client.force_authenticate(self.funcionario)
        respuesta = self.client.post(
            reverse("api:subir_evidencia", args=[self.tarea.pk]),
            {"imagen": foto_falsa()},
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(Evidencia.objects.count(), 0)

    def test_no_sube_evidencia_en_tarea_ajena(self):
        self.client.force_authenticate(self.funcionario)
        respuesta = self.client.post(
            reverse("api:subir_evidencia", args=[self.tarea_ajena.pk]),
            {"imagen": foto_falsa()},
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_archivo_que_no_es_imagen_se_rechaza(self):
        self.client.force_authenticate(self.funcionario)
        texto = SimpleUploadedFile("nota.txt", b"hola", content_type="text/plain")
        respuesta = self.client.post(
            reverse("api:subir_evidencia", args=[self.tarea.pk]),
            {"imagen": texto},
            format="multipart",
        )
        self.assertEqual(respuesta.status_code, 400)
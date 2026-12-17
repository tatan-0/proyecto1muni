"""App móvil con las mismas reglas que la web al enviar evidencia a revisión (D-088). Datos ficticios."""
from unittest.mock import patch

from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from api import movil
from api.tests.test_movil import ApiMovilFuncionarioTests, foto_falsa
from gestion.models import Evidencia, Tarea
from gestion.services import alertas


class ReglasRevisionMovilTests(ApiMovilFuncionarioTests):
    """Hereda el escenario de test_movil.py (y vuelve a correr sus pruebas con el mismo escenario)."""

    def subir(self, archivo=None):
        self.client.force_authenticate(self.funcionario)
        return self.client.post(reverse("api:subir_evidencia", args=[self.tarea.pk]),
                                {"imagen": archivo or foto_falsa()}, format="multipart")

    def test_tarea_derivada_al_tubo_no_vuelve_a_revision(self):
        Tarea.objects.filter(pk=self.tarea.pk).update(estado=Tarea.Estado.DERIVADA_TUBO)
        respuesta = self.subir()
        self.assertEqual(respuesta.status_code, 400)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.DERIVADA_TUBO)
        self.assertFalse(Evidencia.objects.filter(tarea=self.tarea).exists())
        detalle = self.client.get(reverse("api:mi_tarea", args=[self.tarea.pk])).json()
        self.assertFalse(detalle["puede_subir_evidencia"])

    def test_rechazada_permite_reenviar(self):
        Tarea.objects.filter(pk=self.tarea.pk).update(estado=Tarea.Estado.RECHAZADA)
        self.assertEqual(self.subir().status_code, 201)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_REVISION)

    def test_campana_del_revisor_se_actualiza_al_tiro(self):
        antes = alertas.contar_pendientes(self.delegado)  # queda en caché
        self.assertEqual(self.subir().status_code, 201)
        self.assertEqual(alertas.contar_pendientes(self.delegado), antes + 1)
        self.assertEqual(
            [a["tipo"] for a in alertas.alertas_para(self.delegado)][:1], ["tarea_por_revisar"],
        )

    def test_respeta_el_maximo_de_10_archivos(self):
        for _ in range(10):
            Evidencia.objects.create(tarea=self.tarea, imagen=foto_falsa(), subida_por=self.funcionario)
        respuesta = self.subir()
        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("hasta 10 archivos", respuesta.json()["detail"])
        self.tarea.refresh_from_db()
        self.assertNotEqual(self.tarea.estado, Tarea.Estado.EN_REVISION)
        self.assertEqual(Evidencia.objects.filter(tarea=self.tarea).count(), 10)

    def test_imagen_se_valida_por_firma_y_se_renombra(self):
        self.assertEqual(self.subir(foto_falsa("vecino.jpeg")).status_code, 201)
        guardada = Evidencia.objects.get(tarea=self.tarea)
        self.assertTrue(guardada.imagen.name.endswith(".png"))  # la firma manda (D-074)

    def test_enlace_firmado_entrega_la_foto_sin_token_y_sin_media(self):
        datos = self.subir().json()
        self.assertNotIn("/media/", datos["imagen"])
        self.assertEqual(datos["formato"], "imagen")
        self.client.force_authenticate(None)  # el cargador de imágenes de la app no manda token
        respuesta = self.client.get(datos["imagen"])
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "image/png")
        self.assertEqual(respuesta["X-Content-Type-Options"], "nosniff")
        self.assertEqual(respuesta["Content-Security-Policy"], "sandbox")
        self.assertEqual(respuesta["Referrer-Policy"], "no-referrer")
        self.assertTrue(b"".join(respuesta.streaming_content).startswith(b"\x89PNG"))

    def test_detalle_lista_enlaces_firmados_y_formato(self):
        Evidencia.objects.create(
            tarea=self.tarea, subida_por=self.delegado, tipo=Evidencia.Tipo.ANTECEDENTE,
            imagen=SimpleUploadedFile("evidencia.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf"),
        )
        self.client.force_authenticate(self.funcionario)
        evidencias = self.client.get(reverse("api:mi_tarea", args=[self.tarea.pk])).json()["evidencias"]
        self.assertEqual([e["formato"] for e in evidencias], ["pdf"])
        self.assertIn("/api/archivos/", evidencias[0]["imagen"])

    def test_enlace_alterado_o_vencido_responde_404(self):
        self.subir()
        evidencia = Evidencia.objects.get(tarea=self.tarea)
        self.client.force_authenticate(None)
        url = reverse("api:archivo_evidencia", args=["x" + signing.dumps(evidencia.pk, salt=movil.SAL_ENLACE)])
        self.assertEqual(self.client.get(url).status_code, 404)
        otra_sal = reverse("api:archivo_evidencia", args=[signing.dumps(evidencia.pk, salt="otra")])
        self.assertEqual(self.client.get(otra_sal).status_code, 404)
        vigente = reverse("api:archivo_evidencia", args=[signing.dumps(evidencia.pk, salt=movil.SAL_ENLACE)])
        with patch.object(movil, "VIGENCIA_ENLACE", -1):
            self.assertEqual(self.client.get(vigente).status_code, 404)
        self.assertEqual(self.client.get(vigente).status_code, 200)

    def test_documentacion_de_la_api_se_sigue_generando(self):
        respuesta = self.client.get(reverse("api:schema"))
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"formato", respuesta.content)

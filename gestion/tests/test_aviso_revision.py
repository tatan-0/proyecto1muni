"""Aviso al revisor cuando una tarea queda esperando su revisión (D-087).

Solo datos ficticios.
"""
import io
import tempfile
from datetime import timedelta

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from gestion.models import AlertaRevisada, Evidencia, Tarea
from gestion.services import alertas
from gestion.tests.test_actividades import ActividadesBase

MEDIA = tempfile.mkdtemp()


def foto():
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), "white").save(buf, format="PNG")
    return SimpleUploadedFile("foto.png", buf.getvalue(), content_type="image/png")


def avisos(user):
    return [a for a in alertas.alertas_para(user) if a["tipo"] == "tarea_por_revisar"]


@override_settings(MEDIA_ROOT=MEDIA)
class AvisoRevisionTests(ActividadesBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.tarea = Tarea.objects.create(**self.tarea_orm_datos())

    def tarea_orm_datos(self):
        return {
            "titulo": "Poda ficticia en plaza", "descripcion": "d", "fecha_limite": self.hoy + timedelta(days=3),
            "creada_por": self.func, "profesional": self.func, "delegado": self.delegado,
            "sector": self.centro, "indicador": self.indicador, "estado": Tarea.Estado.EN_PROGRESO,
        }

    def enviar_evidencia(self):
        self.client.force_login(self.func)
        r = self.client.post(reverse("gestion:subir_evidencia", args=[self.tarea.pk]),
                             {"imagen": foto(), "descripcion": "Trabajo listo"})
        self.assertEqual(r.status_code, 302)
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.EN_REVISION)

    def test_sin_evidencia_no_hay_aviso(self):
        self.assertEqual(avisos(self.delegado), [])

    def test_al_enviar_evidencia_el_revisor_recibe_aviso(self):
        self.enviar_evidencia()
        recibidos = avisos(self.delegado)
        self.assertEqual(len(recibidos), 1)
        aviso = recibidos[0]
        self.assertIn("Poda ficticia en plaza", aviso["motivo"])
        self.assertEqual(aviso["url"], reverse("gestion:revisar_tarea", args=[self.tarea.pk]))
        self.assertEqual(aviso["gravedad"], "warning")
        self.assertEqual(aviso["fecha"], timezone.localdate())

    def test_solo_avisa_a_la_persona_elegida_como_revisora(self):
        self.enviar_evidencia()
        self.assertEqual(avisos(self.delegado_rural), [])
        self.assertEqual(avisos(self.coord), [])
        self.assertEqual(avisos(self.func), [])

    def test_campana_se_actualiza_al_tiro(self):
        antes = alertas.contar_pendientes(self.delegado)  # queda en caché
        self.enviar_evidencia()
        self.assertEqual(alertas.contar_pendientes(self.delegado), antes + 1)
        self.client.force_login(self.delegado)
        r = self.client.get(reverse("gestion:alertas"))
        self.assertContains(r, "Tarea por revisar: «Poda ficticia en plaza»")
        self.assertContains(r, reverse("gestion:revisar_tarea", args=[self.tarea.pk]))

    def test_al_aprobar_el_aviso_desaparece(self):
        self.enviar_evidencia()
        alertas.contar_pendientes(self.delegado)  # queda en caché con el aviso incluido
        self.client.force_login(self.delegado)
        r = self.client.post(reverse("gestion:revisar_tarea", args=[self.tarea.pk]), {"accion": "aprobar"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(avisos(self.delegado), [])
        # Al aprobar también se crea la gestión, así que pueden cambiar otras alertas: la campana debe
        # coincidir con el recálculo completo, no con lo que quedó en caché.
        self.assertEqual(alertas.contar_pendientes(self.delegado), len(alertas.alertas_para(self.delegado)))

    def test_reenvio_tras_devolucion_vuelve_a_avisar_aunque_se_marcara_revisado(self):
        self.enviar_evidencia()
        clave = avisos(self.delegado)[0]["clave"]
        self.assertTrue(alertas.marcar_revisada(self.delegado, clave))
        self.assertEqual(avisos(self.delegado), [])

        self.client.force_login(self.delegado)
        self.client.post(reverse("gestion:revisar_tarea", args=[self.tarea.pk]),
                         {"accion": "rechazar", "observaciones": "Falta foto del antes"})
        self.tarea.refresh_from_db()
        self.assertEqual(self.tarea.estado, Tarea.Estado.RECHAZADA)
        self.assertEqual(avisos(self.delegado), [])

        Evidencia.objects.filter(tarea=self.tarea).update(subida_en=timezone.now() - timedelta(minutes=5))
        self.enviar_evidencia()
        nuevos = avisos(self.delegado)
        self.assertEqual(len(nuevos), 1)
        self.assertNotEqual(nuevos[0]["clave"], clave)
        self.assertTrue(AlertaRevisada.objects.filter(usuario=self.delegado, clave=clave).exists())

    def test_espera_larga_se_marca_urgente(self):
        self.enviar_evidencia()
        Evidencia.objects.filter(tarea=self.tarea).update(subida_en=timezone.now() - timedelta(days=10))
        aviso = avisos(self.delegado)[0]
        self.assertEqual(aviso["gravedad"], "error")
        self.assertIn("espera hace más de", aviso["motivo"])

    def test_antecedentes_no_cuentan_como_envio(self):
        Evidencia.objects.create(tarea=self.tarea, imagen=foto(), subida_por=self.func,
                                 tipo=Evidencia.Tipo.ANTECEDENTE)
        self.assertEqual(avisos(self.delegado), [])

    def test_va_primero_aunque_haya_muchas_alertas_urgentes(self):
        self.enviar_evidencia()
        todas = alertas.alertas_para(self.delegado)
        self.assertEqual(todas[0]["tipo"], "tarea_por_revisar")
        self.client.force_login(self.delegado)
        r = self.client.get(reverse("gestion:dashboard"))  # el panel muestra solo las 5 primeras
        self.assertContains(r, "Tarea por revisar: «Poda ficticia en plaza»")

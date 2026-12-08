"""Fase 7: mensajes del delegado — permisos, acuses de lectura, plantillas, auditoría y alerta."""
from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from gestion.models import Cargo, Funcionario, LecturaMensaje, MensajeDelegado, RegistroAuditoria
from gestion.services import alertas

HOY = date(2026, 12, 4)


def crear_delegado(username, delegacion):
    u = get_user_model().objects.create_user(username, password="x-Clave-123", first_name="Delegada")
    u.groups.add(Group.objects.get_or_create(name="DELEGADO")[0])
    Funcionario.objects.create(usuario=u, nombre=f"{username} ficticio", cargo=Cargo.objects.get(nombre="Delegado"),
                               delegacion=delegacion)
    return u


@patch("django.utils.timezone.localdate", return_value=HOY)
class MensajeriaTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        with patch("django.utils.timezone.localdate", return_value=date(2026, 12, 5)):
            call_command("load_demo_data", verbosity=0)
        cls.valentina = Funcionario.objects.get(nombre__startswith="Valentina")
        cls.rural = cls.valentina.delegacion
        cls.otro = Funcionario.objects.exclude(delegacion=cls.rural).filter(usuario__isnull=False).first()
        cls.delegada = crear_delegado("delegada_rural_msj", cls.rural)
        cls.delegado_otro = crear_delegado("delegado_otro_msj", cls.otro.delegacion)

    def setUp(self):
        cache.clear()

    def enviar(self, destino, **extra):
        self.client.force_login(self.delegada)
        datos = {"destino": destino, "prioridad": "normal", "asunto": "Asunto ficticio", "cuerpo": "Texto ficticio"}
        datos.update(extra)
        return self.client.post(reverse("gestion:mensaje_nuevo"), datos)

    def test_delegado_escribe_a_un_funcionario_de_su_delegacion_y_queda_auditado(self, _):
        r = self.enviar(f"f:{self.valentina.pk}")
        m = MensajeDelegado.objects.get()
        self.assertRedirects(r, reverse("gestion:mensaje_detalle", args=[m.pk]))
        self.assertEqual(list(m.lecturas.values_list("funcionario_id", flat=True)), [self.valentina.pk])
        audit = RegistroAuditoria.objects.get(accion="enviar_mensaje", entidad_id=str(m.pk))
        self.assertEqual(audit.usuario, self.delegada)
        self.assertEqual(audit.valor_nuevo["destinatarios"], 1)

    def test_a_toda_la_delegacion_crea_una_lectura_por_funcionario_con_cuenta(self, _):
        self.enviar(f"d:{self.rural.pk}")
        m = MensajeDelegado.objects.get()
        esperados = Funcionario.objects.filter(delegacion=self.rural, activo=True, usuario__isnull=False).exclude(
            usuario=self.delegada).count()
        self.assertIsNone(m.destinatario)
        self.assertEqual(m.lecturas.count(), esperados)
        self.assertFalse(m.lecturas.filter(funcionario__usuario=self.delegada).exists())  # no se escribe a sí misma

    def test_delegado_no_escribe_fuera_de_su_delegacion(self, _):
        r = self.enviar(f"f:{self.otro.pk}")
        self.assertEqual(r.status_code, 200)
        r = self.enviar(f"d:{self.otro.delegacion_id}")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(MensajeDelegado.objects.exists())

    def test_funcionario_no_puede_enviar(self, _):
        self.client.force_login(self.valentina.usuario)
        self.assertEqual(self.client.get(reverse("gestion:mensaje_nuevo")).status_code, 403)
        self.assertEqual(self.client.post(reverse("gestion:mensaje_nuevo"), {"destino": f"d:{self.rural.pk}"}).status_code, 403)

    def test_acuse_de_lectura(self, _):
        self.enviar(f"f:{self.valentina.pk}")
        m = MensajeDelegado.objects.get()
        r = self.client.get(reverse("gestion:mensaje_detalle", args=[m.pk]))
        self.assertContains(r, "Acuses de lectura · 0 de 1")
        self.client.force_login(self.valentina.usuario)
        r = self.client.get(reverse("gestion:mensaje_detalle", args=[m.pk]))
        self.assertContains(r, "Texto ficticio")
        self.assertNotContains(r, "Acuses de lectura")
        self.assertIsNotNone(LecturaMensaje.objects.get(mensaje=m).leido_en)
        self.client.force_login(self.delegada)
        self.assertContains(self.client.get(reverse("gestion:mensaje_detalle", args=[m.pk])), "Acuses de lectura · 1 de 1")
        self.assertContains(self.client.get(reverse("gestion:mensajes")), "1 de 1")

    def test_quien_no_es_destinatario_ni_remitente_no_lo_ve(self, _):
        self.enviar(f"f:{self.valentina.pk}")
        m = MensajeDelegado.objects.get()
        colega = Funcionario.objects.filter(delegacion=self.rural, usuario__isnull=False).exclude(
            pk=self.valentina.pk).exclude(usuario=self.delegada).first()
        self.client.force_login(colega.usuario)
        self.assertEqual(self.client.get(reverse("gestion:mensaje_detalle", args=[m.pk])).status_code, 404)
        self.client.force_login(self.delegado_otro)
        self.assertEqual(self.client.get(reverse("gestion:mensaje_detalle", args=[m.pk])).status_code, 404)

    def test_plantilla_rellena_asunto_y_mensaje(self, _):
        self.enviar(f"f:{self.valentina.pk}", asunto="", cuerpo="", plantilla="cierre_periodo")
        m = MensajeDelegado.objects.get()
        self.assertEqual(m.asunto, "Se acerca el cierre del período")
        self.assertEqual(m.plantilla, "cierre_periodo")

    def test_sin_asunto_ni_plantilla_es_error(self, _):
        r = self.enviar(f"f:{self.valentina.pk}", asunto="", cuerpo="")
        self.assertContains(r, "Escribe un asunto o elige una plantilla.")

    def test_mensaje_nuevo_genera_alerta_y_prioridad_alta_es_urgente(self, _):
        self.enviar(f"f:{self.valentina.pk}", prioridad="alta", asunto="Urgente ficticio")
        a = [x for x in alertas.alertas_para(self.valentina.usuario, hoy=HOY) if x["tipo"] == "mensaje_nuevo"]
        self.assertEqual(len(a), 1)
        self.assertIn("Urgente ficticio", a[0]["motivo"])
        self.assertEqual(a[0]["gravedad"], "error")
        LecturaMensaje.objects.update(leido_en="2026-12-04T10:00:00Z")
        self.assertFalse([x for x in alertas.alertas_para(self.valentina.usuario, hoy=HOY) if x["tipo"] == "mensaje_nuevo"])

    def test_menu_muestra_mensajes_sin_leer(self, _):
        self.enviar(f"f:{self.valentina.pk}")
        self.client.force_login(self.valentina.usuario)
        r = self.client.get(reverse("gestion:mensajes"))
        self.assertContains(r, "1 mensaje sin leer")
        self.assertContains(r, "Nuevo")

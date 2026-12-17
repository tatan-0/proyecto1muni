"""Aprobación del delegado al ingresar un compromiso al tubo (D-091). Solo datos ficticios."""
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from gestion.models import Compromiso, CompromisoHistorial, RegistroAuditoria
from gestion.services import alertas, tubo
from gestion.tests.test_tubo import TuboBase, usuario

A = Compromiso.Aprobacion


class AprobacionTuboBase(TuboBase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.delegado_rural = usuario("delegado_rural", "DELEGADO", self.rural, self.cargo)
        self.coord = usuario("coord_tubo", "COORDINADOR")

    def nuevo(self, quien=None, **extra):
        return self.compromiso(quien or self.ana, aprobado=False, **extra)

    def decidir(self, c, quien, accion, motivo=""):
        self.client.force_login(quien)
        return self.client.post(
            reverse("gestion:compromiso_aprobacion", args=[c.pk]),
            {"accion": accion, "motivo": motivo, "version": c.version}, follow=True,
        )


class ReglasAprobacionTests(AprobacionTuboBase):
    def test_lo_que_ingresa_un_funcionario_queda_por_aprobar_y_no_cambia_de_estado(self):
        c = self.nuevo()
        self.assertEqual(c.aprobacion, A.POR_APROBAR)
        self.assertEqual(c.estado, Compromiso.Estado.INGRESADO)
        with self.assertRaisesMessage(ValidationError, "espera la aprobación del delegado"):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.ana)
        with self.assertRaisesMessage(ValidationError, "espera la aprobación del delegado"):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.delegado)

    def test_lo_que_ingresa_el_propio_delegado_queda_aprobado(self):
        from datetime import date

        c = tubo.crear(Compromiso(
            fecha_solicitud=date(2026, 11, 2), actividad_solicitud_problema="Poda ficticia", delegacion=self.centro,
            responsable=self.ana.perfil_sgr, fecha_compromiso=date(2026, 11, 20), solicitante="Vecina Ficticia",
            telefono_solicitante="+56900000000", territorio="Sector ficticio",
        ), self.delegado)
        self.assertEqual(c.aprobacion, A.APROBADO)
        self.assertEqual(c.aprobacion_por, self.delegado)

    def test_solo_el_delegado_de_esa_delegacion_decide(self):
        c = self.nuevo()
        for quien in (self.ana, self.beto, self.coord, self.admin, self.consulta, self.delegado_rural):
            with self.subTest(quien=quien.username):
                self.assertFalse(tubo.puede_aprobar(quien, c))
                with self.assertRaises(PermissionDenied):
                    tubo.decidir_aprobacion(c.pk, quien, True)
        self.assertTrue(tubo.puede_aprobar(self.delegado, c))
        self.client.force_login(self.admin)
        r = self.client.post(reverse("gestion:compromiso_aprobacion", args=[c.pk]), {"accion": "aprobar"})
        self.assertEqual(r.status_code, 403)
        c.refresh_from_db()
        self.assertEqual(c.aprobacion, A.POR_APROBAR)

    def test_aprobar_pasa_a_pendiente_con_historial_auditoria_y_aviso_aprobado(self):
        c = self.nuevo()
        r = self.decidir(c, self.delegado, "aprobar")
        c.refresh_from_db()
        self.assertEqual((c.aprobacion, c.estado), (A.APROBADO, Compromiso.Estado.PENDIENTE))
        self.assertEqual(c.aprobacion_por, self.delegado)
        self.assertIsNotNone(c.aprobacion_en)
        self.assertTrue(CompromisoHistorial.objects.filter(
            compromiso=c, estado_anterior="INGRESADO", estado_nuevo="PENDIENTE", observacion__startswith="Aprobado",
        ).exists())
        self.assertTrue(RegistroAuditoria.objects.filter(accion="aprobar", entidad_id=str(c.pk)).exists())
        self.assertContains(r, "sgr-veredicto--aprobado")
        self.assertContains(r, '<strong class="sgr-veredicto-titulo">Aprobado</strong>', html=False)
        self.assertContains(r, "✔")
        tubo.cambiar_estado(c.pk, "EN_PROCESO", self.ana)  # ya se puede trabajar

    def test_rechazar_exige_motivo(self):
        c = self.nuevo()
        r = self.decidir(c, self.delegado, "rechazar", "   ")
        self.assertContains(r, "Escribe el motivo del rechazo")
        c.refresh_from_db()
        self.assertEqual(c.aprobacion, A.POR_APROBAR)
        with self.assertRaisesMessage(ValidationError, "hasta 500"):
            tubo.decidir_aprobacion(c.pk, self.delegado, False, "x" * 501)

    def test_rechazar_deja_el_motivo_y_muestra_aviso_rechazado(self):
        c = self.nuevo()
        r = self.decidir(c, self.delegado, "rechazar", "Corresponde a otra unidad municipal")
        c.refresh_from_db()
        self.assertEqual((c.aprobacion, c.estado), (A.RECHAZADO, Compromiso.Estado.INGRESADO))
        self.assertEqual(c.motivo_rechazo, "Corresponde a otra unidad municipal")
        self.assertTrue(RegistroAuditoria.objects.filter(accion="rechazar", entidad_id=str(c.pk)).exists())
        self.assertContains(r, "sgr-veredicto--rechazado")
        self.assertContains(r, '<strong class="sgr-veredicto-titulo">Rechazado</strong>', html=False)
        self.assertContains(r, "✖")
        # El responsable ve el motivo en el detalle.
        self.client.force_login(self.ana)
        detalle = self.client.get(reverse("gestion:compromiso_detalle", args=[c.pk]))
        self.assertContains(detalle, "Corresponde a otra unidad municipal")
        self.assertContains(detalle, "Rechazado por el delegado")

    def test_un_rechazado_no_se_trabaja(self):
        c = self.nuevo()
        tubo.decidir_aprobacion(c.pk, self.delegado, False, "Duplicado de otro compromiso")
        c.refresh_from_db()
        self.assertFalse(tubo.puede_editar(self.ana, c))
        self.assertFalse(tubo.puede_editar(self.delegado, c))
        with self.assertRaisesMessage(ValidationError, "fue rechazado"):
            tubo.cambiar_estado(c.pk, "EN_PROCESO", self.delegado)
        with self.assertRaisesMessage(ValidationError, "fue rechazado"):
            tubo.reasignar(c.pk, self.beto.perfil_sgr.pk, self.delegado)
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(reverse("gestion:compromiso_editar", args=[c.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("gestion:compromiso_evidencia", args=[c.pk])).status_code, 403)

    def test_no_se_decide_dos_veces(self):
        c = self.nuevo()
        tubo.decidir_aprobacion(c.pk, self.delegado, True)
        with self.assertRaisesMessage(ValidationError, "ya fue aprobado"):
            tubo.decidir_aprobacion(c.pk, self.delegado, False, "Cambié de opinión")

    def test_version_vieja_se_rechaza(self):
        c = self.nuevo()
        with self.assertRaisesMessage(ValidationError, "cambió desde que lo abriste"):
            tubo.decidir_aprobacion(c.pk, self.delegado, True, version_enviada=c.version + 1)


class MedicionYAvisosTests(AprobacionTuboBase):
    def test_rechazados_no_cuentan_en_el_avance_ni_vencen(self):
        hecho = self.compromiso(self.ana)
        tubo.cambiar_estado(hecho.pk, "REALIZADO", self.ana)
        rechazado = self.nuevo()
        tubo.decidir_aprobacion(rechazado.pk, self.delegado, False, "No corresponde")
        _, total = tubo.resumen_colectivo(Compromiso.objects.filter(delegacion=self.centro))
        self.assertEqual((total["total"], total["realizados"]), (1, 1))
        self.assertEqual(tubo.porcentaje_tubo(self.ana.perfil_sgr, self.periodo), 100)
        rechazado.refresh_from_db()
        self.assertEqual(tubo.situacion(rechazado), "rechazado")
        vencidos = [a for a in alertas.alertas_para(self.delegado) if a["tipo"] == "compromiso_vencido"]
        self.assertNotIn(f"compromiso_vencido:{rechazado.pk}", [a["clave"] for a in vencidos])

    def test_el_delegado_recibe_aviso_primero_y_desaparece_al_decidir(self):
        antes = alertas.contar_pendientes(self.delegado)  # queda en caché
        with self.captureOnCommitCallbacks(execute=True):
            c = self.nuevo()
        # La campana se recalcula al tiro (sin esperar la caché): coincide con las alertas vigentes.
        self.assertGreater(alertas.contar_pendientes(self.delegado), antes)
        self.assertEqual(alertas.contar_pendientes(self.delegado), len(alertas.alertas_para(self.delegado)))
        lista = alertas.alertas_para(self.delegado)
        self.assertEqual(lista[0]["tipo"], "compromiso_por_aprobar")
        self.assertIn(f"N° {c.numero}", lista[0]["motivo"])
        self.assertEqual(lista[0]["url"], reverse("gestion:compromiso_detalle", args=[c.pk]))
        for otro in (self.delegado_rural, self.coord, self.ana):
            self.assertFalse([a for a in alertas.alertas_para(otro) if a["tipo"] == "compromiso_por_aprobar"])
        with self.captureOnCommitCallbacks(execute=True):
            tubo.decidir_aprobacion(c.pk, self.delegado, True)
        self.assertFalse([a for a in alertas.alertas_para(self.delegado) if a["tipo"] == "compromiso_por_aprobar"])


class PantallasAprobacionTests(AprobacionTuboBase):
    def test_detalle_muestra_botones_solo_al_delegado(self):
        c = self.nuevo()
        url = reverse("gestion:compromiso_detalle", args=[c.pk])
        self.client.force_login(self.delegado)
        r = self.client.get(url)
        self.assertContains(r, "Aprobación del delegado")
        self.assertContains(r, 'value="aprobar"')
        self.assertContains(r, 'value="rechazar"')
        self.assertNotContains(r, "Cambiar estado")
        for quien in (self.ana, self.coord):
            self.client.force_login(quien)
            r = self.client.get(url)
            self.assertNotContains(r, 'value="aprobar"')
            self.assertContains(r, "espera la aprobación del delegado")

    def test_agenda_muestra_insignia_y_atajo_por_aprobar(self):
        c = self.nuevo()
        self.compromiso(self.beto)  # aprobado
        self.client.force_login(self.delegado)
        r = self.client.get(reverse("gestion:tubo"))
        self.assertContains(r, "Por aprobar (1)")
        self.assertContains(r, 'sgr-aprob--POR_APROBAR')
        r = self.client.get(reverse("gestion:tubo") + "?aprobacion=POR_APROBAR")
        self.assertEqual([x.pk for _, items in r.context["grupos"] for x in items], [c.pk])
        self.client.force_login(self.ana)
        self.assertNotContains(self.client.get(reverse("gestion:tubo")), "Por aprobar (")


class AprobarDesdeListaTests(AprobacionTuboBase):
    """D-092: botones ✔ / ✖ en cada fila Por aprobar de la agenda, para todos los delegados."""

    def setUp(self):
        super().setUp()
        self.c_centro = self.nuevo()
        self.c_rural = self.nuevo(quien=self.rita)
        self.aprobado = self.compromiso(self.beto)

    def botones(self, respuesta):
        return {c.pk for _, items in respuesta.context["grupos"] for c in items if c.puede_aprobar}

    def test_cada_delegado_ve_botones_solo_en_lo_de_su_delegacion(self):
        for delegado, esperado in ((self.delegado, self.c_centro), (self.delegado_rural, self.c_rural)):
            with self.subTest(delegado=delegado.username):
                self.client.force_login(delegado)
                r = self.client.get(reverse("gestion:tubo"))
                self.assertEqual(self.botones(r), {esperado.pk})
                self.assertContains(r, f'aria-label="Aprobar o rechazar el compromiso N° {esperado.numero}"')
                self.assertContains(r, "Por aprobar (1)")
        for quien in (self.ana, self.coord, self.admin, self.consulta):
            with self.subTest(quien=quien.username):
                self.client.force_login(quien)
                r = self.client.get(reverse("gestion:tubo"))
                self.assertEqual(self.botones(r), set())
                self.assertNotContains(r, 'value="aprobar"')

    def test_aprobar_desde_la_lista_vuelve_a_la_lista_con_aviso(self):
        self.client.force_login(self.delegado)
        lista = reverse("gestion:tubo") + "?aprobacion=POR_APROBAR"
        r = self.client.post(reverse("gestion:compromiso_aprobacion", args=[self.c_centro.pk]),
                             {"accion": "aprobar", "version": self.c_centro.version, "volver": lista})
        self.assertRedirects(r, lista, fetch_redirect_response=False)
        r = self.client.get(lista)
        self.assertContains(r, "sgr-veredicto--aprobado")
        self.assertContains(r, "Por aprobar (0)")

    def test_rechazar_desde_la_lista_con_motivo(self):
        self.client.force_login(self.delegado_rural)
        lista = reverse("gestion:tubo")
        r = self.client.post(reverse("gestion:compromiso_aprobacion", args=[self.c_rural.pk]),
                             {"accion": "rechazar", "motivo": "Fuera del territorio", "version": self.c_rural.version,
                              "volver": lista}, follow=True)
        self.assertContains(r, "sgr-veredicto--rechazado")
        self.c_rural.refresh_from_db()
        self.assertEqual((self.c_rural.aprobacion, self.c_rural.motivo_rechazo), (A.RECHAZADO, "Fuera del territorio"))

    def test_la_fila_muestra_el_estado_tras_decidir(self):
        """D-093: aprobado pasa a Pendiente; rechazado se muestra como «Rechazado» con el estado previo tachado."""
        self.client.force_login(self.delegado)
        lista = reverse("gestion:tubo")
        self.client.post(reverse("gestion:compromiso_aprobacion", args=[self.c_centro.pk]),
                         {"accion": "rechazar", "motivo": "Duplicado", "version": self.c_centro.version})
        r = self.client.get(lista)
        self.assertContains(r, '<span class="sgr-aprob-ico" aria-hidden="true">✖</span>Rechazado', html=False)
        self.assertContains(r, '<span class="sgr-estado-previo">Estado: Ingresado</span>', html=False)
        otro = self.nuevo()
        self.client.post(reverse("gestion:compromiso_aprobacion", args=[otro.pk]),
                         {"accion": "aprobar", "version": otro.version})
        otro.refresh_from_db()
        self.assertEqual((otro.aprobacion, otro.estado), (A.APROBADO, "PENDIENTE"))
        self.assertContains(self.client.get(lista), '<span class="sgr-estado">Pendiente</span>', html=False)

    def test_volver_a_otro_sitio_se_ignora(self):
        self.client.force_login(self.delegado)
        r = self.client.post(reverse("gestion:compromiso_aprobacion", args=[self.c_centro.pk]),
                             {"accion": "aprobar", "volver": "https://sitio-externo.example/robo"})
        self.assertRedirects(r, reverse("gestion:compromiso_detalle", args=[self.c_centro.pk]),
                             fetch_redirect_response=False)

    def test_los_botones_no_agregan_consultas_por_fila(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        self.client.force_login(self.delegado)
        url = reverse("gestion:tubo")
        self.client.get(url)  # calienta sesión y caché
        with CaptureQueriesContext(connection) as uno:
            self.client.get(url)
        n_uno = len(uno.captured_queries)
        for _ in range(4):
            self.nuevo()
        with CaptureQueriesContext(connection) as cinco:
            r = self.client.get(url)
        self.assertEqual(len(self.botones(r)), 5)
        self.assertEqual(len(cinco.captured_queries), n_uno)

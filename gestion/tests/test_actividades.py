"""Creación de actividades: campos obligatorios, solicitante y corto/largo plazo (CP-ACT-001 a CP-ACT-012).

Todos los datos son ficticios.
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gestion.forms import CompromisoForm
from gestion.models import (
    Cargo, Compromiso, Delegacion, Funcionario, Indicador, PerfilUsuario, PeriodoMedicion, Tarea,
)
from gestion.services import gestiones as servicio_gestiones
from gestion.services.periodos import crear_periodo
from gestion.validators import normalizar_telefono, validar_telefono_cl

User = get_user_model()
CLAVE = "x-Clave-act-123"


def crear_usuario(nombre, grupo, delegacion=None, cargo=None, ficha=True):
    u = User.objects.create_user(nombre, password=CLAVE, first_name=nombre.title())
    if grupo:
        u.groups.add(Group.objects.get_or_create(name=grupo)[0])
    if delegacion:
        PerfilUsuario.objects.create(usuario=u, sector=delegacion)
    if cargo and ficha:
        Funcionario.objects.create(usuario=u, nombre=f"Func {nombre}", cargo=cargo, delegacion=delegacion)
    return u


class ActividadesBase(TestCase):
    def setUp(self):
        self.hoy = timezone.localdate()
        self.centro = Delegacion.objects.create(nombre="Centro actividades")
        self.rural = Delegacion.objects.create(nombre="Rural actividades")
        self.cargo = Cargo.objects.create(nombre="Territorial actividades", prefijo="TAC")
        self.otro_cargo = Cargo.objects.create(nombre="Otro cargo actividades", prefijo="OCA")
        self.indicador = Indicador.objects.create(
            nombre="Atención de vecinos", cargo=self.cargo, ponderador=Decimal("50.00"),
            meta_trimestral=10, unidad_medida="atenciones",
        )
        self.ind_inactivo = Indicador.objects.create(
            nombre="Ítem inactivo", cargo=self.cargo, ponderador=Decimal("10.00"),
            meta_trimestral=10, unidad_medida="atenciones", activo=False,
        )
        self.ind_otro_cargo = Indicador.objects.create(
            nombre="Ítem de otro cargo", cargo=self.otro_cargo, ponderador=Decimal("50.00"),
            meta_trimestral=10, unidad_medida="atenciones",
        )
        self.func = crear_usuario("func_act", "FUNCIONARIO", self.centro, self.cargo)
        self.func2 = crear_usuario("func2_act", "FUNCIONARIO", self.centro, self.cargo)
        self.delegado = crear_usuario("deleg_act", "DELEGADO", self.centro)
        self.delegado_rural = crear_usuario("deleg_rural_act", "DELEGADO", self.rural)
        self.coord = crear_usuario("coord_act", "COORDINADOR")
        self.consulta = crear_usuario("consulta_act", "CONSULTA", self.centro)
        self.admin = User.objects.create_superuser("admin_act", password=CLAVE)
        self.periodo = crear_periodo(
            PeriodoMedicion(
                nombre="Período actividades", fecha_inicio=self.hoy - timedelta(days=40),
                fecha_termino=self.hoy + timedelta(days=60),
            ),
            self.admin,
        )

    # Datos válidos completos de una tarea de corto plazo.
    def datos_tarea(self, **cambios):
        datos = {
            "titulo": "Retiro de escombros en pasaje",
            "descripcion": "Vecinos piden retirar escombros acumulados.",
            "ubicacion": "Pasaje Ficticio 123",
            "prioridad": Tarea.Prioridad.MEDIA,
            "indicador": self.indicador.pk,
            "fecha_limite": (self.hoy + timedelta(days=5)).isoformat(),
            "solicitante_nombre": "Vecina Ficticia",
            "solicitante_telefono": "+56 9 1234 5678",
            "solicitante_correo": "",
            "solicitante_origen": Compromiso.Origen.EXTERNO,
            "fecha_solicitud": self.hoy.isoformat(),
            "delegado": self.delegado.pk,
            "responsable_nombre": "Encargado Ficticio",
            "responsable_telefono": "912345678",
            "responsable_correo": "encargado@example.cl",
        }
        datos.update(cambios)
        return datos

    def tarea_orm(self, **extra):
        datos = {
            "titulo": "Tarea ficticia", "descripcion": "d", "fecha_limite": self.hoy + timedelta(days=3),
            "creada_por": self.func, "profesional": self.func, "delegado": self.delegado,
            "sector": self.centro, "indicador": self.indicador,
        }
        datos.update(extra)
        return Tarea.objects.create(**datos)


# --- CP-ACT-006: validador de teléfonos ------------------------------------------------
class TelefonoTests(TestCase):
    def test_telefonos_validos_se_normalizan(self):
        casos = {
            "+56 9 1234 5678": "+56912345678",
            "912345678": "+56912345678",
            "+56 2 2123 4567": "+56221234567",
            "+56-9-1234-5678": "+56912345678",
            "56 9 1234 5678": "+56912345678",
            "(51) 221 2345": "+56512212345",
            " 9 8765 4321 ": "+56987654321",
            "+56912345678": "+56912345678",
        }
        for entrada, esperado in casos.items():
            with self.subTest(entrada=entrada):
                validar_telefono_cl(entrada)
                self.assertEqual(normalizar_telefono(entrada), esperado)

    def test_telefonos_invalidos(self):
        for entrada in ("abc", "1", "+569", "12345678", "9123456789", "+57 9 1234 5678", "+56 1 2345 6789",
                        "9-1234-567a", "091234567"):
            with self.subTest(entrada=entrada):
                with self.assertRaises(ValidationError):
                    validar_telefono_cl(entrada)


# --- CP-ACT-007: solicitante y gestión generada al aprobar -------------------------------
class GestionDesdeTareaTests(ActividadesBase):
    def aprobar(self, **extra):
        tarea = self.tarea_orm(
            estado=Tarea.Estado.EN_REVISION, solicitante_nombre="Vecino Ficticio",
            solicitante_telefono="+56987654321", responsable_nombre="Encargado Ficticio",
            responsable_telefono="+56911111111", **extra,
        )
        servicio_gestiones.revisar_tarea(tarea, self.delegado, "aprobar")
        tarea.refresh_from_db()
        return tarea.gestion

    def test_usa_los_datos_del_solicitante_y_suma(self):
        gestion = self.aprobar()
        self.assertEqual(gestion.usuario_nombre, "Vecino Ficticio")
        self.assertEqual(gestion.usuario_telefono, "+56987654321")
        self.assertFalse(gestion.usuario_es_delegado)
        self.assertTrue(gestion.suma_avance)

    def test_solicitante_delegado_no_suma(self):
        gestion = self.aprobar(solicitante_es_delegado=True)
        self.assertTrue(gestion.usuario_es_delegado)
        self.assertFalse(gestion.suma_avance)


# --- CP-ACT-008: compromiso del tubo con solicitante, teléfono y territorio -------------
class CompromisoObligatoriosTests(ActividadesBase):
    def datos_compromiso(self, **cambios):
        datos = {
            "fecha_solicitud": self.hoy.isoformat(), "origen": Compromiso.Origen.EXTERNO,
            "actividad_solicitud_problema": "Reparar luminaria de plaza",
            "solicitante": "Junta Vecinal Ficticia", "telefono_solicitante": "+56 9 2222 3333",
            "solicitante_correo": "", "territorio": "Plaza Ficticia",
            "responsable": self.func.perfil_sgr.pk,
            "fecha_compromiso": (self.hoy + timedelta(days=30)).isoformat(),
        }
        datos.update(cambios)
        return datos

    def test_campos_obligatorios(self):
        for campo in ("solicitante", "telefono_solicitante", "territorio"):
            with self.subTest(campo=campo):
                form = CompromisoForm(data=self.datos_compromiso(**{campo: "  "}), delegacion=self.centro)
                self.assertFalse(form.is_valid())
                self.assertIn(campo, form.errors)

    def test_se_crea_con_los_datos_y_normaliza_el_telefono(self):
        self.client.login(username="func_act", password=CLAVE)
        r = self.client.post(reverse("gestion:compromiso_crear"), self.datos_compromiso())
        self.assertEqual(r.status_code, 302, getattr(r, "context", None) and r.context["form"].errors)
        c = Compromiso.objects.get()
        self.assertEqual(c.telefono_solicitante, "+56922223333")
        self.assertEqual(c.territorio, "Plaza Ficticia")

    def test_telefono_invalido_se_rechaza(self):
        form = CompromisoForm(data=self.datos_compromiso(telefono_solicitante="abc"), delegacion=self.centro)
        self.assertFalse(form.is_valid())
        self.assertIn("telefono_solicitante", form.errors)

    def test_modelo_exige_los_campos_al_crear_por_servicio(self):
        from gestion.services import tubo

        with self.assertRaises(ValidationError) as ctx:
            tubo.crear(Compromiso(
                fecha_solicitud=self.hoy, actividad_solicitud_problema="Sin solicitante",
                delegacion=self.centro, responsable=self.func.perfil_sgr,
                fecha_compromiso=self.hoy + timedelta(days=20),
            ), self.func)
        self.assertEqual(
            {"solicitante", "telefono_solicitante", "territorio"} - set(ctx.exception.message_dict), set()
        )


# --- CP-ACT-001 a CP-ACT-005: formulario de tarea con todos los campos obligatorios -------
class TareaObligatoriosTests(ActividadesBase):
    CAMPOS = (
        "titulo", "descripcion", "ubicacion", "prioridad", "indicador", "fecha_limite",
        "solicitante_nombre", "solicitante_telefono", "solicitante_origen", "fecha_solicitud",
        "delegado", "responsable_nombre", "responsable_telefono", "responsable_correo",
    )

    def setUp(self):
        super().setUp()
        self.client.login(username="func_act", password=CLAVE)
        self.url = reverse("gestion:crear_tarea")

    def test_falta_cualquier_campo_obligatorio(self):
        for campo in self.CAMPOS:
            with self.subTest(campo=campo):
                r = self.client.post(self.url, self.datos_tarea(**{campo: ""}))
                self.assertEqual(r.status_code, 200)
                self.assertIn(campo, r.context["form"].errors)
                self.assertFalse(Tarea.objects.exists())

    def test_solo_espacios_no_cuentan(self):
        for campo in ("titulo", "descripcion", "ubicacion", "solicitante_nombre", "responsable_nombre"):
            with self.subTest(campo=campo):
                r = self.client.post(self.url, self.datos_tarea(**{campo: "   "}))
                self.assertIn(campo, r.context["form"].errors)
        self.assertFalse(Tarea.objects.exists())

    def test_crea_con_datos_validos(self):
        r = self.client.post(self.url, self.datos_tarea())
        tarea = Tarea.objects.get()
        self.assertRedirects(r, reverse("gestion:detalle_tarea", args=[tarea.pk]))
        self.assertEqual(tarea.profesional, self.func)
        self.assertEqual(tarea.creada_por, self.func)
        self.assertEqual(tarea.sector, self.centro)
        self.assertEqual(tarea.solicitante_telefono, "+56912345678")
        self.assertEqual(tarea.responsable_telefono, "+56912345678")
        self.assertEqual(tarea.solicitante_origen, "EXT")
        self.assertEqual(tarea.fecha_solicitud, self.hoy)

    def test_fechas_limite_pasada_y_solicitud_futura(self):
        ayer, manana = self.hoy - timedelta(days=1), self.hoy + timedelta(days=1)
        r = self.client.post(self.url, self.datos_tarea(fecha_limite=ayer.isoformat()))
        self.assertIn("La fecha límite debe ser hoy o posterior.", r.context["form"].errors["fecha_limite"])
        r = self.client.post(self.url, self.datos_tarea(fecha_solicitud=manana.isoformat()))
        self.assertIn("fecha_solicitud", r.context["form"].errors)
        self.assertFalse(Tarea.objects.exists())

    def test_telefono_con_formato_invalido(self):
        r = self.client.post(self.url, self.datos_tarea(responsable_telefono="abc", solicitante_telefono="123"))
        self.assertIn("responsable_telefono", r.context["form"].errors)
        self.assertIn("solicitante_telefono", r.context["form"].errors)

    def test_indicador_de_otro_cargo_o_inactivo(self):
        for indicador in (self.ind_otro_cargo, self.ind_inactivo):
            with self.subTest(indicador=indicador.nombre):
                r = self.client.post(self.url, self.datos_tarea(indicador=indicador.pk))
                self.assertIn("indicador", r.context["form"].errors)
        form = self.client.get(self.url).context["form"]
        self.assertEqual(list(form.fields["indicador"].queryset), [self.indicador])

    def test_modelo_rechaza_indicador_de_otro_cargo(self):
        tarea = Tarea(**{
            **{k: v for k, v in self.datos_tarea().items() if k not in ("indicador", "delegado")},
            "fecha_limite": self.hoy, "fecha_solicitud": self.hoy, "indicador": self.ind_otro_cargo,
            "delegado": self.delegado, "profesional": self.func, "creada_por": self.func, "sector": self.centro,
        })
        with self.assertRaises(ValidationError) as ctx:
            tarea.full_clean()
        self.assertIn("indicador", ctx.exception.message_dict)

    def test_revisor_de_otra_delegacion(self):
        r = self.client.post(self.url, self.datos_tarea(delegado=self.delegado_rural.pk))
        self.assertIn("delegado", r.context["form"].errors)
        revisores = set(r.context["form"].fields["delegado"].queryset)
        self.assertEqual(revisores, {self.delegado, self.coord, self.admin})

    def test_coordinacion_puede_ser_revisora(self):
        self.client.post(self.url, self.datos_tarea(delegado=self.coord.pk))
        self.assertEqual(Tarea.objects.get().delegado, self.coord)

    def test_formulario_marca_obligatorios_y_no_preselecciona_prioridad(self):
        r = self.client.get(self.url)
        form = r.context["form"]
        self.assertEqual(form.fields["prioridad"].choices[0], ("", "Selecciona…"))
        self.assertEqual(form["prioridad"].value(), None)
        self.assertEqual(form["solicitante_origen"].value(), None)
        for campo in self.CAMPOS:
            with self.subTest(campo=campo):
                self.assertTrue(form.fields[campo].required)
        html = r.content.decode()
        self.assertIn('name="responsable_correo"', html)
        self.assertRegex(html, r'name="responsable_correo"[^>]*required')
        for titulo in ("Tipo y plazo", "Detalle de la actividad", "Datos del solicitante", "Responsables"):
            self.assertIn(titulo, html)

    def test_error_conserva_lo_escrito_y_muestra_resumen(self):
        r = self.client.post(self.url, self.datos_tarea(responsable_correo=""))
        self.assertContains(r, "Retiro de escombros en pasaje")
        self.assertContains(r, "Vecina Ficticia")
        self.assertContains(r, "Revisa los campos marcados")

    def test_cargo_sin_matriz_no_exige_indicador(self):
        cargo_sin_matriz = Cargo.objects.create(nombre="Gestor sin matriz", prefijo="GSM")
        crear_usuario("sin_matriz_act", "FUNCIONARIO", self.centro, cargo_sin_matriz)
        self.client.login(username="sin_matriz_act", password=CLAVE)
        r = self.client.post(self.url, self.datos_tarea(indicador=""))
        self.assertEqual(r.status_code, 302)
        self.assertIsNone(Tarea.objects.get().indicador)


# --- CP-ACT-011: los registros antiguos con campos vacíos se siguen mostrando -------------
class DatosAntiguosTests(ActividadesBase):
    def test_tarea_y_compromiso_antiguos_se_muestran(self):
        tarea = self.tarea_orm(ubicacion="", indicador=None, responsable_correo="")
        compromiso = Compromiso.objects.create(
            fecha_solicitud=self.hoy, actividad_solicitud_problema="Compromiso antiguo", delegacion=self.centro,
            responsable=self.func.perfil_sgr, fecha_compromiso=self.hoy + timedelta(days=5),
            creado_por=self.func, periodo=self.periodo,
        )
        self.client.login(username="func_act", password=CLAVE)
        self.assertContains(self.client.get(reverse("gestion:detalle_tarea", args=[tarea.pk])), "Tarea ficticia")
        self.assertContains(self.client.get(reverse("gestion:mis_tareas")), "Tarea ficticia")
        self.assertContains(
            self.client.get(reverse("gestion:compromiso_detalle", args=[compromiso.pk])), "Compromiso antiguo"
        )
        self.assertContains(self.client.get(reverse("gestion:tubo")), "Compromiso antiguo")
        self.client.logout()
        self.client.login(username="coord_act", password=CLAVE)
        self.assertContains(self.client.get(reverse("gestion:panel_cumplimiento")), "Tarea ficticia")


class DatosEnPantallasTests(ActividadesBase):
    def test_detalle_revision_y_lista_muestran_solicitante_y_responsable(self):
        tarea = self.tarea_orm(
            estado=Tarea.Estado.EN_REVISION, solicitante_nombre="Vecino Visible", solicitante_telefono="+56987654321",
            solicitante_origen="EXT", fecha_solicitud=self.hoy, responsable_nombre="Encargada Visible",
            responsable_telefono="+56911111111", responsable_correo="encargada@example.cl",
        )
        self.client.login(username="func_act", password=CLAVE)
        detalle = self.client.get(reverse("gestion:detalle_tarea", args=[tarea.pk]))
        for texto in ("Vecino Visible", "+56987654321", "Externo", "Encargada Visible", "encargada@example.cl"):
            self.assertContains(detalle, texto)
        lista = self.client.get(reverse("gestion:mis_tareas"))
        self.assertContains(lista, "Vecino Visible")
        self.assertContains(lista, "Encargada Visible")
        self.client.logout()
        self.client.login(username="deleg_act", password=CLAVE)
        revision = self.client.get(reverse("gestion:revisar_tarea", args=[tarea.pk]))
        self.assertContains(revision, "Vecino Visible")
        self.assertContains(revision, "Encargada Visible")

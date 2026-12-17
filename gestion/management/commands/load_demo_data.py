"""Carga datos ficticios de demostración del SGR. Es idempotente: se puede ejecutar varias veces.

Carga:
- las 6 delegaciones;
- los cargos del Descriptor de Funciones 2026 con los indicadores reales de la matriz SGR
  (ponderador % / meta trimestral);
- un período cerrado (T3 2026) y uno abierto (01-10-2026 a 31-12-2026);
- funcionarios ficticios, gestiones en todos los estados de validación, compromisos en los 4
  estados (con vencidos), ausencias, una felicitación, un reclamo y un caso social con 3 gestiones.

No crea contraseñas: las cuentas que carga no pueden iniciar sesión. Las cuentas de acceso por rol
se crean con `crear_usuarios_demo` (contraseña desde SGR_DEMO_PASSWORD).
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from gestion.forms_usuarios import NOMBRES_ROL
from gestion.models import (
    AjusteDesempeno, Ausencia, Cargo, CasoSocial, Compromiso, Delegacion, Funcionario, Gestion, GestionCaso,
    Indicador, PerfilUsuario, PeriodoMedicion, Servicio, SubAtencion, Tarea, TipoAtencion, TipoCalculo,
)
from gestion.services import ajustes, gestiones, social, tubo
from gestion.services.periodos import cerrar_periodo, copiar_indicadores, crear_periodo, registrar_excepcion

C, P, D = TipoCalculo.CONTEO, TipoCalculo.PORCENTAJE_TUBO, TipoCalculo.CUMPLIMIENTO_DIRECTO
TUBO = 80  # meta del ítem "% del tubo" (D-021: el cálculo usa umbral_colectivo_pct del período)

DELEGACIONES = (
    "Delegación Rural",
    "Delegación Centro",
    "Delegación Avenida del Mar",
    "Delegación La Antena - La Florida",
    "Delegación Las Compañías",
    "Delegación La Pampa",
)

# cargo: (prefijo, valor_reclamo_pct, [(ítem, ponderador, meta, tipo_calculo), ...])
MATRIZ = {
    "Apoyo Administrativo": ("APA", 30, [
        ("Atención de usuario teléfono y presencial", 20, 240, C),
        ("Llamadas preventivas a usuario", 30, 90, C),
        ("Informe de inventarios", 25, 1, C),
        ("Informe a comunicaciones", 20, 12, C),
        ("Emergencia", 5, 1, D),
    ]),
    "Coordinador de Servicios Comunitarios": ("CSC", 20, [
        ("Informes de personal", 10, 3, C),
        ("Informe de trabajo semanal", 10, 12, C),
        ("Operativo delegación", 15, 24, C),
        ("Operativo DISERCO", 10, 12, C),
        ("Talleres", 10, 12, C),
        ("Terreno", 10, 24, C),
        ("Atención requerimiento usuario", 15, 24, C),
        ("Emergencia", 5, 1, D),
        ("Soluciones de ingresos al tubo", 15, TUBO, P),
    ]),
    "Territorial OO.CC.": ("TOC", 30, [
        ("Atención usuario teléfono y presencial", 15, 60, C),
        ("Visitas y reuniones con organizaciones", 15, 24, C),
        ("Conformación de organizaciones", 25, 1, C),
        ("Gestión de talleres y actividades", 15, 6, C),
        ("Emergencia", 5, 1, D),
        ("Soluciones al ingreso al tubo", 25, TUBO, P),
    ]),
    "Gestor Social": ("GSO", 30, [
        ("Atención social a usuario presencial", 20, 90, C),
        ("Visita terreno", 20, 12, C),
        ("Entrega informe", 25, 40, C),
        ("Entrega beneficio", 20, 8, C),
        ("Emergencia", 5, 1, D),
        ("Soluciones de ingresos al tubo", 10, TUBO, P),
    ]),
    "Planificación y Control": ("PYC", 30, [
        ("Reunión semanal con el equipo", 15, 12, C),
        ("Solución de problemas a usuarios", 30, 8, C),
        ("Emergencia", 5, 1, D),
        ("Soluciones de ingresos al tubo", 35, TUBO, P),
    ]),
    "Gestor de Seguridad": ("GSE", 30, [
        ("Formación de comités de seguridad", 20, 36, C),
        ("Levantamiento de incivilidades", 20, 40, C),
        ("Gestión de mediación", 10, 50, C),
        ("Recuperación de espacios públicos", 10, 50, C),
        ("Infracciones varias", 15, 45, C),
        ("Salidas a terreno", 10, 45, C),
        ("Soluciones de ingresos al tubo", 15, TUBO, P),
    ]),
}
SIN_MATRIZ = {"Delegado": "DEL", "Gestor de Compras y Proyectos": "GCP"}  # D-045
MOTIVO_PYC = "La matriz SGR real de Planificación y Control suma 85 %: se respeta tal cual (RN-001, D-008)."

# (usuario, nombre ficticio, cargo) — equipo completo de la Delegación Rural
EQUIPO_RURAL = (
    ("demo_rural_apoyo", "Paula Demo Araya", "Apoyo Administrativo"),
    ("demo_rural_csc", "Tomás Demo Cortés", "Coordinador de Servicios Comunitarios"),
    ("demo_rural_toc", "Valentina Demo Rojas", "Territorial OO.CC."),
    ("demo_rural_social", "Ignacio Demo Pizarro", "Gestor Social"),
    ("demo_rural_pyc", "Fernanda Demo Castillo", "Planificación y Control"),
    ("demo_rural_seguridad", "Matías Demo Vega", "Gestor de Seguridad"),
)
OTRAS_DELEGACIONES = ("centro", "avenida_mar", "antena_florida", "companias", "pampa")
CARGOS_OTRAS = ("Territorial OO.CC.", "Gestor Social")

T3 = (date(2026, 7, 1), date(2026, 9, 30))
T4 = (date(2026, 10, 1), date(2026, 12, 31))
USUARIO_FICTICIO = ("Vecina Ficticia", "900000000")


class Command(BaseCommand):
    help = "Carga datos ficticios de demostración del SGR (idempotente). No crea contraseñas de acceso."

    @transaction.atomic
    def handle(self, *args, **options):
        for nombre in NOMBRES_ROL:
            Group.objects.get_or_create(name=nombre)
        self.delegaciones = {
            nombre: Delegacion.objects.update_or_create(
                nombre=nombre,
                defaults={"descripcion_territorial": "Registro territorial ficticio para demostración.", "activo": True},
            )[0]
            for nombre in DELEGACIONES
        }
        self.rural = self.delegaciones["Delegación Rural"]
        self.cargos = self._cargos_e_indicadores()
        self.sistema = self._usuario("demo_sistema", "Sistema demo", ("ADMINISTRADOR", "COORDINADOR"), self.rural)
        self.verificador = self._usuario("demo_verificador_rural", "Verificador demo", ("VERIFICADOR",), self.rural)
        self.equipo = self._funcionarios()
        for nombre, descripcion in (
            ("Orientación municipal", "Servicio de ejemplo para atención de consultas."),
            ("Apoyo comunitario", "Servicio de ejemplo para coordinación territorial."),
        ):
            Servicio.objects.update_or_create(nombre=nombre, defaults={"descripcion": descripcion, "activo": True})

        hoy = timezone.localdate()
        t3 = self._periodo("2026 · T3 (demo cerrado)", *T3)
        t4 = self._periodo("2026 · T4 (demo abierto)", *T4)
        if t3 and not t3.cerrado and hoy > T3[1]:
            self._actividad_t3()
            cerrar_periodo(t3, self.sistema)
        if t4 and not t4.cerrado and t4.contiene(hoy) and not Gestion.objects.filter(
            funcionario__in=self.equipo.values(), fecha__gte=T4[0]
        ).exists():
            self._actividad_t4(t4, hoy)
        elif t4 and not t4.contiene(hoy):
            self.stdout.write(self.style.WARNING(
                "Hoy no cae en el período demo abierto: se cargan catálogos sin actividad del T4."
            ))
        self.stdout.write(self.style.SUCCESS("Datos ficticios de demostracion cargados de forma repetible."))

    # --- catálogos ------------------------------------------------------------------------
    def _cargos_e_indicadores(self):
        cargos = {}
        for nombre, (prefijo, reclamo, items) in MATRIZ.items():
            cargo, _ = Cargo.objects.update_or_create(
                nombre=nombre, defaults={"prefijo": prefijo, "valor_reclamo_pct": reclamo, "activo": True}
            )
            cargos[nombre] = cargo
            for item, ponderador, meta, tipo in items:
                Indicador.objects.update_or_create(
                    cargo=cargo, nombre=item,
                    defaults={"ponderador": ponderador, "meta_trimestral": meta, "tipo_calculo": tipo,
                              "unidad_medida": "%" if tipo == P else "acciones", "activo": True},
                )
        for nombre, prefijo in SIN_MATRIZ.items():
            cargos[nombre], _ = Cargo.objects.update_or_create(
                nombre=nombre, defaults={"prefijo": prefijo, "activo": True}
            )
        return cargos

    def _usuario(self, username, nombre, grupos, delegacion):
        User = get_user_model()
        user, creado = User.objects.get_or_create(username=username, defaults={"first_name": nombre})
        if creado or user.has_usable_password():
            user.set_unusable_password()
            user.save(update_fields=["password"])
        user.groups.add(*Group.objects.filter(name__in=grupos))
        PerfilUsuario.objects.update_or_create(usuario=user, defaults={"sector": delegacion})
        return user

    def _funcionarios(self):
        equipo = {}
        filas = [(u, f"{n} (ficticio)", c, self.rural) for u, n, c in EQUIPO_RURAL]
        filas.append(("demo_funcionario_rural", "Funcionario/a de demostración 1", "Territorial OO.CC.", self.rural))
        for i, slug in enumerate(OTRAS_DELEGACIONES):
            filas.append((f"demo_funcionario_{slug}", f"Funcionario/a de demostración {i + 2}",
                          CARGOS_OTRAS[i % 2], self.delegaciones[DELEGACIONES[i + 1]]))
        for username, nombre, cargo, delegacion in filas:
            user = self._usuario(username, nombre, ("FUNCIONARIO",), delegacion)
            equipo[username], _ = Funcionario.objects.update_or_create(
                usuario=user,
                defaults={"nombre": nombre, "cargo": self.cargos[cargo], "delegacion": delegacion, "activo": True},
            )
        return equipo

    def _periodo(self, nombre, inicio, termino):
        cruzados = PeriodoMedicion.objects.filter(fecha_inicio__lte=termino, fecha_termino__gte=inicio)
        periodo = cruzados.filter(fecha_inicio=inicio, fecha_termino=termino).first()
        if periodo is None and cruzados.exists():
            self.stdout.write(self.style.WARNING(f"Ya hay un período que se cruza con {nombre}: no se crea."))
            return None
        if periodo is None:
            periodo = crear_periodo(PeriodoMedicion(nombre=nombre, fecha_inicio=inicio, fecha_termino=termino),
                                    self.sistema)
        if not periodo.cerrado:
            copiar_indicadores(periodo)
            registrar_excepcion(periodo, self.cargos["Planificación y Control"], MOTIVO_PYC, self.sistema)
        return periodo

    # --- actividad ------------------------------------------------------------------------
    def _item(self, funcionario, nombre):
        return Indicador.objects.get(cargo=funcionario.cargo, nombre=nombre)

    def _gestion(self, funcionario, item, fecha, titulo, estado="APROBADA", observacion=""):
        g = gestiones.registrar(Gestion(
            funcionario=funcionario, indicador=self._item(funcionario, item), fecha=fecha, titulo=titulo,
            usuario_nombre=USUARIO_FICTICIO[0], usuario_telefono=USUARIO_FICTICIO[1],
        ), funcionario.usuario)
        accion = {"APROBADA": "aprobar", "RECHAZADA": "rechazar", "CORRECCION": "correccion"}.get(estado)
        if accion:
            gestiones.validar(g.pk, self.verificador, accion, observacion)
        return g

    def _actividad_t3(self):
        toc = self.equipo["demo_rural_toc"]
        for semana in range(6):
            self._gestion(toc, "Visitas y reuniones con organizaciones", T3[0] + timedelta(days=7 * semana + 1),
                          "Reunión con junta de vecinos ficticia")

    def _tareas_demo(self, funcionario, hoy):
        from gestion.services.actividades import pasar_al_tubo

        item = self._item(funcionario, "Levantamiento de incivilidades")
        comunes = {
            "sector": funcionario.delegacion, "creada_por": funcionario.usuario, "profesional": funcionario.usuario,
            "delegado": self.sistema, "indicador": item, "solicitante_nombre": USUARIO_FICTICIO[0],
            "solicitante_telefono": "+56" + USUARIO_FICTICIO[1], "solicitante_origen": Compromiso.Origen.EXTERNO,
            "fecha_solicitud": hoy, "responsable_nombre": "Encargado Ficticio de Operaciones",
            "responsable_telefono": "+56911111111", "responsable_correo": "operaciones.ficticio@example.cl",
        }
        Tarea.objects.create(
            titulo="Visita a junta de vecinos ficticia", descripcion="Coordinar la reunión mensual con la directiva.",
            ubicacion="Camino Ficticio 120", prioridad=Tarea.Prioridad.MEDIA, fecha_limite=hoy + timedelta(days=5),
            **comunes,
        )
        Tarea.objects.create(
            titulo="Entrega de afiches del operativo", descripcion="Repartir afiches del operativo de limpieza.",
            ubicacion="Plaza Ficticia s/n", prioridad=Tarea.Prioridad.BAJA, fecha_limite=hoy + timedelta(days=2),
            estado=Tarea.Estado.EN_REVISION, **comunes,
        )
        derivada = Tarea.objects.create(
            titulo="Reparación de multicancha ficticia",
            descripcion="Requiere coordinación con la Dirección de Obras: no se resuelve en el corto plazo.",
            ubicacion="Multicancha Ficticia, sector alto", prioridad=Tarea.Prioridad.ALTA,
            fecha_limite=hoy + timedelta(days=10), **comunes,
        )
        pasar_al_tubo(
            derivada.pk, funcionario.usuario, hoy + timedelta(days=40), derivada.solicitante_nombre,
            derivada.solicitante_telefono, f"{funcionario.delegacion} · {derivada.ubicacion}",
        )

    def _actividad_t4(self, t4, hoy):
        e = self.equipo
        toc, social_f, apoyo = e["demo_rural_toc"], e["demo_rural_social"], e["demo_rural_apoyo"]
        csc, pyc, seg = e["demo_rural_csc"], e["demo_rural_pyc"], e["demo_rural_seguridad"]
        base = T4[0]

        def dia(n):
            """Fechas de actividad dentro del período y nunca en el futuro."""
            return min(base + timedelta(days=n), hoy)

        # Gestiones: aprobadas (suman), pendientes, rechazada y con corrección (no suman).
        for i in range(12):
            self._gestion(toc, "Visitas y reuniones con organizaciones", dia(i * 5),
                          f"Reunión con organización ficticia N° {i + 1}")
        for i in range(30):
            self._gestion(toc, "Atención usuario teléfono y presencial", dia(i * 2), "Atención presencial en delegación")
        self._gestion(toc, "Gestión de talleres y actividades", dia(20), "Taller de dirigentes")
        self._gestion(toc, "Gestión de talleres y actividades", dia(40), "Taller por validar", estado="PENDIENTE")
        self._gestion(toc, "Conformación de organizaciones", dia(45), "Asesoría constitución de club ficticio",
                      estado="RECHAZADA", observacion="Falta el acta de constitución en la foto.")
        self._gestion(toc, "Emergencia", dia(15), "Apoyo en emergencia por lluvias")
        for i in range(60):
            self._gestion(apoyo, "Atención de usuario teléfono y presencial", dia(i), "Atención en mesón")
        for i in range(25):
            self._gestion(apoyo, "Llamadas preventivas a usuario", dia(i * 2), "Llamada preventiva")
        self._gestion(apoyo, "Informe a comunicaciones", dia(30), "Informe mensual", estado="CORRECCION",
                      observacion="Adjunta la versión firmada del informe.")
        for i in range(8):
            self._gestion(csc, "Operativo delegación", dia(i * 7), "Operativo de limpieza")
        for i in range(4):
            self._gestion(pyc, "Reunión semanal con el equipo", dia(i * 7), "Reunión semanal")
        for i in range(10):
            self._gestion(seg, "Levantamiento de incivilidades", dia(i * 4), "Levantamiento en plaza")
        self._gestion(seg, "Gestión de mediación", dia(50), "Mediación vecinal", estado="PENDIENTE")

        # Compromisos en los 4 estados, con vencidos.
        def compromiso(resp, texto, solicitud, plazo, aprobado=True):
            c = tubo.crear(Compromiso(
                fecha_solicitud=solicitud, actividad_solicitud_problema=texto, origen=Compromiso.Origen.EXTERNO,
                solicitante=USUARIO_FICTICIO[0], telefono_solicitante=USUARIO_FICTICIO[1], territorio="Sector demo",
                delegacion=self.rural, responsable=resp, fecha_compromiso=plazo,
            ), resp.usuario)
            if aprobado:
                # Historia de demostración: el delegado ya los aprobó (D-091).
                Compromiso.objects.filter(pk=c.pk).update(aprobacion=Compromiso.Aprobacion.APROBADO)
                c.refresh_from_db()
            return c

        for i in range(5):
            c = compromiso(toc, f"Solicitud de luminaria ficticia N° {i + 1}", dia(i * 3), dia(i * 3 + 10))
            # El primero se realiza fuera de plazo; el resto a tiempo.
            tubo.cambiar_estado(c.pk, Compromiso.Estado.REALIZADO, toc.usuario, "Resuelto con Alumbrado",
                                hoy=dia(i * 3 + (14 if i == 0 else 8)))
        compromiso(toc, "Poda de árbol ficticio (vencido)", dia(20), hoy - timedelta(days=6))
        c = compromiso(csc, "Retiro de microbasural ficticio", dia(25), hoy - timedelta(days=2))
        tubo.cambiar_estado(c.pk, Compromiso.Estado.EN_PROCESO, csc.usuario, "Coordinado con DISERCO")
        c = compromiso(social_f, "Visita por subsidio ficticio", hoy - timedelta(days=5), hoy + timedelta(days=2))
        tubo.cambiar_estado(c.pk, Compromiso.Estado.PENDIENTE, social_f.usuario, "Esperando documentos")
        # Recién ingresado: queda esperando la aprobación del delegado (D-091).
        compromiso(toc, "Reparación de sede ficticia", hoy - timedelta(days=1), hoy + timedelta(days=20), aprobado=False)
        c = compromiso(csc, "Limpieza de canal ficticio", dia(5), dia(12))
        tubo.cambiar_estado(c.pk, Compromiso.Estado.REALIZADO, csc.usuario, "Operativo realizado", hoy=dia(11))

        # Tareas de corto plazo con todos sus datos (D-070) y una derivada al tubo (D-072).
        self._tareas_demo(seg, hoy)

        # Ausencias (ajustan la meta de los ítems de conteo).
        Ausencia.objects.create(funcionario=toc, tipo=Ausencia.Tipo.VACACIONES, fecha_desde=date(2026, 11, 16),
                                fecha_hasta=date(2026, 11, 20), observacion="Vacaciones demo", ingresado_por=self.sistema)
        Ausencia.objects.create(funcionario=apoyo, tipo=Ausencia.Tipo.ADMINISTRATIVO, fecha_desde=date(2026, 10, 23),
                                fecha_hasta=date(2026, 10, 23), ingresado_por=self.sistema)

        # Una felicitación y un reclamo (el del Coordinador SS CC vale 20 %).
        ajustes.registrar(AjusteDesempeno(
            funcionario=toc, periodo=t4, tipo=AjusteDesempeno.Tipo.FELICITACION, fecha=dia(21),
            medio=AjusteDesempeno.Medio.CORREO, descripcion="Correo de junta de vecinos ficticia agradeciendo apoyo.",
        ), self.sistema)
        ajustes.registrar(AjusteDesempeno(
            funcionario=csc, periodo=t4, tipo=AjusteDesempeno.Tipo.RECLAMO, fecha=dia(33),
            medio=AjusteDesempeno.Medio.LIBRO, descripcion="Reclamo ficticio en libro de observaciones.",
            por_mala_atencion=True,
        ), self.sistema)

        # Caso social con 3 gestiones (CA-04).
        tipo = TipoAtencion.objects.get(nombre="GESTIÓN DE SUBSIDIOS")
        caso = social.crear_caso(CasoSocial(
            funcionario=social_f, fecha_ingreso=dia(9), tipo=tipo,
            subatencion=SubAtencion.objects.get(tipo=tipo, nombre="PGU"), usuario_nombre="Adulto Mayor Ficticio",
            usuario_telefono=USUARIO_FICTICIO[1], identificador_usuario="11.111.111-1", requiere_visita=True,
        ), social_f.usuario)
        pasos = (
            (GestionCaso.Tipo.ATENCION, None, dia(9), "Atención social a usuario presencial"),
            (GestionCaso.Tipo.VISITA, dia(14), dia(16), "Visita terreno"),
            (GestionCaso.Tipo.INFORME, None, dia(22), "Entrega informe"),
        )
        for tipo_g, programada, realizada, item in pasos:
            gc = social.agregar_gestion(caso, GestionCaso(
                tipo=tipo_g, unidad="Social", fecha_programada_visita=programada, fecha_realizada=realizada,
                resultado="Gestión ficticia de demostración",
            ), social_f.usuario, indicador=self._item(social_f, item))
            gestiones.validar(gc.gestion_id, self.verificador, "aprobar")

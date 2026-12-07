"""Carga datos FICTICIOS de volumen para pruebas de carga y la presentación (fase 9).

    python manage.py cargar_datos_volumen --funcionarios 60 --semilla 42
    python manage.py cargar_datos_volumen --limpiar          # borra solo lo creado por este comando

Todo lo que crea lleva el prefijo `vol_` (usuarios) o `V` (códigos de evidencia) para poder borrarlo
sin tocar otros datos. Usa los catálogos de `load_demo_data` (lo ejecuta si faltan) y respeta las reglas:
- máximo diario de gestiones por fecha (regla 3), solo días hábiles y nunca fechas futuras;
- no registra en días de ausencia;
- una parte no suma: coordinación (regla 2), "otra gestión" (regla 1) y sin teléfono (regla 5);
- las de los últimos días quedan pendientes de validar; el resto aprobadas o rechazadas según el perfil.
Inserta con `bulk_create`. En el período cerrado anterior agrega la foto (`ResultadoPeriodo`) de los
funcionarios nuevos, igual que `cerrar_periodo`.
Cuentas por rol (`vol_admin`, `vol_coordinador`, …) con la contraseña de SGR_DEMO_PASSWORD; sin esa
variable las cuentas se crean sin contraseña utilizable.
"""
import os
import random
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from gestion.forms_usuarios import asignar_rol
from gestion.models import (
    AjusteDesempeno, Ausencia, Cargo, Compromiso, Delegacion, Funcionario, Gestion, LecturaMensaje, MensajeDelegado,
    PerfilUsuario, PeriodoMedicion, RegistroAuditoria, ResultadoPeriodo, Tarea, TipoCalculo,
)
from gestion.periodos import fechas_habiles
from gestion.services.calculos import filas_funcionario
from gestion.services.periodos import periodo_vigente

PREFIJO = "vol_"
TITULOS_TAREA = (
    "Retiro de escombros", "Revisión de luminaria", "Poda de árbol", "Visita a sede vecinal",
    "Limpieza de microbasural", "Entrega de información municipal",
)
NOMBRES = ("Camila", "Joaquín", "Antonia", "Benjamín", "Florencia", "Vicente", "Josefa", "Martín", "Isidora", "Agustín",
           "Catalina", "Lucas", "Emilia", "Diego", "Trinidad", "Felipe", "Javiera", "Sebastián", "Constanza", "Nicolás")
APELLIDOS = ("Ficticio", "Inventado", "Simulado", "Ejemplar", "Prueba", "Muestra", "Modelo", "Ensayo")
TITULOS = ("Atención a vecino/a (ficticio)", "Visita a organización (ficticia)", "Reunión de coordinación (ficticia)",
           "Taller comunitario (ficticio)", "Seguimiento de solicitud (ficticio)", "Terreno en sector (ficticio)")
# Perfiles: gestiones por día hábil (media), probabilidad de rechazo y de días sin registrar.
PERFILES = {
    "destacado": (2.2, 0.03, 0.05),
    "regular": (1.4, 0.08, 0.15),
    "irregular": (1.6, 0.10, 0.45),
    "rezagado": (0.6, 0.15, 0.35),
    "con_rechazos": (1.3, 0.35, 0.15),
    "ausente": (1.2, 0.08, 0.15),
}
CUENTAS_ROL = (
    ("vol_admin", "ADMINISTRADOR"), ("vol_coordinador", "COORDINADOR"), ("vol_delegado", "DELEGADO"),
    ("vol_verificador", "VERIFICADOR"), ("vol_consulta", "CONSULTA"),
)


class Command(BaseCommand):
    help = "Carga funcionarios y gestiones FICTICIAS de volumen (prefijo vol_). Usa --limpiar para borrarlas."

    def add_arguments(self, parser):
        parser.add_argument("--funcionarios", type=int, default=60, help="Funcionarios ficticios a crear (por defecto 60).")
        parser.add_argument("--semilla", type=int, default=42, help="Semilla aleatoria: misma semilla, mismos datos.")
        parser.add_argument("--limpiar", action="store_true", help="Borra todo lo creado por este comando y termina.")
        parser.add_argument("--periodo", help="Nombre del período abierto a llenar (por defecto, el vigente hoy).")

    def handle(self, *args, **opts):
        if opts["limpiar"]:
            with transaction.atomic():
                self._limpiar()
            return
        if Funcionario.objects.filter(usuario__username__startswith=PREFIJO).exists():
            raise CommandError("Ya hay datos de volumen (vol_). Ejecuta primero con --limpiar.")
        if not Cargo.objects.filter(indicadores__isnull=False).exists():
            call_command("load_demo_data", verbosity=0)
        self.rng = random.Random(opts["semilla"])
        self.hoy = timezone.localdate()
        actual = self._periodo_actual(opts.get("periodo"))
        cerrado = (PeriodoMedicion.objects.filter(estado=PeriodoMedicion.Estado.CERRADO, fecha_termino__lt=actual.fecha_inicio)
                   .order_by("-fecha_termino").first())
        inicio = timezone.now()
        with transaction.atomic():
            self._cargar(opts["funcionarios"], actual, cerrado)
        segundos = (timezone.now() - inicio).total_seconds()
        n = Gestion.objects.filter(codigo_evidencia__startswith="V", funcionario__usuario__username__startswith=PREFIJO).count()
        self.stdout.write(self.style.SUCCESS(
            f"Volumen ficticio cargado: {opts['funcionarios']} funcionarios, {n} gestiones "
            f"({actual.nombre}{' y ' + cerrado.nombre if cerrado else ''}) en {segundos:.1f} s."
        ))

    # --- períodos y limpieza ----------------------------------------------------------------
    def _periodo_actual(self, nombre):
        if nombre:
            periodo = PeriodoMedicion.objects.filter(nombre=nombre).first()
            if periodo is None:
                raise CommandError(f"No existe el período «{nombre}».")
        else:
            periodo = periodo_vigente(self.hoy)
            if periodo is None:
                raise CommandError("No hay un período vigente hoy; usa --periodo o ejecuta load_demo_data.")
        if periodo.cerrado:
            raise CommandError("El período a llenar debe estar abierto.")
        if not periodo.indicadores.exists():
            raise CommandError("El período no tiene ítems de la matriz SGR copiados.")
        return periodo

    def _limpiar(self):
        User = get_user_model()
        usuarios = User.objects.filter(username__startswith=PREFIJO)
        funcionarios = Funcionario.objects.filter(usuario__in=usuarios)
        conteo = {"gestiones": Gestion.objects.filter(funcionario__in=funcionarios).delete()[0]}
        conteo["tareas"] = Tarea.objects.filter(profesional__in=usuarios).delete()[0]
        LecturaMensaje.objects.filter(funcionario__in=funcionarios).delete()
        MensajeDelegado.objects.filter(autor__in=usuarios).delete()
        conteo["compromisos"] = Compromiso.objects.filter(responsable__in=funcionarios).delete()[0]
        Ausencia.objects.filter(funcionario__in=funcionarios).delete()
        AjusteDesempeno.objects.filter(funcionario__in=funcionarios).delete()
        ResultadoPeriodo.objects.filter(funcionario__in=funcionarios).delete()
        RegistroAuditoria.objects.filter(usuario__in=usuarios).update(usuario=None)
        conteo["funcionarios"] = funcionarios.delete()[0]
        PerfilUsuario.objects.filter(usuario__in=usuarios).delete()
        conteo["usuarios"] = usuarios.delete()[0]
        self.stdout.write(self.style.SUCCESS("Datos de volumen borrados: " + ", ".join(f"{v} {k}" for k, v in conteo.items())))

    # --- carga ------------------------------------------------------------------------------
    def _cargar(self, cantidad, actual, cerrado):
        User = get_user_model()
        password = os.environ.get("SGR_DEMO_PASSWORD")
        delegaciones = list(Delegacion.objects.filter(activo=True).order_by("nombre"))
        cargos = list(Cargo.objects.filter(indicadores__isnull=False, activo=True).distinct().order_by("nombre"))
        cargo_delegado = Cargo.objects.filter(nombre="Delegado").first()
        grupo_func = Group.objects.get_or_create(name="FUNCIONARIO")[0]
        sistema = User.objects.filter(username="demo_sistema").first() or User.objects.filter(is_superuser=True).first()

        # Usuarios y funcionarios (bulk).
        usuarios, fichas = [], []
        for i in range(cantidad):
            nombre = f"{self.rng.choice(NOMBRES)} {self.rng.choice(APELLIDOS)} {i + 1:02d} (ficticio)"
            u = User(username=f"{PREFIJO}func_{i + 1:03d}", first_name=nombre.split()[0])
            u.set_unusable_password()
            usuarios.append(u)
            fichas.append((nombre, delegaciones[i % len(delegaciones)], self.rng.choice(cargos)))
        User.objects.bulk_create(usuarios)
        usuarios = list(User.objects.filter(username__startswith=f"{PREFIJO}func_").order_by("username"))
        grupo_func.user_set.add(*usuarios)
        PerfilUsuario.objects.bulk_create([PerfilUsuario(usuario=u, sector=f[1]) for u, f in zip(usuarios, fichas)])
        Funcionario.objects.bulk_create([
            Funcionario(usuario=u, nombre=n, delegacion=d, cargo=c, activo=True) for u, (n, d, c) in zip(usuarios, fichas)
        ])
        funcionarios = list(Funcionario.objects.filter(usuario__in=usuarios).select_related("cargo", "delegacion", "usuario")
                            .order_by("usuario__username"))
        perfiles = list(PERFILES)
        # Perfil por vuelta: cada delegación recibe perfiles distintos (no se correlaciona con la delegación).
        self.perfil = {f.pk: perfiles[(i // len(delegaciones)) % len(perfiles)] for i, f in enumerate(funcionarios)}

        # Cuentas por rol para la presentación.
        self.cuentas = []
        destino = delegaciones[0]
        for username, rol in CUENTAS_ROL:
            u = User(username=username, first_name=rol.capitalize(), last_name="Volumen")
            u.set_password(password) if password else u.set_unusable_password()
            u.save()
            asignar_rol(u, rol)
            PerfilUsuario.objects.create(usuario=u, sector=destino)
            if rol == "DELEGADO" and cargo_delegado:
                Funcionario.objects.create(usuario=u, nombre="Delegado/a Volumen (ficticio)", cargo=cargo_delegado,
                                           delegacion=destino, activo=True)
            self.cuentas.append((username, rol))
        en_destino = [f for f in funcionarios if f.delegacion_id == destino.pk] or funcionarios
        regular = next((f for f in en_destino if self.perfil[f.pk] == "regular"), en_destino[0])
        if password:
            regular.usuario.set_password(password)
            regular.usuario.save(update_fields=["password"])
        self.cuentas.append((regular.usuario.username, "FUNCIONARIO"))
        verificador = User.objects.get(username="vol_verificador")

        # Ausencias del perfil "ausente": una semana en el período actual.
        ausencias, dias_ausente = [], defaultdict(set)
        habiles_actual = sorted(d for d in fechas_habiles(actual.fecha_inicio, min(actual.fecha_termino, self.hoy)))
        for f in funcionarios:
            if self.perfil[f.pk] == "ausente" and len(habiles_actual) > 10:
                desde = self.rng.choice(habiles_actual[2:-6])
                hasta = desde + timedelta(days=6)
                ausencias.append(Ausencia(funcionario=f, tipo=Ausencia.Tipo.VACACIONES, fecha_desde=desde, fecha_hasta=hasta,
                                          observacion="Ausencia ficticia de volumen", ingresado_por=sistema))
                dias_ausente[f.pk] = fechas_habiles(desde, hasta)
        Ausencia.objects.bulk_create(ausencias)

        # Gestiones de ambos períodos.
        indicadores = defaultdict(list)
        for f in funcionarios:
            if f.cargo_id not in indicadores:
                indicadores[f.cargo_id] = list(f.cargo.indicadores.filter(activo=True).exclude(tipo_calculo=TipoCalculo.PORCENTAJE_TUBO))
        gestiones = []
        for periodo in [p for p in (cerrado, actual) if p is not None]:
            fin = min(periodo.fecha_termino, self.hoy)
            maximo = periodo.max_gestiones_diarias
            for dia in sorted(fechas_habiles(periodo.fecha_inicio, fin)):
                for f in funcionarios:
                    if dia in dias_ausente[f.pk]:
                        continue
                    media, p_rechazo, p_vacio = PERFILES[self.perfil[f.pk]]
                    if self.rng.random() < p_vacio:
                        continue
                    n = min(maximo, max(0, int(self.rng.gauss(media, 1) + 0.5)))
                    for _ in range(n):
                        gestiones.append(self._gestion(f, dia, indicadores[f.cargo_id], p_rechazo, verificador, periodo))
        for i, g in enumerate(gestiones, start=1):
            g.codigo_evidencia = f"V{g.funcionario.cargo.prefijo or 'GEN'}{g.fecha:%m%d}-{i:05d}"
        Gestion.objects.bulk_create(gestiones, batch_size=1000)
        # creado_en realista (bulk_create pone "ahora"): una actualización por fecha.
        tz = timezone.get_current_timezone()
        vol = Gestion.objects.filter(funcionario__in=funcionarios)
        for dia in vol.values_list("fecha", flat=True).distinct():
            vol.filter(fecha=dia).update(creado_en=timezone.make_aware(datetime.combine(dia, time(17, 30)), tz))

        # Compromisos del tubo (los cargos con ítem % del tubo).
        con_tubo = set(Cargo.objects.filter(indicadores__tipo_calculo=TipoCalculo.PORCENTAJE_TUBO).values_list("pk", flat=True))
        numeros = dict(Compromiso.objects.values("delegacion_id").annotate(m=Max("numero")).values_list("delegacion_id", "m"))
        compromisos = []
        estados = [Compromiso.Estado.INGRESADO, Compromiso.Estado.PENDIENTE, Compromiso.Estado.EN_PROCESO,
                   Compromiso.Estado.REALIZADO, Compromiso.Estado.REALIZADO]
        for periodo in [p for p in (cerrado, actual) if p is not None]:
            habiles = sorted(fechas_habiles(periodo.fecha_inicio, min(periodo.fecha_termino, self.hoy)))
            for f in funcionarios:
                if f.cargo_id not in con_tubo or not habiles:
                    continue
                for _ in range(self.rng.randint(2, 6)):
                    solicitud = self.rng.choice(habiles)
                    estado = Compromiso.Estado.REALIZADO if periodo.cerrado and self.rng.random() < .8 else self.rng.choice(estados)
                    numeros[f.delegacion_id] = (numeros.get(f.delegacion_id) or 0) + 1
                    realizado = min(solicitud + timedelta(days=self.rng.randint(1, 15)), min(periodo.fecha_termino, self.hoy))
                    compromisos.append(Compromiso(
                        numero=numeros[f.delegacion_id], fecha_solicitud=solicitud, delegacion=f.delegacion, responsable=f,
                        actividad_solicitud_problema="Solicitud ficticia de volumen", solicitante="Vecino/a ficticio/a",
                        telefono_solicitante=self._telefono(), territorio=f"{f.delegacion} · sector ficticio",
                        fecha_compromiso=solicitud + timedelta(days=self.rng.randint(5, 30)), estado=estado,
                        fecha_realizado=realizado if estado == Compromiso.Estado.REALIZADO else None,
                        periodo=periodo, creado_por=f.usuario,
                    ))
        Compromiso.objects.bulk_create(compromisos, batch_size=500)
        self._tareas(funcionarios, indicadores, actual)

        # Foto del período cerrado para los funcionarios nuevos (como cerrar_periodo).
        if cerrado is not None:
            fotos = []
            for f in funcionarios:
                for fila in filas_funcionario(f, cerrado, hoy=cerrado.fecha_termino):
                    fotos.append(ResultadoPeriodo(
                        periodo=cerrado, funcionario=f, indicador_periodo=fila["indicador_periodo"], meta=fila["meta_ajustada"],
                        avance=fila["avance"], cumplimiento_pct=fila["cumplimiento_pct"], ponderado=fila["ponderado"],
                    ))
            ResultadoPeriodo.objects.bulk_create(fotos, batch_size=1000)

        self.stdout.write("Cuentas de presentación (contraseña: SGR_DEMO_PASSWORD"
                          + ("" if password else " no definida: sin contraseña utilizable") + "):")
        for username, rol in self.cuentas:
            self.stdout.write(f"  {username:<22} {rol}")

    def _telefono(self):
        return f"+569{self.rng.randint(10_000_000, 99_999_999)}"

    def _tareas(self, funcionarios, indicadores, actual):
        """Tareas de corto plazo con todos sus datos (D-070) y algunas derivadas al tubo (D-072). Ficticias."""
        from gestion.services.actividades import pasar_al_tubo

        User = get_user_model()
        revisor = User.objects.get(username=f"{PREFIJO}coordinador")
        estados = [Tarea.Estado.PENDIENTE, Tarea.Estado.EN_PROGRESO, Tarea.Estado.EN_REVISION]
        primera = max(actual.fecha_inicio, self.hoy - timedelta(days=5))

        def tarea(i, f, estado):
            items = indicadores[f.cargo_id]
            return Tarea(
                titulo=f"{self.rng.choice(TITULOS_TAREA)} (volumen)", descripcion="Actividad ficticia de volumen.",
                sector=f.delegacion, ubicacion=f"Calle Ficticia {self.rng.randint(1, 999)}",
                prioridad=self.rng.choice(Tarea.Prioridad.values), estado=estado,
                fecha_limite=self.hoy + timedelta(days=self.rng.randint(1, actual.dias_max_corto_plazo)),
                creada_por=f.usuario, profesional=f.usuario, delegado=revisor,
                indicador=self.rng.choice(items) if items else None,
                solicitante_nombre="Vecino/a ficticio/a", solicitante_telefono=self._telefono(),
                solicitante_origen=self.rng.choice(Compromiso.Origen.values),
                fecha_solicitud=primera + timedelta(days=self.rng.randint(0, (self.hoy - primera).days)),
                responsable_nombre="Encargado/a ficticio/a", responsable_telefono=self._telefono(),
                responsable_correo=f"encargado{i:03d}@example.cl",
            )

        Tarea.objects.bulk_create(
            [tarea(i, f, self.rng.choice(estados)) for i, f in enumerate(funcionarios) for _ in range(2)],
            batch_size=500,
        )
        for i, f in enumerate(funcionarios[::6]):
            t = tarea(i, f, Tarea.Estado.PENDIENTE)
            t.save()
            pasar_al_tubo(
                t.pk, f.usuario, self.hoy + timedelta(days=self.rng.randint(20, 45)), t.solicitante_nombre,
                t.solicitante_telefono, f"{f.delegacion} · {t.ubicacion}",
            )

    def _gestion(self, f, dia, items, p_rechazo, verificador, periodo):
        r = self.rng.random()
        tipo, accion = Gestion.Tipo.ACTIVIDAD, Gestion.Accion.REALIZACION
        nombre, telefono = "Vecino/a ficticio/a", "900000000"
        if r < 0.04:
            accion = Gestion.Accion.COORDINACION  # regla 2: no suma
        elif r < 0.07:
            tipo = Gestion.Tipo.OTRA  # regla 1: no suma
        elif r < 0.10:
            telefono = ""  # regla 5: sin teléfono no suma
        indicador = self.rng.choice(items) if items and tipo != Gestion.Tipo.OTRA else None
        reciente = not periodo.cerrado and (self.hoy - dia).days <= 4
        if reciente:
            estado, validada = Gestion.EstadoValidacion.PENDIENTE, None
        elif self.rng.random() < p_rechazo:
            estado = self.rng.choice((Gestion.EstadoValidacion.RECHAZADA, Gestion.EstadoValidacion.CORRECCION))
            validada = verificador
        else:
            estado, validada = Gestion.EstadoValidacion.APROBADA, verificador
        return Gestion(
            funcionario=f, indicador=indicador, tipo=tipo, accion=accion, fecha=dia, titulo=self.rng.choice(TITULOS),
            usuario_nombre=nombre, usuario_telefono=telefono, creado_por=f.usuario, estado_validacion=estado,
            validada_por=validada,
            validada_en=timezone.make_aware(datetime.combine(dia + timedelta(days=1), time(10))) if validada else None,
            observacion_validacion="Evidencia ficticia insuficiente" if estado != Gestion.EstadoValidacion.APROBADA and validada else "",
        )

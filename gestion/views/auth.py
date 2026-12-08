from django.conf import settings
from django.contrib.auth.views import LoginView, LogoutView
from django.core.cache import cache
from django.urls import reverse

from gestion.permissions import puede_registrar_gestiones, roles_de, usuario_tiene_acceso_sgr

# Página de inicio según el rol. Si tiene varios roles, gana el primero de esta lista.
DESTINO_POR_ROL = (
    ("admin", "gestion:dashboard"),
    ("coordinador", "gestion:panel_cumplimiento"),
    ("delegado", "gestion:mis_tareas"),
    ("profesional", "gestion:mis_tareas"),
)


def destino_inicial(user):
    roles = roles_de(user)
    # El funcionario con ficha SGR parte en su panel de metas (prompt panel funcionario §2).
    if roles == {"profesional"} and puede_registrar_gestiones(user):
        return reverse("gestion:dashboard")
    for rol, nombre_url in DESTINO_POR_ROL:
        if rol in roles:
            return reverse(nombre_url)
    if usuario_tiene_acceso_sgr(user):
        return reverse("gestion:dashboard")
    return reverse("gestion:mis_tareas")


# --- Limitación simple de intentos (seguridad §14.2) ------------------------------------
def _limites():
    return (
        getattr(settings, "LOGIN_MAX_INTENTOS", 5),
        getattr(settings, "LOGIN_MAX_INTENTOS_IP", 20),
        getattr(settings, "LOGIN_BLOQUEO_SEGUNDOS", 900),
    )


def _claves_intento(request):
    usuario = (request.POST.get("username") or "").strip().lower()[:150]
    ip = request.META.get("REMOTE_ADDR") or "sin-ip"
    return f"sgr-login:{ip}:{usuario}", f"sgr-login-ip:{ip}"


def login_bloqueado(request):
    max_usuario, max_ip, _ = _limites()
    clave_usuario, clave_ip = _claves_intento(request)
    return cache.get(clave_usuario, 0) >= max_usuario or cache.get(clave_ip, 0) >= max_ip


def registrar_fallo(request):
    _, _, segundos = _limites()
    for clave in _claves_intento(request):
        cache.add(clave, 0, segundos)
        try:
            cache.incr(clave)
        except ValueError:
            cache.set(clave, 1, segundos)


def limpiar_fallos(request):
    cache.delete(_claves_intento(request)[0])


class LoginPorRol(LoginView):
    template_name = "registration/login.html"
    MENSAJE_BLOQUEO = (
        "Demasiados intentos fallidos. Por seguridad, espera unos minutos antes de volver a intentar "
        "o recupera tu contraseña."
    )

    def post(self, request, *args, **kwargs):
        if login_bloqueado(request):
            # Formulario sin datos: así no se llega a autenticar mientras dure el bloqueo.
            form = self.get_form_class()(request=request)
            form.cleaned_data = {}
            form.add_error(None, self.MENSAJE_BLOQUEO)
            respuesta = self.render_to_response(self.get_context_data(form=form))
            respuesta.status_code = 429
            return respuesta
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        registrar_fallo(self.request)
        return super().form_invalid(form)

    def form_valid(self, form):
        limpiar_fallos(self.request)
        return super().form_valid(form)

    def get_success_url(self):
        # Siempre según el rol: se ignora la página anterior (?next=).
        return destino_inicial(self.request.user)


login_view = LoginPorRol.as_view()
logout_view = LogoutView.as_view() 
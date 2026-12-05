from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from ..forms_usuarios import (
    NOMBRES_ROL, ROLES, ROLES_LEGADO, ClaveForm, UsuarioCrearForm, UsuarioEditarForm, asignar_rol, guardar_sector,
)
from ..permissions import roles_de
from ..services.auditoria import auditar

User = get_user_model()


def _solo_admin(user):
    if "admin" not in roles_de(user):
        raise PermissionDenied


def _rol_de(user):
    for nombre in user.groups.filter(name__in=NOMBRES_ROL).values_list("name", flat=True):
        return nombre
    return ""


def _foto_usuario(user):
    """Instantánea sin datos sensibles: nunca la contraseña."""
    perfil = getattr(user, "perfil_sector", None)
    return {
        "username": user.username, "is_active": user.is_active, "rol": _rol_de(user),
        "sector": perfil.sector_id if perfil else None,
    }


@login_required
def usuarios_lista(request):
    _solo_admin(request.user)
    usuarios = list(User.objects.select_related("perfil_sector__sector").order_by("username"))
    etiquetas_rol = dict(ROLES + ROLES_LEGADO)
    for u in usuarios:
        rol_interno = _rol_de(u)
        u.rol = etiquetas_rol.get(rol_interno, "SUPERUSUARIO" if u.is_superuser else "Sin rol")
        perfil = getattr(u, "perfil_sector", None)
        u.sector_txt = perfil.sector if perfil and perfil.sector_id else None
    return render(request, "gestion/usuarios_lista.html", {"usuarios": usuarios})


@login_required
def usuario_crear(request):
    _solo_admin(request.user)
    form = UsuarioCrearForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        auditar(request.user, "crear", user, entidad="usuario", despues=_foto_usuario(user), request=request)
        messages.success(request, f"Usuario {user.username} creado. Entrégale su contraseña de forma segura.")
        return redirect("gestion:usuarios_lista")
    return render(request, "gestion/usuario_form.html", {"form": form, "titulo": "Nuevo usuario", "boton": "Crear usuario"})


@login_required
def usuario_editar(request, pk):
    _solo_admin(request.user)
    user = get_object_or_404(User, pk=pk)
    inicial = {
        "first_name": user.first_name, "last_name": user.last_name, "email": user.email,
        # Una cuenta antigua con PROFESIONAL aparece como Funcionario; al guardar queda en FUNCIONARIO.
        "rol": {"PROFESIONAL": "FUNCIONARIO", "": "FUNCIONARIO"}.get(_rol_de(user), _rol_de(user)),
        "is_active": user.is_active,
        "sector": getattr(getattr(user, "perfil_sector", None), "sector_id", None),
    }
    form = UsuarioEditarForm(request.POST or None, initial=inicial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        if user.pk == request.user.pk and (not d["is_active"] or d["rol"] != "ADMINISTRADOR"):
            messages.error(request, "No puedes desactivarte ni quitarte el rol de administrador a ti mismo.")
        else:
            antes = _foto_usuario(user)
            user.first_name, user.last_name, user.email = d["first_name"], d["last_name"], d["email"]
            user.is_active = d["is_active"]
            user.save()
            asignar_rol(user, d["rol"])
            guardar_sector(user, d["sector"])
            user.refresh_from_db()
            auditar(request.user, "editar", user, entidad="usuario", antes=antes, despues=_foto_usuario(user),
                    detalle="Datos, rol y sector", request=request)
            messages.success(request, f"Usuario {user.username} actualizado.")
            return redirect("gestion:usuarios_lista")
    return render(request, "gestion/usuario_form.html", {
        "form": form, "titulo": f"Editar {user.username}", "boton": "Guardar cambios", "editando": user,
    })


@login_required
def usuario_clave(request, pk):
    _solo_admin(request.user)
    user = get_object_or_404(User, pk=pk)
    form = ClaveForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user.set_password(form.cleaned_data["password1"])
        user.save()
        auditar(request.user, "cambiar_clave", user, entidad="usuario",
                detalle="Contraseña restablecida por administración (el valor no se registra)", request=request)
        messages.success(request, f"Contraseña de {user.username} cambiada.")
        return redirect("gestion:usuarios_lista")
    return render(request, "gestion/usuario_form.html", {
        "form": form, "titulo": f"Nueva contraseña para {user.username}", "boton": "Cambiar contraseña",
    })

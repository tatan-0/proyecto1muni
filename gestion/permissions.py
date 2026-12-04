from gestion.models import Funcionario, PerfilUsuario


def usuario_es_admin(user):
    return bool(
        user.is_authenticated
        and (user.is_superuser or user.groups.filter(name="ADMINISTRADOR").exists())
    )


def usuario_tiene_acceso_sgr(user):
    if not user.is_authenticated:
        return False
    return usuario_es_admin(user) or user.groups.filter(
        name__in=("DELEGADO", "FUNCIONARIO", "PROFESIONAL")
    ).exists()


def funcionarios_visibles(user):
    funcionarios = Funcionario.objects.select_related("usuario", "cargo", "delegacion")
    if not user.is_authenticated:
        return funcionarios.none()
    if usuario_es_admin(user):
        return funcionarios
    if user.groups.filter(name="DELEGADO").exists():
        try:
            delegacion_id = user.perfil_sgr.delegacion_id
        except Funcionario.DoesNotExist:
            return funcionarios.none()
        return funcionarios.filter(delegacion_id=delegacion_id)
    if user.groups.filter(name="FUNCIONARIO").exists():
        return funcionarios.filter(usuario_id=user.pk)
    return funcionarios.none()
def roles_de(user):
    """Devuelve un conjunto con los roles del usuario: admin, coordinador, delegado, profesional."""
    if not user.is_authenticated:
        return set()
    nombres = set(user.groups.values_list("name", flat=True))
    roles = set()
    if usuario_es_admin(user):
        roles.add("admin")
    for nombre in ("COORDINADOR", "DELEGADO"):
        if nombre in nombres:
            roles.add(nombre.lower())
    if nombres.intersection({"PROFESIONAL", "FUNCIONARIO"}):
        roles.add("profesional")
    return roles


def sector_id_de_usuario(user):
    """Obtiene el sector tanto del perfil de profesional como de la ficha SGR antigua."""
    try:
        sector_id = user.perfil_sector.sector_id
        if sector_id:
            return sector_id
    except PerfilUsuario.DoesNotExist:
        pass
    try:
        return user.perfil_sgr.delegacion_id
    except Funcionario.DoesNotExist:
        return None

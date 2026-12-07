from gestion.models import Funcionario, PerfilUsuario

# Grupos con acceso a los módulos SGR (tableros, ficha, semáforo, resumen).
GRUPOS_SGR = ("COORDINADOR", "DELEGADO", "VERIFICADOR", "CONSULTA", "FUNCIONARIO", "PROFESIONAL")
# Grupos cuyo ámbito es toda su delegación (no solo su propia ficha).
GRUPOS_AMBITO_DELEGACION = ("DELEGADO", "VERIFICADOR", "CONSULTA")


def _grupos(user):
    """Nombres de los grupos del usuario, leídos una vez por objeto usuario (una consulta por petición).

    Se olvidan al cambiar sus grupos con `user.groups.add/remove/set/clear` (señal m2m_changed).
    """
    if not user.is_authenticated:
        return frozenset()
    grupos = getattr(user, "_sgr_grupos", None)
    if grupos is None:
        grupos = frozenset(user.groups.values_list("name", flat=True))
        user._sgr_grupos = grupos
    return grupos


def _olvidar_grupos(sender, instance, **kwargs):
    if hasattr(instance, "_sgr_grupos"):
        del instance._sgr_grupos


def conectar_senales():
    from django.contrib.auth import get_user_model
    from django.db.models.signals import m2m_changed

    m2m_changed.connect(_olvidar_grupos, sender=get_user_model().groups.through, dispatch_uid="sgr_olvidar_grupos")


def usuario_es_admin(user):
    return bool(user.is_authenticated and (user.is_superuser or "ADMINISTRADOR" in _grupos(user)))


def usuario_tiene_acceso_sgr(user):
    if not user.is_authenticated:
        return False
    return usuario_es_admin(user) or bool(_grupos(user) & set(GRUPOS_SGR))


def delegacion_id_de_usuario(user):
    """Delegación de la ficha SGR o, si no existe, el sector asignado a la cuenta."""
    try:
        return user.perfil_sgr.delegacion_id
    except Funcionario.DoesNotExist:
        pass
    try:
        return user.perfil_sector.sector_id
    except PerfilUsuario.DoesNotExist:
        return None


def funcionarios_visibles(user):
    funcionarios = Funcionario.objects.select_related("usuario", "cargo", "delegacion")
    if not user.is_authenticated:
        return funcionarios.none()
    grupos = _grupos(user)
    if usuario_es_admin(user) or "COORDINADOR" in grupos:
        return funcionarios
    if grupos & set(GRUPOS_AMBITO_DELEGACION):
        delegacion_id = delegacion_id_de_usuario(user)
        if not delegacion_id:
            return funcionarios.none()
        return funcionarios.filter(delegacion_id=delegacion_id)
    if grupos & {"FUNCIONARIO", "PROFESIONAL"}:
        return funcionarios.filter(usuario_id=user.pk)
    return funcionarios.none()


def roles_de(user):
    """Conjunto de roles: admin, coordinador, delegado, verificador, consulta, profesional."""
    if not user.is_authenticated:
        return set()
    nombres = _grupos(user)
    roles = set()
    if usuario_es_admin(user):
        roles.add("admin")
    for nombre in ("COORDINADOR", "DELEGADO", "VERIFICADOR", "CONSULTA"):
        if nombre in nombres:
            roles.add(nombre.lower())
    if nombres.intersection({"PROFESIONAL", "FUNCIONARIO"}):
        roles.add("profesional")
    return roles


def puede_verificar(user):
    """Valida evidencias: verificador y delegado (en su delegación), coordinador y admin."""
    return bool(roles_de(user) & {"admin", "coordinador", "delegado", "verificador"})


def es_solo_lectura(user):
    """CONSULTA sin otro rol operativo: solo lee tableros e informes de su ámbito."""
    roles = roles_de(user)
    return "consulta" in roles and not roles - {"consulta"}


def puede_registrar_gestiones(user):
    """Registra gestiones quien tiene un perfil de funcionario activo y no es solo de lectura (D-054)."""
    if not user.is_authenticated or es_solo_lectura(user):
        return False
    from gestion.models import Funcionario

    return Funcionario.objects.filter(usuario=user, activo=True).exists()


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


def revisores_de_sector(sector_id):
    """Quién puede revisar la evidencia de una tarea del sector (D-070).

    El delegado de esa delegación, o cualquier persona activa de coordinación o administración.
    """
    from django.contrib.auth import get_user_model
    from django.db.models import Q

    globales = Q(groups__name__in=("COORDINADOR", "ADMINISTRADOR")) | Q(is_superuser=True)
    delegado = Q(groups__name="DELEGADO") & (
        Q(perfil_sgr__delegacion_id=sector_id) | Q(perfil_sector__sector_id=sector_id)
    )
    condicion = globales | delegado if sector_id else globales
    return get_user_model().objects.filter(is_active=True).filter(condicion).distinct()

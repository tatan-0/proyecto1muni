#!/usr/bin/env bash
# manage.py con las mismas variables que usa gunicorn en el servidor (D-090).
#
# config/settings.py no lee archivos .env: sin las variables del servicio, Django usa DEBUG=True y el
# SQLite local (db.sqlite3) en vez de la base MySQL real. Este script carga el archivo de entorno del
# servicio y se niega a seguir si la conexión resultante no es MySQL.
#
# Uso (en /var/www/sgr):
#   ./manage.sh migrate
#   ./manage.sh showmigrations gestion
#   ./manage.sh respaldo --destino /home/ec2-user/respaldos
#   ./manage.sh shell
#
# Variables opcionales:
#   SGR_ENV_FILE   archivo de entorno (por defecto /etc/sgr.env, el EnvironmentFile de gunicorn)
#   SGR_PYTHON     intérprete (por defecto venv/bin/python junto a este script)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

ENV_FILE="${SGR_ENV_FILE:-/etc/sgr.env}"
PYTHON="${SGR_PYTHON:-$DIR/venv/bin/python}"

if [ "$#" -eq 0 ]; then
    echo "Uso: ./manage.sh <comando de manage.py> [argumentos]" >&2
    exit 2
fi
if [ ! -x "$PYTHON" ]; then
    echo "manage.sh: no encuentro el intérprete $PYTHON (define SGR_PYTHON)." >&2
    exit 1
fi

# El archivo suele ser legible solo por root: se intenta directo y, si no, con sudo.
if [ -r "$ENV_FILE" ]; then
    CONTENIDO="$(cat "$ENV_FILE")"
elif CONTENIDO="$(sudo cat "$ENV_FILE" 2>/dev/null)"; then
    :
else
    echo "manage.sh: no puedo leer $ENV_FILE (ni con sudo). Revisa EnvironmentFile en 'systemctl cat gunicorn'." >&2
    exit 1
fi

# Se lee como lo hace systemd, sin pasar por bash: una clave con $ ( ) & o ! queda tal cual y no
# se ejecuta nada. Admite comentarios (#, ;), "export " al inicio y comillas simples o dobles.
while IFS= read -r linea || [ -n "$linea" ]; do
    linea="${linea%$'\r'}"
    linea="${linea#"${linea%%[![:space:]]*}"}"
    case "$linea" in ''|'#'*|';'*) continue ;; esac
    linea="${linea#export }"
    clave="${linea%%=*}"
    [ "$clave" = "$linea" ] && continue
    valor="${linea#*=}"
    clave="${clave%"${clave##*[![:space:]]}"}"
    if [[ ! "$clave" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
        continue
    fi
    if [[ ${#valor} -ge 2 && ( ( "${valor:0:1}" == '"' && "${valor: -1}" == '"' ) || ( "${valor:0:1}" == "'" && "${valor: -1}" == "'" ) ) ]]; then
        valor="${valor:1:${#valor}-2}"
    fi
    export "$clave=$valor"
done <<< "$CONTENIDO"
unset CONTENIDO linea clave valor

# Comprobación sin conectarse: el motor sale de la configuración, no de la red.
MOTOR="$("$PYTHON" -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from django.db import connection
print(connection.vendor, connection.settings_dict['NAME'])
")"
if [ "${MOTOR%% *}" != "mysql" ]; then
    echo "manage.sh: la conexión resultante es '$MOTOR', no MySQL. No se ejecuta nada." >&2
    echo "Revisa DB_ENGINE y DJANGO_DEBUG en $ENV_FILE." >&2
    exit 1
fi

echo "manage.sh: base $MOTOR" >&2
exec "$PYTHON" manage.py "$@"
